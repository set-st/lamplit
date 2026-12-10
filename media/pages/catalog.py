"""The catalogue pages: the start page with continue watching and shelves, catalogue, series, genres, years, search."""
import os, urllib.parse
import colls, jobs, lib, meta
from texts import T
from ui import P, ago, theme_of, POS, page_t, page_size, file_card_data, dir_card_data, scanning, cat_url, item_card_data, series_dirs, cat_filter, \
    card_macros, R, art_url, poster_over_url
from pages.collections import coll_items
from pages.watch import meta_block_data


def continue_row(s):
    """Started and not finished, the latest first: their cards."""
    cont = sorted(((k, v) for k, v in POS().items() if not v.get('w') and v.get('p', 0) > 10), key=lambda kv: -kv[1].get('t', 0))[:16]
    if not cont:
        return []
    fs = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(cont)), [k for k, _ in cont])}
    return [file_card_data(s, fs[k], ago(s, v['t'])) for k, v in cont if k in fs]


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
    its TMDB keywords, then its genre). Returns None or {title, link, row: cards}."""
    th = theme_of(s)
    if th not in SHELF:
        return None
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
        return None
    fids = [x['fids'][0] for x in out]
    files = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(fids)), fids)}
    return {'title': T(s, 'shelf_' + th), 'link': link, 'row': [item_card_data(s, x, files) for x in out]}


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
    jobs.want_thumbs([f['id'] for f in res[:60] if f['thumb'] == 0])
    return page_t(s, qq, 'catalog/search.html', data={'sq': qq}, q=qq, ppl=ppl,
                  dirs=[dir_card_data(s, d) for d in sorted(dres, key=lambda d: lib.natkey(d['path']))[:40]],
                  files=[file_card_data(s, f, os.path.dirname(f['path'])) for f in res[:300]])


def suggest(s, qq):
    """The drop-down under the search field (shared/static/suggest.js): what the catalogue has (a movie, a series),
    people, folders whose names hold every word typed; those that start with it first."""
    words = (qq or '').casefold().split()
    if not words:
        return []
    v = qq.strip().casefold()
    hit = lambda hay: all(w in hay for w in words)
    its = [x for x in meta.items() if hit((x['title'] + ' ' + (x.get('otitle') or '') + ' ' + meta.search_text(x['fids'][0])).casefold())]
    its.sort(key=lambda x: (not x['title'].casefold().startswith(v), -(x['year'] or 0)))
    out = []
    for x in its[:6]:
        fid = x['fids'][0]
        f = lib.q1('SELECT * FROM files WHERE id=?', (fid,))
        c = item_card_data(s, x, {fid: f} if f else {}) or {}
        tv = x['kind'] == 'tv'
        out.append({'u': c.get('url') or P + 'watch/' + fid, 't': x['title'],
                    's': ' · '.join(str(y) for y in (x['year'], ', '.join(x['genres'][:2])) if y),
                    'img': poster_over_url(fid, tv) or P + 'th/%s.jpg' % fid, 'k': T(s, 'sg_series' if tv else 'sg_movie')})
    n = {r['pid']: r['c'] for r in lib.q('SELECT pid, COUNT(*) c FROM credits GROUP BY pid')}
    ppl = [r for r in lib.q('SELECT p.id, p.name, i.photo FROM people p LEFT JOIN person_info i ON i.tmdb=p.tmdb AND p.tmdb>0')
           if n.get(r['id']) and hit(r['name'].casefold())]
    ppl.sort(key=lambda r: (not r['name'].casefold().startswith(v), -n[r['id']]))
    out += [{'u': '%sperson/%d' % (P, r['id']), 't': r['name'], 'img': art_url('profile', r['photo']), 'r': 1,
             'k': T(s, 'sg_person')} for r in ppl[:3]]
    dirs = [d for d in lib.q("SELECT path, name FROM dirs WHERE path!=''") if hit(d['name'].casefold())]
    dirs.sort(key=lambda d: (not d['name'].casefold().startswith(v), lib.natkey(d['path'])))
    out += [{'u': P + 'd/' + urllib.parse.quote(d['path']), 't': lib.dir_title(d['name']), 's': os.path.dirname(d['path']),
             'k': T(s, 'sg_folder')} for d in dirs[:2]]
    return out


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
            cards.append(dir_card_data(s, d))
    f = lib.q1('SELECT * FROM files WHERE id=?', (it['fids'][0],))
    return page_t(s, it['title'], 'catalog/series.html', 'catalog', it=it, dirs=cards, meta=meta_block_data(s, f, episode=False) if f else None)


def cat_data(s, qs, base='catalog', fixed=None, sdef='title', lead=None):
    """The catalogue: described videos with filters and sorting, the values for catalog/list.html (and the next pages).
    Person and genre pages are the same with one filter fixed."""
    qs = dict(qs)
    qs.update(fixed or {})
    fixed = fixed or {}
    its = meta.items()
    res, fl = cat_filter(s, qs, its, sdef)
    o = max(0, int(qs.get('o') or 0)) if (qs.get('o') or '').isdigit() else 0
    n = page_size(CAT_PAGE)
    part = res[o:o + n]
    fids = [f for x in part for f in x['fids'][:1]]
    files = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(fids)), fids)} if fids else {}
    jobs.want_thumbs([i for i, f in files.items() if f['thumb'] == 0])
    results = [c for c in (item_card_data(s, x, files, lead(x) if lead else None) for x in part) if c]
    keep = {k: v for k, v in fl.items() if v and k not in fixed and not (k == 's' and v == sdef)}
    c = {'results': results, 'more_url': cat_url(base, frag=1, o=o + n, **keep) if o + n < len(res) else ''}
    if qs.get('frag'):
        return c
    # filters: [(name, [(value, label)], current)]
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
    sels = []
    if 'k' not in fixed:
        sels.append(('k', (('', T(s, 'c_all')), ('movie', T(s, 'c_movies')), ('tv', T(s, 'c_series'))), fl['k']))
    if 'g' not in fixed:
        sels.append(('g', [('', T(s, 'c_any_genre'))] + [(g, '%s (%d)' % (g, n)) for g, n in sorted(gc.items(), key=lambda kv: lib.natkey(kv[0]))], fl['g']))
    if 'y' not in fixed:
        sels.append(('y', yopts, fl['y']))
    sels.append(('w', (('', T(s, 'c_any_w')), ('0', T(s, 'c_unw')), ('1', T(s, 'c_w'))), fl['w']))
    sels.append(('s', (('title', T(s, 's_title')), ('year_d', T(s, 's_year_d')), ('year_a', T(s, 's_year_a')), ('added', T(s, 's_added'))), fl['s'] or sdef))
    person = None        # the person filter (from a role on the watch page): a chip to drop it
    if fl['p'] and 'p' not in fixed:
        pr = meta.person(int(fl['p'])) if fl['p'].isdigit() else None
        person = {'id': fl['p'], 'name': pr and pr['name'], 'drop': cat_url(base, **{k: v for k, v in keep.items() if k != 'p'})}
    c.update(base=base, q=fl['q'], sels=sels, person=person, keep=bool(keep), total=len(its), found=len(res))
    return c


def cat_frag(c):
    """The next page of the catalogue: its cards and the next "more" button."""
    return card_macros().cards_more(c['results'], c['more_url'])


def p_catalog_page(h, s, qs, base='catalog'):
    """The start page: the catalogue, and above it (without filters) what was started and the holiday shelf."""
    c = cat_data(s, qs, base)
    if qs.get('frag'):
        return cat_frag(c)
    # the same page whatever the filters and sorting
    return page_t(s, T(s, 'app') if base == '' else T(s, 'catalog'), 'catalog/index.html', 'home' if base == '' else 'catalog',
                  scanning=scanning(s), cont=continue_row(s), shelf=shelf(s), **c)


def p_genre(h, s, name, qs):
    c = cat_data(s, qs, 'genre/' + urllib.parse.quote(name), {'g': name})
    return cat_frag(c) if qs.get('frag') else page_t(s, name, 'catalog/genre.html', 'catalog', name=name, **c)


def p_genres(h, s, qs):
    gc = {}
    for x in meta.items():
        for g in x['genres']:
            gc[g] = gc.get(g, 0) + 1
    return page_t(s, T(s, 'genres'), 'catalog/genres.html', 'catalog', genres=sorted(gc.items(), key=lambda kv: (-kv[1], lib.natkey(kv[0]))))


def p_years(h, s, qs):
    yc = {}
    for x in meta.items():
        if x['year']:
            yc[x['year']] = yc.get(x['year'], 0) + 1
    decs = []
    for dec in sorted({y // 10 * 10 for y in yc}, reverse=True):
        ys = sorted((y for y in yc if dec <= y <= dec + 9), reverse=True)
        decs.append({'dec': dec, 'n': sum(yc[y] for y in ys), 'years': [(y, yc[y]) for y in ys]})
    return page_t(s, T(s, 'years'), 'catalog/years.html', 'catalog', decs=decs)
