"""Media endpoints (GET): thumbnails (cached on disk), HLS of the cached / saved / live videos, captions."""
import base64, hashlib, os, re, threading, time, traceback, urllib.error, urllib.parse

import cache, stream, yt
from common import IMG, P, R, img, log_err, notfound, redirect, rm_quiet
from store import U

IMG_HOSTS = ('i.ytimg.com', 'i9.ytimg.com', 'yt3.ggpht.com', 'yt3.googleusercontent.com', 'lh3.googleusercontent.com',
             'i1.ytimg.com', 'i2.ytimg.com', 'i3.ytimg.com', 'i4.ytimg.com')


def fetch_img(url):
    host = urllib.parse.urlparse(url).hostname or ''
    if host not in IMG_HOSTS:
        return None, None
    key = hashlib.sha1(url.encode()).hexdigest()
    p = os.path.join(IMG, key[:2], key)
    if os.path.exists(p):
        with open(p, 'rb') as fh:
            return fh.read(), 'image/jpeg'
    try:
        data = yt.http(url, timeout=15)
    except urllib.error.HTTPError as e:
        if e.code == 404 and '/maxresdefault' not in url:
            return None, None
        return None, None
    except Exception:
        return None, None
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = '%s.%d.tmp' % (p, threading.get_ident())     # two requests for one image do not share a temp file
    try:
        with open(tmp, 'wb') as f:
            f.write(data)
        os.replace(tmp, p)
    finally:
        rm_quiet(tmp)
    return data, 'image/jpeg'


def prune_img():
    while True:
        time.sleep(3600)
        try:
            fs = []
            for root, _, files in os.walk(IMG):
                for f in files:
                    fp = os.path.join(root, f)
                    fs.append((os.path.getatime(fp), fp))
            if len(fs) > 20000:
                for _, fp in sorted(fs)[:len(fs) - 15000]:
                    rm_quiet(fp)
        except Exception:
            log_err('prune_img:', traceback.format_exc())


def live_master(vid, q):
    info = yt.stream_info(vid)
    v, a = yt.live_hls(info, q)
    if not v:
        raise RuntimeError('no live HLS stream')
    out = ['#EXTM3U']
    codecs = (v.get('vcodec') or 'avc1.4D401F') + ',mp4a.40.2'
    res = ',RESOLUTION=%dx%d' % (v['width'], v['height']) if v.get('width') and v.get('height') else ''
    bw = int((v.get('tbr') or 2500) * 1000 + 130000)
    if a:
        out.append('#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="Audio",DEFAULT=YES,AUTOSELECT=YES,URI="%slive/%s/a.m3u8"' % (P, vid))
        out.append('#EXT-X-STREAM-INF:BANDWIDTH=%d,CODECS="%s"%s,AUDIO="aud"' % (bw, codecs, res))
    else:
        out.append('#EXT-X-STREAM-INF:BANDWIDTH=%d,CODECS="%s"%s' % (bw, codecs, res))
    out.append('%slive/%s/v.m3u8' % (P, vid))
    return '\n'.join(out) + '\n'


def live_media(vid, q, kind):
    info = yt.stream_info(vid)
    v, a = yt.live_hls(info, q)
    f = v if kind == 'v' else a
    if not f:
        raise RuntimeError('no live HLS stream')
    text = yt.http(f['url'], timeout=15).decode('utf-8', 'replace')
    out = []
    for line in text.splitlines():
        if line and not line.startswith('#'):
            u = urllib.parse.urljoin(f['url'], line)
            line = P + 'seg?u=' + base64.urlsafe_b64encode(u.encode()).decode()
        out.append(line)
    return '\n'.join(out) + '\n'


def clean_vtt(txt):
    """YouTube's automatic captions as plain cues: they come "rolling" (each cue repeats the previous line, words carry
    their own <00:00:01.234><c>…</c> timings, 10 ms cues bridge them); a browser would show every line twice."""
    out, last = ['WEBVTT', ''], ''
    for block in re.split(r'\n\s*\n', txt.replace('\r\n', '\n')):
        lines = block.strip().split('\n')
        k = next((i for i, l in enumerate(lines) if '-->' in l), None)
        if k is None:
            continue
        m = re.match(r'([\d:.]+)\s+-->\s+([\d:.]+)', lines[k])
        if not m:
            continue
        def sec(t):
            p = [float(x) for x in t.split(':')]
            return p[0] * 3600 + p[1] * 60 + p[2] if len(p) == 3 else p[0] * 60 + p[1]
        if sec(m.group(2)) - sec(m.group(1)) < 0.05:
            continue
        text = [re.sub(r'<[^>]+>', '', l).strip() for l in lines[k + 1:]]
        text = [l for l in text if l and l != last]
        if not text:
            continue
        last = text[-1]
        out += ['%s --> %s' % (m.group(1), m.group(2))] + text + ['']
    return '\n'.join(out)


# ================================================================ GET handlers: (h, s, qs, *URL parts)
def g_thumb(h, s, qs, vid, size):
    data, ct = fetch_img('https://i.ytimg.com/vi/%s/%sdefault.jpg' % (vid, size))
    if not data:
        raise R(404, b'', 'image/jpeg')
    raise R(200, data, ct, {'Cache-Control': 'max-age=86400'})


def g_img(h, s, qs):
    data, ct = fetch_img(qs.get('u', ''))
    if not data:
        raise R(404, b'', 'image/jpeg')
    raise R(200, data, ct, {'Cache-Control': 'max-age=86400'})


def g_chimg(h, s, qs, cid):
    x = U()['subs'].get(cid, {})
    if x.get('thumb'):
        raise redirect(img(x['thumb']))
    raise R(404, b'', 'image/jpeg')


def g_live(h, s, qs, vid, kind):
    try:
        txt_ = live_master(vid, int(s['q'])) if kind == '.m3u8' else live_media(vid, int(s['q']), kind[1])
    except Exception as e:
        yt.forget_info(vid)
        raise R(502, str(e).encode(), 'text/plain')
    raise R(200, txt_.encode(), 'application/vnd.apple.mpegurl')


def g_seg(h, s, qs):
    """A live stream's segment, fetched from YouTube."""
    try:
        u = base64.urlsafe_b64decode(qs.get('u', '').encode()).decode()
    except Exception:
        raise notfound()
    if not (urllib.parse.urlparse(u).hostname or '').endswith(('.googlevideo.com', '.youtube.com')):
        raise notfound()
    data = yt.http(u, timeout=30)
    raise R(200, data, 'video/mp2t', {'Cache-Control': 'max-age=60'})


def g_vtt(h, s, qs, vid, lang):
    info = yt.stream_info(vid)
    for t in yt.subtitle_tracks(info, lang):
        if t['l'] == lang:
            data = yt.http(t['url'])
            if t['auto']:
                data = clean_vtt(data.decode('utf-8', 'replace')).encode()
            raise R(200, data, 'text/vtt; charset=utf-8', {'Cache-Control': 'max-age=3600'})
    raise notfound()


def g_saved(h, s, qs, vid, name):
    d = cache.saved_dir(vid)
    if not d:
        raise notfound()
    fp = os.path.join(d, name)
    if name == 'index.m3u8':
        raise R(200, open(fp, 'rb').read(), 'application/vnd.apple.mpegurl')
    if not os.path.exists(fp):
        raise notfound()
    return h.send_file(fp, 'video/mp2t')


def _job_segment(h, j, name):
    """A segment of a running download: wait for it (starting a jump download when it is far ahead)."""
    j.touched, j.used = time.time(), True
    t0 = time.time()
    fp = j.seg_path(name)
    if not fp:
        j.want(name)                  # far ahead of the download: start downloading from there
    while not fp and j.state in ('starting', 'running') and time.time() - t0 < 100:
        time.sleep(0.25)
        fp = j.seg_path(name)
    return fp


def g_hls(h, s, qs, vid, q, name):
    q = int(q)
    if q not in (360, 480, 720, 1080):
        raise notfound()
    d = cache.cached(vid, q)
    if not d:
        j = stream.start(vid, q)
        if isinstance(j, str):
            d = j
        else:
            if name == 'index.m3u8':
                stream.wait_ready(j)
                if j.state == 'error':
                    raise R(502, j.err.encode(), 'text/plain')
            else:
                fp = _job_segment(h, j, name)
                if fp:
                    return h.send_file(fp, 'video/mp2t')
            j.touched = time.time()
            d = j.dir
    fp = os.path.join(d, name)
    if name == 'index.m3u8':
        try:
            t = open(fp).read()
        except OSError:
            raise R(503, b'not ready', 'text/plain')
        raise R(200, t.encode(), 'application/vnd.apple.mpegurl', {'Cache-Control': 'no-cache'})
    if not os.path.exists(fp):
        raise notfound()
    return h.send_file(fp, 'video/mp2t')
