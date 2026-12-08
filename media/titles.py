"""Titles of movies and series in the interface language. A description keeps the title in the language it was taken
in; when that is another language, or TMDB had no translation then (the title is the original one: "Blackadder"),
the title shown is looked up once per language and kept: TMDB's title in this language, else the title in the
neighbouring language (Russian for Ukrainian and back) translated by machine. Nothing found: the stored title stays."""
import threading, time
import lib, meta, people

lib._db.execute('CREATE TABLE IF NOT EXISTS title_tr(kind TEXT, tmdb INTEGER, lang TEXT, name TEXT DEFAULT \'\', src TEXT DEFAULT \'\', '
                'checked REAL, PRIMARY KEY(kind, tmdb, lang))')
# src: 'tmdb' (TMDB's title in this language), 'tr' (machine-translated from the neighbouring language), '' (nothing
# found: the stored title is shown)

CACHE = {(r['kind'], r['tmdb'], r['lang']): dict(r) for r in lib.q('SELECT * FROM title_tr')}
NEAR = {'uk': 'ru', 'ru': 'uk'}
_running = set()


def wanted(m, lang):
    """Whether the stored title may not be in this language: taken in another one, or left untranslated by TMDB."""
    if not m or not m['tmdb'] or m['kind'] not in ('movie', 'tv'):
        return False
    t = (m['show'] or m['title']) if m['kind'] == 'tv' else m['title']
    return (m['lang'] and m['lang'] != lang) or (bool(m['otitle']) and t == m['otitle'])


def get(m, lang):
    """The title of this description in this language when a better one is kept, else None."""
    if not wanted(m, lang):
        return None
    r = CACHE.get((m['kind'], m['tmdb'], lang))
    return r['name'] if r and r['name'] else None


def lookup(kind, tmdb, lang):
    """Find the title in this language now and keep it."""
    k = 'name' if kind == 'tv' else 'title'
    name, src = '', ''
    try:
        d = meta._get('%s/%d' % (kind, tmdb), lang)
        loc, orig = (d.get(k) or '').strip(), (d.get('original_' + k) or '').strip()
        if loc and (d.get('original_language') == lang or loc != orig):
            name, src = loc, 'tmdb'           # TMDB's own title in this language (or the original is in it)
        elif NEAR.get(lang):
            tr = meta._get('%s/%d/translations' % (kind, tmdb), 'en').get('translations') or []
            near = next(((t.get('data') or {}).get(k, '').strip() for t in tr if t['iso_639_1'] == NEAR[lang]
                         and (t.get('data') or {}).get(k, '').strip()), '')
            if near:
                out = people._translate_many([near], lang, 'The title of a movie or TV series.')
                if out and out[0]:
                    name, src = out[0], 'tr'
    except meta.TmdbError:
        return None
    except Exception as e:
        print('title', kind, tmdb, lang, e, flush=True)
        return None
    with lib._db_lock:
        lib.ex('INSERT OR REPLACE INTO title_tr(kind, tmdb, lang, name, src, checked) VALUES(?,?,?,?,?,?)',
               (kind, tmdb, lang, name, src, time.time()))
    CACHE[(kind, tmdb, lang)] = {'kind': kind, 'tmdb': tmdb, 'lang': lang, 'name': name, 'src': src}
    return name


def want_all(lang):
    """In the background: look up the titles of the library that may need it and are not looked up yet."""
    if lang in _running or not meta.key():
        return
    todo = sorted({(m['kind'], m['tmdb']) for m in list(meta.CACHE.values()) if wanted(m, lang)} -
                  {(k[0], k[1]) for k in CACHE if k[2] == lang})
    if not todo:
        return
    _running.add(lang)

    def run():
        try:
            for kind, tmdb in todo:
                lookup(kind, tmdb, lang)
            meta._ver[0] += 1
        finally:
            _running.discard(lang)
    threading.Thread(target=run, daemon=True).start()
