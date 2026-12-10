"""HTML from the templates (Jinja2) and the static files: page() renders a whole page, frag() a part sent alone,
cards() prepares videos / channels / playlists for the card macro. See app.py for how the templates are organised."""
import gzip, hashlib, json, os, re, urllib.parse

import jinja2

import cache, store, stream
from common import P, REQ, R, img
from store import COLORS, progress, uname
from texts import T

HERE = os.path.dirname(os.path.abspath(__file__))
SHARED = os.environ.get('SHARED', '/shared')     # shared/ (the same for Movies, Music and Tube): base.css, shared/ui.html

ICON = {'home': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 11l9-8 9 8"/><path d="M5 10v10h5v-6h4v6h5V10"/></svg>', 'subs': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="13" rx="2"/><path d="M10 9l5 2.5-5 2.5z" fill="currentColor"/><path d="M7 21h10"/></svg>', 'library': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6h11M4 11h11M4 16h7"/><path d="M16 14l5 3-5 3z" fill="currentColor"/></svg>', 'settings': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
        # the background tasks button; the marks on a card: saved on the server, in the server's cache
        'act': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 3a9 9 0 1 0 9 9" /><path d="M12 8v5l3 2"/></svg>',
        'saved': '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11M7 10l5 5 5-5M5 20h14"/></svg>',
        'cached': '<svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M13 2L4 14h7l-1 8 9-12h-7z"/></svg>'}

STATIC = {}       # styles and scripts: name -> (bytes, gzipped bytes, short hash); served as static/<name>?v=<hash>
for _d in (os.path.join(SHARED, 'static'), os.path.join(HERE, 'static')):
    for _n in sorted(os.listdir(_d)):
        _b = open(os.path.join(_d, _n), 'rb').read()
        STATIC[_n] = (_b, gzip.compress(_b, 9), hashlib.sha1(_b).hexdigest()[:10])
CTYPE = {'.css': 'text/css; charset=utf-8', '.js': 'application/javascript; charset=utf-8'}


def static_url(name):
    return '%sstatic/%s?v=%s' % (P, name, STATIC[name][2])


env = jinja2.Environment(loader=jinja2.FileSystemLoader([os.path.join(HERE, 'templates'), os.path.join(SHARED, 'templates')]),
                         autoescape=True, trim_blocks=True, lstrip_blocks=True)
env.globals.update(P=P, static=static_url, icon=ICON, t=lambda k: T(REQ.s, k))


def render(name, /, **kw):
    return env.get_template(name).render(**kw)


def macros(name):
    """A template's macros as a module: macros('parts/cards.html').grid(cards) -> Markup."""
    return env.get_template(name).module


def av(uid, size=30):
    """A profile's avatar, for ui.avatar() (shared/ui.html)."""
    u = store.db.d['users'][uid]
    return {'size': size, 'fs': int(size * .5), 'color': u.get('color', COLORS[0]), 'ini': uname(REQ.s, uid)[:1].upper()}


def cards(its, row=False, cur=None):
    """Videos, channels and playlists as the card macro (parts/cards.html) wants them: links, watched %, marks."""
    cset, sset = cache.local_sets()
    out = []
    for v in its:
        c = dict(v)
        if v['type'] == 'channel':
            c['img'] = img(v.get('thumb'))
        elif v['type'] == 'playlist':
            c['href'] = v.get('href') or '%splaylist?list=%s' % (P, v['id'])
            m = re.search(r'(\d[\d\s\u00a0.,]*)\s*(?:відео|видео|videos?)', v.get('count') or '')
            if m:      # the playlist page's meta line ("Playlist · 89 videos · 1,329,255 views") -> 89
                c['count'] = m.group(1).strip()
            c['th'] = img(v.get('thumb')) or (P + 'vi/%s/mq' % v['first'] if v.get('first') else '')
        else:
            c['href'] = '%swatch?v=%s' % (P, v['id']) + ('&list=' + v['list'] if v.get('list') else '')
            c.update(row=row, cur=v['id'] == cur, pr=progress(v['id']), saved=v['id'] in sset, cached=v['id'] in cset,
                     meta=' · '.join(x for x in (v.get('views'), v.get('when')) if x))
        out.append(c)
    return out


def frag(its=None, more=None, row=False, html=None):
    """A part of a page sent alone: the next cards with the next "More", or ready HTML (Markup from a macro)."""
    if html is None:
        html = macros('parts/cards.html').frag(cards(its, row), more)
    return R(200, str(html).encode())


def page(s, title, tpl, active='', data=None, **kw):
    """A whole page: templates/<tpl> (extends base.html) with the header's values and the page data (window.D)."""
    d = {'P': P}
    if data:
        d.update(data)
    # the settings link remembers where it was opened from (its close button returns there)
    cur = getattr(REQ, 'path', P)
    back = (data or {}).get('back') if active == 'settings' else cur
    if not back or not back.startswith(P) or back.startswith(P + 'settings'):
        back = P
    href = {k: P + ('' if k == 'home' else k) for k in ('home', 'subs', 'library')}
    href['settings'] = P + 'settings?back=' + urllib.parse.quote(back, safe='')
    nav = [{'href': href[k], 'on': k == active, 'icon': ICON[k], 'label': T(s, k)} for k in ('home', 'subs', 'library', 'settings')]
    return render(tpl, s=s, lg=s['lg'], title=title, light=s['th'] == 'light', back=active != 'home',
                  sq=(data or {}).get('sq', ''), nav=nav, nact=len(stream.activity()), me=av(REQ.uid, 30),
                  who_title=uname(s, REQ.uid), data_json=json.dumps(d, ensure_ascii=False).replace('</', '<\\/'), **kw)


def strip(chans, limit=40):
    """Channels with their picture's URL, for the cd.ch_strip macro and the channel list."""
    return [dict(c, img=img(c['thumb']) or P + 'chimg/' + c['id']) for c in chans[:limit]]


IMAGES = {}
for _n in ('icon.png', 'favicon.png'):
    try:
        IMAGES[_n] = open(os.path.join(HERE, _n), 'rb').read()
    except OSError:
        pass


# hls.js (Apache-2.0, vendor/) for browsers without native HLS (Firefox); sent gzip-compressed
try:
    HLSJS = gzip.compress(open(os.path.join(HERE, 'vendor', 'hls.min.js'), 'rb').read(), 9)
except OSError:
    HLSJS = None
