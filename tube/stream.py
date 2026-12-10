"""Video jobs: download YouTube DASH streams in byte-range chunks (fast, not throttled) and remux them with
ffmpeg (no re-encoding) into HLS that old iOS plays natively. Finished videos stay in a size-limited cache."""
import json, math, os, shutil, struct, subprocess, sys, threading, time, traceback, urllib.request

import yt

CACHE = os.environ.get('TUBE_CACHE', '/data/cache')
CACHE_BYTES = float(os.environ.get('TUBE_CACHE_GB', '20')) * 1e9
CACHE_DAYS = float(os.environ.get('TUBE_CACHE_DAYS', '30'))
MAX_ACTIVE = int(os.environ.get('TUBE_MAX_JOBS', '3'))
CHUNK = 4 << 20
JUMP_AHEAD = 100        # a jump download stays at most ~10 minutes (100 segments) ahead of playback
SAVE_WAIT = 6 * 3600    # saving on the server gives up on a download that has not finished in 6 hours

jobs = {}
jlock = threading.Lock()


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def write_meta(d, meta):
    """<d>/meta.json: title etc. for the cache list in the library (a failure is logged, the video still plays)."""
    try:
        with open(os.path.join(d, 'meta.json'), 'w') as fh:
            json.dump(meta, fh)
    except (OSError, TypeError, ValueError) as e:
        log('meta.json', d, e)


def get_range(f, a, b):
    h = dict(f.get('http_headers') or {})
    h['Range'] = 'bytes=%d-%d' % (a, b)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(f['url'], headers=h), timeout=20) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if attempt == 3 or e.code not in (403, 429, 500, 503):
                raise
            time.sleep(2 + attempt)


def dash_index(f):
    """Read the DASH index (sidx box) at the start of a YouTube stream.
    Returns {'init': bytes before sidx (ftyp+moov), 'anchor': byte offset of the first fragment,
    'sizes': [fragment sizes], 'durs': [fragment durations, s], 'starts': [fragment start times, s]} or None.
    Every video fragment starts with a keyframe."""
    head = get_range(f, 0, 65535)
    pos = 0
    while pos + 8 <= len(head):
        size, typ = struct.unpack('>I4s', head[pos:pos + 8])
        hdr = 8
        if size == 1:
            size = struct.unpack('>Q', head[pos + 8:pos + 16])[0]
            hdr = 16
        if size < 8:
            return None
        if typ == b'sidx':
            if pos + size > len(head):
                head += get_range(f, len(head), pos + size - 1)
            b = head[pos + hdr:pos + size]
            ver = b[0]
            timescale = struct.unpack('>I', b[8:12])[0]
            if ver == 0:
                ept, first = struct.unpack('>II', b[12:20])
                o = 20
            else:
                ept, first = struct.unpack('>QQ', b[12:28])
                o = 28
            count = struct.unpack('>H', b[o + 2:o + 4])[0]
            o += 4
            sizes, durs = [], []
            for i in range(count):
                ref, dur, sap = struct.unpack('>III', b[o + i * 12:o + i * 12 + 12])
                sizes.append(ref & 0x7fffffff)
                durs.append(dur / timescale)
            if not durs or not timescale:
                return None
            starts, t = [], ept / timescale
            for d in durs:
                starts.append(t)
                t += d
            return {'init': head[:pos], 'anchor': pos + size + first, 'sizes': sizes, 'durs': durs, 'starts': starts}
        if typ in (b'moof', b'mdat'):
            return None
        pos += size
    return None


def group(durs, target=6.0):
    """Merge DASH fragments into HLS segments of about `target` seconds.
    Returns (segment durations, index of the first fragment of every segment)."""
    segs, first, cur, start = [], [], 0.0, 0
    for i, d in enumerate(durs):
        cur += d
        if cur >= target:
            segs.append(cur)
            first.append(start)
            cur, start = 0.0, i + 1
    if cur > 0:
        if segs and cur < 1.0:
            segs[-1] += cur
        else:
            segs.append(cur)
            first.append(start)
    return segs, first


def pump(ctl, f, path, start=0, prefix=b''):
    """Download one stream in byte-range chunks into a FIFO: `prefix` first, then the file from offset `start`.
    `ctl` has .stop, .err and .kill() (a Job or a Jump)."""
    url, size = f['url'], f.get('filesize') or 0
    hdr = dict(f.get('http_headers') or {})
    pos = start
    # Some stream URLs only become valid a few seconds after extraction ("sleep as required by the site").
    wait = (f.get('available_at') or 0) - time.time()
    if 0 < wait < 30:
        time.sleep(wait + 0.5)
    try:
        with open(path, 'wb', buffering=0) as out:
            if prefix:
                out.write(prefix)
            while not ctl.stop:
                while getattr(ctl, 'hold', None) and ctl.hold() and not ctl.stop:
                    time.sleep(0.5)               # a Jump waits until playback gets closer
                end = pos + CHUNK - 1
                if size:
                    end = min(end, size - 1)
                    if pos >= size:
                        break
                for attempt in range(4):
                    try:
                        h = dict(hdr)
                        h['Range'] = 'bytes=%d-%d' % (pos, end)
                        req = urllib.request.Request(url, headers=h)
                        with urllib.request.urlopen(req, timeout=30) as r:
                            data = r.read()
                        break
                    except urllib.error.HTTPError as e:
                        if e.code == 416:
                            data = b''
                            break
                        if attempt == 3:
                            raise
                        if e.code == 403:
                            time.sleep(3)
                    except Exception:
                        if attempt == 3:
                            raise
                    time.sleep(1 + attempt)
                if not data:
                    break
                out.write(data)
                pos += len(data)
                if not size and len(data) < end - (pos - len(data)) + 1:
                    break
    except BrokenPipeError:
        pass
    except Exception as e:
        if not ctl.stop:
            ctl.err = ctl.err or 'download: %s' % e
            ctl.kill()


def csv_names(path):
    try:
        with open(path) as fh:
            return {line.split(',', 1)[0] for line in fh if line.strip()}
    except OSError:
        return set()


def close_fifos(fifos):
    for p in fifos:   # unblock a writer still waiting in open() if ffmpeg never opened its input
        try:
            os.close(os.open(p, os.O_RDONLY | os.O_NONBLOCK))
        except OSError:
            pass


def jdir(vid, q):
    return os.path.join(CACHE, '%s-%d' % (vid, q))


class Job:
    def __init__(self, vid, q):
        self.vid, self.q = vid, q
        self.dir = jdir(vid, q)
        self.state, self.err = 'starting', ''
        self.height, self.heights = 0, []
        self.proc, self.stop = None, False
        self.touched = time.time()
        self.done_ev = threading.Event()
        self.planned = 0          # segments in the pre-built VOD playlist (0: growing EVENT playlist)
        self.used = False         # a segment was requested: somebody is watching
        self.total = 0.0          # full duration (s) when the playlist is pre-built
        self.fmt = None           # (video format, audio format, video index, audio index, segments, first fragments)
        self.jump = None          # a second download that started at a seek position far ahead
        self.keep = False         # saving on the server was requested: finish even if nobody watches
        self.jlock = threading.Lock()
        threading.Thread(target=self.run, daemon=True).start()
        threading.Thread(target=self.watchdog, daemon=True).start()

    def watchdog(self):
        """Opening a video page starts the download; stop it if nobody plays the video (2 min)
        or the viewer has gone (no segment requests for 10 min)."""
        while self.state in ('starting', 'running'):
            time.sleep(10)
            idle = time.time() - self.touched
            if self.keep:
                continue
            if (not self.used and idle > 120) or idle > 600:
                self.stop = True
                self.kill()
                return

    def run(self):
        fifos = []
        try:
            info = yt.stream_info(self.vid)
            v, a, h, hs = yt.pick_formats(info, self.q)
            if not v:
                raise RuntimeError('no H.264 stream for this video')
            self.height, self.heights = h, hs
            if os.path.isdir(self.dir):
                shutil.rmtree(self.dir, ignore_errors=True)
            os.makedirs(self.dir)
            write_meta(self.dir, {'title': info.get('title') or '', 'ch': info.get('channel') or info.get('uploader') or '',
                                  'cid': info.get('channel_id') or '', 'len': info.get('duration') or 0,
                                  'live': bool(info.get('is_live'))})
            segs = self.plan(v, a)
            for name in ('v', 'a') if a else ('v',):
                p = os.path.join(self.dir, name + '.fifo')
                os.mkfifo(p)
                fifos.append(p)
            self.proc = subprocess.Popen(self.ffmpeg_cmd(fifos, segs), stderr=subprocess.PIPE)
            self.state = 'running'
            ts = [threading.Thread(target=pump, args=(self, v, fifos[0]), daemon=True)]
            if a:
                ts.append(threading.Thread(target=pump, args=(self, a, fifos[1]), daemon=True))
            for t in ts:
                t.start()
            if self.stop:          # stopped while starting
                self.kill()
            err = self.proc.stderr.read().decode('utf-8', 'replace')
            rc = self.proc.wait()
            close_fifos(fifos)
            for t in ts:
                t.join(5)
            self.finish(rc, err)
        except Exception as e:
            self.state, self.err = 'error', str(e)[:300]
            yt.forget_info(self.vid)
        finally:
            self.reap(fifos)
            self.stop_jump()
            shutil.rmtree(os.path.join(self.dir, 'jump'), ignore_errors=True)
            self.done_ev.set()
            if self.state in ('stopped', 'error'):
                shutil.rmtree(self.dir, ignore_errors=True)
            prune_cache()

    def plan(self, v, a):
        """Read the DASH indexes; when they are there, write the full-length VOD playlist right away (players see the
        whole duration and can start at once). Returns the segment durations, or None (growing EVENT playlist)."""
        segs = None
        if a:
            try:
                vix = dash_index(v)
                if vix:
                    segs, first = group(vix['durs'])
                    try:
                        aix = dash_index(a)
                    except Exception:
                        aix = None
                    self.fmt = (v, a, vix, aix, segs, first)
            except Exception as e:
                print('sidx', self.vid, e, flush=True)
        if segs:
            lines = ['#EXTM3U', '#EXT-X-VERSION:3', '#EXT-X-TARGETDURATION:%d' % math.ceil(max(segs) + 0.5),
                     '#EXT-X-MEDIA-SEQUENCE:0', '#EXT-X-PLAYLIST-TYPE:VOD']
            for i, d in enumerate(segs):
                lines += ['#EXTINF:%.3f,' % d, 's%05d.ts' % i]
            lines.append('#EXT-X-ENDLIST')
            with open(os.path.join(self.dir, 'index.m3u8.tmp'), 'w') as fh:
                fh.write('\n'.join(lines) + '\n')
            os.replace(os.path.join(self.dir, 'index.m3u8.tmp'), os.path.join(self.dir, 'index.m3u8'))
            self.planned = len(segs)
            self.total = sum(segs)
        return segs

    def ffmpeg_cmd(self, fifos, segs):
        # -copyts: keep the original timestamps, so segments made by a Jump download match these exactly
        cmd = ['ffmpeg', '-nostdin', '-loglevel', 'error', '-copyts', '-i', fifos[0]]
        if len(fifos) > 1:
            cmd += ['-i', fifos[1], '-map', '0:v:0', '-map', '1:a:0']
        if segs:
            cuts, t = [], 0.0
            for d in segs[:-1]:
                t += d
                cuts.append('%.3f' % (t - 0.05))   # cut at the keyframe that starts the next segment
            return cmd + ['-c', 'copy', '-f', 'segment', '-segment_format', 'mpegts', '-segment_times', ','.join(cuts),
                          '-segment_list', os.path.join(self.dir, 'list.csv'), '-segment_list_type', 'csv',
                          os.path.join(self.dir, 's%05d.ts')]
        return cmd + ['-c', 'copy', '-f', 'hls', '-hls_time', '6', '-hls_list_size', '0',
                      '-hls_playlist_type', 'event', '-hls_segment_filename', os.path.join(self.dir, 's%05d.ts'),
                      os.path.join(self.dir, 'index.m3u8')]

    def finish(self, rc, err):
        """Final state after ffmpeg has exited."""
        if self.stop:
            self.state = 'stopped'
        elif rc == 0 and not self.err:
            if self.planned:
                n = self.segments()
                if n != self.planned:
                    print('segment count mismatch', self.vid, n, self.planned, flush=True)
            open(os.path.join(self.dir, 'done'), 'w').close()
            self.state = 'done'
        else:
            self.state = 'error'
            self.err = self.err or err.strip()[-300:] or 'ffmpeg exited with %s' % rc
            if '403' in self.err:
                yt.forget_info(self.vid)

    def reap(self, fifos):
        """ffmpeg must not outlive run(): after an exception it would stay blocked on its FIFOs."""
        p = self.proc
        if p:
            self.kill()
            try:
                p.wait(10)
            except Exception as e:
                log('ffmpeg wait', self.vid, e)
            try:
                if p.stderr:
                    p.stderr.close()
            except Exception:
                pass
        close_fifos(fifos)
        for f in fifos:
            try:
                os.unlink(f)
            except OSError:
                pass

    def kill(self):
        p = self.proc
        if p and p.poll() is None:
            try:
                p.kill()
            except Exception:
                pass

    def segments(self):
        try:
            return sum(1 for n in os.listdir(self.dir) if n.endswith('.ts'))
        except OSError:
            return 0

    def ready_time(self):
        """How many seconds from the start are already downloaded and playable."""
        if self.state == 'done':
            return self.total or 0.0
        if self.planned:
            end = 0.0
            try:
                with open(os.path.join(self.dir, 'list.csv')) as fh:
                    for line in fh:
                        parts = line.strip().split(',')
                        if len(parts) >= 3:
                            end = max(end, float(parts[2]))
            except (OSError, ValueError):
                pass
            return end
        return max(0, self.segments() - 1) * 6.0

    # -- seeking far ahead: a second download from that point
    def main_next(self):
        """Index of the first segment the sequential download has not finished yet."""
        return len(csv_names(os.path.join(self.dir, 'list.csv'))) if self.planned else self.segments()

    def seg_path(self, name):
        """Path of a finished segment (sequential download or jump download), else None."""
        if self.ready(name):
            return os.path.join(self.dir, name)
        jp = self.jump
        if jp and name in csv_names(os.path.join(jp.dir, 'list.csv')):
            jp.limit = max(jp.limit, int(name[1:6]) + JUMP_AHEAD)   # playback continues there: keep ahead of it
            return os.path.join(jp.dir, name)
        return None

    def want(self, name):
        """A segment was requested and is not ready: if it is far ahead of the download, start a jump there."""
        if not self.fmt or self.state != 'running' or not self.fmt[3]:
            return
        k = int(name[1:6])
        if k - self.main_next() < 6:            # less than ~40 s ahead: the sequential download is close
            return
        with self.jlock:
            jp = self.jump
            if jp and not jp.stop and jp.start <= k <= jp.next() + 6:
                jp.limit = max(jp.limit, k + JUMP_AHEAD)
                return                          # the current jump covers it
            self.stop_jump()
            self.jump = Jump(self, k)

    def stop_jump(self):
        jp = self.jump
        if jp:
            jp.stop = True
            jp.kill()
            self.jump = None

    def ready(self, name):
        """Is segment `name` completely written?"""
        if self.state == 'done':
            return True
        if self.planned:
            try:
                with open(os.path.join(self.dir, 'list.csv')) as fh:
                    return any(line.split(',', 1)[0] == name for line in fh)
            except OSError:
                return False
        n = int(name[1:6])
        return os.path.exists(os.path.join(self.dir, 's%05d.ts' % (n + 1)))


class Jump:
    """Download from segment `start` onwards (video and audio from the fragments covering it, after the init
    header), remux into the same numbered segments in <job>/jump/. Ends when the sequential download catches up."""
    def __init__(self, job, start):
        self.job, self.start = job, start
        self.dir = os.path.join(job.dir, 'jump')
        self.stop, self.err, self.proc = False, '', None
        self.limit = start + JUMP_AHEAD      # make segments up to here; requests move it forward
        threading.Thread(target=self.run, daemon=True).start()

    def kill(self):
        p = self.proc
        if p and p.poll() is None:
            try:
                p.kill()
            except Exception:
                pass

    def hold(self):
        return self.next() > self.limit

    def next(self):
        names = csv_names(os.path.join(self.dir, 'list.csv'))
        return max([int(n[1:6]) for n in names] or [self.start - 1]) + 1

    def run(self):
        job = self.job
        v, a, vix, aix, segs, first = job.fmt
        k = self.start
        shutil.rmtree(self.dir, ignore_errors=True)
        os.makedirs(self.dir)
        fifos = [os.path.join(self.dir, 'v.fifo'), os.path.join(self.dir, 'a.fifo')]
        for p in fifos:
            os.mkfifo(p)
        try:
            fv = first[k]
            t0 = vix['starts'][fv]
            voff = vix['anchor'] + sum(vix['sizes'][:fv])
            fa = max([i for i, st in enumerate(aix['starts']) if st <= t0 + 0.001] or [0])
            aoff = aix['anchor'] + sum(aix['sizes'][:fa])
            cuts, t = [], 0.0
            for d in segs[:-1]:
                t += d
                cuts.append(t - 0.05)
            cmd = ['ffmpeg', '-nostdin', '-loglevel', 'error', '-copyts', '-i', fifos[0], '-copyts', '-i', fifos[1],
                   # -ss drops the audio before the jump point; output -ss also shifts timestamps, -output_ts_offset undoes it
                   '-map', '0:v:0', '-map', '1:a:0', '-c', 'copy', '-ss', '%.3f' % max(0, t0 - 0.05),
                   '-output_ts_offset', '%.3f' % max(0, t0 - 0.05),
                   '-f', 'segment', '-segment_format', 'mpegts', '-segment_start_number', str(k),
                   # segment_times is indexed by the absolute segment number (segment_start_number counts too)
                   '-segment_times', ','.join('%.3f' % c for c in cuts) or '999999',
                   '-segment_list', os.path.join(self.dir, 'list.csv'), '-segment_list_type', 'csv',
                   os.path.join(self.dir, 's%05d.ts')]
            self.proc = subprocess.Popen(cmd, stderr=subprocess.PIPE)
            ts = [threading.Thread(target=pump, args=(self, v, fifos[0], voff, vix['init']), daemon=True),
                  threading.Thread(target=pump, args=(self, a, fifos[1], aoff, aix['init']), daemon=True)]
            for t_ in ts:
                t_.start()
            threading.Thread(target=self.watch, daemon=True).start()
            err = self.proc.stderr.read().decode('utf-8', 'replace')
            self.proc.wait()
            if err.strip() and not self.stop:
                print('jump', job.vid, k, err.strip()[-200:], flush=True)
        except Exception as e:
            print('jump', job.vid, k, e, flush=True)
        finally:
            close_fifos(fifos)
            for p in fifos:
                try:
                    os.unlink(p)
                except OSError:
                    pass

    def watch(self):
        """Stop when the sequential download has reached what this one has made (it then serves the rest)."""
        while not self.stop and self.proc and self.proc.poll() is None:
            time.sleep(2)
            if self.job.state != 'running' or self.job.main_next() >= self.next():
                self.stop = True
                self.kill()


def cached(vid, q):
    d = jdir(vid, q)
    if os.path.exists(os.path.join(d, 'done')):
        try:
            os.utime(os.path.join(d, 'done'))
        except OSError:
            pass
        return d
    return None


def start(vid, q):
    """Return a Job (running or finished) or the cache dir path for (vid, q)."""
    with jlock:
        j = jobs.get((vid, q))
        if j and j.state in ('starting', 'running', 'done'):
            j.touched = time.time()
            return j
        d = cached(vid, q)
        if d:
            return d
        active = [x for x in jobs.values() if x.state in ('starting', 'running')]
        if len(active) >= MAX_ACTIVE:
            old = min([x for x in active if not x.keep] or active, key=lambda x: x.touched)
            old.stop = True
            old.kill()
        for k in [k for k, x in jobs.items() if x.state in ('done', 'error', 'stopped') and time.time() - x.touched > 600]:
            del jobs[k]
        j = jobs[(vid, q)] = Job(vid, q)
        return j


def prep(vid, q):
    """Get the next video ready ahead (autoplay, near the end of the one playing): like start(), but only into a free
    slot, it never stops another download. Not played within 2 minutes, it stops and is removed (Job.watchdog)."""
    with jlock:
        j = jobs.get((vid, q))
        if j and j.state in ('starting', 'running', 'done'):
            return j
        if cached(vid, q):
            return None
        if len([x for x in jobs.values() if x.state in ('starting', 'running')]) >= MAX_ACTIVE:
            return None
        j = jobs[(vid, q)] = Job(vid, q)
        return j


def wait_ready(j, timeout=45):
    """Wait until playback can start: finished, or a few segments ready (then the playlist grows)."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        if j.state in ('done', 'error', 'stopped'):
            return
        if j.planned:
            return
        n = j.segments()
        # Short wait for completion first: a finished playlist plays as ordinary VOD.
        if n >= 3 and time.time() - t0 > 6:
            return
        if n >= 2 and os.path.exists(os.path.join(j.dir, 'index.m3u8')) and time.time() - t0 > 10:
            return
        time.sleep(0.25)


def prune_cache():
    try:
        ds = []
        total = 0
        for n in os.listdir(CACHE):
            p = os.path.join(CACHE, n)
            if not os.path.isdir(p):
                continue
            sz = sum(os.path.getsize(os.path.join(p, f)) for f in os.listdir(p) if not f.endswith('.fifo'))
            done = os.path.join(p, 'done')
            ds.append((os.path.getmtime(done) if os.path.exists(done) else time.time(), sz, p, os.path.exists(done)))
            total += sz
        active = {j.dir for j in list(jobs.values()) if j.state in ('starting', 'running')}
        for mt, sz, p, done in sorted(ds):
            if not done and p not in active:      # leftovers of a restart/crash
                shutil.rmtree(p, ignore_errors=True)
                total -= sz
                continue
            if done and CACHE_DAYS and time.time() - mt > CACHE_DAYS * 86400:   # not watched for a long time
                shutil.rmtree(p, ignore_errors=True)
                total -= sz
                continue
            if total <= CACHE_BYTES:
                continue
            if done:
                shutil.rmtree(p, ignore_errors=True)
                total -= sz
    except OSError:
        pass


def prune_loop():
    while True:
        prune_cache()
        time.sleep(3600)


threading.Thread(target=prune_loop, daemon=True).start()


def clear_cache():
    with jlock:
        for j in jobs.values():
            j.stop = True
            j.kill()
        jobs.clear()
    shutil.rmtree(CACHE, ignore_errors=True)
    os.makedirs(CACHE, exist_ok=True)
    _lx['t'] = 0


def cache_size():
    total = 0
    for root, _, files in os.walk(CACHE):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


_lx = {'t': 0, 'v': (set(), set())}


def local_sets():
    """(video ids finished in the cache, video ids saved on the server); re-read at most every 5 s."""
    if time.time() - _lx['t'] > 5:
        c = set()
        try:
            for n in os.listdir(CACHE):
                if '-' in n and os.path.exists(os.path.join(CACHE, n, 'done')):
                    c.add(n.rsplit('-', 1)[0])
        except OSError:
            pass
        sv = set()
        try:
            sv = {n for n in os.listdir(SAVED) if os.path.exists(os.path.join(SAVED, n, 'done'))}
        except OSError:
            pass
        _lx['v'], _lx['t'] = (c, sv), time.time()
    return _lx['v']


def cached_list():
    """Finished videos in the cache, newest first: [{id, q, size, ts, meta}] (one entry per video, all qualities summed)."""
    out = {}
    for n in os.listdir(CACHE):
        p = os.path.join(CACHE, n)
        done = os.path.join(p, 'done')
        if '-' not in n or not os.path.exists(done):
            continue
        vid, q = n.rsplit('-', 1)
        sz = dir_size(p)
        meta = {}
        try:
            with open(os.path.join(p, 'meta.json')) as fh:
                meta = json.load(fh)
        except Exception:
            pass
        e = out.setdefault(vid, {'id': vid, 'q': [], 'size': 0, 'ts': 0, 'meta': {}})
        e['q'].append(q)
        e['size'] += sz
        e['ts'] = max(e['ts'], os.path.getmtime(done))
        e['meta'] = e['meta'] or meta
    return sorted(out.values(), key=lambda e: -e['ts'])


def set_meta(vid, meta):
    for n in os.listdir(CACHE):
        if '-' in n and n.rsplit('-', 1)[0] == vid:
            write_meta(os.path.join(CACHE, n), meta)


def remove_cached(vid):
    """Delete every cached quality of a video (saved copies are separate hard links and stay)."""
    with jlock:
        for k in [k for k in jobs if k[0] == vid]:
            jobs[k].stop = True
            jobs[k].kill()
            del jobs[k]
    for n in os.listdir(CACHE):
        if '-' in n and n.rsplit('-', 1)[0] == vid:
            shutil.rmtree(os.path.join(CACHE, n), ignore_errors=True)
    _lx['t'] = 0


# ---------------------------------------------------------------- saved videos and MP4 files
SAVED = os.path.join(os.path.dirname(CACHE.rstrip('/')), 'saved')
os.makedirs(SAVED, exist_ok=True)


def saved_dir(vid):
    d = os.path.join(SAVED, vid)
    return d if os.path.exists(os.path.join(d, 'done')) else None


_save_locks = {}      # vid -> lock: one save / removal of a video's saved copy at a time


def _save_lock(vid):
    with jlock:
        return _save_locks.setdefault(vid, threading.Lock())


def save_copy(vid, src):
    """Keep a finished video outside the cache (hard links: no extra space, survives cache cleanup).
    The new copy is built aside and swapped in, so an older copy keeps playing until then."""
    dst = os.path.join(SAVED, vid)
    tmp, old = dst + '.tmp', dst + '.old'
    with _save_lock(vid):
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        try:
            for n in os.listdir(src):
                if n.endswith(('.ts', '.m3u8')) or n in ('done', 'meta.json'):
                    try:
                        os.link(os.path.join(src, n), os.path.join(tmp, n))
                    except OSError:
                        shutil.copy2(os.path.join(src, n), os.path.join(tmp, n))
            shutil.rmtree(old, ignore_errors=True)
            if os.path.exists(dst):
                os.rename(dst, old)
            os.replace(tmp, dst)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        shutil.rmtree(old, ignore_errors=True)
    _lx['t'] = 0
    return dst


def save_when_done(j, vid):
    """Wait for a download, then keep it (save_copy). False (logged) if it was stopped, failed, took too long,
    or the copy failed."""
    j.keep = True
    try:
        if not j.done_ev.wait(SAVE_WAIT):
            log('save', vid, 'download not finished in %d s' % SAVE_WAIT)
            return False
        if j.state != 'done':
            log('save', vid, 'download ended:', j.state, j.err)
            return False
        save_copy(vid, j.dir)
        return True
    except Exception:
        log('save', vid, traceback.format_exc())
        return False


def remove_saved(vid):
    with _save_lock(vid):
        shutil.rmtree(os.path.join(SAVED, vid), ignore_errors=True)
    _lx['t'] = 0


_mp4_locks = {}
_mp4_busy = {}        # dir -> start time of an MP4 remux in progress


def mp4_file(d):
    """MP4 (moov at the front) remuxed from the HLS segments of a finished video; built once, kept next to them."""
    out = os.path.join(d, 'video.mp4')
    if os.path.exists(out):
        return out
    with jlock:
        lk = _mp4_locks.setdefault(d, threading.Lock())
    with lk:
        if os.path.exists(out):
            return out
        tmp = os.path.join(d, 'video.tmp.mp4')
        _mp4_busy[d] = time.time()
        try:
            subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-y', '-allowed_extensions', 'ALL',
                            '-i', os.path.join(d, 'index.m3u8'), '-c', 'copy', '-bsf:a', 'aac_adtstoasc',
                            '-movflags', '+faststart', tmp], check=True, timeout=1800)
        except BaseException:
            try:
                os.unlink(tmp)        # a partial file would be served or counted as progress later
            except OSError:
                pass
            raise
        finally:
            _mp4_busy.pop(d, None)
        os.replace(tmp, out)
    return out


def dir_size(d):
    total = 0
    for root, _, files in os.walk(d):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def _meta(d):
    try:
        with open(os.path.join(d, 'meta.json')) as fh:
            return json.load(fh)
    except Exception:
        return {}


def activity():
    """What the server is doing in the background, for the header indicator."""
    out = []
    now = time.time()
    for (vid, q), j in list(jobs.items()):
        if j.state not in ('starting', 'running'):
            continue
        e = {'kind': 'dl', 'id': vid, 'q': q, 'state': j.state, 'meta': _meta(j.dir), 'keep': j.keep,
             'watching': j.used and now - j.touched < 30, 'done': round(j.ready_time(), 1), 'total': round(j.total, 1)}
        jp = j.jump
        if jp and j.fmt and not jp.stop:
            segs = j.fmt[4]
            e['jump_from'] = round(sum(segs[:jp.start]), 1)
            e['jump_t'] = round(sum(segs[:jp.next()]), 1)
        out.append(e)
    for d, t0 in list(_mp4_busy.items()):
        n = os.path.basename(d.rstrip('/'))
        vid = n.rsplit('-', 1)[0] if d.startswith(CACHE) else n
        try:
            have = os.path.getsize(os.path.join(d, 'video.tmp.mp4'))
        except OSError:
            have = 0
        want = sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d) if f.endswith('.ts')) or 1
        out.append({'kind': 'mp4', 'id': vid, 'meta': _meta(d), 'pct': min(99, int(have * 100 / want)), 'since': int(now - t0)})
    return out


def stop_job(vid, q):
    with jlock:
        j = jobs.get((vid, q))
        if j and j.state in ('starting', 'running'):
            j.stop = True
            j.kill()
