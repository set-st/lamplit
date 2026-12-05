"""Video jobs: download YouTube DASH streams in byte-range chunks (fast, not throttled) and remux them with
ffmpeg (no re-encoding) into HLS that old iOS plays natively. Finished videos stay in a size-limited cache."""
import math, os, shutil, struct, subprocess, threading, time, urllib.request

import yt

CACHE = os.environ.get('TUBE_CACHE', '/data/cache')
CACHE_BYTES = float(os.environ.get('TUBE_CACHE_GB', '20')) * 1e9
CACHE_DAYS = float(os.environ.get('TUBE_CACHE_DAYS', '30'))
MAX_ACTIVE = int(os.environ.get('TUBE_MAX_JOBS', '3'))
CHUNK = 4 << 20

jobs = {}
jlock = threading.Lock()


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


def keyframe_times(f):
    """Read the DASH index (sidx box) at the start of a YouTube stream: subsegment durations, each starting
    with a keyframe. Returns the list of segment boundary times or None."""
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
            o = 12 + (8 if ver == 0 else 16)
            count = struct.unpack('>H', b[o + 2:o + 4])[0]
            o += 4
            durs = []
            for i in range(count):
                _, dur, sap = struct.unpack('>III', b[o + i * 12:o + i * 12 + 12])
                durs.append(dur / timescale)
            if not durs or not timescale:
                return None
            return durs
        if typ in (b'moof', b'mdat'):
            return None
        pos += size
    return None


def group(durs, target=6.0):
    """Merge DASH subsegments into HLS segments of about `target` seconds."""
    segs, cur = [], 0.0
    for d in durs:
        cur += d
        if cur >= target:
            segs.append(cur)
            cur = 0.0
    if cur > 0:
        if segs and cur < 1.0:
            segs[-1] += cur
        else:
            segs.append(cur)
    return segs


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
        threading.Thread(target=self.run, daemon=True).start()
        threading.Thread(target=self.watchdog, daemon=True).start()

    def watchdog(self):
        """Opening a video page starts the download; stop it if nobody plays the video (2 min)
        or the viewer has gone (no segment requests for 10 min)."""
        while self.state in ('starting', 'running'):
            time.sleep(10)
            idle = time.time() - self.touched
            if (not self.used and idle > 120) or idle > 600:
                self.stop = True
                self.kill()
                return

    # -- download one stream into a FIFO, chunk by chunk
    def pump(self, f, path):
        url, size = f['url'], f.get('filesize') or 0
        hdr = dict(f.get('http_headers') or {})
        pos = 0
        # Some stream URLs only become valid a few seconds after extraction ("sleep as required by the site").
        wait = (f.get('available_at') or 0) - time.time()
        if 0 < wait < 30:
            time.sleep(wait + 0.5)
        try:
            with open(path, 'wb', buffering=0) as out:
                while not self.stop:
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
            if not self.stop:
                self.err = self.err or 'download: %s' % e
                self.kill()

    def run(self):
        try:
            info = yt.stream_info(self.vid)
            v, a, h, hs = yt.pick_formats(info, self.q)
            if not v:
                raise RuntimeError('no H.264 stream for this video')
            self.height, self.heights = h, hs
            if os.path.isdir(self.dir):
                shutil.rmtree(self.dir, ignore_errors=True)
            os.makedirs(self.dir)
            segs = None
            if a:
                try:
                    durs = keyframe_times(v)
                    segs = group(durs) if durs else None
                except Exception as e:
                    print('sidx', self.vid, e, flush=True)
            if segs:
                # Full-length VOD playlist right away: players see the whole duration and can start at once.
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
            fifos = []
            for name in ('v', 'a') if a else ('v',):
                p = os.path.join(self.dir, name + '.fifo')
                os.mkfifo(p)
                fifos.append(p)
            cmd = ['ffmpeg', '-nostdin', '-loglevel', 'error', '-i', fifos[0]]
            if a:
                cmd += ['-i', fifos[1], '-map', '0:v:0', '-map', '1:a:0']
            if segs:
                cuts, t = [], 0.0
                for d in segs[:-1]:
                    t += d
                    cuts.append('%.3f' % (t - 0.05))   # cut at the keyframe that starts the next segment
                cmd += ['-c', 'copy', '-f', 'segment', '-segment_format', 'mpegts', '-segment_times', ','.join(cuts),
                        '-segment_list', os.path.join(self.dir, 'list.csv'), '-segment_list_type', 'csv',
                        os.path.join(self.dir, 's%05d.ts')]
            else:
                cmd += ['-c', 'copy', '-f', 'hls', '-hls_time', '6', '-hls_list_size', '0',
                        '-hls_playlist_type', 'event', '-hls_segment_filename', os.path.join(self.dir, 's%05d.ts'),
                        os.path.join(self.dir, 'index.m3u8')]
            self.proc = subprocess.Popen(cmd, stderr=subprocess.PIPE)
            self.state = 'running'
            ts = [threading.Thread(target=self.pump, args=(v, fifos[0]), daemon=True)]
            if a:
                ts.append(threading.Thread(target=self.pump, args=(a, fifos[1]), daemon=True))
            for t in ts:
                t.start()
            if self.stop:          # stopped while starting
                self.kill()
            err = self.proc.stderr.read().decode('utf-8', 'replace')
            rc = self.proc.wait()
            for p in fifos:  # unblock a writer still waiting in open() if ffmpeg never opened its input
                try:
                    os.close(os.open(p, os.O_RDONLY | os.O_NONBLOCK))
                except OSError:
                    pass
            for t in ts:
                t.join(5)
            for p in fifos:
                try:
                    os.unlink(p)
                except OSError:
                    pass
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
        except Exception as e:
            self.state, self.err = 'error', str(e)[:300]
            yt.forget_info(self.vid)
        finally:
            self.done_ev.set()
            if self.state in ('stopped', 'error'):
                shutil.rmtree(self.dir, ignore_errors=True)
            prune_cache()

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
            old = min(active, key=lambda x: x.touched)
            old.stop = True
            old.kill()
        for k in [k for k, x in jobs.items() if x.state in ('done', 'error', 'stopped') and time.time() - x.touched > 600]:
            del jobs[k]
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


def cache_size():
    total = 0
    for root, _, files in os.walk(CACHE):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


# ---------------------------------------------------------------- saved videos and MP4 files
SAVED = os.path.join(os.path.dirname(CACHE.rstrip('/')), 'saved')
os.makedirs(SAVED, exist_ok=True)


def saved_dir(vid):
    d = os.path.join(SAVED, vid)
    return d if os.path.exists(os.path.join(d, 'done')) else None


def save_copy(vid, src):
    """Keep a finished video outside the cache (hard links: no extra space, survives cache cleanup)."""
    dst = os.path.join(SAVED, vid)
    tmp = dst + '.tmp'
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    for n in os.listdir(src):
        if n.endswith(('.ts', '.m3u8')) or n == 'done':
            try:
                os.link(os.path.join(src, n), os.path.join(tmp, n))
            except OSError:
                shutil.copy2(os.path.join(src, n), os.path.join(tmp, n))
    shutil.rmtree(dst, ignore_errors=True)
    os.replace(tmp, dst)
    return dst


def save_when_done(j, vid):
    j.done_ev.wait()
    if j.state == 'done':
        save_copy(vid, j.dir)


def remove_saved(vid):
    shutil.rmtree(os.path.join(SAVED, vid), ignore_errors=True)


_mp4_locks = {}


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
        subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-y', '-allowed_extensions', 'ALL',
                        '-i', os.path.join(d, 'index.m3u8'), '-c', 'copy', '-bsf:a', 'aac_adtstoasc',
                        '-movflags', '+faststart', tmp], check=True, timeout=1800)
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
