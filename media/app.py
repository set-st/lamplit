"""Local movie and TV library for any browser (down to iOS 8 Safari): folders with preview frames,
direct play when the browser can, on-demand HLS transcoding otherwise, and "open in an external player"."""
import gzip, json, os, re, signal, time, traceback, urllib.parse
from markupsafe import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import colls, episodes, jobs, lib, meta, people, play, web     # all first, as before: modules make their tables on import
from ui import P, settings, db, REQ, pick_user, R
from pages.files import p_files, trs_block, p_new, p_dir
from pages.collections import p_colls, p_colls_find, p_coll
from pages.watch import ensure_probed, p_watch, p_ep_tr
from pages.catalog import p_search, p_series, p_catalog_page, p_genre, p_genres, p_years, suggest as catalog_suggest
from pages.persons import p_person, p_person_tr, p_people
from pages.edit import cands_json, p_edit
from pages.settings import APK, APK_VER, p_settings, p_browse
from pages.profiles import p_who, activity_html
from pages.api import POST


PORT = int(os.environ.get('PORT', '8096'))
HERE = os.path.dirname(os.path.abspath(__file__))


MIME = {'.mp4': 'video/mp4', '.m4v': 'video/mp4', '.mov': 'video/mp4', '.webm': 'video/webm', '.mkv': 'video/x-matroska',
        '.ogv': 'video/ogg', '.avi': 'video/x-msvideo', '.ts': 'video/mp2t', '.m2ts': 'video/mp2t', '.wmv': 'video/x-ms-wmv',
        '.mpg': 'video/mpeg', '.mpeg': 'video/mpeg', '.flv': 'video/x-flv', '.3gp': 'video/3gpp'}


# ================================================================ HTTP
STATIC = {}
for _n, _p in (('icon.png', os.path.join(HERE, 'icon.png')), ('favicon.png', os.path.join(HERE, 'favicon.png')), ('hls.min.js', os.environ.get('HLSJS', '/vendor/hls.min.js'))):
    try:
        STATIC[_n] = open(_p, 'rb').read()
    except OSError:
        pass
HLSJS_GZ = gzip.compress(STATIC['hls.min.js'], 9) if 'hls.min.js' in STATIC else None
PLACEHOLDER = (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 90"><rect width="160" height="90" fill="#222"/>'
               b'<path d="M70 32l24 13-24 13z" fill="#444"/></svg>')


# ---------------------------------------------------------------- GET handlers (h, s, qs, p: the path, m: its match);
# each answers by raising R, or writes the response itself (streams) and returns True
def _json(obj, code=200, headers=None):
    return R(code, json.dumps(obj), 'application/json', headers)


def _file_row(i):
    f = lib.q1('SELECT * FROM files WHERE id=?', (i,))
    if not f:
        raise R(404, 'not found')
    return f


def _page(fn):
    """A page fn(h, s, qs) answered as HTML."""
    return lambda h, s, qs, p, m: h.html(fn(h, s, qs))


def _g_suggest(h, s, qs, p, m):
    raise R(200, json.dumps(catalog_suggest(s, qs.get('q', '')), ensure_ascii=False), 'application/json',
            {'Cache-Control': 'no-store'})


def _g_tmdb_search(h, s, qs, p, m):
    try:
        y = int(qs.get('y') or 0)
    except ValueError:
        y = 0
    try:
        items = meta.search((qs.get('q') or '').strip(), y, qs.get('k', 'movie'), s['lg'])
    except meta.TmdbError as e:
        raise _json({'err': str(e)}, 502)
    raise _json({'items': items})


def _g_tmdb_get(h, s, qs, p, m):
    try:
        d = meta.details(qs.get('k', 'movie'), int(qs.get('id') or 0), s['lg'], int(qs.get('s') or 0) if (qs.get('s') or '').isdigit() else 0,
                         int(qs.get('e') or 0) if (qs.get('e') or '').isdigit() else 0)
    except meta.TmdbError as e:
        raise _json({'err': str(e)}, 502)
    raise _json(d)


def _g_use(h, s, qs, p, m):
    uid = qs.get('u', '')
    if uid in db.idx['users']:
        raise R(303, b'', headers={'Location': P, 'Set-Cookie': 'mu=%s; Path=%s; Max-Age=315360000; SameSite=Lax' % (uid, P)})
    raise R(303, b'', headers={'Location': P + 'who'})


def _g_thumb(h, s, qs, p, m):
    fp = lib.thumb_path(m.group(1))
    if os.path.exists(fp):
        raise R(200, open(fp, 'rb').read(), 'image/jpeg', {'Cache-Control': 'max-age=2592000'})
    raise R(200, PLACEHOLDER, 'image/svg+xml', {'Cache-Control': 'no-store'})


def _g_cand(h, s, qs, p, m):
    fp = jobs.cand_path(m.group(1), int(m.group(2)), int(m.group(3)))
    if os.path.exists(fp):
        raise R(200, open(fp, 'rb').read(), 'image/jpeg', {'Cache-Control': 'max-age=3600'})
    raise R(404, 'no frame')


def _g_cands(h, s, qs, p, m):
    raise R(200, cands_json(qs.get('id', '')), 'application/json')


def _g_thumbs(h, s, qs, p, m):
    ids = [x for x in qs.get('ids', '').split(',') if re.match(r'^\w{12}$', x)][:200]
    rows = lib.q('SELECT id,thumb_t FROM files WHERE thumb=1 AND id IN (%s)' % ','.join('?' * len(ids)), ids) if ids else []
    raise _json({r['id']: int(r['thumb_t'] * 10) for r in rows})


def _g_trs(h, s, qs, p, m):
    ids, html_ = trs_block(s)
    raise _json({'ids': ','.join(ids), 'html': html_})


def _g_ping(h, s, qs, p, m):
    """Older builds of the Android app check a server address with this; with the version of the Android app the
    server offers (their settings screen shows "Update to …")."""
    try:
        apk = open(APK_VER).read().strip() if os.path.exists(APK) else ''
    except OSError:
        apk = ''
    raise _json({'app': 'media-library', 'apk': apk})


def _g_activity(h, s, qs, p, m):
    n = len(play.activity()) + (1 if lib.busy() else 0)
    raise _json({'n': n, 'html': activity_html(s), 'ids': sorted(play.busy_ids())})


def _g_hls(h, s, qs, p, m):
    h.hls(m)           # sends the playlist or a segment itself (errors are raised as R)
    return True


def _g_file(h, s, qs, p, m):
    f = _file_row(m.group(1))
    ext = os.path.splitext(f['name'])[1].lower()
    lib.quiet()
    extra = {'Content-Disposition': "attachment; filename*=UTF-8''%s" % urllib.parse.quote(f['name'])} if qs.get('dl') else {}
    h.send_file(lib.abspath(f['path']), MIME.get(ext, 'application/octet-stream'), extra)
    return True


def _g_compat(h, s, qs, p, m):
    """'In a player (compatible)': one continuous remuxed stream."""
    h.send_compat(_file_row(m.group(1)), int(m.group(2)))
    return True


def _g_m3u(h, s, qs, p, m):
    f = _file_row(m.group(1))
    host = h.headers.get('Host') or 'localhost'
    sch = 'https' if h.headers.get('X-Forwarded-Proto') == 'https' else 'http'     # nginx says how the page came
    url = '%s://%s%sf/%s/%s' % (sch, host, P, f['id'], urllib.parse.quote(f['name']))
    cm = re.match(r'^(\d+)$', qs.get('c', ''))   # "compatible": the remuxed stream of that audio track
    if cm:
        url = '%s://%s%scmp/%s/a%s/%s.ts' % (sch, host, P, f['id'], cm.group(1), urllib.parse.quote(f['id']))
    body = '#EXTM3U\n#EXTINF:%d,%s\n%s\n' % (int(f['dur']), lib.title_of(f['name']), url)
    raise R(200, body.encode(), 'audio/x-mpegurl', {'Content-Disposition': "attachment; filename*=UTF-8''%s.m3u" % urllib.parse.quote(lib.title_of(f['name']))})


def _g_sub(h, s, qs, p, m):
    f = lib.q1('SELECT * FROM files WHERE id=?', (m.group(1),))
    fp = play.subtitle(f, m.group(2)) if f else None
    if not fp:
        raise R(404, 'not found')
    raise R(200, open(fp, 'rb').read(), 'text/vtt; charset=utf-8')


def _g_hlsjs(h, s, qs, p, m):
    if not HLSJS_GZ:
        raise R(404, 'not found')
    if 'gzip' in (h.headers.get('Accept-Encoding') or ''):
        raise R(200, HLSJS_GZ, 'application/javascript', {'Content-Encoding': 'gzip', 'Cache-Control': 'max-age=604800'})
    raise R(200, STATIC['hls.min.js'], 'application/javascript', {'Cache-Control': 'max-age=604800'})


def _g_art(h, s, qs, p, m):
    fp = meta.art_file(m.group(1), '/' + m.group(2))
    if not os.path.exists(fp):
        raise R(404, 'not found')
    raise R(200, open(fp, 'rb').read(), 'image/png' if fp.endswith('.png') else 'image/jpeg', {'Cache-Control': 'max-age=2592000'})


def _g_apk(h, s, qs, p, m):
    if not os.path.exists(APK):
        raise R(404, 'not found')
    raise R(200, open(APK, 'rb').read(), 'application/vnd.android.package-archive',
            {'Content-Disposition': 'attachment; filename="movies-app.apk"', 'Cache-Control': 'no-cache'})


def _g_static(h, s, qs, p, m):
    """Styles and scripts: the URL carries their hash, so they are cached for good."""
    if m.group(1) not in web.STATIC:
        raise R(404, 'not found')
    b, gz, _ = web.STATIC[m.group(1)]
    hd = {'Cache-Control': 'public, max-age=31536000', 'Vary': 'Accept-Encoding'}
    if 'gzip' in (h.headers.get('Accept-Encoding') or ''):
        b, hd['Content-Encoding'] = gz, 'gzip'
    raise R(200, b, web.CTYPE.get(os.path.splitext(m.group(1))[1], 'application/octet-stream'), hd)


def _g_icon(h, s, qs, p, m):
    """Home screen (dark square) / tab (transparent corners)."""
    if p not in STATIC:
        raise R(404, 'not found')
    raise R(200, STATIC[p], 'image/png', {'Cache-Control': 'max-age=604800'})


GET = {      # exact paths
    '': lambda h, s, qs, p, m: h.html(p_catalog_page(h, s, qs, '')),
    'files': _page(p_files), 'search': _page(p_search), 'new': _page(p_new), 'settings': _page(p_settings),
    'series': _page(p_series), 'catalog': _page(p_catalog_page), 'people': _page(p_people), 'colls': _page(p_colls),
    'colls/find': _page(p_colls_find), 'genres': _page(p_genres), 'years': _page(p_years),
    'settings/browse': _page(p_browse), 'who': _page(p_who),
    'api/suggest': _g_suggest, 'api/tmdb_search': _g_tmdb_search, 'api/tmdb_get': _g_tmdb_get, 'api/use': _g_use,
    'api/cands': _g_cands, 'api/thumbs': _g_thumbs, 'api/trs': _g_trs, 'api/ping': _g_ping, 'api/activity': _g_activity,
    'hls.min.js': _g_hlsjs, 'app.apk': _g_apk, 'icon.png': _g_icon, 'favicon.png': _g_icon,
}
GET_RE = [(re.compile(rx), fn) for rx, fn in (      # the rest, by pattern (re.match)
    (r'd/', lambda h, s, qs, p, m: h.html(p_dir(h, s, p[2:].strip('/')))),
    (r'^watch/(\w{12})$', lambda h, s, qs, p, m: h.html(p_watch(h, s, m.group(1), qs))),
    (r'^edit/(\w{12})$', lambda h, s, qs, p, m: h.html(p_edit(h, s, m.group(1), qs))),
    (r'^ep/(\w{12})/tr$', lambda h, s, qs, p, m: h.html(p_ep_tr(h, s, m.group(1), qs))),
    (r'^person/(\d+)/tr$', lambda h, s, qs, p, m: h.html(p_person_tr(h, s, int(m.group(1)), qs))),
    (r'^person/(\d+)$', lambda h, s, qs, p, m: h.html(p_person(h, s, int(m.group(1)), qs))),
    (r'genre/', lambda h, s, qs, p, m: h.html(p_genre(h, s, p[6:], qs))),
    (r'^coll/(\d+)$', lambda h, s, qs, p, m: h.html(p_coll(h, s, int(m.group(1)), qs))),
    (r'^th/(\w{12})\.jpg$', _g_thumb),
    (r'^thc/(\w{12})/(\d+)-(\d+)\.jpg$', _g_cand),
    (r'^hls/(\w{12})/(\d{3,4})/a(\d+)/(?:(\w{1,16})/)?(index\.m3u8|s(\d{5})\.ts)$', _g_hls),
    (r'^f/(\w{12})(/.*)?$', _g_file),
    (r'^cmp/(\w{12})/a(\d+)/[^/]*\.ts$', _g_compat),
    (r'^m3u/(\w{12})\.m3u$', _g_m3u),
    (r'^sub/(\w{12})/([\w]+)\.vtt$', _g_sub),
    (r'^art/(poster|backdrop|profile)/([\w.-]+\.(?:jpg|jpeg|png|webp))$', _g_art),
    (r'^static/([\w.-]+)$', _g_static),
)]


def find_route(p):
    """(handler, match) of a GET path, or (None, None)."""
    if p in GET:
        return GET[p], None
    for rx, fn in GET_RE:
        m = rx.match(p)
        if m:
            return fn, m
    return None, None


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def send(self, code, body=b'', ctype='text/html; charset=utf-8', headers=None):
        body = body if isinstance(body, bytes) else body.encode()
        headers = dict(headers or {})
        # pages and JSON go gzipped to browsers that ask (all do, iOS 8 Safari too): a catalogue page shrinks several times
        if len(body) > 1400 and ctype.split(';')[0] in ('text/html', 'application/json') and 'Content-Encoding' not in headers \
                and 'gzip' in (self.headers.get('Accept-Encoding') or ''):
            body = gzip.compress(body, 5)
            headers.update({'Content-Encoding': 'gzip', 'Vary': 'Accept-Encoding'})
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def begin(self):
        REQ.uid = pick_user(self)
        u = urllib.parse.urlsplit(self.path)
        p = urllib.parse.unquote(u.path)
        if not p.startswith(P):
            raise R(302, b'', headers={'Location': P})
        return p[len(P):], {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            p, qs = self.begin()
            self.route(p, qs)
        except R as r:
            self.send(r.code, r.body, r.ctype, r.headers)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            import traceback
            traceback.print_exc()
            try:
                self.send(500, 'error: %s' % escape(e))
            except Exception:
                pass

    def html(self, h):
        if h is None:
            raise R(404, 'not found')
        raise R(200, h, headers={'Cache-Control': 'no-store'})

    def route(self, p, qs):
        s = settings(self)
        REQ.s = s          # for t() in the templates
        fn, m = find_route(p)
        if fn and fn(self, s, qs, p, m):
            return             # a stream, already sent
        raise R(404, 'not found')

    def hls(self, m):
        f = ensure_probed(lib.q1('SELECT * FROM files WHERE id=?', (m.group(1),)))
        q = int(m.group(2))
        if not f or not f['dur'] or q not in play.qualities(f):
            raise R(404, 'not found')
        a = int(m.group(3))
        if m.group(5) == 'index.m3u8':
            raise R(200, play.playlist(f).encode(), 'application/vnd.apple.mpegurl', {'Cache-Control': 'no-cache'})
        k = int(m.group(6))
        lib.quiet()
        if k >= play.nsegs(f['dur']):
            raise R(404, 'not found')
        fp = play.job(f, q, a, m.group(4) or '-').get(k)      # one job per player tab
        if not fp:
            raise R(503, 'segment not ready', 'text/plain', {'Retry-After': '2'})
        self.send_file(fp, 'video/mp2t')

    def send_compat(self, f, a):
        """The whole film as one MPEG-TS of an estimated size. A Range request is turned into a time (offset / size
        x duration) and ffmpeg starts there with the real timestamps (-copyts), so players can seek: they jump by
        bytes and check the timestamps they land on."""
        size, dur = play.compat_size(f), max(1.0, f['dur'] or 1.0)
        a0, b0, code = 0, size - 1, 200
        m = re.match(r'bytes=(\d*)-(\d*)', self.headers.get('Range') or '')
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                a0 = int(m.group(1))
                b0 = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
            else:
                a0 = max(0, size - int(m.group(2)))
            if a0 >= size:
                raise R(416, b'', headers={'Content-Range': 'bytes */%d' % size})
            code = 206
        self.send_response(code)
        self.send_header('Content-Type', 'video/mp2t')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(b0 - a0 + 1))
        if code == 206:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (a0, b0, size))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if self.command == 'HEAD':
            return
        self.close_connection = True            # a short stream (the size is only an estimate) must end the connection
        st = play.compat_stream(f, a, a0, size)
        pos, left = a0, b0 - a0 + 1
        try:
            while left > 0:
                chunk = st.read(pos, min(1 << 16, left))
                if not chunk:                   # end of the film, or this part has left the window
                    break
                self.wfile.write(chunk)
                pos += len(chunk)
                left -= len(chunk)
                lib.quiet()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass                                # the player closed it (stop, seek, back)

    def send_file(self, fp, ctype, extra=None):
        try:
            size = os.path.getsize(fp)
        except OSError:
            raise R(404, 'not found')
        rng = self.headers.get('Range')
        a, b, code = 0, size - 1, 200
        m = re.match(r'bytes=(\d*)-(\d*)', rng or '')
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                a = int(m.group(1))
                b = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
            else:
                a = max(0, size - int(m.group(2)))
            if a >= size:
                raise R(416, b'', headers={'Content-Range': 'bytes */%d' % size})
            code = 206
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(b - a + 1))
        if code == 206:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (a, b, size))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command == 'HEAD':
            return
        with open(fp, 'rb') as fh:
            fh.seek(a)
            left = b - a + 1
            while left > 0:
                chunk = fh.read(min(1 << 20, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)
                lib.quiet()

    def do_POST(self):
        try:
            p, qs = self.begin()
            n = int(self.headers.get('Content-Length') or 0)
            raw = self.rfile.read(n) if n else b''
            f = {k: v[-1] for k, v in urllib.parse.parse_qs(raw.decode('utf-8', 'replace'), keep_blank_values=True).items()}
            self.post(p, f)
        except R as r:
            self.send(r.code, r.body, r.ctype, r.headers)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.send(500, 'error: %s' % escape(e))

    def post(self, p, f):
        s = settings(self)
        REQ.s = s
        fn = POST.get(p)
        if fn:
            fn(self, s, f)          # every handler answers by raising R
        raise R(404, 'not found')

def safe_flush():
    """Write the profiles' positions; an error is logged (the entries stay dirty and are tried again)."""
    try:
        db.flush()
    except Exception:
        traceback.print_exc()


def flusher():
    while True:
        time.sleep(30)
        safe_flush()


def on_term(*a):
    safe_flush()
    for j in list(play.jobs.values()):
        j.kill()
    os._exit(0)


def main():
    jobs.start()
    play.start()
    lib.bg(flusher)
    signal.signal(signal.SIGTERM, on_term)
    srv = ThreadingHTTPServer(('0.0.0.0', PORT), H)
    srv.daemon_threads = True
    print('Movies on :%d, sources: %s' % (PORT, ', '.join('%s=%s' % kv for kv in lib.sources().items())), flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
