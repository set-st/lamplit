"""The description editor page and its search candidates."""
import json, re
import jobs, lib, meta
from texts import T
from ui import page_t, art_url


def cands_json(i):
    c = jobs.CANDS.get(i) or {'gen': 0, 'items': [], 'done': True, 'n': 0}
    r = lib.q1('SELECT thumb_t FROM files WHERE id=?', (i,)) if re.match(r'^\w{12}$', i) else None
    return json.dumps({'gen': c['gen'], 'items': list(c['items']), 'done': c['done'], 'n': c['n'],
                       'cur': r['thumb_t'] if r else -1})


def p_edit(h, s, i, qs):
    f = lib.q1('SELECT * FROM files WHERE id=?', (i,))
    if not f:
        return None
    d = meta.form_of(i)
    g = meta.guess(f)
    have = bool(meta.get(i))
    nparts = meta.name_parts(i)
    if not have:                     # an empty form starts from what the file name says
        d.update(kind=g['kind'], title=g['title'] if g['kind'] == 'movie' else '', year=g['year'] or '',
                 show=g['title'] if g['kind'] == 'tv' else '', season=g['season'] or '', episode=g['episode'] or '')
    v = {k: d.get(k) if d.get(k) is not None else '' for k in ('show', 'season', 'episode', 'ep_title', 'title', 'year', 'otitle', 'overview')}
    people = {p['name']: p['tmdb'] for p in d['cast'] + d['directors'] if p.get('tmdb')}
    data = {'t': {k: T(s, k) for k in ('tmdb_err', 'tmdb_none', 'tmdb_pick', 'tmdb_filled', 'k_movie', 'art_rm', 'art_none')} | {'k_tv_s': T(s, 'series')},
            'img': 'https://image.tmdb.org/t/p/',
            'art': {d.get(k): art_url(k, d.get(k)) for k in ('poster', 'backdrop') if art_url(k, d.get(k))}}
    return page_t(s, T(s, 'edit_meta'), 'edit/index.html', data=data, i=i, ftitle=meta.display_title(f), nm=qs.get('nm') == '1', d=d, v=v,
                  people=json.dumps(people, ensure_ascii=False), path=f['path'], search={'q': g['title'], 'y': g['year'] or ''} if meta.key() else None,
                  tv=d['kind'] == 'tv', have=have, nparts=len(nparts), genres=', '.join(d['genres']), directors=', '.join(p['name'] for p in d['directors']),
                  cast='\n'.join(p['name'] + ((' — ' + p['role']) if p.get('role') else '') for p in d['cast']))
