"""POST /movies/api/...: what pages send (positions, settings, descriptions, collections, profiles). Each handler
gets (h: the request handler, s: the visitor's settings, f: the form) and answers by raising R."""
import json, os, re, time, urllib.parse
import colls, episodes, jobs, lib, meta, people, play
from texts import T
from ui import P, settings_cookie, db, REQ, POS, FAN, FAN_DEG, PREFS, R, settings_valid
from pages.watch import share_thumb
from pages.edit import cands_json
from pages.settings import clean_tails, inside


# ---------------------------------------------------------------- collections (api/coll, field "a": the action)
def _go(x, note='', to=None):
    """Answer with a redirect back (to the page given in "back"), with a note."""
    u, _, frag = (to or x['back']).partition('#')
    if note:
        u += ('&' if '?' in u else '?') + 'msg=' + urllib.parse.quote(note)
    if frag:
        u += '#' + frag
    raise R(303, b'', headers={'Location': u})


def _coll_ctx(f):
    back = f.get('back') or ''
    cid = int(f['c']) if (f.get('c') or '').isdigit() else 0
    return {'a': f.get('a', ''), 'key': f.get('k', ''), 'name': (f.get('name') or '').strip(),
            'back': back if back.startswith(P) and '\n' not in back and '\r' not in back else P + 'colls',
            'c': colls.get(cid) if cid else None, 'tid': int(f['t']) if (f.get('t') or '').isdigit() else 0}


def _coll_fill(s, c2, tid):
    n, tot, here = colls.tmdb_fill(c2['id'], tid, s['lg'])
    return T(s, 'coll_tmdb_r') % (c2['name'], n, tot, here)


def _coll_new(s, f, x):
    if not x['name']:
        _go(x)
    _go(x, to='%scoll/%d?e=1' % (P, colls.create(x['name'], f.get('kind'))))


def _coll_add_franchise(s, x):
    """The movie's whole franchise, as TMDB knows it"""
    key = x['key']
    m = meta.get(key[3:]) if key.startswith('mv:') else None
    if not m or not m['tmdb']:
        _go(x)
    try:
        tc = colls.tmdb_of_movie(m['tmdb'], s['lg'])
        if not tc:
            _go(x, T(s, 'coll_tmdb_nomv'))
        c = next((y for y in colls.all_() if y['tmdb'] == tc[0]), None)
        if not c:
            nm = colls.clean_name(tc[1])
            c = colls.get(colls.create(nm, 'franchise', tc[0]))
        note = _coll_fill(s, c, tc[0])
    except meta.TmdbError as e:
        _go(x, str(e))
    colls.add(c['id'], key)
    _go(x, note)


def _coll_add(s, f, x):
    known = {y['key'] for y in meta.items()}
    if x['key'] not in known:
        _go(x)
    if f.get('tm') == '1':
        _coll_add_franchise(s, x)
    c = colls.get(colls.create(x['name'], f.get('kind'))) if x['name'] else x['c']
    if not c:
        _go(x)
    colls.add(c['id'], x['key'])
    _go(x, T(s, 'coll_added') % c['name'])


def _coll_scan(s, f, x):
    colls.scan_start(s['lg'], f.get('again') == '1')
    _go(x, to=P + 'colls/find#sugg')


def _coll_sg_accept(s, f, x):
    n = 0
    for t in ([x['tid']] if x['a'] == 'sg_ok' else [y['tid'] for y in colls.suggestions()]):
        c2, k = colls.accept(t)
        n += 1 if c2 and k else 0
    _go(x, T(s, 'sg_done') % n, P + 'colls/find#sugg')


def _coll_sg_no(s, f, x):
    if x['tid']:
        colls.dismiss(x['tid'])
        _go(x, to=P + 'colls/find#sugg')


def _coll_sg_back(s, f, x):
    colls.undismiss()
    _go(x, to=P + 'colls/find#sugg')


def _coll_kw_ok(s, f, x):
    if x['tid']:
        c2, k = colls.kw_accept(x['tid'], x['name'])
        _go(x, T(s, 'sg_done') % (1 if c2 and k else 0), P + 'colls/find#themes')


def _coll_kw_no(s, f, x):
    if x['tid']:
        colls.kw_dismiss(x['tid'])
        _go(x, to=P + 'colls/find#themes')


def _coll_kw_back(s, f, x):
    colls.kw_undismiss()
    _go(x, to=P + 'colls/find#themes')


def _coll_list(s, f, x):
    try:
        c2, n, tot = colls.list_import(f.get('ref') or '', s['lg'])
    except meta.TmdbError as e:
        _go(x, str(e), P + 'colls/find#tlist')
    if c2:
        _go(x, T(s, 'tl_done') % (c2['name'], n, tot), '%scoll/%d' % (P, c2['id']))
    _go(x, T(s, 'tl_none') % tot if tot else T(s, 'tl_bad'), P + 'colls/find#tlist')


def _coll_kw_add(s, f, x):
    """Every library entry with this TMDB keyword"""
    c, key = x['c'], x['key']
    if key.isdigit():
        e = colls.kw_index().get(int(key))
        have = set(colls.keys(c['id']))
        for it in (e or {}).get('items', []):
            if it['key'] not in have:
                colls.add(c['id'], it['key'])
        _go(x)


def _coll_rm(s, f, x):
    colls.remove(x['c']['id'], x['key'])
    _go(x)


def _coll_upd(s, f, x):
    if x['name']:
        colls.update(x['c']['id'], x['name'], f.get('kind'))
    _go(x, T(s, 'saved'))


def _coll_del(s, f, x):
    colls.delete(x['c']['id'])
    _go(x, to=P + 'colls')


def _coll_tmdb(s, f, x):
    c = x['c']
    try:
        tc = (c['tmdb'], c['name']) if c['tmdb'] else colls.tmdb_find(c['name'], s['lg'])
        if not tc:
            _go(x, T(s, 'coll_tmdb_no'))
        _go(x, _coll_fill(s, c, tc[0]))
    except meta.TmdbError as e:
        _go(x, str(e))


# actions that need no collection; a handler that returns (a missing id) ends in the plain redirect back
COLL_ANY = {'new': _coll_new, 'add': _coll_add, 'scan': _coll_scan, 'sg_ok': _coll_sg_accept, 'sg_all': _coll_sg_accept,
            'sg_no': _coll_sg_no, 'sg_back': _coll_sg_back, 'kw_ok': _coll_kw_ok, 'kw_no': _coll_kw_no,
            'kw_back': _coll_kw_back, 'list': _coll_list}
# actions on the collection given in "c"
COLL_ONE = {'kw_add': _coll_kw_add, 'rm': _coll_rm, 'upd': _coll_upd, 'del': _coll_del, 'tmdb': _coll_tmdb}


def coll_post(s, f):
    """Everything that changes collections; answers with a redirect back (to the page given in "back")."""
    x = _coll_ctx(f)
    fn = COLL_ANY.get(x['a'])
    if fn:
        fn(s, f, x)
    if not x['c']:
        _go(x)
    fn = COLL_ONE.get(x['a'])
    if fn:
        fn(s, f, x)
    _go(x)


# ---------------------------------------------------------------- the handlers
def _ok():
    return R(200, b'ok', 'text/plain')


def _back(m=''):
    """Back to Settings, with a note."""
    return R(303, b'', headers={'Location': P + 'settings' + ('?msg=' + urllib.parse.quote(m) if m else '')})


def _post_stop(h, s, f):
    i, ss = f.get('id', ''), f.get('s', '')
    if re.match(r'^\w{12}$', i) and re.match(r'^[a-z0-9]{1,16}$', ss):
        play.stop(i, ss)
    raise R(204, b'')


def _post_pos(h, s, f):
    i = f.get('id', '')
    if re.match(r'^\w{12}$', i):
        with db.lock:
            pos = POS()
            e = pos.setdefault(i, {})
            e.update(p=int(float(f.get('p') or 0)), d=int(float(f.get('d') or 0)), t=time.time())
            if f.get('w') == '1' or (e['d'] and e['p'] >= e['d'] * 0.93):
                e['w'] = 1
            elif e.get('w') and e['p'] < e['d'] * 0.5 and e['p'] > 30:
                e.pop('w', None)      # watching it again
            db.dirty.add(REQ.uid)
    raise _ok()


def _post_watched(h, s, f):
    i = f.get('id', '')
    with db.lock:
        if f.get('w') == '1':
            POS()[i] = {'p': 0, 'd': int(float(f.get('d') or 0)), 't': time.time(), 'w': 1}
        else:
            POS().pop(i, None)
        db.dirty.add(REQ.uid)
    raise _ok()


def _post_set(h, s, f):
    for k in ('q', 'ap'):
        if k in f:
            s[k] = f[k]
    raise R(200, b'ok', 'text/plain', {'Set-Cookie': settings_cookie(settings_valid(s))})


def _post_page_n(h, s, f):
    """This profile's tiles before "Show more"; empty: the defaults"""
    v = (f.get('page_n') or '').strip()
    with db.lock:
        pr = PREFS()
        if v.isdigit():
            pr['page_n'] = max(6, min(200, int(v)))
        else:
            pr.pop('page_n', None)
        db.dirty.add(REQ.uid)
    raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(T(s, 'saved'))})


def _post_prefs(h, s, f):
    def num(k, lo, hi, dflt):
        try:
            return max(lo, min(hi, float((f.get(k) or '').replace(',', '.'))))
        except ValueError:
            return dflt
    with db.lock:
        pr = PREFS()
        pr['fan_n'] = int(num('fan_n', 0, 15, FAN))
        pr['fan_deg'] = num('fan_deg', 0, 60, FAN_DEG)
        pr['fan_ord'] = 'random' if f.get('fan_ord') == 'random' else 'new'
        db.dirty.add(REQ.uid)
    raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(T(s, 'saved'))})


def _post_settings(h, s, f):
    for k in ('lg', 'q', 'th'):
        if k in f:
            s[k] = f[k]
    raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(T(settings_valid(s), 'saved')),
                               'Set-Cookie': settings_cookie(settings_valid(s))})


def _post_rescan(h, s, f):
    play.clear()            # a rescan also drops the transcoding and subtitle caches
    play.clear_subs()
    lib.bg(lib.scan)
    raise _back(T(s, 'rescan_started'))


def _post_rebuild(h, s, f):
    play.clear()
    play.clear_subs()
    lib.reset_all()
    lib.bg(lib.scan)
    raise _back(T(s, 'rescan_started'))


def _post_clearcache(h, s, f):
    play.clear()
    raise _back()


def _post_src_add(h, s, f):
    path, name = os.path.realpath(f.get('path', '')), f.get('name', '').strip()
    if not inside(path, [lib.HOST]) or not os.path.isdir(path):
        raise _back(T(s, 'bad_path'))
    if not re.match(r'^[\w.\- ]{1,60}$', name) or name in lib.sources():
        raise _back(T(s, 'bad_name'))
    lib.CFG['sources'].append({'name': name, 'path': path})
    lib.save_config()
    lib.bg(lib.scan)
    raise _back(T(s, 'rescan_started'))


def _post_src_del(h, s, f):
    lib.CFG['sources'] = [x for x in lib.CFG['sources'] if x['name'] != f.get('name')]
    lib.save_config()
    lib.bg(lib.scan)
    raise _back(T(s, 'rescan_started'))


def _post_exclude(h, s, f):
    lib.CFG['exclude'] = [x.strip().strip('/') for x in f.get('ex', '').replace(',', '\n').splitlines() if x.strip().strip('/')]
    lib.save_config()
    lib.bg(lib.scan)
    raise _back(T(s, 'rescan_started'))


def _post_cache_set(h, s, f):
    path = os.path.realpath(f.get('path', ''))
    if not inside(path, [lib.HOST, lib.DATA]) or not os.path.isdir(path):
        raise _back(T(s, 'bad_path'))
    if not play.writable(path):
        raise _back(T(s, 'cache_not_wr') % path)
    play.move_cache(path)
    raise _back(T(s, 'saved'))


def _post_cache_limits(h, s, f):
    try:
        lib.CFG['cache_gb'] = max(1.0, float(f.get('gb', '20').replace(',', '.')))
        lib.CFG['cache_days'] = max(1.0, float(f.get('days', '14').replace(',', '.')))
    except ValueError:
        raise _back(T(s, 'bad_value'))
    lib.save_config()
    lib.bg(play.prune)
    raise _back(T(s, 'saved'))


def _post_meta_save(h, s, f):
    i = f.get('id', '')
    if not re.match(r'^\w{12}$', i) or not lib.q1('SELECT 1 FROM files WHERE id=?', (i,)):
        raise R(404, 'no file')
    try:
        ppl = json.loads(f.get('people') or '{}')
    except ValueError:
        ppl = {}
    num = lambda k: int(f.get(k)) if (f.get(k) or '').strip().isdigit() else 0
    cast = []
    for line in (f.get('cast') or '').splitlines():
        parts = re.split(r'\s+[—–-]\s+|\s*[—–]\s*', line.strip(), maxsplit=1)
        name, role = parts[0].strip(), (parts[1].strip() if len(parts) > 1 else '')
        if name:
            cast.append({'name': name, 'role': role, 'tmdb': ppl.get(name, 0)})
    data = {'kind': 'tv' if f.get('kind') == 'tv' else 'movie', 'title': f.get('title', ''), 'otitle': f.get('otitle', ''),
            'year': num('year'), 'genres': (f.get('genres') or '').split(','), 'overview': f.get('overview', ''),
            'show': f.get('show', ''), 'season': num('season'), 'episode': num('episode'), 'ep_title': f.get('ep_title', ''),
            'tmdb': num('tmdb'), 'cast': cast,
            'directors': [{'name': x.strip(), 'tmdb': ppl.get(x.strip(), 0)} for x in (f.get('directors') or '').split(',') if x.strip()]}
    if data['kind'] == 'movie':
        data.update(show='', season=0, episode=0, ep_title='')
    data['lang'] = s['lg'] if data['tmdb'] else ''
    data['poster'], data['backdrop'] = f.get('poster', ''), f.get('backdrop', '')
    for k in ('poster', 'backdrop'):      # local copies, so pages never load images from the internet
        if data[k] and not meta.fetch_art(k, data[k]):
            data[k] = ''
    meta.save(i, data)
    n = meta.apply_series(i, data, s['lg']) if data['kind'] == 'tv' and f.get('series') == '1' else -1
    if data['kind'] == 'movie' and f.get('parts') == '1':     # the other files of a movie in several parts
        n = 0
        for x in meta.name_parts(i):
            if x != i:
                meta.save(x, data)
                n += 1
    note = T(s, 'meta_saved_p' if data['kind'] == 'movie' else 'meta_saved_n') % n if n >= 0 else T(s, 'saved')
    if f.get('nm') == '1':       # came from the "without a description" list in Settings: back to it
        raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(note) + '#nometa'})
    raise R(303, b'', headers={'Location': P + 'watch/' + i + '?msg=' + urllib.parse.quote(note)})


def _post_coll(h, s, f):
    coll_post(s, f)


def _post_nometa(h, s, f):
    path, roots = f.get('path', ''), list(lib.CFG.get('nometa_dirs') or [])
    if f.get('a') == 'add' and path and path not in roots and lib.q1('SELECT 1 FROM dirs WHERE path=?', (path,)):
        roots.append(path)
    elif f.get('a') == 'del':
        roots = [r for r in roots if r != path]
    lib.CFG['nometa_dirs'] = roots
    lib.save_config()
    raise R(303, b'', headers={'Location': P + 'settings#nometa'})


def _post_meta_del(h, s, f):
    i = f.get('id', '')
    if re.match(r'^\w{12}$', i):
        meta.remove(i)
    raise R(303, b'', headers={'Location': P + 'watch/' + i})


def _post_tails_clean(h, s, f):
    n = clean_tails()
    raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(T(s, 't_done') % n)})


def _post_ep_tr(h, s, f):
    """An episode's title and summary corrected by hand"""
    i = f.get('id', '')
    m = meta.get(i) if re.match(r'^\w{12}$', i) else None
    if not m or m['kind'] != 'tv' or not m['tmdb'] or not m['episode']:
        raise R(404, 'no episode')
    episodes.set_text(m['tmdb'], m['season'], m['episode'], s['lg'], f.get('name', ''), f.get('overview', ''))
    raise R(303, b'', headers={'Location': '%swatch/%s?msg=%s' % (P, i, urllib.parse.quote(T(s, 'saved')))})


def _post_person_tr(h, s, f):
    pid = int(f['pid']) if (f.get('pid') or '').isdigit() else 0
    pr = meta.person(pid)
    if not pr:
        raise R(404, 'no person')
    k = 0
    while 'src%d' % k in f:
        src, tr = f['src%d' % k].strip(), (f.get('tr%d' % k) or '').strip()
        if src:
            people.set_role(src, s['lg'], tr or src)      # empty: the original as it is
        k += 1
    if 'bio' in f:
        people.set_bio(pr['tmdb'], s['lg'], f['bio'].strip())
    raise R(303, b'', headers={'Location': '%sperson/%d?msg=%s' % (P, pid, urllib.parse.quote(T(s, 'saved')))})


def _post_deepl_key(h, s, f):
    lib.CFG['deepl_key'] = new_key(lib.CFG.get('deepl_key'), f)
    lib.save_config()
    note = T(s, 'saved')
    if lib.CFG['deepl_key']:
        err, use = people.deepl_check(lib.CFG['deepl_key'])
        note = T(s, 'deepl_bad') % err if err else T(s, 'deepl_ok') % use
    raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(note)})


def _post_tmdb_key(h, s, f):
    lib.CFG['tmdb_key'] = new_key(lib.CFG.get('tmdb_key'), f)
    lib.save_config()
    if not lib.CFG['tmdb_key']:
        note = T(s, 'key_none')
    else:
        try:
            meta._get('configuration', s['lg'])
            note = T(s, 'key_ok')
        except meta.TmdbError as e:
            note = T(s, 'key_bad') % e
    raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(note)})


def _post_cands(h, s, f):
    i = f.get('id', '')
    if not re.match(r'^\w{12}$', i) or not jobs.start_cands(i, f.get('more') == '1'):
        raise R(404, 'no file')
    raise R(200, cands_json(i), 'application/json')


def _post_pick(h, s, f):
    i = f.get('id', '')
    try:
        ok_ = re.match(r'^\w{12}$', i) and jobs.pick_cand(i, int(f.get('gen', 0)), int(f.get('k', -1)))
    except ValueError:
        ok_ = False
    if ok_:
        share_thumb(i)
    r = lib.q1('SELECT thumb_t FROM files WHERE id=?', (i,)) if ok_ else None
    raise R(200 if r else 409, json.dumps({'v': int(r['thumb_t'] * 10) if r else 0}), 'application/json')


def _post_rethumb(h, s, f):
    i = f.get('id', '')
    if not re.match(r'^\w{12}$', i):
        raise R(400, 'bad id')
    ok_ = jobs.remake_thumb(i, f.get('t') if f.get('t') not in (None, '') else None)
    if ok_:
        share_thumb(i)
    r = lib.q1('SELECT thumb,thumb_t FROM files WHERE id=?', (i,))
    raise R(200 if ok_ and r and r['thumb'] == 1 else 500, json.dumps({'v': int(r['thumb_t'] * 10) if r else 0}), 'application/json')


def _post_profile(h, s, f):
    a, uid = f.get('a'), f.get('u', '')
    if a == 'add' and f.get('name', '').strip():
        db.add(f['name'].strip())
    elif a == 'ren' and uid in db.idx['users'] and f.get('name', '').strip():
        with db.lock:
            db.idx['users'][uid]['name'] = f['name'].strip()[:40]
            bm, bd = f.get('bm', ''), f.get('bd', '')
            if bm.isdigit() and bd.isdigit() and 1 <= int(bm) <= 12 and 1 <= int(bd) <= 31:
                db.idx['users'][uid]['bday'] = '%02d-%02d' % (int(bm), int(bd))
            else:
                db.idx['users'][uid].pop('bday', None)
            db.save_index()
    elif a == 'del':
        db.remove(uid)
    raise R(303, b'', headers={'Location': P + 'who?m=1'})


POST = {
    'api/stop': _post_stop,
    'api/pos': _post_pos,
    'api/watched': _post_watched,
    'api/set': _post_set,
    'api/page_n': _post_page_n,
    'api/prefs': _post_prefs,
    'api/settings': _post_settings,
    'api/rescan': _post_rescan,
    'api/rebuild': _post_rebuild,
    'api/clearcache': _post_clearcache,
    'api/src_add': _post_src_add,
    'api/src_del': _post_src_del,
    'api/exclude': _post_exclude,
    'api/cache_set': _post_cache_set,
    'api/cache_limits': _post_cache_limits,
    'api/meta_save': _post_meta_save,
    'api/coll': _post_coll,
    'api/nometa': _post_nometa,
    'api/meta_del': _post_meta_del,
    'api/tails_clean': _post_tails_clean,
    'api/ep_tr': _post_ep_tr,
    'api/person_tr': _post_person_tr,
    'api/deepl_key': _post_deepl_key,
    'api/tmdb_key': _post_tmdb_key,
    'api/cands': _post_cands,
    'api/pick': _post_pick,
    'api/rethumb': _post_rethumb,
    'api/profile': _post_profile,
}


def new_key(old, f):
    """An API key from the Settings form: the page never shows the key, so an empty field keeps the old one;
    the "remove" button (clear=1) deletes it."""
    if f.get('clear') == '1':
        return ''
    return (f.get('key') or '').strip() or (old or '')

