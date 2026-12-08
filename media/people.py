"""People pages: a photo, dates and a short biography from TMDB for everyone in the credits who has a TMDB id.
Kept per TMDB person (so it survives a description being saved again), the photo as a local copy in
media-data/art/profile/. Filled in the background when the people catalogue is opened (the most frequent people
first), and right away when a person's page is opened."""
import threading, time
import lib, meta

lib._db.executescript('''
CREATE TABLE IF NOT EXISTS person_info(tmdb INTEGER PRIMARY KEY, photo TEXT DEFAULT '', bio TEXT DEFAULT '', lang TEXT DEFAULT '',
  born TEXT DEFAULT '', died TEXT DEFAULT '', place TEXT DEFAULT '', fetched REAL DEFAULT 0);
''')
meta.ART_SIZE['profile'] = 'w185'
FILL = {'running': False, 'done': 0, 'total': 0, 'err': ''}
_lock = threading.Lock()


def info(tmdb):
    r = lib.q1('SELECT * FROM person_info WHERE tmdb=?', (tmdb,)) if tmdb else None
    return dict(r) if r else None


def infos():
    return {r['tmdb']: dict(r) for r in lib.q('SELECT * FROM person_info')}


def fetch(tmdb, lang):
    """Ask TMDB about one person (the biography in English when there is none in this language)."""
    d = meta._get('person/%d' % tmdb, lang)
    bio, bl = (d.get('biography') or '').strip(), lang
    if not bio and lang != 'en':
        try:
            bio, bl = (meta._get('person/%d' % tmdb, 'en').get('biography') or '').strip(), 'en'
        except meta.TmdbError:
            pass
    photo = d.get('profile_path') or ''
    if photo and not meta.fetch_art('profile', photo):
        photo = ''
    with lib._db_lock:
        lib.ex('INSERT OR REPLACE INTO person_info(tmdb, photo, bio, lang, born, died, place, fetched) VALUES(?,?,?,?,?,?,?,?)',
               (tmdb, photo, bio, bl, d.get('birthday') or '', d.get('deathday') or '', d.get('place_of_birth') or '', time.time()))
    return info(tmdb)


def ensure(tmdb, lang):
    """The person's data, fetched now when there is none yet (a person page opened before the background got there)."""
    i = info(tmdb)
    if i or not tmdb or not meta.key():
        return i
    try:
        return fetch(tmdb, lang)
    except meta.TmdbError:
        return None


def missing():
    """TMDB ids of people in the credits without data yet, the most frequent first."""
    have = {r['tmdb'] for r in lib.q('SELECT tmdb FROM person_info')}
    rows = lib.q('SELECT p.tmdb, count(*) n FROM credits c JOIN people p ON p.id=c.pid WHERE p.tmdb>0 GROUP BY p.tmdb ORDER BY n DESC')
    return [r['tmdb'] for r in rows if r['tmdb'] not in have]


WORKERS = 4                  # TMDB allows dozens of requests a second; four at a time is plenty


def _fill(lang):
    todo = missing()
    FILL.update(total=len(todo), done=0, err='')
    q = list(reversed(todo))       # popped from the end: the most frequent people first

    def work():
        while not FILL['err']:
            with _lock:
                if not q:
                    return
                t = q.pop()
            try:
                fetch(t, lang)
            except meta.TmdbError as e:
                if 'no key' in str(e) or '401' in str(e):
                    FILL['err'] = str(e)
                    return
                with lib._db_lock:       # gone from TMDB: remember, so it is not asked again and again
                    lib.ex('INSERT OR IGNORE INTO person_info(tmdb, fetched) VALUES(?,?)', (t, time.time()))
            except Exception as e:
                print('person', t, e, flush=True)
            with _lock:
                FILL['done'] += 1
    ws = [threading.Thread(target=work, daemon=True) for _ in range(WORKERS)]
    for w in ws:
        w.start()
    for w in ws:
        w.join()
    FILL['running'] = False


def fill_start(lang):
    """Fetch everyone still missing, in the background (nothing when there is no TMDB key or nobody is missing)."""
    with _lock:
        if FILL['running'] or not meta.key() or not missing():
            return
        FILL.update(running=True, done=0, total=0, err='')
    threading.Thread(target=_fill, args=(lang,), daemon=True).start()


def used_photos():
    return {r['photo'] for r in lib.q("SELECT photo FROM person_info WHERE photo!=''")}
