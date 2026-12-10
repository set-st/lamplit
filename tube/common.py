"""Shared basics of Tube: paths and port, the request's thread-local context (REQ), the visitor's settings cookie,
formatting helpers and the HTTP response exception R (raised or returned by page handlers)."""
import html, os, re, sys, threading, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor

import cache
from texts import LANGS, T

DATA = os.environ.get('TUBE_DATA', '/data')
P = '/tube/'
PORT = int(os.environ.get('PORT', '8095'))
IMG = os.path.join(DATA, 'img')
os.makedirs(IMG, exist_ok=True)
os.makedirs(cache.CACHE, exist_ok=True)
esc = lambda s: html.escape(str(s or ''), quote=True)
pool = ThreadPoolExecutor(8)
REQ = threading.local()     # the current request: uid, chosen, s (settings), path


def log_err(*a):
    print(*a, file=sys.stderr, flush=True)


def _safe(f, default):
    try:
        return f()
    except Exception as e:
        print('error:', e, file=sys.stderr)
        return default


def rm_quiet(path):
    """Remove a temporary file if it is still there."""
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass
    except OSError as e:
        log_err('cannot remove', path, e)


# ================================================================ settings (cookie)
SPEC = {'lg': ('uk', LANGS), 'th': ('dark', ('dark', 'light')), 'q': ('720', ('360', '480', '720', '1080')),
        'ap': ('1', ('0', '1')), 'sp': ('1', ('0.75', '1', '1.25', '1.5', '1.75', '2')),
        'fs': ('1', ('0', '1')), 'gl': ('UA', None)}


def settings(h):
    c = {}
    for part in (h.headers.get('Cookie') or '').split(';'):
        k, _, v = part.strip().partition('=')
        if k == 'ts':
            for kv in urllib.parse.unquote(v).split('&'):
                a, _, b = kv.partition('=')
                c[a] = b
    s = {}
    for k, (d, allowed) in SPEC.items():
        v = c.get(k, '')
        if allowed is None:
            v = v.upper() if re.match(r'^[A-Za-z]{2}$', v) else d
        elif v not in allowed:
            v = d
        s[k] = v
    if 'lg' not in c:
        al = (h.headers.get('Accept-Language') or '').lower()
        for code in re.findall(r'[a-z]{2}', al):
            if code in LANGS:
                s['lg'] = code
                break
    return s


def cookie(s):
    v = urllib.parse.quote('&'.join('%s=%s' % (k, s[k]) for k in SPEC))
    return 'ts=%s; Path=/tube/; Max-Age=315360000' % v


def hlg(s):
    return s['lg'], s['gl']


def safe_back(b):
    return b if b.startswith(P) and not b.startswith(P + 'settings') and not re.search(r'[\r\n]', b) else P


# ================================================================ formatting
def fmt_dur(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return '%d:%02d:%02d' % (h, m, s) if h else '%d:%02d' % (m, s)


def ago(s, ts):
    u = T(s, 'units').split('|')
    d = max(0, time.time() - ts)
    for lim, div, i in ((60, 1, 0), (3600, 60, 1), (86400, 3600, 2), (604800, 86400, 3), (2629800, 604800, 4),
                        (31557600, 2629800, 5), (1e12, 31557600, 6)):
        if d < lim:
            n = int(d // div)
            return '%d %s %s' % (n, u[i], T(s, 'ago')) if s['lg'] != 'en' else '%d %s ago' % (n, u[i])
    return ''


def short_num(n):
    for lim, suf in ((1e9, 'B'), (1e6, 'M'), (1e3, 'K')):
        if n >= lim:
            v = n / lim
            return ('%.1f' % v).rstrip('0').rstrip('.') + suf
    return str(n)


def human_size(n):
    return '%.1f GB' % (n / 1e9) if n >= 1e9 else '%d MB' % max(1, round(n / 1e6))


def img(u):
    if not u:
        return ''
    if u.startswith('//'):
        u = 'https:' + u
    return P + 'img?u=' + urllib.parse.quote(u, safe='')


def links(t):
    """Text with its http(s) links, for the linkify macro (parts/common.html): [{'t': text} or {'u': url}]."""
    out, pos = [], 0
    for m in re.finditer(r'https?://[^\s<>"]+', t or ''):
        out += [{'t': t[pos:m.start()]}, {'u': m.group(0)}]
        pos = m.end()
    return out + [{'t': (t or '')[pos:]}]


# ================================================================ HTTP responses
class R(Exception):
    def __init__(self, code, body=b'', ctype='text/html; charset=utf-8', headers=None):
        self.code, self.body, self.ctype, self.headers = code, body, ctype, headers or {}


def redirect(u, headers=None):
    h = {'Location': u}
    h.update(headers or {})
    return R(302, b'', headers=h)


def notfound():
    return R(404, b'not found', 'text/plain')
