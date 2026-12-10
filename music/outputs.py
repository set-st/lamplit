"""Music outputs: the library played on devices in the home network instead of the browser itself.
Runs in its own container (music-out) on the host network: mDNS discovery, AirPlay's UDP back-channels, the Squeezebox
port 3483 and the Bluetooth adapter need it.
- Google Cast (Chromecast, Android TV, Cast speakers and groups): pychromecast; the device fetches the file itself;
- AirPlay (Mac, Apple TV, HomePod, AirPlay speakers, Squeezelite-ESP32 in AirPlay mode): pyatv streams what ffmpeg
  decodes (out_airplay.py);
- Squeezebox players (Squeezelite, Squeezelite-ESP32, piCorePlayer): our own small SlimProto server (out_squeeze.py);
- Bluetooth speakers and headphones: BlueZ + bluez-alsa inside this container, ffmpeg plays into them (out_bt.py).
Each device keeps its own queue here, so it plays on with every browser closed and any browser can take control.
HTTP on a unix socket (/data/out/out.sock): nginx passes /music/api/out/* to /out/*, the devices fetch the audio
from http://<server>:8080/music/api/out/s/<track> (no other port is opened for them)."""
import asyncio, json, math, os, socket, time, traceback
from aiohttp import web
import lib

HTTP_PORT = int(os.environ.get('HTTP_PORT', '8080'))      # nginx, where the devices fetch the audio
SOCK = os.path.join(lib.DATA, 'out', 'out.sock')
PREFIX = '/music/api/out'
STATE_FILE = os.path.join(lib.DATA, 'outputs.json')
MIME = {'.mp3': 'audio/mpeg', '.flac': 'audio/flac', '.m4a': 'audio/mp4', '.mp4': 'audio/mp4', '.aac': 'audio/aac',
        '.ogg': 'audio/ogg', '.oga': 'audio/ogg', '.opus': 'audio/ogg', '.wav': 'audio/wav'}
LOOP = None
DEVICES = {}                      # id -> Device
CMD_WAIT = 20                     # seconds a command's HTTP answer waits for the device (the command itself goes on)
CMD_MAX = 90                      # a command still not done after this is given up, so a hung device can't block the next ones
_saved = {}


def log(*a):
    print('out:', *a, flush=True)


def spawn(coro):
    t = asyncio.ensure_future(coro)
    t.add_done_callback(lambda f: f.cancelled() or not f.exception() or log('task failed:', repr(f.exception())))
    return t


def load_state():
    global _saved
    try:
        with open(STATE_FILE) as f:
            _saved = json.load(f)
    except (OSError, ValueError):
        _saved = {}


def save_state():
    _saved['vol'] = {**_saved.get('vol', {}), **{d.id: d.vol for d in DEVICES.values()}}
    _saved['br'] = {**_saved.get('br', {}), **{d.id: d.br for d in DEVICES.values()}}
    try:
        with open(STATE_FILE + '.tmp', 'w') as f:
            json.dump(_saved, f)
        os.replace(STATE_FILE + '.tmp', STATE_FILE)
    except OSError:
        pass


def lan_ip(peer='192.168.1.1'):
    """This host's address as the device sees it (the interface that routes to the device)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((peer, 9))
        return s.getsockname()[0]
    except OSError:
        return '127.0.0.1'
    finally:
        s.close()


# ---------------------------------------------------------------- tracks
TCOLS = 'id, title, artist, artist_id, album, album_id, dur, path, codec'
TRACK_TTL = 120                   # seconds a song's row is kept here (status() and the clock ask for it all the time)
_tracks = {}                      # id -> (when read, row)


def track(tid):
    """track_row(tid), from the memory when read lately: the event loop asks for it every second, the database is
    asked (in a thread: warm()) when a queue comes."""
    c = _tracks.get(tid)
    if c and time.monotonic() - c[0] < TRACK_TTL:
        return c[1]
    if len(_tracks) > 5000:
        _tracks.clear()
    r = track_row(tid)
    _tracks[tid] = (time.monotonic(), r)
    return r


def warm(ids):
    """The rows of these tracks into the memory (blocking: call it in a thread)."""
    return {i: track(i) for i in ids}


def track_row(tid):
    """A song, or a radio station in the same shape (live=1, src: its MP3 stream through nginx)."""
    if tid[:1] == 'r':
        st = lib.q1('SELECT id, name, tags, country, icon FROM stations WHERE id=?', (tid,))
        if not st:
            return None
        return {'id': st['id'], 'title': st['name'], 'artist': ' · '.join(x for x in (st['tags'], st['country']) if x),
                'artist_id': '', 'album': '', 'album_id': '', 'dur': 0, 'path': '', 'codec': 'mp3', 'live': 1,
                'icon': st['icon'], 'src': 'http://127.0.0.1:%d/music/radio/%s/stream?fmt=mp3' % (HTTP_PORT, st['id'])}
    r = lib.q1('SELECT %s FROM tracks WHERE id=?' % TCOLS, (tid,))
    return dict(r) if r else None


def live(t):
    return bool(t and t.get('live'))


def live_url(t, host, kbps=0):
    return 'http://%s:%d/music/radio/%s/stream?fmt=mp3%s' % (host, HTTP_PORT, t['id'], '&b=%d' % kbps if kbps else '')


def tjson(rows):
    """Tracks as the browser's player wants them (the same shape as app.tjson)."""
    out = []
    for r in rows:
        if live(r):
            out.append({'i': r['id'], 't': r['title'], 'a': r['artist'], 'r': '', 'l': '', 'b': '', 'd': 0, 'x': 0, 'live': 1})
            continue
        ext = os.path.splitext(r['path'])[1].lower()
        out.append({'i': r['id'], 't': r['title'], 'a': r['artist'], 'r': r['artist_id'] or '', 'l': lib.clean_album(r['album']),
                    'b': r['album_id'] or '', 'd': int(r['dur'] or 0),
                    'x': 0 if ext in ('.mp3', '.m4a', '.mp4', '.aac') and r['codec'] != 'alac'
                    else (1 if ext in ('.flac', '.ogg', '.oga', '.opus', '.wav') else 2)})
    return out


def fpath(t):
    return lib.path_of(t['path'])


def cover_file(t):
    if live(t):
        fp = lib.art_path('st', t['id']) if t.get('icon') else ''
        return fp if fp and os.path.exists(fp) else ''
    fp = lib.art_path('al', t['album_id']) if t['album_id'] else ''
    return fp if fp and os.path.exists(fp) else ''


def base_url(host):
    return 'http://%s:%d%s' % (host, HTTP_PORT, PREFIX)


def cover_url(t, host):
    if live(t):
        return 'http://%s:%d/music/art/st/%s.jpg' % (host, HTTP_PORT, t['id']) if cover_file(t) else ''
    return 'http://%s:%d/music/art/al/%s.jpg' % (host, HTTP_PORT, t['album_id']) if cover_file(t) else ''


BITRATES = (320, 256, 192, 128, 96)          # what a device may ask for (MP3); 0: the file itself / lossless


def ffmpeg_args(t, at=0.0, fmt='wav', rate=44100, out='-', kbps=256):
    """ffmpeg decoding a track from `at` seconds into fmt (wav / flac / mp3 / alsa) on stdout (or the ALSA device out)."""
    a = ['ffmpeg', '-nostdin', '-v', 'error']
    if at > 0.5:
        a += ['-ss', '%.2f' % at]
    a += ['-i', t['src'] if live(t) else fpath(t), '-vn', '-map', '0:a:0', '-ac', '2', '-ar', str(rate)]
    if fmt == 'mp3':
        a += ['-c:a', 'libmp3lame', '-b:a', '%dk' % kbps, '-f', 'mp3']
    elif fmt == 'flac':
        a += ['-sample_fmt', 's16', '-c:a', 'flac', '-f', 'flac']
    elif fmt == 'alsa':
        a += ['-c:a', 'pcm_s16le', '-f', 'alsa']
    else:
        a += ['-f', 'wav', '-c:a', 'pcm_s16le']
    return a + [out]


# ---------------------------------------------------------------- a device and its queue
class Device:
    """One output. The queue logic is here; the drivers (subclasses) implement _play/_pause/_resume/_stop/_seek/_volume
    and call playing(), sync(), finished(gen), failed(err)."""
    kind = ''

    def __init__(self, did, name):
        self.id, self.name = did, name
        self.vol = int(_saved.get('vol', {}).get(did, 40))
        self.br = int(_saved.get('br', {}).get(did, 0))      # output bitrate (MP3 kbps), 0: as is (Cast) / FLAC (Squeezebox)
        self.ids, self.pos, self.rep = [], 0, 0
        self.state = 'stop'           # stop | load | play | pause
        self.off, self.t0 = 0.0, 0.0  # the position at t0 (while playing it grows with the clock)
        self.gen = 0                  # bumps with every start: a late "finished" of an older start is ignored
        self.qv = 0                   # bumps when a browser sends a queue (the other browsers fetch it again)
        self.err = ''
        self.cid = ''                 # the profile whose plays are counted
        self.reported = ''
        self.alive = True
        self.lock = asyncio.Lock()
        self.cmd_lock = asyncio.Lock()    # the browsers' commands one after another (go() inside takes self.lock)

    # the position
    def at(self):
        return self.off + (time.monotonic() - self.t0 if self.state == 'play' else 0)

    def cur(self):
        return track(self.ids[self.pos]) if 0 <= self.pos < len(self.ids) else None

    # what drivers report
    def playing(self, at=None):
        if at is not None:
            self.off = at
        elif self.state != 'play':
            self.off = self.at()
        self.t0, self.state, self.err = time.monotonic(), 'play', ''

    def sync(self, at, is_playing):
        self.off, self.t0 = max(0.0, at), time.monotonic()
        self.state = 'play' if is_playing else 'pause'

    def finished(self, gen):
        if gen != self.gen or self.state == 'stop':
            return
        n = self.next_index(True)
        if n is None:                         # the end of the queue: back to its start, stopped (as in the browser)
            self.state, self.off, self.pos = 'stop', 0.0, 0
            spawn(self.safe(self._stop()))
        else:
            spawn(self.go(n))

    def failed(self, err, code='error'):
        """code: a key the browser shows in its language (e_<code>), err: the details for the log."""
        log(self.name, 'failed:', err)
        self.err = code
        self.off, self.state = self.at(), 'stop'

    def next_index(self, auto):
        if not self.ids:
            return None
        if auto and self.rep == 2:
            return self.pos
        if self.pos + 1 < len(self.ids):
            return self.pos + 1
        return 0 if (self.rep == 1 or not auto) else None

    async def serial(self, coro):
        """A browser's command (cmd, load), after the ones before it."""
        async with self.cmd_lock:
            try:
                await asyncio.wait_for(coro, CMD_MAX)
            except asyncio.TimeoutError as e:
                log(self.name, 'command timed out after', CMD_MAX, 's')
                self.failed(e)

    async def safe(self, coro):
        try:
            await coro
        except Exception as e:
            traceback.print_exc()
            self.failed(e)

    # what browsers ask for
    async def go(self, pos, at=0.0):
        async with self.lock:
            self.pos = max(0, min(pos, len(self.ids) - 1))
            t = self.cur()
            if not t:
                self.state = 'stop'
                return
            self.gen += 1
            self.off, self.t0, self.state, self.err, self.reported = at, time.monotonic(), 'load', '', ''
            await self.safe(self._play(t, at, self.gen))

    async def load(self, ids, pos, at, rep, play, cid):
        await asyncio.to_thread(warm, ids)
        same = self.state in ('play', 'load') and play and 0 <= pos < len(ids) and self.cur() and self.cur()['id'] == ids[pos]
        self.ids, self.rep, self.cid = ids, rep, cid or self.cid
        self.qv += 1
        if same:                              # the same song goes on (songs were added, the order shuffled)
            self.pos = pos
        elif play:
            await self.go(pos, at)
        else:
            async with self.lock:
                await self.safe(self._stop())
            self.pos, self.off, self.state = pos, at, 'pause'

    async def cmd(self, c, v):
        if c == 'pause' and self.state in ('play', 'load'):
            self.off = self.at()
            await self.safe(self._pause())
            self.state = 'pause'
        elif c == 'resume' and self.state in ('pause', 'stop'):
            t = self.cur()
            if t:
                if self.state == 'pause' and await self._resume():
                    self.playing()
                else:
                    await self.go(self.pos, self.off)
        elif c == 'toggle':
            await self.cmd('pause' if self.state in ('play', 'load') else 'resume', v)
        elif c == 'next':
            n = self.next_index(False)
            if n is not None:
                await self.go(n)
        elif c == 'prev':
            if self.at() > 4:
                await self.go(self.pos)
            elif self.ids:
                await self.go(max(0, self.pos - 1))
        elif c == 'jump':
            await self.go(int(v))
        elif c == 'seek' and live(self.cur()):
            pass                                  # a station: no seeking
        elif c == 'seek':
            t = self.cur()
            at = max(0.0, min(float(v), (t['dur'] or 1e9) - 1 if t else 0))
            if self.state in ('pause', 'stop'):
                self.off = at
                if self.state == 'pause':
                    await self.safe(self._stop())
                    self.state = 'stop'
            elif not await self._seek(at):
                await self.go(self.pos, at)
        elif c == 'vol':
            self.vol = max(0, min(100, int(float(v))))
            await self.safe(self._volume(self.vol))
            save_state()
        elif c == 'br':
            self.br = int(v) if int(v) in BITRATES else 0
            save_state()
        elif c == 'rep':
            self.rep = int(v) % 3
        elif c == 'stop':
            self.off = self.at()
            self.gen += 1
            await self.safe(self._stop())
            self.state = 'stop'

    def status(self):
        t = self.cur()
        return {'d': self.id, 'name': self.name, 'kind': self.kind, 'st': self.state, 'pos': self.pos, 'n': len(self.ids),
                'id': t['id'] if t else '', 'at': round(self.at(), 1), 'dur': int(t['dur'] or 0) if t else 0,
                'vol': self.vol, 'br': self.br, 'brs': self.kind in ('cast', 'squeeze'), 'qv': self.qv, 'rep': self.rep, 'err': self.err,
                'title': t['title'] if t else '', 'artist': t['artist'] if t else '', 'addr': self.where(), 'alive': self.alive,
                'model': self.model_name()}

    def where(self):
        return ''

    def model_name(self):
        return ''

    # drivers
    async def _play(self, t, at, gen):
        raise NotImplementedError

    async def _pause(self):
        await self._stop()

    async def _resume(self):
        """True when the device resumed by itself; False: start the track again at the position."""
        return False

    async def _stop(self):
        pass

    async def _seek(self, at):
        """True when the device seeked by itself; False: start the track again at `at`."""
        return False

    async def _volume(self, v):
        pass


class Group(Device):
    """Several devices playing the same queue ("simple groups": each with its own delay, so for different rooms).
    Every member gets the queue and the commands; each advances by itself; the first one stands for the group in the
    status. Only the first counts plays. The volume stays each member's own (the browser sets them one by one)."""
    kind = 'group'

    def __init__(self, gid, members):
        super().__init__(gid, ' + '.join(m.name for m in members))
        self.members = members

    def lead(self):
        return next((m for m in self.members if m.alive), self.members[0])

    async def load(self, ids, pos, at, rep, play, cid):
        self.ids, self.rep, self.cid = ids, rep, cid or self.cid
        self.qv += 1
        await asyncio.gather(*(m.load(list(ids), pos, at, rep, play, cid if k == 0 else '') for k, m in enumerate(self.members)),
                             return_exceptions=True)

    async def cmd(self, c, v):
        if c == 'vol':                            # the same volume to all (the browser sets members one by one)
            for m in self.members:
                await m.cmd(c, v)
            return
        await asyncio.gather(*(m.cmd(c, v) for m in self.members), return_exceptions=True)

    def status(self):
        st = dict(self.lead().status())
        self.name = ' + '.join(m.name for m in self.members)
        st.update(d=self.id, name=self.name, kind='group', qv=self.qv, ids_n=len(self.ids),
                  members=[{'d': m.id, 'name': m.name, 'kind': m.kind, 'vol': m.vol, 'st': m.state, 'err': m.err} for m in self.members],
                  err=next((m.err for m in self.members if m.err), ''))
        return st


class PipeDevice(Device):
    """A driver that plays a local ffmpeg process (AirPlay, Bluetooth): pausing stops it, resuming starts it again at
    the position."""

    def __init__(self, did, name):
        super().__init__(did, name)
        self.task = None
        self.proc = None

    async def halt(self):
        self.gen += 1
        if self.proc and self.proc.returncode is None:
            try:
                self.proc.kill()
            except ProcessLookupError:
                pass
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await asyncio.wait_for(asyncio.shield(self.task), 3)
            except (asyncio.CancelledError, asyncio.TimeoutError, Exception):
                pass
        self.task = self.proc = None

    async def _play(self, t, at, gen):
        await self.halt()
        self.gen = gen
        self.task = spawn(self.run(t, at, gen))

    async def _stop(self):
        await self.halt()

    async def run(self, t, at, gen):
        raise NotImplementedError


# ---------------------------------------------------------------- HTTP
def device(req, form=None):
    d = DEVICES.get((form or req.query).get('d', ''))
    if not d:
        raise web.HTTPNotFound(text='no such device')
    return d


async def h_devices(req):
    order = {'cast': 0, 'airplay': 1, 'squeeze': 2, 'bt': 3}
    ds = sorted((d for d in DEVICES.values() if d.kind != 'group' and (d.alive or d.state in ('play', 'load'))),
                key=lambda d: (order.get(d.kind, 9), d.name.lower()))
    return web.json_response({'devices': [d.status() for d in ds]}, headers={'Cache-Control': 'no-store'})


async def h_group(req):
    """A group of devices (ids, comma): made once, then the same id for the same set."""
    f = await req.post()
    ms = [DEVICES[i] for i in (f.get('ids') or '').split(',') if i in DEVICES and DEVICES[i].kind != 'group']
    if len(ms) < 2:
        raise web.HTTPBadRequest(text='a group needs two devices')
    gid = 'g-' + lib.hid(','.join(sorted(m.id for m in ms)), 10)
    if gid not in DEVICES:
        DEVICES[gid] = Group(gid, ms)
    return web.json_response(DEVICES[gid].status())


async def h_status(req):
    return web.json_response(device(req).status(), headers={'Cache-Control': 'no-store'})


async def h_queue(req):
    d = device(req)
    rows = await asyncio.to_thread(warm, list(d.ids))
    return web.json_response({**d.status(), 'tracks': tjson([rows[i] for i in d.ids if rows.get(i)])},
                             headers={'Cache-Control': 'no-store'})


async def h_play(req):
    f = await req.post()
    d = device(req, f)
    ids = [i for i in (f.get('ids') or '').split(',') if len(i) == 12 and i.isalnum()]
    if not ids:
        raise web.HTTPBadRequest(text='no tracks')
    spawn(d.serial(d.load(ids, int(f.get('pos') or 0), float(f.get('at') or 0), int(f.get('rep') or 0),
                          f.get('play', '1') == '1', f.get('u', ''))))
    await asyncio.sleep(0.05)
    return web.json_response(d.status())


async def h_cmd(req):
    f = await req.post()
    d = device(req, f)
    c = f.get('c', '')
    if c not in ('pause', 'resume', 'toggle', 'next', 'prev', 'jump', 'seek', 'vol', 'rep', 'stop', 'br'):
        raise web.HTTPBadRequest(text='bad command')
    task = spawn(d.serial(d.cmd(c, f.get('v', '0'))))
    try:                                   # only the answer stops waiting: the command is not cut in the middle
        await asyncio.wait_for(asyncio.shield(task), CMD_WAIT)
    except asyncio.TimeoutError:
        pass
    except Exception:
        pass                               # logged by spawn(); the status tells the browser where the device is
    return web.json_response(d.status())


def seconds(v):
    """?ss=: a start position in seconds (0 when absent), else HTTPBadRequest."""
    try:
        ss = float(v or 0)
    except ValueError:
        raise web.HTTPBadRequest(text='bad ss')
    if not math.isfinite(ss) or ss < 0:
        raise web.HTTPBadRequest(text='bad ss')
    return ss


async def h_stream(req):
    """The audio a device fetches: the file itself (ranges, so it can seek) or ffmpeg's output (?f=flac|mp3|wav,
    ?ss=seconds to start later)."""
    t = await asyncio.to_thread(track, req.match_info['tid'])
    if not t or not await asyncio.to_thread(os.path.exists, fpath(t)):       # the library may be a slow network share
        raise web.HTTPNotFound()
    f, ss = req.query.get('f', ''), seconds(req.query.get('ss'))
    if not f and not ss:
        ext = os.path.splitext(t['path'])[1].lower()
        return web.FileResponse(fpath(t), headers={'Cache-Control': 'no-store', 'Content-Type': MIME.get(ext, 'application/octet-stream')})
    fmt = f if f in ('flac', 'mp3', 'wav') else 'flac'
    b = req.query.get('b') or ''
    kbps = int(b) if b.isdigit() and int(b) in BITRATES else 256
    proc = await asyncio.create_subprocess_exec(*ffmpeg_args(t, ss, fmt, kbps=kbps), stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.DEVNULL)
    resp = web.StreamResponse(headers={'Content-Type': {'flac': 'audio/flac', 'mp3': 'audio/mpeg', 'wav': 'audio/wav'}[fmt],
                                       'Cache-Control': 'no-store'})
    try:                                   # from here on ffmpeg is killed whatever happens (the device may be gone already)
        await resp.prepare(req)
        while True:
            b = await proc.stdout.read(65536)
            if not b:
                break
            await resp.write(b)
        await resp.write_eof()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    return resp


async def tick():
    """Every second: count plays (more than 30 s or half the song) for the profile that started the queue."""
    while True:
        await asyncio.sleep(1)
        for d in list(DEVICES.values()):
            if d.state == 'load' and time.monotonic() - d.t0 > 25:          # it never started
                d.failed('%s did not start playing' % d.name, 'nostart')
            if d.state != 'play':
                continue
            t = d.cur()
            if t and not live(t) and d.reported != t['id'] and d.cid:
                at = d.at()
                if at > 30 or (t['dur'] and at > t['dur'] / 2):
                    d.reported = t['id']
                    try:
                        await asyncio.to_thread(lib.ex, 'INSERT INTO plays(cid, track_id, ts) VALUES (?,?,?)',
                                                (d.cid, t['id'], time.time()))
                    except Exception as e:
                        log('plays:', e)


async def main():
    global LOOP
    LOOP = asyncio.get_running_loop()
    load_state()
    import out_cast, out_airplay, out_squeeze, out_bt
    for m in (out_cast, out_airplay, out_squeeze, out_bt):
        try:
            await m.start()
        except Exception:
            log('could not start', m.__name__)
            traceback.print_exc()
    app = web.Application()
    app.router.add_get('/out/devices', h_devices)
    app.router.add_get('/out/status', h_status)
    app.router.add_get('/out/queue', h_queue)
    app.router.add_post('/out/play', h_play)
    app.router.add_post('/out/cmd', h_cmd)
    app.router.add_post('/out/group', h_group)
    out_bt.routes(app)
    app.router.add_get(r'/out/s/{tid:\w{12}}', h_stream)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    os.makedirs(os.path.dirname(SOCK), exist_ok=True)
    if os.path.exists(SOCK):
        os.unlink(SOCK)
    await web.UnixSite(runner, SOCK).start()
    os.chmod(SOCK, 0o666)                       # nginx runs as another user
    log('listening on', SOCK)
    spawn(tick())
    await asyncio.Event().wait()


if __name__ == '__main__':
    import outputs                     # the drivers import "outputs": run that module, not a second copy as __main__
    asyncio.run(outputs.main())
