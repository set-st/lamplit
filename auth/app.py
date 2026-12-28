#!/usr/bin/env python3
"""The single sign-in form of Lamplit for the https host name(s).

nginx checks every request with GET /_lamplit_auth (auth_request): requests to the protected host name(s) need the
signed session cookie lamplit_session, everything else (LAN IP, .local names, the login page itself, OPTIONS, public
PWA files) passes. Accounts live in certs/tls/auth-users.json (mounted at /tls/auth-users.json; written by
tools/manage.sh auth add|set|del|off|on through auth/users.py): several logins with PBKDF2-SHA256 hashes, never
plaintext. The single AUTH_USER / AUTH_PASSWORD_HASH in .env is still read when the accounts file does not exist yet
(tools/manage.sh moves it into the file). The cookie is HttpOnly, signed with HMAC (key derived from the login and
its hash, so changing a password signs out that user only), SameSite=None; Secure, and a disabled gate lets everything
through while keeping the accounts.
"""
import base64, hashlib, hmac, html, json, logging, os, threading, time
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

log = logging.getLogger('auth')
COOKIE = 'lamplit_session'
# Chrome fetches the web app manifest (and its icons) without cookies, so these public PWA files must pass the gate;
# the service worker and icons are needed to install the app; every page and API still needs the session cookie.
PWA_PUBLIC = frozenset((
    '/links/manifest.webmanifest', '/links/sw.js', '/links/icon-192.png', '/links/icon-512.png',
))
PBKDF2_ITERATIONS = 200000
LOGIN_FAIL_LIMIT = 10
LOGIN_FAIL_WINDOW = 300
MAX_BODY = 8 * 1024

LANGS = [('uk', 'УКР'), ('en', 'EN'), ('ru', 'РУС')]
TEXT = {
    'title': ('Вхід до Lamplit', 'Sign in to Lamplit', 'Вход в Lamplit'),
    'sub': ('Сервер захищено паролем. Введіть логін і пароль, щоб продовжити.',
            'This server is password-protected. Enter your login and password to continue.',
            'Сервер защищён паролем. Введите логин и пароль, чтобы продолжить.'),
    'login': ('Логін', 'Login', 'Логин'),
    'password': ('Пароль', 'Password', 'Пароль'),
    'submit': ('Увійти', 'Sign in', 'Войти'),
    'wrong': ('Невірний логін або пароль.', 'Wrong login or password.', 'Неверный логин или пароль.'),
    'throttled': ('Забагато невдалих спроб. Спробуйте через кілька хвилин.',
                  'Too many failed attempts. Try again in a few minutes.',
                  'Слишком много неудачных попыток. Попробуйте через несколько минут.'),
    'signed': ('Ви увійшли як %s.', 'You are signed in as %s.', 'Вы вошли как %s.'),
    'logout': ('Вийти', 'Sign out', 'Выйти'),
    'home': ('На головну', 'Home', 'На главную'),
    'note': ('Захищено для %s. Пароль зберігається лише на сервері у вигляді хешу.',
             'Protected for %s. The password is kept only on the server as a hash.',
             'Защищено для %s. Пароль хранится только на сервере в виде хеша.'),
}
LANG_IDX = dict((k, i) for i, (k, _) in enumerate(LANGS))

_hosts_cache = {'path': None, 'mtime': None, 'hosts': frozenset()}
_hosts_lock = threading.Lock()
_users_cache = {'path': None, 'mtime': None, 'state': None}
_users_lock = threading.Lock()
_fails = {}
_fails_lock = threading.Lock()


def hash_password(password, iterations=PBKDF2_ITERATIONS, salt=None):
    salt = os.urandom(16) if salt is None else salt
    dk = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    return 'pbkdf2_sha256:%d:%s:%s' % (
        iterations, base64.b64encode(salt).decode('ascii'), base64.b64encode(dk).decode('ascii'))


def verify_password(password, stored):
    try:
        sep = ':' if ':' in stored else '$'       # the old '$' form is still accepted
        algo, iterations, salt_b, hash_b = stored.split(sep, 3)
        if algo != 'pbkdf2_sha256':
            return False
        iterations = int(iterations)
        if iterations < 1000 or iterations > 5000000:
            return False
        salt = base64.b64decode(salt_b)
        want = base64.b64decode(hash_b)
        got = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
        return hmac.compare_digest(got, want)
    except Exception:
        return False


def _b64e(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def _b64d(text):
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def _secret(user, pw_hash):
    return hmac.new(b'lamplit-auth-cookie-v1', (user + '\n' + pw_hash).encode('utf-8'), hashlib.sha256).digest()


def issue_cookie(user, pw_hash, ttl):
    payload = json.dumps({'u': user, 'exp': int(time.time()) + max(60, int(ttl))}, separators=(',', ':')).encode()
    raw = _b64e(payload)
    sig = _b64e(hmac.new(_secret(user, pw_hash), raw.encode('ascii'), hashlib.sha256).digest())
    return raw + '.' + sig


def check_cookie(value, user, pw_hash):
    if not value or '.' not in value:
        return False
    try:
        raw, sig = value.rsplit('.', 1)
        want = _b64e(hmac.new(_secret(user, pw_hash), raw.encode('ascii'), hashlib.sha256).digest())
        if not hmac.compare_digest(sig.encode('ascii'), want.encode('ascii')):
            return False
        data = json.loads(_b64d(raw))
        if int(data.get('exp', 0)) < int(time.time()):
            return False
        return hmac.compare_digest(str(data.get('u', '')).encode('utf-8'), user.encode('utf-8'))
    except Exception:
        return False


def users_file():
    return os.environ.get('AUTH_USERS_FILE') or '/tls/auth-users.json'


def load_accounts():
    """{'enabled': bool, 'users': {login: (hash, created_at)}} from auth-users.json, else the legacy .env login.

    The file is re-read when its mtime/size changes, so tools/manage.sh auth changes apply at once without a restart.
    A corrupt file fails closed (enabled, no valid users) rather than silently opening the server."""
    path = users_file()
    try:
        st = os.stat(path)
        mtime = (st.st_mtime_ns, st.st_size)
    except OSError:
        mtime = None
    if mtime is not None:
        with _users_lock:
            if _users_cache['path'] == path and _users_cache['mtime'] == mtime:
                return _users_cache['state']
    corrupt = False
    if mtime is not None:
        users = {}
        disabled = False
        try:
            with open(path, 'r', encoding='utf-8') as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                raise ValueError('not an object')
            disabled = data.get('enabled', True) is False
            for item in data.get('users') or []:
                if not isinstance(item, dict):
                    continue
                login = item.get('login')
                h = item.get('hash')
                if isinstance(login, str) and login and isinstance(h, str) and h:
                    users[login] = (h, item.get('created_at') if isinstance(item.get('created_at'), str) else '')
        except Exception:
            corrupt = True
            disabled = False
            users = {}
        state = {'enabled': (not disabled) and (bool(users) or corrupt), 'users': users}
        with _users_lock:
            _users_cache.update(path=path, mtime=mtime, state=state)
        return state
    user = os.environ.get('AUTH_USER') or ''
    h = os.environ.get('AUTH_PASSWORD_HASH') or ''
    users = {user: (h, '')} if user and h else {}
    return {'enabled': bool(users), 'users': users}


def enabled():
    return load_accounts()['enabled']


def authenticate(login, password):
    """The login when the password matches its hash, else None."""
    users = load_accounts()['users']
    item = users.get(login)
    if item is None:
        verify_password(password, 'pbkdf2_sha256:200000:AAAAAAAAAAAAAAAAAAAAAA==:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=')
        return None
    return login if verify_password(password, item[0]) else None


def cookie_user(value):
    """The login whose signed cookie this is, or None (expired, tampered, user deleted or password changed)."""
    if not enabled() or not value or '.' not in value:
        return None
    try:
        raw, sig = value.rsplit('.', 1)
        data = json.loads(_b64d(raw))
        user = str(data.get('u', ''))
    except Exception:
        return None
    item = load_accounts()['users'].get(user)
    if item is None:
        return None
    return user if check_cookie(value, user, item[0]) else None


def ttl_seconds():
    try:
        hours = float(os.environ.get('AUTH_TTL_HOURS') or 720)
    except ValueError:
        hours = 720
    return int(max(0.1, hours) * 3600)


def protected_hosts():
    """Host names from AUTH_HOSTS_FILE (certs/tls/https.hosts, mounted at /tls) and AUTH_HOSTS."""
    path = os.environ.get('AUTH_HOSTS_FILE', '/tls/https.hosts')
    try:
        st = os.stat(path)
        mtime = (st.st_mtime_ns, st.st_size)
    except OSError:
        mtime = None
    with _hosts_lock:
        if mtime is None:
            hosts = set()
        elif _hosts_cache['path'] == path and _hosts_cache['mtime'] == mtime:
            hosts = set(_hosts_cache['hosts'])
        else:
            hosts = set()
            try:
                with open(path, 'r', encoding='utf-8') as fh:
                    for line in fh:
                        line = line.strip()
                        if not line or line.startswith('#'):
                            continue
                        token = line.split()[0].rstrip(';').lower()
                        if token:
                            hosts.add(token)
            except OSError:
                pass
            _hosts_cache.update(path=path, mtime=mtime, hosts=frozenset(hosts))
    extra = os.environ.get('AUTH_HOSTS', '')
    for item in extra.replace(',', ' ').split():
        hosts.add(item.lower().rstrip('.'))
    return hosts


def host_of(value):
    value = (value or '').strip().lower()
    if value.startswith('['):
        return value.split(']', 1)[0] + ']'
    return value.split(':', 1)[0].rstrip('.')


def is_protected(host):
    return enabled() and host_of(host) in protected_hosts()


def lang_of(headers):
    for part in (headers.get('Accept-Language') or '').lower().split(','):
        code = part.strip()[:2]
        if code in LANG_IDX:
            return code
    return 'uk'


def safe_next(value, default='/'):
    value = (value or '').strip()
    if not value or len(value) > 2048:
        return default
    if not value.startswith('/') or value.startswith('//') or value.startswith('/\\'):
        return default
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return default
    if value.startswith('/__login') or value.startswith('/__logout'):
        return default
    return value


def fail_key(handler):
    return (handler.headers.get('X-Real-IP') or handler.headers.get('X-Forwarded-For') or
            handler.client_address[0] or '').split(',')[0].strip()


def is_throttled(key):
    now = time.time()
    with _fails_lock:
        times = [t for t in _fails.get(key, []) if now - t < LOGIN_FAIL_WINDOW]
        if times:
            _fails[key] = times
        else:
            _fails.pop(key, None)
        return len(times) >= LOGIN_FAIL_LIMIT


def record_fail(key):
    now = time.time()
    with _fails_lock:
        times = [t for t in _fails.get(key, []) if now - t < LOGIN_FAIL_WINDOW]
        times.append(now)
        _fails[key] = times


def clear_fails(key):
    with _fails_lock:
        _fails.pop(key, None)


def page(lang, next_url='/', error='', login='', signed_user=None, host=''):
    s = dict((k, v[LANG_IDX.get(lang, 0)]) for k, v in TEXT.items())
    esc = lambda v: html.escape(str(v or ''), quote=True)
    msg = ''
    if error == 'wrong':
        msg = '<div class="msg err" role="alert">%s</div>' % esc(s['wrong'])
    elif error == 'throttled':
        msg = '<div class="msg err" role="alert">%s</div>' % esc(s['throttled'])
    if signed_user is not None:
        body = (
            '<div class="msg ok" role="status">%s</div>'
            '<div class="actions"><a class="btn" href="/">%s</a>'
            '<a class="btn ghost" href="/__logout">%s</a></div>'
        ) % (esc(s['signed'] % signed_user), esc(s['home']), esc(s['logout']))
    else:
        body = (
            '<form method="post" action="/__login" autocomplete="on">'
            '<input type="hidden" name="next" value="%s">'
            '<label for="login">%s</label>'
            '<input id="login" name="login" type="text" value="%s" autocomplete="username" autocapitalize="none" '
            'autocorrect="off" spellcheck="false" required autofocus>'
            '<label for="password">%s</label>'
            '<input id="password" name="password" type="password" autocomplete="current-password" required>'
            '%s<button type="submit" class="btn">%s</button>'
            '</form>'
        ) % (esc(next_url), esc(s['login']), esc(login), esc(s['password']), msg, esc(s['submit']))
    note = esc(s['note'] % (host or 'https')) if host else ''
    return """<!DOCTYPE html>
<html lang="%s"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#0f0f0f">
<title>%s</title>
<style>
*{box-sizing:border-box}
html,body{margin:0;min-height:100%%;background:#0f0f0f;color:#f1f1f1;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;-webkit-text-size-adjust:100%%}
body{display:-webkit-flex;display:flex;-webkit-align-items:center;align-items:center;-webkit-justify-content:center;justify-content:center;padding:22px 14px}
.card{width:100%%;max-width:380px;background:#181818;border:1px solid #2a2a2a;border-radius:18px;padding:22px 20px 18px;box-shadow:0 18px 50px rgba(0,0,0,.45)}
.brand{display:-webkit-flex;display:flex;-webkit-align-items:center;align-items:center;gap:10px;margin-bottom:14px}
.brand svg{width:36px;height:36px;-webkit-flex-shrink:0;flex-shrink:0;display:block}
.brand b{font-size:19px;font-weight:700;letter-spacing:.1px}
h1{margin:0 0 6px;font-size:19px;line-height:1.25;font-weight:650}
.sub{margin:0 0 16px;font-size:13.5px;line-height:1.45;color:#aaa}
label{display:block;margin:11px 0 5px;font-size:12px;color:#aaa;letter-spacing:.2px}
input[type=text],input[type=password]{width:100%%;padding:10px 12px;background:#111;border:1px solid #303030;border-radius:10px;color:#f1f1f1;font:15px/1.3 inherit;-webkit-appearance:none;appearance:none}
input[type=text]:focus,input[type=password]:focus{outline:none;border-color:#3ea6ff;box-shadow:0 0 0 3px rgba(62,166,255,.22)}
.btn{display:-webkit-flex;display:flex;-webkit-align-items:center;align-items:center;-webkit-justify-content:center;justify-content:center;width:100%%;min-height:42px;margin-top:16px;padding:10px 15px;border:0;border-radius:22px;background:#3ea6ff;color:#06131f;font:600 14.5px/1.2 inherit;cursor:pointer;text-decoration:none}
.btn:hover{background:#63b8ff}
.btn:active{-webkit-transform:scale(.98);transform:scale(.98)}
.btn:focus-visible,a:focus-visible{outline:2px solid #3ea6ff;outline-offset:2px}
.btn.ghost{background:#262626;color:#f1f1f1;margin-top:8px}
.btn.ghost:hover{background:#333}
.msg{margin:10px 0 0;padding:9px 11px;border-radius:10px;font-size:13px;line-height:1.4}
.msg.err{background:#3a1818;border:1px solid #7a2c2c;color:#ffd0d0}
.msg.ok{background:#12331f;border:1px solid #1f6b3c;color:#b9f2cd}
.actions{display:block;margin-top:4px}
.note{margin:16px 0 0;padding-top:12px;border-top:1px solid #262626;font-size:11.5px;line-height:1.45;color:#7f7f7f}
</style></head><body>
<div class="card">
  <div class="brand">
    <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="1.5" y="1.5" width="21" height="21" rx="6" fill="#181818" stroke="#333"/><path d="M8 11V8.5a4 4 0 0 1 8 0V11" fill="none" stroke="#3ea6ff" stroke-width="1.9" stroke-linecap="round"/><rect x="6" y="11" width="12" height="9" rx="2.2" fill="#3ea6ff"/><circle cx="12" cy="15.2" r="1.4" fill="#0f0f0f"/><path d="M12 15.8v2.1" stroke="#0f0f0f" stroke-width="1.5" stroke-linecap="round"/></svg>
    <b>Lamplit</b>
  </div>
  <h1>%s</h1>
  <p class="sub">%s</p>
  %s
  <p class="note">%s</p>
</div>
</body></html>""" % (esc(lang), esc(s['title']), esc(s['title']), esc(s['sub']), body, note)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        pass                                            # nginx logs the requests; only logins are logged here

    def _headers(self, code, ctype, length, extra=None):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(length))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'same-origin')
        items = extra.items() if isinstance(extra, dict) else (extra or [])
        for k, v in items:
            self.send_header(k, v)
        self.end_headers()

    def _send(self, code, body=b'', ctype='text/html; charset=utf-8', extra=None):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self._headers(code, ctype, len(body), extra)
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _html(self, code, text, headers=None):
        hd = [('Cache-Control', 'no-store'),
              ('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'")]
        for item in (headers or []):
            hd.append(item)
        self._send(code, text, 'text/html; charset=utf-8', hd)

    def _redirect(self, to, headers=None):
        hd = [('Location', to), ('Cache-Control', 'no-store')]
        for item in (headers or []):
            hd.append(item)
        self._send(303, b'', 'text/plain; charset=utf-8', hd)

    def _cookies(self):
        c = SimpleCookie()
        try:
            c.load(self.headers.get('Cookie') or '')
        except Exception:
            pass
        return c

    def _current_user(self):
        c = self._cookies()
        if COOKIE not in c:
            return None
        return cookie_user(c[COOKIE].value)

    def _authenticated(self):
        return self._current_user() is not None

    def _secure(self):
        return (self.headers.get('X-Forwarded-Proto') or '').split(',')[0].strip().lower() == 'https'

    def _cookie_header(self, value, max_age):
        parts = ['%s=%s' % (COOKIE, value), 'Path=/', 'HttpOnly', 'SameSite=None' if self._secure() else 'SameSite=Lax']
        if self._secure():
            parts.append('Secure')
        parts.append('Max-Age=%d' % max_age)
        if max_age <= 0:
            parts.append('Expires=Thu, 01 Jan 1970 00:00:00 GMT')
        return '; '.join(parts)

    def _next_from(self, query, headers=False):
        if query and 'next' in query:
            return safe_next(query['next'][0])
        if headers:
            return safe_next(self.headers.get('X-Original-URI') or '/')
        return '/'

    def _auth_check(self):
        if not enabled():
            self._send(200, b'', 'text/plain; charset=utf-8', {'Cache-Control': 'no-store'})
            return
        host = self.headers.get('X-Original-Host') or ''
        if not is_protected(host):
            self._send(200, b'', 'text/plain; charset=utf-8', {'Cache-Control': 'no-store'})
            return
        uri = self.headers.get('X-Original-URI') or ''
        path = urlsplit(uri).path
        method = (self.headers.get('X-Original-Method') or self.command).upper()
        if method == 'OPTIONS' or path.startswith('/__') or path in PWA_PUBLIC:
            self._send(200, b'', 'text/plain; charset=utf-8', {'Cache-Control': 'no-store'})
            return
        if self._authenticated():
            self._send(200, b'', 'text/plain; charset=utf-8', {'Cache-Control': 'no-store'})
            return
        self._send(401, b'', 'text/plain; charset=utf-8', {'Cache-Control': 'no-store'})

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        parts = urlsplit(self.path)
        path = parts.path
        query = parse_qs(parts.query)
        if path == '/_lamplit_auth':
            self._auth_check()
            return
        if path == '/healthz':
            body = json.dumps({'status': 'ok', 'enabled': enabled(),
                               'hosts': sorted(protected_hosts()) if enabled() else []}).encode()
            self._send(200, body, 'application/json; charset=utf-8', {'Cache-Control': 'no-store'})
            return
        if path == '/__logout':
            self._redirect('/__login' if enabled() else '/', [('Set-Cookie', self._cookie_header('', 0))])
            return
        if path == '/__login' or (self.headers.get('X-Lamplit-Login') or '') == '1':
            if not enabled():
                self._redirect('/')
                return
            lang = lang_of(self.headers)
            host = host_of(self.headers.get('Host') or self.headers.get('X-Original-Host') or '')
            next_url = self._next_from(query, headers=path != '/__login')
            signed = self._current_user()
            if signed is not None:
                self._html(200, page(lang, next_url, signed_user=signed, host=host))
            else:
                self._html(200, page(lang, next_url, host=host))
            return
        self._send(404, b'Not found\n', 'text/plain; charset=utf-8', {'Cache-Control': 'no-store'})

    def do_POST(self):
        path = urlsplit(self.path).path
        if path != '/__login' and (self.headers.get('X-Lamplit-Login') or '') != '1':
            self._send(404, b'Not found\n', 'text/plain; charset=utf-8', {'Cache-Control': 'no-store'})
            return
        if not enabled():
            self._redirect('/')
            return
        try:
            length = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            length = 0
        if length < 0 or length > MAX_BODY:
            self._send(413, b'Too large\n', 'text/plain; charset=utf-8', {'Cache-Control': 'no-store'})
            return
        body = self.rfile.read(length) if length else b''
        form = parse_qs(body.decode('utf-8', 'replace'))
        login = (form.get('login', [''])[0] or '').strip()[:128]
        password = (form.get('password', [''])[0] or '')[:1024]
        next_url = safe_next((form.get('next', [''])[0] or '/'))
        lang = lang_of(self.headers)
        host = host_of(self.headers.get('Host') or '')
        key = fail_key(self)
        if is_throttled(key):
            log.warning('login throttled for %s', key or '?')
            self._html(429, page(lang, next_url, error='throttled', login=login, host=host))
            return
        user = authenticate(login, password)
        if not user:
            record_fail(key)
            log.warning('failed login for %r from %s', login[:40], key or '?')
            self._html(401, page(lang, next_url, error='wrong', login=login, host=host))
            return
        clear_fails(key)
        ttl = ttl_seconds()
        value = issue_cookie(user, load_accounts()['users'][user][0], ttl)
        log.info('login %r from %s', user, key or '?')
        self._redirect(next_url, [('Set-Cookie', self._cookie_header(value, ttl))])


class AuthServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_server(host='0.0.0.0', port=8091):
    return AuthServer((host, int(port)), Handler)


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    port = int(os.environ.get('PORT') or 8091)
    srv = make_server('0.0.0.0', port)
    accounts = load_accounts()
    log.info('auth gate on :%d, enabled=%s, users=%d, protected hosts=%s', port, accounts['enabled'],
             len(accounts['users']), sorted(protected_hosts()))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == '__main__':
    main()
