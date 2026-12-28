"""Auth (auth/): the single sign-in form for the https host name(s): check, login, signed cookie, logout, throttle."""
import json, os, sys, threading, urllib.error, urllib.parse, urllib.request
import pytest
from conftest import load


@pytest.fixture
def authsrv(tmp_path, monkeypatch):
    hosts = tmp_path / 'https.hosts'
    hosts.write_text('# test https name\nmedia.example.com 0;\n')
    monkeypatch.setenv('AUTH_HOSTS_FILE', str(hosts))
    monkeypatch.setenv('AUTH_HOSTS', '')
    monkeypatch.delenv('AUTH_USER', raising=False)
    monkeypatch.delenv('AUTH_PASSWORD_HASH', raising=False)
    monkeypatch.setenv('AUTH_TTL_HOURS', '2')
    for m in ('app', 'passwd'):
        sys.modules.pop(m, None)
    app = load('auth', 'app')
    srv = app.make_server('127.0.0.1', 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = 'http://127.0.0.1:%d' % srv.server_address[1]
    yield app, base, hosts
    srv.shutdown()
    srv.server_close()
    t.join(timeout=3)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self, base):
        self.base = base
        self.opener = urllib.request.build_opener(NoRedirect)

    def req(self, method, path, body=None, headers=None):
        hd = dict(headers or {})
        data = None
        if body is not None:
            if isinstance(body, dict):
                data = urllib.parse.urlencode(body).encode('utf-8')
                hd.setdefault('Content-Type', 'application/x-www-form-urlencoded')
            elif isinstance(body, str):
                data = body.encode('utf-8')
            else:
                data = body
        r = urllib.request.Request(self.base + path, data=data, headers=hd, method=method)
        try:
            with self.opener.open(r, timeout=5) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()


@pytest.fixture
def c(authsrv):
    return Client(authsrv[1])


def enable(app, monkeypatch, password='correct horse battery'):
    monkeypatch.setenv('AUTH_USER', 'admin')
    monkeypatch.setenv('AUTH_PASSWORD_HASH', app.hash_password(password, iterations=20000))
    return password


def check(c, host='media.example.com', uri='/movies/', method='GET', cookie=None, **headers):
    hd = {'X-Original-Host': host, 'X-Original-URI': uri, 'X-Original-Method': method}
    if cookie:
        hd['Cookie'] = 'lamplit_session=' + cookie
    hd.update(headers)
    return c.req('GET', '/_lamplit_auth', headers=hd)


def login(c, app, password, next_url='/', ip='10.0.0.1', proto='https', login_name='admin'):
    hd = {'X-Real-IP': ip, 'X-Forwarded-Proto': proto, 'Host': 'media.example.com', 'Accept-Language': 'en'}
    return c.req('POST', '/__login', {'login': login_name, 'password': password, 'next': next_url}, hd)


def test_hash_and_verify(authsrv):
    app, _, _ = authsrv
    h1 = app.hash_password('secret', iterations=20000)
    h2 = app.hash_password('secret', iterations=20000)
    assert h1.startswith('pbkdf2_sha256:20000:') and h1 != h2 and '$' not in h1      # random salt
    assert app.verify_password('secret', h1)
    assert not app.verify_password('wrong', h1)
    assert not app.verify_password('', h1)
    assert not app.verify_password('secret', 'garbage')
    assert not app.verify_password('secret', 'md5$1$a$b')


def test_disabled_gate_passes_everything(authsrv, monkeypatch):
    app, base, _ = authsrv
    c = Client(base)
    assert check(c)[0] == 200
    code, hd, _ = c.req('GET', '/__login')
    assert code == 303 and hd['Location'] == '/'
    code, _, body = c.req('GET', '/healthz')
    assert code == 200 and json.loads(body) == {'status': 'ok', 'enabled': False, 'hosts': []}


def test_check_protected_host_and_lan_hosts(authsrv, monkeypatch):
    app, base, _ = authsrv
    c = Client(base)
    password = enable(app, monkeypatch)
    assert check(c)[0] == 401
    assert check(c, host='192.168.1.58')[0] == 200
    assert check(c, host='thinkcentre.local')[0] == 200
    assert check(c, host='localhost')[0] == 200
    assert check(c, method='OPTIONS')[0] == 200
    assert check(c, uri='/__login?next=/')[0] == 200
    assert check(c, uri='/__touch.js')[0] == 200
    # Chrome fetches the manifest and its icons without cookies: the PWA files are public, the pages and API are not
    for uri in ('/links/manifest.webmanifest', '/links/sw.js', '/links/icon-192.png', '/links/icon-512.png'):
        assert check(c, uri=uri)[0] == 200, uri
    assert check(c, uri='/links/')[0] == 401
    assert check(c, uri='/links/api/links')[0] == 401
    assert check(c, host='media.example.com:443')[0] == 401
    code, hd, _ = login(c, app, password, next_url='/movies/?x=1')
    assert code == 303 and hd['Location'] == '/movies/?x=1'
    cookie_hdr = hd['Set-Cookie']
    assert 'lamplit_session=' in cookie_hdr and 'HttpOnly' in cookie_hdr
    assert 'SameSite=None' in cookie_hdr and 'Secure' in cookie_hdr and 'Max-Age=' in cookie_hdr
    value = cookie_hdr.split('lamplit_session=', 1)[1].split(';', 1)[0]
    assert check(c, cookie=value)[0] == 200
    assert check(c, cookie=value, uri='/links/')[0] == 200
    # tampered or foreign cookie is refused
    assert check(c, cookie=value[:-2] + 'xx')[0] == 401
    assert check(c, cookie=app.issue_cookie('other', app.auth_hash(), 3600))[0] == 401
    # the extra AUTH_HOSTS env adds hosts, the file is reloaded when changed
    monkeypatch.setenv('AUTH_HOSTS', 'extra.test')
    assert check(c, host='extra.test')[0] == 401
    hosts = authsrv[2]
    hosts.write_text('media.example.com 0;\nnew.test 0;\n')
    assert check(c, host='new.test')[0] == 401
    # changing the password invalidates old sessions
    monkeypatch.setenv('AUTH_PASSWORD_HASH', app.hash_password('another password', iterations=20000))
    assert check(c, cookie=value)[0] == 401


def test_login_form_language_next_and_signed_in_page(authsrv, monkeypatch):
    app, base, _ = authsrv
    c = Client(base)
    password = enable(app, monkeypatch)
    code, hd, body = c.req('GET', '/__login?next=' + urllib.parse.quote('/links/groups?g=2', safe=''),
                           headers={'Accept-Language': 'ru-RU,ru;q=0.9', 'Host': 'media.example.com'})
    html = body.decode('utf-8')
    assert code == 200 and 'Вход в Lamplit' in html and 'action="/__login"' in html
    assert 'value="/links/groups?g=2"' in html and 'media.example.com' in html
    assert 'Content-Security-Policy' in hd and 'no-store' in hd.get('Cache-Control', '')
    # the in-place login page (error_page 401 proxy) takes the next URL from the original request header
    code, _, body = c.req('GET', '/anything/else', headers={
        'X-Lamplit-Login': '1', 'X-Original-URI': '/movies/?q=a&b=c', 'Host': 'media.example.com',
        'Accept-Language': 'en'})
    html = body.decode('utf-8')
    assert code == 200 and 'Sign in to Lamplit' in html and 'value="/movies/?q=a&amp;b=c"' in html
    # unauthenticated next URLs are sanitized
    for bad in ('//evil.example/x', 'https://evil.example/', '/\\evil', '/__logout', '/__login?x'):
        code, _, body = c.req('GET', '/__login', headers={'next': bad, 'Accept-Language': 'uk'})
        assert 'value="/"' in body.decode('utf-8')
    # signed-in view and logout
    code, hd, _ = login(c, app, password)
    value = hd['Set-Cookie'].split('lamplit_session=', 1)[1].split(';', 1)[0]
    code, _, body = c.req('GET', '/__login', headers={'Cookie': 'lamplit_session=' + value, 'Accept-Language': 'en'})
    assert code == 200 and 'You are signed in as admin.' in body.decode('utf-8') and '/__logout' in body.decode('utf-8')
    code, hd, _ = c.req('GET', '/__logout', headers={'Cookie': 'lamplit_session=' + value,
                                                     'X-Forwarded-Proto': 'https'})
    assert code == 303 and hd['Location'] == '/__login'
    clear = hd['Set-Cookie']
    assert 'Max-Age=0' in clear and 'Expires=Thu, 01 Jan 1970' in clear and 'Secure' in clear


def test_wrong_password_throttle_and_http_cookie(authsrv, monkeypatch):
    app, base, _ = authsrv
    c = Client(base)
    password = enable(app, monkeypatch)
    code, hd, body = login(c, app, 'nope', ip='10.9.9.9')
    assert code == 401 and 'Wrong login or password.' in body.decode('utf-8')
    assert 'Set-Cookie' not in hd
    code, hd, body = login(c, app, password, login_name='someone', ip='10.9.9.9')
    assert code == 401 and 'Set-Cookie' not in hd
    # ten failures for one address -> 429, another address can still try
    for _ in range(10):
        assert login(c, app, 'nope', ip='10.8.8.8')[0] == 401
    code, _, body = login(c, app, 'nope', ip='10.8.8.8')
    assert code == 429 and 'Too many failed attempts' in body.decode('utf-8')
    assert login(c, app, 'nope', ip='10.7.7.7')[0] == 401
    # a successful login over plain http sets a non-Secure Lax cookie (the http host redirects to https, tests only)
    code, hd, _ = login(c, app, password, ip='10.7.7.7', proto='http')
    assert code == 303 and 'Secure' not in hd['Set-Cookie'] and 'SameSite=Lax' in hd['Set-Cookie']
    # the CLI hashes stdin the same way
    import subprocess
    path = os.path.join(ROOT_AUTH, 'passwd.py')
    out = subprocess.run([sys.executable, path], input='hello123\n', text=True, capture_output=True, check=True)
    assert app.verify_password('hello123', out.stdout.strip())


ROOT_AUTH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'auth')
