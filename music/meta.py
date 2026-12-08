"""What the files lack, from free services without keys:
- artist photos and missing album covers: Deezer (api.deezer.com), checked by the name;
- artist biographies: MusicBrainz -> Wikidata -> Wikipedia summary in the interface language (else English);
- lyrics: an .lrc file next to the track, else LRCLIB (lrclib.net, synced when it has them).
A background thread works through what is missing, slowly; failures are retried after a while."""
import json, os, re, threading, time, urllib.parse, urllib.request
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


def same(a, b):
    return lib.artist_key(a) == lib.artist_key(b)


# ---------------------------------------------------------------- Deezer
def artist_photo(ar):
    try:
        d = jget('https://api.deezer.com/search/artist?limit=5&q=' + urllib.parse.quote(ar['name']))
    except Exception:
        return False
    for x in d.get('data') or []:
        if same(x.get('name', ''), ar['name']) and x.get('picture_xl') and '/artist//' not in x['picture_xl']:
            try:
                return lib.save_image(get(x['picture_xl']), lib.art_path('ar', ar['id']))
            except Exception:
                return False
    return False


def album_cover(al):
    qs = 'artist:"%s" album:"%s"' % (al['artist'], re.sub(r'\s*[\[(].*$', '', al['title']))
    try:
        d = jget('https://api.deezer.com/search/album?limit=5&q=' + urllib.parse.quote(qs))
    except Exception:
        return False
    for x in d.get('data') or []:
        if same((x.get('artist') or {}).get('name', ''), al['artist']) and x.get('cover_xl'):
            try:
                return lib.save_image(get(x['cover_xl']), lib.art_path('al', al['id']))
            except Exception:
                return False
    return False


# ---------------------------------------------------------------- biographies
def find_qid(ar):
    """MusicBrainz id and Wikidata id of an artist (by an exact name match)."""
    try:
        d = jget('https://musicbrainz.org/ws/2/artist/?fmt=json&limit=5&query=' +
                 urllib.parse.quote('artist:"%s"' % ar['name']), mb=True)
    except Exception:
        return None, None
    for a in d.get('artists') or []:
        names = [a.get('name', '')] + [x.get('name', '') for x in a.get('aliases') or []]
        if any(same(n, ar['name']) for n in names) and int(a.get('score', 0)) >= 90:
            try:
                rel = jget('https://musicbrainz.org/ws/2/artist/%s?fmt=json&inc=url-rels' % a['id'], mb=True)
            except Exception:
                return a['id'], None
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
    base = os.path.splitext(os.path.join(lib.ROOT, t['path']))[0]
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


def work():
    old = time.time() - RETRY
    for al in lib.q('SELECT id, title, artist FROM albums WHERE cover=0 AND cover_try<? AND artist!=\'\' '
                    'AND artist!=\'Various Artists\'', (old,)):
        ok = album_cover(al)
        lib.ex('UPDATE albums SET cover=?, cover_src=?, cover_try=? WHERE id=?',
               (1 if ok else 0, 'deezer' if ok else 'none', time.time(), al['id']))
        time.sleep(0.3)
    for ar in lib.q('SELECT id, name FROM artists WHERE pic=0 AND pic_try<? AND name!=\'Various Artists\'', (old,)):
        ok = artist_photo(ar)
        lib.ex('UPDATE artists SET pic=?, pic_try=? WHERE id=?', (1 if ok else 0, time.time(), ar['id']))
        time.sleep(0.3)
    for ar in lib.q("SELECT id, name FROM artists WHERE qid='' AND meta_try<? AND name!='Various Artists' "
                    "ORDER BY n_tracks DESC", (old,)):
        mbid, qid = find_qid(ar)
        if mbid is None:              # the service did not answer: another time
            continue
        lib.ex('UPDATE artists SET mbid=?, qid=?, meta_try=? WHERE id=?', (mbid or '', qid or '', time.time(), ar['id']))
