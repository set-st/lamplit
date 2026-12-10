"""Transcoding to HLS on demand.

The playlist is built at once from the duration: equal 6-second segments. ffmpeg encodes from the requested segment
with key frames forced exactly at every 6 s, so every run (from the start or from a seek position) cuts the same
segments with the same timestamps. A request for a segment that the running encoder will not reach soon restarts it
there. The encoder is paused (SIGSTOP) when it is far ahead of the viewer and killed when nobody asks for segments."""
import math, os, re, shutil, signal, subprocess, threading, time
import lib

DEFAULT_CACHE = os.path.join(lib.DATA, 'cache')


def cache_dir():
    """Folder for transcoded segments: Settings (lib.CFG['cache_dir']) or /data/cache. A chosen folder that cannot be
    written now (the host folder is mounted read-only, a share is down) falls back to /data/cache."""
    d = lib.CFG.get('cache_dir') or DEFAULT_CACHE
    if d != DEFAULT_CACHE and not (os.path.isdir(d) and os.access(d, os.W_OK | os.X_OK)):
        d = DEFAULT_CACHE
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


def writable(d):
    """The folder exists (or can be made) and a file can be written in it (os.access alone misses some mounts)."""
    try:
        os.makedirs(d, exist_ok=True)
        if not os.access(d, os.W_OK | os.X_OK):
            return False
        t = os.path.join(d, '.write-test-%d' % threading.get_ident())
        with open(t, 'w') as fh:
            fh.write('x')
        os.unlink(t)
        return True
    except OSError:
        return False


SEG_DIR = re.compile(r'^\w{12}-\d+-a\d+$')     # our segment folders; nothing else in a cache folder is touched
SEG = 6.0
HW_DECODE = ('h264', 'mpeg2video', 'vc1')   # what the Haswell GPU decodes (8-bit 4:2:0); HEVC stays on the CPU
AHEAD = 30                 # segments the encoder may run ahead of the viewer (3 min)
MAX_JOBS = int(os.environ.get('MEDIA_MAX_TRANSCODES', '2'))
VAAPI_DEV = os.environ.get('MEDIA_VAAPI', '/dev/dri/renderD128')
PRESETS = {1080: 5000, 720: 2800, 480: 1400, 360: 800}      # height: video kbit/s

HW = {'vaapi': False}


def detect_hw():
    """Use the GPU encoder (VA-API H.264) when it works, else libx264."""
    if os.environ.get('MEDIA_HWACCEL', 'auto') == 'off' or not os.path.exists(VAAPI_DEV):
        return
    try:
        r = subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-vaapi_device', VAAPI_DEV, '-f', 'lavfi', '-i',
                            'testsrc=size=320x240:rate=25', '-t', '1', '-vf', 'format=nv12,hwupload', '-c:v', 'h264_vaapi',
                            '-f', 'null', '-'], capture_output=True, timeout=30)
        HW['vaapi'] = r.returncode == 0
        if r.returncode:
            print('VA-API not usable:', r.stderr.decode(errors='replace')[-300:], flush=True)
    except Exception as e:
        print('VA-API check failed', e, flush=True)


def qualities(f):
    """Transcode sizes for a file: its own height (unless a standard size is that already, within 16 px) and the
    standard ones below it. A 720x400 file: 400p and 360p, not only 360p."""
    h = f['h'] or 0
    qs = [x for x in sorted(PRESETS, reverse=True) if x <= h + 16]
    if h and h <= 1080 + 16 and all(abs(h - x) > 16 for x in qs):
        qs.append(h - h % 2)
        qs.sort(reverse=True)
    return qs or [480]


def nsegs(dur):
    return max(1, int(math.ceil(dur / SEG - 0.01)))


def playlist(f):
    n = nsegs(f['dur'])
    lines = ['#EXTM3U', '#EXT-X-VERSION:3', '#EXT-X-TARGETDURATION:%d' % int(SEG + 1), '#EXT-X-MEDIA-SEQUENCE:0',
             '#EXT-X-PLAYLIST-TYPE:VOD']
    for k in range(n):
        d = SEG if k < n - 1 else max(0.1, f['dur'] - SEG * (n - 1))
        lines += ['#EXTINF:%.3f,' % d, 's%05d.ts' % k]
    lines.append('#EXT-X-ENDLIST')
    return '\n'.join(lines) + '\n'


jobs = {}
jlock = threading.RLock()        # re-entered: the watchdog holds it while pace() may restart an encoder


class Job:
    """One viewer (a player tab: 'sess') of one video in one quality and audio track. Segments are shared by all
    viewers of that video/quality/track (same folder); each viewer may have its own encoder for its own position."""
    def __init__(self, f, q, a, sess='-'):
        self.f, self.q, self.a, self.sess = dict(f), q, a, sess
        self.key = (f['id'], q, a, sess)
        self.dir = os.path.join(cache_dir(), '%s-%d-a%d' % (f['id'], q, a))
        self.runpl = os.path.join(self.dir, 'run-%s.m3u8' % sess)
        os.makedirs(self.dir, exist_ok=True)
        self.proc, self.start, self.last_req, self.touched, self.paused = None, 0, 0, time.time(), False
        self.lock = threading.Lock()
        self.err = ''
        self.hwdec = HW['vaapi'] and (f['vcodec'] or '') in HW_DECODE and (f['pixfmt'] or '') in ('yuv420p', 'yuvj420p')

    def seg(self, k):
        return os.path.join(self.dir, 's%05d.ts' % k)

    def have(self, k):
        return os.path.exists(self.seg(k))

    def produced(self):
        """Last segment written by this viewer's own encoder run (its playlist lists them)."""
        try:
            with open(self.runpl) as fh:
                got = re.findall(r'^s(\d{5})\.ts$', fh.read(), re.M)
        except OSError:
            got = []
        return max(self.start - 1, int(got[-1]) if got else -1)

    def covers(self, k):
        """This encoder is running and will reach segment k within a few seconds."""
        return bool(self.alive()) and not self.paused and self.start <= k <= self.produced() + 4

    def others(self):
        return [j for j in list(jobs.values()) if j is not self and j.dir == self.dir]

    def alive(self):
        return self.proc and self.proc.poll() is None

    def run_from(self, k):
        self.kill()
        with jlock:          # the limit of encoders at once counts every viewer's encoder
            live = [x for x in jobs.values() if x is not self and x.alive()]
            while len(live) >= MAX_JOBS:
                old = min(live, key=lambda x: x.touched)
                old.kill()
                live.remove(old)
        try:
            os.unlink(self.runpl)
        except OSError:
            pass
        f = self.f
        t = k * SEG
        h = self.q
        w = int(round(h * (f['dar'] or 16 / 9) / 2)) * 2
        kb = PRESETS.get(h) or max(500, int(2800 * h / 720))
        audio = (lib.json.loads(f['tracks'] or '{}').get('audio') or [])
        cmd = ['ffmpeg', '-nostdin', '-loglevel', 'error']
        if self.hwdec:       # decode on the GPU too: frames stay in video memory, the CPU only demuxes
            cmd += ['-hwaccel', 'vaapi', '-hwaccel_device', VAAPI_DEV, '-hwaccel_output_format', 'vaapi']
        elif HW['vaapi']:
            cmd += ['-vaapi_device', VAAPI_DEV]
        cmd += ['-ss', '%.3f' % t, '-i', lib.abspath(f['path']), '-map', '0:v:0']
        if audio:
            cmd += ['-map', '0:a:%d' % min(self.a, len(audio) - 1)]
        cmd += ['-sn', '-dn', '-map_metadata', '-1', '-map_chapters', '-1']
        if self.hwdec:
            cmd += ['-vf', 'scale_vaapi=w=%d:h=%d:format=nv12' % (w, h), '-c:v', 'h264_vaapi', '-profile:v', 'high']
        elif HW['vaapi']:
            cmd += ['-vf', 'format=nv12,hwupload,scale_vaapi=w=%d:h=%d' % (w, h), '-c:v', 'h264_vaapi', '-profile:v', 'high']
        else:
            cmd += ['-vf', 'scale=%d:%d,setsar=1,format=yuv420p' % (w, h), '-c:v', 'libx264', '-preset', 'veryfast',
                    '-profile:v', 'high']
        cmd += ['-level', '41', '-b:v', '%dk' % kb, '-maxrate', '%dk' % int(kb * 1.5), '-bufsize', '%dk' % (kb * 2),
                '-force_key_frames', 'expr:gte(t,n_forced*%g)' % SEG]
        if audio:
            cmd += ['-c:a', 'aac', '-ac', '2', '-ar', '48000', '-b:a', '160k']
        cmd += ['-output_ts_offset', '%.3f' % t, '-f', 'hls', '-hls_time', '%g' % SEG, '-hls_list_size', '0',
                '-hls_flags', 'temp_file+independent_segments', '-hls_segment_type', 'mpegts', '-start_number', str(k),
                '-hls_segment_filename', os.path.join(self.dir, 's%05d.ts'), self.runpl]
        self.start, self.paused, self.err = k, False, ''
        self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        threading.Thread(target=self._errs, args=(self.proc,), daemon=True).start()

    def _errs(self, p):
        e = p.stderr.read().decode(errors='replace').strip()
        p.wait()
        if e and p.returncode not in (0, -9, -15):
            if self.hwdec:               # the GPU could not decode this file: retry with decoding on the CPU
                self.hwdec = False
                print('hw decode failed, CPU decode', self.key, e[-200:], flush=True)
                return
            self.err = e[-300:]
            print('ffmpeg', self.key, self.err, flush=True)

    def kill(self):
        p = self.proc
        if p and p.poll() is None:
            try:
                p.send_signal(signal.SIGCONT)
                p.kill()
                p.wait(5)
            except Exception:
                pass
        self.proc = None
        if any(j.alive() for j in self.others()):
            return                              # another viewer's encoder may be writing a .tmp here
        for n in os.listdir(self.dir):          # half-written segment of the killed run
            if n.endswith('.tmp'):
                try:
                    os.unlink(os.path.join(self.dir, n))
                except OSError:
                    pass

    def _ensure(self, k):
        """Make sure some encoder is about to produce segment k: ours, another viewer's, or a new run of ours."""
        if self.covers(k) or (self.alive() and self.paused and self.start <= k <= self.produced() + 4):
            return
        if any(j.covers(k) for j in self.others()):
            if self.alive() and not (self.start <= k <= self.produced() + 4):
                self.kill()                         # ours is elsewhere and useless now
            return
        self.run_from(k)

    def pace(self):
        """Pause the encoder when it is far ahead of the viewer, continue when the viewer comes closer."""
        p = self.proc
        if not p or p.poll() is not None:
            return
        pos = self.produced()
        if not self.paused and self.have(pos + 1) and self.have(pos + 2):
            # ran into segments that already exist (made earlier or by another viewer): jump over them,
            # or stop if the rest is there, someone else is making it, or it is not needed yet
            n, m = nsegs(self.f['dur']), pos + 1
            while m < n and self.have(m):
                m += 1
            if m >= n or m - self.last_req > AHEAD or any(j.covers(m) for j in self.others()):
                self.kill()
            else:
                self.run_from(m)
            return
        self.throttle()

    def starving(self):
        """Someone else is waiting for a segment this encoder is not about to make."""
        return any(w is not self and not (self.start <= k <= self.produced() + 4) for w, k in list(WAITING.items()))

    def throttle(self):
        """SIGSTOP when far ahead of the viewer, or when another viewer waits and ours has a buffer
        (the NAS gives ~7-11 MB/s, so a waiting start must not share it); SIGCONT otherwise."""
        p = self.proc
        if not p or p.poll() is not None:
            return
        ahead = self.produced() - self.last_req
        hold = ahead > AHEAD or (ahead >= YIELD_AHEAD and self.starving())
        if not self.paused and hold:
            p.send_signal(signal.SIGSTOP)
            self.paused = True
        elif self.paused and not hold and ahead < AHEAD - 5:
            p.send_signal(signal.SIGCONT)
            self.paused = False

    def get(self, k, timeout=90):
        """Path of segment k, starting/restarting the encoder when needed; None on timeout or error."""
        with self.lock:
            self.touched = time.time()
            self.last_req = k
            if self.have(k):
                # playing from segments made earlier: start encoding a few segments before they run out
                n, m = nsegs(self.f['dur']), k + 1
                while m < n and m <= k + 5 and self.have(m):
                    m += 1
                if m < n and m <= k + 5 and not self.err:
                    self._ensure(m)
                self.pace()
                return self.seg(k)
            self._ensure(k)
            self.pace()
        WAITING[self] = k
        throttle_all()
        try:
            return self._wait(k, timeout)
        finally:
            WAITING.pop(self, None)
            throttle_all()

    def _wait(self, k, timeout):
        t0, chk = time.time(), time.time()
        while time.time() - t0 < timeout:
            if self.have(k):
                return self.seg(k)
            if time.time() - chk > 1:             # the encoder we were waiting for may have paused or stopped
                chk = time.time()
                with self.lock:
                    if not self.have(k) and not self.err:
                        self._ensure(k)
            if not self.alive() and not any(j.covers(k) for j in self.others()):
                if self.have(k):
                    return self.seg(k)
                if self.err:
                    return None
                with self.lock:              # finished before k (end of file) or died: try once from k
                    if not self.alive() and not self.have(k):
                        if time.time() - t0 > 10:
                            return None
                        self.run_from(k)
            time.sleep(0.15)
        return None


WAITING = {}         # job -> segment its viewer is waiting for right now
YIELD_AHEAD = 4      # an encoder with at least this many segments (24 s) of buffer pauses for a waiting viewer


def throttle_all():
    for j in list(jobs.values()):
        j.throttle()


def job(f, q, a, sess='-'):
    with jlock:
        key = (f['id'], q, a, sess)
        j = jobs.get(key)
        if not j:
            # other qualities/tracks of the same video by the same viewer are dropped at once
            for k2 in [k2 for k2 in jobs if k2[0] == f['id'] and k2[3] == sess]:
                jobs[k2].kill()
                del jobs[k2]
            j = jobs[key] = Job(f, q, a, sess)
        return j


def stop(fid, sess):
    """The viewer left the built-in player (external player, closed tab): stop its encoders now, not after IDLE_STOP."""
    with jlock:
        for k in [k for k in jobs if k[0] == fid and k[3] == sess]:
            jobs[k].kill()
            del jobs[k]


def compat_cmd(f, a, t):
    """One continuous MPEG-TS stream for external players that choke on the original (Dolby sound) or on our HLS:
    H.264 8-bit video is copied as is (no quality loss, hardly any CPU), anything else is encoded to H.264 on the
    GPU at up to 1080p; the sound becomes stereo AAC. Starts at t seconds; no seeking inside (no Range)."""
    audio = (lib.json.loads(f['tracks'] or '{}').get('audio') or [])
    copy = (f['vcodec'] or '') == 'h264' and (f['pixfmt'] or '') in ('yuv420p', 'yuvj420p')
    cmd = ['ffmpeg', '-nostdin', '-loglevel', 'error']
    hwdec = not copy and HW['vaapi'] and (f['vcodec'] or '') in HW_DECODE and (f['pixfmt'] or '') in ('yuv420p', 'yuvj420p')
    if hwdec:
        cmd += ['-hwaccel', 'vaapi', '-hwaccel_device', VAAPI_DEV, '-hwaccel_output_format', 'vaapi']
    elif not copy and HW['vaapi']:
        cmd += ['-vaapi_device', VAAPI_DEV]
    if t > 0:          # copied video starts at the keyframe before t: the sound starts there too (no silent gap)
        cmd += ['-ss', '%.3f' % t] + (['-noaccurate_seek'] if copy else [])

    cmd += ['-i', lib.abspath(f['path']), '-map', '0:v:0']
    if audio:
        cmd += ['-map', '0:a:%d' % min(a, len(audio) - 1)]
    cmd += ['-sn', '-dn', '-map_metadata', '-1', '-map_chapters', '-1']
    if copy:
        cmd += ['-c:v', 'copy']
    else:
        h = min(1080, f['h'] or 1080)
        w = int(round(h * (f['dar'] or 16 / 9) / 2)) * 2
        kb = PRESETS.get(h) or max(500, int(2800 * h / 720))
        if hwdec:
            cmd += ['-vf', 'scale_vaapi=w=%d:h=%d:format=nv12' % (w, h), '-c:v', 'h264_vaapi']
        elif HW['vaapi']:
            cmd += ['-vf', 'format=nv12,hwupload,scale_vaapi=w=%d:h=%d' % (w, h), '-c:v', 'h264_vaapi']
        else:
            cmd += ['-vf', 'scale=%d:%d,setsar=1,format=yuv420p' % (w, h), '-c:v', 'libx264', '-preset', 'veryfast']
        cmd += ['-profile:v', 'high', '-level', '41', '-b:v', '%dk' % kb, '-maxrate', '%dk' % int(kb * 1.5),
                '-bufsize', '%dk' % (kb * 2), '-g', '96']
    if audio:
        cmd += ['-c:a', 'aac', '-ac', '2', '-ar', '48000', '-b:a', '192k']
    # timestamps start exactly at t (copied video really starts at the keyframe before it, a few seconds early):
    # byte offset and time stay proportional, so a player seeking by bytes finds its spot in a few requests
    return cmd + ['-output_ts_offset', '%.3f' % t, '-f', 'mpegts', '-muxdelay', '0', '-muxpreload', '0', 'pipe:1']


class CompatStream:
    """One running remux (compat_cmd) and a window of its output, addressed by the byte offsets of the stream the
    player sees. Requests close to it (a player reading on, re-opening a bit further, probing while it seeks) are
    served from the window instead of starting ffmpeg again; the byte stream stays the same for all of them."""
    WINDOW = 24 << 20       # bytes kept behind the newest read position
    AHEAD = 24 << 20        # bytes produced ahead of it before ffmpeg is held back

    def __init__(self, f, a, off, size):
        self.f, self.a, self.size = f, a, size
        dur = max(1.0, f['dur'] or 1.0)
        self.base = self.end = self.hi = off
        self.buf = bytearray()
        self.eof = False
        self.used = time.time()
        self.cv = threading.Condition()
        self.proc = subprocess.Popen(compat_cmd(f, a, min(dur - 1, off * dur / size)), stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        out = self.proc.stdout
        while True:
            with self.cv:
                while not self.eof and self.end - self.hi > self.AHEAD:
                    self.cv.wait(5)
                if self.eof:
                    return
            chunk = out.read(1 << 16)
            with self.cv:
                if not chunk:
                    self.eof = True
                else:
                    self.buf += chunk
                    self.end += len(chunk)
                    cut = (self.hi - self.WINDOW) - self.base
                    if cut > (4 << 20):
                        del self.buf[:cut]
                        self.base += cut
                self.cv.notify_all()

    def near(self, off):
        return self.base <= off <= self.end + (2 << 20) and not (self.eof and off >= self.end)

    def read(self, off, n, timeout=60):
        """Bytes at off (waits for them); b'' at the end of the stream; None if off has left the window."""
        with self.cv:
            self.used = time.time()
            if off > self.hi:
                self.hi = off
                self.cv.notify_all()
            t0 = time.time()
            while off >= self.end and not self.eof:
                if time.time() - t0 > timeout:
                    return b''
                self.cv.wait(1)
            if off < self.base:
                return None
            if off >= self.end:
                return b''
            i = off - self.base
            data = bytes(self.buf[i:i + n])
            if off + len(data) > self.hi:
                self.hi = off + len(data)
                self.cv.notify_all()
            return data

    def kill(self):
        with self.cv:
            self.eof = True
            self.cv.notify_all()
        try:
            self.proc.kill()
            self.proc.wait(5)
        except Exception:
            pass


compat_streams = []
clock = threading.Lock()


def compat_stream(f, a, off, size):
    with clock:
        for st in compat_streams:
            if st.f['id'] == f['id'] and st.a == a and st.near(off):
                st.used = time.time()
                return st
        mine = [st for st in compat_streams if st.f['id'] == f['id'] and st.a == a]
        if len(mine) >= 3:                       # a seeking player leaves old ones behind
            old = min(mine, key=lambda x: x.used)
            old.kill()
            compat_streams.remove(old)
        st = CompatStream(f, a, off, size)
        compat_streams.append(st)
        return st


def compat_reaper():
    while True:
        time.sleep(5)
        with clock:
            for st in list(compat_streams):
                if time.time() - st.used > 30:
                    st.kill()
                    compat_streams.remove(st)


def compat_ids():
    return {st.f['id'] for st in list(compat_streams) if not st.eof}


def compat_size(f):
    """The size the remuxed stream claims (players need one to seek): the copied video's share of the file plus
    192 kb/s sound, or the encoder's bit rate; TS packets add about 4%."""
    dur = max(1.0, f['dur'] or 1.0)
    audio = (lib.json.loads(f['tracks'] or '{}').get('audio') or [])
    if (f['vcodec'] or '') == 'h264' and (f['pixfmt'] or '') in ('yuv420p', 'yuvj420p'):
        kbps = (f['size'] or 0) * 8 / 1000 / dur - 448 * len(audio)      # the original sound tracks, roughly
        kbps = max(kbps, 500)
    else:
        h = min(1080, f['h'] or 1080)
        kbps = PRESETS.get(h) or max(500, int(2800 * h / 720))
    return int((kbps + (192 if audio else 0)) * 1000 / 8 * dur * 1.04)


IDLE_STOP = 180     # seconds without segment requests before an encoder is stopped (viewer paused or left)
DONE_STOP = 120     # the same once the end of the video is ready


def watchdog():
    while True:
        time.sleep(15)
        with jlock:
            for k, j in list(jobs.items()):
                idle = time.time() - j.touched
                if j.alive():
                    j.pace()
                if idle > IDLE_STOP or (idle > DONE_STOP and not j.paused and j.alive() and j.produced() >= nsegs(j.f['dur']) - 1):
                    j.kill()
                if idle > 3600:
                    del jobs[k]


def busy_ids():
    return {j.f['id'] for j in list(jobs.values()) if j.alive()} | compat_ids()


def activity():
    out = []
    for j in list(jobs.values()):
        if j.alive():
            out.append({'id': j.f['id'], 'path': j.f['path'], 'q': j.q, 'done': j.produced() + 1, 'from': j.start,
                        'total': nsegs(j.f['dur']), 'paused': j.paused, 'watch': j.last_req,
                        'idle': int(time.time() - j.touched), 'left': max(0, int(IDLE_STOP - (time.time() - j.touched)))})
    return out


def seg_dirs(d=None):
    d = d or cache_dir()
    try:
        return [os.path.join(d, n) for n in os.listdir(d) if SEG_DIR.match(n) and os.path.isdir(os.path.join(d, n))]
    except OSError:
        return []


def cache_size_of(p):
    t = 0
    for n in os.listdir(p):
        try:
            t += os.path.getsize(os.path.join(p, n))
        except OSError:
            pass
    return t


def cache_size(d=None):
    t = 0
    for p in seg_dirs(d):
        for n in os.listdir(p):
            try:
                t += os.path.getsize(os.path.join(p, n))
            except OSError:
                pass
    return t


def prune():
    """Drop cached segments of videos not watched for cache_days, then the oldest above cache_gb."""
    days, limit = float(lib.CFG.get('cache_days') or 14), float(lib.CFG.get('cache_gb') or 20) * 1e9
    active = {j.dir for j in jobs.values() if j.alive() or time.time() - j.touched < 600}
    ds = []
    for p in seg_dirs():
        if p in active:
            continue
        try:
            names = os.listdir(p)
            mt = max([os.path.getmtime(os.path.join(p, x)) for x in names] or [os.path.getmtime(p)])
            sz = sum(os.path.getsize(os.path.join(p, x)) for x in names)
        except OSError:
            continue
        ds.append((mt, sz, p))
    total = cache_size()
    for mt, sz, p in sorted(ds):
        if time.time() - mt > days * 86400 or total > limit:
            shutil.rmtree(p, ignore_errors=True)
            total -= sz


def stop_all():
    with jlock:
        for j in jobs.values():
            j.kill()
        jobs.clear()


def clear(d=None):
    """Delete our segment folders (only those) in the cache folder."""
    stop_all()
    for p in seg_dirs(d):
        shutil.rmtree(p, ignore_errors=True)


def move_cache(new):
    """Switch the cache folder: stop encoders, drop the old segments, use the new folder."""
    old = cache_dir()
    clear(old)
    lib.CFG['cache_dir'] = '' if os.path.abspath(new) == DEFAULT_CACHE else os.path.abspath(new)
    lib.save_config()


def prune_loop():
    while True:
        try:
            prune()
        except Exception as e:
            print('prune', e, flush=True)
        time.sleep(3600)


def start():
    detect_hw()
    print('encoder:', 'h264_vaapi' if HW['vaapi'] else 'libx264', flush=True)
    threading.Thread(target=watchdog, daemon=True).start()
    threading.Thread(target=prune_loop, daemon=True).start()
    threading.Thread(target=compat_reaper, daemon=True).start()


# ---------------------------------------------------------------- subtitles
SUBS = os.path.join(lib.DATA, 'subs')
os.makedirs(SUBS, exist_ok=True)
TEXT_SUBS = {'subrip', 'srt', 'ass', 'ssa', 'webvtt', 'mov_text', 'text'}


def external_subs(f):
    """Subtitle files next to the video: same name prefix (Movie.srt, Movie.en.srt, Movie.forced.rus.srt)."""
    stem = os.path.splitext(f['name'])[0]
    out = []
    try:                 # the list comes from the last scan: listing a big folder on the NAS takes seconds
        for n in sorted(r['name'] for r in lib.q('SELECT name FROM subfiles WHERE dir=?', (f['dir'],))):
            b, e = os.path.splitext(n)
            if e.lower() in lib.SUB_EXT and (b == stem or b.startswith(stem + '.') or b.startswith(stem + '_')):
                label = b[len(stem):].strip('._ ') or e[1:].upper()
                out.append({'key': 'x' + lib.fid(n), 'file': n, 'label': label})
    except OSError:
        pass
    return out


def decode_text(b):
    for enc in ('utf-8-sig', 'cp1251', 'latin-1'):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass
    return b.decode('utf-8', 'replace')


def srt_to_vtt(s):
    s = s.replace('\r\n', '\n').replace('\r', '\n')
    s = lib.re.sub(r'(\d\d:\d\d:\d\d),(\d\d\d)', r'\1.\2', s)
    s = lib.re.sub(r'(?m)^\d+\n(?=\d\d:\d\d)', '', s)
    return 'WEBVTT\n\n' + s.strip() + '\n'


_sub_locks = {}


def subtitle(f, key):
    """WebVTT for an external file ('x…') or an embedded text track ('e<n>'); cached."""
    out = os.path.join(SUBS, '%s-%s.vtt' % (f['id'], key))
    if os.path.exists(out):
        return out
    with jlock:
        lk = _sub_locks.setdefault(out, threading.Lock())
    with lk:
        if os.path.exists(out):
            return out
        if key.startswith('x'):
            ext = [x for x in external_subs(f) if x['key'] == key]
            if not ext:
                return None
            src = os.path.join(lib.abspath(f['dir']), ext[0]['file'])
            if src.lower().endswith('.srt'):
                data = srt_to_vtt(decode_text(open(src, 'rb').read())).encode()
            else:
                raw = decode_text(open(src, 'rb').read()).encode()
                r = subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-f', os.path.splitext(src)[1][1:].lower().replace('vtt', 'webvtt'),
                                    '-i', '-', '-f', 'webvtt', '-'], input=raw, capture_output=True, timeout=60)
                data = r.stdout
        else:
            n = int(key[1:])
            r = subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-i', lib.abspath(f['path']), '-map', '0:s:%d' % n,
                                '-f', 'webvtt', '-'], capture_output=True, timeout=600)
            data = r.stdout
        if not data:
            return None
        with open(out + '.tmp', 'wb') as fh:
            fh.write(data)
        os.replace(out + '.tmp', out)
        return out


def clear_subs():
    shutil.rmtree(SUBS, ignore_errors=True)
    os.makedirs(SUBS, exist_ok=True)
