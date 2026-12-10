"""Episode titles and plot summaries of TV series in the interface language. TMDB gives them per season; what it has
only in English (a placeholder title like "Серія 21", an empty summary) is translated once (DeepL, else Google, in one
request per season) and kept, so the next visit costs nothing. Kept translations can be corrected by hand."""
import threading, time
import lib, meta, people

lib._db.executescript('''
CREATE TABLE IF NOT EXISTS ep_text(tmdb INTEGER, season INTEGER, episode INTEGER, lang TEXT, name TEXT DEFAULT '',
  overview TEXT DEFAULT '', name_src TEXT DEFAULT '', ov_src TEXT DEFAULT '', name_en TEXT DEFAULT '', ov_en TEXT DEFAULT '',
  PRIMARY KEY(tmdb, season, episode, lang));
CREATE TABLE IF NOT EXISTS ep_season(tmdb INTEGER, season INTEGER, lang TEXT, checked REAL, ok INTEGER DEFAULT 1,
  PRIMARY KEY(tmdb, season, lang));
''')
# name_src / ov_src: 'tmdb' (TMDB has it in this language), 'tr' (translated here), 'en' (English: translating failed,
# tried again later), 'edit' (corrected by hand: never replaced); name_en / ov_en: the English original, for the editor

_lock = threading.Lock()
_busy = set()
CACHE = {}          # (tmdb, season, episode, lang) -> {name, overview, ...}
RETRY = 6 * 3600    # a season whose translation failed is tried again after this
for _r in lib.q('SELECT * FROM ep_text'):
    CACHE[(_r['tmdb'], _r['season'], _r['episode'], _r['lang'])] = dict(_r)


def get(m, lang):
    """The kept texts of the episode a description (meta row) is about, or None."""
    if m and m['kind'] == 'tv' and m['tmdb'] and m['episode']:
        return CACHE.get((m['tmdb'], m['season'], m['episode'], lang))
    return None


def _due(tmdb, season_no, lang):
    """Whether this season still has to be fetched: never done, or its translation failed more than RETRY ago."""
    r = lib.q1('SELECT checked, ok FROM ep_season WHERE tmdb=? AND season=? AND lang=?', (tmdb, season_no, lang))
    return not r or (not r['ok'] and r['checked'] < time.time() - RETRY)


def _fetch(tmdb, season_no, lg):
    """{episode number: (title, summary)} of a season from TMDB in this language, or None."""
    try:
        d = meta._get('tv/%d/season/%d' % (tmdb, season_no), lg)
    except meta.TmdbError:
        return None
    return {e['episode_number']: ((e.get('name') or '').strip(), (e.get('overview') or '').strip()) for e in d.get('episodes') or []}


def _rows(tmdb, season_no, lang, here, en):
    """The season's rows from what TMDB has here and in English, and what is left to translate:
    (rows {episode: row}, todo [(episode, 'name'/'overview', 'name'/'ov', English text)])."""
    rows, todo = {}, []
    for n in sorted(set(here) | set(en)):
        nm, ov = here.get(n, ('', ''))
        nm = '' if meta._GENERIC.match(nm) else nm
        ne, oe = en.get(n, ('', ''))
        ne = '' if meta._GENERIC.match(ne) else ne
        old = CACHE.get((tmdb, season_no, n, lang)) or {}
        r = {'tmdb': tmdb, 'season': season_no, 'episode': n, 'lang': lang, 'name_en': ne, 'ov_en': oe,
             'name': nm, 'name_src': 'tmdb' if nm else '', 'overview': ov, 'ov_src': 'tmdb' if ov else ''}
        for f in ('name', 'ov'):
            full = 'name' if f == 'name' else 'overview'
            if old.get(f + '_src') == 'edit':                       # corrected by hand: stays
                r[full], r[f + '_src'] = old[full], 'edit'
            elif not r[full] and (ne if f == 'name' else oe):
                todo.append((n, full, f, ne if f == 'name' else oe))
        rows[n] = r
    return rows, todo


def _translate(rows, todo, lang):
    """Fill in the missing texts (translated, else the English ones); whether every translation worked."""
    ok = True
    if todo and lang != 'en':
        names = [x for x in todo if x[1] == 'name']
        ovs = [x for x in todo if x[1] == 'overview']
        for part, ctx, lines in ((names, 'Episode titles of the TV series.', True), (ovs, 'Plot summaries of TV series episodes.', False)):
            for i in range(0, len(part), 50):
                chunk = part[i:i + 50]
                tr = people._translate_many([x[3].replace('\n', ' ') for x in chunk], lang, ctx, lines)
                for (n, full, f, src), t in zip(chunk, tr or [None] * len(chunk)):
                    rows[n][full], rows[n][f + '_src'] = (t, 'tr') if t else (src, 'en')
                    ok = ok and bool(t)
    else:
        for n, full, f, src in todo:
            rows[n][full], rows[n][f + '_src'] = src, ('tmdb' if lang == 'en' else 'en')
    return ok


def _store(tmdb, season_no, lang, rows, ok):
    with lib._db_lock:
        for r in rows.values():
            lib.ex('INSERT OR REPLACE INTO ep_text(tmdb, season, episode, lang, name, overview, name_src, ov_src, name_en, ov_en) '
                   'VALUES(?,?,?,?,?,?,?,?,?,?)', (r['tmdb'], r['season'], r['episode'], r['lang'], r['name'], r['overview'],
                                                   r['name_src'], r['ov_src'], r['name_en'], r['ov_en']))
            CACHE[(tmdb, season_no, r['episode'], lang)] = r
        # translated or nothing to translate: done for good; failed: tried again after RETRY
        lib.ex('INSERT OR REPLACE INTO ep_season(tmdb, season, lang, checked, ok) VALUES(?,?,?,?,?)',
               (tmdb, season_no, lang, time.time(), 1 if ok else 0))


def season(tmdb, season_no, lang):
    """Fetch (once) and translate the texts of a season in this language; returns how many episodes it has."""
    if not tmdb or not meta.key():
        return 0
    k = (tmdb, season_no, lang)
    with _lock:
        if k in _busy:
            return 0
        _busy.add(k)
    try:
        if not _due(tmdb, season_no, lang):
            return -1
        here = _fetch(tmdb, season_no, lang)
        if here is None:
            return 0
        en = _fetch(tmdb, season_no, 'en') if lang != 'en' else here
        rows, todo = _rows(tmdb, season_no, lang, here, en or {})
        _store(tmdb, season_no, lang, rows, _translate(rows, todo, lang))
        return len(rows)
    finally:
        with _lock:
            _busy.discard(k)


def ensure(m, lang):
    """The texts of this episode's season, fetched now if they are not kept yet (a watch page waits for it)."""
    if m and m['kind'] == 'tv' and m['tmdb'] and m['season'] and _due(m['tmdb'], m['season'], lang):
        season(m['tmdb'], m['season'], lang)
    return get(m, lang)


def _seasons(todo, lang):
    for t, n in todo:
        season(t, n, lang)


def want(ms, lang):
    """In the background: the seasons of these descriptions (a folder page shows their episodes) still to fetch."""
    todo = sorted({(m['tmdb'], m['season']) for m in ms if m and m['kind'] == 'tv' and m['tmdb'] and m['season']})
    todo = [x for x in todo if _due(x[0], x[1], lang)]
    if todo:
        lib.bg(_seasons, todo, lang)


def set_text(tmdb, season_no, episode, lang, name, overview):
    """A correction by hand; an empty field goes back to the automatic text (fetched again)."""
    k = (tmdb, season_no, episode, lang)
    r = dict(CACHE.get(k) or {'tmdb': tmdb, 'season': season_no, 'episode': episode, 'lang': lang, 'name_en': '', 'ov_en': '',
                               'name': '', 'overview': '', 'name_src': '', 'ov_src': ''})
    again = False
    for full, f, v in (('name', 'name', name.strip()), ('overview', 'ov', overview.strip())):
        if v:
            if v != r[full]:
                r[full], r[f + '_src'] = v, 'edit'
        elif r[f + '_src'] == 'edit' or not r[full]:
            r[full], r[f + '_src'] = '', ''
            again = True
    with lib._db_lock:
        lib.ex('INSERT OR REPLACE INTO ep_text(tmdb, season, episode, lang, name, overview, name_src, ov_src, name_en, ov_en) '
               'VALUES(?,?,?,?,?,?,?,?,?,?)', (tmdb, season_no, episode, lang, r['name'], r['overview'], r['name_src'], r['ov_src'],
                                               r['name_en'], r['ov_en']))
        CACHE[k] = r
        if again:
            lib.ex('DELETE FROM ep_season WHERE tmdb=? AND season=? AND lang=?', (tmdb, season_no, lang))
