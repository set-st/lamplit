"""What every part of the Music web app shares: paths, the static files, the templates and the page renderer, the
per-request state (REQ), the R "answer" exception and the helpers that shape tracks, albums and artists for them."""
import gzip, hashlib, json, os, re, threading, time
import jinja2
import lib, radio
from texts import T

P = '/music/'
COOKIE_AGE = 315360000                              # the cookies (profile, language) last ten years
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


NAV = (('home', ''), ('artists', 'artists'), ('albums', 'albums'), ('songs', 'songs'), ('genres', 'genres'), ('pls', 'playlists'),
       ('radio', 'radio'), ('stats', 'stats'))


def page(tpl, title, nav, **ctx):
    s = REQ.s
    me = lib.q1('SELECT * FROM users WHERE id=?', (REQ.uid,))
    liked = [r['track_id'] for r in lib.q('SELECT track_id FROM likes WHERE cid=?', (REQ.uid,))]
    return ENV.get_template(tpl).render(title=title, nav=nav, lg=s['lg'], s=s, nav_items=NAV, me=avatar(me), uid=REQ.uid,
                                        liked=liked, **ctx)


def html(h, body):
    """Answer a page: 404 for None; with X-Pjax only its main part, the title and the nav item as JSON."""
    if body is None:
        raise R(404, page('base.html', '404', '', missing=True))
    if h.headers.get('X-Pjax') and 'id="whos"' not in body:          # the page swaps only its main part (the player keeps playing)
        m = re.search(r'<!--M-->(.*)<!--/M-->', body, re.S)
        t = re.search(r'<title>(.*?)</title>', body, re.S)
        nv = re.search(r'<body data-nav="([^"]*)"', body)
        raise R(200, json.dumps({'h': m.group(1) if m else body, 't': t.group(1) if t else '', 'n': nv.group(1) if nv else ''}),
                'application/json', {'Cache-Control': 'no-store'})
    raise R(200, body, headers={'Cache-Control': 'no-store'})


def jsn(o):
    raise R(200, json.dumps(o, ensure_ascii=False), 'application/json', {'Cache-Control': 'no-store'})


def frag(kind, ctx):
    """The next page of a long list (albums, artists, songs), added to the one shown."""
    raise R(200, ENV.get_template('parts/frag.html').render(kind=kind, **ctx), headers={'Cache-Control': 'no-store'})


# ---------------------------------------------------------------- data for the pages
CODEC = {'easymp3': 'MP3', 'mp3': 'MP3', 'mp4': 'AAC', 'm4a': 'AAC', 'aac': 'AAC', 'alac': 'ALAC', 'flac': 'FLAC',
         'oggvorbis': 'Ogg Vorbis', 'ogg': 'Ogg', 'oggopus': 'Opus', 'opus': 'Opus', 'wave': 'WAV', 'wav': 'WAV', 'asf': 'WMA',
         'wma': 'WMA', 'monkeysaudio': 'APE', 'ape': 'APE', 'wavpack': 'WavPack', 'wv': 'WavPack'}     # mutagen's names → usual ones
TRACK_COLS = 'id, path, title, artist, artist_id, album, album_id, dur, codec, bitrate, track, disc, year'
TRACK_COLS_T = ', '.join('t.' + c.strip() for c in TRACK_COLS.split(','))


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


class Row(dict):
    """A dict that answers .keys() and [] like sqlite3.Row (the templates and tjson take both)."""


def station_row(st, pos=None):
    """A station in the shape of a track row (title, artist…), live=1."""
    return Row(id=st['id'], path='', title=st['name'], artist=' · '.join(x for x in (st['tags'], st['country']) if x), artist_id='',
               album='', album_id='', dur=0, codec='', track=0, disc=0, year=0, pos=pos, live=1, icon=st['icon'], name=st['name'],
               tags=st['tags'], country=st['country'], codec_s=st['codec'], bitrate=st['bitrate'])


def tracks_by_ids(ids):
    """{id: track row} for these ids."""
    return {r['id']: r for r in lib.q('SELECT %s FROM tracks WHERE id IN (%s)' % (TRACK_COLS, ','.join('?' * len(ids))), ids)} if ids else {}


def genre_split(g):
    return [x.strip() for x in re.split(r'[/\\;,|]+', g or '') if x.strip()]


def offset(qs):
    try:
        return max(0, int(qs.get('o', '0')))
    except ValueError:
        return 0


def ago(s, ts):
    """'5 min ago' in the interface language."""
    d = max(0, time.time() - ts)
    if d < 90:
        return T(s, 'just_now')
    for sec, key in ((86400, 'ago_d'), (3600, 'ago_h'), (60, 'ago_m')):
        if d >= sec:
            return T(s, key) % int(d // sec)


def inside(path, base):
    rp = os.path.realpath(path)
    return rp == base or rp.startswith(base.rstrip('/') + '/')


def natkey(x):
    return [int(p) if p.isdigit() else p.casefold() for p in re.split(r'(\d+)', x)]


def drop_pl_art(pid):
    """A playlist's own cover (both sizes), if it has one."""
    for small in (False, True):
        try:
            os.unlink(lib.art_path('pl', pid, small))
        except OSError:
            pass
