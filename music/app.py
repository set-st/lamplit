"""Home music library for any browser (down to iOS 8 Safari), in the manner of Google Play Music: home, artists,
albums, songs, genres, search; a player that keeps playing while the pages change (they are swapped in place),
a queue, shuffle and repeat, the now-playing view with (synced) lyrics. Metadata the files lack comes from meta.py.

This module: the HTTP handler, the GET routing table and the start. The pages are in pages.py (the library) and
pages_me.py (this profile's), the POST handlers in api.py, audio and pictures in audio.py, the shared parts in common.py."""
import gzip, os, re, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from markupsafe import escape
import api, audio, lib, meta, pages, pages_me, radio
from common import COOKIE_AGE, FAVICON, ICON, P, REQ, STATIC, R, html, jsn
from texts import LANGS, T

PORT = int(os.environ.get('PORT', '8097'))


# ---------------------------------------------------------------- HTTP
def cookies(h):
    out = {}
    for part in (h.headers.get('Cookie') or '').split(';'):
        k, _, v = part.strip().partition('=')
        if k:
            out[k] = urllib.parse.unquote(v)
    return out


def settings(h):
    c = cookies(h)
    s = {'lg': 'uk'}
    al = (h.headers.get('Accept-Language') or '').lower()
    for lg in LANGS:
        if al.startswith(lg):
            s['lg'] = lg
    v = c.get('mu', '')
    if v.startswith('lg-') and v[3:] in LANGS:
        s['lg'] = v[3:]
    return s


def use_profile(h, s, qs):
    """api/use?u=: this browser becomes that profile (a cookie), then home; an unknown one: the profile picker."""
    uid = qs.get('u', '')
    if lib.q1('SELECT 1 FROM users WHERE id=?', (uid,)):
        raise R(303, b'', headers={'Location': P, 'Set-Cookie': 'mp=%s; Path=%s; Max-Age=%d; SameSite=Lax' % (uid, P, COOKIE_AGE)})
    raise R(303, b'', headers={'Location': P + 'who'})


def static_file(h, s, qs, name):
    if name not in STATIC:
        html(h, None)
    b, gz, _ = STATIC[name]
    ct = 'text/css' if name.endswith('.css') else 'application/javascript'
    if 'gzip' in (h.headers.get('Accept-Encoding') or ''):
        raise R(200, gz, ct, {'Content-Encoding': 'gzip', 'Vary': 'Accept-Encoding', 'Cache-Control': 'max-age=31536000'})
    raise R(200, b, ct, {'Cache-Control': 'max-age=31536000'})


def png(b):
    def answer(h, s, qs):
        raise R(200, b, 'image/png', {'Cache-Control': 'max-age=86400'})
    return answer


def as_html(fn):
    """A page renderer fn(h, s, qs) → a route that answers its page (404 for None)."""
    return lambda h, s, qs: html(h, fn(h, s, qs))


def as_json(fn):
    """fn(h, s, qs, *groups) → a route that answers what fn gives as JSON."""
    return lambda h, s, qs, *g: jsn(fn(h, s, qs, *g))


def radio_now(h, s, qs):
    i = qs.get('id', '')
    return pages.radio_now(s, i) if radio.is_station(i) else {'title': '', 'info': {}}


# GET: the exact paths, then the patterns (route(h, s, qs, *groups); each answers by raising R or sends itself)
GET = {
    '': as_html(pages.p_home), 'who': as_html(pages.p_who), 'settings/browse': as_html(pages.p_browse),
    'albums': as_html(pages.p_albums), 'artists': as_html(pages.p_artists), 'songs': as_html(pages.p_songs),
    'genres': as_html(pages.p_genres), 'search': as_html(pages.p_search), 'settings': as_html(pages.p_settings),
    'favorites': as_html(pages_me.p_favorites), 'stats': as_html(pages_me.p_stats), 'playlists': as_html(pages_me.p_playlists),
    'mix': as_html(pages_me.p_mix), 'radio': as_html(pages.p_radio), 'radio/catalog': as_html(pages.p_radio_catalog),
    'api/use': use_profile,
    'api/playlists': as_json(lambda h, s, qs: [{'id': c['id'], 'name': c['name'], 'n': c['n']} for c in pages_me.pl_cards(REQ.cid)]),
    'api/radio/now': as_json(radio_now),
    'api/suggest': as_json(lambda h, s, qs: pages.suggest(qs.get('q'))),
    'api/tracks': as_json(lambda h, s, qs: pages_me.tracks_for(qs)),
    'api/scan': as_json(lambda h, s, qs: {'scanning': lib.STATE['scanning'], 'done': lib.STATE['done'], 'total': lib.STATE['total']}),
    'api/ping': as_json(lambda h, s, qs: {'app': 'music-library'}),
    'icon.png': png(ICON), 'favicon.png': png(FAVICON),
}
GET_RX = (
    (re.compile(r'^playlist/(\w{12})$'), lambda h, s, qs, pid: html(h, pages_me.p_playlist(h, s, pid, qs))),
    (re.compile(r'^album/(\w{12})$'), lambda h, s, qs, aid: html(h, pages.p_album(h, s, aid))),
    (re.compile(r'^artist/(\w{10})$'), lambda h, s, qs, arid: html(h, pages.p_artist(h, s, arid))),
    (re.compile(r'genre/(.*)', re.S), lambda h, s, qs, name: html(h, pages.p_genre(h, s, name))),
    (re.compile(r'^art/(al|ar|st|pl)/(\w{10,12})(_s)?\.jpg$'), audio.get_art),
    (re.compile(r'^stream/(\w{12})$'), audio.get_stream),
    (re.compile(r'^api/lyrics/(\w{12})$'), as_json(lambda h, s, qs, tid: meta.lyrics(tid))),
    (re.compile(r'^radio/(r[0-9a-f]{11})/stream$'), audio.get_radio_stream),
    (re.compile(r'static/(.*)', re.S), static_file),
)


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def finish(self):
        try:
            super().finish()
        finally:
            lib.close()                 # this browser connection's thread ends: its database connection with it

    def send(self, code, body=b'', ctype='text/html; charset=utf-8', headers=None):
        body = body if isinstance(body, bytes) else body.encode()
        headers = dict(headers or {})
        if len(body) > 1400 and ctype.split(';')[0] in ('text/html', 'application/json') and 'Content-Encoding' not in headers \
                and 'gzip' in (self.headers.get('Accept-Encoding') or ''):
            body = gzip.compress(body, 5)
            headers.update({'Content-Encoding': 'gzip', 'Vary': 'Accept-Encoding'})
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def begin(self):
        u = urllib.parse.urlsplit(self.path)
        p = urllib.parse.unquote(u.path)
        if not p.startswith(P):
            raise R(302, b'', headers={'Location': P})
        REQ.s = settings(self)
        uid = cookies(self).get('mp', '')                   # the profile (as Movies' "mu")
        if not lib.q1('SELECT 1 FROM users WHERE id=?', (uid,)):
            uid = lib.ensure_user(T(REQ.s, 'listener'))
        REQ.cid = REQ.uid = uid
        return p[len(P):], {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self.handle_req(self.route)

    def do_POST(self):
        self.handle_req(self.post)

    def handle_req(self, fn):
        try:
            p, qs = self.begin()
            fn(p, qs)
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

    def route(self, p, qs):
        s = REQ.s
        fn = GET.get(p)
        if fn:
            return fn(self, s, qs)
        for rx, fn in GET_RX:
            m = rx.match(p)
            if m:
                return fn(self, s, qs, *m.groups())
        html(self, None)

    def post(self, p, qs):
        api.post(self, p, qs)


def main():
    lib.init()
    radio.init()
    lib.ON_SCAN.append(meta.wake)
    threading.Thread(target=lib.scanner_loop, daemon=True).start()
    threading.Thread(target=meta.worker, daemon=True).start()
    srv = ThreadingHTTPServer(('', PORT), H)
    srv.daemon_threads = True
    print('music: listening on', PORT)
    srv.serve_forever()


if __name__ == '__main__':
    main()
