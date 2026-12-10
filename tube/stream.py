"""Video jobs: download YouTube DASH streams in byte-range chunks (fast, not throttled) and remux them with
ffmpeg (no re-encoding) into HLS that old iOS plays natively. Finished videos stay in the cache (cache.py)."""
import math, os, shutil, struct, subprocess, threading, time, urllib.request

import cache, yt
from cache import jdir, log, write_meta

MAX_ACTIVE = int(os.environ.get('TUBE_MAX_JOBS', '3'))
CHUNK = 4 << 20
JUMP_AHEAD = 100        # a jump download stays at most ~10 minutes (100 segments) ahead of playback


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


def _wait_available(f):
    """Some stream URLs only become valid a few seconds after extraction ("sleep as required by the site")."""
    wait = (f.get('available_at') or 0) - time.time()
    if 0 < wait < 30:
        time.sleep(wait + 0.5)


def _fetch(url, hdr, pos, end):
    """Bytes pos..end of a stream, retried; b'' past its end (HTTP 416)."""
    for attempt in range(4):
        try:
            h = dict(hdr)
            h['Range'] = 'bytes=%d-%d' % (pos, end)
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 416:
                return b''
            if attempt == 3:
                raise
            if e.code == 403:
                time.sleep(3)
        except Exception:
            if attempt == 3:
                raise
        time.sleep(1 + attempt)


def _copy_chunks(ctl, out, url, hdr, size, pos):
    """Write the stream from offset `pos` into `out` chunk by chunk until its end or ctl.stop."""
    while not ctl.stop:
        while getattr(ctl, 'hold', None) and ctl.hold() and not ctl.stop:
            time.sleep(0.5)               # a Jump waits until playback gets closer
        end = pos + CHUNK - 1
        if size:
            end = min(end, size - 1)
            if pos >= size:
                break
        data = _fetch(url, hdr, pos, end)
        if not data:
            break
        out.write(data)
        pos += len(data)
        if not size and len(data) < end - (pos - len(data)) + 1:
            break


def pump(ctl, f, path, start=0, prefix=b''):
    """Download one stream in byte-range chunks into a FIFO: `prefix` first, then the file from offset `start`.
    `ctl` has .stop, .err and .kill() (a Job or a Jump)."""
    url, size = f['url'], f.get('filesize') or 0
    hdr = dict(f.get('http_headers') or {})
    _wait_available(f)
    try:
        with open(path, 'wb', buffering=0) as out:
            if prefix:
                out.write(prefix)
            _copy_chunks(ctl, out, url, hdr, size, start)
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


class _Remux:
    """What a Job and a Jump share: an ffmpeg process (self.proc) fed through FIFOs in self.dir by pump() threads."""
    proc = None

    def kill(self):
        p = self.proc
        if p and p.poll() is None:
            try:
                p.kill()
            except Exception:
                pass

    def make_fifos(self, names, fifos):
        """Create <dir>/<name>.fifo for every name, appending each path to `fifos` as soon as it exists."""
        for name in names:
            p = os.path.join(self.dir, name + '.fifo')
            os.mkfifo(p)
            fifos.append(p)

    @staticmethod
    def drop_fifos(fifos):
        close_fifos(fifos)
        for p in fifos:
            try:
                os.unlink(p)
            except OSError:
                pass

    def start_pumps(self, specs):
        """One pump() thread per (format, fifo[, start, prefix]); all created first, then started."""
        ts = [threading.Thread(target=pump, args=(self,) + tuple(a), daemon=True) for a in specs]
        for t in ts:
            t.start()
        return ts


class Job(_Remux):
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
            v, a = self.prepare()
            segs = self.plan(v, a)
            self.make_fifos(('v', 'a') if a else ('v',), fifos)
            self.proc = subprocess.Popen(self.ffmpeg_cmd(fifos, segs), stderr=subprocess.PIPE)
            self.state = 'running'
            ts = self.start_pumps([(v, fifos[0])] + ([(a, fifos[1])] if a else []))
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
            self.cleanup(fifos)

    def prepare(self):
        """Pick the formats, make an empty folder with meta.json. Returns (video format, audio format or None)."""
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
        return v, a

    def cleanup(self, fifos):
        self.reap(fifos)
        self.stop_jump()
        shutil.rmtree(os.path.join(self.dir, 'jump'), ignore_errors=True)
        self.done_ev.set()
        if self.state in ('stopped', 'error'):
            shutil.rmtree(self.dir, ignore_errors=True)
        cache.prune_cache()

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
        self.drop_fifos(fifos)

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


class Jump(_Remux):
    """Download from segment `start` onwards (video and audio from the fragments covering it, after the init
    header), remux into the same numbered segments in <job>/jump/. Ends when the sequential download catches up."""
    def __init__(self, job, start):
        self.job, self.start = job, start
        self.dir = os.path.join(job.dir, 'jump')
        self.stop, self.err, self.proc = False, '', None
        self.limit = start + JUMP_AHEAD      # make segments up to here; requests move it forward
        threading.Thread(target=self.run, daemon=True).start()

    def hold(self):
        return self.next() > self.limit

    def next(self):
        names = csv_names(os.path.join(self.dir, 'list.csv'))
        return max([int(n[1:6]) for n in names] or [self.start - 1]) + 1

    def run(self):
        job, k = self.job, self.start
        shutil.rmtree(self.dir, ignore_errors=True)
        os.makedirs(self.dir)
        fifos = []
        self.make_fifos(('v', 'a'), fifos)
        try:
            v, a, vix, aix = job.fmt[:4]
            cmd, voff, aoff = self.ffmpeg_cmd(fifos)
            self.proc = subprocess.Popen(cmd, stderr=subprocess.PIPE)
            self.start_pumps([(v, fifos[0], voff, vix['init']), (a, fifos[1], aoff, aix['init'])])
            threading.Thread(target=self.watch, daemon=True).start()
            err = self.proc.stderr.read().decode('utf-8', 'replace')
            self.proc.wait()
            if err.strip() and not self.stop:
                print('jump', job.vid, k, err.strip()[-200:], flush=True)
        except Exception as e:
            print('jump', job.vid, k, e, flush=True)
        finally:
            self.drop_fifos(fifos)

    def ffmpeg_cmd(self, fifos):
        """The ffmpeg command for segments from self.start on, and the byte offsets of the video / audio fragments
        that cover its start."""
        v, a, vix, aix, segs, first = self.job.fmt
        k = self.start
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
        return cmd, voff, aoff

    def watch(self):
        """Stop when the sequential download has reached what this one has made (it then serves the rest)."""
        while not self.stop and self.proc and self.proc.poll() is None:
            time.sleep(2)
            if self.job.state != 'running' or self.job.main_next() >= self.next():
                self.stop = True
                self.kill()


def start(vid, q):
    """Return a Job (running or finished) or the cache dir path for (vid, q)."""
    jobs = cache.jobs
    with cache.jlock:
        j = jobs.get((vid, q))
        if j and j.state in ('starting', 'running', 'done'):
            j.touched = time.time()
            return j
        d = cache.cached(vid, q)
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
    jobs = cache.jobs
    with cache.jlock:
        j = jobs.get((vid, q))
        if j and j.state in ('starting', 'running', 'done'):
            return j
        if cache.cached(vid, q):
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


def jump_span(j):
    """(start, end) in seconds of a running jump download of job j, or None."""
    jp = j.jump
    if jp and j.fmt and not jp.stop:
        segs = j.fmt[4]
        return round(sum(segs[:jp.start]), 1), round(sum(segs[:jp.next()]), 1)
    return None


def activity():
    """What the server is doing in the background, for the header indicator."""
    out = []
    now = time.time()
    for (vid, q), j in list(cache.jobs.items()):
        if j.state not in ('starting', 'running'):
            continue
        e = {'kind': 'dl', 'id': vid, 'q': q, 'state': j.state, 'meta': cache.read_meta(j.dir), 'keep': j.keep,
             'watching': j.used and now - j.touched < 30, 'done': round(j.ready_time(), 1), 'total': round(j.total, 1)}
        span = jump_span(j)
        if span:
            e['jump_from'], e['jump_t'] = span
        out.append(e)
    return out + cache.mp4_activity(now)


def stop_job(vid, q):
    with cache.jlock:
        j = cache.jobs.get((vid, q))
        if j and j.state in ('starting', 'running'):
            j.stop = True
            j.kill()
