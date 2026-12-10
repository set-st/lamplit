"""The watch page: the player, versions, files info, the description block, siblings, shared previews."""
import json, os, shutil, urllib.parse
import colls, episodes, jobs, lib, meta, people, play, titles
from texts import T
from ui import P, fmt_dur, human_size, ago, POS, page_t, res_label, part_title, crumb_links, art_url
from pages.collections import coll_form_data


def share_thumb(i):
    """A preview chosen for one copy of a movie goes to its other copies too (the same part of each): they are one
    movie and show one picture."""
    vs = meta.versions(i)
    me = next((u for u in vs if i in u), None)
    r = lib.q1('SELECT thumb, thumb_t FROM files WHERE id=?', (i,))
    if len(vs) < 2 or not me or not r or r['thumb'] != 1:
        return 0
    k, n = me.index(i), 0
    for u in vs:
        if u is me or len(u) != len(me):
            continue
        try:
            os.makedirs(os.path.dirname(lib.thumb_path(u[k])), exist_ok=True)
            shutil.copyfile(lib.thumb_path(i), lib.thumb_path(u[k]) + '.tmp')
            os.replace(lib.thumb_path(u[k]) + '.tmp', lib.thumb_path(u[k]))
        except OSError:
            continue
        lib.ex("UPDATE files SET thumb=1, thumb_t=?, err='' WHERE id=?", (r['thumb_t'], u[k]))
        n += 1
    return n


def codec_mime(f):
    """MIME type with codecs for canPlayType(), or '' when no browser plays this container."""
    ext = os.path.splitext(f['name'])[1].lower()
    vc, ac, prof = f['vcodec'], f['acodec'], (f['vprof'] or '').lower()
    if vc == 'h264':
        v = 'avc1.640028' if 'high' in prof else ('avc1.4d401f' if 'main' in prof else 'avc1.42e01e')
        if '10' in (f['pixfmt'] or ''):
            v = 'avc1.6e0028'
    elif vc == 'hevc':
        v = 'hvc1.2.4.L123.B0' if '10' in prof or '10' in (f['pixfmt'] or '') else 'hvc1.1.6.L123.B0'
    elif vc in ('vp8', 'vp9'):
        v = vc if vc == 'vp8' else 'vp09.00.10.08'
    elif vc == 'av1':
        v = 'av01.0.08M.08'
    else:
        return ''
    a = {'aac': 'mp4a.40.2', 'mp3': 'mp4a.69', 'ac3': 'ac-3', 'eac3': 'ec-3', 'opus': 'opus', 'vorbis': 'vorbis', 'flac': 'flac'}.get(ac, '')
    if ac and not a:
        return ''
    if ext in ('.mp4', '.m4v', '.mov'):
        base = 'video/mp4'
    elif ext == '.webm':
        base = 'video/webm'
    elif ext == '.mkv':
        base = 'video/x-matroska' if vc in ('h264', 'hevc') else 'video/webm'
    else:
        return ''
    return '%s; codecs="%s"' % (base, ','.join(x for x in (v, a) if x))


def ensure_probed(f):
    """A file opened before the background analysis reached it: analyse it now."""
    if f and f['probed'] in (0, 3):
        jobs.probe_one(f['path'])
        f = lib.q1('SELECT * FROM files WHERE id=?', (f['id'],))
    return f


def siblings(f):
    """Previous and next for the buttons and autoplay: a movie in several files goes through its parts (and stops after
    the last), an episode through its series in season/episode order, across season folders; anything else through
    its folder."""
    m = meta.get(f['id'])
    ids = None
    if m and m['kind'] == 'movie':
        pts = meta.parts(f['id'])
        if len(pts) > 1:
            ids = pts
    elif m and m['kind'] == 'tv':
        key = meta.key_of(f['id'], m)
        eps = [x for x, mx in list(meta.CACHE.items()) if mx['kind'] == 'tv' and meta.key_of(x, mx) == key]
        if len(eps) > 1:
            rows = {r['id']: r for r in lib.q('SELECT id, dir, name FROM files WHERE id IN (%s)' % ','.join('?' * len(eps)), eps)}
            known = all(meta.CACHE[x]['episode'] for x in rows)
            ids = sorted(rows, key=lambda x: ((meta.CACHE[x]['season'], meta.CACHE[x]['episode']) if known else (0, 0),
                                              lib.natkey(rows[x]['dir'] + '/' + rows[x]['name'])))
    if not ids or f['id'] not in ids:
        ids = [x['id'] for x in sorted(lib.q('SELECT id,name FROM files WHERE dir=?', (f['dir'],)), key=lambda x: lib.natkey(x['name']))]
    i = ids.index(f['id']) if f['id'] in ids else -1
    return (ids[i - 1] if i > 0 else None), (ids[i + 1] if 0 <= i < len(ids) - 1 else None)


def version_data(s, f):
    """Several copies of one movie (1080p and 720p, another folder): the choice of which one to watch, from the same
    moment ([{id, on, label}] for watch/macros.html version_sel), or []."""
    vs = meta.versions(f['id'])
    if len(vs) < 2:
        return []
    fs = {r['id']: r for r in lib.q('SELECT id, dir, h, w, size, vcodec FROM files WHERE id IN (%s)' % ','.join('?' * sum(len(u) for u in vs)),
                                    [x for u in vs for x in u])}
    out = []
    for u in vs:
        r = fs.get(u[0])
        if not r:
            continue
        lbl = ' · '.join(x for x in (res_label(r) or '?', (r['vcodec'] or '').upper(), human_size(sum((fs[x]['size'] or 0) for x in u if x in fs)),
                                      T(s, 'n_parts') % len(u) if len(u) > 1 else '', lib.dir_title(r['dir'].rsplit('/', 1)[-1])) if x)
        out.append({'id': u[0], 'on': f['id'] in u, 'label': lbl})
    return out


def meta_block_data(s, f, episode=True):
    """Year, genres, overview, directors and cast under the title of the watch page (watch/macros.html meta_block): a
    dict, or None without a description. ln: the first line, [{k: show|year|otitle|genres|tmdb, v}]."""
    m = meta.get(f['id'])
    if not m:
        return None
    ln = []
    if m['kind'] == 'tv' and m['show']:
        ln.append({'k': 'show', 'v': titles.get(m, s['lg']) or m['show']})
    if m['year']:
        ln.append({'k': 'year', 'v': m['year']})
    if m['otitle'] and m['otitle'] not in (m['title'], m['show']):
        ln.append({'k': 'otitle', 'v': m['otitle']})
    if m['genres']:
        ln.append({'k': 'genres', 'v': [(urllib.parse.quote(g), g) for g in m['genres']]})
    if m['tmdb']:
        ln.append({'k': 'tmdb', 'v': ('tv' if m['kind'] == 'tv' else 'movie', m['tmdb'])})
    cr = meta.credits(f['id'])
    cast = [c for c in cr if c['job'] == 'cast']
    tr = people.roles_in([c['role'] for c in cast if c['role']], s['lg']) if cast else {}    # character names in the interface language
    pts = meta.parts(f['id']) if m['kind'] == 'movie' else []
    ep = episodes.ensure(m, s['lg']) if episode and m['kind'] == 'tv' and m['episode'] else None     # the episode's own title and summary
    return {'fid': f['id'], 'ln': ln, 'overview': m['overview'],
            'ep': {'name': ep['name'] or m['ep_title'], 'overview': ep['overview'], 'code': 'S%02dE%02d' % (m['season'], m['episode']),
                   'orig': ep['name_en'] if ep['name_en'] and ep['name_en'] != (ep['name'] or m['ep_title']) else '',   # the English title next to a translated one
                   'mt': 'tr' in (ep['name_src'], ep['ov_src'])} if ep and (ep['name'] or ep['overview']) else None, 'pst': art_url('poster', m.get('poster')), 'bdr': art_url('backdrop', m.get('backdrop')),
            'dirs': [c for c in cr if c['job'] == 'director'], 'dirs_t': 'creators' if m['kind'] == 'tv' else 'directors',
            'parts': pts if len(pts) > 1 else [],
            'colls': colls.of_key(meta.key_of(f['id'], m)),
            'cast': [{'id': c['id'], 'name': c['name'], 'role': tr.get(c['role'], c['role']) if c['role'] else ''} for c in cast]}


def file_line(f):
    """Size, length, picture and sound of a file, one line."""
    return ' · '.join(x for x in (human_size(f['size']), fmt_dur(f['dur']) if f['dur'] else '',
                                   '%dx%d %s' % (f['w'], f['h'], (f['vcodec'] or '').upper()) if f['w'] else (f['vcodec'] or ''),
                                   (f['acodec'] or '').upper()) if x)


def files_info_data(s, f, pos):
    """Under the player: the file, or every file of the movie (all its copies and parts), each with its details
    (watch/macros.html files_info): {path, line, seen, rows: None} for one file, else {n, seen, rows: [{id, lab, cur, path, line}]}."""
    seen = (' · %s %s' % (T(s, 'watched'), ago(s, pos['t']))) if pos.get('w') and pos.get('t') else ''
    vs = meta.versions(f['id'])
    allf = [x for u in vs for x in u]
    if len(allf) < 2:
        return {'path': f['path'], 'line': file_line(f), 'seen': seen, 'rows': None}
    rows = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(allf)), allf)}
    out = []
    for n, u in enumerate(vs, 1):
        for k, x in enumerate(u, 1):
            r = rows.get(x)
            if not r:
                continue
            lab = ' · '.join(y for y in (T(s, 'version') + ' %d' % n if len(vs) > 1 else '', T(s, 'part_t') % k if len(u) > 1 else '',
                                         res_label(r) or '') if y)
            out.append({'id': x, 'lab': lab, 'cur': x == f['id'], 'path': r['path'], 'line': file_line(r)})
    return {'n': len(allf), 'seen': seen, 'rows': out}


def p_watch(h, s, i, qs):
    f = lib.q1('SELECT * FROM files WHERE id=?', (i,))
    if not f:
        return None
    f = ensure_probed(f)
    tr = json.loads(f['tracks'] or '{}')
    audio, subs = tr.get('audio') or [], tr.get('subs') or []
    a0 = next((x['i'] for x in audio if x.get('def')), 0)
    qsl = play.qualities(f)
    pos = POS().get(f['id']) or {}
    start = 0 if pos.get('w') else pos.get('p', 0)
    if (qs.get('t') or '').isdigit():        # switched here from another version of the movie: go on from there
        start = int(qs['t'])
    prev, nxt = siblings(f)
    m = meta.get(f['id'])
    ep = episodes.ensure(m, s['lg']) if m and m['kind'] == 'tv' and m['episode'] else None   # before the title: it may be translated
    title = part_title(s, f)
    mime = codec_mime(f)

    def lbl(x):
        return ' · '.join(y for y in ((x.get('lang') or '').upper(), x.get('title') or '', x.get('codec', '').upper(),
                                       ('%sch' % x['ch']) if x.get('ch') else '') if y)
    sopts = [(x['key'], x['label']) for x in play.external_subs(f)]
    sopts += [('e%d' % x['i'], lbl(x) or ('#%d' % (x['i'] + 1))) for x in subs if x['codec'] in play.TEXT_SUBS]
    links, last = crumb_links(s, f['dir'], True)
    data = {'id': f['id'], 'name': f['name'], 'title': title, 'dur': f['dur'], 'qs': qsl, 'a': a0, 'mime': mime,
            'ac': [x.get('codec') or '' for x in (json.loads(f['tracks'] or '{}').get('audio') or [])],
            'pref': s['q'], 'pos': start if start > 5 else 0, 'next': nxt, 'prev': prev, 'autoplay': qs.get('play') == '1',
            't': {k: T(s, k) for k in ('prep', 'loading', 'err', 'retry', 'orig_fail', 'orig_no', 'th_done', 'th_pick_h', 'th_more', 'th_wait', 'resume')} | {'copy': T(s, 'copy_hint')}}
    return page_t(s, title, 'watch/index.html', data=data, f=f, ep_tr=bool(ep) and s['lg'] != 'en', poster=(P + 'th/%s.jpg' % f['id']) if f['thumb'] == 1 else '',
                  links=links, last=last, versions=version_data(s, f), qs=qsl,
                  audio=[{'i': x['i'], 'on': x['i'] == a0, 'label': lbl(x)} for x in audio] if len(audio) > 1 else [], subs=sopts,
                  fname=urllib.parse.quote(f['name']), msg=qs.get('msg') or '', meta=meta_block_data(s, f), prev=prev, next=nxt,
                  autoplay=s['ap'] == '1', watched=bool(pos.get('w')), coll=coll_form_data(s, f), info=files_info_data(s, f, pos))


def p_ep_tr(h, s, i, qs):
    """Correct an episode's title and summary in the interface language (kept by episodes.py)."""
    f = lib.q1('SELECT * FROM files WHERE id=?', (i,))
    m = meta.get(i) if f else None
    ep = episodes.ensure(m, s['lg']) if m and m['kind'] == 'tv' and m['episode'] and s['lg'] != 'en' else None
    if not ep:
        return None
    return page_t(s, T(s, 'ep_tr_edit'), 'watch/ep_tr.html', 'catalog', fid=i, ep_title=part_title(s, f), ep=ep)
