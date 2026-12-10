#!/usr/bin/env python3
"""Tiny server-side book reader that works in any browser (down to iOS 8 Safari).

EPUB chapters are rendered on the server into plain HTML pages, so reading works
even without JavaScript. With JavaScript (ES5 only) the chapter is paginated to the
exact screen and gets an AlReader-like interface: status lines, a menu on a centre
tap with a slider over the whole book, a settings sheet, day/night themes (with a
schedule), dimming by swiping the left edge, bookmarks and quotes.

Pages are Jinja2 templates (templates/, plus the header shared with Movies, Music and Tube from /shared); the
library's pages are dark as those apps, the reading page has its own themes. Profiles ("Who is reading?", cookie "bu")
each have their own progress, bookmarks and quotes (reader-data/*.json keyed by profile) and reading settings (cookie
"rs_<profile>", per device). The books folder is chosen in Settings (reader-data/config.json).

Routes (behind nginx):
  /books/, /read/                 library page (search, Continue reading), /read/search?q= without JavaScript
  /read/settings[/browse?p=]      settings: language, the books folder (picker), profiles
  /read/who[?m=1], /read/api/use?u=, POST /read/api/profile   profiles
  /read/<id>/                     continue reading (or start)
  /read/<id>/<n>                  chapter n (0-based spine index), ?y=<fraction>, ?last=1
  /read/<id>/toc                  the book: description, contents, bookmarks and quotes
  /read/<id>/file/<name>[?dl=1]   the file itself (EPUB, PDF)
  /read/<id>/res/<path>           images and other resources inside the EPUB
  /read/_set?k=v&r=<url>          change settings without JS (cookie), then redirect back
  POST /read/_pos?b&c&y           save reading position
  POST /read/_mark?b&c&y&k  x=..  add a bookmark (k=b) or quote (k=q); returns JSON
  POST /read/_mark?b&del=<id>[&r] delete a mark

Modules: storage (reader-data: progress, marks, profiles), library (the books folder and its scan), epub (parsing,
covers), chapter (a chapter as safe HTML, footnotes), prefs (reading settings, themes), texts (languages), pages
(the templates); this one is the HTTP server.
"""
import json, logging, os, posixpath, re, threading, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit

from epub import parse_epub, thumb_file
from library import allowed_root, file_url, find_book, scan, set_root
from pages import HERE, P, REQ, STATIC, book_page, chapter_page, library, p_browse, p_error, p_settings, p_who
from prefs import cookies, set_value, settings, settings_cookie
from storage import DATA, DataError, add_mark, add_user, del_mark, del_user, ensure_users, progress, ren_user, \
    save_progress, users
from texts import T

log = logging.getLogger('reader')

ICONS = {
    '/read/_icon.png': ('book-icon.png', 'image/png'),          # iOS home screen
    '/read/_favicon.png': ('favicon-32.png', 'image/png'),
    '/read/_favicon.ico': ('favicon.ico', 'image/x-icon'),    # also served as /favicon.ico by nginx
}


MAX_BODY = 1 << 20                               # POST bodies (a quote is at most 3000 characters)
MAX_RES = 50 << 20                               # an EPUB member served by res/ (zip bombs)
RES_TYPES = {'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png', 'gif': 'image/gif', 'webp': 'image/webp',
             'bmp': 'image/bmp', 'svg': 'image/svg+xml', 'ttf': 'font/ttf', 'otf': 'font/otf', 'woff': 'font/woff',
             'woff2': 'font/woff2', 'css': 'text/css; charset=utf-8'}


def res_headers(name):
    """(Content-Type, extra headers) of an EPUB member: images, fonts and CSS as such, anything else (XHTML, scripts)
    only as a download, so nothing from a book runs on this origin."""
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    hd = {'Cache-Control': 'max-age=86400', 'X-Content-Type-Options': 'nosniff'}
    if ext not in RES_TYPES:
        hd['Content-Disposition'] = "attachment; filename*=UTF-8''" + quote(posixpath.basename(name))
        return 'application/octet-stream', hd
    if ext == 'svg':                             # still shows in <img>; opened directly, its scripts cannot run
        hd['Content-Security-Policy'] = "sandbox; default-src 'none'; style-src 'unsafe-inline'"
    return RES_TYPES[ext], hd


def safe_back(url, default=''):
    """A local path to redirect to, else default (not //host, /\\host or anything with control characters)."""
    if not url.startswith('/') or url[1:2] in ('/', '\\') or any(ord(ch) < 32 or ord(ch) == 127 for ch in url):
        return default
    return url


def arg(q, k, default=''):
    """The first value of parameter k in a parse_qs() dict."""
    return q.get(k, [default])[0]


def warm_thumbs():
    for b in scan():
        try:
            thumb_file(b)
        except Exception:
            log.exception('thumbnail of %s failed', b['rel'])


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        pass

    def send(self, code, body=b'', ctype='text/html; charset=utf-8', headers=None):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def redirect(self, url, cookies=(), code=302):
        self.send_response(code)
        for c in cookies:
            self.send_header('Set-Cookie', c)
        self.send_header('Location', url)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', '0')
        self.end_headers()

    def html(self, s, code=200):
        self.send(code, s, headers={'Cache-Control': 'no-cache'})

    def begin(self):
        """Who reads (the profile cookie "bu", else the first profile) and their settings, for this request."""
        ensure_users()
        ids = [u['id'] for u in users()]
        uid = cookies(self).get('bu', '')
        self.uid = REQ.uid = uid if uid in ids else ids[0]
        self.s = REQ.s = settings(self)

    # ------------------------------------------------------------------------- POST

    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= MAX_BODY:
            self.close_connection = True         # the body is not read
            return self.send(413 if n > MAX_BODY else 400, 'bad request body', 'text/plain', {'Connection': 'close'})
        try:
            self.begin()
            self.post(parse_qs(self.rfile.read(n).decode('utf-8', 'replace')) if n else {})
        except Exception:
            log.exception('POST %s failed', self.path)
            self.send(500, 'error', 'text/plain')

    def post(self, form):
        u = urlsplit(self.path)
        q = parse_qs(u.query)
        if u.path in self.POST_ROUTES:
            return self.POST_ROUTES[u.path](self, form)
        b = find_book(arg(q, 'b'))
        if not b or b['ext'] != 'epub':
            return self.send(404, 'not found', 'text/plain')
        if u.path in self.POST_BOOK_ROUTES:
            return self.POST_BOOK_ROUTES[u.path](self, b, q, form)
        self.send(404, 'not found', 'text/plain')

    def post_profile(self, form):
        a, name = arg(form, 'a'), arg(form, 'name').strip()
        if a == 'add' and name:
            add_user(name)
        elif a == 'ren' and name:
            ren_user(arg(form, 'u'), name)
        elif a == 'del' and len(users()) > 1:
            del_user(arg(form, 'u'))
        return self.redirect(P + 'who?m=1', code=303)

    def post_settings(self, form):
        s = self.s
        if arg(form, 'lg'):
            set_value(s, 'lg', arg(form, 'lg'))
        if arg(form, 'root') and allowed_root(arg(form, 'root')):
            set_root(os.path.normpath(arg(form, 'root')))
        REQ.s = s
        return self.redirect(P + 'settings', [settings_cookie(s, self.uid)], code=303)

    def post_pos(self, b, q, form):
        try:
            c, y = int(q['c'][0]), max(0.0, min(1.0, float(q['y'][0])))
        except Exception:
            return self.send(400, 'bad request', 'text/plain')
        total = len(parse_epub(b['path'])['spine'])
        if 0 <= c < total:
            try:
                save_progress(self.uid, b['rel'], c, y, total)
            except Exception:
                log.exception('saving the position in %s failed', b['rel'])
                return self.send(500, 'not saved', 'text/plain')
        return self.send(204)

    def post_mark(self, b, q, form):
        if 'del' in q:
            del_mark(self.uid, b['rel'], q['del'][0])
            back = safe_back(arg(q, 'r'))
            return self.redirect(back, code=303) if back else self.send(204)
        try:
            c, y, k = int(q['c'][0]), max(0.0, min(1.0, float(q['y'][0]))), q['k'][0]
        except Exception:
            return self.send(400, 'bad request', 'text/plain')
        total = len(parse_epub(b['path'])['spine'])
        if k not in ('b', 'q') or not 0 <= c < total:
            return self.send(400, 'bad request', 'text/plain')
        text = ' '.join(arg(form, 'x').split())[:3000 if k == 'q' else 200]
        m = add_mark(self.uid, b['rel'], k, c, y, text)
        return self.send(200, json.dumps(m, ensure_ascii=False), 'application/json; charset=utf-8')

    POST_ROUTES = {'/read/api/profile': post_profile, '/read/settings': post_settings}
    POST_BOOK_ROUTES = {'/read/_pos': post_pos, '/read/_mark': post_mark}

    # ------------------------------------------------------------------------- GET

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            self.begin()
            self.route()
        except Exception as ex:  # never leak a traceback page to the browser
            import traceback
            traceback.print_exc()
            if not hasattr(self, 's'):            # failed before the profile was known (reader-data unreadable…)
                return self.send(500, 'error: %s' % ex, 'text/plain; charset=utf-8')
            self.html(p_error(self, T(self.s, 'open_fail') % str(ex)), 500)

    def route(self):
        u = urlsplit(self.path)
        path, q = unquote(u.path), parse_qs(u.query)
        if path in self.ROUTES:
            return self.ROUTES[path](self, q)
        if path in ICONS:
            return self.icon(*ICONS[path])
        if path.startswith('/read/static/') and path[13:] in STATIC:
            return self.static_file(path[13:])
        m = re.match(r'^/read/([0-9a-f]{12})/(.*)$', path)
        if not m:
            return self.html(p_error(self, T(self.s, 'not_found')), 404)
        return self.book_route(m.group(1), m.group(2), q)

    def g_library(self, q):
        return self.html(library(self))

    def g_search(self, q):
        return self.html(library(self, arg(q, 'q').strip()))

    def g_who(self, q):
        return self.html(p_who(self, arg(q, 'm') == '1'))

    def g_use(self, q):
        uid = arg(q, 'u')
        if uid in [x['id'] for x in users()]:
            return self.redirect('/books/', ['bu=%s; Path=/; Max-Age=31536000' % uid])
        return self.redirect(P + 'who')

    def g_settings(self, q):
        return self.html(p_settings(self))

    def g_browse(self, q):
        return self.html(p_browse(self, arg(q, 'p')))

    def g_set(self, q):
        back = safe_back(arg(q, 'r', '/books/'), '/books/')
        s = self.s
        for k, v in q.items():
            set_value(s, k, v[0])
        return self.redirect(back, [settings_cookie(s, self.uid)])

    ROUTES = {'/books': g_library, '/books/': g_library, '/read': g_library, '/read/': g_library,
              '/read/search': g_search, '/read/who': g_who, '/read/api/use': g_use, '/read/settings': g_settings,
              '/read/settings/browse': g_browse, '/read/_set': g_set}

    def icon(self, name, ctype):
        with open(os.path.join(HERE, name), 'rb') as fh:
            return self.send(200, fh.read(), ctype, {'Cache-Control': 'max-age=604800'})

    def static_file(self, n):
        return self.send(200, STATIC[n][0], 'text/css; charset=utf-8' if n.endswith('.css') else 'application/javascript; charset=utf-8',
                         {'Cache-Control': 'max-age=31536000'})

    def book_route(self, bid, rest, q):
        """/read/<id>/<rest>: the file, then (EPUB only) continue, contents, cover, resources or a chapter."""
        b = find_book(bid)
        if not b:
            return self.redirect('/books/')
        if rest.startswith('file/'):
            return self.book_file(b, q)
        if b['ext'] != 'epub':
            return self.redirect(file_url(b))
        info = parse_epub(b['path'])
        if rest in self.BOOK_ROUTES:
            return self.BOOK_ROUTES[rest](self, b, info, q)
        if rest.startswith('res/'):
            return self.res(b, posixpath.normpath(rest[4:]))
        if rest.isdigit() and int(rest) < len(info['spine']):
            try:
                y = max(0.0, min(1.0, float(arg(q, 'y', '0'))))
            except ValueError:
                y = 0.0
            return self.html(chapter_page(self, b, info, int(rest), y, last='last' in q))
        return self.redirect('/read/%s/' % b['id'])

    def book_file(self, b, q):
        ctype = {'epub': 'application/epub+zip', 'pdf': 'application/pdf'}.get(b['ext'], 'application/octet-stream')
        hd = {'Cache-Control': 'max-age=3600'}
        if 'dl' in q:
            hd['Content-Disposition'] = "attachment; filename*=UTF-8''" + quote(b['rel'].rsplit('/', 1)[-1])
        with open(b['path'], 'rb') as fh:
            return self.send(200, fh.read(), ctype, hd)

    def g_continue(self, b, info, q):
        p = progress(self.uid).get(b['rel'])
        if p and 0 <= p.get('c', -1) < len(info['spine']):
            return self.redirect('/read/%s/%d?y=%.4f' % (b['id'], p['c'], p.get('y', 0)))
        return self.redirect('/read/%s/0' % b['id'])

    def g_toc(self, b, info, q):
        return self.html(book_page(self, b, info))

    def g_cover(self, b, info, q):
        f = thumb_file(b)
        if not f:
            return self.send(404, 'no cover', 'text/plain', {'Cache-Control': 'max-age=3600'})
        with open(f, 'rb') as fh:
            return self.send(200, fh.read(), 'image/jpeg', {'Cache-Control': 'max-age=2592000'})

    BOOK_ROUTES = {'': g_continue, 'toc': g_toc, 'cover.jpg': g_cover}

    def res(self, b, name):
        """A resource inside the EPUB (images of a chapter)."""
        with zipfile.ZipFile(b['path']) as z:
            try:
                zi = z.getinfo(name)
            except KeyError:
                return self.send(404, 'not found', 'text/plain')
            if zi.file_size > MAX_RES:
                return self.send(413, 'too large', 'text/plain')
            data = z.read(zi)
        ctype, hd = res_headers(name)
        return self.send(200, data, ctype, hd)


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s: %(message)s')
    os.makedirs(DATA, exist_ok=True)
    try:
        ensure_users()
    except DataError:                            # logged; requests answer with an error until the file is fixed
        pass
    threading.Thread(target=warm_thumbs, daemon=True).start()
    srv = ThreadingHTTPServer(('0.0.0.0', 8090), Handler)
    srv.daemon_threads = True
    print('reader listening on :8090', flush=True)
    srv.serve_forever()
