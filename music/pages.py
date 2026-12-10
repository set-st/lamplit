"""The library's pages (home, albums, artists, songs, genres, search, radio, settings) and the search suggestions."""
import json, os, time, urllib.parse
import lib, meta, radio
from common import (P, PAGE, REQ, TRACK_COLS, ago, album_cards, artist_cards, avatar, covered, frag, genre_split, inside, natkey,
                    offset, page, station_row, tjson)
from texts import T


def p_who(h, s, qs):
    us = [dict(u, av=avatar(u, 96), on=u['id'] == REQ.uid) for u in lib.users()]
    return page('who.html', T(s, 'who'), 'who', users=us, manage=qs.get('m') == '1', can_del=len(us) > 1)


def my_plays(cid, limit=400):
    return lib.q('SELECT track_id, ts FROM plays WHERE cid=? ORDER BY ts DESC LIMIT ?', (cid, limit))


def recent_albums(cid):
    """The albums this profile played last (up to 12, the latest first) and the set of them."""
    recent_tr = [r['track_id'] for r in my_plays(cid)]
    recent_al, seen = [], set()
    if recent_tr:
        rows = {r['id']: r['album_id'] for r in lib.q('SELECT id, album_id FROM tracks WHERE id IN (%s)' % ','.join('?' * len(recent_tr)), recent_tr)}
        for t in recent_tr:
            a = rows.get(t)
            if a and a not in seen:
                seen.add(a)
                recent_al.append(a)
            if len(recent_al) >= 12:
                break
    return recent_al, seen


def albums_by_ids(ids):
    if not ids:
        return []
    rows = {r['id']: r for r in lib.q('SELECT * FROM albums WHERE id IN (%s)' % ','.join('?' * len(ids)), ids)}
    return [rows[i] for i in ids if i in rows]


def p_home(h, s, qs):
    cid = REQ.cid
    recent_al, seen = recent_albums(cid)
    played = albums_by_ids(recent_al)
    added = lib.q('SELECT * FROM albums ORDER BY added DESC, title LIMIT 12')
    top_ar = lib.q('''SELECT a.*, COUNT(*) c FROM plays p JOIN tracks t ON t.id=p.track_id JOIN artists a ON a.id=t.artist_id
                      WHERE p.cid=? GROUP BY a.id ORDER BY c DESC LIMIT 12''', (cid,))
    if len(top_ar) < 6:
        top_ar = lib.q("SELECT * FROM artists WHERE n_albums>0 AND name!='Various Artists' ORDER BY random() LIMIT 12")
    disc = [r for r in lib.q('SELECT * FROM albums ORDER BY random() LIMIT 24') if r['id'] not in seen][:12]
    genres = genre_list()[:16]
    empty = not lib.q1('SELECT 1 FROM tracks LIMIT 1')
    return page('home.html', T(s, 'app'), 'home', played=album_cards(played), added=album_cards(added),
                artists=artist_cards(top_ar), disc=album_cards(disc), genres=genres, empty=empty, scan=lib.STATE)


# ---------------------------------------------------------------- albums, artists, songs
SORTS = {
    'albums': {'name': 'title COLLATE NOCASE', 'artist': 'artist COLLATE NOCASE, year', 'year': 'year DESC, title COLLATE NOCASE',
               'added': 'added DESC, title COLLATE NOCASE'},
    'artists': {'name': 'name COLLATE NOCASE', 'plays': None},
    'songs': {'name': 'title COLLATE NOCASE', 'artist': 'artist COLLATE NOCASE, album, disc, track',
              'added': 'added DESC, album_id, disc, track', 'plays': None},
}


def p_albums(h, s, qs):
    srt = qs.get('s') if qs.get('s') in SORTS['albums'] else 'artist'
    o, n = offset(qs), PAGE['albums']
    rows = lib.q('SELECT * FROM albums ORDER BY %s LIMIT ? OFFSET ?' % SORTS['albums'][srt], (n + 1, o))
    more = '%salbums?s=%s&o=%d' % (P, srt, o + n) if len(rows) > n else ''
    ctx = dict(albums=album_cards(rows[:n]), more=more, srt=srt, sorts=('artist', 'name', 'year', 'added'))
    if qs.get('frag'):
        frag('albums', ctx)
    return page('albums.html', T(s, 'albums'), 'albums', **ctx)


def p_artists(h, s, qs):
    srt = qs.get('s') if qs.get('s') in SORTS['artists'] else 'name'
    o, n = offset(qs), PAGE['artists']
    if srt == 'plays':
        rows = lib.q('''SELECT a.*, (SELECT COUNT(*) FROM plays p JOIN tracks t ON t.id=p.track_id WHERE t.artist_id=a.id) c
                        FROM artists a WHERE a.n_tracks>0 ORDER BY c DESC, a.name COLLATE NOCASE LIMIT ? OFFSET ?''', (n + 1, o))
    else:
        rows = lib.q("SELECT * FROM artists WHERE n_albums>0 ORDER BY name COLLATE NOCASE LIMIT ? OFFSET ?", (n + 1, o))
    more = '%sartists?s=%s&o=%d' % (P, srt, o + n) if len(rows) > n else ''
    ctx = dict(artists=artist_cards(rows[:n]), more=more, srt=srt, sorts=('name', 'plays'))
    if qs.get('frag'):
        frag('artists', ctx)
    return page('artists.html', T(s, 'artists'), 'artists', **ctx)


def p_songs(h, s, qs):
    srt = qs.get('s') if qs.get('s') in SORTS['songs'] else 'name'
    o, n = offset(qs), PAGE['songs']
    if srt == 'plays':
        rows = lib.q('SELECT %s, (SELECT COUNT(*) FROM plays p WHERE p.track_id=t.id) c FROM tracks t '
                     'ORDER BY c DESC, title COLLATE NOCASE LIMIT ? OFFSET ?' % TRACK_COLS, (n + 1, o))
    else:
        rows = lib.q('SELECT %s FROM tracks ORDER BY %s LIMIT ? OFFSET ?' % (TRACK_COLS, SORTS['songs'][srt]), (n + 1, o))
    more = '%ssongs?s=%s&o=%d' % (P, srt, o + n) if len(rows) > n else ''
    rows = rows[:n]
    ctx = dict(tracks=rows, tj=tjson(rows), covers=covered({r['album_id'] for r in rows}), more=more, srt=srt,
               sorts=('name', 'artist', 'added', 'plays'), base=o)
    if qs.get('frag'):
        frag('songs', ctx)
    return page('songs.html', T(s, 'songs'), 'songs', **ctx)


def p_album(h, s, aid):
    al = lib.q1('SELECT * FROM albums WHERE id=?', (aid,))
    if not al:
        return None
    rows = lib.q('SELECT %s FROM tracks WHERE album_id=? ORDER BY disc, track, path' % TRACK_COLS, (aid,))
    discs = len({r['disc'] for r in rows}) > 1
    more = lib.q('SELECT * FROM albums WHERE artist_id=? AND id!=? ORDER BY year DESC LIMIT 12', (al['artist_id'], aid)) \
        if al['artist_id'] else []
    various = len({r['artist'] for r in rows}) > 1
    return page('album.html', al['title'], 'albums', al=al, tracks=rows, tj=tjson(rows), discs=discs, more=album_cards(more),
                various=various)


def p_artist(h, s, arid):
    ar = lib.q1('SELECT * FROM artists WHERE id=?', (arid,))
    if not ar:
        return None
    albums = lib.q('SELECT * FROM albums WHERE artist_id=? ORDER BY year DESC, title', (arid,))
    top = lib.q('SELECT %s, (SELECT COUNT(*) FROM plays p WHERE p.track_id=t.id) c FROM tracks t WHERE artist_id=? '
                'ORDER BY c DESC, year DESC, disc, track LIMIT 10' % TRACK_COLS, (arid,))
    also = lib.q('SELECT DISTINCT a.* FROM tracks t JOIN albums a ON a.id=t.album_id WHERE t.artist_id=? AND a.artist_id!=? '
                 'ORDER BY a.year DESC LIMIT 12', (arid, arid))
    text, url = meta.bio(arid, s['lg']) if ar['qid'] else ('', '')
    card = artist_cards([ar])[0]
    return page('artist.html', ar['name'], 'artists', ar=card, albums=album_cards(albums), top=top, tj=tjson(top),
                covers=covered({r['album_id'] for r in top}), also=album_cards(also), bio=text, bio_url=url)


# ---------------------------------------------------------------- genres
_genres = {'at': 0, 'list': []}


def genre_list():
    if time.time() - _genres['at'] > 300 or lib.STATE['scanning']:
        cnt, names = {}, {}
        for r in lib.q("SELECT genre, n FROM albums WHERE genre!=''"):
            for g in genre_split(r['genre']):
                k = g.lower()
                cnt[k] = cnt.get(k, 0) + 1
                names.setdefault(k, g)
        _genres['list'] = sorted(({'name': names[k], 'n': c} for k, c in cnt.items()), key=lambda x: (-x['n'], x['name']))
        _genres['at'] = time.time()
    return _genres['list']


def p_genres(h, s, qs):
    return page('genres.html', T(s, 'genres'), 'genres', genres=genre_list())


def genre_albums(name):
    k = name.lower()
    return [r for r in lib.q("SELECT * FROM albums WHERE genre LIKE ? ORDER BY artist COLLATE NOCASE, year",
                             ('%' + name + '%',)) if k in [g.lower() for g in genre_split(r['genre'])]]


def p_genre(h, s, name):
    albums = genre_albums(name)
    if not albums:
        return None
    return page('genre.html', name, 'genres', name=name, albums=album_cards(albums))


# ---------------------------------------------------------------- search
def p_search(h, s, qs):
    qv = (qs.get('q') or '').strip()
    ctx = dict(q=qv, artists=[], albums=[], tracks=[], tj=[], covers=set())
    if qv:
        like = lib.like(qv)
        E = " ESCAPE '\\'"
        ctx['artists'] = artist_cards(lib.q('SELECT * FROM artists WHERE fold(name) LIKE ?' + E + ' ORDER BY n_tracks DESC LIMIT 12', (like,)))
        ctx['albums'] = album_cards(lib.q('SELECT * FROM albums WHERE fold(title) LIKE ?' + E + ' OR fold(artist) LIKE ?' + E +
                                          ' ORDER BY year DESC LIMIT 24', (like, like)))
        rows = lib.q(('SELECT %s FROM tracks WHERE fold(title) LIKE ?' + E + ' OR fold(artist) LIKE ?' + E + ' OR fold(album) LIKE ?' + E +
                      ' ORDER BY title COLLATE NOCASE LIMIT 60') % TRACK_COLS, (like, like, like))
        ctx.update(tracks=rows, tj=tjson(rows), covers=covered({r['album_id'] for r in rows}))
    return page('search.html', qv or T(s, 'search'), '', **ctx)


def suggest(qv):
    """The drop-down under the search field: artists, albums, songs whose names contain the text (those that start
    with it first)."""
    qv = (qv or '').strip()
    if not qv:
        return []
    like, E = lib.like(qv), " ESCAPE '\\'"
    first = lambda col: "(CASE WHEN fold(%s) LIKE ? THEN 0 ELSE 1 END)" % col
    pre = lib.like(qv)[1:]                      # 'text%': starts with
    ars = lib.q('SELECT id, name, pic FROM artists WHERE n_tracks>0 AND fold(name) LIKE ?' + E + ' ORDER BY ' + first('name') +
                ', n_tracks DESC LIMIT 3', (like, pre))
    als = lib.q('SELECT id, title, artist, year, cover FROM albums WHERE fold(title) LIKE ?' + E + ' ORDER BY ' + first('title') +
                ', year DESC LIMIT 3', (like, pre))
    trs = lib.q(('SELECT %s FROM tracks WHERE fold(title) LIKE ?' + E + ' ORDER BY ' + first('title') + ', title COLLATE NOCASE LIMIT 4')
                % TRACK_COLS, (like, pre))
    s = REQ.s
    out = [{'u': P + 'artist/' + a['id'], 't': a['name'], 'img': P + 'art/ar/%s.jpg' % a['id'] if a['pic'] else '', 'r': 1,
            'k': T(s, 'k_artist')} for a in ars]
    out += [{'u': P + 'album/' + a['id'], 't': lib.clean_album(a['title']), 's': ' · '.join(str(x) for x in (a['artist'], a['year']) if x),
             'img': P + 'art/al/%s_s.jpg' % a['id'] if a['cover'] else '', 'k': T(s, 'album_one')} for a in als]
    for st in lib.q('SELECT %s FROM stations WHERE fold(name) LIKE ?' % radio.COLS + E + ' ORDER BY name LIMIT 2', (like,)):
        out.append({'u': P + 'radio', 't': st['name'], 's': ' · '.join(x for x in (st['tags'], st['country']) if x),
                    'img': P + 'art/st/%s_s.jpg' % st['id'] if st['icon'] else '', 'k': T(s, 'k_station'), 'p': radio.tj(st)})
    cov = covered({r['album_id'] for r in trs})
    for r, tj in zip(trs, tjson(trs)):
        out.append({'u': P + 'album/' + (r['album_id'] or ''), 't': r['title'], 's': ' · '.join(x for x in (r['artist'], tj['l']) if x),
                    'img': P + 'art/al/%s_s.jpg' % r['album_id'] if r['album_id'] in cov else '', 'k': T(s, 'k_song'), 'p': tj})
    return out


# ---------------------------------------------------------------- radio
def p_radio(h, s, qs):
    rows = [station_row(r) for r in lib.q('SELECT %s FROM stations ORDER BY name COLLATE NOCASE' % radio.COLS)]
    return page('radio.html', T(s, 'radio'), 'radio', stations=rows, tj=tjson(rows))


def p_radio_catalog(h, s, qs):
    """The catalogue (radio-browser.info): by name, genre (tag), country; the most voted first."""
    q, tag, cc = (qs.get('q') or '').strip(), (qs.get('tag') or '').strip(), (qs.get('cc') or '').strip().upper()
    err, res, tags, ccs = '', [], [], []
    try:
        tags, ccs = radio.tags(), radio.countries()
        res = radio.search(q, tag, cc, limit=60)
    except Exception as e:
        err = str(e) or 'error'
    have = {r['id'] for r in lib.q('SELECT id FROM stations')}
    for r in res:
        r['id'] = radio.sid(r['uuid'] or r['url'])
        r['have'] = r['id'] in have
        r['j'] = json.dumps({k: r[k] for k in ('uuid', 'name', 'url', 'homepage', 'favicon', 'tags', 'country', 'cc', 'codec',
                                                 'bitrate', 'hls')}, ensure_ascii=False)
    return page('radio_catalog.html', T(s, 'radio_cat'), 'radio', q=q, tag=tag, cc=cc, res=res, tags=tags, ccs=ccs, err=err)


def radio_now(s, i):
    """What a station plays now, split into artist and song, the artist / the song when the library has them, and the
    titles heard before."""
    title = radio.now(i)
    a, song = radio.split(title)
    ar = lib.q1('SELECT id FROM artists WHERE fold(name)=fold(?) LIMIT 1', (a,)) if a else None
    tr = lib.q1('SELECT id, album_id FROM tracks WHERE fold(artist)=fold(?) AND fold(title)=fold(?) LIMIT 1', (a, song)) if a else None
    hist = [{'t': t, 'ago': ago(s, ts)} for ts, t in radio._hist.get(i, []) if t != title]
    return {'title': title, 'artist': a, 'song': song, 'ar': ar[0] if ar else '', 'tr': tr[0] if tr else '',
            'al': tr[1] if tr else '', 'info': radio._info.get(i, {}), 'hist': hist}


# ---------------------------------------------------------------- settings
def p_settings(h, s, qs):
    """Settings, laid out as in Movies: language, the library folder, the library, metadata, playback devices,
    Bluetooth speakers."""
    n = {k: lib.q1('SELECT COUNT(*) c FROM %s' % k)['c'] for k in ('artists', 'albums', 'tracks')}
    m = {'cov': lib.q1('SELECT COUNT(*) c FROM albums WHERE cover=1')['c'],
         'pic': lib.q1('SELECT COUNT(*) c FROM artists WHERE pic=1')['c'],
         'bio': lib.q1("SELECT COUNT(*) c FROM artists WHERE qid!=''")['c']}
    host = (h.headers.get('Host') or '').split(':')[0]
    r = lib.root()
    st = lib.STATE
    return page('settings.html', T(s, 'settings'), 'settings', n=n, mt=m, scan=st, host=host, msg=qs.get('msg', ''),
                langs=(('uk', 'Українська'), ('en', 'English'), ('ru', 'Русский')),
                root={'path': r, 'name': os.path.basename(r.rstrip('/')) or r, 'ok': os.path.isdir(r)},
                last=ago(s, st['last']) if st['last'] else '—')


def p_browse(h, s, qs):
    """The folder picker for the library folder (as in Movies), inside the host folder."""
    base = os.path.realpath(lib.HOST)
    cur = qs.get('p') or lib.root()
    if not inside(cur, base) or not os.path.isdir(cur):
        cur = base
    cur = os.path.realpath(cur)
    try:
        subs = sorted((x for x in os.listdir(cur) if not x.startswith('.') and x != '@eaDir' and os.path.isdir(os.path.join(cur, x))),
                      key=natkey)
    except OSError:
        subs = []
    up = os.path.dirname(cur) if cur != base else ''
    q = urllib.parse.quote
    return page('browse.html', T(s, 'root_pick'), 'settings', cur=cur, up=q(up) if up else '', base={'path': base, 'q': q(base)},
                subs=[{'name': x, 'q': q(os.path.join(cur, x))} for x in subs])
