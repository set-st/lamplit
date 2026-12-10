"""Music: what comes from the network. meta.py retries network failures soon (not in 7 days) and stops a round after a
few in a row; radio.py fetches only http(s), never this machine (nor the home network for icons)."""
import io, os, sys, urllib.error, urllib.request
import pytest
from conftest import load


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setenv('DATA', str(tmp_path / 'data'))
    monkeypatch.setenv('MUSIC_ROOT', str(tmp_path / 'root'))
    for m in ('lib', 'meta', 'radio', 'app', 'outputs', 'common', 'pages', 'pages_me', 'api', 'audio'):
        sys.modules.pop(m, None)
    (tmp_path / 'data').mkdir()
    m = load('music', 'lib')
    m.init()
    yield m
    m.close()


@pytest.fixture
def meta(lib, monkeypatch):
    m = load('music', 'meta')
    monkeypatch.setattr(m.time, 'sleep', lambda s: None)
    return m


def http_error(code):
    return urllib.error.HTTPError('http://x', code, 'x', {}, None)


def failing(meta, monkeypatch, exc):
    calls = []

    def get(url, **kw):
        calls.append(url)
        raise exc
    monkeypatch.setattr(meta, 'get', get)
    return calls


def add_albums(lib, n):
    for i in range(n):
        lib.ex("INSERT INTO albums(id, title, artist, artist_id, year, genre, dir, n, dur, added) VALUES (?,?,?,?,0,'','d',1,1,0)",
               ('al%010d' % i, 'T%d' % i, 'Artist', 'ar1'))
    lib.ex("INSERT INTO artists(id, name, n_albums, n_tracks) VALUES ('ar1', 'Artist', 1, 1)")


# ---------------------------------------------------------------- meta
@pytest.mark.parametrize('exc', [urllib.error.URLError('down'), TimeoutError('slow'), http_error(503)])
def test_network_failures_are_not_remembered_as_tried(meta, lib, monkeypatch, exc):
    failing(meta, monkeypatch, exc)
    al = {'id': 'a1', 'title': 'T', 'artist': 'A', 'genre': '', 'cover': 0}
    assert meta.album_cover(al) is None
    assert meta.artist_photo({'id': 'r1', 'name': 'A'}) is None
    assert meta.find_release_group(al) is None
    assert meta.release_genres('rg') is None
    assert meta.caa_cover('rg', 'a1') is None
    assert meta.find_qid({'name': 'A'}) == (None, None)


def test_a_real_404_is_remembered(meta, monkeypatch):
    failing(meta, monkeypatch, http_error(404))
    al = {'id': 'a1', 'title': 'T', 'artist': 'A', 'genre': '', 'cover': 0}
    assert meta.album_cover(al) is False
    assert meta.artist_photo({'id': 'r1', 'name': 'A'}) is False
    assert meta.find_release_group(al) == ''
    assert meta.caa_cover('rg', 'a1') is False
    assert meta.find_qid({'name': 'A'}) == ('', '')


def test_find_qid_failing_on_the_links_is_a_network_failure(meta, monkeypatch):
    def jget(url, **kw):
        if 'url-rels' in url:
            raise urllib.error.URLError('down')
        return {'artists': [{'id': 'mb1', 'name': 'A', 'score': 100}]}
    monkeypatch.setattr(meta, 'jget', jget)
    assert meta.find_qid({'name': 'A'}) == (None, None)


def test_album_mb_keeps_the_album_for_the_next_round_when_genres_fail(meta, lib, monkeypatch):
    add_albums(lib, 1)
    monkeypatch.setattr(meta, 'find_release_group', lambda al: {'id': 'rg1', 'first-release-date': '1999'})
    monkeypatch.setattr(meta, 'release_genres', lambda rg: None)
    monkeypatch.setattr(meta, 'caa_cover', lambda rg, i: False)
    al = lib.q1('SELECT id, title, artist, genre, cover FROM albums')
    assert meta.album_mb(al) is None
    r = lib.q1('SELECT mbid, mb_year, mb_try FROM albums')
    assert (r['mbid'], r['mb_year'], r['mb_try']) == ('rg1', 1999, 0)


def test_work_stops_after_five_network_failures_and_stamps_nothing(meta, lib, monkeypatch):
    add_albums(lib, 10)
    calls = failing(meta, monkeypatch, urllib.error.URLError('no network'))
    meta.work()
    assert len(calls) == meta.Breaker.LIMIT
    assert lib.q1('SELECT max(mb_try) m, max(cover_try) c FROM albums')['m'] == 0
    assert lib.q1('SELECT max(pic_try) p, max(meta_try) q FROM artists')['p'] == 0


def test_work_stamps_what_was_not_found(meta, lib, monkeypatch):
    add_albums(lib, 2)
    failing(meta, monkeypatch, http_error(404))
    meta.work()
    assert all(r['mb_try'] > 0 and r['cover_try'] > 0 and r['cover_src'] == 'none'
               for r in lib.q('SELECT mb_try, cover_try, cover_src FROM albums'))
    r = lib.q1('SELECT pic_try, meta_try FROM artists')
    assert r['pic_try'] > 0 and r['meta_try'] > 0


# ---------------------------------------------------------------- radio
@pytest.fixture
def radio(lib):
    m = load('music', 'radio')
    m.init()
    return m


@pytest.mark.parametrize('url', ['file:///etc/passwd', 'ftp://example.com/x', 'http://127.0.0.1:8097/music/', 'http://[::1]/',
                                 'http://169.254.169.254/latest/meta-data/', 'http://0.0.0.0/', 'gopher://x', ''])
def test_check_url_refuses_local_and_odd_addresses(radio, url):
    with pytest.raises(ValueError):
        radio.check_url(url, True)


def test_stations_may_be_on_the_lan_icons_may_not(radio):
    assert radio.check_url('http://192.168.1.20:8000/live', True)
    with pytest.raises(ValueError):
        radio.check_url('http://192.168.1.20/icon.png', False)
    assert radio.check_url('https://8.8.8.8/x.png', False)


@pytest.mark.parametrize('to', ['http://127.0.0.1/x', 'file:///etc/passwd', 'http://169.254.169.254/'])
def test_redirects_are_checked(radio, to):
    h = radio._Redirects(True)
    req = urllib.request.Request('http://8.8.8.8/stream')
    with pytest.raises(urllib.error.HTTPError):
        h.redirect_request(req, io.BytesIO(), 302, 'Found', {}, to)


def test_fetch_has_no_file_handler(radio):
    with pytest.raises(ValueError):
        radio.fetch('file:///etc/passwd', False, 5)


def test_add_drops_a_favicon_that_is_not_http(radio, lib, monkeypatch):
    fetched = []
    monkeypatch.setattr(radio, 'fetch_icon', lambda i, u: fetched.append(u))
    i = radio.add({'name': 'S', 'url': 'http://example.com/s', 'favicon': 'file:///etc/passwd'})
    assert lib.q1('SELECT favicon FROM stations WHERE id=?', (i,))['favicon'] == ''
    assert fetched == []
    with pytest.raises(ValueError):
        radio.add({'name': 'S', 'url': 'file:///etc/passwd'})


def test_fetch_icon_refuses_the_lan_and_says_so(radio, lib, capsys):
    radio.fetch_icon('r00000000001', 'http://192.168.1.1/admin.png')
    out = capsys.readouterr().out
    assert 'warning' in out and 'http://192.168.1.1/admin.png' in out
    assert not os.path.exists(lib.art_path('st', 'r00000000001'))


def test_resolve_refuses_loopback_in_a_playlist(radio, monkeypatch):
    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(radio, 'fetch', lambda *a, **kw: Resp(b'[playlist]\nFile1=http://127.0.0.1:8097/music/api\n'))
    with pytest.raises(ValueError):
        radio.resolve('http://8.8.8.8/radio.pls')
    with pytest.raises(ValueError):
        radio.resolve('http://127.0.0.1/stream.mp3')
    assert radio.resolve('http://192.168.1.5:8000/stream.mp3') == 'http://192.168.1.5:8000/stream.mp3'


def test_resolve_says_when_the_playlist_fails(radio, monkeypatch, capsys):
    def down(*a, **kw):
        raise urllib.error.URLError('down')
    monkeypatch.setattr(radio, 'fetch', down)
    assert radio.resolve('http://8.8.8.8/radio.m3u') == 'http://8.8.8.8/radio.m3u'
    assert 'http://8.8.8.8/radio.m3u' in capsys.readouterr().out


def test_ffmpeg_gets_only_network_protocols(radio, monkeypatch):
    seen = []
    monkeypatch.setattr(radio.subprocess, 'Popen', lambda args, **kw: seen.append(args))
    radio.ffmpeg_mp3({'url': 'http://8.8.8.8/x.m3u8'})
    a = seen[0]
    assert a[a.index('-protocol_whitelist') + 1] == 'http,https,tcp,tls,crypto'
    assert a.index('-protocol_whitelist') < a.index('-i')
