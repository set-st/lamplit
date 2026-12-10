"""Local movie and TV library for any browser (down to iOS 8 Safari): folders with preview frames,
direct play when the browser can, on-demand HLS transcoding otherwise, and "open in an external player"."""
import gzip, json, os, re, signal, threading, time, urllib.parse
from markupsafe import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import colls, episodes, lib, meta, people, play, web
from texts import T
from ui import P, settings, settings_cookie, db, REQ, pick_user, POS, FAN, FAN_DEG, PREFS, R, settings_valid
from pages.files import p_files, trs_block, p_new, p_dir
from pages.collections import p_colls, p_colls_find, p_coll
from pages.watch import share_thumb, ensure_probed, p_watch, p_ep_tr
from pages.catalog import p_search, p_series, p_catalog_page, p_genre, p_genres, p_years, suggest as catalog_suggest
from pages.persons import p_person, p_person_tr, p_people
from pages.edit import cands_json, p_edit
from pages.settings import APK, APK_VER, clean_tails, p_settings, inside, p_browse
from pages.profiles import p_who, activity_html


PORT = int(os.environ.get('PORT', '8096'))
HERE = os.path.dirname(os.path.abspath(__file__))


MIME = {'.mp4': 'video/mp4', '.m4v': 'video/mp4', '.mov': 'video/mp4', '.webm': 'video/webm', '.mkv': 'video/x-matroska',
        '.ogv': 'video/ogg', '.avi': 'video/x-msvideo', '.ts': 'video/mp2t', '.m2ts': 'video/mp2t', '.wmv': 'video/x-ms-wmv',
        '.mpg': 'video/mpeg', '.mpeg': 'video/mpeg', '.flv': 'video/x-flv', '.3gp': 'video/3gpp'}


# ================================================================ HTTP
STATIC = {}
for _n, _p in (('icon.png', os.path.join(HERE, 'icon.png')), ('favicon.png', os.path.join(HERE, 'favicon.png')), ('hls.min.js', os.environ.get('HLSJS', '/vendor/hls.min.js'))):
    try:
        STATIC[_n] = open(_p, 'rb').read()
    except OSError:
        pass
HLSJS_GZ = gzip.compress(STATIC['hls.min.js'], 9) if 'hls.min.js' in STATIC else None
PLACEHOLDER = (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 90"><rect width="160" height="90" fill="#222"/>'
               b'<path d="M70 32l24 13-24 13z" fill="#444"/></svg>')


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def send(self, code, body=b'', ctype='text/html; charset=utf-8', headers=None):
        body = body if isinstance(body, bytes) else body.encode()
        headers = dict(headers or {})
        # pages and JSON go gzipped to browsers that ask (all do, iOS 8 Safari too): a catalogue page shrinks several times
        if len(body) > 1400 and ctype.split(';')[0] in ('text/html', 'application/json') and 'Content-Encoding' not in headers \
                and 'gzip' in (self.headers.get('Accept-Encoding') or ''):
            body = gzip.compress(body, 5)
            headers.update({'Content-Encoding': 'gzip', 'Vary': 'Accept-Encoding'})
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def begin(self):
        REQ.uid = pick_user(self)
        u = urllib.parse.urlsplit(self.path)
        p = urllib.parse.unquote(u.path)
        if not p.startswith(P):
            raise R(302, b'', headers={'Location': P})
        return p[len(P):], {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            p, qs = self.begin()
            self.route(p, qs)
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
            raise R(404, 'not found')
        raise R(200, h, headers={'Cache-Control': 'no-store'})

    def route(self, p, qs):
        s = settings(self)
        REQ.s = s          # for t() in the templates
        if p == '':
            self.html(p_catalog_page(self, s, qs, ''))
        if p == 'files':
            self.html(p_files(self, s, qs))
        if p.startswith('d/'):
            self.html(p_dir(self, s, p[2:].strip('/')))
        if p == 'search':
            self.html(p_search(self, s, qs))
        if p == 'api/suggest':
            raise R(200, json.dumps(catalog_suggest(s, qs.get('q', '')), ensure_ascii=False), 'application/json',
                    {'Cache-Control': 'no-store'})
        if p == 'new':
            self.html(p_new(self, s, qs))
        m = re.match(r'^watch/(\w{12})$', p)
        if m:
            self.html(p_watch(self, s, m.group(1), qs))
        if p == 'settings':
            self.html(p_settings(self, s, qs))
        m = re.match(r'^edit/(\w{12})$', p)
        if m:
            self.html(p_edit(self, s, m.group(1), qs))
        m = re.match(r'^ep/(\w{12})/tr$', p)
        if m:
            self.html(p_ep_tr(self, s, m.group(1), qs))
        m = re.match(r'^person/(\d+)/tr$', p)
        if m:
            self.html(p_person_tr(self, s, int(m.group(1)), qs))
        m = re.match(r'^person/(\d+)$', p)
        if m:
            self.html(p_person(self, s, int(m.group(1)), qs))
        if p.startswith('genre/'):
            self.html(p_genre(self, s, p[6:], qs))
        if p == 'series':
            self.html(p_series(self, s, qs))
        if p == 'catalog':
            self.html(p_catalog_page(self, s, qs))
        if p == 'people':
            self.html(p_people(self, s, qs))
        if p == 'colls':
            self.html(p_colls(self, s, qs))
        if p == 'colls/find':
            self.html(p_colls_find(self, s, qs))
        m = re.match(r'^coll/(\d+)$', p)
        if m:
            self.html(p_coll(self, s, int(m.group(1)), qs))
        if p == 'genres':
            self.html(p_genres(self, s, qs))
        if p == 'years':
            self.html(p_years(self, s, qs))
        if p == 'api/tmdb_search':
            try:
                y = int(qs.get('y') or 0)
            except ValueError:
                y = 0
            try:
                items = meta.search((qs.get('q') or '').strip(), y, qs.get('k', 'movie'), s['lg'])
            except meta.TmdbError as e:
                raise R(502, json.dumps({'err': str(e)}), 'application/json')
            raise R(200, json.dumps({'items': items}), 'application/json')
        if p == 'api/tmdb_get':
            try:
                d = meta.details(qs.get('k', 'movie'), int(qs.get('id') or 0), s['lg'], int(qs.get('s') or 0) if (qs.get('s') or '').isdigit() else 0,
                                 int(qs.get('e') or 0) if (qs.get('e') or '').isdigit() else 0)
            except meta.TmdbError as e:
                raise R(502, json.dumps({'err': str(e)}), 'application/json')
            raise R(200, json.dumps(d), 'application/json')
        if p == 'settings/browse':
            self.html(p_browse(self, s, qs))
        if p == 'who':
            self.html(p_who(self, s, qs))
        if p == 'api/use':
            uid = qs.get('u', '')
            if uid in db.idx['users']:
                raise R(303, b'', headers={'Location': P, 'Set-Cookie': 'mu=%s; Path=%s; Max-Age=315360000; SameSite=Lax' % (uid, P)})
            raise R(303, b'', headers={'Location': P + 'who'})
        m = re.match(r'^th/(\w{12})\.jpg$', p)
        if m:
            fp = lib.thumb_path(m.group(1))
            if os.path.exists(fp):
                raise R(200, open(fp, 'rb').read(), 'image/jpeg', {'Cache-Control': 'max-age=2592000'})
            raise R(200, PLACEHOLDER, 'image/svg+xml', {'Cache-Control': 'no-store'})
        m = re.match(r'^thc/(\w{12})/(\d+)-(\d+)\.jpg$', p)
        if m:
            fp = lib.cand_path(m.group(1), int(m.group(2)), int(m.group(3)))
            if os.path.exists(fp):
                raise R(200, open(fp, 'rb').read(), 'image/jpeg', {'Cache-Control': 'max-age=3600'})
            raise R(404, 'no frame')
        if p == 'api/cands':
            raise R(200, cands_json(qs.get('id', '')), 'application/json')
        if p == 'api/thumbs':
            ids = [x for x in qs.get('ids', '').split(',') if re.match(r'^\w{12}$', x)][:200]
            rows = lib.q('SELECT id,thumb_t FROM files WHERE thumb=1 AND id IN (%s)' % ','.join('?' * len(ids)), ids) if ids else []
            raise R(200, json.dumps({r['id']: int(r['thumb_t'] * 10) for r in rows}), 'application/json')
        if p == 'api/trs':
            ids, html_ = trs_block(s)
            raise R(200, json.dumps({'ids': ','.join(ids), 'html': html_}), 'application/json')
        if p == 'api/ping':           # older builds of the Android app check a server address with this
            # with the version of the Android app the server offers (their settings screen shows "Update to …")
            try:
                apk = open(APK_VER).read().strip() if os.path.exists(APK) else ''
            except OSError:
                apk = ''
            raise R(200, json.dumps({'app': 'media-library', 'apk': apk}), 'application/json')
        if p == 'api/activity':
            n = len(play.activity()) + (1 if lib.busy() else 0)
            raise R(200, json.dumps({'n': n, 'html': activity_html(s), 'ids': sorted(play.busy_ids())}), 'application/json')
        m = re.match(r'^hls/(\w{12})/(\d{3,4})/a(\d+)/(?:(\w{1,16})/)?(index\.m3u8|s(\d{5})\.ts)$', p)
        if m:
            self.hls(m)
        m = re.match(r'^f/(\w{12})(/.*)?$', p)
        if m:
            f = lib.q1('SELECT * FROM files WHERE id=?', (m.group(1),))
            if not f:
                raise R(404, 'not found')
            ext = os.path.splitext(f['name'])[1].lower()
            lib.quiet()
            extra = {'Content-Disposition': "attachment; filename*=UTF-8''%s" % urllib.parse.quote(f['name'])} if qs.get('dl') else {}
            return self.send_file(lib.abspath(f['path']), MIME.get(ext, 'application/octet-stream'), extra)
        m = re.match(r'^cmp/(\w{12})/a(\d+)/[^/]*\.ts$', p)
        if m:                                   # "In a player (compatible)": one continuous remuxed stream
            f = lib.q1('SELECT * FROM files WHERE id=?', (m.group(1),))
            if not f:
                raise R(404, 'not found')
            return self.send_compat(f, int(m.group(2)))
        m = re.match(r'^m3u/(\w{12})\.m3u$', p)
        if m:
            f = lib.q1('SELECT * FROM files WHERE id=?', (m.group(1),))
            if not f:
                raise R(404, 'not found')
            host = self.headers.get('Host') or 'localhost'
            sch = 'https' if self.headers.get('X-Forwarded-Proto') == 'https' else 'http'     # nginx says how the page came
            url = '%s://%s%sf/%s/%s' % (sch, host, P, f['id'], urllib.parse.quote(f['name']))
            cm = re.match(r'^(\d+)$', qs.get('c', ''))   # "compatible": the remuxed stream of that audio track
            if cm:
                url = '%s://%s%scmp/%s/a%s/%s.ts' % (sch, host, P, f['id'], cm.group(1), urllib.parse.quote(f['id']))
            body = '#EXTM3U\n#EXTINF:%d,%s\n%s\n' % (int(f['dur']), lib.title_of(f['name']), url)
            raise R(200, body.encode(), 'audio/x-mpegurl', {'Content-Disposition': "attachment; filename*=UTF-8''%s.m3u" % urllib.parse.quote(lib.title_of(f['name']))})
        m = re.match(r'^sub/(\w{12})/([\w]+)\.vtt$', p)
        if m:
            f = lib.q1('SELECT * FROM files WHERE id=?', (m.group(1),))
            fp = play.subtitle(f, m.group(2)) if f else None
            if not fp:
                raise R(404, 'not found')
            raise R(200, open(fp, 'rb').read(), 'text/vtt; charset=utf-8')
        if p == 'hls.min.js' and HLSJS_GZ:
            if 'gzip' in (self.headers.get('Accept-Encoding') or ''):
                raise R(200, HLSJS_GZ, 'application/javascript', {'Content-Encoding': 'gzip', 'Cache-Control': 'max-age=604800'})
            raise R(200, STATIC['hls.min.js'], 'application/javascript', {'Cache-Control': 'max-age=604800'})
        m = re.match(r'^art/(poster|backdrop|profile)/([\w.-]+\.(?:jpg|jpeg|png|webp))$', p)
        if m:
            fp = meta.art_file(m.group(1), '/' + m.group(2))
            if not os.path.exists(fp):
                raise R(404, 'not found')
            raise R(200, open(fp, 'rb').read(), 'image/png' if fp.endswith('.png') else 'image/jpeg', {'Cache-Control': 'max-age=2592000'})
        if p == 'app.apk' and os.path.exists(APK):
            raise R(200, open(APK, 'rb').read(), 'application/vnd.android.package-archive',
                    {'Content-Disposition': 'attachment; filename="movies-app.apk"', 'Cache-Control': 'no-cache'})
        m = re.match(r'^static/([\w.-]+)$', p)
        if m and m.group(1) in web.STATIC:      # styles and scripts: the URL carries their hash, so they are cached for good
            b, gz, _ = web.STATIC[m.group(1)]
            hd = {'Cache-Control': 'public, max-age=31536000', 'Vary': 'Accept-Encoding'}
            if 'gzip' in (self.headers.get('Accept-Encoding') or ''):
                b, hd['Content-Encoding'] = gz, 'gzip'
            raise R(200, b, web.CTYPE.get(os.path.splitext(m.group(1))[1], 'application/octet-stream'), hd)
        if p in ('icon.png', 'favicon.png') and p in STATIC:      # home screen (dark square) / tab (transparent corners)
            raise R(200, STATIC[p], 'image/png', {'Cache-Control': 'max-age=604800'})
        raise R(404, 'not found')

    def hls(self, m):
        f = ensure_probed(lib.q1('SELECT * FROM files WHERE id=?', (m.group(1),)))
        q = int(m.group(2))
        if not f or not f['dur'] or q not in play.qualities(f):
            raise R(404, 'not found')
        a = int(m.group(3))
        if m.group(5) == 'index.m3u8':
            raise R(200, play.playlist(f).encode(), 'application/vnd.apple.mpegurl', {'Cache-Control': 'no-cache'})
        k = int(m.group(6))
        lib.quiet()
        if k >= play.nsegs(f['dur']):
            raise R(404, 'not found')
        fp = play.job(f, q, a, m.group(4) or '-').get(k)      # one job per player tab
        if not fp:
            raise R(503, 'segment not ready', 'text/plain', {'Retry-After': '2'})
        self.send_file(fp, 'video/mp2t')

    def send_compat(self, f, a):
        """The whole film as one MPEG-TS of an estimated size. A Range request is turned into a time (offset / size
        x duration) and ffmpeg starts there with the real timestamps (-copyts), so players can seek: they jump by
        bytes and check the timestamps they land on."""
        size, dur = play.compat_size(f), max(1.0, f['dur'] or 1.0)
        a0, b0, code = 0, size - 1, 200
        m = re.match(r'bytes=(\d*)-(\d*)', self.headers.get('Range') or '')
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                a0 = int(m.group(1))
                b0 = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
            else:
                a0 = max(0, size - int(m.group(2)))
            if a0 >= size:
                raise R(416, b'', headers={'Content-Range': 'bytes */%d' % size})
            code = 206
        self.send_response(code)
        self.send_header('Content-Type', 'video/mp2t')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(b0 - a0 + 1))
        if code == 206:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (a0, b0, size))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if self.command == 'HEAD':
            return
        self.close_connection = True            # a short stream (the size is only an estimate) must end the connection
        st = play.compat_stream(f, a, a0, size)
        pos, left = a0, b0 - a0 + 1
        try:
            while left > 0:
                chunk = st.read(pos, min(1 << 16, left))
                if not chunk:                   # end of the film, or this part has left the window
                    break
                self.wfile.write(chunk)
                pos += len(chunk)
                left -= len(chunk)
                lib.quiet()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass                                # the player closed it (stop, seek, back)

    def send_file(self, fp, ctype, extra=None):
        try:
            size = os.path.getsize(fp)
        except OSError:
            raise R(404, 'not found')
        rng = self.headers.get('Range')
        a, b, code = 0, size - 1, 200
        m = re.match(r'bytes=(\d*)-(\d*)', rng or '')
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
                chunk = fh.read(min(1 << 20, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)
                lib.quiet()

    def do_POST(self):
        try:
            p, qs = self.begin()
            n = int(self.headers.get('Content-Length') or 0)
            raw = self.rfile.read(n) if n else b''
            f = {k: v[-1] for k, v in urllib.parse.parse_qs(raw.decode('utf-8', 'replace'), keep_blank_values=True).items()}
            self.post(p, f)
        except R as r:
            self.send(r.code, r.body, r.ctype, r.headers)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.send(500, 'error: %s' % escape(e))

    def post(self, p, f):
        s = settings(self)
        REQ.s = s
        ok = R(200, b'ok', 'text/plain')
        if p == 'api/stop':
            i, ss = f.get('id', ''), f.get('s', '')
            if re.match(r'^\w{12}$', i) and re.match(r'^[a-z0-9]{1,16}$', ss):
                play.stop(i, ss)
            raise R(204, b'')
        if p == 'api/pos':
            i = f.get('id', '')
            if re.match(r'^\w{12}$', i):
                with db.lock:
                    pos = POS()
                    e = pos.setdefault(i, {})
                    e.update(p=int(float(f.get('p') or 0)), d=int(float(f.get('d') or 0)), t=time.time())
                    if f.get('w') == '1' or (e['d'] and e['p'] >= e['d'] * 0.93):
                        e['w'] = 1
                    elif e.get('w') and e['p'] < e['d'] * 0.5 and e['p'] > 30:
                        e.pop('w', None)      # watching it again
                    db.dirty.add(REQ.uid)
            raise ok
        if p == 'api/watched':
            i = f.get('id', '')
            with db.lock:
                if f.get('w') == '1':
                    POS()[i] = {'p': 0, 'd': int(float(f.get('d') or 0)), 't': time.time(), 'w': 1}
                else:
                    POS().pop(i, None)
                db.dirty.add(REQ.uid)
            raise ok
        if p == 'api/set':
            for k in ('q', 'ap'):
                if k in f:
                    s[k] = f[k]
            raise R(200, b'ok', 'text/plain', {'Set-Cookie': settings_cookie(settings_valid(s))})
        if p == 'api/page_n':             # this profile's tiles before "Show more"; empty: the defaults
            v = (f.get('page_n') or '').strip()
            with db.lock:
                pr = PREFS()
                if v.isdigit():
                    pr['page_n'] = max(6, min(200, int(v)))
                else:
                    pr.pop('page_n', None)
                db.dirty.add(REQ.uid)
            raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(T(s, 'saved'))})
        if p == 'api/prefs':
            def num(k, lo, hi, dflt):
                try:
                    return max(lo, min(hi, float((f.get(k) or '').replace(',', '.'))))
                except ValueError:
                    return dflt
            with db.lock:
                pr = PREFS()
                pr['fan_n'] = int(num('fan_n', 0, 15, FAN))
                pr['fan_deg'] = num('fan_deg', 0, 60, FAN_DEG)
                pr['fan_ord'] = 'random' if f.get('fan_ord') == 'random' else 'new'
                db.dirty.add(REQ.uid)
            raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(T(s, 'saved'))})
        if p == 'api/settings':
            for k in ('lg', 'q', 'th'):
                if k in f:
                    s[k] = f[k]
            raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(T(settings_valid(s), 'saved')),
                                       'Set-Cookie': settings_cookie(settings_valid(s))})
        back = lambda m='': R(303, b'', headers={'Location': P + 'settings' + ('?msg=' + urllib.parse.quote(m) if m else '')})
        if p == 'api/rescan':
            play.clear()            # a rescan also drops the transcoding and subtitle caches
            play.clear_subs()
            threading.Thread(target=lib.scan, daemon=True).start()
            raise back(T(s, 'rescan_started'))
        if p == 'api/rebuild':
            play.clear()
            play.clear_subs()
            lib.reset_all()
            threading.Thread(target=lib.scan, daemon=True).start()
            raise back(T(s, 'rescan_started'))
        if p == 'api/clearcache':
            play.clear()
            raise back()
        if p == 'api/src_add':
            path, name = os.path.realpath(f.get('path', '')), f.get('name', '').strip()
            if not inside(path, [lib.HOST]) or not os.path.isdir(path):
                raise back(T(s, 'bad_path'))
            if not re.match(r'^[\w.\- ]{1,60}$', name) or name in lib.sources():
                raise back(T(s, 'bad_name'))
            lib.CFG['sources'].append({'name': name, 'path': path})
            lib.save_config()
            threading.Thread(target=lib.scan, daemon=True).start()
            raise back(T(s, 'rescan_started'))
        if p == 'api/src_del':
            lib.CFG['sources'] = [x for x in lib.CFG['sources'] if x['name'] != f.get('name')]
            lib.save_config()
            threading.Thread(target=lib.scan, daemon=True).start()
            raise back(T(s, 'rescan_started'))
        if p == 'api/exclude':
            lib.CFG['exclude'] = [x.strip().strip('/') for x in f.get('ex', '').replace(',', '\n').splitlines() if x.strip().strip('/')]
            lib.save_config()
            threading.Thread(target=lib.scan, daemon=True).start()
            raise back(T(s, 'rescan_started'))
        if p == 'api/cache_set':
            path = os.path.realpath(f.get('path', ''))
            if not inside(path, [lib.HOST, lib.DATA]) or not play.writable(path):
                raise back(T(s, 'not_writable'))
            play.move_cache(path)
            raise back(T(s, 'saved'))
        if p == 'api/cache_limits':
            try:
                lib.CFG['cache_gb'] = max(1.0, float(f.get('gb', '20').replace(',', '.')))
                lib.CFG['cache_days'] = max(1.0, float(f.get('days', '14').replace(',', '.')))
            except ValueError:
                raise back(T(s, 'bad_value'))
            lib.save_config()
            threading.Thread(target=play.prune, daemon=True).start()
            raise back(T(s, 'saved'))
        if p == 'api/meta_save':
            i = f.get('id', '')
            if not re.match(r'^\w{12}$', i) or not lib.q1('SELECT 1 FROM files WHERE id=?', (i,)):
                raise R(404, 'no file')
            try:
                ppl = json.loads(f.get('people') or '{}')
            except ValueError:
                ppl = {}
            num = lambda k: int(f.get(k)) if (f.get(k) or '').strip().isdigit() else 0
            cast = []
            for line in (f.get('cast') or '').splitlines():
                parts = re.split(r'\s+[—–-]\s+|\s*[—–]\s*', line.strip(), maxsplit=1)
                name, role = parts[0].strip(), (parts[1].strip() if len(parts) > 1 else '')
                if name:
                    cast.append({'name': name, 'role': role, 'tmdb': ppl.get(name, 0)})
            data = {'kind': 'tv' if f.get('kind') == 'tv' else 'movie', 'title': f.get('title', ''), 'otitle': f.get('otitle', ''),
                    'year': num('year'), 'genres': (f.get('genres') or '').split(','), 'overview': f.get('overview', ''),
                    'show': f.get('show', ''), 'season': num('season'), 'episode': num('episode'), 'ep_title': f.get('ep_title', ''),
                    'tmdb': num('tmdb'), 'cast': cast,
                    'directors': [{'name': x.strip(), 'tmdb': ppl.get(x.strip(), 0)} for x in (f.get('directors') or '').split(',') if x.strip()]}
            if data['kind'] == 'movie':
                data.update(show='', season=0, episode=0, ep_title='')
            data['lang'] = s['lg'] if data['tmdb'] else ''
            data['poster'], data['backdrop'] = f.get('poster', ''), f.get('backdrop', '')
            for k in ('poster', 'backdrop'):      # local copies, so pages never load images from the internet
                if data[k] and not meta.fetch_art(k, data[k]):
                    data[k] = ''
            meta.save(i, data)
            n = meta.apply_series(i, data, s['lg']) if data['kind'] == 'tv' and f.get('series') == '1' else -1
            if data['kind'] == 'movie' and f.get('parts') == '1':     # the other files of a movie in several parts
                n = 0
                for x in meta.name_parts(i):
                    if x != i:
                        meta.save(x, data)
                        n += 1
            note = T(s, 'meta_saved_p' if data['kind'] == 'movie' else 'meta_saved_n') % n if n >= 0 else T(s, 'saved')
            if f.get('nm') == '1':       # came from the "without a description" list in Settings: back to it
                raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(note) + '#nometa'})
            raise R(303, b'', headers={'Location': P + 'watch/' + i + '?msg=' + urllib.parse.quote(note)})
        if p == 'api/coll':
            self.coll_post(s, f)
        if p == 'api/nometa':
            path, roots = f.get('path', ''), list(lib.CFG.get('nometa_dirs') or [])
            if f.get('a') == 'add' and path and path not in roots and lib.q1('SELECT 1 FROM dirs WHERE path=?', (path,)):
                roots.append(path)
            elif f.get('a') == 'del':
                roots = [r for r in roots if r != path]
            lib.CFG['nometa_dirs'] = roots
            lib.save_config()
            raise R(303, b'', headers={'Location': P + 'settings#nometa'})
        if p == 'api/meta_del':
            i = f.get('id', '')
            if re.match(r'^\w{12}$', i):
                meta.remove(i)
            raise R(303, b'', headers={'Location': P + 'watch/' + i})
        if p == 'api/tails_clean':
            n = clean_tails()
            raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(T(s, 't_done') % n)})
        if p == 'api/ep_tr':                 # an episode's title and summary corrected by hand
            i = f.get('id', '')
            m = meta.get(i) if re.match(r'^\w{12}$', i) else None
            if not m or m['kind'] != 'tv' or not m['tmdb'] or not m['episode']:
                raise R(404, 'no episode')
            episodes.set_text(m['tmdb'], m['season'], m['episode'], s['lg'], f.get('name', ''), f.get('overview', ''))
            raise R(303, b'', headers={'Location': '%swatch/%s?msg=%s' % (P, i, urllib.parse.quote(T(s, 'saved')))})
        if p == 'api/person_tr':
            pid = int(f['pid']) if (f.get('pid') or '').isdigit() else 0
            pr = meta.person(pid)
            if not pr:
                raise R(404, 'no person')
            k = 0
            while 'src%d' % k in f:
                src, tr = f['src%d' % k].strip(), (f.get('tr%d' % k) or '').strip()
                if src:
                    people.set_role(src, s['lg'], tr or src)      # empty: the original as it is
                k += 1
            if 'bio' in f:
                people.set_bio(pr['tmdb'], s['lg'], f['bio'].strip())
            raise R(303, b'', headers={'Location': '%sperson/%d?msg=%s' % (P, pid, urllib.parse.quote(T(s, 'saved')))})
        if p == 'api/deepl_key':
            lib.CFG['deepl_key'] = (f.get('key') or '').strip()
            lib.save_config()
            note = T(s, 'saved')
            if lib.CFG['deepl_key']:
                err, use = people.deepl_check(lib.CFG['deepl_key'])
                note = T(s, 'deepl_bad') % err if err else T(s, 'deepl_ok') % use
            raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(note)})
        if p == 'api/tmdb_key':
            lib.CFG['tmdb_key'] = (f.get('key') or '').strip()
            lib.save_config()
            if not lib.CFG['tmdb_key']:
                note = T(s, 'key_none')
            else:
                try:
                    meta._get('configuration', s['lg'])
                    note = T(s, 'key_ok')
                except meta.TmdbError as e:
                    note = T(s, 'key_bad') % e
            raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(note)})
        if p == 'api/cands':
            i = f.get('id', '')
            if not re.match(r'^\w{12}$', i) or not lib.start_cands(i, f.get('more') == '1'):
                raise R(404, 'no file')
            raise R(200, cands_json(i), 'application/json')
        if p == 'api/pick':
            i = f.get('id', '')
            try:
                ok_ = re.match(r'^\w{12}$', i) and lib.pick_cand(i, int(f.get('gen', 0)), int(f.get('k', -1)))
            except ValueError:
                ok_ = False
            if ok_:
                share_thumb(i)
            r = lib.q1('SELECT thumb_t FROM files WHERE id=?', (i,)) if ok_ else None
            raise R(200 if r else 409, json.dumps({'v': int(r['thumb_t'] * 10) if r else 0}), 'application/json')
        if p == 'api/rethumb':
            i = f.get('id', '')
            if not re.match(r'^\w{12}$', i):
                raise R(400, 'bad id')
            ok_ = lib.remake_thumb(i, f.get('t') if f.get('t') not in (None, '') else None)
            if ok_:
                share_thumb(i)
            r = lib.q1('SELECT thumb,thumb_t FROM files WHERE id=?', (i,))
            raise R(200 if ok_ and r and r['thumb'] == 1 else 500, json.dumps({'v': int(r['thumb_t'] * 10) if r else 0}), 'application/json')
        if p == 'api/profile':
            a, uid = f.get('a'), f.get('u', '')
            if a == 'add' and f.get('name', '').strip():
                db.add(f['name'].strip())
            elif a == 'ren' and uid in db.idx['users'] and f.get('name', '').strip():
                with db.lock:
                    db.idx['users'][uid]['name'] = f['name'].strip()[:40]
                    bm, bd = f.get('bm', ''), f.get('bd', '')
                    if bm.isdigit() and bd.isdigit() and 1 <= int(bm) <= 12 and 1 <= int(bd) <= 31:
                        db.idx['users'][uid]['bday'] = '%02d-%02d' % (int(bm), int(bd))
                    else:
                        db.idx['users'][uid].pop('bday', None)
                    db.save_index()
            elif a == 'del':
                db.remove(uid)
            raise R(303, b'', headers={'Location': P + 'who?m=1'})
        raise R(404, 'not found')


def coll_post(self, s, f):
    """Everything that changes collections; answers with a redirect back (to the page given in "back")."""
    a, key, name = f.get('a', ''), f.get('k', ''), (f.get('name') or '').strip()
    back = f.get('back') or ''
    back = back if back.startswith(P) and '\n' not in back and '\r' not in back else P + 'colls'
    cid = int(f['c']) if (f.get('c') or '').isdigit() else 0
    c = colls.get(cid) if cid else None

    def go(note='', to=None):
        u, _, frag = (to or back).partition('#')
        if note:
            u += ('&' if '?' in u else '?') + 'msg=' + urllib.parse.quote(note)
        if frag:
            u += '#' + frag
        raise R(303, b'', headers={'Location': u})

    def fill(c2, tid):
        n, tot, here = colls.tmdb_fill(c2['id'], tid, s['lg'])
        return T(s, 'coll_tmdb_r') % (c2['name'], n, tot, here)

    if a == 'new':
        if not name:
            go()
        go(to='%scoll/%d?e=1' % (P, colls.create(name, f.get('kind'))))
    if a == 'add':
        known = {x['key'] for x in meta.items()}
        if key not in known:
            go()
        if f.get('tm') == '1':            # the movie's whole franchise, as TMDB knows it
            m = meta.get(key[3:]) if key.startswith('mv:') else None
            if not m or not m['tmdb']:
                go()
            try:
                tc = colls.tmdb_of_movie(m['tmdb'], s['lg'])
                if not tc:
                    go(T(s, 'coll_tmdb_nomv'))
                c = next((x for x in colls.all_() if x['tmdb'] == tc[0]), None)
                if not c:
                    nm = colls.clean_name(tc[1])
                    c = colls.get(colls.create(nm, 'franchise', tc[0]))
                note = fill(c, tc[0])
            except meta.TmdbError as e:
                go(str(e))
            colls.add(c['id'], key)
            go(note)
        if name:
            c = colls.get(colls.create(name, f.get('kind')))
        if not c:
            go()
        colls.add(c['id'], key)
        go(T(s, 'coll_added') % c['name'])
    tid = int(f['t']) if (f.get('t') or '').isdigit() else 0
    if a == 'scan':
        colls.scan_start(s['lg'], f.get('again') == '1')
        go(to=P + 'colls/find#sugg')
    if a in ('sg_ok', 'sg_all'):
        n = 0
        for t in ([tid] if a == 'sg_ok' else [x['tid'] for x in colls.suggestions()]):
            c2, k = colls.accept(t)
            n += 1 if c2 and k else 0
        go(T(s, 'sg_done') % n, P + 'colls/find#sugg')
    if a == 'sg_no' and tid:
        colls.dismiss(tid)
        go(to=P + 'colls/find#sugg')
    if a == 'sg_back':
        colls.undismiss()
        go(to=P + 'colls/find#sugg')
    if a == 'kw_ok' and tid:
        c2, k = colls.kw_accept(tid, name)
        go(T(s, 'sg_done') % (1 if c2 and k else 0), P + 'colls/find#themes')
    if a == 'kw_no' and tid:
        colls.kw_dismiss(tid)
        go(to=P + 'colls/find#themes')
    if a == 'kw_back':
        colls.kw_undismiss()
        go(to=P + 'colls/find#themes')
    if a == 'list':
        try:
            c2, n, tot = colls.list_import(f.get('ref') or '', s['lg'])
        except meta.TmdbError as e:
            go(str(e), P + 'colls/find#tlist')
        if c2:
            go(T(s, 'tl_done') % (c2['name'], n, tot), '%scoll/%d' % (P, c2['id']))
        go(T(s, 'tl_none') % tot if tot else T(s, 'tl_bad'), P + 'colls/find#tlist')
    if not c:
        go()
    if a == 'kw_add' and key.isdigit():          # every library entry with this TMDB keyword
        e = colls.kw_index().get(int(key))
        have = set(colls.keys(c['id']))
        for it in (e or {}).get('items', []):
            if it['key'] not in have:
                colls.add(c['id'], it['key'])
        go()
    if a == 'rm':
        colls.remove(c['id'], key)
        go()
    if a == 'upd':
        if name:
            colls.update(c['id'], name, f.get('kind'))
        go(T(s, 'saved'))
    if a == 'del':
        colls.delete(c['id'])
        go(to=P + 'colls')
    if a == 'tmdb':
        try:
            tc = (c['tmdb'], c['name']) if c['tmdb'] else colls.tmdb_find(c['name'], s['lg'])
            if not tc:
                go(T(s, 'coll_tmdb_no'))
            go(fill(c, tc[0]))
        except meta.TmdbError as e:
            go(str(e))
    go()


H.coll_post = coll_post


def flusher():
    while True:
        time.sleep(30)
        db.flush()


def on_term(*a):
    db.flush()
    for j in list(play.jobs.values()):
        j.kill()
    os._exit(0)


def main():
    lib.start()
    play.start()
    threading.Thread(target=flusher, daemon=True).start()
    signal.signal(signal.SIGTERM, on_term)
    srv = ThreadingHTTPServer(('0.0.0.0', PORT), H)
    srv.daemon_threads = True
    print('Movies on :%d, sources: %s' % (PORT, ', '.join('%s=%s' % kv for kv in lib.sources().items())), flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
