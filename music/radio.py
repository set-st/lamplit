"""Online radio: the stations of the library (table stations, shared by the profiles, as the songs), the catalogue to
add them from (radio-browser.info: an open catalogue of ~50 000 stations, no key), the stream through this server and
what plays now (the stream's ICY title).
- The stream goes through us (/music/radio/<id>/stream): an https page can play an http station, old Safari gets
  MP3/AAC as they are, other codecs (Ogg, Opus, FLAC, HLS) come as MP3 made by ffmpeg (?fmt=mp3 always does that:
  the network devices ask for it).
- A station's id is 'r' + 11 hex digits, the same length as a song's (12), so playlists hold both."""
import ipaddress, json, os, re, socket, subprocess, threading, time, urllib.error, urllib.parse, urllib.request
import lib

UA = 'home-music-library/1.0 (self-hosted)'
SERVERS = ['https://de1.api.radio-browser.info', 'https://fi1.api.radio-browser.info', 'https://at1.api.radio-browser.info']
PASS = ('MP3', 'AAC', 'AAC+')                     # codecs every browser (iOS 8 too) plays as they come
COLS = 'id, uuid, name, url, homepage, favicon, tags, country, cc, codec, bitrate, hls, icon, added'
HTTP = re.compile(r'^https?://', re.I)


def warn(*a):
    print('music: warning:', *a, flush=True)


# ---------------------------------------------------------------- where we may connect (a station's address is anyone's text)
def _addr_ok(host, port, lan):
    """Every address host resolves to is allowed: never this machine or link-local (169.254…, cloud metadata), the
    home network's ones only when lan (a station may well be on the LAN, a station's icon may not)."""
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split('%')[0])
        ip = getattr(ip, 'ipv4_mapped', None) or ip
        if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast:
            return False
        if not lan and not ip.is_global:
            return False
    return bool(infos)


def check_url(url, lan):
    """url itself when it is http(s) and its host is allowed (_addr_ok), else ValueError."""
    if not HTTP.match(url or ''):
        raise ValueError('not an http(s) address: %r' % (url or '')[:200])
    u = urllib.parse.urlsplit(url)
    try:
        ok = bool(u.hostname) and _addr_ok(u.hostname, u.port or (443 if u.scheme.lower() == 'https' else 80), lan)
    except (OSError, ValueError) as e:
        raise ValueError('cannot resolve %s: %s' % (u.hostname, e))
    if not ok:
        raise ValueError('address not allowed: %s' % url[:200])
    return url


class _Redirects(urllib.request.HTTPRedirectHandler):
    """Redirects are checked as the first address was."""
    def __init__(self, lan):
        self.lan = lan

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            check_url(newurl, self.lan)
        except ValueError as e:
            raise urllib.error.HTTPError(newurl, code, 'redirect refused: %s' % e, headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, lan, timeout, headers=None):
    """urlopen for addresses from outside: http(s) only (no file:, ftp:, data:), the address and every redirect checked."""
    check_url(url, lan)
    o = urllib.request.OpenerDirector()
    for h in (urllib.request.UnknownHandler(), urllib.request.HTTPHandler(), urllib.request.HTTPSHandler(), _Redirects(lan),
              urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor()):
        o.add_handler(h)
    return o.open(urllib.request.Request(url, headers={'User-Agent': UA, **(headers or {})}), timeout=timeout)


def init():
    lib.con().executescript('''
    CREATE TABLE IF NOT EXISTS stations(id TEXT PRIMARY KEY, uuid TEXT, name TEXT, url TEXT, homepage TEXT, favicon TEXT,
        tags TEXT, country TEXT, cc TEXT, codec TEXT, bitrate INTEGER, hls INTEGER, icon INTEGER DEFAULT 0, added REAL);
    ''')


def is_station(i):
    return bool(i) and len(i) == 12 and i[0] == 'r'


def sid(key):
    return 'r' + lib.hid(key, 11)


SEEN = {}            # stations the catalogue page showed lately: they can be listened to before being added


def get(i):
    r = lib.q1('SELECT %s FROM stations WHERE id=?' % COLS, (i,))
    if r is None and i in SEEN:
        d = SEEN[i]
        r = dict(d, id=i, icon=0, added=0, codec=(d.get('codec') or '').upper())
    return r


# ---------------------------------------------------------------- the catalogue (radio-browser.info)
def api(path, params=None):
    q = ('?' + urllib.parse.urlencode(params)) if params else ''
    err = None
    for s in SERVERS:
        try:
            r = urllib.request.Request(s + path + q, headers={'User-Agent': UA})
            with urllib.request.urlopen(r, timeout=12) as x:
                return json.loads(x.read().decode('utf-8'))
        except Exception as e:
            err = e
    raise err


def search(q='', tag='', cc='', lang='', order='votes', limit=60, offset=0):
    p = {'hidebroken': 'true', 'order': order, 'reverse': 'true', 'limit': limit, 'offset': offset}
    if q:
        p['name'] = q
    if tag:
        p['tag'] = tag
    if cc:
        p['countrycode'] = cc
    if lang:
        p['language'] = lang
    out = []
    for d in api('/json/stations/search', p):
        url = d.get('url_resolved') or d.get('url') or ''
        if not url.startswith('http'):
            continue
        out.append({'uuid': d.get('stationuuid', ''), 'name': (d.get('name') or '').strip()[:120], 'url': url,
                    'homepage': d.get('homepage') or '', 'favicon': d.get('favicon') or '',
                    'tags': ', '.join([t for t in (d.get('tags') or '').split(',') if t][:4]), 'country': d.get('country') or '',
                    'cc': d.get('countrycode') or '', 'codec': d.get('codec') or '', 'bitrate': int(d.get('bitrate') or 0),
                    'hls': int(d.get('hls') or 0), 'votes': int(d.get('votes') or 0)})
    if len(SEEN) > 5000:
        SEEN.clear()
    for d in out:
        SEEN[sid(d['uuid'] or d['url'])] = d
    return out


_cache = {}


def cached(key, fn, ttl=86400):
    c = _cache.get(key)
    if c and time.time() - c[0] < ttl:
        return c[1]
    v = fn()
    _cache[key] = (time.time(), v)
    return v


def tags():
    return cached('tags', lambda: [t['name'] for t in api('/json/tags', {'order': 'stationcount', 'reverse': 'true', 'limit': 40,
                                                                          'hidebroken': 'true'}) if len(t['name']) < 25])


def countries():
    return cached('cc', lambda: [(c['iso_3166_1'], c['name'], c['stationcount']) for c in
                                 api('/json/countries', {'order': 'stationcount', 'reverse': 'true', 'hidebroken': 'true'})
                                 if c.get('iso_3166_1') and c['stationcount'] >= 20])


# ---------------------------------------------------------------- the library's stations
def add(d):
    """A station from the catalogue (or typed by hand: name + url) into the library; its id."""
    if not HTTP.match(d.get('url') or ''):
        raise ValueError('a station needs an http(s) address')
    fav = d.get('favicon') or ''
    fav = fav if HTTP.match(fav) else ''         # file:, ftp: and the like are never fetched
    i = sid(d.get('uuid') or d['url'])
    lib.ex('INSERT OR IGNORE INTO stations(id, uuid, name, url, homepage, favicon, tags, country, cc, codec, bitrate, hls, icon, added) '
           'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0,?)',
           (i, d.get('uuid', ''), d['name'], d['url'], d.get('homepage', ''), fav, d.get('tags', ''),
            d.get('country', ''), d.get('cc', ''), (d.get('codec') or '').upper(), int(d.get('bitrate') or 0), int(d.get('hls') or 0),
            time.time()))
    if fav:
        threading.Thread(target=fetch_icon, args=(i, fav), daemon=True).start()
    return i


def fetch_icon(i, url):
    """The station's icon: from the internet only (never this machine or the home network)."""
    try:
        with fetch(url, False, 15) as x:
            data = x.read(2_000_000)
        os.makedirs(os.path.dirname(lib.art_path('st', i)), exist_ok=True)
        if lib.save_image(data, lib.art_path('st', i), 300):
            lib.ex('UPDATE stations SET icon=1 WHERE id=?', (i,))
        else:
            warn('the icon of station %s (%s) is not a picture' % (i, url))
    except Exception as e:
        warn('the icon of station %s (%s) failed: %r' % (i, url, e))


def remove(i):
    lib.ex('DELETE FROM stations WHERE id=?', (i,))
    lib.ex('DELETE FROM pl_items WHERE track_id=?', (i,))
    for small in (False, True):
        try:
            os.unlink(lib.art_path('st', i, small))
        except OSError:
            pass


def tj(r):
    """A station as the player's queue item: live, no length."""
    cs = r['codec_s'] if 'codec_s' in r.keys() else r['codec']
    q = ' · '.join(x for x in (cs or '', '%d kbps' % r['bitrate'] if r['bitrate'] else '') if x)
    return {'i': r['id'], 't': r['name'], 'a': ' · '.join(x for x in (r['tags'], r['country']) if x), 'r': '', 'l': '',
            'b': '', 'd': 0, 'x': 0, 'live': 1, 'q': q}


# ---------------------------------------------------------------- the stream
def resolve(url):
    """The stream's address: a playlist link (.pls / .m3u) gives the stream inside it. ValueError when the address (or
    the one in the playlist) is not http(s) or is this machine / link-local (check_url; the home network is fine)."""
    check_url(url, True)
    low = url.lower().split('?')[0]
    if low.endswith(('.pls', '.m3u')) and not low.endswith('.m3u8'):
        try:
            with fetch(url, True, 10) as x:
                txt = x.read(65536).decode('utf-8', 'replace')
        except Exception as e:
            warn('the playlist %s failed: %r' % (url, e))
            return url
        m = re.search(r'(https?://\S+)', txt)
        if m:
            return check_url(m.group(1), True)
    return url


def needs_mp3(st):
    return (st['codec'] or '').upper() not in PASS or st['hls'] or '.m3u8' in st['url'].lower()


def open_upstream(st):
    """(response, content type) of the station's stream as it comes (no metadata in it)."""
    x = fetch(resolve(st['url']), True, 15, {'Icy-MetaData': '0'})
    ct = x.headers.get('Content-Type') or 'audio/mpeg'
    if not ct.startswith('audio/'):
        ct = 'audio/aac' if 'AAC' in (st['codec'] or '').upper() else 'audio/mpeg'
    return x, ct


FF_PROTOCOLS = 'http,https,tcp,tls,crypto'       # what ffmpeg may open for a station (HLS segments too): no file, no pipe


def ffmpeg_mp3(st, kbps=192):
    return subprocess.Popen(['ffmpeg', '-nostdin', '-v', 'error', '-reconnect', '1', '-reconnect_streamed', '1',
                             '-reconnect_delay_max', '5', '-user_agent', UA, '-protocol_whitelist', FF_PROTOCOLS,
                             '-i', resolve(st['url']), '-vn',
                             '-c:a', 'libmp3lame', '-b:a', '%dk' % kbps, '-f', 'mp3', '-'],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------- what plays now (the ICY title)
_now = {}
_info = {}
_hist = {}                                         # station → [(when, title)], newest first, while the app runs


def _hdr(h, k):
    """A header as the station meant it: http.client reads them as Latin-1, most stations send UTF-8."""
    v = (h.get(k) or '').strip()
    try:
        return v.encode('latin-1').decode('utf-8')
    except (UnicodeEncodeError, UnicodeDecodeError):
        return v


_JUNK = ('default genre', 'description', 'radio name', 'unspecified', 'n/a')


def stream_info(st, h):
    """What the stream says about itself (ICY / Icecast headers), else the catalogue: codec, kbps, Hz, channels, genre,
    description."""
    ai = dict(kv.split('=', 1) for kv in (h.get('ice-audio-info') or '').split(';') if '=' in kv)
    ct = (h.get('Content-Type') or '').lower()
    codec = {'audio/mpeg': 'MP3', 'audio/aac': 'AAC', 'audio/aacp': 'AAC+', 'audio/ogg': 'Ogg', 'application/ogg': 'Ogg',
             'audio/flac': 'FLAC', 'audio/opus': 'Opus'}.get(ct.split(';')[0], st['codec'] or '')
    num = lambda *v: next((int(x) for x in v if x and str(x).split(',')[0].isdigit()), 0)
    return {'codec': codec, 'kbps': num((h.get('icy-br') or '').split(',')[0], ai.get('ice-bitrate'), ai.get('bitrate'), st['bitrate']),
            'hz': num(h.get('icy-sr'), h.get('icy-samplerate'), ai.get('ice-samplerate'), ai.get('samplerate')),
            'ch': num(ai.get('ice-channels'), ai.get('channels')),
            'genre': '' if _hdr(h, 'icy-genre').lower() in _JUNK else _hdr(h, 'icy-genre')[:60],
            'desc': '' if _hdr(h, 'icy-description').lower() in _JUNK else _hdr(h, 'icy-description')[:120],
            'name': _hdr(h, 'icy-name')}


def now(i):
    """The stream's current title ("Artist - Song") and what the stream is (stream_info), asked at most every 15 s:
    read up to the first metadata block."""
    c = _now.get(i)
    if c and time.time() - c[0] < 15:
        return c[1]
    st = get(i)
    title = ''
    if st and not st['hls']:
        try:
            with fetch(resolve(st['url']), True, 8, {'Icy-MetaData': '1'}) as x:
                _info[i] = stream_info(st, x.headers)
                n = int(x.headers.get('icy-metaint') or 0)
                if n and n < 200000:
                    x.read(n)
                    ln = x.read(1)
                    if ln:
                        raw = x.read(ln[0] * 16).rstrip(b'\0')
                        try:
                            meta = raw.decode('utf-8')
                        except UnicodeDecodeError:
                            meta = raw.decode('cp1251', 'replace')
                        m = re.search(r"StreamTitle='(.*?)';", meta)
                        title = m.group(1).strip() if m else ''
        except Exception:
            title = c[1] if c else ''
    if title and st and title.lower() in (st['name'].lower(), (_info.get(i) or {}).get('name', '').lower()):
        title = ''                                   # some stations put just their own name there
    _now[i] = (time.time(), title)
    h = _hist.setdefault(i, [])
    if title and (not h or h[0][1] != title):
        h.insert(0, (time.time(), title))
        del h[20:]
    return title


def split(title):
    """'Artist - Song' → (artist, song); otherwise ('', title)."""
    for sep in (' - ', ' – ', ' — '):
        if sep in title:
            a, b = title.split(sep, 1)
            if a.strip() and b.strip():
                return a.strip(), b.strip()
    return '', title
