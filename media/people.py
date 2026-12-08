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


# ---------------------------------------------------------------- biographies in the interface language
lib._db.execute('CREATE TABLE IF NOT EXISTS person_tr(tmdb INTEGER, lang TEXT, bio TEXT, PRIMARY KEY(tmdb, lang))')


def _chunks(text, size=1500):
    """Pieces of at most `size` characters, cut after a sentence or a line where possible."""
    import re
    out, cur = [], ''
    for part in re.split(r'(?<=[.!?\n])\s+', text):
        if cur and len(cur) + len(part) + 1 > size:
            out.append(cur)
            cur = ''
        while len(part) > size:
            out.append(part[:size])
            part = part[size:]
        cur = (cur + ' ' + part) if cur else part
    return out + ([cur] if cur else [])


DEEPL_LANG = {'uk': 'UK', 'ru': 'RU', 'en': 'EN-US'}


def _deepl(text, lang):
    """DeepL API (the key from Settings; a Free key ends with ":fx" and has its own address). Raises on failure."""
    import json, urllib.parse, urllib.request
    key = (lib.CFG.get('deepl_key') or '').strip()
    host = 'api-free.deepl.com' if key.endswith(':fx') else 'api.deepl.com'
    body = urllib.parse.urlencode([('text', t) for t in _chunks(text, 4000)] + [('target_lang', DEEPL_LANG.get(lang, 'EN-US'))]).encode()
    req = urllib.request.Request('https://%s/v2/translate' % host, data=body,
                                 headers={'Authorization': 'DeepL-Auth-Key ' + key, 'Content-Type': 'application/x-www-form-urlencoded',
                                          'User-Agent': 'media-library'})
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.loads(r.read().decode('utf-8'))
    return ' '.join(x['text'].strip() for x in d.get('translations') or []).strip()


def deepl_check(key):
    """'' when the key works, else what is wrong (and how much of the month's limit is used, when it works)."""
    import json, urllib.request
    host = 'api-free.deepl.com' if key.endswith(':fx') else 'api.deepl.com'
    try:
        req = urllib.request.Request('https://%s/v2/usage' % host, headers={'Authorization': 'DeepL-Auth-Key ' + key, 'User-Agent': 'media-library'})
        with urllib.request.urlopen(req, timeout=12) as r:
            d = json.loads(r.read().decode('utf-8'))
        return None, (d.get('character_count') or 0, d.get('character_limit') or 0)
    except Exception as e:
        return str(e), None


def _google(text, lang):
    """Google Translate's free endpoints (the ones its browser widgets use; no key): the Chrome dictionary one, the
    "gtx" one when that fails. Raises when both fail."""
    import json, urllib.parse, urllib.request
    def get(u):
        with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=12) as r:
            return json.loads(r.read().decode('utf-8'))
    out = []
    for piece in _chunks(text):
        q = urllib.parse.quote(piece)
        try:
            d = get('https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=auto&tl=%s&q=%s' % (lang, q))
            t = d[0][0] if isinstance(d[0], list) else d[0]
        except Exception:
            d = get('https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=%s&dt=t&q=%s' % (lang, q))
            t = ''.join(seg[0] for seg in d[0] if seg and seg[0])
        out.append(t.strip())
    return ' '.join(out).strip()


def bio_tr(tmdb, lang):
    """A translation made before (kept), or None."""
    r = lib.q1('SELECT bio FROM person_tr WHERE tmdb=? AND lang=?', (tmdb, lang))
    return r['bio'] if r else None


def translate(tmdb, lang):
    """Translate the biography into this language now (on request) and keep it; None when it failed."""
    i = info(tmdb) or {}
    if not i.get('bio'):
        return None
    tr = None
    if (lib.CFG.get('deepl_key') or '').strip():     # DeepL first when there is a key, Google when it fails (limit used up)
        try:
            tr = _deepl(i['bio'], lang)
        except Exception as e:
            print('deepl', tmdb, e, flush=True)
    if not tr:
        try:
            tr = _google(i['bio'], lang)
        except Exception as e:
            print('translate', tmdb, e, flush=True)
            return None
    if not tr:
        return None
    with lib._db_lock:
        lib.ex('INSERT OR REPLACE INTO person_tr(tmdb, lang, bio) VALUES(?,?,?)', (tmdb, lang, tr))
    return tr


# ---------------------------------------------------------------- character names in the interface language
lib._db.execute('CREATE TABLE IF NOT EXISTS role_tr(src TEXT, lang TEXT, tr TEXT, PRIMARY KEY(src, lang))')
_rlock = threading.Lock()


def _translate_many(texts, lang, context='Character names from the cast list of a movie or TV series.', lines=True):
    """[translations] of short texts in one go: DeepL takes them as separate texts (with a hint what they are);
    Google gets them one per line and they are split back (lines=False: one request per text, for longer texts).
    None when it failed."""
    import json, urllib.parse, urllib.request
    key = (lib.CFG.get('deepl_key') or '').strip()
    if key:
        try:
            host = 'api-free.deepl.com' if key.endswith(':fx') else 'api.deepl.com'
            body = urllib.parse.urlencode([('text', t) for t in texts] + [('target_lang', DEEPL_LANG.get(lang, 'EN-US')),
                                          ('context', context)]).encode()
            req = urllib.request.Request('https://%s/v2/translate' % host, data=body,
                                         headers={'Authorization': 'DeepL-Auth-Key ' + key, 'User-Agent': 'media-library',
                                                  'Content-Type': 'application/x-www-form-urlencoded'})
            with urllib.request.urlopen(req, timeout=20) as r:
                out = [x['text'].strip() for x in json.loads(r.read().decode('utf-8')).get('translations') or []]
            if len(out) == len(texts):
                return out
        except Exception as e:
            print('deepl roles', e, flush=True)
    try:
        if not lines:
            return [_google(t, lang) for t in texts]
        out = _google('\n'.join(texts), lang).split('\n')
        out = [x.strip() for x in out]
        return out if len(out) == len(texts) else None
    except Exception as e:
        print('google roles', e, flush=True)
        return None


def roles_in(texts, lang):
    """{character name: the same in this language}: kept translations, the missing ones translated now in batches of
    50 and kept (once per name and language). Untranslatable ones map to themselves."""
    texts = [t for t in dict.fromkeys(texts) if t and t.strip()]
    if lang == 'en' or not texts:
        return {t: t for t in texts}
    have = {}
    for k in range(0, len(texts), 400):
        part = texts[k:k + 400]
        for r in lib.q('SELECT src, tr FROM role_tr WHERE lang=? AND src IN (%s)' % ','.join('?' * len(part)), [lang] + part):
            have[r['src']] = r['tr']
    todo = [t for t in texts if t not in have]
    if todo and (meta.key() or lib.CFG.get('deepl_key')):
        with _rlock:
            for k in range(0, len(todo), 50):
                part = todo[k:k + 50]
                tr = _translate_many(part, lang)
                if not tr:
                    break
                with lib._db_lock:
                    for a, b in zip(part, tr):
                        lib.ex('INSERT OR REPLACE INTO role_tr(src, lang, tr) VALUES(?,?,?)', (a, lang, b or a))
                        have[a] = b or a
    return {t: have.get(t, t) for t in texts}


def set_role(src, lang, tr):
    """A character name's translation corrected by hand."""
    with lib._db_lock:
        lib.ex('INSERT OR REPLACE INTO role_tr(src, lang, tr) VALUES(?,?,?)', (src, lang, tr))


def set_bio(tmdb, lang, bio):
    """A biography's translation corrected by hand; empty forgets it (the original shows, with "Translate")."""
    with lib._db_lock:
        if bio:
            lib.ex('INSERT OR REPLACE INTO person_tr(tmdb, lang, bio) VALUES(?,?,?)', (tmdb, lang, bio))
        else:
            lib.ex('DELETE FROM person_tr WHERE tmdb=? AND lang=?', (tmdb, lang))
