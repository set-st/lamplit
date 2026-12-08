"""Collections: hand-made groups of catalogue entries. A franchise ("Harry Potter", "Star Wars") lists its parts by year,
a theme ("New Year movies") by title. Members are catalogue keys (meta.key_of: 'mv:<file id>' for a movie,
'tv:<tmdb id or name>' for a series), so a whole series goes into a collection at once. A franchise can be filled from
the TMDB collection of the same name: the parts that are in the library are added."""
import json, re, threading, time
import lib, meta

_lock = threading.RLock()
lib._db.executescript('''
CREATE TABLE IF NOT EXISTS colls(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, kind TEXT DEFAULT 'theme',
  tmdb INTEGER DEFAULT 0, created REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS coll_items(cid INTEGER, ikey TEXT, added REAL DEFAULT 0, PRIMARY KEY(cid, ikey));
''')

KINDS = ('franchise', 'theme')


def all_():
    return [dict(r) for r in lib.q('SELECT * FROM colls')]


def get(cid):
    r = lib.q1('SELECT * FROM colls WHERE id=?', (cid,))
    return dict(r) if r else None


def _now(k):
    """A stored member key as the catalogue keys it now: a movie's entry is keyed by its best version's first file,
    which changes when a better copy or another part turns up."""
    if k.startswith('mv:'):
        m = meta.get(k[3:])
        if m:
            nk = meta.key_of(k[3:], m)
            if nk == k and m['kind'] == 'movie' and not lib.q1('SELECT 1 FROM files WHERE id=?', (k[3:],)):
                nk = _other_copy(k[3:], m) or k
            return nk
    return k


def _other_copy(fid, m):
    """The entry key of another copy of a movie whose file is gone (the same TMDB id, or title and year), or None:
    a collection keeps the movie while some copy of it is still in the library."""
    ident = lambda x: x['tmdb'] or (x['title'].casefold(), x['year'])
    me = ident(m)
    if not (m['tmdb'] or m['title']):
        return None
    for f, x in list(meta.CACHE.items()):
        if f != fid and x['kind'] == 'movie' and (x['tmdb'] or x['title']) and ident(x) == me \
                and lib.q1('SELECT 1 FROM files WHERE id=?', (f,)):
            return meta.key_of(f, x)
    return None


def missing(cid, present):
    """Members of a collection that are not in the catalogue any more (their files are gone): [key]."""
    return [k for k in keys(cid) if k not in present]


def _aliases(key):
    """The keys a member may be stored under: the entry key and, for a movie, every file of it."""
    return [key] + (['mv:' + f for f in meta.entry_fids(key[3:])] if key.startswith('mv:') else [])


def keys(cid):
    out = []
    for r in lib.q('SELECT ikey FROM coll_items WHERE cid=? ORDER BY added', (cid,)):
        k = _now(r['ikey'])
        if k not in out:
            out.append(k)
    return out


def members():
    """{collection id: [keys]} of all collections."""
    out = {}
    for r in lib.q('SELECT cid, ikey FROM coll_items ORDER BY added'):
        out.setdefault(r['cid'], []).append(_now(r['ikey']))
    return out


def of_key(key):
    al = _aliases(key)
    return [dict(r) for r in lib.q('SELECT DISTINCT c.* FROM colls c JOIN coll_items i ON i.cid=c.id WHERE i.ikey IN (%s) ORDER BY c.name'
                                   % ','.join('?' * len(al)), al)]


def create(name, kind, tmdb=0):
    with _lock, lib._db_lock:
        cur = lib._db.execute('INSERT INTO colls(name, kind, tmdb, created) VALUES(?,?,?,?)',
                              (name.strip()[:80], kind if kind in KINDS else 'theme', int(tmdb or 0), time.time()))
        return cur.lastrowid


def update(cid, name, kind):
    with _lock, lib._db_lock:
        lib.ex('UPDATE colls SET name=?, kind=? WHERE id=?', (name.strip()[:80], kind if kind in KINDS else 'theme', cid))


def delete(cid):
    with _lock, lib._db_lock:
        lib.ex('DELETE FROM coll_items WHERE cid=?', (cid,))
        lib.ex('DELETE FROM colls WHERE id=?', (cid,))


def add(cid, key):
    with _lock, lib._db_lock:
        lib.ex('INSERT OR IGNORE INTO coll_items(cid, ikey, added) VALUES(?,?,?)', (cid, key, time.time()))


def remove(cid, key):
    with _lock, lib._db_lock:
        for k in _aliases(key):
            lib.ex('DELETE FROM coll_items WHERE cid=? AND ikey=?', (cid, k))


# ---------------------------------------------------------------- TMDB
def tmdb_find(name, lang):
    """The TMDB collection best matching a name: (id, name) or None."""
    res = meta._get('search/collection', lang, query=name).get('results') or []
    return (res[0]['id'], res[0].get('name') or name) if res else None


def tmdb_of_movie(tmdb, lang):
    """The TMDB collection a movie belongs to: (id, name) or None."""
    c = meta._get('movie/%d' % tmdb, lang).get('belongs_to_collection')
    return (c['id'], c.get('name') or '') if c else None


def tmdb_fill(cid, tid, lang):
    """Add the parts of TMDB collection tid that are in the library; returns (added, parts in TMDB, parts here)."""
    parts = {p['id'] for p in meta._get('collection/%d' % tid, lang).get('parts') or []}
    with _lock, lib._db_lock:
        lib.ex('UPDATE colls SET tmdb=? WHERE id=?', (tid, cid))
    have = set(keys(cid))
    here, n = 0, 0
    for it in meta.items():
        if it['kind'] != 'movie':
            continue
        m = meta.get(it['fids'][0])
        if m and m['tmdb'] in parts:
            here += 1
            if it['key'] not in have:
                add(cid, it['key'])
                have.add(it['key'])
                n += 1
    return n, len(parts), here


# ---------------------------------------------------------------- library changes
def on_scan(moves, added):
    """A moved movie file stays in its collections (its key is its file id)."""
    if not moves:
        return
    with _lock, lib._db_lock:
        for a, b in moves.items():
            for r in lib.q('SELECT cid, added FROM coll_items WHERE ikey=?', ('mv:' + a,)):
                lib.ex('INSERT OR IGNORE INTO coll_items(cid, ikey, added) VALUES(?,?,?)', (r['cid'], 'mv:' + b, r['added']))
            lib.ex('DELETE FROM coll_items WHERE ikey=?', ('mv:' + a,))


lib.ON_SCAN.append(on_scan)


# ---------------------------------------------------------------- finding franchises among described movies
lib._db.executescript('''
CREATE TABLE IF NOT EXISTS tmdb_bc(tmdb INTEGER PRIMARY KEY, tid INTEGER DEFAULT 0, tname TEXT DEFAULT '', checked REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS coll_dismiss(tid INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS tmdb_kw(kind TEXT, tmdb INTEGER, kws TEXT DEFAULT '[]', checked REAL DEFAULT 0, PRIMARY KEY(kind, tmdb));
CREATE TABLE IF NOT EXISTS kw_dismiss(kw INTEGER PRIMARY KEY);
''')
if 'kw' not in [r[1] for r in lib._db.execute('PRAGMA table_info(colls)')]:
    lib._db.execute('ALTER TABLE colls ADD COLUMN kw INTEGER DEFAULT 0')     # the TMDB keyword a theme was made from
SCAN = {'running': False, 'done': 0, 'total': 0, 'err': '', 'finished': 0}


def _lib_tmdb():
    """{(kind, tmdb id): catalogue entry} of the described library."""
    out = {}
    for it in meta.items():
        m = meta.get(it['fids'][0])
        if m and m['tmdb']:
            out.setdefault((it['kind'], m['tmdb']), it)
    return out


def _scan(lang, again):
    """Ask TMDB, once per described movie or series (again=True asks anew), which collection it belongs to (movies)
    and its keywords (both): one request each."""
    try:
        bc = {r['tmdb'] for r in lib.q('SELECT tmdb FROM tmdb_bc')}
        kw = {(r['kind'], r['tmdb']) for r in lib.q('SELECT kind, tmdb FROM tmdb_kw')}
        todo = [k for k in sorted(_lib_tmdb()) if again or k not in kw or (k[0] == 'movie' and k[1] not in bc)]
        SCAN.update(total=len(todo), done=0, err='')
        for kind, t in todo:
            try:
                d = meta._get('%s/%d' % (kind, t), lang, append_to_response='keywords')
            except meta.TmdbError as e:
                if 'no key' in str(e) or '401' in str(e):
                    raise
                d = {}                        # something TMDB no longer has: just no collection and no keywords
            c = d.get('belongs_to_collection') or {}
            k = d.get('keywords') or {}
            kws = [[x['id'], x['name']] for x in (k.get('keywords') or k.get('results') or [])]
            with _lock, lib._db_lock:
                if kind == 'movie':
                    lib.ex('INSERT OR REPLACE INTO tmdb_bc(tmdb, tid, tname, checked) VALUES(?,?,?,?)',
                           (t, c.get('id') or 0, c.get('name') or '', time.time()))
                lib.ex('INSERT OR REPLACE INTO tmdb_kw(kind, tmdb, kws, checked) VALUES(?,?,?,?)',
                       (kind, t, json.dumps(kws, ensure_ascii=False), time.time()))
            SCAN['done'] += 1
    except Exception as e:
        SCAN['err'] = str(e)
    finally:
        SCAN.update(running=False, finished=time.time())


def scan_start(lang, again=False):
    with _lock:
        if SCAN['running']:
            return
        SCAN.update(running=True, done=0, total=0, err='')
    threading.Thread(target=_scan, args=(lang, again), daemon=True).start()


def clean_name(n):
    return re.sub(r'\s*[(\[](колекція|коллекция|collection)[)\]]\s*$|\s+(collection|колекція|коллекция)$', '', n, flags=re.I).strip(' |-–—:') or n


def suggestions():
    """TMDB collections with library movies that are not (fully) in a collection here, not dismissed:
    [{tid, name, keys (missing here), titles, cid (an existing collection made from it, else 0), n (library movies)}]."""
    bc = {r['tmdb']: (r['tid'], r['tname']) for r in lib.q('SELECT * FROM tmdb_bc WHERE tid>0')}
    gone = {r['tid'] for r in lib.q('SELECT tid FROM coll_dismiss')}
    mine = {c['tmdb']: c for c in all_() if c['tmdb']}
    groups = {}
    for it in meta.items():
        m = meta.get(it['fids'][0]) if it['kind'] == 'movie' else None
        if m and m['tmdb'] in bc and bc[m['tmdb']][0] not in gone:
            tid, name = bc[m['tmdb']]
            groups.setdefault(tid, {'tid': tid, 'name': clean_name(name), 'items': []})['items'].append(it)
    out = []
    for tid, g in groups.items():
        c = mine.get(tid)
        have = set(keys(c['id'])) if c else set()
        miss = sorted((x for x in g['items'] if x['key'] not in have), key=lambda x: (x['year'] or 9999, lib.natkey(x['title'])))
        if not miss or (not c and len(g['items']) < 2):    # one movie of a franchise is no collection yet
            continue
        out.append({'tid': tid, 'name': g['name'], 'keys': [x['key'] for x in miss], 'items': miss, 'cid': c['id'] if c else 0, 'n': len(g['items'])})
    return sorted(out, key=lambda x: (x['cid'] == 0, lib.natkey(x['name'])))


def accept(tid):
    """Make (or complete) the collection of TMDB collection tid from the suggestion; returns (collection, added)."""
    s = next((x for x in suggestions() if x['tid'] == tid), None)
    if not s:
        return None, 0
    cid = s['cid'] or create(s['name'], 'franchise', tid)
    for k in s['keys']:
        add(cid, k)
    return get(cid), len(s['keys'])


def dismiss(tid):
    with _lock, lib._db_lock:
        lib.ex('INSERT OR IGNORE INTO coll_dismiss(tid) VALUES(?)', (tid,))


def undismiss():
    with _lock, lib._db_lock:
        lib.ex('DELETE FROM coll_dismiss')


# ---------------------------------------------------------------- themes from TMDB keywords and lists
NOISE = {'duringcreditsstinger', 'aftercreditsstinger', 'woman director', 'sequel', 'prequel', 'remake', '3d', 'imax',
         'based on comic', 'based on novel or book', 'live action remake', 'anime', 'cgi', 'stop motion', 'short film',
         'mixed live action and animation', 'female protagonist', 'male protagonist',
         # TMDB's mood tags: not themes
         'hilarious', 'excited', 'admiring', 'amused', 'joyful', 'awestruck', 'suspenseful', 'intense', 'inspirational',
         'dramatic', 'comforting', 'sentimental', 'playful', 'cheerful', 'celebratory', 'witty', 'whimsical', 'bold',
         'exuberant', 'enthusiastic', 'thoughtful', 'tense', 'familiar', 'mysterious', 'aggressive', 'adoring',
         'appreciative', 'approving', 'audacious', 'callous', 'cautionary', 'compassionate', 'complicated', 'defiant',
         'depressing', 'disheartening', 'empathetic', 'frantic', 'harsh', 'hopeful', 'horrified', 'melodramatic',
         'nostalgic', 'powerful', 'provocative', 'reflective', 'sincere', 'sympathetic', 'tragic', 'vibrant',
         'antagonistic', 'arrogant', 'anxious', 'assertive', 'baffled', 'candid', 'clichéd', 'critical', 'curious',
         'dignified', 'egotistical', 'embarrassed', 'farcical', 'gleeful', 'grim', 'hateful', 'informative', 'ironic',
         'lighthearted', 'loving', 'malicious', 'mean spirited', 'mischievous', 'mocking', 'optimistic', 'pessimistic',
         'pretentious', 'ridiculous', 'romantic', 'sarcastic', 'shocking', 'silly', 'somber', 'straightforward', 'urgent'}


def kw_index():
    """{keyword id: {'name', 'items': [catalogue entries]}} of the scanned library."""
    lt = _lib_tmdb()
    out = {}
    for r in lib.q('SELECT * FROM tmdb_kw'):
        it = lt.get((r['kind'], r['tmdb']))
        if not it:
            continue
        for kid, name in json.loads(r['kws'] or '[]'):
            e = out.setdefault(kid, {'kw': kid, 'name': name, 'items': []})
            if it not in e['items']:
                e['items'].append(it)
    return out


def _kw_entry(e, mine):
    c = mine.get(e['kw'])
    have = set(keys(c['id'])) if c else set()
    miss = sorted((x for x in e['items'] if x['key'] not in have), key=lambda x: lib.natkey(x['title']))
    return dict(e, miss=miss, cid=c['id'] if c else 0)


def kw_suggestions(least=3):
    """Keywords shared by `least` and more library entries, not noise, not dismissed, not (fully) a theme here yet;
    the most common first."""
    gone = {r['kw'] for r in lib.q('SELECT kw FROM kw_dismiss')}
    mine = {c['kw']: c for c in all_() if c.get('kw')}
    out = []
    for e in kw_index().values():
        if e['kw'] in gone or e['name'].casefold() in NOISE or len(e['items']) < least:
            continue
        x = _kw_entry(e, mine)
        if x['miss']:
            out.append(x)
    return sorted(out, key=lambda x: (-len(x['items']), lib.natkey(x['name'])))


def kw_find(q):
    """Keywords of the library whose name contains the query (any case), with their entries."""
    q = q.strip().casefold()
    if not q:
        return []
    mine = {c['kw']: c for c in all_() if c.get('kw')}
    return sorted((_kw_entry(e, mine) for e in kw_index().values() if q in e['name'].casefold()),
                  key=lambda x: (-len(x['items']), lib.natkey(x['name'])))


def kw_accept(kid, name):
    """Make (or complete) the theme of keyword kid; returns (collection, added)."""
    e = kw_index().get(kid)
    if not e:
        return None, 0
    x = _kw_entry(e, {c['kw']: c for c in all_() if c.get('kw')})
    cid = x['cid']
    if not cid:
        cid = create((name or e['name']).strip() or e['name'], 'theme')
        with _lock, lib._db_lock:
            lib.ex('UPDATE colls SET kw=? WHERE id=?', (kid, cid))
    for it in x['miss']:
        add(cid, it['key'])
    return get(cid), len(x['miss'])


def kw_dismiss(kid):
    with _lock, lib._db_lock:
        lib.ex('INSERT OR IGNORE INTO kw_dismiss(kw) VALUES(?)', (kid,))


def kw_undismiss():
    with _lock, lib._db_lock:
        lib.ex('DELETE FROM kw_dismiss')


def list_import(ref, lang):
    """A TMDB list (its address or number) as a theme of the library entries on it: returns (collection or None,
    entries added, items on the list)."""
    m = re.search(r'list/(\d+)', ref) or re.match(r'^\s*(\d+)\s*$', ref)
    if not m:
        return None, 0, 0
    lid = int(m.group(1))
    lt = _lib_tmdb()
    name, found, total, page = '', [], 0, 1
    while page <= 50:
        d = meta._get('list/%d' % lid, lang, page=page)
        name = name or d.get('name') or ('TMDB %d' % lid)
        its = d.get('items') or []
        total += len(its)
        for x in its:
            it = lt.get((x.get('media_type') or ('tv' if x.get('name') and not x.get('title') else 'movie'), x.get('id')))
            if it and it not in found:
                found.append(it)
        if page >= (d.get('total_pages') or 1) or not its:
            break
        page += 1
    if not found:
        return None, 0, total
    cid = create(name, 'theme')
    for it in found:
        add(cid, it['key'])
    return get(cid), len(found), total
