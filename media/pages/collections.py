"""The collections pages: list, finder (themes, suggestions), one collection and its form."""
import urllib.parse
import colls, jobs, lib, meta
from texts import T
from ui import P, page_t, page_size, poster_stack_data, art_url, item_card_data, cat_filter


# ---------------------------------------------------------------- collections
def coll_items(c, by_key):
    its = [by_key[k] for k in colls.keys(c['id']) if k in by_key]
    if c['kind'] == 'franchise':
        return sorted(its, key=lambda x: (x['year'] or 9999, lib.natkey(x['title'])))
    return sorted(its, key=lambda x: lib.natkey(x['title']))


def coll_card_data(s, c, its, gone=0):
    """A collection like a folder (parts/cards.html dir_card): frames of its first four entries, their posters fanned over
    them (in its order); gone: how many of its entries have no files any more."""
    first = [x['fids'][0] for x in its]
    fs = {r['id']: r for r in lib.q('SELECT id, thumb, thumb_t FROM files WHERE id IN (%s)' % ','.join('?' * len(first)), first)} if first else {}
    st = poster_stack_data([{'id': i, 'mtime': -k} for k, i in enumerate(first)])
    return {'kind': 'dir', 'url': '%scoll/%d' % (P, c['id']), 'title': c['name'], 'sub': '%s · %s' % (T(s, 'k_' + c['kind']), T(s, 'coll_n') % len(its)),
            'gone': gone, 'imgs': [] if st and st['mode'] == 'strip' else [fs[i] for i in first if i in fs],    # the row of posters covers the frames
            'stack': st, 'over': '', 'icon': 'catalog'}


def coll_cards(s, kind=None, nonempty=False):
    by = {x['key']: x for x in meta.items()}
    out = []
    for c in sorted(colls.all_(), key=lambda c: lib.natkey(c['name'])):
        if kind and c['kind'] != kind:
            continue
        its = coll_items(c, by)
        if its or not nonempty:
            out.append(coll_card_data(s, c, its, 0 if nonempty else len(colls.missing(c['id'], by))))
    return out


def p_colls(h, s, qs):
    groups = [(k, cards) for k, cards in ((k, coll_cards(s, k)) for k in colls.KINDS) if cards]
    return page_t(s, T(s, 'colls'), 'collections/index.html', 'catalog', msg=qs.get('msg'), kinds=colls.KINDS, groups=groups)


def p_colls_find(h, s, qs):
    """Franchises and themes found on TMDB among the described movies, and the import of a TMDB list."""
    key = bool(meta.key())
    return page_t(s, T(s, 'find_h'), 'collections/find.html', 'catalog', msg=qs.get('msg'), key=key,
                  sg=suggest_data(s) if key else None, th=theme_data(s, qs) if key else None)


def poster_of(it):
    """An entry's TMDB poster, else its first video's frame."""
    return art_url('poster', (meta.get(it['fids'][0]) or {}).get('poster')) or '%sth/%s.jpg' % (P, it['fids'][0])


def theme_data(s, qs):
    """Themes from TMDB keywords (suggested, or found by a word) for collections/macros.html themes."""
    names = {c['id']: c['name'] for c in colls.all_()}

    def row(x):
        its = x['miss']
        return {'name': x['name'], 'kw': x['kw'], 'cid': x['cid'], 'cname': x['name'][:1].upper() + x['name'][1:],
                'sub': (T(s, 'sg_more') % (names.get(x['cid'], ''), len(x['miss']))) if x['cid'] else T(s, 'kw_n') % len(x['items']),
                'posters': [{'src': poster_of(it), 'title': it['title']} for it in its[:12]],
                'names': ', '.join(it['title'] for it in its[:30]) + (' …' if len(its) > 30 else '')}

    th = {'kq': (qs.get('kq') or '').strip(), 'has_kw': bool(lib.q1('SELECT 1 FROM tmdb_kw LIMIT 1')), 'rows': [], 'found': False}
    if not th['has_kw']:
        return th
    if th['kq']:
        res = colls.kw_find(th['kq'])
        th.update(found=any(x['miss'] for x in res), rows=[row(x) for x in res[:40] if x['miss']])
    else:
        sg = colls.kw_suggestions()
        lim = len(sg) if qs.get('kall') == '1' else page_size(20)     # then "Show all"
        th.update(found=bool(sg), rows=[row(x) for x in sg[:lim]], all_n=len(sg) if len(sg) > lim else 0,
                  nd=lib.q1('SELECT count(*) c FROM kw_dismiss')['c'])
    return th


def suggest_data(s):
    """Franchises found on TMDB among the described movies, each waiting to be created (or completed) or dismissed:
    the values for collections/macros.html suggest."""
    sc = colls.SCAN
    if sc['running']:
        return {'running': True, 'done': sc['done'], 'total': sc['total']}
    sg = {'nd': lib.q1('SELECT count(*) c FROM coll_dismiss')['c'], 'nc': lib.q1('SELECT count(*) c FROM tmdb_bc')['c'], 'err': sc['err'], 'rows': []}
    if not sg['nc']:
        return sg
    names = {c['id']: c['name'] for c in colls.all_()}
    sg['rows'] = [{'name': x['name'], 'tid': x['tid'], 'cid': x['cid'],
                   'sub': T(s, 'sg_more') % (names.get(x['cid'], ''), len(x['keys'])) if x['cid'] else T(s, 'sg_new') % x['n'],
                   'posters': [{'src': poster_of(it), 'title': it['title']} for it in x['items'][:10]],
                   'names': ', '.join('%s%s' % (it['title'], (' (%d)' % it['year']) if it['year'] else '') for it in x['items'])}
                  for x in colls.suggestions()]
    return sg


def coll_row_data(s, it):
    """An entry in the collection editor (collections/macros.html coll_row): poster (or frame), title, year."""
    sub = ' · '.join(x for x in (str(it['year']) if it['year'] else '', T(s, 'series') if it['kind'] == 'tv' else '', ', '.join(it['genres'][:2])) if x)
    return {'key': it['key'], 'img': poster_of(it), 'title': it['title'], 'sub': sub}


def gone_data(key):
    """A collection member whose files are gone: what is still known of it (its description stays for a while, see
    tails), else the bare key."""
    if key.startswith('mv:'):
        m = meta.get(key[3:])
    else:
        m = next((x for f, x in list(meta.CACHE.items()) if x['kind'] == 'tv' and meta.key_of(f, x) == key), None)
    if not m:
        return {'key': key, 'title': key, 'img': ''}
    t = (m['show'] if m['kind'] == 'tv' else '') or m['title'] or key
    t += (' (%s)' % m['year']) if m.get('year') else ''
    return {'key': key, 'title': t, 'img': art_url('poster', m.get('poster'))}


def p_coll(h, s, cid, qs):
    c = colls.get(cid)
    if not c:
        return None
    by = {x['key']: x for x in meta.items()}
    its = coll_items(c, by)
    here = '%scoll/%d' % (P, cid)
    edit = qs.get('e') == '1'
    q = (qs.get('q') or '').strip()
    kq = (qs.get('kq') or '').strip()
    back = (here + '?e=1' + ('&q=' + urllib.parse.quote(q) if q else '') + ('&kq=' + urllib.parse.quote(kq) if kq else '')) if edit else here
    v = {'c': c, 'n': len(its), 'here': here, 'msg': qs.get('msg'), 'cf': {'id': cid, 'back': back},
         'gone': [gone_data(k) for k in colls.missing(cid, by)]}
    if not edit:
        fids = [x['fids'][0] for x in its]
        files = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(fids)), fids)} if fids else {}
        jobs.want_thumbs([i for i, f in files.items() if f['thumb'] == 0])
        return page_t(s, c['name'], 'collections/coll.html', 'catalog', entries=[item_card_data(s, x, files) for x in its], **v)
    found = None          # adding: catalogue entries matching the query
    if q:
        have = set(colls.keys(cid))
        res, _ = cat_filter(s, {'q': q}, [x for x in by.values() if x['key'] not in have])
        found = [coll_row_data(s, x) for x in res[:40]]
    has_kw = bool(lib.q1('SELECT 1 FROM tmdb_kw LIMIT 1'))
    kws = None            # adding by a TMDB keyword: the library entries tagged with it (keywords from "Find franchises and themes")
    if has_kw and kq:
        have = set(colls.keys(cid))
        kws = []
        for e in colls.kw_find(kq)[:12]:
            miss = [x for x in e['items'] if x['key'] not in have]
            if miss:
                kws.append({'name': e['name'], 'kw': e['kw'], 'n': len(e['items']), 'rows': [coll_row_data(s, x) for x in miss]})
    return page_t(s, c['name'], 'collections/edit.html', 'catalog', kinds=colls.KINDS, tmdb=c['kind'] == 'franchise' and bool(meta.key()),
                  q=q, kq=kq, found=found, has_kw=has_kw, kws=kws, rows=[coll_row_data(s, x) for x in its], **v)


def coll_form_data(s, f):
    """On the watch page (collections/macros.html coll_form): put this movie or series into a collection (an existing one
    or a new one). None when it has no description."""
    m = meta.get(f['id'])
    if not m:
        return None
    key = meta.key_of(f['id'], m)
    mine = {c['id'] for c in colls.of_key(key)}
    return {'key': key, 'fid': f['id'], 'kinds': colls.KINDS, 'tm': m['kind'] == 'movie' and bool(m['tmdb']) and bool(meta.key()),
            'opts': [c for c in sorted(colls.all_(), key=lambda c: lib.natkey(c['name'])) if c['id'] not in mine]}
