"""The catalogue pages: the start page with continue watching and shelves, catalogue, series, genres, years, search."""
import os, urllib.parse
import colls, lib, meta
from texts import T
from ui import P, esc, ago, theme_of, POS, ICON, page, file_card, dir_card, grid, scanning_note, cat_url, item_card, series_dirs, cat_filter, cat_tabs, R
from pages.collections import coll_items
from pages.watch import meta_block


def continue_row(s):
    """Started and not finished, the latest first."""
    cont = sorted(((k, v) for k, v in POS().items() if not v.get('w') and v.get('p', 0) > 10), key=lambda kv: -kv[1].get('t', 0))[:16]
    if not cont:
        return ''
    fs = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(cont)), [k for k, _ in cont])}
    cards = [file_card(s, fs[k], ago(s, v['t'])) for k, v in cont if k in fs]
    return '<h2>%s</h2>%s' % (T(s, 'continue'), grid(s, cards, 'hrow')) if cards else ''


# holiday shelves on the home page: collections named like (any part), TMDB keywords (exact), genres (exact, any language)
SHELF = {
    'newyear': (('новоріч', 'новогод', 'різдв', 'рождеств', 'christmas', 'new year', 'xmas'),
                ('christmas', 'christmas eve', 'christmas party', 'christmas spirit', 'christmas tree', 'santa claus', 'new year', "new year's eve"), ()),
    'halloween': (('гелловін', 'хелловін', 'хэллоуин', 'halloween', 'жахи', 'ужас', 'horror'),
                  ('halloween', 'haunted house', 'trick or treating', 'zombie', 'vampire', 'supernatural horror', 'slasher'), ('жахи', 'ужасы', 'horror')),
    'valentine': (('романт', 'кохан', 'любов', 'romance', 'love'),
                  ('romantic comedy', 'love at first sight', "valentine's day", 'love triangle', 'wedding'),
                  ('мелодрама', 'romance')),
}


def shelf(s):
    """In the days of a holiday: a row of what the library has for it (a matching collection first, then the entries with
    its TMDB keywords, then its genre)."""
    th = theme_of(s)
    if th not in SHELF:
        return ''
    names, kws, genres = SHELF[th]
    by = {x['key']: x for x in meta.items()}
    out, link = [], ''
    for c in sorted(colls.all_(), key=lambda c: lib.natkey(c['name'])):
        if any(w in c['name'].casefold() for w in names):
            its = coll_items(c, by)
            out += [x for x in its if x not in out]
            link = link or '%scoll/%d' % (P, c['id'])
    for e in sorted(colls.kw_index().values(), key=lambda e: -len(e['items'])):
        if e['name'].casefold() in kws:
            out += [by[x['key']] for x in sorted(e['items'], key=lambda x: lib.natkey(x['title'])) if x['key'] in by and by[x['key']] not in out]
    if genres:
        out += sorted((x for x in by.values() if x not in out and any(g.casefold() in genres for g in x['genres'])), key=lambda x: -x['added'])
    out = out[:24]
    if not out:
        return ''
    fids = [x['fids'][0] for x in out]
    files = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(fids)), fids)}
    h = T(s, 'shelf_' + th)
    return '<h2>%s</h2>%s' % (('<a href="%s">%s</a>' % (link, h)) if link else h, grid(s, [item_card(s, x, files) for x in out], 'hrow'))


def p_search(h, s, qs):
    qq = (qs.get('q') or '').strip()
    words = qq.casefold().split()
    res = []
    ppl = []
    if words:
        names = {r['fid']: r['n'].casefold() for r in lib.q('SELECT c.fid, group_concat(p.name, \' \') n FROM credits c '
                                                             'JOIN people p ON p.id=c.pid GROUP BY c.fid')}
        for r in lib.q('SELECT * FROM files'):
            hay = r['path'].casefold().replace('.', ' ').replace('_', ' ') + ' ' + meta.search_text(r['id']) + ' ' + names.get(meta.src(r['id']), '')
            if all(w in hay for w in words):
                res.append(r)
        ppl = [r for r in lib.q('SELECT * FROM people ORDER BY name') if all(w in r['name'].casefold() for w in words)][:40]
        res.sort(key=lambda f: lib.natkey(f['path']))
    dres = [d for d in lib.q("SELECT * FROM dirs WHERE path!=''") if words and all(w in d['path'].casefold() for w in words)
            and all(w in d['name'].casefold() for w in words)]
    body = '<div class="crumbs"><b>%s: %s</b></div>' % (T(s, 'search'), esc(qq))
    if ppl:
        body += '<div class="chips pad">%s</div>' % ''.join('<a href="%sperson/%d">%s</a>' % (P, r['id'], esc(r['name'])) for r in ppl)
    if dres:
        body += grid(s, [dir_card(s, d) for d in sorted(dres, key=lambda d: lib.natkey(d['path']))[:40]])
    body += grid(s, [file_card(s, f, os.path.dirname(f['path'])) for f in res[:300]]) if res else (
        '' if dres or ppl else '<p class="pad muted">%s</p>' % T(s, 'nores'))
    lib.want_thumbs([f['id'] for f in res[:60] if f['thumb'] == 0])
    return page(s, qq, body, data={'sq': qq})


CAT_PAGE = 48


def p_series(h, s, qs):
    """A series whose seasons lie in separate folders without one of their own: those folders."""
    it = next((x for x in meta.items() if x['key'] == qs.get('k')), None)
    if not it:
        raise R(404, 'not found')
    cards = []
    for dp in series_dirs(it):
        d = lib.q1('SELECT * FROM dirs WHERE path=?', (dp,))
        if d:
            cards.append(dir_card(s, d))
    f = lib.q1('SELECT * FROM files WHERE id=?', (it['fids'][0],))
    body = ('<div class="crumbs"><a href="%scatalog?k=tv">%s</a> / <b>%s</b></div>%s%s') % (
        P, T(s, 'catalog'), esc(it['title']), grid(s, cards), meta_block(s, f) if f else '')
    return page(s, it['title'], body, 'catalog')


def p_catalog(h, s, qs, base='catalog', fixed=None, head='', sdef='title', lead=None):
    """The catalogue: described videos with filters and sorting. Person and genre pages are the same with one filter fixed."""
    qs = dict(qs)
    qs.update(fixed or {})
    its = meta.items()
    res, fl = cat_filter(s, qs, its, sdef)
    o = max(0, int(qs.get('o') or 0)) if (qs.get('o') or '').isdigit() else 0
    part = res[o:o + CAT_PAGE]
    fids = [f for x in part for f in x['fids'][:1]]
    files = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(fids)), fids)} if fids else {}
    lib.want_thumbs([i for i, f in files.items() if f['thumb'] == 0])
    cards = ''.join(item_card(s, x, files, lead(x) if lead else None) for x in part)
    keep = {k: v for k, v in fl.items() if v and k not in (fixed or {}) and not (k == 's' and v == sdef)}
    more = ('<div class="morew"><a href="#" class="btn more" data-u="%s">%s</a></div>' % (
        esc(cat_url(base, frag=1, o=o + CAT_PAGE, **keep)), T(s, 'more'))) if o + CAT_PAGE < len(res) else ''
    if qs.get('frag'):
        return cards + more
    # filters
    def sel(name, opts, cur):
        return '<select class="btn" name="%s" onchange="this.form.submit()">%s</select>' % (name, ''.join(
            '<option value="%s"%s>%s</option>' % (esc(v), ' selected' if v == cur else '', esc(l)) for v, l in opts))
    gc, yc = {}, {}
    for x in its:
        for g in x['genres']:
            gc[g] = gc.get(g, 0) + 1
        if x['year']:
            yc[x['year']] = yc.get(x['year'], 0) + 1
    yopts = [('', T(s, 'c_any_year'))]
    for dec in sorted({y // 10 * 10 for y in yc}, reverse=True):
        yopts.append(('%d-%d' % (dec, dec + 9), '%d–%d (%d)' % (dec, dec + 9, sum(n for y, n in yc.items() if dec <= y <= dec + 9))))
        yopts += [(str(y), ' %d (%d)' % (y, yc[y])) for y in sorted((y for y in yc if dec <= y <= dec + 9), reverse=True)]
    if fl['y'] and fl['y'] not in [v for v, _ in yopts]:
        yopts.append((fl['y'], fl['y']))
    form = '<form class="flt" method="get" action="%s%s">' % (P, base)
    form += '<input type="text" name="q" value="%s" placeholder="%s"> ' % (esc(fl['q']), T(s, 'c_find'))
    if 'k' not in (fixed or {}):
        form += sel('k', (('', T(s, 'c_all')), ('movie', T(s, 'c_movies')), ('tv', T(s, 'c_series'))), fl['k'])
    if 'g' not in (fixed or {}):
        form += sel('g', [('', T(s, 'c_any_genre'))] + [(g, '%s (%d)' % (g, n)) for g, n in sorted(gc.items(), key=lambda kv: lib.natkey(kv[0]))], fl['g'])
    if 'y' not in (fixed or {}):
        form += sel('y', yopts, fl['y'])
    form += sel('w', (('', T(s, 'c_any_w')), ('0', T(s, 'c_unw')), ('1', T(s, 'c_w'))), fl['w'])
    form += sel('s', (('title', T(s, 's_title')), ('year_d', T(s, 's_year_d')), ('year_a', T(s, 's_year_a')), ('added', T(s, 's_added'))), fl['s'] or sdef)
    if fl['p'] and 'p' not in (fixed or {}):
        pr = meta.person(int(fl['p'])) if fl['p'].isdigit() else None
        form += '<input type="hidden" name="p" value="%s">' % esc(fl['p'])
        if pr:
            form += '<span class="fchip">%s<a href="%s">&times;</a></span>' % (esc(pr['name']), esc(cat_url(base, **{k: v for k, v in keep.items() if k != 'p'})))
    form += '<button class="btn">%s</button>' % ICON['search']
    if keep:
        form += ' <a class="btn" href="%s%s">%s</a>' % (P, base, T(s, 'c_reset'))
    form += '</form>'
    body = (head or cat_tabs(s, 'catalog')) + form
    if not its:
        body += '<p class="pad muted">%s</p>' % T(s, 'c_empty')
    else:
        body += '<p class="pad muted" style="margin:4px 0">%s</p>' % (T(s, 'c_found') % len(res))
        body += ('<div class="grid">%s%s</div>' % (cards, more)) if cards else '<p class="pad muted">%s</p>' % T(s, 'nores')
    return body


def p_catalog_page(h, s, qs, base='catalog'):
    """The start page: the catalogue, and above it (without filters) what was started and the holiday shelf."""
    body = p_catalog(h, s, qs, base)
    if qs.get('frag'):
        return body
    top = scanning_note(s) + continue_row(s) + shelf(s)     # the same page whatever the filters and sorting
    if top:
        tabs = cat_tabs(s, 'catalog')
        body = tabs + top + '<h2>%s</h2>' % T(s, 'catalog') + body[len(tabs):]
    return page(s, T(s, 'app') if base == '' else T(s, 'catalog'), body, 'home' if base == '' else 'catalog')


def p_genre(h, s, name, qs):
    head = cat_tabs(s, 'genres') + '<div class="crumbs"><a href="%sgenres">%s</a> / <b>%s</b></div>' % (P, T(s, 'genres'), esc(name))
    body = p_catalog(h, s, qs, 'genre/' + urllib.parse.quote(name), {'g': name}, head)
    return body if qs.get('frag') else page(s, name, body, 'catalog')


def p_genres(h, s, qs):
    gc = {}
    for x in meta.items():
        for g in x['genres']:
            gc[g] = gc.get(g, 0) + 1
    body = cat_tabs(s, 'genres') + '<div class="chips pad" style="margin-top:10px">%s</div>' % ''.join(
        '<a href="%sgenre/%s">%s<small>%d</small></a>' % (P, urllib.parse.quote(g), esc(g), n)
        for g, n in sorted(gc.items(), key=lambda kv: (-kv[1], lib.natkey(kv[0]))))
    if not gc:
        body += '<p class="pad muted">%s</p>' % T(s, 'c_empty')
    return page(s, T(s, 'genres'), body, 'catalog')


def p_years(h, s, qs):
    yc = {}
    for x in meta.items():
        if x['year']:
            yc[x['year']] = yc.get(x['year'], 0) + 1
    body = cat_tabs(s, 'years') + '<div class="yrs">'
    for dec in sorted({y // 10 * 10 for y in yc}, reverse=True):
        ys = sorted((y for y in yc if dec <= y <= dec + 9), reverse=True)
        body += '<h3><a href="%scatalog?y=%d-%d&amp;s=year_d">%d–%d</a> <small>%d</small></h3><div class="chips">%s</div>' % (
            P, dec, dec + 9, dec, dec + 9, sum(yc[y] for y in ys),
            ''.join('<a href="%scatalog?y=%d">%d<small>%d</small></a>' % (P, y, y, yc[y]) for y in ys))
    body += '</div>'
    if not yc:
        body += '<p class="pad muted">%s</p>' % T(s, 'c_empty')
    return page(s, T(s, 'years'), body, 'catalog')
