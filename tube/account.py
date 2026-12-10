"""The YouTube account (cookies) and subscriptions: is the profile signed in (acc), its YouTube subscriptions (cached),
the local ones, the subscribe button's state, importing subscriptions and cookie files."""
import html, json, os, re, sys, time

import store, yt
from common import REQ, _safe, hlg, pool, rm_quiet
from store import U

_subcs = {}     # uid -> {'t', 'list', 'ids'}


class _SubC(object):
    def __getitem__(self, k):
        return _subcs.setdefault(REQ.uid, {'t': 0, 'list': [], 'ids': set()})[k]

    def __setitem__(self, k, v):
        _subcs.setdefault(REQ.uid, {'t': 0, 'list': [], 'ids': set()})[k] = v

    def update(self, **kw):
        _subcs.setdefault(REQ.uid, {'t': 0, 'list': [], 'ids': set()}).update(kw)


subc = _SubC()


def yt_subs(s, force=False):
    """Channels the YouTube account is subscribed to (cached 10 min)."""
    if force or time.time() - subc['t'] > 600:
        lst = _safe(lambda: yt.subscribed_channels(*hlg(s)), None)
        if lst is not None:
            subc.update(t=time.time(), list=lst, ids={x['id'] for x in lst})
    return subc['list']


_accc = {}      # uid -> {'t', 'ok', 'mt'}


def acc():
    """Signed in with working cookies? (checked against YouTube, cached for 10 minutes per profile)"""
    uid = REQ.uid
    c = _accc.setdefault(uid, {'t': 0, 'ok': False, 'mt': None})
    if not yt.logged_in():
        c['ok'] = False
        yt.set_ctx(uid, False)
        return False
    mt = os.path.getmtime(yt.cookies_path())
    if mt != c['mt'] or time.time() - c['t'] > 600:
        a = _safe(lambda: yt.account(), None)
        c.update(t=time.time(), mt=mt, ok=bool(a and not a.get('error')))
    yt.set_ctx(uid, c['ok'])
    return c['ok']


def sub_state(s, cid, title, thumb, state=None):
    """The subscribe button's state for the cd.sub_btn macro: {on, p (its data for api/sub)}."""
    if state is not None:
        on = bool(state)
    elif acc():
        yt_subs(s)
        on = cid in subc['ids']
    else:
        on = cid in U()['subs']
    return {'on': on, 'p': json.dumps({'cid': cid, 'title': title, 'thumb': thumb})}


def my_channels(s):
    """Subscribed channels of the current profile: from the YouTube account, else local."""
    if acc():
        lst = yt_subs(s)
        if lst:
            return [{'id': c['id'], 'title': c['title'], 'thumb': c.get('thumb', '')} for c in lst]
    return [{'id': cid, 'title': x.get('title', ''), 'thumb': x.get('thumb', '')}
            for cid, x in sorted(U()['subs'].items(), key=lambda kv: kv[1].get('title', '').lower())]


# ================================================================ import / export
def do_import(s, text):
    found = {}
    for line in text.splitlines():
        for m in re.finditer(r'(UC[\w-]{22})', line):
            cid = m.group(1)
            title = ''
            cols = [c.strip().strip('"') for c in line.split(',')]
            if len(cols) >= 3 and cols[0] == cid:
                title = ','.join(cols[2:]).strip().strip('"')
            m2 = re.search(r'(?:title|text)="([^"]+)"', line)
            if m2:
                title = html.unescape(m2.group(1))
            found[cid] = title
        if not re.search(r'UC[\w-]{22}', line):
            m = re.search(r'(?:youtube\.com/)?(@[\w.-]+|c/[\w.-]+|user/[\w.-]+)', line.strip())
            if m:
                r = yt.resolve('https://www.youtube.com/' + m.group(1), *hlg(s))
                if r and r[0] == 'channel':
                    found[r[1]] = ''
    with store.db.lock:
        for cid, title in found.items():
            if cid not in U()['subs']:
                U()['subs'][cid] = {'title': title, 'thumb': '', 'ts': time.time()}
        store.db.save()
    pool.submit(fill_channels)
    return len(found)


def fill_channels():
    todo = [(uid, u, cid, x) for uid, u in list(store.db.d['users'].items()) for cid, x in list(u['subs'].items())
            if not (x.get('thumb') and x.get('title'))]
    for uid, u, cid, x in todo:
        try:
            head, _, _ = yt.channel(cid, 'videos')
            with store.db.lock:
                if cid in u['subs']:
                    u['subs'][cid].update({'title': x.get('title') or head['title'], 'thumb': head['thumb']})
                    store.db.save(uid)
        except Exception as e:
            print('fill', cid, e, file=sys.stderr)
        time.sleep(0.5)


def parse_multipart(h, body):
    ct = h.headers.get('Content-Type', '')
    m = re.search(r'boundary=("?)([^";]+)\1', ct)
    out = {}
    if not m:
        return out
    b = ('--' + m.group(2)).encode()
    for part in body.split(b):
        if b'\r\n\r\n' not in part:
            continue
        head, _, val = part.partition(b'\r\n\r\n')
        nm = re.search(rb'name="([^"]*)"', head)
        if nm:
            out[nm.group(1).decode()] = val[:-2] if val.endswith(b'\r\n') else val
    return out


def save_cookies(text):
    """Accept Netscape cookies.txt or a JSON export (list of {domain,name,value,...}); keep youtube/google cookies."""
    lines = []
    t = text.lstrip('\ufeff').strip()
    if t.startswith('[') or t.startswith('{'):
        try:
            data = json.loads(t)
            if isinstance(data, dict):
                data = data.get('cookies', [])
            for c in data:
                dom = c.get('domain', '')
                if not dom.lstrip('.').endswith(('youtube.com', 'google.com')):
                    continue
                exp = int(c.get('expirationDate') or c.get('expires') or 0)
                lines.append('\t'.join([dom, 'TRUE' if dom.startswith('.') else 'FALSE', c.get('path', '/'),
                                        'TRUE' if c.get('secure') else 'FALSE', str(max(exp, 0)), c.get('name', ''), c.get('value', '')]))
        except Exception:
            return False
    else:
        for line in t.splitlines():
            ln = line.strip('\r')
            core = ln[10:] if ln.startswith('#HttpOnly_') else ln
            if core.startswith('#') or not core.strip():
                continue
            parts = core.split('\t')
            if len(parts) >= 7 and parts[0].lstrip('.').endswith(('youtube.com', 'google.com')):
                lines.append(ln)
    if not any('youtube.com' in l for l in lines):
        return False
    tmp = yt.cookies_path() + '.tmp'
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as fh:
            fh.write('# Netscape HTTP Cookie File\n' + '\n'.join(lines) + '\n')
        os.replace(tmp, yt.cookies_path())
    finally:
        rm_quiet(tmp)
    after_cookie_change()
    return True


def after_cookie_change():
    yt.clear_cache()
    with yt._info_cache.lock:
        yt._info_cache.d.clear()
    subc.update(t=0, list=[], ids=set())
    _accc.pop(REQ.uid, None)
