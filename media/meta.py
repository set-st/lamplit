"""Hand-edited descriptions of videos: title, year, genres, overview, cast and directors, kept in the local database.
The edit form can fill them from TMDB (themoviedb.org, with the key from Settings), the search query comes from the
file name (GuessIt). Nothing is fetched by itself: only when somebody presses "Search" or "Apply to the series"."""
import json, os, re, threading, time, urllib.parse, urllib.request
import lib

try:
    import guessit as _guessit
except Exception:          # the image without GuessIt still works: the search query is the readable file name
    _guessit = None

_lock = threading.RLock()
lib._db.executescript('''
CREATE TABLE IF NOT EXISTS meta(
  fid TEXT PRIMARY KEY, kind TEXT DEFAULT 'movie', title TEXT DEFAULT '', otitle TEXT DEFAULT '', year INTEGER DEFAULT 0,
  genres TEXT DEFAULT '[]', overview TEXT DEFAULT '', show TEXT DEFAULT '', season INTEGER DEFAULT 0, episode INTEGER DEFAULT 0,
  ep_title TEXT DEFAULT '', tmdb INTEGER DEFAULT 0, updated REAL DEFAULT 0, lang TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS people(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, tmdb INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS people_tmdb ON people(tmdb);
CREATE INDEX IF NOT EXISTS people_name ON people(name);
CREATE TABLE IF NOT EXISTS credits(fid TEXT, pid INTEGER, job TEXT, role TEXT DEFAULT '', ord INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS credits_fid ON credits(fid);
CREATE INDEX IF NOT EXISTS credits_pid ON credits(pid);
CREATE TABLE IF NOT EXISTS meta_link(fid TEXT PRIMARY KEY, main TEXT);
''')

if 'lang' not in [r[1] for r in lib._db.execute('PRAGMA table_info(meta)')]:
    lib._db.execute("ALTER TABLE meta ADD COLUMN lang TEXT DEFAULT ''")    # language TMDB data was taken in
for _c in ('poster', 'backdrop'):           # TMDB image paths ('/abc.jpg'); local copies in media-data/art/
    if _c not in [r[1] for r in lib._db.execute('PRAGMA table_info(meta)')]:
        lib._db.execute("ALTER TABLE meta ADD COLUMN %s TEXT DEFAULT ''" % _c)
lib._db.execute('CREATE TABLE IF NOT EXISTS tails(fid TEXT PRIMARY KEY, since REAL)')   # data of files that are gone

ART = os.path.join(lib.DATA, 'art')
ART_SIZE = {'poster': 'w342', 'backdrop': 'w1280'}

CACHE = {}                 # fid -> meta row as a dict (all of them: a few thousand at most), for cards and search
# Other copies of a movie (versions, see _part_map) keep no description of their own: they point to the file that holds
# it, the first file of the best copy (meta_link). CACHE has them too, as a copy of that row under their own fid.
LINK = {}                  # fid -> fid holding its description


def _load():
    with _lock:
        CACHE.clear()
        LINK.clear()
        for r in lib.q('SELECT * FROM meta'):
            CACHE[r['fid']] = _row(r)
        for r in lib.q('SELECT fid, main FROM meta_link'):
            if r['main'] in CACHE and r['fid'] not in CACHE:
                LINK[r['fid']] = r['main']
                CACHE[r['fid']] = dict(CACHE[r['main']], fid=r['fid'])
            else:
                lib.ex('DELETE FROM meta_link WHERE fid=?', (r['fid'],))


def src(fid):
    """The file whose row holds this file's description (itself, or the main copy of the movie)."""
    return LINK.get(fid, fid)


def _ident(m):
    return m['tmdb'] or (m['title'].casefold(), m['year'])


def _views(main):
    """Refresh the CACHE copies of the files linked to main."""
    for f, m in list(LINK.items()):
        if m == main:
            CACHE[f] = dict(CACHE[main], fid=f)


def _link(fid, main):
    """fid drops its own description and shares main's."""
    lib.ex('DELETE FROM meta WHERE fid=?', (fid,))
    lib.ex('DELETE FROM credits WHERE fid=?', (fid,))
    lib.ex('INSERT OR REPLACE INTO meta_link(fid, main) VALUES(?,?)', (fid, main))
    LINK[fid] = main
    CACHE[fid] = dict(CACHE[main], fid=fid)


def _unlink(fid):
    lib.ex('DELETE FROM meta_link WHERE fid=?', (fid,))
    LINK.pop(fid, None)


def _promote(old, new):
    """Move the description held by old to new (one of its linked files); old's other links follow."""
    _unlink(new)
    lib.ex('DELETE FROM meta WHERE fid=?', (new,))
    lib.ex('DELETE FROM credits WHERE fid=?', (new,))
    lib.ex('UPDATE meta SET fid=? WHERE fid=?', (new, old))
    lib.ex('UPDATE credits SET fid=? WHERE fid=?', (new, old))
    lib.ex('UPDATE meta_link SET main=? WHERE main=?', (new, old))
    for f, m in list(LINK.items()):
        if m == old:
            LINK[f] = new
    CACHE[new] = dict(CACHE[old], fid=new)
    CACHE.pop(old, None)


def link_versions():
    """Copies of one movie share one description: it stays with the first file of the best copy, the other copies'
    own rows go (parts of one copy keep theirs: each is a file of its own, like an episode). Run after anything that
    changes descriptions or files."""
    pm = _part_map()
    n = 0
    with _lock, lib._db_lock:
        for key, vl in pm['vers'].items():
            main = vl[0][0]
            if main not in CACHE:
                continue
            if main in LINK:                         # a better copy turned up: the description moves to it
                old = LINK[main]
                _promote(old, main)
                if old in pm['map']:
                    _link(old, main)
                n += 1
            for u in vl[1:]:
                for f in u:
                    if LINK.get(f) != main and f in CACHE and _ident(CACHE[f]) == _ident(CACHE[main]):
                        if f not in LINK:
                            for g, m in list(LINK.items()):   # files that pointed to f now point to main
                                if m == f:
                                    _link(g, main)
                        _link(f, main)
                        n += 1
        if n:
            lib.ex('DELETE FROM people WHERE id NOT IN (SELECT pid FROM credits)')
    return n


def _row(r):
    d = dict(r)
    d['genres'] = json.loads(d.get('genres') or '[]')
    return d


def get(fid):
    return CACHE.get(fid)


def credits(fid):
    return [dict(r) for r in lib.q('SELECT c.job, c.role, c.ord, p.id, p.name, p.tmdb FROM credits c JOIN people p ON p.id=c.pid '
                                   'WHERE c.fid=? ORDER BY c.job DESC, c.ord', (src(fid),))]


def names_of(fid):
    return ' '.join(r['name'] for r in lib.q('SELECT p.name FROM credits c JOIN people p ON p.id=c.pid WHERE c.fid=?', (src(fid),)))


# ---------------------------------------------------------------- display
EP_NAME = None      # set by the interface: the episode title of a description in the interface language (episodes.py), or None
TITLE = None        # set by the interface: the movie or series title in the interface language (titles.py), or None


def display_title(f, with_year=False):
    """Title for cards and pages: the edited one when there is one, else the readable file name."""
    m = CACHE.get(f['id'])
    if not m or not (m['title'] or m['show'] or m['ep_title']):
        return lib.title_of(f['name'])
    if m['kind'] == 'tv':
        code = 'S%02dE%02d' % (m['season'], m['episode']) if m['episode'] else ''
        base = (TITLE(m) if TITLE else None) or m['show'] or m['title']
        ep = (EP_NAME(m) if EP_NAME else None) or m['ep_title']
        if ep:
            return '%s%s' % ((code + ' · ') if code else '', ep)
        return ' '.join(x for x in (base, code) if x)
    t = (TITLE(m) if TITLE else None) or m['title']
    return '%s (%d)' % (t, m['year']) if with_year and m['year'] else t


def search_text(fid):
    m = CACHE.get(fid)
    if not m:
        return ''
    return ' '.join([m['title'], m['otitle'], m['show'], m['ep_title'], (TITLE(m) if TITLE else None) or '', str(m['year'] or '')] + m['genres']).casefold()


# ---------------------------------------------------------------- saving
def _person(name, tmdb=0):
    name = name.strip()
    if tmdb:
        r = lib.q1('SELECT id, name FROM people WHERE tmdb=?', (tmdb,))
        if r:
            if r['name'] != name:
                lib.ex('UPDATE people SET name=? WHERE id=?', (name, r['id']))
            return r['id']
    r = lib.q1('SELECT id, tmdb FROM people WHERE name=? COLLATE NOCASE ORDER BY tmdb DESC LIMIT 1', (name,))
    if r and (not tmdb or not r['tmdb']):
        if tmdb:
            lib.ex('UPDATE people SET tmdb=? WHERE id=?', (tmdb, r['id']))
        return r['id']
    with lib._db_lock:
        cur = lib._db.execute('INSERT INTO people(name, tmdb) VALUES(?, ?)', (name, tmdb or 0))
        return cur.lastrowid


def _imgpath(p):
    p = (p or '').strip()
    return p if re.match(r'^/[\w.-]+\.(jpg|jpeg|png|webp)$', p) else ''


def art_file(kind, p):
    """Local copy of a TMDB image: media-data/art/<poster|backdrop>/<name>."""
    return os.path.join(ART, kind, p.lstrip('/'))


def fetch_art(kind, p):
    """Download a TMDB poster or backdrop once (image.tmdb.org needs no key). True when the local copy exists."""
    p = _imgpath(p)
    if not p:
        return False
    out = art_file(kind, p)
    if os.path.exists(out):
        return True
    os.makedirs(os.path.dirname(out), exist_ok=True)
    try:
        req = urllib.request.Request('https://image.tmdb.org/t/p/%s%s' % (ART_SIZE[kind], p), headers={'User-Agent': 'media-library'})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = r.read()
        if len(data) < 500:
            return False
        with open(out + '.tmp', 'wb') as fh:
            fh.write(data)
        os.replace(out + '.tmp', out)
        return True
    except Exception as e:
        print('art', p, e, flush=True)
        return False


def used_art():
    out = {(k, r[k]) for r in lib.q("SELECT DISTINCT poster, backdrop FROM meta") for k in ('poster', 'backdrop') if r[k]}
    try:                     # people photos (people.py) are in use as long as their person is known
        out |= {('profile', r['photo']) for r in lib.q("SELECT photo FROM person_info WHERE photo!=''")}
    except Exception:
        pass
    return out


def unused_art():
    """Local images no description points to any more: [(path, size)]."""
    used = {art_file(k, p) for k, p in used_art()}
    out = []
    for k in ART_SIZE:
        d = os.path.join(ART, k)
        for n in (os.listdir(d) if os.path.isdir(d) else []):
            fp = os.path.join(d, n)
            if fp not in used:
                out.append((fp, os.path.getsize(fp)))
    return out


def purge(fids):
    """Forget the descriptions of these (gone) files."""
    with _lock, lib._db_lock:
        for f in fids:
            _drop(f)
            lib.ex('DELETE FROM tails WHERE fid=?', (f,))
        _ver[0] += 1
        lib.ex('DELETE FROM people WHERE id NOT IN (SELECT pid FROM credits)')


def save(fid, d):
    """d: kind, title, otitle, year, genres [..], overview, show, season, episode, ep_title, tmdb,
    cast [{name, role, tmdb}], directors [{name, tmdb}]."""
    genres = [g.strip() for g in d.get('genres') or [] if g.strip()]
    row = (fid, d.get('kind') or 'movie', (d.get('title') or '').strip(), (d.get('otitle') or '').strip(), int(d.get('year') or 0),
           json.dumps(genres, ensure_ascii=False), (d.get('overview') or '').strip(), (d.get('show') or '').strip(),
           int(d.get('season') or 0), int(d.get('episode') or 0), (d.get('ep_title') or '').strip(), int(d.get('tmdb') or 0), time.time(),
           d.get('lang') or '', _imgpath(d.get('poster')), _imgpath(d.get('backdrop')))
    with _lock, lib._db_lock:
        if fid in LINK:          # a copy of a movie: the shared description, unless it now says another movie
            mn = LINK[fid]
            if row[1] == 'movie' and (row[11] or (row[2].casefold(), row[4])) == _ident(CACHE[mn]):
                fid = mn
                row = (mn,) + row[1:]
            else:
                _unlink(fid)
        lib.ex('INSERT OR REPLACE INTO meta(fid,kind,title,otitle,year,genres,overview,show,season,episode,ep_title,tmdb,updated,lang,poster,backdrop) '
               'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', row)
        lib.ex('DELETE FROM credits WHERE fid=?', (fid,))
        for job, lst in (('director', d.get('directors') or []), ('cast', d.get('cast') or [])):
            for k, p in enumerate(lst):
                if (p.get('name') or '').strip():
                    lib.ex('INSERT INTO credits(fid,pid,job,role,ord) VALUES(?,?,?,?,?)',
                           (fid, _person(p['name'], int(p.get('tmdb') or 0)), job, (p.get('role') or '').strip(), k))
        lib.ex('DELETE FROM people WHERE id NOT IN (SELECT pid FROM credits)')
        CACHE[fid] = _row(lib.q1('SELECT * FROM meta WHERE fid=?', (fid,)))
        _views(fid)
        _ver[0] += 1
    link_versions()


def _drop(fid):
    """This file loses its description; the copies sharing it keep it (it moves to one of them)."""
    if fid in LINK:
        _unlink(fid)
    else:
        deps = [f for f, m in LINK.items() if m == fid]
        if deps:
            live = {r['id'] for r in lib.q('SELECT id FROM files WHERE id IN (%s)' % ','.join('?' * len(deps)), deps)}
            _promote(fid, sorted(deps, key=lambda f: f not in live)[0])
        else:
            lib.ex('DELETE FROM meta WHERE fid=?', (fid,))
            lib.ex('DELETE FROM credits WHERE fid=?', (fid,))
    CACHE.pop(fid, None)


def remove(fid):
    with _lock, lib._db_lock:
        _drop(fid)
        lib.ex('DELETE FROM people WHERE id NOT IN (SELECT pid FROM credits)')
        _ver[0] += 1
    link_versions()


def form_of(fid):
    """Everything the edit form shows, as plain data."""
    m = CACHE.get(fid) or {}
    cr = credits(fid)
    return {'kind': m.get('kind', ''), 'title': m.get('title', ''), 'otitle': m.get('otitle', ''), 'year': m.get('year') or '',
            'genres': m.get('genres', []), 'overview': m.get('overview', ''), 'show': m.get('show', ''),
            'season': m.get('season') or '', 'episode': m.get('episode') or '', 'ep_title': m.get('ep_title', ''),
            'tmdb': m.get('tmdb') or 0, 'lang': m.get('lang') or '', 'poster': m.get('poster') or '', 'backdrop': m.get('backdrop') or '',
            'cast': [{'name': c['name'], 'role': c['role'], 'tmdb': c['tmdb']} for c in cr if c['job'] == 'cast'],
            'directors': [{'name': c['name'], 'tmdb': c['tmdb']} for c in cr if c['job'] == 'director']}


# ---------------------------------------------------------------- guessing from the file name
def guess(f):
    """{title, year, kind, season, episode} from the file name and its folders."""
    rel = f['path'].split('/', 1)[-1]
    out = {'title': lib.title_of(f['name']), 'year': 0, 'kind': 'movie', 'season': 0, 'episode': 0}
    ep = lib.episode(f['name'])
    if _guessit:
        try:
            g = _guessit.guessit(rel)
            if g.get('title'):
                out['title'] = str(g['title'])
            if isinstance(g.get('year'), int):
                out['year'] = g['year']
            if g.get('type') == 'episode':
                out['kind'] = 'tv'
                out['season'] = g.get('season') if isinstance(g.get('season'), int) else 0
                out['episode'] = g.get('episode') if isinstance(g.get('episode'), int) else 0
        except Exception:
            pass
    if ep:                  # our own S01E02 / 1x02 reading is the more reliable one
        out['kind'], out['season'], out['episode'] = 'tv', ep[0], ep[1]
        if not _guessit:
            out['title'] = re.sub(r'\s*\bS\d{1,2}\s?E\d{1,3}\b.*$', '', out['title'], flags=re.I) or lib.dir_title(f['dir'].split('/')[-1])
    return out


# ---------------------------------------------------------------- TMDB
API = 'https://api.themoviedb.org/3/'
IMG = 'https://image.tmdb.org/t/p/w92'
LANG = {'uk': 'uk-UA', 'ru': 'ru-RU', 'en': 'en-US'}


def key():
    return (lib.CFG.get('tmdb_key') or os.environ.get('TMDB_API_KEY') or '').strip()


class TmdbError(Exception):
    pass


def _get(path, lang, **params):
    k = key()
    if not k:
        raise TmdbError('no key')
    params = {a: b for a, b in params.items() if b not in (None, '', 0)}
    params['language'] = LANG.get(lang, 'en-US')
    headers = {'Accept': 'application/json', 'User-Agent': 'media-library'}
    if len(k) > 40:         # a v4 "read access token"
        headers['Authorization'] = 'Bearer ' + k
    else:                   # a v3 "API key"
        params['api_key'] = k
    req = urllib.request.Request(API + path + '?' + urllib.parse.urlencode(params), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise TmdbError('401: wrong key' if e.code == 401 else 'HTTP %d' % e.code)
    except Exception as e:
        raise TmdbError(str(e)[:120])


def _year(s):
    return int(s[:4]) if s and s[:4].isdigit() else 0


def search(query, year, kind, lang):
    """Up to 12 movies and series, the guessed kind first."""
    out, seen = [], set()
    kinds = ['tv', 'movie'] if kind == 'tv' else ['movie', 'tv']
    for kd in kinds:
        for y in ([year, 0] if year else [0]):
            ypar = {'year': y} if kd == 'movie' else {'first_air_date_year': y}
            res = _get('search/' + kd, lang, query=query, include_adult='false', **ypar).get('results') or []
            for r in res:
                if (kd, r['id']) in seen:
                    continue
                seen.add((kd, r['id']))
                out.append({'kind': kd, 'id': r['id'], 'title': r.get('title') or r.get('name') or '',
                            'otitle': r.get('original_title') or r.get('original_name') or '',
                            'year': _year(r.get('release_date') or r.get('first_air_date') or ''),
                            'overview': (r.get('overview') or '')[:220],
                            'poster': (IMG + r['poster_path']) if r.get('poster_path') else ''})
            if res:
                break
    return out[:12]


def details(kind, tid, lang, season=0, episode=0):
    """Form data of one TMDB movie or series (and the episode, when season/episode are given)."""
    if kind == 'tv':
        d = _get('tv/%d' % tid, lang, append_to_response='aggregate_credits')
        cast = [{'name': c['name'], 'tmdb': c['id'], 'role': ', '.join(x.get('character') or '' for x in c.get('roles') or [] if x.get('character'))[:80]}
                for c in (d.get('aggregate_credits') or {}).get('cast', [])[:15]]
        dirs = [{'name': c['name'], 'tmdb': c['id']} for c in d.get('created_by') or []]
        out = {'kind': 'tv', 'tmdb': tid, 'show': d.get('name') or '', 'title': d.get('name') or '',
               'otitle': d.get('original_name') or '', 'year': _year(d.get('first_air_date') or ''),
               'genres': [g['name'] for g in d.get('genres') or []], 'overview': d.get('overview') or '',
               'cast': cast, 'directors': dirs, 'season': season or '', 'episode': episode or '', 'ep_title': '',
               'poster': d.get('poster_path') or '', 'backdrop': d.get('backdrop_path') or ''}
        if season and episode:
            e = episode_names(tid, season, lang).get(episode)
            if e:
                out['ep_title'] = e
        if not out['overview'] and lang != 'en':
            out['overview'] = _get('tv/%d' % tid, 'en').get('overview') or ''
        return out
    d = _get('movie/%d' % tid, lang, append_to_response='credits')
    cr = d.get('credits') or {}
    out = {'kind': 'movie', 'tmdb': tid, 'title': d.get('title') or '', 'otitle': d.get('original_title') or '',
           'year': _year(d.get('release_date') or ''), 'genres': [g['name'] for g in d.get('genres') or []],
           'overview': d.get('overview') or '', 'show': '', 'season': '', 'episode': '', 'ep_title': '',
           'cast': [{'name': c['name'], 'tmdb': c['id'], 'role': (c.get('character') or '')[:80]} for c in cr.get('cast', [])[:15]],
           'directors': [{'name': c['name'], 'tmdb': c['id']} for c in cr.get('crew', []) if c.get('job') == 'Director'],
           'poster': d.get('poster_path') or '', 'backdrop': d.get('backdrop_path') or ''}
    if not out['overview'] and lang != 'en':
        out['overview'] = _get('movie/%d' % tid, 'en').get('overview') or ''
    return out


_seasons = {}


def episode_names(tid, season, lang):
    """{episode number: title}; a title TMDB has only as a placeholder in this language ("Серія 21") is taken in English."""
    k = (tid, season, lang)
    if k not in _seasons:
        def fetch(lg):
            try:
                d = _get('tv/%d/season/%d' % (tid, season), lg)
                return {e['episode_number']: (e.get('name') or '').strip() for e in d.get('episodes') or []}
            except TmdbError:
                return {}
        names = fetch(lang)
        if lang != 'en' and any(_GENERIC.match(t) or not t for t in names.values()):
            en = fetch('en')
            for n, t in names.items():
                if (_GENERIC.match(t) or not t) and en.get(n) and not _GENERIC.match(en[n]):
                    names[n] = en[n]
        _seasons[k] = {n: ('' if _GENERIC.match(t) else t) for n, t in names.items()}
    return _seasons[k]


_GENERIC = re.compile(r'^(серія|серия|episode|эпизод|епізод)\s*\d+$', re.I)


def apply_series(fid, data, lang):
    """Copy the series part of a saved description to every episode in the same folder tree of the series,
    each with its own season/episode and (from TMDB, when the series came from there) its episode title.
    Returns the number of episodes updated."""
    f = lib.q1('SELECT * FROM files WHERE id=?', (fid,))
    if not f:
        return 0
    # the series folder: the parent of "Season NN" folders, else the file's own folder
    base = series_base(f['dir'])
    like = re.sub(r'([\\%_])', r'\\\1', base) + '/%'
    rows = lib.q("SELECT * FROM files WHERE dir=? OR dir LIKE ? ESCAPE '\\'", (base, like))
    n = 0
    for r in rows:
        if r['id'] == fid:
            continue
        g = guess(r)
        if not g['episode']:
            continue
        d = dict(data)
        d['season'], d['episode'] = g['season'], g['episode']
        d['ep_title'] = ''
        if data.get('tmdb') and g['season']:
            try:
                d['ep_title'] = episode_names(int(data['tmdb']), g['season'], lang).get(g['episode'], '')
            except Exception:
                pass
        old = CACHE.get(r['id'])
        if old and old.get('ep_title') and not d['ep_title'] and not data.get('tmdb'):
            d['ep_title'] = old['ep_title']          # keep a title typed by hand
        save(r['id'], d)
        n += 1
    return n


# ---------------------------------------------------------------- library changes
def on_scan(moves, added):
    """After a scan: descriptions follow moved/renamed files; new episodes of a described series get its description
    (episode titles from TMDB in the background, when the series came from there). Descriptions of removed files stay
    in the database, so a file that comes back (a share that was down, an exclusion undone) has its description again."""
    _ver[0] += 1
    if moves:
        with _lock, lib._db_lock:
            for a, b in moves.items():
                lib.ex('DELETE FROM meta WHERE fid=?', (b,))
                lib.ex('UPDATE meta SET fid=? WHERE fid=?', (b, a))
                if a in CACHE:
                    lib.ex('DELETE FROM credits WHERE fid=?', (b,))
                    lib.ex('UPDATE credits SET fid=? WHERE fid=?', (b, a))
                if a in CACHE:
                    CACHE[b] = dict(CACHE.pop(a), fid=b)
                if a in LINK:
                    lib.ex('UPDATE meta_link SET fid=? WHERE fid=?', (b, a))
                    LINK[b] = LINK.pop(a)
                lib.ex('UPDATE meta_link SET main=? WHERE main=?', (b, a))
                for f, m in list(LINK.items()):
                    if m == a:
                        LINK[f] = b
    link_versions()
    if added:
        threading.Thread(target=describe_new, args=(added,), daemon=True).start()


def describe_new(ids):
    """New files next to described episodes of a series (same folder, or a sibling "Season NN" folder) get the
    series description with their own season/episode."""
    done = 0
    for i in ids:
        if i in CACHE:
            continue
        f = lib.q1('SELECT * FROM files WHERE id=?', (i,))
        if not f:
            continue
        g = guess(f)
        if not g['episode']:
            continue
        base = series_base(f['dir'])
        like = re.sub(r'([\\%_])', r'\\\1', base) + '/%'
        sib = [r['id'] for r in lib.q("SELECT id FROM files WHERE dir=? OR dir LIKE ? ESCAPE '\\'", (base, like)) if r['id'] in CACHE and r['id'] != i]
        src = next((CACHE[x] for x in sib if CACHE[x]['kind'] == 'tv'), None)
        if not src:
            continue
        d = form_of(src['fid'])
        d.update(season=g['season'], episode=g['episode'], ep_title='')
        if d.get('tmdb') and g['season'] and key():
            try:
                d['ep_title'] = episode_names(int(d['tmdb']), g['season'], d.get('lang') or 'uk').get(g['episode'], '')
            except Exception:
                d['ep_title'] = ''
        save(i, d)
        done += 1
    if done:
        print('described %d new episodes' % done, flush=True)


def series_base(d):
    """The series folder: the parent of a "Season NN" folder, else the folder itself."""
    if re.match(r'^(season|сезон|s)\s*\d+$', d.split('/')[-1].strip(), re.I) and '/' in d:
        return d.rsplit('/', 1)[0]
    return d


# ---------------------------------------------------------------- catalogue
_ver = [0]                 # bumped when descriptions or files change: the parts map is rebuilt
_parts = {'ver': -1, 'map': {}, 'unit': {}, 'vers': {}}
PART = re.compile(r'[\s._\-(\[]*\b(cd|disc|disk|dvd|part|pt|часть|частина|ч)[\s._]*\d{1,2}\b[)\]]?', re.I)


def _stem(name):
    return ' '.join(PART.sub(' ', lib.title_of(name)).casefold().split())


def _part_map():
    """Movies described alike (the same TMDB id, or title and year) are one catalogue entry, wherever they lie:
    - parts: files of one folder named the same but for a part number ("Segun (1980) CD1…CD8") play one after another;
    - versions: anything else (a 1080p and a 720p copy, "Plex Versions/Optimized for TV"): one is picked to watch.
    A version is a list of parts (most are one file); versions go best first (height, then size); the entry is keyed
    by the first file of the best one. {fid: key}, {fid: its version}, {key: [versions]}."""
    with _lock:
        if _parts['ver'] == _ver[0]:
            return _parts
        files = {r['id']: r for r in lib.q('SELECT id, dir, name, h, size FROM files')}
        groups = {}
        for fid, m in list(CACHE.items()):
            if m['kind'] == 'movie' and fid in files and (m['tmdb'] or m['title']):
                groups.setdefault(m['tmdb'] or (m['title'].casefold(), m['year']), []).append(fid)
        mp, un, vs = {}, {}, {}
        for fids in groups.values():
            if len(fids) < 2:
                continue
            units = {}
            for f in fids:
                r = files[f]
                units.setdefault((r['dir'], _stem(r['name'])) if PART.search(lib.title_of(r['name'])) else f, []).append(f)
            vl = []
            for u in units.values():
                u.sort(key=lambda f: lib.natkey(files[f]['name']))
                vl.append(u)
            vl.sort(key=lambda u: (-max(files[f]['h'] or 0 for f in u), -sum(files[f]['size'] or 0 for f in u),
                                   lib.natkey(files[u[0]]['dir'] + '/' + files[u[0]]['name'])))
            key = 'mv:' + vl[0][0]
            vs[key] = vl
            for u in vl:
                for f in u:
                    mp[f], un[f] = key, u
        _parts.update(ver=_ver[0], map=mp, unit=un, vers=vs)
        return _parts


def parts(fid):
    """The files of the version this file belongs to, in order (just [fid] for a movie in one file)."""
    return _part_map()['unit'].get(fid, [fid])


def versions(fid):
    """All versions (each a list of parts) of the movie this file is in, best first; [[fid]] when there is one."""
    pm = _part_map()
    return pm['vers'].get(pm['map'].get(fid), [parts(fid)])


def entry_fids(fid):
    """Every file of the catalogue entry of a movie file (all versions and parts)."""
    return [f for u in versions(fid) for f in u]


def name_parts(fid):
    """Files of the same folder named like this one but for the part number (CD1, part 2, часть 3): the files
    "Apply to all parts" describes; [] when the name has no part number."""
    f = lib.q1('SELECT dir, name FROM files WHERE id=?', (fid,))
    if not f or not PART.search(lib.title_of(f['name'])):
        return []
    stem = lambda n: PART.sub(' ', lib.title_of(n)).casefold().split()
    me = stem(f['name'])
    out = [r for r in lib.q('SELECT id, name FROM files WHERE dir=?', (f['dir'],)) if PART.search(lib.title_of(r['name'])) and stem(r['name']) == me]
    return [r['id'] for r in sorted(out, key=lambda r: lib.natkey(r['name']))] if len(out) > 1 else []


def key_of(fid, m):
    """The catalogue entry a described file belongs to: its own for a movie (the best version's first file for a movie
    in several files or versions), the series' for an episode."""
    if m['kind'] == 'tv':
        return 'tv:%s' % (m['tmdb'] or (m['show'] or m['title']).casefold() or fid)
    return _part_map()['map'].get(fid, 'mv:' + fid)


def items():
    """Catalogue entries from the described files that still exist: a movie per file, a series once.
    Each: key, kind, fids, title, otitle, year, genres, pids {person id: 'cast'|'director'}, added (newest mtime), dir."""
    files = {r['id']: r for r in lib.q('SELECT id, mtime, dir, name FROM files')}
    cred = {}
    for r in lib.q('SELECT fid, pid, job FROM credits'):
        cred.setdefault(r['fid'], {}).setdefault(r['pid'], r['job'])
    groups = {}
    for fid, m in list(CACHE.items()):
        if fid not in files:
            continue
        groups.setdefault(key_of(fid, m), []).append(fid)
    out = []
    pm = _part_map()
    for key, fids in groups.items():
        nv = 1
        if key in pm['vers']:          # a movie in several versions: the entry stands for the best one
            nv = len(pm['vers'][key])
            fids = [f for f in pm['vers'][key][0] if f in files] or fids
        else:
            fids.sort(key=lambda f: lib.natkey(files[f]['dir'] + '/' + files[f]['name']))
        m = CACHE[fids[0]]
        pids = {}
        for fid in fids:
            for pid, job in cred.get(fid, {}).items():
                if pids.get(pid) != 'director':
                    pids[pid] = job
        tv = m['kind'] == 'tv'
        out.append({'key': key, 'kind': m['kind'], 'fids': fids, 'nv': nv,
                    'title': (TITLE(m) if TITLE else None) or ((m['show'] or m['title']) if tv else m['title']),
                    'otitle': m['otitle'], 'year': m['year'], 'genres': m['genres'], 'pids': pids,
                    'added': max(files[f]['mtime'] or 0 for f in fids),
                    'dir': os.path.commonpath([files[f]['dir'] for f in fids]) if len(fids) > 1 else files[fids[0]]['dir']})
    return out


# ---------------------------------------------------------------- browsing by people and genres
def person(pid):
    return lib.q1('SELECT * FROM people WHERE id=?', (pid,))


def files_of_person(pid):
    return [r['fid'] for r in lib.q('SELECT DISTINCT fid FROM credits WHERE pid=?', (pid,))]


def files_of_genre(name):
    n = name.casefold()
    return [fid for fid, m in list(CACHE.items()) if any(g.casefold() == n for g in m['genres'])]


def all_genres():
    c = {}
    for m in list(CACHE.values()):
        for g in m['genres']:
            c[g] = c.get(g, 0) + 1
    return sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))


_load()
threading.Thread(target=link_versions, daemon=True).start()
lib.ON_SCAN.append(on_scan)
