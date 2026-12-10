"""The pages (Jinja2 templates in templates/, plus the header shared with Movies, Music and Tube from /shared):
the library, a book, a chapter, settings, the folder picker, profiles and errors. REQ holds this request's profile and
settings (set by the handler)."""
import hashlib, json, os, re, threading, time, zipfile
from urllib.parse import quote, urlencode

import jinja2
from markupsafe import Markup

from chapter import plain_paras, render_chapter
from epub import book_pct, cover_url, parse_epub
from library import allowed_root, file_url, norm, root, scan
from prefs import CUSTOM_BG, CUSTOM_FG, FONT_CSS, FONTS, NUM, THEME_CSS, THEMES, dyn_css, scookie
from storage import BOOKS, HOST, avatar, book_marks, progress, save_progress, users
from texts import LANGS, T


def js_json(obj):
    """JSON safe to embed inside <script>."""
    return json.dumps(obj, ensure_ascii=False).replace('</', '<\\/')


def size_str(n, s=None):
    s = s or {}
    return ('%.1f ' % (n / 1048576.0) + T(s, 'mb')) if n >= 1048576 else ('%d ' % (n // 1024) + T(s, 'kb'))

# ----------------------------------------------------------------------------- templates

HERE = os.path.dirname(os.path.abspath(__file__))
SHARED = os.environ.get('SHARED', '/shared')
P = '/read/'                       # the app's own address; the library is also at /books/ (nginx)
STATIC = {}
for _d in (os.path.join(SHARED, 'static'), os.path.join(HERE, 'static')):
    for _n in ('base.css', 'lib.css', 'lib.js', 'reader.css', 'reader.js'):
        if os.path.exists(os.path.join(_d, _n)):
            with open(os.path.join(_d, _n), 'rb') as _fh:
                _b = _fh.read()
            STATIC[_n] = (_b, hashlib.sha1(_b).hexdigest()[:10])


def static(n):
    return '%sstatic/%s?v=%s' % (P, n, STATIC[n][1])


ENV = jinja2.Environment(loader=jinja2.FileSystemLoader([os.path.join(HERE, 'templates'), os.path.join(SHARED, 'templates')]),
                         autoescape=True, trim_blocks=True, lstrip_blocks=True)
REQ = threading.local()
ENV.globals.update(P=P, static=static, t=lambda k: T(REQ.s, k), langs=LANGS, file_url=lambda b: file_url(b),
                   cover_url=lambda b: cover_url(b), ph_style=lambda b: placeholder_style(b), size=lambda n: size_str(n, REQ.s))
ENV.filters['js'] = lambda o: Markup(js_json(o))


def render(tpl, title, **ctx):
    s = REQ.s
    me = next((u for u in users() if u['id'] == REQ.uid), None)
    return ENV.get_template(tpl).render(title=title, lg=s['lg'], s=s, me=avatar(me) if me else None, **ctx)


def placeholder_style(b):
    return 'background-color:hsl(%d,28%%,40%%)' % (int(b['id'][:4], 16) % 360)


def book_href(b):
    return ('/read/%s/toc' % b['id']) if b['ext'] == 'epub' else file_url(b)


def fmt_date(t):
    return time.strftime('%d.%m.%Y', time.localtime(t))


LIB_SORTS = ('author', 'title', 'added', 'read')


def library(h, q=''):
    """All books (covers or a list, sorted, grouped by author in the list), "Continue reading" on top."""
    s = REQ.s
    prog = progress(REQ.uid)
    books = [dict(b, pct=_pct_read(b, prog), href=book_href(b), key=norm(b['author'] + ' ' + b['title'])) for b in scan()]
    by_rel = dict((b['rel'], b) for b in books)
    recent = [by_rel[rel] for _, rel in sorted(((v.get('t', 0), rel) for rel, v in prog.items() if rel in by_rel),
                                                reverse=True)][:8]
    key = {'title': lambda b: norm(b['title']), 'added': lambda b: -b['mtime'],
           'read': lambda b: -prog.get(b['rel'], {}).get('t', 0)}.get(s['ls'])
    if key:
        books = sorted(books, key=key)
    if q:
        nq = norm(q)
        books = [b for b in books if nq in b['key']]
    return render('library.html', T(s, 'books'), nav='lib', q=q, recent=[] if q else recent, groups=_groups(books, s),
                  total=len(books), sorts=LIB_SORTS)


def _pct_read(b, prog):
    """Percent of an EPUB read by this profile, or None."""
    v = prog.get(b['rel'])
    if not v or b['ext'] != 'epub':
        return None
    try:
        return min(100, int(100 * book_pct(parse_epub(b['path']), v.get('c', 0), v.get('y', 0))))
    except Exception:
        return None


def _groups(books, s):
    """[(author, books)] for the list sorted by author, else [(None, all books)]."""
    if not (s['ls'] == 'author' and s['lv'] == 'list'):
        return [(None, books)]
    groups = []
    for b in books:
        if not groups or groups[-1][0] != b['author']:
            groups.append((b['author'], []))
        groups[-1][1].append(b)
    return groups


def book_page(h, b, info):
    s = REQ.s
    marks = book_marks(REQ.uid, b['rel'])
    prog = progress(REQ.uid).get(b['rel'], {})
    meta = info.get('meta', {})
    idx = dict((p, i) for i, p in enumerate(info['spine']))
    toc = [(lvl, label, idx[p], frag) for lvl, label, p, frag in info['toc'] if p in idx]
    if not toc:
        toc = [(0, T(s, 'part') % (i + 1), i, '') for i in range(len(info['spine']))]
    return render('book.html', b['title'], nav='book', b=b, facts=_facts(b, info, meta, prog, s),
                  desc=plain_paras(meta.get('description')),
                  subjects=', '.join(meta.get('subjects', [])[:8]), toc=toc, cur=prog.get('c', -1), prog=prog,
                  bms=_mark_rows(marks, info, 'b'), qs=_mark_rows(marks, info, 'q'), back=True,
                  here='/read/%s/toc' % b['id'])


def _facts(b, info, meta, prog, s):
    """The book's lines under its title: series, publisher and year, format and size, percent read."""
    facts = []
    if meta.get('series'):
        idx = meta.get('series_index', '')
        try:
            idx = ('%g' % float(idx)) if idx else ''
        except ValueError:
            pass
        facts.append(T(s, 'series') + ': %s%s' % (meta['series'], (' #' + idx) if idx else ''))
    year = re.match(r'\d{4}', meta.get('date', ''))
    pub = ', '.join(x for x in (meta.get('publisher', ''), year.group(0) if year and year.group(0) > '0101' else '') if x)
    if pub:
        facts.append(pub)
    facts.append('EPUB · %s · %s' % (size_str(b['size'], s), T(s, 'chapters') % len(info['spine'])))
    if prog:
        facts.append(T(s, 'read_pct') % int(100 * book_pct(info, prog.get('c', 0), prog.get('y', 0))))
    return facts


def _mark_rows(marks, info, kind):
    """Bookmarks (kind 'b') or quotes ('q') of the book in reading order, with chapter label, percent and date."""
    out = []
    for m in sorted((m for m in marks if m['k'] == kind), key=lambda m: (m['c'], m['y'])):
        raw = m.get('x') or ''
        out.append(dict(m, label=info['labels'][m['c']] if m['c'] < len(info['labels']) else '',
                        text=raw if kind == 'q' or len(raw) <= 140 else raw[:140] + '…',
                        pct=100 * book_pct(info, m['c'], m['y']), date=fmt_date(m.get('t', 0))))
    return out


SVG = {
    'back': '<svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg>',
    'bm': '<svg viewBox="0 0 24 24"><path d="M6 3h12v18l-6-5-6 5z"/></svg>',
    'toc': '<svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h10"/></svg>',
    'marks': '<svg viewBox="0 0 24 24"><path d="M7 3h10v16l-5-4-5 4z"/><path d="M10 8h4"/></svg>',
    'aa': '<svg viewBox="0 0 24 24"><path d="M3 19l5-14 5 14M5 14h6M14 19l3.5-9 3.5 9M15.3 16h4.4"/></svg>',
    'moon': '<svg viewBox="0 0 24 24"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>',
    'sun': '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
}
JS_TEXT = ['end_book', 'bm_added', 'bm_removed', 'q_saved', 'save_fail', 'dimming', 'open_notes', 'part', 'day', 'night']


def chapter_page(h, b, info, n, y, last=False):
    """A chapter: the text (paged by reader.js), the status lines, the menu and the settings sheet; without JavaScript
    a plain page with links."""
    s = REQ.s
    with zipfile.ZipFile(b['path']) as z:
        body, notes = render_chapter(z, info, info['spine'][n], b['id'])
    total = len(info['spine'])
    save_progress(REQ.uid, b['rel'], n, None, total)
    label = info['labels'][n]
    data = dict(b=b['id'], c=n, n=total, y=y, last=last, s=s, cum=info['cum'], titles=info['labels'], ck=scookie(REQ.uid),
                marks=book_marks(REQ.uid, b['rel']), notes=notes, num=NUM, t=dict((k, T(s, k)) for k in JS_TEXT), fonts=FONT_CSS,
                svg=dict(sun=SVG['sun'], moon=SVG['moon']))
    night = s['dn'] == 'night'
    return ENV.get_template('read.html').render(
        title='%s — %s' % (b['title'], label or ('%d / %d' % (n + 1, total))), lg=s['lg'], s=s, b=b, n=n, total=total,
        label=label, body=Markup(body), data=data,
        theme=s['nt'] if night else s['dt'], css=theme_css_all(s), here='/read/%s/%d' % (b['id'], n), svg=SVG, fonts=FONTS,
        themes=THEMES, cbg=CUSTOM_BG, cfg=CUSTOM_FG)


def theme_css_all(s):
    return Markup(THEME_CSS), Markup(dyn_css(s))


def set_href(back, **kw):
    return '/read/_set?%s&r=%s' % (urlencode(kw), quote(back, safe=''))


ENV.globals['set_href'] = set_href


def p_settings(h, msg=''):
    s = REQ.s
    r = root()
    return render('settings.html', T(s, 'settings'), nav='settings', n_books=len(scan()), msg=msg, back=True,
                  root={'path': r, 'name': T(s, 'builtin') if r == BOOKS else os.path.basename(r), 'own': r == BOOKS,
                        'rw': os.access(r, os.W_OK)})


def p_browse(h, cur):
    """The folder picker for the books folder (as in Movies and Music): the built-in folder or one of the host's."""
    cur = os.path.normpath(cur or root())
    if not allowed_root(cur):
        cur = HOST if os.path.isdir(HOST) else BOOKS
    base = BOOKS if cur == BOOKS or cur.startswith(BOOKS + '/') else HOST
    try:
        subs = sorted((x for x in os.listdir(cur) if not x.startswith('.') and x != '@eaDir' and os.path.isdir(os.path.join(cur, x))),
                      key=norm)
    except OSError:
        subs = []
    up = os.path.dirname(cur) if cur != base else ''
    return render('browse.html', T(REQ.s, 'root_pick'), nav='settings', cur=cur, up=up, subs=[(x, os.path.join(cur, x)) for x in subs],
                  bases=[(T(REQ.s, 'builtin'), BOOKS)] + ([(HOST, HOST)] if os.path.isdir(HOST) else []), back=True)


def p_who(h, manage):
    us = [dict(u, av=avatar(u, 96), on=u['id'] == REQ.uid) for u in users()]
    return render('who.html', T(REQ.s, 'who'), nav='who', users=us, manage=manage, can_del=len(us) > 1, back=True)


def p_error(h, text):
    return render('error.html', T(REQ.s, 'error'), nav='', text=text)
