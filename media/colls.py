"""Collections: hand-made groups of catalogue entries. A franchise ("Harry Potter", "Star Wars") lists its parts by year,
a theme ("New Year movies") by title. Members are catalogue keys (meta.key_of: 'mv:<file id>' for a movie,
'tv:<tmdb id or name>' for a series), so a whole series goes into a collection at once. A franchise can be filled from
the TMDB collection of the same name: the parts that are in the library are added."""
import threading, time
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
            return meta.key_of(k[3:], m)
    return k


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
''')
SCAN = {'running': False, 'done': 0, 'total': 0, 'err': '', 'finished': 0}


def _scan(lang, again):
    """Ask TMDB which collection each described movie belongs to (once per movie; again=True asks anew)."""
    try:
        have = {r['tmdb'] for r in lib.q('SELECT tmdb FROM tmdb_bc')}
        ids = sorted({meta.get(it['fids'][0])['tmdb'] for it in meta.items()
                      if it['kind'] == 'movie' and (meta.get(it['fids'][0]) or {}).get('tmdb')})
        todo = [t for t in ids if again or t not in have]
        SCAN.update(total=len(todo), done=0, err='')
        for t in todo:
            try:
                c = meta._get('movie/%d' % t, lang).get('belongs_to_collection')
            except meta.TmdbError as e:
                if 'no key' in str(e) or '401' in str(e):
                    raise
                c = None                      # a movie TMDB no longer has: just not part of anything
            with _lock, lib._db_lock:
                lib.ex('INSERT OR REPLACE INTO tmdb_bc(tmdb, tid, tname, checked) VALUES(?,?,?,?)',
                       (t, (c or {}).get('id') or 0, (c or {}).get('name') or '', time.time()))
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
    import re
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
