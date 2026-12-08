"""Shared UI state and helpers: formatting, the settings cookie, profiles (Store, db) and the request's profile, the page frame, cards and grids."""
import json, os, random, re, threading, time, urllib.parse
import lib, meta, play, seasons, web
from texts import LANGS, T


P = '/movies/'


def esc(x):
    return str(x if x is not None else '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def fmt_dur(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return '%d:%02d:%02d' % (h, m, s) if h else '%d:%02d' % (m, s)


def human_size(n):
    return '%.1f GB' % (n / 1e9) if n >= 1e9 else '%d MB' % max(1, round(n / 1e6))


def ago(s, ts):
    u = T(s, 'units').split('|')
    d = max(0, time.time() - ts)
    for lim, div, k in ((60, 1, 0), (3600, 60, 1), (86400, 3600, 2), (1e12, 86400, 3)):
        if d < lim:
            return '%d %s %s' % (d // div, u[k], T(s, 'ago'))


# ================================================================ settings (cookie) and profiles
def settings(h):
    c = cookies(h)
    s = {'lg': 'uk', 'q': 'auto', 'ap': '1', 'th': 'auto'}
    al = (h.headers.get('Accept-Language') or '').lower()
    for lg in LANGS:
        if al.startswith(lg):
            s['lg'] = lg
            break
    for part in (c.get('ms') or '').split('.'):
        k, _, v = part.partition('-')
        if k == 'lg' and v in LANGS:
            s['lg'] = v
        elif k == 'q' and v in ('auto', 'orig', '1080', '720', '480', '360'):
            s['q'] = v
        elif k == 'ap' and v in ('0', '1'):
            s['ap'] = v
        elif k == 'th' and v in TH_OPTS:
            s['th'] = v
    return s


TH_OPTS = ('auto', 'off') + seasons.THEMES


def theme_of(s):
    """The search field's look: by the date, none, or one picked in Settings."""
    th = s.get('th', 'auto')
    return seasons.current(bday=my_bday()) if th == 'auto' else ('' if th == 'off' else th)


def my_bday(uid=None):
    """The birthday ('MM-DD') of the profile, '' when not set."""
    try:
        return (db.idx['users'].get(uid or REQ.uid) or {}).get('bday', '')
    except AttributeError:
        return ''


def bday_today(uid):
    b = my_bday(uid)
    return bool(b) and b == time.strftime('%m-%d')


def settings_cookie(s):
    return 'ms=%s; Path=%s; Max-Age=315360000; SameSite=Lax' % ('.'.join('%s-%s' % (k, s[k]) for k in ('lg', 'q', 'ap', 'th')), P)


def cookies(h):
    out = {}
    for part in (h.headers.get('Cookie') or '').split(';'):
        k, _, v = part.strip().partition('=')
        if k:
            out[k] = urllib.parse.unquote(v)
    return out


def settings_valid(s):
    d = {'lg': 'uk', 'q': 'auto', 'ap': '1', 'th': 'auto'}
    if s.get('th') in TH_OPTS:
        d['th'] = s['th']
    if s.get('lg') in LANGS:
        d['lg'] = s['lg']
    if s.get('q') in ('auto', 'orig', '1080', '720', '480', '360'):
        d['q'] = s['q']
    if str(s.get('ap')) in ('0', '1'):
        d['ap'] = str(s['ap'])
    return d


COLORS = ['#e53935', '#1e88e5', '#43a047', '#fb8c00', '#8e24aa', '#00897b', '#6d4c41', '#3949ab']


class Store:
    """profiles.json: {'order': [ids], 'users': {id: {name, color}}}; users/<id>.json: {'pos': {file id: {p, d, t, w}}}.
    Positions are written at most every 30 s (and on exit)."""
    def __init__(self):
        self.lock = threading.RLock()
        self.dir = os.path.join(lib.DATA, 'users')
        os.makedirs(self.dir, exist_ok=True)
        self.idx_path = os.path.join(lib.DATA, 'profiles.json')
        try:
            self.idx = json.load(open(self.idx_path))
        except Exception:
            self.idx = {'order': [], 'users': {}}
        self.data, self.dirty = {}, set()
        for u in self.idx['order']:
            try:
                self.data[u] = json.load(open(os.path.join(self.dir, u + '.json')))
            except Exception:
                self.data[u] = {'pos': {}}

    def _write(self, path, obj):
        tmp = path + '.tmp'
        with open(tmp, 'w') as fh:
            json.dump(obj, fh, ensure_ascii=False)
        os.replace(tmp, path)

    def save_index(self):
        with self.lock:
            self._write(self.idx_path, self.idx)

    def flush(self):
        with self.lock:
            for u in list(self.dirty):
                if u in self.data:
                    self._write(os.path.join(self.dir, u + '.json'), self.data[u])
            self.dirty.clear()

    def add(self, name):
        with self.lock:
            uid = 'p%d' % int(time.time() * 1000)
            used = {x['color'] for x in self.idx['users'].values()}
            color = next((c for c in COLORS if c not in used), COLORS[len(self.idx['users']) % len(COLORS)])
            self.idx['users'][uid] = {'name': name[:40], 'color': color}
            self.idx['order'].append(uid)
            self.data[uid] = {'pos': {}}
            self.dirty.add(uid)
            self.save_index()
            self.flush()
            return uid

    def remove(self, uid):
        with self.lock:
            if uid in self.idx['users'] and len(self.idx['order']) > 1:
                del self.idx['users'][uid]
                self.idx['order'].remove(uid)
                self.data.pop(uid, None)
                self.save_index()
                try:
                    os.unlink(os.path.join(self.dir, uid + '.json'))
                except OSError:
                    pass


db = Store()
REQ = threading.local()


def pick_user(h):
    uid = cookies(h).get('mu', '')
    if uid not in db.idx['users']:
        if not db.idx['order']:
            db.add(T(settings(h), 'viewer'))
        uid = db.idx['order'][0]
    return uid


def move_positions(moves, added):
    """Scan hook: positions and watched marks follow moved or renamed files."""
    if not moves:
        return
    with db.lock:
        for u, d in db.data.items():
            pos = d.get('pos') or {}
            for a, b in moves.items():
                if a in pos:
                    pos[b] = pos.pop(a)
                    db.dirty.add(u)


def POS():
    return db.data.setdefault(REQ.uid, {'pos': {}})['pos']


lib.ON_SCAN.append(move_positions)


def avatar(uid, size=30):
    u = db.idx['users'].get(uid, {'name': '?', 'color': '#777'})
    if bday_today(uid):        # a party hat on the birthday
        return ('<span class="pav bd" style="width:%dpx;height:%dpx;line-height:%dpx;font-size:%dpx;background:%s"><i>%s</i>'
                '<b class="hat" style="border-width:0 %dpx %dpx;top:-%dpx;left:%dpx"></b></span>') % (
            size, size, size, size * 0.5, esc(u['color']), esc((u['name'] or '?')[:1].upper()),
            int(size * .2), int(size * .42), int(size * .3), int(size * .5 - size * .2))
    return '<span class="pav" style="width:%dpx;height:%dpx;line-height:%dpx;font-size:%dpx;background:%s"><i>%s</i></span>' % (
        size, size, size, size * 0.5, esc(u['color']), esc((u['name'] or '?')[:1].upper()))


# ================================================================ HTML
ICON = {
    'home': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 11l9-8 9 8"/><path d="M5 10v10h5v-6h4v6h5V10"/></svg>',
    'copies': '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/></svg>',
    'files': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h8.5A1.5 1.5 0 0 1 21 9v9.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z"/></svg>',
    'catalog': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M14 15h7M14 19h5"/></svg>',
    'settings': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
    'back': '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" width="26" height="26"><path d="M15 4l-8 8 8 8"/></svg>',
    'search': '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>',
    'act': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 3a9 9 0 1 0 9 9"/><path d="M12 8v5l3 2"/></svg>',
    'folder': '<svg viewBox="0 0 24 24" width="40" height="40" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><path d="M3 6h6l2 2h10v11H3z"/></svg>',
    'logo': '<svg viewBox="0 0 24 24" width="26" height="26"><rect x="1.5" y="3" width="21" height="18" rx="2.5" fill="#00897b"/><g fill="#0f0f0f"><rect x="3.5" y="4.3" width="2" height="1.6" rx=".4"/><rect x="7.5" y="4.3" width="2" height="1.6" rx=".4"/><rect x="11.5" y="4.3" width="2" height="1.6" rx=".4"/><rect x="15.5" y="4.3" width="2" height="1.6" rx=".4"/><rect x="19" y="4.3" width="2" height="1.6" rx=".4"/><rect x="3.5" y="18.1" width="2" height="1.6" rx=".4"/><rect x="7.5" y="18.1" width="2" height="1.6" rx=".4"/><rect x="11.5" y="18.1" width="2" height="1.6" rx=".4"/><rect x="15.5" y="18.1" width="2" height="1.6" rx=".4"/><rect x="19" y="18.1" width="2" height="1.6" rx=".4"/></g><rect x="3.5" y="7.5" width="17" height="9" rx="1" fill="#0a3c37"/><path d="M10.2 9.2l4.6 2.8-4.6 2.8z" fill="#fff"/></svg>',
}

def page(s, title, body, active='', data=None, scripts=''):
    """A whole page (templates/base.html) around the body."""
    d = {'P': P}
    d.update(data or {})
    th = theme_of(s)
    ph, night = T(s, 'search'), ''
    if th in seasons.PH:
        ph = seasons.PH[th][LANGS.index(s['lg'])]
    elif th == 'fools':
        ph = ph[::-1]
    elif th:
        night = seasons.NIGHT[LANGS.index(s['lg'])]
    # the catalogue is the start page; "Files" is the folder view (what the start page used to be)
    nav = [{'href': P + ('' if k == 'catalog' else k), 'on': k == active or (k == 'catalog' and active == 'home'), 'icon': ICON[k],
            'label': T(s, 'files_nav' if k == 'files' else k)} for k in ('catalog', 'files', 'settings')]
    return web.render('base.html', lg=s['lg'], t=lambda k: T(s, k), title=title, theme_css=seasons.css(th), back=active != 'home',
                      icon=ICON, ph=ph, night=night, sq=d.get('sq', ''), nav=nav, busy=len(play.activity()) + (1 if lib.busy() else 0),
                      avatar=avatar(REQ.uid), body=body, data_json=json.dumps(d, ensure_ascii=False).replace('</', '<\\/'), scripts=scripts)


def thumb_img(f, cls=''):
    if f['thumb'] == 1:
        return '<img src="%sth/%s.jpg?v=%d" alt="" loading="lazy"%s>' % (P, f['id'], int(f['thumb_t'] * 10), cls)
    return '<img src="%sth/%s.jpg" alt="" data-wait="%s"%s>' % (P, f['id'], f['id'], cls) if f['thumb'] in (0, 3) else \
        '<img src="%sth/%s.jpg" alt=""%s>' % (P, f['id'], cls)


def res_label(f):
    h = f['h'] or 0
    return '4K' if h >= 1600 else ('1080p' if h >= 1000 else ('720p' if h >= 700 else ('SD' if h else '')))


def poster_over(fid, series=False):
    """A movie's TMDB poster over the left part of its preview frame (episodes keep just their frames)."""
    m = meta.get(fid)
    if not m or (m['kind'] == 'tv') != series:
        return ''
    u = art_url('poster', m.get('poster'))
    return '<img class="pso" src="%s" alt="" loading="lazy">' % u if u else ''


def part_title(s, f):
    """The title of a file; for a movie in several files, with which part it is ("Shogun · part 2/8")."""
    t = meta.display_title(f)
    pts = meta.parts(f['id'])
    if len(pts) > 1 and f['id'] in pts:
        t += ' · %s/%d' % (T(s, 'part_t') % (pts.index(f['id']) + 1), len(pts))
    return t


def file_card(s, f, sub='', sub_html=None, whole=False):
    pos = POS().get(f['id']) or {}
    watched = pos.get('w')
    pct = int(100 * pos['p'] / f['dur']) if pos.get('p') and f['dur'] and not watched else 0
    ep = lib.episode(f['name'])
    nv = len(meta.versions(f['id']))
    return ('<div class="card%s%s" data-id="%s"><a class="th" href="%swatch/%s">%s%s%s%s%s%s%s%s%s</a><a class="t" href="%swatch/%s">%s</a><small>%s</small></div>') % (
        ' w' if watched else '', ' tr' if f['id'] in play.busy_ids() else '', f['id'], P, f['id'], thumb_img(f), poster_over(f['id']),
        '<span class="trc" title="%s">%s</span>' % (T(s, 'act_tr'), ICON['act']),
        '<span class="ep">S%02dE%02d</span>' % ep if ep else '',
        '<span class="res">%s</span>' % res_label(f) if res_label(f) else '',
        '<span class="dur">%s</span>' % fmt_dur(f['dur']) if f['dur'] else '',
        '<i class="pg"><i style="width:%d%%"></i></i>' % pct if pct else '',
        '<span class="wd">&#10003;</span>' if watched else '',
        '<span class="vers" title="%s">%s%d</span>' % (T(s, 'copies_t') % nv, ICON['copies'], nv) if nv > 1 else '',
        P, f['id'], esc(meta.display_title(f) if whole else part_title(s, f)), sub_html if sub_html is not None else esc(sub))


FAN = 4          # defaults of a profile's folder fan: posters at most, degrees between the outer cards
FAN_DEG = 21
STRIP_FROM = 6   # more posters than this: a straight overlapping row instead of the fan, without the frames behind


def PREFS():
    """Settings of the current profile (kept with its positions): fan_n, fan_deg."""
    return db.data.setdefault(REQ.uid, {'pos': {}}).setdefault('prefs', {})


def poster_stack(rows):
    """Posters of the movies and series inside a folder (newest first, each poster once): one poster lies over the
    left part of the collage like on a movie card; two or more are fanned out like slightly turned playing cards."""
    pr = PREFS()
    fan_n, fan_deg = int(pr.get('fan_n', FAN)), float(pr.get('fan_deg', FAN_DEG))
    rnd = pr.get('fan_ord') == 'random'
    if fan_n <= 0:
        return ''
    seen, urls = set(), []
    for r in sorted(rows, key=lambda r: -(r['mtime'] or 0)):
        m = meta.get(r['id'])
        if not m or not m.get('poster') or m['poster'] in seen:
            continue
        u = art_url('poster', m['poster'])
        if u:
            seen.add(m['poster'])
            urls.append(u)
            if len(urls) >= fan_n and not rnd:
                break
    if rnd:                  # any of the folder's posters, shuffled on every page load
        random.shuffle(urls)
        urls = urls[:fan_n]
    if not urls:
        return ''
    if len(urls) == 1:
        return '<img class="pso" src="%s" alt="" loading="lazy">' % urls[0]
    n = len(urls)
    if n > STRIP_FROM:       # many: a straight row over the whole card, the newest on the left and on top
        w = 37.5             # % of the card width a full-height 2:3 poster takes on a 16:9 card
        return '<span class="strip">%s</span>' % ''.join(
            '<img src="%s" alt="" loading="lazy" style="left:%.2f%%">' % (urls[k], k * (100 - w) / (n - 1)) for k in range(n - 1, -1, -1))
    span = min(45.0, 10.0 + 5.0 * (n - 1))   # % of the card width the left edges cover: denser with more posters
    out = ''
    for k, u in enumerate(urls):
        a = (k / (n - 1) - 0.5) * fan_deg    # the fan opens around the middle card
        out += ('<img src="%s" alt="" loading="lazy" style="left:%.1f%%;-webkit-transform:rotate(%.1fdeg);transform:rotate(%.1fdeg)">'
                % (u, 4 + k * span / (n - 1), a, a))
    return '<span class="fan">%s</span>' % out


def dir_card(s, d, title=None, sub=None, over='', href=None, rows=None):
    ids = json.loads(d['thumbs'] or '[]')
    fs = {r['id']: r for r in lib.q('SELECT id,thumb,thumb_t FROM files WHERE id IN (%s)' % ','.join('?' * len(ids)), ids)} if ids else {}
    imgs = [fs[i] for i in ids if i in fs]
    if len(imgs) >= 4:
        inner = '<span class="col">%s</span>' % ''.join(thumb_img(f) for f in imgs[:4])
    elif imgs:
        inner = thumb_img(imgs[0])
    else:
        inner = ''
    sub_rows = rows if rows is not None else lib.q("SELECT id, mtime FROM files WHERE dir=? OR dir LIKE ? ESCAPE '\\'", (d['path'], like_prefix(d['path'])))
    st = poster_stack(sub_rows)
    inner = st if st.startswith('<span class="strip">') else inner + (st or over)
    seen = sum(1 for i in sub_rows if (POS().get(i['id']) or {}).get('w'))
    url = href or P + 'd/' + urllib.parse.quote(d['path'])
    if sub is None:
        sub = '%d %s%s' % (d['n'], T(s, 'files').lower(), (' · %s: %d' % (T(s, 'watched').lower(), seen)) if seen else '')
    return ('<div class="card"><a class="th" href="%s">%s<span class="fic">%s</span></a><a class="t" href="%s">%s</a>'
            '<small>%s</small></div>') % (esc(url), inner, ICON['folder'], esc(url), esc(title or lib.dir_title(d['name'])), sub)


def like_prefix(p):
    return p.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '/%'


def grid(s, cards, cls='grid'):
    return '<div class="%s">%s</div>' % (cls, ''.join(cards)) if cards else '<p class="pad muted">%s</p>' % T(s, 'empty')


def scanning_note(s):
    if lib.STATUS['phase'] != 'idle' and not lib.q1('SELECT 1 FROM files LIMIT 1'):
        return '<p class="pad muted">%s</p>' % T(s, 'scanning')
    return ''


def crumbs(s, path, last_link=False):
    parts = path.split('/') if path else []
    out = ['<a href="%sfiles">%s</a>' % (P, T(s, 'files_nav'))]
    for k in range(len(parts) - 1):
        out.append('<a href="%sd/%s">%s</a>' % (P, urllib.parse.quote('/'.join(parts[:k + 1])), esc(lib.dir_title(parts[k]))))
    if last_link and parts:
        out.append('<a href="%sd/%s">%s</a>' % (P, urllib.parse.quote(path), esc(lib.dir_title(parts[-1]))))
        return '<div class="crumbs">%s</div>' % ' / '.join(out)
    return '<div class="crumbs">%s<b>%s</b></div>' % (' / '.join(out), esc(lib.dir_title(parts[-1])) if parts else '')


def art_url(kind, pth):
    """URL of the local copy of a TMDB image, or '' when there is none."""
    if not pth or not os.path.exists(meta.art_file(kind, pth)):
        return ''
    return '%sart/%s/%s' % (P, kind, pth.lstrip('/'))


def cat_url(base, **kw):
    q = {k: v for k, v in kw.items() if v not in (None, '', 0)}
    return P + base + (('?' + urllib.parse.urlencode(q)) if q else '')


def item_watched(it):
    pos = POS()
    return sum(1 for f in it['fids'] if (pos.get(f) or {}).get('w'))


def item_card(s, it, files, lead=None):
    """A movie as its file card, a series as one card for its folder. lead: a first line of the caption (a person's
    role in it, on their page)."""
    sub = ([lead] if lead else []) + ([str(it['year'])] if it['year'] else [])
    if it['genres']:
        sub.append(', '.join(it['genres'][:3]))
    if it['kind'] == 'tv' and len(it['fids']) > 1:
        d = lib.q1('SELECT * FROM dirs WHERE path=?', (it['dir'],))
        if d:
            seen = item_watched(it)
            sub.append(T(s, 'n_eps') % len(it['fids']) + ((' · %s: %d' % (T(s, 'watched').lower(), seen)) if seen else ''))
            if series_owns(it):
                return dir_card(s, d, it['title'], esc(' · '.join(sub)), poster_over(it['fids'][0], True))
            # seasons side by side among other things (TVShows/Show.S01, TVShows/Show.S02): its own page, its own posters
            sd = lib.q1('SELECT * FROM dirs WHERE path=?', (series_dirs(it)[0],)) or d
            rows = lib.q('SELECT id, mtime FROM files WHERE id IN (%s)' % ','.join('?' * len(it['fids'])), it['fids'])
            return dir_card(s, sd, it['title'], esc(' · '.join(sub)), poster_over(it['fids'][0], True),
                            P + 'series?k=' + urllib.parse.quote(it['key']), rows)
    f = files.get(it['fids'][0])
    if not f:
        return ''
    if it['kind'] == 'movie' and len(it['fids']) > 1:
        sub.append(T(s, 'n_parts') % len(it['fids']))
    if it.get('nv', 1) > 1:
        sub.append(T(s, 'n_vers') % it['nv'])
    if it['kind'] == 'tv':
        sub.insert(0, it['title'])
    return file_card(s, f, ' · '.join(sub), whole=True)   # the movie as a whole: its parts are counted below the title


def series_dirs(it):
    return sorted({r['dir'] for r in lib.q('SELECT dir FROM files WHERE id IN (%s)' % ','.join('?' * len(it['fids'])), it['fids'])},
                  key=lib.natkey)


def series_owns(it):
    """Whether the folder common to a series' episodes holds nothing but that series (described as something else)."""
    mine = set(it['fids'])
    for r in lib.q("SELECT id FROM files WHERE dir=? OR dir LIKE ? ESCAPE '\\'", (it['dir'], like_prefix(it['dir']))):
        if r['id'] in mine:
            continue
        m = meta.get(r['id'])
        if m and meta.key_of(r['id'], m) != it['key']:
            return False
    return True


def cat_filter(s, qs, its, sdef='title'):
    """Apply the catalogue filters of the query string to the entries; returns (entries, filters)."""
    fl = {k: (qs.get(k) or '').strip() for k in ('q', 'g', 'y', 'p', 'k', 'w', 's')}
    out = its
    if fl['k'] in ('movie', 'tv'):
        out = [x for x in out if x['kind'] == fl['k']]
    if fl['g']:
        g = fl['g'].casefold()
        out = [x for x in out if any(y.casefold() == g for y in x['genres'])]
    m = re.match(r'^(\d{4})(?:-(\d{4}))?$', fl['y'])
    if m:
        y0, y1 = int(m.group(1)), int(m.group(2) or m.group(1))
        out = [x for x in out if y0 <= (x['year'] or 0) <= y1]
    if fl['p'].isdigit():
        pid = int(fl['p'])
        out = [x for x in out if pid in x['pids']]
    if fl['w'] in ('0', '1'):
        out = [x for x in out if (item_watched(x) == len(x['fids'])) == (fl['w'] == '1')]
    if fl['q']:
        names = {r['id']: r['name'].casefold() for r in lib.q('SELECT id, name FROM people')}
        words = fl['q'].casefold().split()
        def hay(x):
            return ' '.join([x['title'], x['otitle'], str(x['year'] or '')] + x['genres'] + [names.get(p, '') for p in x['pids']]).casefold()
        out = [x for x in out if all(w in hay(x) for w in words)]
    srt = fl['s'] or sdef
    if srt == 'year_d':
        out = sorted(out, key=lambda x: (-(x['year'] or 0), lib.natkey(x['title'])))
    elif srt == 'year_a':
        out = sorted(out, key=lambda x: (x['year'] or 9999, lib.natkey(x['title'])))
    elif srt == 'added':
        out = sorted(out, key=lambda x: -x['added'])
    else:
        out = sorted(out, key=lambda x: lib.natkey(x['title']))
    return out, fl


def cat_tabs(s, on):
    return '<div class="tabs">%s</div>' % ''.join('<a href="%s%s"%s>%s</a>' % (P, u, ' class="on"' if k == on else '', T(s, k))
                                                  for k, u in (('catalog', ''), ('colls', 'colls'), ('people', 'people'), ('genres', 'genres'), ('years', 'years')))


def msg_line(qs):
    return '<p class="pad" style="color:#3ea6ff;margin:8px 0">%s</p>' % esc(qs['msg']) if qs.get('msg') else ''


class R(Exception):
    def __init__(self, code, body=b'', ctype='text/html; charset=utf-8', headers=None):
        self.code, self.body, self.ctype, self.headers = code, body if isinstance(body, bytes) else body.encode(), ctype, headers or {}
