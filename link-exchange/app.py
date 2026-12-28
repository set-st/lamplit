#!/usr/bin/env python3
"""Link exchange for Lamplit: users (collections), link groups and the Chrome/Firefox extensions.

Routes through nginx /links/ (and on port 8098 directly):
  GET  /links/                     the page: users, groups, links (?u=<user>, ?g=<group|none>, ?q=, ?l=uk|en|ru)
  GET  /links/who                  profiles: pick, add, rename, delete users
  GET  /links/groups               the user's link groups: create, rename, delete
  GET  /links/extensions           browser extension instructions and downloads
  GET  /links/extensions/chrome.zip, /links/extensions/firefox.xpi
  GET  /links/manifest.webmanifest, /links/sw.js, /links/share?url=&title=&text=   (PWA share target)
  POST /links/add, /links/delete, /links/move
  POST /links/groups/add, /links/groups/rename, /links/groups/delete
  POST /links/who/add, /links/who/rename, /links/who/delete
  GET  /links/api/users            GET list; POST create; PUT /<id> rename; DELETE /<id> remove
  GET  /links/api/groups           (X-Links-User or ?user=) list with link counts; POST; PUT /<id>; DELETE /<id>
  GET  /links/api/links            (X-Links-User) newest first, ?q=, ?device=, ?group=<id|none>, ?limit=
  POST /links/api/links            {url, title?, device?, group_id?}; 201 new, 200 same URL moved to the top
  PUT  /links/api/links/<id>       {title?, group_id?} move/edit a link
  DELETE /links/api/links/<id>
  GET  /links/api/health, /links/health
The API answers CORS only to browser extensions; nginx lets those origins change only /links/api/.
"""
import json, logging, os, re
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import extensions
from pages import HERE, STATIC, render_extensions, render_groups, render_page, render_who
from store import Store, StoreError, UNSET
from texts import ERROR_CODES, LANGS, lang_of

log = logging.getLogger('links')
P = '/links/'
MAX_BODY = 32 * 1024
ICON_TYPES = {'/links/favicon.png': 'favicon.png', '/links/_icon.png': 'icon.png',
              '/links/_favicon.png': 'favicon.png', '/links/icon-192.png': 'icon-192.png',
              '/links/icon-512.png': 'icon-512.png'}
LANG_SET = set(k for k, _ in LANGS)


def is_extension_origin(origin):
    return bool(origin) and (origin.startswith('chrome-extension://') or origin.startswith('moz-extension://'))


def _id_arg(raw):
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def safe_g(raw):
    raw = str(raw or '')
    return raw if raw == 'none' or raw.isdigit() else ''


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        log.info('%s %s', self.address_string(), fmt % args)

    # ---------------------------------------------------------------- helpers
    def _headers(self, code, ctype, length, extra=None):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(length))
        self.send_header('X-Content-Type-Options', 'nosniff')
        items = extra.items() if isinstance(extra, dict) else (extra or [])
        for k, v in items:
            self.send_header(k, v)
        self.end_headers()

    def _send_bytes(self, code, body, ctype, extra=None, head=None):
        if head is None:
            head = self.command == 'HEAD'
        self._headers(code, ctype, len(body), extra)
        if not head:
            self.wfile.write(body)

    def _send_json(self, code, obj=None, extra=None):
        cors = {}
        origin = self.headers.get('Origin') or ''
        if is_extension_origin(origin):
            cors = {
                'Access-Control-Allow-Origin': origin,
                'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type, X-Device, X-Links-User',
                'Access-Control-Max-Age': '600',
                'Vary': 'Origin',
            }
        if isinstance(extra, dict):
            cors.update(extra)
        headers = list(cors.items()) if isinstance(cors, dict) else []
        headers.append(('Cache-Control', 'no-store'))
        body = b'' if obj is None else json.dumps(obj, ensure_ascii=False).encode('utf-8')
        ctype = 'application/json; charset=utf-8' if obj is not None else 'text/plain; charset=utf-8'
        self._send_bytes(code, body, ctype, headers, head=(self.command == 'HEAD'))

    def _api_error(self, e):
        if isinstance(e, StoreError):
            self._send_json(e.status, {'error': str(e), 'code': e.code})
        else:
            log.exception('storage failure')
            self._send_json(500, {'error': 'Cannot save', 'code': 'save_fail'})

    def _redirect(self, to, cookies=None):
        headers = [('Location', to)]
        for c in cookies or []:
            headers.append(('Set-Cookie', c))
        self._send_bytes(303, b'', 'text/plain; charset=utf-8', headers)

    def _read_body(self):
        try:
            length = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            raise ValueError('bad length')
        if length < 0 or length > MAX_BODY:
            raise OverflowError('too large')
        return self.rfile.read(length) if length else b''

    def _json_body(self, body):
        try:
            data = json.loads(body.decode('utf-8') or '{}')
        except (ValueError, UnicodeDecodeError):
            self._send_json(400, {'error': 'Invalid JSON', 'code': 'bad_request'})
            return None
        if not isinstance(data, dict):
            self._send_json(400, {'error': 'JSON object expected', 'code': 'bad_request'})
            return None
        return data

    def _check_api_origin(self):
        origin = self.headers.get('Origin') or ''
        if origin and not is_extension_origin(origin):
            self._send_json(403, {'error': 'Cross-site request refused', 'code': 'forbidden'})
            return False
        return True

    def _api_user(self, query, data=None):
        vals = [self.headers.get('X-Links-User'),
                query.get('user', [''])[0] if query else '',
                data.get('user_id') if isinstance(data, dict) else None,
                data.get('user') if isinstance(data, dict) else None]
        for v in vals:
            if v is not None and v != '':
                return v
        raise StoreError('no_user', 'user is required (X-Links-User header or ?user=)')

    # ---------------------------------------------------------------- web session helpers
    def _cookies(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get('Cookie') or '')
        except Exception:
            pass
        return cookie

    def _web_user(self, query=None):
        """(user id, Set-Cookie value or None): ?u= then the lu cookie, else the first user."""
        users = self.server.store.users_list()
        chosen = None
        set_cookie = None
        if query and 'u' in query:
            uid = _id_arg(query['u'][0])
            if uid and any(u['id'] == uid for u in users):
                chosen = uid
                set_cookie = 'lu=%d; Path=/links/; Max-Age=31536000; SameSite=Lax' % uid
        if chosen is None:
            cookie = self._cookies()
            if 'lu' in cookie:
                uid = _id_arg(cookie['lu'].value)
                if uid and any(u['id'] == uid for u in users):
                    chosen = uid
        if chosen is None:
            chosen = users[0]['id']
            set_cookie = 'lu=%d; Path=/links/; Max-Age=31536000; SameSite=Lax' % chosen
        return chosen, set_cookie

    def _page_cookies(self, query, lg, user_cookie):
        cookies = []
        if query and query.get('l', [''])[0] in LANG_SET:
            cookies.append('ll=%s; Path=/links/; Max-Age=31536000; SameSite=Lax' % lg)
        if user_cookie:
            cookies.append(user_cookie)
        return cookies

    def _render_links(self, code, lg, user_id, cookies=None, **kw):
        body = render_page(self.server.store, lg, user_id, **kw).encode('utf-8')
        headers = [('Cache-Control', 'no-store')] + [('Set-Cookie', c) for c in (cookies or [])]
        self._send_bytes(code, body, 'text/html; charset=utf-8', headers)

    def _render_who(self, code, lg, user_id, cookies=None, **kw):
        body = render_who(self.server.store, lg, user_id, **kw).encode('utf-8')
        headers = [('Cache-Control', 'no-store')] + [('Set-Cookie', c) for c in (cookies or [])]
        self._send_bytes(code, body, 'text/html; charset=utf-8', headers)

    def _render_groups(self, code, lg, user_id, cookies=None, **kw):
        body = render_groups(self.server.store, lg, user_id, **kw).encode('utf-8')
        headers = [('Cache-Control', 'no-store')] + [('Set-Cookie', c) for c in (cookies or [])]
        self._send_bytes(code, body, 'text/html; charset=utf-8', headers)

    def _render_extensions(self, code, lg, user_id, cookies=None):
        proto = (self.headers.get('X-Forwarded-Proto') or 'http').split(',')[0].strip() or 'http'
        host = (self.headers.get('Host') or '').strip()
        server_url = ('%s://%s' % (proto, host)) if host else ''
        infos = {'chrome': extensions.info('chrome'), 'firefox': extensions.info('firefox')}
        body = render_extensions(self.server.store, lg, user_id, infos, server_url).encode('utf-8')
        headers = [('Cache-Control', 'no-store')] + [('Set-Cookie', c) for c in (cookies or [])]
        self._send_bytes(code, body, 'text/html; charset=utf-8', headers)

    def _web_error(self, code, lg, user_id, cookies, err, g='', **kw):
        code_text = err if err in ERROR_CODES else 'bad_request'
        self._render_links(code, lg, user_id, cookies=cookies, g=g, err=code_text, **kw)

    # ---------------------------------------------------------------- GET
    def do_GET(self):
        parts = urlsplit(self.path)
        path = parts.path
        query = parse_qs(parts.query)
        if path in ('/', '/links'):
            self._redirect(P)
            return
        if path == P:
            lg = lang_of(self, query)
            uid, u_cookie = self._web_user(query)
            q = (query.get('q', [''])[0] or '').strip()[:200]
            g = safe_g(query.get('g', [''])[0])
            self._render_links(200, lg, uid, cookies=self._page_cookies(query, lg, u_cookie),
                               q=q, g=g, ok=query.get('ok', [''])[0], err=query.get('err', [''])[0],
                               prefill_url=(query.get('su', [''])[0] or '')[:2048],
                               prefill_title=(query.get('st', [''])[0] or '')[:300])
            return
        if path == P + 'share':
            raw_url = (query.get('url', [''])[0] or '').strip()
            text = (query.get('text', [''])[0] or '').strip()
            title = (query.get('title', [''])[0] or '').strip()
            rest = ''
            if not raw_url:
                m = re.search(r'https?://[^\s<>"\']+', text)
                if m:
                    raw_url = m.group(0).rstrip(').,;')
                    rest = re.sub(r'\s+', ' ', re.sub(r'https?://[^\s<>"\']+', '', text)).strip()
            raw_url = raw_url[:2048]
            if not re.match(r'^https?://', raw_url, re.I):
                raw_url = ''
                if not title:
                    title = (text or '')[:300]
            elif not title:
                if rest:
                    title = rest[:300]
                elif text and text != raw_url:
                    title = re.sub(r'\s+', ' ', text.replace(raw_url, '')).strip()[:300]
            self._redirect(P + '?' + urlencode({'su': raw_url, 'st': title[:300]}))
            return
        if path == P + 'who':
            lg = lang_of(self, query)
            uid, u_cookie = self._web_user(None)
            self._render_who(200, lg, uid, cookies=self._page_cookies(query, lg, u_cookie),
                             ok=query.get('ok', [''])[0], err=query.get('err', [''])[0])
            return
        if path in (P + 'groups', P + 'groups/'):
            lg = lang_of(self, query)
            uid, u_cookie = self._web_user(query)
            self._render_groups(200, lg, uid, cookies=self._page_cookies(query, lg, u_cookie),
                                ok=query.get('ok', [''])[0], err=query.get('err', [''])[0])
            return
        if path in (P + 'extensions', P + 'extensions/'):
            lg = lang_of(self, query)
            uid, u_cookie = self._web_user(None)
            self._render_extensions(200, lg, uid, cookies=self._page_cookies(query, lg, u_cookie))
            return
        if path == P + 'manifest.webmanifest':
            if self.server.manifest_bytes:
                self._send_bytes(200, self.server.manifest_bytes, 'application/manifest+json',
                                 {'Cache-Control': 'no-cache'})
            else:
                self._send_bytes(404, b'Not found\n', 'text/plain; charset=utf-8', {'Cache-Control': 'no-store'})
            return
        if path == P + 'sw.js':
            if self.server.sw_bytes:
                self._send_bytes(200, self.server.sw_bytes, 'application/javascript; charset=utf-8',
                                 {'Cache-Control': 'no-cache'})
            else:
                self._send_bytes(404, b'Not found\n', 'text/plain; charset=utf-8', {'Cache-Control': 'no-store'})
            return
        if path in (P + 'extensions/chrome.zip', P + 'extensions/firefox.xpi', P + 'extensions/firefox.zip'):
            kind = 'chrome' if path.endswith('chrome.zip') else 'firefox'
            data = extensions.build_zip(kind)
            if data is None:
                self._send_bytes(404, b'Extension archive not found\n', 'text/plain; charset=utf-8',
                                 {'Cache-Control': 'no-store'})
                return
            self._send_bytes(200, data, 'application/zip', [
                ('Content-Disposition', 'attachment; filename="%s"' % extensions.FILENAMES[kind]),
                ('Cache-Control', 'no-cache'),
            ])
            return
        if path in ('/links/api/health', '/links/health'):
            self._send_json(200, dict(status='ok', **self.server.store.stats()))
            return
        if path == '/links/api/users':
            self._send_json(200, self.server.store.users_list())
            return
        if path == '/links/api/groups':
            try:
                uid = self._api_user(query)
                groups = self.server.store.groups_list(uid)
            except (StoreError, OSError) as e:
                self._api_error(e)
                return
            self._send_json(200, groups)
            return
        if path == '/links/api/links':
            try:
                limit = None
                if 'limit' in query and query['limit'][0] != '':
                    limit = int(query['limit'][0])
                    if limit < 1 or limit > 500:
                        raise ValueError
            except ValueError:
                self._send_json(400, {'error': 'Invalid limit', 'code': 'bad_request'})
                return
            try:
                uid = self._api_user(query)
                q = (query.get('q', [''])[0] or '').strip()[:200]
                device = (query.get('device', [''])[0] or '').strip()[:80]
                group = query.get('group', [''])[0] if 'group' in query else None
                if group == '':
                    group = None
                links = self.server.store.all(uid, q=q, device=device, group=group, limit=limit)
            except (StoreError, OSError) as e:
                self._api_error(e)
                return
            self._send_json(200, links)
            return
        if path in ICON_TYPES:
            icon = self.server.icons.get(ICON_TYPES[path])
            if icon:
                self._send_bytes(200, icon, 'image/png', {'Cache-Control': 'public, max-age=86400'})
                return
        if path.startswith(P + 'static/'):
            name = path[len(P + 'static/'):]
            if name in STATIC:
                body, ver = STATIC[name]
                ctype = 'application/javascript; charset=utf-8' if name.endswith('.js') else 'text/css; charset=utf-8'
                self._send_bytes(200, body, ctype, {'Cache-Control': 'public, max-age=86400'})
                return
        self._send_bytes(404, b'Not found\n', 'text/plain; charset=utf-8', {'Cache-Control': 'no-store'})

    def do_HEAD(self):
        self.do_GET()

    # ---------------------------------------------------------------- POST
    def do_POST(self):
        path = urlsplit(self.path).path
        try:
            body = self._read_body()
        except OverflowError:
            self._send_json(413, {'error': 'Request body is too large', 'code': 'bad_request'})
            return
        except ValueError:
            self._send_json(400, {'error': 'Invalid request', 'code': 'bad_request'})
            return
        if path.startswith('/links/api/'):
            if not self._check_api_origin():
                return
            if path == '/links/api/users':
                data = self._json_body(body)
                if data is None:
                    return
                try:
                    user = self.server.store.add_user(data.get('name'))
                except (StoreError, OSError) as e:
                    self._api_error(e)
                    return
                self._send_json(201, user)
                return
            if path == '/links/api/groups':
                data = self._json_body(body)
                if data is None:
                    return
                try:
                    uid = self._api_user(None, data)
                    group = self.server.store.add_group(uid, data.get('name'))
                except (StoreError, OSError) as e:
                    self._api_error(e)
                    return
                self._send_json(201, group)
                return
            if path == '/links/api/links':
                data = self._json_body(body)
                if data is None:
                    return
                try:
                    uid = self._api_user(None, data)
                    device = data.get('device')
                    if device is None:
                        device = self.headers.get('X-Device', '')
                    group = data.get('group_id') if 'group_id' in data else UNSET
                    link, created = self.server.store.add(
                        uid, data.get('url'), title=data.get('title'), device=device, group_id=group)
                except (StoreError, OSError) as e:
                    self._api_error(e)
                    return
                self._send_json(201 if created else 200, link)
                return
            self._send_json(404, {'error': 'Not found', 'code': 'not_found'})
            return

        q = parse_qs(body.decode('utf-8', 'replace'))
        lg = lang_of(self, None)
        uid, u_cookie = self._web_user(None)
        cookies = [u_cookie] if u_cookie else []
        g = safe_g(q.get('g', [''])[0])

        if path == P + 'add':
            url = (q.get('url', [''])[0] or '')[:4096]
            title = (q.get('title', [''])[0] or '')[:300]
            group_raw = (q.get('group_id', [''])[0] or '').strip()
            try:
                self.server.store.add(uid, url, title=title, device='web',
                                      group_id=(group_raw or None))
            except StoreError as e:
                form_group = int(group_raw) if group_raw.isdigit() else ''
                self._web_error(400, lg, uid, cookies, e.code, g=g, form_url=url, form_title=title,
                                form_group=form_group)
                return
            except OSError as e:
                self._api_error(e)
                return
            self._redirect(P + '?ok=added' + ('&g=' + g if g else ''), cookies)
            return

        if path == P + 'delete':
            link_id = q.get('id', [''])[0]
            try:
                ok = self.server.store.delete_link(uid, link_id)
            except StoreError as e:
                self._web_error(e.status, lg, uid, cookies, e.code, g=g)
                return
            except OSError as e:
                self._api_error(e)
                return
            if not ok:
                self._web_error(404, lg, uid, cookies, 'not_found', g=g)
                return
            self._redirect(P + '?ok=deleted' + ('&g=' + g if g else ''), cookies)
            return

        if path == P + 'move':
            link_id = q.get('id', [''])[0]
            group_raw = (q.get('group_id', [''])[0] or '').strip()
            try:
                self.server.store.update_link(uid, link_id, group_id=(group_raw or None))
            except StoreError as e:
                self._web_error(e.status, lg, uid, cookies, e.code, g=g)
                return
            except OSError as e:
                self._api_error(e)
                return
            self._redirect(P + '?ok=moved' + ('&g=' + g if g else ''), cookies)
            return

        if path == P + 'groups/add':
            name = (q.get('name', [''])[0] or '')[:80]
            try:
                self.server.store.add_group(uid, name)
            except StoreError as e:
                self._render_groups(e.status, lg, uid, cookies=cookies, err=e.code, form_name=name)
                return
            except OSError as e:
                self._api_error(e)
                return
            self._redirect(P + 'groups?ok=group_added', cookies)
            return

        if path == P + 'groups/rename':
            gid = q.get('id', [''])[0]
            name = (q.get('name', [''])[0] or '')[:80]
            try:
                self.server.store.rename_group(uid, gid, name)
            except StoreError as e:
                self._render_groups(e.status, lg, uid, cookies=cookies, err=e.code)
                return
            except OSError as e:
                self._api_error(e)
                return
            self._redirect(P + 'groups?ok=group_renamed', cookies)
            return

        if path == P + 'groups/delete':
            gid = q.get('id', [''])[0]
            try:
                self.server.store.delete_group(uid, gid)
            except StoreError as e:
                self._render_groups(e.status, lg, uid, cookies=cookies, err=e.code)
                return
            except OSError as e:
                self._api_error(e)
                return
            self._redirect(P + 'groups?ok=group_deleted', cookies)
            return

        if path == P + 'who/add':
            name = (q.get('name', [''])[0] or '')[:60]
            try:
                user = self.server.store.add_user(name)
            except StoreError as e:
                self._render_who(e.status, lg, uid, cookies=cookies, err=e.code)
                return
            except OSError as e:
                self._api_error(e)
                return
            self._redirect(P + '?u=%d' % user['id'], cookies)
            return

        if path == P + 'who/rename':
            user_id = q.get('id', [''])[0]
            name = (q.get('name', [''])[0] or '')[:60]
            try:
                self.server.store.rename_user(user_id, name)
            except StoreError as e:
                self._render_who(e.status, lg, uid, cookies=cookies, err=e.code)
                return
            except OSError as e:
                self._api_error(e)
                return
            self._redirect(P + 'who?ok=user_renamed', cookies)
            return

        if path == P + 'who/delete':
            user_id = q.get('id', [''])[0]
            try:
                self.server.store.delete_user(user_id)
            except StoreError as e:
                self._render_who(e.status, lg, uid, cookies=cookies, err=e.code)
                return
            except OSError as e:
                self._api_error(e)
                return
            self._redirect(P + 'who?ok=user_deleted', cookies)
            return

        self._send_json(404, {'error': 'Not found', 'code': 'not_found'})

    # ---------------------------------------------------------------- PUT
    def do_PUT(self):
        path = urlsplit(self.path).path
        if not path.startswith('/links/api/'):
            self._send_json(404, {'error': 'Not found', 'code': 'not_found'})
            return
        if not self._check_api_origin():
            return
        try:
            body = self._read_body()
        except OverflowError:
            self._send_json(413, {'error': 'Request body is too large', 'code': 'bad_request'})
            return
        except ValueError:
            self._send_json(400, {'error': 'Invalid request', 'code': 'bad_request'})
            return
        data = self._json_body(body)
        if data is None:
            return
        query = parse_qs(urlsplit(self.path).query)
        try:
            m = re.match(r'^/links/api/users/([^/]+)$', path)
            if m:
                user = self.server.store.rename_user(m.group(1), data.get('name'))
                self._send_json(200, user)
                return
            m = re.match(r'^/links/api/groups/([^/]+)$', path)
            if m:
                uid = self._api_user(query, data)
                group = self.server.store.rename_group(uid, m.group(1), data.get('name'))
                self._send_json(200, group)
                return
            m = re.match(r'^/links/api/links/([^/]+)$', path)
            if m:
                uid = self._api_user(query, data)
                title = data.get('title') if 'title' in data else UNSET
                group = data.get('group_id') if 'group_id' in data else UNSET
                link = self.server.store.update_link(uid, m.group(1), title=title, group_id=group)
                self._send_json(200, link)
                return
        except (StoreError, OSError) as e:
            self._api_error(e)
            return
        self._send_json(404, {'error': 'Not found', 'code': 'not_found'})

    # ---------------------------------------------------------------- DELETE
    def do_DELETE(self):
        path = urlsplit(self.path).path
        if not path.startswith('/links/api/'):
            self._send_json(404, {'error': 'Not found', 'code': 'not_found'})
            return
        if not self._check_api_origin():
            return
        query = parse_qs(urlsplit(self.path).query)
        try:
            m = re.match(r'^/links/api/users/([^/]+)$', path)
            if m:
                self.server.store.delete_user(m.group(1))
                self._send_json(200, {'deleted': True})
                return
            m = re.match(r'^/links/api/groups/([^/]+)$', path)
            if m:
                uid = self._api_user(query)
                self.server.store.delete_group(uid, m.group(1))
                self._send_json(200, {'deleted': True})
                return
            m = re.match(r'^/links/api/links/([^/]+)$', path)
            if m:
                uid = self._api_user(query)
                ok = self.server.store.delete_link(uid, m.group(1))
                if not ok:
                    self._send_json(404, {'error': 'Link not found', 'code': 'not_found'})
                else:
                    self._send_json(200, {'deleted': True})
                return
        except (StoreError, OSError) as e:
            self._api_error(e)
            return
        self._send_json(404, {'error': 'Not found', 'code': 'not_found'})

    # ---------------------------------------------------------------- OPTIONS
    def do_OPTIONS(self):
        if urlsplit(self.path).path.startswith('/links/api/'):
            self._send_json(204, None)
        else:
            self._send_bytes(204, b'', 'text/plain; charset=utf-8')


class LinksServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, store):
        self.store = store
        self.icons = {}
        for name in ('favicon.png', 'icon.png', 'icon-192.png', 'icon-512.png'):
            p = os.path.join(HERE, name)
            if os.path.exists(p):
                with open(p, 'rb') as fh:
                    self.icons[name] = fh.read()
        self.manifest_bytes = self._read_optional('manifest.webmanifest')
        self.sw_bytes = self._read_optional('sw.js')
        super().__init__(addr, Handler)

    @staticmethod
    def _read_optional(name):
        p = os.path.join(HERE, name)
        if not os.path.exists(p):
            return None
        with open(p, 'rb') as fh:
            return fh.read()


def make_server(host='0.0.0.0', port=8098, data_dir=None):
    return LinksServer((host, int(port)), Store(data_dir))


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    port = int(os.environ.get('PORT') or 8098)
    data_dir = os.environ.get('LINKS_DATA') or '/data'
    srv = make_server('0.0.0.0', port, data_dir)
    log.info('link exchange on :%d, data in %s', port, os.path.join(data_dir, 'links.json'))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == '__main__':
    main()
