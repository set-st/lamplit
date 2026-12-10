"""What the files lack, from free services without keys:
- albums without a cover, a year or a genre: MusicBrainz release group (title + artist, aliases count), its year and
  genres, the cover from the Cover Art Archive;
- artist photos and the covers still missing: Deezer (api.deezer.com), checked by the name;
- artist biographies: MusicBrainz -> Wikidata -> Wikipedia summary in the interface language (else English);
- lyrics: an .lrc file next to the track, else LRCLIB (lrclib.net, synced when it has them).
A background thread works through what is missing, slowly; what was not found is asked again after RETRY, what failed
on the way (no network, a timeout, the service's own error) at the next round. The helpers answer None for those."""
import http.client, json, os, re, threading, time, urllib.error, urllib.parse, urllib.request
import lib

UA = 'home-music-library/1.0 (self-hosted)'
RETRY = 7 * 86400
_mb_last = [0.0]
_mb_lock = threading.Lock()


def get(url, timeout=15, mb=False):
    if mb:                                   # MusicBrainz: at most one request per second
        with _mb_lock:
            w = _mb_last[0] + 1.1 - time.time()
            if w > 0:
                time.sleep(w)
            _mb_last[0] = time.time()
    r = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
    with urllib.request.urlopen(r, timeout=timeout) as x:
        return x.read()


def jget(url, **kw):
    return json.loads(get(url, **kw).decode('utf-8'))


def transient(e):
    """A failure worth asking again soon: no answer, a timeout, a broken connection, the service busy or failing
    (429, 5xx). A real answer (404 and other 4xx, a bad document) is not."""
    if isinstance(e, urllib.error.HTTPError):
        return e.code == 429 or e.code >= 500
    return isinstance(e, (OSError, http.client.HTTPException))


def failed(e, none=False):
    """What a helper answers for the exception e: None (the network failed: try again soon), else none."""
    return None if transient(e) else none


def picture(url, dest):
    """A picture fetched into dest: True, False (none there), None (the network failed)."""
    try:
        return lib.save_image(get(url, timeout=30), dest)
    except Exception as e:
        return failed(e, False)


def same(a, b):
    return lib.artist_key(a) == lib.artist_key(b)


# ---------------------------------------------------------------- Deezer
def artist_photo(ar):
    """True: the photo was saved, False: there is none, None: the network failed."""
    try:
        d = jget('https://api.deezer.com/search/artist?limit=5&q=' + urllib.parse.quote(ar['name']))
    except Exception as e:
        return failed(e, False)
    for x in d.get('data') or []:
        if same(x.get('name', ''), ar['name']) and x.get('picture_xl') and '/artist//' not in x['picture_xl']:
            return picture(x['picture_xl'], lib.art_path('ar', ar['id']))
    return False


def album_cover(al):
    qs = 'artist:"%s" album:"%s"' % (al['artist'], re.sub(r'\s*[\[(].*$', '', al['title']))
    try:
        d = jget('https://api.deezer.com/search/album?limit=5&q=' + urllib.parse.quote(qs))
    except Exception as e:
        return failed(e, False)
    for x in d.get('data') or []:
        if same((x.get('artist') or {}).get('name', ''), al['artist']) and x.get('cover_xl'):
            return picture(x['cover_xl'], lib.art_path('al', al['id']))
    return False


# ---------------------------------------------------------------- MusicBrainz releases + Cover Art Archive
def _bare(t):
    """An album title without edition notes in brackets, for comparing."""
    t = re.sub(r'\s*[\[(][^\])]*[\])]', '', t or '')
    return re.sub(r'[^\w]+', '', lib.norm(t))


def find_release_group(al):
    """The MusicBrainz release group of an album: searched by title and artist, accepted only when the title (without
    edition notes) and an artist name or alias match. None: the service did not answer; '' : not found."""
    title = re.sub(r'\s*[\[(][^\])]*[\])]\s*$', '', al['title']).strip() or al['title']
    q = 'releasegroup:"%s" AND artist:"%s"' % (title.replace('"', ''), al['artist'].replace('"', ''))
    try:
        d = jget('https://musicbrainz.org/ws/2/release-group/?fmt=json&limit=10&query=' + urllib.parse.quote(q), mb=True)
    except Exception as e:
        return failed(e, '')
    want = _bare(al['title'])
    for g in d.get('release-groups') or []:
        if int(g.get('score', 0)) < 80 or _bare(g.get('title')) != want:
            continue
        names = []
        for c in g.get('artist-credit') or []:
            a = c.get('artist') or {}
            names += [c.get('name', ''), a.get('name', '')] + [x.get('name', '') for x in a.get('aliases') or []]
        if any(same(n, al['artist']) for n in names if n):
            return g
    return ''


def release_genres(rgid):
    """The release group's genres (MusicBrainz votes), most voted first, as "A / B"; None: the network failed."""
    try:
        d = jget('https://musicbrainz.org/ws/2/release-group/%s?fmt=json&inc=genres' % rgid, mb=True)
    except Exception as e:
        return failed(e, '')
    gs = sorted(d.get('genres') or [], key=lambda g: -int(g.get('count', 0)))
    return ' / '.join(g['name'].title() for g in gs[:2])


def caa_cover(rgid, al_id):
    """The front cover of a release group from the Cover Art Archive (the 500 px thumbnail); None: the network failed."""
    return picture('https://coverartarchive.org/release-group/%s/front-500' % rgid, lib.art_path('al', al_id))


def album_mb(al):
    """Look the album up in MusicBrainz once: its id, the year and genre when the tags lack them, the cover when the
    files and the folder have none (Cover Art Archive). True when done, None when the network failed on the way (what
    was found is kept, the album is asked again at the next round)."""
    g = find_release_group(al)
    if g is None:
        return None                           # try again later
    upd, done = {}, True
    if g:
        upd['mbid'] = g['id']
        y = (g.get('first-release-date') or '')[:4]
        if y.isdigit():
            upd['mb_year'] = int(y)
        if not al['genre']:
            gs = release_genres(g['id'])
            done = gs is not None
            if gs:
                upd['mb_genre'] = gs
        if not al['cover']:
            c = caa_cover(g['id'], al['id'])
            done = done and c is not None
            if c:
                upd.update(cover=1, cover_src='caa')
    if done:
        upd['mb_try'] = time.time()
    if upd:
        lib.ex('UPDATE albums SET %s WHERE id=?' % ', '.join(k + '=?' for k in upd), list(upd.values()) + [al['id']])
    return True if done else None


# ---------------------------------------------------------------- biographies
def find_qid(ar):
    """MusicBrainz id and Wikidata id of an artist (by an exact name match); '' : none; (None, None): the network failed."""
    try:
        d = jget('https://musicbrainz.org/ws/2/artist/?fmt=json&limit=5&query=' +
                 urllib.parse.quote('artist:"%s"' % ar['name']), mb=True)
    except Exception as e:
        return (None, None) if transient(e) else ('', '')
    for a in d.get('artists') or []:
        names = [a.get('name', '')] + [x.get('name', '') for x in a.get('aliases') or []]
        if any(same(n, ar['name']) for n in names) and int(a.get('score', 0)) >= 90:
            try:
                rel = jget('https://musicbrainz.org/ws/2/artist/%s?fmt=json&inc=url-rels' % a['id'], mb=True)
            except Exception as e:
                return (None, None) if transient(e) else (a['id'], '')
            for r in rel.get('relations') or []:
                u = (r.get('url') or {}).get('resource', '')
                m = re.search(r'wikidata\.org/wiki/(Q\d+)', u)
                if m:
                    return a['id'], m.group(1)
            return a['id'], ''
    return '', ''


def bio(artist_id, lang):
    """(text, url) of the artist's Wikipedia summary in lang (else English); fetched once, then from the database."""
    r = lib.q1('SELECT text, url FROM bios WHERE artist_id=? AND lang=?', (artist_id, lang))
    if r is not None:
        return r['text'], r['url']
    ar = lib.q1('SELECT * FROM artists WHERE id=?', (artist_id,))
    if not ar or not ar['qid']:
        return '', ''
    text, url = '', ''
    try:
        d = jget('https://www.wikidata.org/wiki/Special:EntityData/%s.json' % ar['qid'])
        links = d['entities'][ar['qid']].get('sitelinks') or {}
        for lg in (lang, 'en'):
            sl = links.get(lg + 'wiki')
            if sl:
                s = jget('https://%s.wikipedia.org/api/rest_v1/page/summary/%s' % (lg, urllib.parse.quote(sl['title'].replace(' ', '_'))))
                text = s.get('extract') or ''
                url = ((s.get('content_urls') or {}).get('desktop') or {}).get('page', '')
                if text:
                    break
    except Exception:
        return '', ''
    lib.ex('INSERT OR REPLACE INTO bios(artist_id, lang, text, url) VALUES (?,?,?,?)', (artist_id, lang, text, url))
    return text, url


# ---------------------------------------------------------------- lyrics
def lyrics(tid):
    """{'synced': '[mm:ss.xx] line…' or '', 'plain': '…'} of a track: .lrc next to it, LRCLIB, else empty."""
    r = lib.q1('SELECT synced, plain, tried FROM lyrics WHERE track_id=?', (tid,))
    if r is not None and (r['synced'] or r['plain'] or time.time() - (r['tried'] or 0) < RETRY):
        return {'synced': r['synced'] or '', 'plain': r['plain'] or ''}
    t = lib.q1('SELECT * FROM tracks WHERE id=?', (tid,))
    if not t:
        return {'synced': '', 'plain': ''}
    synced, plain, src = '', '', ''
    base = os.path.splitext(lib.path_of(t['path']))[0]
    for ext in ('.lrc', '.LRC', '.txt'):
        try:
            with open(base + ext, 'rb') as f:
                raw = f.read().decode('utf-8', 'replace')
            if re.search(r'^\[\d+:\d', raw, re.M):
                synced = raw
            else:
                plain = raw
            src = 'file'
            break
        except OSError:
            pass
    if not src:
        try:
            qs = urllib.parse.urlencode({'artist_name': t['artist'], 'track_name': t['title'], 'album_name': t['album'],
                                         'duration': int(t['dur'] or 0)})
            d = jget('https://lrclib.net/api/get?' + qs, timeout=10)
            synced, plain, src = d.get('syncedLyrics') or '', d.get('plainLyrics') or '', 'lrclib'
        except urllib.error.HTTPError as e:
            if e.code != 404:
                return {'synced': '', 'plain': ''}
            try:          # not by the exact album and length: a search by artist and title
                qs = urllib.parse.urlencode({'artist_name': t['artist'], 'track_name': t['title']})
                for d in jget('https://lrclib.net/api/search?' + qs, timeout=10)[:5]:
                    if same(d.get('artistName', ''), t['artist']) and abs((d.get('duration') or 0) - (t['dur'] or 0)) < 4:
                        synced, plain, src = d.get('syncedLyrics') or '', d.get('plainLyrics') or '', 'lrclib'
                        break
            except Exception:
                pass
        except Exception:
            return {'synced': '', 'plain': ''}
    lib.ex('INSERT OR REPLACE INTO lyrics(track_id, synced, plain, src, tried) VALUES (?,?,?,?,?)',
           (tid, synced, plain, src, time.time()))
    return {'synced': synced, 'plain': plain}


def stamp_cover(aid, got):
    lib.ex('UPDATE albums SET cover=?, cover_src=?, cover_try=? WHERE id=?',
           (1 if got else 0, 'deezer' if got else 'none', time.time(), aid))


def stamp_photo(arid, got):
    lib.ex('UPDATE artists SET pic=?, pic_try=? WHERE id=?', (1 if got else 0, time.time(), arid))


# ---------------------------------------------------------------- on request (the button on an album / artist page)
def album_now(aid):
    """Looks for what the album lacks right now (MusicBrainz + Cover Art Archive, then Deezer for the cover), whatever
    the earlier attempts were. What was found: a list of 'cover' / 'year' / 'genre'; None: the services did not answer."""
    before = lib.q1('SELECT id, title, artist, genre, cover, year FROM albums WHERE id=?', (aid,))
    if not before:
        return []
    ok = album_mb(before)
    lib.fill_from_mb()
    al = lib.q1('SELECT id, title, artist, genre, cover, year FROM albums WHERE id=?', (aid,))
    if not al['cover'] and al['artist']:
        got = album_cover(al)
        if got is not None:
            stamp_cover(aid, got)
        ok = ok or got
        al = lib.q1('SELECT id, title, artist, genre, cover, year FROM albums WHERE id=?', (aid,))
    found = [k for k in ('cover', 'year', 'genre') if al[k] and not before[k]]
    return found if (found or ok) else None


def artist_now(arid):
    """The same for an artist: the photo (Deezer), the MusicBrainz / Wikidata link (for the biography)."""
    ar = lib.q1('SELECT * FROM artists WHERE id=?', (arid,))
    if not ar:
        return []
    found, answered = [], False
    if not ar['pic']:
        ok = artist_photo(ar)
        if ok is not None:
            stamp_photo(arid, ok)
            answered = True
        if ok:
            found.append('photo')
    if not ar['qid']:
        mbid, qid = find_qid(ar)
        if mbid is not None:
            answered = True
            lib.ex('UPDATE artists SET mbid=?, qid=?, meta_try=? WHERE id=?', (mbid or '', qid or '', time.time(), arid))
            if qid:
                found.append('bio')
    lib.ex("DELETE FROM bios WHERE artist_id=? AND text=''", (arid,))      # fetched again when the page is shown
    return found if (found or answered) else None


# ---------------------------------------------------------------- the background worker
STATE = {'busy': False}
_wake = threading.Event()


def wake():
    _wake.set()


def worker():
    while True:
        STATE['busy'] = True
        try:
            work()
        except Exception:
            import traceback
            traceback.print_exc()
        STATE['busy'] = False
        _wake.wait(3600)
        _wake.clear()


class Offline(Exception):
    """Several network failures in a row: the round stops, the next one (the next wake) goes on."""


class Breaker:
    """Counts the network failures in a row (a helper's None)."""
    LIMIT = 5

    def __init__(self):
        self.fails = 0

    def note(self, result):
        self.fails = self.fails + 1 if result is None else 0
        if self.fails >= self.LIMIT:
            raise Offline()
        return result


def work():
    try:
        _work(Breaker())
    except Offline:
        print('music: meta: %d network failures in a row, the rest waits for the next round' % Breaker.LIMIT, flush=True)


def _work(br):
    old = time.time() - RETRY
    # MusicBrainz first for albums lacking a cover, a year or a genre (Deezer stays the fallback for covers)
    for al in lib.q("SELECT id, title, artist, genre, cover FROM albums WHERE (cover=0 OR year=0 OR genre='') AND mb_try<? "
                    "AND artist!='' AND artist!='Various Artists' ORDER BY cover, year", (old,)):
        br.note(album_mb(al))
    lib.fill_from_mb()
    for al in lib.q('SELECT id, title, artist FROM albums WHERE cover=0 AND cover_try<? AND artist!=\'\' '
                    'AND artist!=\'Various Artists\'', (old,)):
        ok = br.note(album_cover(al))
        if ok is not None:            # None: the service did not answer: another time
            stamp_cover(al['id'], ok)
        time.sleep(0.3)
    for ar in lib.q('SELECT id, name FROM artists WHERE pic=0 AND pic_try<? AND name!=\'Various Artists\'', (old,)):
        ok = br.note(artist_photo(ar))
        if ok is not None:
            stamp_photo(ar['id'], ok)
        time.sleep(0.3)
    for ar in lib.q("SELECT id, name FROM artists WHERE qid='' AND meta_try<? AND name!='Various Artists' "
                    "ORDER BY n_tracks DESC", (old,)):
        mbid, qid = find_qid(ar)
        if br.note(mbid) is None:
            continue
        lib.ex('UPDATE artists SET mbid=?, qid=?, meta_try=? WHERE id=?', (mbid or '', qid or '', time.time(), ar['id']))
