"""This profile's pages: favourites, the mixes, playlists, listening statistics; and the tracks a "play" button asks for."""
import os, random, time
import lib, radio
from common import (REQ, TRACK_COLS, TRACK_COLS_T, Row, artist_cards, covered, genre_split, page, station_row, tjson,
                    tracks_by_ids)
from pages import genre_albums
from texts import T


# ---------------------------------------------------------------- favourites
def liked_rows(cid):
    return lib.q('SELECT %s FROM likes l JOIN tracks t ON t.id=l.track_id WHERE l.cid=? ORDER BY l.ts DESC' % TRACK_COLS_T, (cid,))


def p_favorites(h, s, qs):
    rows = liked_rows(REQ.cid)
    return page('favorites.html', T(s, 'favs'), 'pls', tracks=rows, tj=tjson(rows), covers=covered({r['album_id'] for r in rows}),
                total=sum(int(r['dur'] or 0) for r in rows))


# ---------------------------------------------------------------- mixes
def fav_mix(cid):
    """The mix by the favourites: the liked songs and as many unheard-of ones by the same artists, shuffled."""
    liked = liked_rows(cid)
    ids = {r['id'] for r in liked}
    ars = list({r['artist_id'] for r in liked if r['artist_id']})
    more = lib.q('SELECT %s FROM tracks WHERE artist_id IN (%s) ORDER BY random() LIMIT 120' % (TRACK_COLS, ','.join('?' * len(ars))),
                 ars) if ars else []
    rows = random.sample(liked, min(len(liked), 30)) + [r for r in more if r['id'] not in ids][:30]
    random.shuffle(rows)
    return rows


def me_mix(cid):
    """Mix for me: 50 songs, half by the artists this profile plays most, the rest from the whole library."""
    fav = lib.q('''SELECT t.artist_id, COUNT(*) c FROM plays p JOIN tracks t ON t.id=p.track_id WHERE p.cid=?
                   GROUP BY t.artist_id ORDER BY c DESC LIMIT 15''', (cid,))
    rows = []
    if fav:
        rows = lib.q('SELECT %s FROM tracks WHERE artist_id IN (%s) ORDER BY random() LIMIT 25'
                     % (TRACK_COLS, ','.join('?' * len(fav))), [f['artist_id'] for f in fav])
    have = {r['id'] for r in rows}
    rows += [r for r in lib.q('SELECT %s FROM tracks ORDER BY random() LIMIT 60' % TRACK_COLS) if r['id'] not in have][:50 - len(rows)]
    random.shuffle(rows)
    return rows


MIX_TTL = 86400


def mix_rows(cid, k, fresh=False):
    """A mix as a list that stays (a day, or until "Refresh"), so the page shows what will play."""
    r = lib.q1('SELECT ids, ts FROM mixes WHERE cid=? AND k=?', (cid, k))
    if r and not fresh and time.time() - r['ts'] < MIX_TTL:
        ids = r['ids'].split(',') if r['ids'] else []
        got = tracks_by_ids(ids)
        rows = [got[i] for i in ids if i in got]
        if rows:
            return rows
    rows = fav_mix(cid) if k == 'fav' else me_mix(cid)
    lib.ex('INSERT OR REPLACE INTO mixes(cid, k, ids, ts) VALUES (?,?,?,?)', (cid, k, ','.join(x['id'] for x in rows), time.time()))
    return rows


def p_mix(h, s, qs):
    k = 'fav' if qs.get('k') == 'fav' else 'me'
    rows = mix_rows(REQ.cid, k, qs.get('new') == '1')
    return page('mix.html', T(s, 'fav_mix' if k == 'fav' else 'lucky'), 'pls' if k == 'fav' else 'home', k=k, tracks=rows,
                tj=tjson(rows), covers=covered({r['album_id'] for r in rows}), total=sum(int(r['dur'] or 0) for r in rows))


# ---------------------------------------------------------------- playlists (this profile's, editable)
def my_pl(pid):
    return lib.q1('SELECT * FROM playlists WHERE id=? AND cid=?', (pid, REQ.cid))


def pl_rows(pid):
    """A playlist's songs and stations, in order."""
    items = lib.q('SELECT pos, track_id FROM pl_items WHERE pl=? ORDER BY pos', (pid,))
    ids = [i['track_id'] for i in items]
    tr = tracks_by_ids(ids)
    stn = {r['id']: r for r in lib.q('SELECT %s FROM stations WHERE id IN (%s)' % (radio.COLS, ','.join('?' * len(ids))), ids)} if ids else {}
    out = []
    for i in items:
        t = tr.get(i['track_id'])
        if t:
            out.append(Row(dict(zip(t.keys(), tuple(t))), pos=i['pos']))
        elif i['track_id'] in stn:
            out.append(station_row(stn[i['track_id']], i['pos']))
    return out


def pl_cards(cid):
    """The playlists with how many songs and up to four covers (a mosaic)."""
    out = []
    for p in lib.q('SELECT * FROM playlists WHERE cid=? ORDER BY ts DESC', (cid,)):
        al = lib.q('''SELECT DISTINCT t.album_id FROM pl_items i JOIN tracks t ON t.id=i.track_id JOIN albums a ON a.id=t.album_id
                      WHERE i.pl=? AND a.cover=1 ORDER BY i.pos LIMIT 4''', (p['id'],))
        n = lib.q1('SELECT COUNT(*) c FROM pl_items WHERE pl=?', (p['id'],))['c']
        out.append({'id': p['id'], 'name': p['name'], 'n': n, 'covers': [r['album_id'] for r in al],
                    'own': os.path.exists(lib.art_path('pl', p['id']))})
    return out


def p_playlists(h, s, qs):
    nf = lib.q1('SELECT COUNT(*) c FROM likes WHERE cid=?', (REQ.cid,))['c']
    return page('playlists.html', T(s, 'pls'), 'pls', pls=pl_cards(REQ.cid), nfav=nf)


def pl_find(fq, rows):
    """"Add songs" on a playlist: what the search finds, songs and whole albums."""
    like, E = lib.like(fq), " ESCAPE '\\'"
    fr = lib.q(('SELECT %s FROM tracks WHERE fold(title) LIKE ?' + E + ' OR fold(artist) LIKE ?' + E + ' OR fold(album) LIKE ?' + E +
                ' ORDER BY artist COLLATE NOCASE, album, disc, track LIMIT 40') % TRACK_COLS, (like, like, like))
    fa = lib.q('SELECT * FROM albums WHERE fold(title) LIKE ?' + E + ' OR fold(artist) LIKE ?' + E + ' ORDER BY year DESC LIMIT 6',
               (like, like))
    return {'q': fq, 'tracks': fr, 'tj': tjson(fr), 'covers': covered({r['album_id'] for r in fr}), 'albums': fa,
            'have': {r['id'] for r in rows}}


def p_playlist(h, s, pid, qs):
    pl = my_pl(pid)
    if not pl:
        return None
    rows = pl_rows(pid)
    find = {}
    fq = (qs.get('q') or '').strip()
    if qs.get('e') == '1' and fq:
        find = pl_find(fq, rows)
    return page('playlist.html', pl['name'], 'pls', pl=pl, tracks=rows, tj=tjson(rows), covers=covered({r['album_id'] for r in rows}),
                total=sum(int(r['dur'] or 0) for r in rows), edit=qs.get('e') == '1', find=find, fq=fq,
                card=next((c for c in pl_cards(REQ.cid) if c['id'] == pid), {'covers': [], 'own': False}),
                choices=[r['album_id'] for r in lib.q('''SELECT DISTINCT t.album_id FROM pl_items i JOIN tracks t ON t.id=i.track_id
                         JOIN albums a ON a.id=t.album_id WHERE i.pl=? AND a.cover=1 LIMIT 24''', (pid,))] if qs.get('e') == '1' else [])


# ---------------------------------------------------------------- statistics (per profile)
PERIODS = (('week', 7), ('month', 30), ('year', 365), ('all', 0))


def stats_bars(pl, days, now):
    """The chart: plays per day for a week or a month, per month for a year or all time."""
    bars = []
    if days and days <= 30:
        for k in range(days - 1, -1, -1):
            d = time.localtime(now - k * 86400)
            bars.append({'key': time.strftime('%Y-%m-%d', d), 'label': '%d.%02d' % (d.tm_mday, d.tm_mon), 'n': 0})
        keyf = lambda ts: time.strftime('%Y-%m-%d', time.localtime(ts))
    else:
        first = time.localtime(pl[0]['ts'] if pl else now) if not days else time.localtime(now - 334 * 86400)
        y, m = first.tm_year, first.tm_mon
        last = time.localtime(now)
        while (y, m) <= (last.tm_year, last.tm_mon):
            bars.append({'key': '%d-%02d' % (y, m), 'label': '%02d.%d' % (m, y % 100), 'n': 0})
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        keyf = lambda ts: time.strftime('%Y-%m', time.localtime(ts))
    idx = {b['key']: b for b in bars}
    for r in pl:
        b = idx.get(keyf(r['ts']))
        if b:
            b['n'] += 1
    mx = max([b['n'] for b in bars] or [0]) or 1
    for b in bars:
        b['h'] = round(b['n'] * 100 / mx)
    step = max(1, len(bars) // 10)              # a label under every few bars
    for i, b in enumerate(bars):
        b['show'] = (len(bars) - 1 - i) % step == 0
    return bars


def top_counts(pl, key, n):
    c = {}
    for r in pl:
        if r[key]:
            c[r[key]] = c.get(r[key], 0) + 1
    return sorted(c.items(), key=lambda kv: -kv[1])[:n]


def stats_tops(pl):
    """The top artists, albums, songs and genres of these plays: (row, count) pairs (genres: (name, count)), and the
    top artist's count (the bars' 100%)."""
    ta = top_counts(pl, 'artist_id', 10)
    arows = {r['id']: r for r in artist_cards(lib.q('SELECT * FROM artists WHERE id IN (%s)' % ','.join('?' * len(ta)), [k for k, _ in ta]))} if ta else {}
    tb = top_counts(pl, 'album_id', 10)
    brows = {r['id']: r for r in lib.q('SELECT * FROM albums WHERE id IN (%s)' % ','.join('?' * len(tb)), [k for k, _ in tb])} if tb else {}
    tt = top_counts(pl, 'id', 20)
    trows = tracks_by_ids([k for k, _ in tt])
    gc = {}
    for r in pl:
        for g in genre_split(r['genre']):
            gc[g] = gc.get(g, 0) + 1
    return ([(arows[k], n) for k, n in ta if k in arows], [(brows[k], n) for k, n in tb if k in brows],
            [(trows[k], n) for k, n in tt if k in trows], sorted(gc.items(), key=lambda kv: -kv[1])[:10],
            ta[0][1] if ta else 1)


def p_stats(h, s, qs):
    """Listening statistics of this profile for a period: totals, plays per day (per month for a year or more), the top
    artists, albums, songs and genres."""
    per = qs.get('p') if qs.get('p') in dict(PERIODS) else 'month'
    days = dict(PERIODS)[per]
    now = time.time()
    since = now - days * 86400 if days else 0
    pl = lib.q('''SELECT p.ts, t.id, t.dur, t.artist_id, t.album_id, t.genre FROM plays p JOIN tracks t ON t.id=p.track_id
                  WHERE p.cid=? AND p.ts>=? ORDER BY p.ts''', (REQ.cid, since))
    tot = {'plays': len(pl), 'hours': sum(int(r['dur'] or 0) for r in pl) / 3600, 'songs': len({r['id'] for r in pl}),
           'artists': len({r['artist_id'] for r in pl if r['artist_id']})}
    bars = stats_bars(pl, days, now)
    artists, albums, songs, genres, amax = stats_tops(pl)
    return page('stats.html', T(s, 'stats'), 'stats', per=per, periods=[k for k, _ in PERIODS], tot=tot, bars=bars,
                artists=artists, albums=albums, songs=songs, tj=tjson([r for r, _ in songs]),
                covers=covered({r['album_id'] for r, _ in songs}), genres=genres,
                amax=amax, gmax=genres[0][1] if genres else 1)


# ---------------------------------------------------------------- what a "play" button plays
def tracks_for(qs):
    """Tracks to play: of an artist, a genre, or the "mix for me" (random, half from what this browser plays)."""
    if qs.get('album'):
        rows = lib.q('SELECT %s FROM tracks WHERE album_id=? ORDER BY disc, track, path' % TRACK_COLS, (qs['album'],))
    elif qs.get('artist'):
        rows = lib.q('SELECT %s FROM tracks t WHERE artist_id=? ORDER BY year DESC, album_id, disc, track' % TRACK_COLS,
                     (qs['artist'],))
    elif qs.get('genre'):
        ids = [a['id'] for a in genre_albums(qs['genre'])]
        rows = lib.q('SELECT %s FROM tracks WHERE album_id IN (%s) ORDER BY artist, year, album_id, disc, track'
                     % (TRACK_COLS, ','.join('?' * len(ids))), ids) if ids else []
    elif qs.get('radio'):
        return [radio.tj(r) for r in lib.q('SELECT %s FROM stations ORDER BY name COLLATE NOCASE' % radio.COLS)]
    elif qs.get('pl'):
        rows = pl_rows(qs['pl']) if my_pl(qs['pl']) else []
    elif qs.get('fav'):
        rows = liked_rows(REQ.cid)
    elif qs.get('mix'):
        rows = mix_rows(REQ.cid, 'fav' if qs.get('mix') == 'fav' else 'me')
    else:
        rows = []
    return tjson(rows)
