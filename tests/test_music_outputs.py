"""Music outputs (music-out): commands are not cut off by the HTTP timeout and run one after another, ffmpeg is killed
when the device goes away, ?ss= is checked, track rows are cached; the Squeezebox and Cast drivers drop dead
connections. aiohttp and pychromecast are not in the test image: small stand-ins are used."""
import asyncio, os, sys, types
import pytest
from conftest import load


class HTTPError(Exception):
    def __init__(self, text=''):
        super().__init__(text)


def fake_aiohttp():
    web = types.SimpleNamespace(
        HTTPNotFound=type('HTTPNotFound', (HTTPError,), {}), HTTPBadRequest=type('HTTPBadRequest', (HTTPError,), {}),
        json_response=lambda data, headers=None: data, FileResponse=lambda *a, **kw: ('file', a),
        StreamResponse=None, Application=None, AppRunner=None, UnixSite=None)
    return types.SimpleNamespace(web=web)


@pytest.fixture
def O(tmp_path, monkeypatch):
    monkeypatch.setenv('DATA', str(tmp_path / 'data'))
    (tmp_path / 'data').mkdir()
    monkeypatch.setitem(sys.modules, 'aiohttp', fake_aiohttp())
    for m in ('lib', 'outputs', 'out_squeeze', 'out_cast'):
        sys.modules.pop(m, None)
    load('music', 'lib').init()
    m = load('music', 'outputs')
    yield m
    m.DEVICES.clear()


class Req:
    def __init__(self, form=None, query=None, tid=''):
        self.form, self.query, self.match_info = form or {}, query or {}, {'tid': tid}

    async def post(self):
        return self.form


class Slow:
    """A device whose commands take a while and note when they start and end."""
    def __init__(self, O, log, secs):
        self.dev = type('D', (O.Device,), {})('d1', 'Test')
        self.log, self.secs = log, secs

        async def cmd(c, v):
            self.log.append(('start', c))
            await asyncio.sleep(self.secs)
            self.log.append(('end', c))
        self.dev.cmd = cmd
        self.dev.status = lambda: {'ok': 1}


def test_a_slow_command_answers_in_time_and_is_not_cut_off(O, monkeypatch):
    monkeypatch.setattr(O, 'CMD_WAIT', 0.05)
    log = []

    async def run():
        O.DEVICES['d1'] = Slow(O, log, 0.2).dev
        r = await O.h_cmd(Req({'d': 'd1', 'c': 'next'}))
        assert r == {'ok': 1} and log == [('start', 'next')]
        await asyncio.sleep(0.3)
    asyncio.run(run())
    assert log == [('start', 'next'), ('end', 'next')]


def test_commands_run_one_after_another(O):
    log = []

    async def run():
        O.DEVICES['d1'] = Slow(O, log, 0.05).dev
        await asyncio.gather(O.h_cmd(Req({'d': 'd1', 'c': 'next'})), O.h_cmd(Req({'d': 'd1', 'c': 'prev'})))
    asyncio.run(run())
    assert [x[0] for x in log] == ['start', 'end', 'start', 'end']


@pytest.mark.parametrize('v', ['abc', 'nan', 'inf', '-3', '1e999'])
def test_bad_ss_is_a_400(O, v):
    with pytest.raises(O.web.HTTPBadRequest):
        O.seconds(v)


def test_ss_values(O):
    assert O.seconds(None) == 0 and O.seconds('') == 0 and O.seconds('12.5') == 12.5


def test_ffmpeg_is_killed_when_the_device_is_gone_before_the_headers(O, tmp_path, monkeypatch):
    fp = tmp_path / 'a.flac'
    fp.write_bytes(b'x')
    monkeypatch.setattr(O, 'track', lambda tid: {'id': tid, 'path': 'a.flac', 'codec': 'flac'})
    monkeypatch.setattr(O, 'fpath', lambda t: str(fp))
    killed = []

    class Proc:
        returncode = None

        def kill(self):
            killed.append(1)

        async def wait(self):
            return -9

    async def spawn_ffmpeg(*a, **kw):
        return Proc()

    class Resp:
        def __init__(self, headers=None):
            pass

        async def prepare(self, req):
            raise ConnectionResetError('gone')
    monkeypatch.setattr(O.asyncio, 'create_subprocess_exec', spawn_ffmpeg)
    monkeypatch.setattr(O.web, 'StreamResponse', Resp)
    asyncio.run(O.h_stream(Req(query={'f': 'flac', 'ss': '10'}, tid='aaaaaaaaaaaa')))
    assert killed == [1]


def test_track_rows_are_cached(O, monkeypatch):
    calls = []
    monkeypatch.setattr(O, 'track_row', lambda tid: calls.append(tid) or {'id': tid})
    assert O.track('x')['id'] == 'x' and O.track('x')['id'] == 'x'
    assert calls == ['x']


# ---------------------------------------------------------------- Squeezebox
class Writer:
    def __init__(self):
        self.closed, self.out = False, []

    def write(self, b):
        self.out.append(b)

    def close(self):
        self.closed = True

    def is_closing(self):
        return self.closed

    def get_extra_info(self, k):
        return ('192.168.1.50', 40000)


def helo(mac=b'\x00\x11\x22\x33\x44\x55'):
    p = b'\x0c\x00' + mac + b'\x00' * 28 + b'Name=Kitchen,ModelName=SqueezeLite'
    return b'HELO' + len(p).to_bytes(4, 'big') + p


def test_a_silent_player_is_dropped(O, monkeypatch):
    sq = load('music', 'out_squeeze')
    monkeypatch.setattr(sq, 'READ_TIMEOUT', 0.05)
    w = Writer()

    async def run():
        r = asyncio.StreamReader()
        r.feed_data(helo())                             # it says hello, then nothing more
        await asyncio.wait_for(sq.client(r, w), 2)
    asyncio.run(run())
    d = O.DEVICES['sq-001122334455']
    assert w.closed and d.w is None and not d.alive


def test_a_reconnecting_player_closes_its_old_connection(O):
    sq = load('music', 'out_squeeze')
    old, new = Writer(), Writer()

    async def run():
        O.DEVICES['sq-001122334455'] = sq.Squeeze('00:11:22:33:44:55', 'Kitchen', old, 'SqueezeLite')
        r = asyncio.StreamReader()
        r.feed_data(helo())
        r.feed_eof()
        await sq.client(r, new)
    asyncio.run(run())
    assert old.closed


# ---------------------------------------------------------------- Cast
class CC:
    def __init__(self, connected):
        self.socket_client = types.SimpleNamespace(is_connected=connected)
        self.media_controller = types.SimpleNamespace(register_status_listener=lambda x: None)
        self.disconnected = False

    def wait(self, timeout=None):
        pass

    def register_status_listener(self, x):
        pass

    def disconnect(self, timeout=None):
        self.disconnected = True


@pytest.fixture
def cast(O, monkeypatch):
    made = []
    pc = types.ModuleType('pychromecast')
    pc.get_chromecast_from_cast_info = lambda info, zc: made[0]
    disc = types.ModuleType('pychromecast.discovery')
    disc.CastBrowser = disc.SimpleCastListener = object
    zc = types.ModuleType('zeroconf')
    zc.Zeroconf = lambda: None
    for k, v in (('pychromecast', pc), ('pychromecast.discovery', disc), ('zeroconf', zc)):
        monkeypatch.setitem(sys.modules, k, v)
    m = load('music', 'out_cast')
    info = types.SimpleNamespace(uuid='u1', friendly_name='TV', host='192.168.1.9', model_name='')
    return m.Cast(info), made


def test_cast_reconnect_disconnects_the_old_client(cast):
    dev, made = cast
    old = dev.cc = CC(False)
    made.append(CC(True))
    assert dev.connect() is made[0]
    assert old.disconnected


def test_cast_that_does_not_answer_raises(cast):
    dev, made = cast
    made.append(CC(False))
    with pytest.raises(ConnectionError):
        dev.connect()
    assert made[0].disconnected and dev.cc is None
