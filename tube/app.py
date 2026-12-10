#!/usr/bin/env python3
"""Light Tube: a YouTube client for old browsers (iOS 8 Safari and up).
Pages are rendered on the server; video is remuxed to HLS (H.264 + AAC) that old iOS plays natively.

How the HTML is made (every page comes from templates/, Jinja2; Python builds no page markup):
- templates/base.html is the frame (header, page data window.D, scripts). A page template extends it and fills its body:
  {% extends 'base.html' %}{% block body %}...{% endblock %}; Python renders it with page(s, title, 'area/name.html',
  active, data, **values). A page's own scripts go into {% block scripts %} (after app.js).
- One folder per area: home/ (home, feeds), search/, channels/ (channel, channel list, subscriptions), playlist/,
  watch/ (the video page, its macros.html: controls, download / save buttons, "in the playlist" box, comments; the MP4
  download page), library/ (library, lists, history), settings/, profiles/ ("who is watching"). parts/cards.html holds
  the cards, grids, "More", section titles, the channel strip and the toggle buttons; parts/common.html the linkified
  text, the bare error page and the background tasks panel. The header and the avatar come from shared/ui.html and the
  common styles from base.css, both in shared/ (mounted at /shared): the same files for Movies, Music and Tube.
- static/: app.css (Tube's own styles, after base.css), app.js (every page), player.js, inpl.js, ytpl.js (the video page),
  served as static/<name>?v=<content hash>, gzipped, cached for a year.
- Globals in every template and macro: t(key) (the text in the visitor's language, by REQ.s, set for every request),
  icon (the SVG icons), P (the URL prefix), static(name) (a static file's URL).
- Python computes (YouTube data, the profile's lists, progress, which marks) and passes plain values: cards() prepares
  videos / channels / playlists for the card macro. Autoescape is on: never pass pre-escaped text. |safe only for
  trusted HTML: icons, the JSON blob, the video description made by yt.video_page(); labels with entities are Markup.
- Parts sent alone (the next cards of a grid, comments, "in the playlist", the activity panel) come from a macro:
  macros(name).macro(...) returns Markup; frag() sends it.

The code: app.py (this file: the HTTP server, the GET routing tables, startup), common.py (paths, REQ, settings cookie,
formatting, R), texts.py (interface texts), store.py (profiles), ui.py (templates, static files, cards, page()),
account.py (YouTube account, subscriptions, cookies), playlists.py, pages_*.py (page handlers p_*), api.py (API: GET
handlers g_*, POST handlers post_*), media_routes.py (thumbnails, HLS, captions), stream.py (downloads), cache.py (videos
on disk), yt.py (YouTube)."""
import gzip, os, re, sys, threading, time, traceback, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import api, media_routes, store, yt
from account import acc, fill_channels
from common import P, PORT, REQ, R, _safe, notfound, pool, redirect, settings
from pages_channels import p_channel, p_channels, p_playlist, p_subs
from pages_home import p_feed, p_home, p_search, p_ytfeed
from pages_library import p_library, p_list, p_settings, p_who
from pages_watch import p_comments, p_download, p_related, p_watch
from store import pick_user
from ui import CTYPE, HLSJS, IMAGES, STATIC, macros


# ================================================================ static files: handler(h, s, qs, *URL parts)
def g_hlsjs(h, s, qs):
    """hls.js (Apache-2.0, vendor/) for browsers without native HLS (Firefox); sent gzip-compressed."""
    if not HLSJS:
        raise notfound()
    if 'gzip' in (h.headers.get('Accept-Encoding') or ''):
        raise R(200, HLSJS, 'application/javascript', {'Content-Encoding': 'gzip', 'Cache-Control': 'max-age=604800'})
    raise R(200, gzip.decompress(HLSJS), 'application/javascript', {'Cache-Control': 'max-age=604800'})


def g_image(name):
    def handler(h, s, qs):
        raise R(200, IMAGES[name], 'image/png', {'Cache-Control': 'max-age=604800'})
    return handler


def g_static(h, s, qs, name):
    """Styles and scripts: the URL carries their hash, so they are cached for good."""
    if name not in STATIC:
        raise notfound()
    b, gz, _ = STATIC[name]
    hd = {'Cache-Control': 'public, max-age=31536000', 'Vary': 'Accept-Encoding'}
    if 'gzip' in (h.headers.get('Accept-Encoding') or ''):
        b, hd['Content-Encoding'] = gz, 'gzip'
    raise R(200, b, CTYPE.get(os.path.splitext(name)[1], 'application/octet-stream'), hd)


# ================================================================ GET routing
# exact paths (after /tube/): handler(h, s, qs)
GET = {'who': p_who, 'api/use': api.g_use, '': p_home, 'search': p_search, 'watch': p_watch, 'playlist': p_playlist,
       'related': p_related, 'comments': p_comments, 'feed': p_feed, 'channels': p_channels, 'subs': p_subs,
       'library': p_library, 'settings': p_settings, 'export.csv': api.g_export, 'hls.min.js': g_hlsjs,
       'img': media_routes.g_img, 'seg': media_routes.g_seg, 'api/subs': api.g_subs, 'api/inpl': api.g_inpl,
       'api/ytpl': api.g_ytpl, 'api/sugg': api.g_sugg, 'api/ready': api.g_ready, 'api/activity': api.g_activity,
       'api/status': api.g_status}
GET.update({name: g_image(name) for name in IMAGES})

# path prefixes: handler(h, s, qs, the rest of the path)
PREFIXES = (('shorts/', lambda h, s, qs, vid: redirect(P + 'watch?v=' + vid)),
            ('channel/', p_channel),
            ('@', lambda h, s, qs, rest: p_channel(h, s, qs, '@' + rest)),
            ('yt/', p_ytfeed),
            ('list/', p_list))

# path patterns: handler(h, s, qs, *groups)
PATTERNS = tuple((re.compile(rx), fn) for rx, fn in (
    (r'^static/([\w.-]+)$', g_static),
    (r'^vi/([\w-]{11})/(mq|hq)$', media_routes.g_thumb),
    (r'^chimg/(UC[\w-]{22})$', media_routes.g_chimg),
    (r'^hls/([\w-]{11})/(\d+)/(index\.m3u8|s\d{5}\.ts)$', media_routes.g_hls),
    (r'^live/([\w-]{11})(\.m3u8|/v\.m3u8|/a\.m3u8)$', media_routes.g_live),
    (r'^subs/([\w-]{11})/([\w-]+)\.vtt$', media_routes.g_vtt),
    (r'^dl/([\w-]{11})/(\d+)\.mp4$', lambda h, s, qs, vid, q: p_download(h, s, qs, vid, int(q))),
    (r'^saved/([\w-]{11})/(index\.m3u8|s\d{5}\.ts)$', media_routes.g_saved)))

# pages that first ask who is watching when several profiles exist and none is chosen on this device
WHO_PAGES = ('', 'subs', 'library', 'feed', 'settings', 'channels')
WHO_PREFIXES = ('watch', 'search', 'channel', 'playlist', 'list/', 'yt/')


def route(h, path, qs, s):
    if not path.startswith(P):
        raise redirect(P)
    p = path[len(P):]
    if not REQ.chosen and (p in WHO_PAGES or p.startswith(WHO_PREFIXES)) and not qs.get('frag'):
        raise redirect(P + 'who')          # several profiles: ask who is watching on this device
    if p in GET:
        return GET[p](h, s, qs)
    for prefix, fn in PREFIXES:
        if p.startswith(prefix):
            return fn(h, s, qs, p[len(prefix):])
    for rx, fn in PATTERNS:
        m = rx.match(p)
        if m:
            return fn(h, s, qs, *m.groups())
    raise notfound()


# ================================================================ HTTP
class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *a):
        pass

    def send(self, code, body, ctype='text/html; charset=utf-8', headers=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if 'Cache-Control' not in (headers or {}):
            self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def begin(self):
        REQ.uid, REQ.chosen = pick_user(self)
        yt.set_ctx(REQ.uid, False)

    def do_GET(self):
        REQ.path = self.path
        self.begin()
        u = urllib.parse.urlparse(self.path)
        path = u.path
        qs = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}
        s = REQ.s = settings(self)     # REQ.s: the language of t() in the templates
        if yt.logged_in():
            acc()
        try:
            out = route(self, path, qs, s)
        except R as r:
            out = r
        except Exception as e:
            traceback.print_exc()
            out = R(500, str(macros('parts/common.html').error('Error: %s' % e, home=True)).encode())
        if out is None:
            return
        if isinstance(out, R):
            self.send(out.code, out.body, out.ctype, out.headers)
        else:
            self.send(200, out)

    def send_file(self, fp, ctype, extra=None):
        size = os.path.getsize(fp)
        rng = self.headers.get('Range')
        a, b = 0, size - 1
        code = 200
        m = re.match(r'bytes=(\d*)-(\d*)', rng or '')
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                a = int(m.group(1))
                b = int(m.group(2)) if m.group(2) else size - 1
            else:
                a = size - int(m.group(2))
            b = min(b, size - 1)
            code = 206
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(b - a + 1))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'max-age=86400')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        if code == 206:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (a, b, size))
        self.end_headers()
        if self.command == 'HEAD':
            return None
        with open(fp, 'rb') as f:
            f.seek(a)
            left = b - a + 1
            while left > 0:
                chunk = f.read(min(65536, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)
        return None

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        p = u.path[len(P):] if u.path.startswith(P) else ''
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            n = -1
        if n < 0:
            self.close_connection = True
            return self.send(400, 'bad Content-Length', 'text/plain')
        if n > api.MAX_BODY:
            self.close_connection = True       # the body is not read
            return self.send(413, 'too large', 'text/plain')
        raw = self.rfile.read(n) if n else b''
        self.begin()
        s = REQ.s = settings(self)
        if yt.logged_in():
            acc()
        fn = api.POST.get(p)
        if not fn:
            return self.send(404, 'not found', 'text/plain')
        f = {k: v[-1] for k, v in urllib.parse.parse_qs(raw.decode('utf-8', 'replace'), keep_blank_values=True).items()}
        try:
            return fn(self, s, f, raw)
        except store.SaveError:
            return self.send(500, api.SAVE_FAILED, 'text/plain; charset=utf-8')
        except Exception as e:
            traceback.print_exc()
            return self.send(500, 'error: %s' % e, 'text/plain; charset=utf-8')


def flusher():
    while True:
        time.sleep(60)
        _safe(store.db.flush, None)


def on_term(*_):
    _safe(store.db.flush, None)       # docker stop: write pending playback positions
    os._exit(0)


def main():
    import signal
    signal.signal(signal.SIGTERM, on_term)
    threading.Thread(target=flusher, daemon=True).start()
    threading.Thread(target=media_routes.prune_img, daemon=True).start()
    pool.submit(fill_channels)
    # warm up yt-dlp (player JS download, JS runtime start) so the first real video starts faster
    pool.submit(_safe, lambda: yt.stream_info('jNQXAC9IVRw'), None)
    srv = ThreadingHTTPServer(('0.0.0.0', PORT), H)
    srv.daemon_threads = True
    print('Tube on :%d' % PORT, flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
