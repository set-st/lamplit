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


def keys(cid):
    return [r['ikey'] for r in lib.q('SELECT ikey FROM coll_items WHERE cid=? ORDER BY added', (cid,))]


def members():
    """{collection id: [keys]} of all collections."""
    out = {}
    for r in lib.q('SELECT cid, ikey FROM coll_items ORDER BY added'):
        out.setdefault(r['cid'], []).append(r['ikey'])
    return out


def of_key(key):
    return [dict(r) for r in lib.q('SELECT c.* FROM colls c JOIN coll_items i ON i.cid=c.id WHERE i.ikey=? ORDER BY c.name', (key,))]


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
        lib.ex('DELETE FROM coll_items WHERE cid=? AND ikey=?', (cid, key))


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
