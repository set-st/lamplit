"""Home music library for any browser (down to iOS 8 Safari), in the manner of Google Play Music: home, artists,
albums, songs, genres, search; a player that keeps playing while the pages change (they are swapped in place),
a queue, shuffle and repeat, the now-playing view with (synced) lyrics. Metadata the files lack comes from meta.py."""
import gzip, hashlib, json, os, random, re, secrets, subprocess, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from markupsafe import escape
import jinja2
import lib, meta, radio
from texts import LANGS, T

PORT = int(os.environ.get('PORT', '8097'))
P = '/music/'
HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = {'artists': 60, 'albums': 48, 'songs': 100}
MIME = {'.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.mp4': 'audio/mp4', '.aac': 'audio/aac', '.ogg': 'audio/ogg',
        '.oga': 'audio/ogg', '.opus': 'audio/ogg', '.wav': 'audio/wav', '.flac': 'audio/flac'}
NATIVE = ('.mp3', '.m4a', '.mp4', '.aac')          # every browser (iOS 8 too) plays these; the rest may need mp3


class R(Exception):
    def __init__(self, code, body=b'', ctype='text/html; charset=utf-8', headers=None):
        self.code, self.body, self.ctype, self.headers = code, body, ctype, headers or {}


# ---------------------------------------------------------------- static files by content hash
SHARED = os.environ.get('SHARED', '/shared')      # styles and macros shared by Movies, Music and Tube
STATIC = {}
for _d in (os.path.join(SHARED, 'static'), os.path.join(HERE, 'static')):      # as in Movies and Tube
    for _n in sorted(os.listdir(_d)):
        _b = open(os.path.join(_d, _n), 'rb').read()
        STATIC[_n] = (_b, gzip.compress(_b, 9), hashlib.sha1(_b).hexdigest()[:10])
ICON = open(os.path.join(HERE, 'icon.png'), 'rb').read()          # the home-screen icon (a dark square, iOS rounds it)
FAVICON = open(os.path.join(HERE, 'favicon.png'), 'rb').read()    # the tab's icon (transparent corners)


def static(n):
    return '%sstatic/%s?v=%s' % (P, n, STATIC[n][2])


# ---------------------------------------------------------------- templates
ENV = jinja2.Environment(loader=jinja2.FileSystemLoader([os.path.join(HERE, 'templates'), os.path.join(SHARED, 'templates')]), autoescape=True,
                         trim_blocks=True, lstrip_blocks=True)
REQ = threading.local()
ENV.globals.update(P=P, static=static, t=lambda k: T(REQ.s, k))


def fmt_dur(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return '%d:%02d:%02d' % (h, m, s) if h else '%d:%02d' % (m, s)


def fmt_total(sec):
    sec = int(sec or 0)
    return '%d:%02d:%02d' % (sec // 3600, sec // 60 % 60, sec % 60) if sec >= 3600 else '%d:%02d' % (sec // 60, sec % 60)


ENV.filters.update(dur=fmt_dur, total=fmt_total, alb=lambda t: lib.clean_album(t))


def avatar(u, size=30):
    return {'size': size, 'fs': int(size * 0.5), 'color': u['color'], 'ini': (u['name'] or '?')[:1].upper()}


def page(tpl, title, nav, **ctx):
    s = REQ.s
    me = lib.q1('SELECT * FROM users WHERE id=?', (REQ.uid,))
    liked = [r['track_id'] for r in lib.q('SELECT track_id FROM likes WHERE cid=?', (REQ.uid,))]
    return ENV.get_template(tpl).render(title=title, nav=nav, lg=s['lg'], s=s, nav_items=NAV, me=avatar(me), uid=REQ.uid,
                                        liked=liked, **ctx)


def p_who(h, s, qs):
    us = [dict(u, av=avatar(u, 96), on=u['id'] == REQ.uid) for u in lib.users()]
    return page('who.html', T(s, 'who'), 'who', users=us, manage=qs.get('m') == '1', can_del=len(us) > 1)


NAV = (('home', ''), ('artists', 'artists'), ('albums', 'albums'), ('songs', 'songs'), ('genres', 'genres'), ('pls', 'playlists'),
       ('radio', 'radio'), ('stats', 'stats'))


# ---------------------------------------------------------------- data for the pages
CODEC = {'easymp3': 'MP3', 'mp3': 'MP3', 'mp4': 'AAC', 'm4a': 'AAC', 'aac': 'AAC', 'alac': 'ALAC', 'flac': 'FLAC',
         'oggvorbis': 'Ogg Vorbis', 'ogg': 'Ogg', 'oggopus': 'Opus', 'opus': 'Opus', 'wave': 'WAV', 'wav': 'WAV', 'asf': 'WMA',
         'wma': 'WMA', 'monkeysaudio': 'APE', 'ape': 'APE', 'wavpack': 'WavPack', 'wv': 'WavPack'}     # mutagen's names → usual ones


def tjson(rows):
    """Tracks as the player wants them."""
    out = []
    for r in rows:
        if r['id'][:1] == 'r' and 'live' in r.keys():       # a radio station (playlists hold both)
            out.append(radio.tj(r))
            continue
        ext = os.path.splitext(r['path'])[1].lower()
        out.append({'i': r['id'], 't': r['title'], 'a': r['artist'], 'r': r['artist_id'] or '', 'l': lib.clean_album(r['album']),
                    'b': r['album_id'] or '', 'd': int(r['dur'] or 0),
                    'q': ' · '.join(x for x in (CODEC.get((r['codec'] or ext[1:]).lower(), (r['codec'] or ext[1:]).upper()),
                                                '%d kbps' % r['bitrate'] if r['bitrate'] else '') if x)
                    if 'bitrate' in r.keys() else '',
                    'x': 0 if ext in NATIVE and r['codec'] != 'alac' else (1 if ext in ('.flac', '.ogg', '.oga', '.opus', '.wav') else 2)})
    return out


def covered(al_ids):
    if not al_ids:
        return set()
    return {r['id'] for r in lib.q('SELECT id FROM albums WHERE cover=1 AND id IN (%s)' % ','.join('?' * len(al_ids)), list(al_ids))}


def album_cards(rows):
    return [dict(r) for r in rows]


def artist_cards(rows):
    out = []
    for r in rows:
        d = dict(r)
        if not d.get('pic'):             # no photo: the cover of one of their albums
            c = lib.q1('SELECT id FROM albums WHERE artist_id=? AND cover=1 ORDER BY year DESC LIMIT 1', (d['id'],))
            d['alc'] = c['id'] if c else ''
        out.append(d)
    return out


def my_plays(cid, limit=400):
    return lib.q('SELECT track_id, ts FROM plays WHERE cid=? ORDER BY ts DESC LIMIT ?', (cid, limit))


def p_home(h, s, qs):
    cid = REQ.cid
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
    def albums_by_ids(ids):
        if not ids:
            return []
        rows = {r['id']: r for r in lib.q('SELECT * FROM albums WHERE id IN (%s)' % ','.join('?' * len(ids)), ids)}
        return [rows[i] for i in ids if i in rows]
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


# ---------------------------------------------------------------- favourites and statistics (per profile)
def liked_rows(cid):
    return lib.q('SELECT %s FROM likes l JOIN tracks t ON t.id=l.track_id WHERE l.cid=? ORDER BY l.ts DESC' % TRACK_COLS_T, (cid,))


def p_favorites(h, s, qs):
    rows = liked_rows(REQ.cid)
    return page('favorites.html', T(s, 'favs'), 'pls', tracks=rows, tj=tjson(rows), covers=covered({r['album_id'] for r in rows}),
                total=sum(int(r['dur'] or 0) for r in rows))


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


# ---------------------------------------------------------------- playlists (this profile's, editable)
def my_pl(pid):
    return lib.q1('SELECT * FROM playlists WHERE id=? AND cid=?', (pid, REQ.cid))


class Row(dict):
    """A dict that answers .keys() and [] like sqlite3.Row (the templates and tjson take both)."""


def station_row(st, pos=None):
    """A station in the shape of a track row (title, artist…), live=1."""
    return Row(id=st['id'], path='', title=st['name'], artist=' · '.join(x for x in (st['tags'], st['country']) if x), artist_id='',
               album='', album_id='', dur=0, codec='', track=0, disc=0, year=0, pos=pos, live=1, icon=st['icon'], name=st['name'],
               tags=st['tags'], country=st['country'], codec_s=st['codec'], bitrate=st['bitrate'])


def pl_rows(pid):
    """A playlist's songs and stations, in order."""
    items = lib.q('SELECT pos, track_id FROM pl_items WHERE pl=? ORDER BY pos', (pid,))
    ids = [i['track_id'] for i in items]
    tr = {r['id']: r for r in lib.q('SELECT %s FROM tracks WHERE id IN (%s)' % (TRACK_COLS, ','.join('?' * len(ids))), ids)} if ids else {}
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


def p_playlist(h, s, pid, qs):
    pl = my_pl(pid)
    if not pl:
        return None
    rows = pl_rows(pid)
    find = {}
    fq = (qs.get('q') or '').strip()
    if qs.get('e') == '1' and fq:          # "Add songs": what the search finds, songs and whole albums
        like, E = lib.like(fq), " ESCAPE '\\'"
        fr = lib.q(('SELECT %s FROM tracks WHERE fold(title) LIKE ?' + E + ' OR fold(artist) LIKE ?' + E + ' OR fold(album) LIKE ?' + E +
                    ' ORDER BY artist COLLATE NOCASE, album, disc, track LIMIT 40') % TRACK_COLS, (like, like, like))
        fa = lib.q('SELECT * FROM albums WHERE fold(title) LIKE ?' + E + ' OR fold(artist) LIKE ?' + E + ' ORDER BY year DESC LIMIT 6',
                   (like, like))
        find = {'q': fq, 'tracks': fr, 'tj': tjson(fr), 'covers': covered({r['album_id'] for r in fr}), 'albums': fa,
                'have': {r['id'] for r in rows}}
    return page('playlist.html', pl['name'], 'pls', pl=pl, tracks=rows, tj=tjson(rows), covers=covered({r['album_id'] for r in rows}),
                total=sum(int(r['dur'] or 0) for r in rows), edit=qs.get('e') == '1', find=find, fq=fq,
                card=next((c for c in pl_cards(REQ.cid) if c['id'] == pid), {'covers': [], 'own': False}),
                choices=[r['album_id'] for r in lib.q('''SELECT DISTINCT t.album_id FROM pl_items i JOIN tracks t ON t.id=i.track_id
                         JOIN albums a ON a.id=t.album_id WHERE i.pl=? AND a.cover=1 LIMIT 24''', (pid,))] if qs.get('e') == '1' else [])


def pl_renumber(pid):
    for k, r in enumerate(lib.q('SELECT rowid FROM pl_items WHERE pl=? ORDER BY pos, rowid', (pid,))):
        lib.ex('UPDATE pl_items SET pos=? WHERE rowid=?', (k, r['rowid']))


def pl_add(pid, ids):
    top = lib.q1('SELECT MAX(pos) m FROM pl_items WHERE pl=?', (pid,))['m']
    k = -1 if top is None else top
    for tid in ids:
        if re.match(r'^\w{12}$', tid) and (lib.q1('SELECT 1 FROM tracks WHERE id=?', (tid,)) or
                                            lib.q1('SELECT 1 FROM stations WHERE id=?', (tid,))):
            k += 1
            lib.ex('INSERT INTO pl_items(pl, pos, track_id) VALUES (?,?,?)', (pid, k, tid))


def pl_post(f):
    """api/pl: new (name, ids), add (pl, ids), rm (pl, pos), move (pl, pos, to), ren (pl, name), del (pl)."""
    a, name = f.get('a'), (f.get('name') or '').strip()[:80]
    ids = [x for x in (f.get('ids') or '').split(',') if x]
    if a == 'new' and name:
        pid = secrets.token_hex(6)
        lib.ex('INSERT INTO playlists(id, cid, name, ts) VALUES (?,?,?,?)', (pid, REQ.cid, name, time.time()))
        pl_add(pid, ids)
        return pid
    pl = my_pl(f.get('pl', ''))
    if not pl:
        return None
    pid = pl['id']
    if a == 'add':
        pl_add(pid, ids)
    elif a == 'rm':
        lib.ex('DELETE FROM pl_items WHERE pl=? AND pos=?', (pid, int(f.get('pos') or -1)))
        pl_renumber(pid)
    elif a == 'move':
        rows = [r['track_id'] for r in lib.q('SELECT track_id FROM pl_items WHERE pl=? ORDER BY pos', (pid,))]
        i, j = int(f.get('pos') or 0), int(f.get('to') or 0)
        if 0 <= i < len(rows) and 0 <= j < len(rows):
            rows.insert(j, rows.pop(i))
            lib.ex('DELETE FROM pl_items WHERE pl=?', (pid,))
            for k, tid in enumerate(rows):
                lib.ex('INSERT INTO pl_items(pl, pos, track_id) VALUES (?,?,?)', (pid, k, tid))
    elif a == 'cover':                    # the cover: an album's (album=id), or back to automatic (album empty)
        dest = lib.art_path('pl', pid)
        al = f.get('album', '')
        if re.match(r'^\w{12}$', al) and os.path.exists(lib.art_path('al', al)):
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            for small in (False, True):
                with open(lib.art_path('al', al, small), 'rb') as src, open(lib.art_path('pl', pid, small), 'wb') as out:
                    out.write(src.read())
        else:
            for small in (False, True):
                try:
                    os.unlink(lib.art_path('pl', pid, small))
                except OSError:
                    pass
    elif a == 'ren' and name:
        lib.ex('UPDATE playlists SET name=? WHERE id=?', (name, pid))
    elif a == 'del':
        for small in (False, True):
            try:
                os.unlink(lib.art_path('pl', pid, small))
            except OSError:
                pass
        lib.ex('DELETE FROM pl_items WHERE pl=?', (pid,))
        lib.ex('DELETE FROM playlists WHERE id=?', (pid,))
    return pid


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
        got = {x['id']: x for x in lib.q('SELECT %s FROM tracks WHERE id IN (%s)' % (TRACK_COLS, ','.join('?' * len(ids))), ids)} if ids else {}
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


PERIODS = (('week', 7), ('month', 30), ('year', 365), ('all', 0))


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
    # the chart: days for a week or a month, months for a year or all time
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

    def top(key, n):
        c = {}
        for r in pl:
            if r[key]:
                c[r[key]] = c.get(r[key], 0) + 1
        return sorted(c.items(), key=lambda kv: -kv[1])[:n]
    ta = top('artist_id', 10)
    arows = {r['id']: r for r in artist_cards(lib.q('SELECT * FROM artists WHERE id IN (%s)' % ','.join('?' * len(ta)), [k for k, _ in ta]))} if ta else {}
    tb = top('album_id', 10)
    brows = {r['id']: r for r in lib.q('SELECT * FROM albums WHERE id IN (%s)' % ','.join('?' * len(tb)), [k for k, _ in tb])} if tb else {}
    tt = top('id', 20)
    trows = {r['id']: r for r in lib.q('SELECT %s FROM tracks WHERE id IN (%s)' % (TRACK_COLS, ','.join('?' * len(tt))), [k for k, _ in tt])} if tt else {}
    songs = [(trows[k], n) for k, n in tt if k in trows]
    gc = {}
    for r in pl:
        for g in genre_split(r['genre']):
            gc[g] = gc.get(g, 0) + 1
    genres = sorted(gc.items(), key=lambda kv: -kv[1])[:10]
    return page('stats.html', T(s, 'stats'), 'stats', per=per, periods=[k for k, _ in PERIODS], tot=tot, bars=bars,
                artists=[(arows[k], n) for k, n in ta if k in arows], albums=[(brows[k], n) for k, n in tb if k in brows],
                songs=songs, tj=tjson([r for r, _ in songs]), covers=covered({r['album_id'] for r, _ in songs}), genres=genres,
                amax=ta[0][1] if ta else 1, gmax=genres[0][1] if genres else 1)


SORTS = {
    'albums': {'name': 'title COLLATE NOCASE', 'artist': 'artist COLLATE NOCASE, year', 'year': 'year DESC, title COLLATE NOCASE',
               'added': 'added DESC, title COLLATE NOCASE'},
    'artists': {'name': 'name COLLATE NOCASE', 'plays': None},
    'songs': {'name': 'title COLLATE NOCASE', 'artist': 'artist COLLATE NOCASE, album, disc, track',
              'added': 'added DESC, album_id, disc, track', 'plays': None},
}


def offset(qs):
    try:
        return max(0, int(qs.get('o', '0')))
    except ValueError:
        return 0


def p_albums(h, s, qs):
    srt = qs.get('s') if qs.get('s') in SORTS['albums'] else 'artist'
    o, n = offset(qs), PAGE['albums']
    rows = lib.q('SELECT * FROM albums ORDER BY %s LIMIT ? OFFSET ?' % SORTS['albums'][srt], (n + 1, o))
    more = '%salbums?s=%s&o=%d' % (P, srt, o + n) if len(rows) > n else ''
    ctx = dict(albums=album_cards(rows[:n]), more=more, srt=srt, sorts=('artist', 'name', 'year', 'added'))
    if qs.get('frag'):
        raise R(200, ENV.get_template('parts/frag.html').render(kind='albums', **ctx), headers={'Cache-Control': 'no-store'})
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
        raise R(200, ENV.get_template('parts/frag.html').render(kind='artists', **ctx), headers={'Cache-Control': 'no-store'})
    return page('artists.html', T(s, 'artists'), 'artists', **ctx)


TRACK_COLS = 'id, path, title, artist, artist_id, album, album_id, dur, codec, bitrate, track, disc, year'
TRACK_COLS_T = ', '.join('t.' + c.strip() for c in TRACK_COLS.split(','))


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
        raise R(200, ENV.get_template('parts/frag.html').render(kind='songs', **ctx), headers={'Cache-Control': 'no-store'})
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


def genre_split(g):
    return [x.strip() for x in re.split(r'[/\\;,|]+', g or '') if x.strip()]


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
    like, start, E = lib.like(qv), lib.fold(qv), " ESCAPE '\\'"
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


def ago(s, ts):
    """'5 min ago' in the interface language."""
    d = max(0, time.time() - ts)
    if d < 90:
        return T(s, 'just_now')
    for sec, key in ((86400, 'ago_d'), (3600, 'ago_h'), (60, 'ago_m')):
        if d >= sec:
            return T(s, key) % int(d // sec)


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


def inside(path, base):
    rp = os.path.realpath(path)
    return rp == base or rp.startswith(base.rstrip('/') + '/')


def natkey(x):
    return [int(p) if p.isdigit() else p.casefold() for p in re.split(r'(\d+)', x)]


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


# ---------------------------------------------------------------- audio
_tc_locks = {}
_tc_lock = threading.Lock()


def transcoded(t):
    """An mp3 copy (cached) of a track the browser cannot play as it is (FLAC on old Safari, ALAC, WMA, APE…)."""
    out = os.path.join(lib.CACHE, t['id'] + '.mp3')
    if os.path.exists(out):
        os.utime(out)
        return out
    with _tc_lock:
        lk, n = _tc_locks.get(t['id'], (threading.Lock(), 0))
        _tc_locks[t['id']] = (lk, n + 1)            # how many wait for it: the last one drops the entry
    try:
        with lk:
            if not os.path.exists(out):
                _transcode(lib.path_of(t['path']), out)
    finally:
        with _tc_lock:
            lk, n = _tc_locks[t['id']]
            if n > 1:
                _tc_locks[t['id']] = (lk, n - 1)
            else:
                del _tc_locks[t['id']]
    trim_cache()
    return out if os.path.exists(out) else None


def _transcode(src, out):
    """ffmpeg's mp3 of src into out; only a complete one is kept (a failed or cut short one would be cached forever)."""
    tmp = out + '.tmp.mp3'
    try:
        r = subprocess.run(['ffmpeg', '-y', '-nostdin', '-loglevel', 'error', '-i', src, '-map', '0:a:0', '-codec:a', 'libmp3lame',
                            '-q:a', '2', '-map_metadata', '-1', tmp], capture_output=True, timeout=600)
        if r.returncode == 0 and os.path.exists(tmp):
            os.replace(tmp, out)
            return
        print('music: transcoding %s failed (%s): %s' % (src, r.returncode, r.stderr[-300:].decode('utf-8', 'replace').strip()))
    except (OSError, subprocess.SubprocessError) as e:      # TimeoutExpired too (ffmpeg is killed by run)
        print('music: transcoding %s failed: %r' % (src, e))
    try:
        os.remove(tmp)
    except OSError:
        pass


def trim_cache(limit=2 * 1024 ** 3):
    fs = []
    for n in os.listdir(lib.CACHE):
        fp = os.path.join(lib.CACHE, n)
        try:
            st = os.stat(fp)
            fs.append((st.st_mtime, st.st_size, fp))
        except OSError:
            pass
    total = sum(f[1] for f in fs)
    for _, size, fp in sorted(fs):
        if total <= limit:
            break
        try:
            os.remove(fp)
            total -= size
        except OSError:
            pass


# ---------------------------------------------------------------- HTTP
def cookies(h):
    out = {}
    for part in (h.headers.get('Cookie') or '').split(';'):
        k, _, v = part.strip().partition('=')
        if k:
            out[k] = urllib.parse.unquote(v)
    return out


def settings(h):
    c = cookies(h)
    s = {'lg': 'uk'}
    al = (h.headers.get('Accept-Language') or '').lower()
    for lg in LANGS:
        if al.startswith(lg):
            s['lg'] = lg
    v = c.get('mu', '')
    if v.startswith('lg-') and v[3:] in LANGS:
        s['lg'] = v[3:]
    return s


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def finish(self):
        try:
            super().finish()
        finally:
            lib.close()                 # this browser connection's thread ends: its database connection with it

    def send(self, code, body=b'', ctype='text/html; charset=utf-8', headers=None):
        body = body if isinstance(body, bytes) else body.encode()
        headers = dict(headers or {})
        if len(body) > 1400 and ctype.split(';')[0] in ('text/html', 'application/json') and 'Content-Encoding' not in headers \
                and 'gzip' in (self.headers.get('Accept-Encoding') or ''):
            body = gzip.compress(body, 5)
            headers.update({'Content-Encoding': 'gzip', 'Vary': 'Accept-Encoding'})
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def begin(self):
        u = urllib.parse.urlsplit(self.path)
        p = urllib.parse.unquote(u.path)
        if not p.startswith(P):
            raise R(302, b'', headers={'Location': P})
        REQ.s = settings(self)
        uid = cookies(self).get('mp', '')                   # the profile (as Movies' "mu")
        if not lib.q1('SELECT 1 FROM users WHERE id=?', (uid,)):
            uid = lib.ensure_user(T(REQ.s, 'listener'))
        REQ.cid = REQ.uid = uid
        return p[len(P):], {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self.handle_req(self.route)

    def do_POST(self):
        self.handle_req(self.post)

    def handle_req(self, fn):
        try:
            p, qs = self.begin()
            fn(p, qs)
        except R as r:
            self.send(r.code, r.body, r.ctype, r.headers)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            import traceback
            traceback.print_exc()
            try:
                self.send(500, 'error: %s' % escape(e))
            except Exception:
                pass

    def html(self, h):
        if h is None:
            raise R(404, page('base.html', '404', '', missing=True))
        if self.headers.get('X-Pjax') and 'id="whos"' not in h:          # the page swaps only its main part (the player keeps playing)
            m = re.search(r'<!--M-->(.*)<!--/M-->', h, re.S)
            t = re.search(r'<title>(.*?)</title>', h, re.S)
            nv = re.search(r'<body data-nav="([^"]*)"', h)
            raise R(200, json.dumps({'h': m.group(1) if m else h, 't': t.group(1) if t else '', 'n': nv.group(1) if nv else ''}),
                    'application/json', {'Cache-Control': 'no-store'})
        raise R(200, h, headers={'Cache-Control': 'no-store'})

    def jsn(self, o):
        raise R(200, json.dumps(o, ensure_ascii=False), 'application/json', {'Cache-Control': 'no-store'})

    def route(self, p, qs):
        s = REQ.s
        if p == '':
            self.html(p_home(self, s, qs))
        if p == 'who':
            self.html(p_who(self, s, qs))
        if p == 'api/use':
            uid = qs.get('u', '')
            if lib.q1('SELECT 1 FROM users WHERE id=?', (uid,)):
                raise R(303, b'', headers={'Location': P, 'Set-Cookie': 'mp=%s; Path=%s; Max-Age=315360000; SameSite=Lax' % (uid, P)})
            raise R(303, b'', headers={'Location': P + 'who'})
        if p == 'settings/browse':
            self.html(p_browse(self, s, qs))
        if p in ('albums', 'artists', 'songs', 'genres', 'search', 'settings', 'favorites', 'stats', 'playlists', 'mix'):
            self.html({'albums': p_albums, 'artists': p_artists, 'songs': p_songs, 'genres': p_genres, 'search': p_search,
                       'settings': p_settings, 'favorites': p_favorites, 'stats': p_stats, 'playlists': p_playlists, 'mix': p_mix}[p](self, s, qs))
        m = re.match(r'^playlist/(\w{12})$', p)
        if m:
            self.html(p_playlist(self, s, m.group(1), qs))
        if p == 'api/playlists':
            self.jsn([{'id': c['id'], 'name': c['name'], 'n': c['n']} for c in pl_cards(REQ.cid)])
        m = re.match(r'^album/(\w{12})$', p)
        if m:
            self.html(p_album(self, s, m.group(1)))
        m = re.match(r'^artist/(\w{10})$', p)
        if m:
            self.html(p_artist(self, s, m.group(1)))
        if p.startswith('genre/'):
            self.html(p_genre(self, s, p[6:]))
        m = re.match(r'^art/(al|ar|st|pl)/(\w{10,12})(_s)?\.jpg$', p)
        if m:
            fp = lib.art_path(m.group(1), m.group(2), bool(m.group(3)))
            if os.path.exists(fp):
                self.send_file(fp, 'image/jpeg', {'Cache-Control': 'max-age=86400'})
                return
            raise R(404, b'')
        m = re.match(r'^stream/(\w{12})$', p)
        if m:
            t = lib.q1('SELECT * FROM tracks WHERE id=?', (m.group(1),))
            if not t:
                raise R(404, b'')
            fp = lib.path_of(t['path'])
            ext = os.path.splitext(fp)[1].lower()
            if qs.get('mp3') or ext not in MIME or t['codec'] == 'alac':
                fp = transcoded(t)
                if not fp:
                    raise R(500, b'transcoding failed')
                ext = '.mp3'
            self.send_file(fp, MIME.get(ext, 'application/octet-stream'), {'Cache-Control': 'max-age=3600'})
            return
        m = re.match(r'^api/lyrics/(\w{12})$', p)
        if m:
            self.jsn(meta.lyrics(m.group(1)))
        if p == 'radio':
            self.html(p_radio(self, s, qs))
        if p == 'radio/catalog':
            self.html(p_radio_catalog(self, s, qs))
        m = re.match(r'^radio/(r[0-9a-f]{11})/stream$', p)
        if m:
            st = radio.get(m.group(1))
            if not st:
                raise R(404, b'')
            b = qs.get('b') or ''
            self.send_radio(st, qs.get('fmt') == 'mp3' or b.isdigit(), max(32, min(320, int(b))) if b.isdigit() else 192)
            return
        if p == 'api/radio/now':
            i = qs.get('id', '')
            ok = radio.is_station(i)
            self.jsn(radio_now(s, i) if ok else {'title': '', 'info': {}})
        if p == 'api/suggest':
            self.jsn(suggest(qs.get('q')))
        if p == 'api/tracks':
            self.jsn(self.tracks_for(qs))
        if p == 'api/scan':
            self.jsn({'scanning': lib.STATE['scanning'], 'done': lib.STATE['done'], 'total': lib.STATE['total']})
        if p.startswith('static/') and p[7:] in STATIC:
            b, gz, _ = STATIC[p[7:]]
            ct = 'text/css' if p.endswith('.css') else 'application/javascript'
            if 'gzip' in (self.headers.get('Accept-Encoding') or ''):
                raise R(200, gz, ct, {'Content-Encoding': 'gzip', 'Vary': 'Accept-Encoding', 'Cache-Control': 'max-age=31536000'})
            raise R(200, b, ct, {'Cache-Control': 'max-age=31536000'})
        if p == 'icon.png':
            raise R(200, ICON, 'image/png', {'Cache-Control': 'max-age=86400'})
        if p == 'favicon.png':
            raise R(200, FAVICON, 'image/png', {'Cache-Control': 'max-age=86400'})
        if p == 'api/ping':
            self.jsn({'app': 'music-library'})
        self.html(None)

    def tracks_for(self, qs):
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

    def post(self, p, qs):
        n = int(self.headers.get('Content-Length') or 0)
        if p == 'api/plcover':               # a picture sent as it is (the playlist's own cover), at most 15 MB
            pl = my_pl(qs.get('pl', ''))
            data = self.rfile.read(n) if 0 < n <= 15 * 1024 * 1024 else b''
            ok = False
            if pl and data:
                os.makedirs(os.path.dirname(lib.art_path('pl', pl['id'])), exist_ok=True)
                ok = lib.save_image(data, lib.art_path('pl', pl['id']))
            self.jsn({'ok': bool(ok)})
        body = self.rfile.read(n).decode('utf-8', 'replace') if n else ''
        f = {k: v[-1] for k, v in urllib.parse.parse_qs(body).items()}
        if p == 'api/radio':
            a = f.get('a')
            if a == 'add':                   # one station from the catalogue (its JSON) or a typed one (name + url)
                try:
                    d = json.loads(f['d']) if f.get('d') else {'name': (f.get('name') or '').strip()[:120], 'url': (f.get('url') or '').strip()}
                except ValueError:
                    raise R(400, b'')
                if not d.get('name') or not re.match(r'^https?://', d.get('url') or ''):
                    raise R(400, b'')
                i = radio.add(d)
                if f.get('back'):
                    raise R(303, b'', headers={'Location': P + 'radio'})
                self.jsn({'ok': 1, 'id': i})
            if a == 'addall':                # everything the catalogue page found
                try:
                    lst = json.loads(f.get('d') or '[]')
                except ValueError:
                    lst = []
                n = 0
                for d in lst[:100]:
                    if d.get('name') and re.match(r'^https?://', d.get('url') or ''):
                        radio.add(d)
                        n += 1
                self.jsn({'ok': 1, 'n': n})
            if a == 'del' and radio.is_station(f.get('id', '')):
                radio.remove(f['id'])
                self.jsn({'ok': 1})
            raise R(400, b'')
        if p == 'api/pl':
            pid = pl_post(f)
            if f.get('back'):               # a form on the playlist pages: back to the page
                go = P + 'playlists' if f.get('a') == 'del' or not pid else P + 'playlist/' + pid + ('?e=1' if f.get('a') in ('ren', 'rm', 'move') else '')
                raise R(303, b'', headers={'Location': go})
            self.jsn({'ok': pid is not None, 'id': pid or ''})
        if p == 'api/like':
            tid = f.get('id', '')
            if re.match(r'^\w{12}$', tid) and lib.q1('SELECT 1 FROM tracks WHERE id=?', (tid,)):
                if f.get('on') == '1':
                    lib.ex('INSERT OR REPLACE INTO likes(cid, track_id, ts) VALUES (?,?,?)', (REQ.cid, tid, time.time()))
                else:
                    lib.ex('DELETE FROM likes WHERE cid=? AND track_id=?', (REQ.cid, tid))
            self.jsn({'ok': 1})
        if p == 'api/played':
            tid = f.get('id', '')
            if re.match(r'^\w{12}$', tid) and lib.q1('SELECT 1 FROM tracks WHERE id=?', (tid,)):
                lib.ex('INSERT INTO plays(cid, track_id, ts) VALUES (?,?,?)', (REQ.cid, tid, time.time()))
            self.jsn({'ok': 1})
        if p == 'api/meta':
            if re.match(r'^\w{12}$', f.get('album', '')):
                found = meta.album_now(f['album'])
            elif re.match(r'^\w{10}$', f.get('artist', '')):
                found = meta.artist_now(f['artist'])
            else:
                raise R(400, b'')
            self.jsn({'ok': found is not None, 'found': found or []})
        if p == 'api/profile':
            a, uid, name = f.get('a'), f.get('u', ''), (f.get('name') or '').strip()[:40]
            if a == 'add' and name:
                lib.add_user(name)
            elif a == 'ren' and name:
                lib.ex('UPDATE users SET name=? WHERE id=?', (name, uid))
            elif a == 'del' and len(lib.users()) > 1:
                lib.ex('DELETE FROM users WHERE id=?', (uid,))
                lib.ex('DELETE FROM plays WHERE cid=?', (uid,))
                lib.ex('DELETE FROM likes WHERE cid=?', (uid,))
                for r in lib.q('SELECT id FROM playlists WHERE cid=?', (uid,)):
                    lib.ex('DELETE FROM pl_items WHERE pl=?', (r['id'],))
                    for small in (False, True):
                        try:
                            os.unlink(lib.art_path('pl', r['id'], small))
                        except OSError:
                            pass
                lib.ex('DELETE FROM playlists WHERE cid=?', (uid,))
            raise R(303, b'', headers={'Location': P + 'who?m=1'})
        if p == 'settings':
            hdr = {'Location': P + 'settings'}
            if f.get('lg') in LANGS:
                hdr['Set-Cookie'] = 'mu=lg-%s; Path=%s; Max-Age=315360000; SameSite=Lax' % (f['lg'], P)
            if f.get('rescan'):
                threading.Thread(target=lib.scan, daemon=True).start()
            if f.get('root'):
                path = os.path.realpath(f['root'])
                if inside(path, os.path.realpath(lib.HOST)) and os.path.isdir(path):
                    lib.set_root(path)
                    threading.Thread(target=lib.scan, daemon=True).start()
                    hdr['Location'] = P + 'settings?msg=' + urllib.parse.quote(T(REQ.s, 'root_set'))
            if f.get('meta'):
                lib.ex('UPDATE albums SET cover_try=0 WHERE cover=0')
                lib.ex('UPDATE artists SET pic_try=0 WHERE pic=0')
                lib.ex("UPDATE artists SET meta_try=0 WHERE qid=''")
                lib.ex("UPDATE albums SET mb_try=0 WHERE cover=0 OR year=0 OR genre=''")
                meta.wake()
            raise R(303, b'', headers=hdr)
        raise R(404, b'')

    def send_radio(self, st, mp3, kbps=192):
        """A station's live stream through us: as it comes (MP3 / AAC), or MP3 made by ffmpeg (other codecs, HLS, or
        ?fmt=mp3 for the network devices). Until the listener goes away."""
        proc = up = None
        try:
            if mp3 or radio.needs_mp3(st):
                proc = radio.ffmpeg_mp3(st, kbps)
                src, ct = proc.stdout, 'audio/mpeg'
            else:
                up, ct = radio.open_upstream(st)
                src = up
        except Exception:
            raise R(502, b'the station does not answer')
        self.send_response(200)
        self.send_header('Content-Type', ct)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        self.end_headers()
        if self.command == 'HEAD':
            return
        try:
            while True:
                b = src.read1(16384) if hasattr(src, 'read1') else src.read(16384)
                if not b:
                    break
                self.wfile.write(b)
        except (OSError, ValueError):
            pass
        finally:
            if proc:
                proc.kill()
                proc.wait()
            if up:
                up.close()
            self.close_connection = True

    def send_file(self, fp, ctype, extra=None):
        try:
            size = os.path.getsize(fp)
        except OSError:
            raise R(404, b'')
        a, b, code = 0, size - 1, 200
        m = re.match(r'bytes=(\d*)-(\d*)', self.headers.get('Range') or '')
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                a = int(m.group(1))
                b = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
            else:
                a = max(0, size - int(m.group(2)))
            if a >= size:
                raise R(416, b'', headers={'Content-Range': 'bytes */%d' % size})
            code = 206
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(b - a + 1))
        if code == 206:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (a, b, size))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command == 'HEAD':
            return
        with open(fp, 'rb') as fh:
            fh.seek(a)
            left = b - a + 1
            while left > 0:
                chunk = fh.read(min(1 << 18, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)


def main():
    lib.init()
    radio.init()
    lib.ON_SCAN.append(meta.wake)
    threading.Thread(target=lib.scanner_loop, daemon=True).start()
    threading.Thread(target=meta.worker, daemon=True).start()
    srv = ThreadingHTTPServer(('', PORT), H)
    srv.daemon_threads = True
    print('music: listening on', PORT)
    srv.serve_forever()


if __name__ == '__main__':
    main()
