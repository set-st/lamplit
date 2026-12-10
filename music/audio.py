"""Audio and pictures to the browser: files with Range requests, mp3 copies (cached) of what the browser cannot play,
and the radio stations' live streams through us."""
import os, re, subprocess, threading
import lib, radio
from common import MIME, R

_tc_locks = {}
_tc_lock = threading.Lock()


def transcoded(t):
    """An mp3 copy (cached) of a track the browser cannot play as it is (FLAC on old Safari, ALAC, WMA, APE…)."""
    out = os.path.join(lib.CACHE, t['id'] + '.mp3')
    if os.path.exists(out):
        os.utime(out)
        return out
    with _tc_lock:
        lk, n = _tc_locks.get(t['id'], (threading.Lock(), 0))
        _tc_locks[t['id']] = (lk, n + 1)            # how many wait for it: the last one drops the entry
    try:
        with lk:
            if not os.path.exists(out):
                _transcode(lib.path_of(t['path']), out)
    finally:
        with _tc_lock:
            lk, n = _tc_locks[t['id']]
            if n > 1:
                _tc_locks[t['id']] = (lk, n - 1)
            else:
                del _tc_locks[t['id']]
    trim_cache()
    return out if os.path.exists(out) else None


def _transcode(src, out):
    """ffmpeg's mp3 of src into out; only a complete one is kept (a failed or cut short one would be cached forever)."""
    tmp = out + '.tmp.mp3'
    try:
        r = subprocess.run(['ffmpeg', '-y', '-nostdin', '-loglevel', 'error', '-i', src, '-map', '0:a:0', '-codec:a', 'libmp3lame',
                            '-q:a', '2', '-map_metadata', '-1', tmp], capture_output=True, timeout=600)
        if r.returncode == 0 and os.path.exists(tmp):
            os.replace(tmp, out)
            return
        print('music: transcoding %s failed (%s): %s' % (src, r.returncode, r.stderr[-300:].decode('utf-8', 'replace').strip()))
    except (OSError, subprocess.SubprocessError) as e:      # TimeoutExpired too (ffmpeg is killed by run)
        print('music: transcoding %s failed: %r' % (src, e))
    try:
        os.remove(tmp)
    except OSError:
        pass


def trim_cache(limit=2 * 1024 ** 3):
    fs = []
    for n in os.listdir(lib.CACHE):
        fp = os.path.join(lib.CACHE, n)
        try:
            st = os.stat(fp)
            fs.append((st.st_mtime, st.st_size, fp))
        except OSError:
            pass
    total = sum(f[1] for f in fs)
    for _, size, fp in sorted(fs):
        if total <= limit:
            break
        try:
            os.remove(fp)
            total -= size
        except OSError:
            pass


# ---------------------------------------------------------------- serving
def send_file(h, fp, ctype, extra=None):
    """A file to the handler h, with Range requests (seeking)."""
    try:
        size = os.path.getsize(fp)
    except OSError:
        raise R(404, b'')
    a, b, code = 0, size - 1, 200
    m = re.match(r'bytes=(\d*)-(\d*)', h.headers.get('Range') or '')
    if m and (m.group(1) or m.group(2)):
        if m.group(1):
            a = int(m.group(1))
            b = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
        else:
            a = max(0, size - int(m.group(2)))
        if a >= size:
            raise R(416, b'', headers={'Content-Range': 'bytes */%d' % size})
        code = 206
    h.send_response(code)
    h.send_header('Content-Type', ctype)
    h.send_header('Accept-Ranges', 'bytes')
    h.send_header('Content-Length', str(b - a + 1))
    if code == 206:
        h.send_header('Content-Range', 'bytes %d-%d/%d' % (a, b, size))
    for k, v in (extra or {}).items():
        h.send_header(k, v)
    h.end_headers()
    if h.command == 'HEAD':
        return
    with open(fp, 'rb') as fh:
        fh.seek(a)
        left = b - a + 1
        while left > 0:
            chunk = fh.read(min(1 << 18, left))
            if not chunk:
                break
            h.wfile.write(chunk)
            left -= len(chunk)


def send_radio(h, st, mp3, kbps=192):
    """A station's live stream through us: as it comes (MP3 / AAC), or MP3 made by ffmpeg (other codecs, HLS, or
    ?fmt=mp3 for the network devices). Until the listener goes away."""
    proc = up = None
    try:
        if mp3 or radio.needs_mp3(st):
            proc = radio.ffmpeg_mp3(st, kbps)
            src, ct = proc.stdout, 'audio/mpeg'
        else:
            up, ct = radio.open_upstream(st)
            src = up
    except Exception:
        raise R(502, b'the station does not answer')
    h.send_response(200)
    h.send_header('Content-Type', ct)
    h.send_header('Cache-Control', 'no-store')
    h.send_header('Connection', 'close')
    h.end_headers()
    if h.command == 'HEAD':
        return
    try:
        while True:
            b = src.read1(16384) if hasattr(src, 'read1') else src.read(16384)
            if not b:
                break
            h.wfile.write(b)
    except (OSError, ValueError):
        pass
    finally:
        if proc:
            proc.kill()
            proc.wait()
        if up:
            up.close()
        h.close_connection = True


# ---------------------------------------------------------------- the routes (GET art/…, stream/…, radio/…/stream)
def get_art(h, s, qs, kind, i, small):
    fp = lib.art_path(kind, i, bool(small))
    if os.path.exists(fp):
        send_file(h, fp, 'image/jpeg', {'Cache-Control': 'max-age=86400'})
        return
    raise R(404, b'')


def get_stream(h, s, qs, tid):
    t = lib.q1('SELECT * FROM tracks WHERE id=?', (tid,))
    if not t:
        raise R(404, b'')
    fp = lib.path_of(t['path'])
    ext = os.path.splitext(fp)[1].lower()
    if qs.get('mp3') or ext not in MIME or t['codec'] == 'alac':
        fp = transcoded(t)
        if not fp:
            raise R(500, b'transcoding failed')
        ext = '.mp3'
    send_file(h, fp, MIME.get(ext, 'application/octet-stream'), {'Cache-Control': 'max-age=3600'})


def get_radio_stream(h, s, qs, sid):
    st = radio.get(sid)
    if not st:
        raise R(404, b'')
    b = qs.get('b') or ''
    send_radio(h, st, qs.get('fmt') == 'mp3' or b.isdigit(), max(32, min(320, int(b))) if b.isdigit() else 192)
