"""Music: the scanner (unreadable files are not deleted, one scan at a time), save_image, transcoding, connections."""
import os, subprocess, sys, threading, time
import pytest
from conftest import load

MUSIC_MODS = ('lib', 'meta', 'radio', 'app', 'outputs', 'texts', 'common', 'pages', 'pages_me', 'api', 'audio')


@pytest.fixture
def lib(tmp_path, monkeypatch):
    for k, v in (('DATA', tmp_path / 'data'), ('MUSIC_ROOT', tmp_path / 'root'), ('MUSIC_HOST', tmp_path),
                 ('SHARED', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'shared'))):
        monkeypatch.setenv(k, str(v))
    for m in MUSIC_MODS:
        sys.modules.pop(m, None)
    (tmp_path / 'data').mkdir()
    (tmp_path / 'root').mkdir()
    m = load('music', 'lib')
    m.init()
    yield m
    m.close()


def song(lib, rel, data=b'not really audio'):
    fp = os.path.join(lib.root(), rel)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    with open(fp, 'wb') as f:
        f.write(data)
    return fp


def paths(lib):
    return sorted(r['path'] for r in lib.q('SELECT path FROM tracks'))


# ---------------------------------------------------------------- scan
def test_scan_keeps_a_track_whose_stat_fails(lib, monkeypatch):
    song(lib, 'A/Album/01 One.mp3')
    song(lib, 'A/Album/02 Two.mp3')
    lib.scan()
    assert paths(lib) == ['A/Album/01 One.mp3', 'A/Album/02 Two.mp3']
    real = os.stat

    def flaky(p, *a, **kw):
        if str(p).endswith('02 Two.mp3'):
            raise OSError(5, 'Input/output error')
        return real(p, *a, **kw)
    monkeypatch.setattr(lib.os, 'stat', flaky)
    lib.scan()
    assert paths(lib) == ['A/Album/01 One.mp3', 'A/Album/02 Two.mp3']


def test_scan_keeps_tracks_when_a_folder_cannot_be_read(lib, monkeypatch):
    song(lib, 'A/Album/01 One.mp3')
    song(lib, 'B/Other/01 Three.mp3')
    lib.scan()
    real = os.walk

    def walk(top, onerror=None, **kw):              # folder B unreadable: it looks empty
        if onerror:
            onerror(PermissionError(13, 'Permission denied', os.path.join(top, 'B')))
        for d, dirs, fs in real(top, onerror=onerror, **kw):
            dirs[:] = [x for x in dirs if x != 'B']
            yield d, dirs, fs
    monkeypatch.setattr(lib.os, 'walk', walk)
    lib.scan()
    assert paths(lib) == ['A/Album/01 One.mp3', 'B/Other/01 Three.mp3']


def test_scan_removes_a_track_that_is_really_gone(lib):
    song(lib, 'A/Album/01 One.mp3')
    gone = song(lib, 'A/Album/02 Two.mp3')
    lib.scan()
    os.remove(gone)
    lib.scan()
    assert paths(lib) == ['A/Album/01 One.mp3']


def test_scan_asked_while_scanning_runs_once_more_after(lib, monkeypatch):
    started, release, runs = threading.Event(), threading.Event(), []

    def slow():
        runs.append(time.time())
        started.set()
        release.wait(5)
    monkeypatch.setattr(lib, '_scan', slow)
    t = threading.Thread(target=lib.scan)
    t.start()
    assert started.wait(5)
    t0 = time.time()
    lib.scan()                                     # busy: returns at once, the running scan goes again
    lib.scan()
    assert time.time() - t0 < 1
    release.set()
    t.join(5)
    assert len(runs) == 2
    assert not lib.STATE['scanning']


# ---------------------------------------------------------------- save_image
def png(tmp_path):
    fp = tmp_path / 'x.png'
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=red:s=64x48', '-frames:v', '1', str(fp)],
                   check=True)
    return fp.read_bytes()


def test_save_image_makes_both_sizes_and_leaves_no_temp_files(lib, tmp_path):
    dest = lib.art_path('al', 'abc')
    assert lib.save_image(png(tmp_path), dest)
    assert sorted(os.listdir(os.path.dirname(dest))) == ['abc.jpg', 'abc_s.jpg']


def test_save_image_never_gives_ffmpeg_what_is_not_a_picture(lib, monkeypatch):
    calls = []
    monkeypatch.setattr(lib.subprocess, 'run', lambda *a, **kw: calls.append(a))
    for data in (b'#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:0\n#EXTINF:1,\nfile:///etc/passwd\n', b'ffconcat version 1.0\nfile /etc/passwd\n',
                 b'', b'<svg/>'):
        assert lib.save_image(data, lib.art_path('al', 'bad')) is False
    assert calls == []


def test_save_image_forces_the_image_demuxer(lib, monkeypatch):
    seen = []

    def run(args, **kw):
        seen.append(args)
        return subprocess.CompletedProcess(args, 1, b'', b'')
    monkeypatch.setattr(lib.subprocess, 'run', run)
    assert lib.save_image(b'\xff\xd8\xff#EXTM3U\n', lib.art_path('al', 'x')) is False
    a = seen[0]
    assert a[a.index('-f') + 1] == 'jpeg_pipe' and a[a.index('-i') + 1] == 'pipe:0'
    assert os.listdir(os.path.dirname(lib.art_path('al', 'x'))) == []


def test_image_format_knows_the_usual_kinds(lib):
    assert lib.image_format(b'\x89PNG\r\n\x1a\n....') == 'png_pipe'
    assert lib.image_format(b'GIF89a...') == 'gif'
    assert lib.image_format(b'RIFF\0\0\0\0WEBPVP8 ') == 'webp_pipe'
    assert lib.image_format(b'BM....') == 'bmp_pipe'
    assert lib.image_format(b'RIFF\0\0\0\0WAVEfmt ') is None


def test_close_drops_the_thread_connection(lib):
    c = lib.con()
    lib.close()
    assert lib.con() is not c


# ---------------------------------------------------------------- transcoding
@pytest.fixture
def audio(lib):
    return load('music', 'audio')


def fake_ffmpeg(rc=0, exc=None):
    def run(args, **kw):
        with open(args[-1], 'wb') as f:             # ffmpeg writes some of it before failing
            f.write(b'partial')
        if exc:
            raise exc
        return subprocess.CompletedProcess(args, rc, b'', b'boom')
    return run


@pytest.mark.parametrize('run', [fake_ffmpeg(rc=1), fake_ffmpeg(exc=subprocess.TimeoutExpired('ffmpeg', 600))])
def test_transcoded_keeps_nothing_when_ffmpeg_fails(audio, lib, monkeypatch, run):
    monkeypatch.setattr(audio.subprocess, 'run', run)
    assert audio.transcoded({'id': 'aaaaaaaaaaaa', 'path': 'x.flac'}) is None
    assert os.listdir(lib.CACHE) == []
    assert audio._tc_locks == {}


def test_transcoded_keeps_a_finished_copy(audio, lib, monkeypatch):
    monkeypatch.setattr(audio.subprocess, 'run', fake_ffmpeg(rc=0))
    out = audio.transcoded({'id': 'bbbbbbbbbbbb', 'path': 'x.flac'})
    assert out == os.path.join(lib.CACHE, 'bbbbbbbbbbbb.mp3') and os.listdir(lib.CACHE) == ['bbbbbbbbbbbb.mp3']
    assert audio._tc_locks == {}
