"""Tube: saved copies, background saving, job eviction, ffmpeg cleanup (tube/stream.py, cache.py). No network: yt is mocked."""
import os, subprocess, sys, threading, time

import pytest
from conftest import ROOT, load

TUBE = os.path.join(ROOT, 'tube') + os.sep


def drop_tube_modules():
    """Forget every module of tube/ (app, store, stream, cache, yt…): each test starts from a fresh import."""
    for name in [n for n, m in list(sys.modules.items()) if (getattr(m, '__file__', None) or '').startswith(TUBE)]:
        del sys.modules[name]


@pytest.fixture
def stream(tmp_path):
    drop_tube_modules()
    s = load('tube', 'stream', TUBE_CACHE=tmp_path / 'cache', TUBE_COOKIES_DIR=tmp_path / 'cookies')
    os.makedirs(s.cache.CACHE, exist_ok=True)
    return s


def make_src(path, names=('index.m3u8', 's00000.ts', 's00001.ts', 'done', 'meta.json'), body=b'x'):
    os.makedirs(path, exist_ok=True)
    for n in names:
        with open(os.path.join(path, n), 'wb') as fh:
            fh.write(body)
    return str(path)


class FakeJob:
    def __init__(self, state='running', keep=False, touched=0.0, d=''):
        self.state, self.keep, self.touched, self.dir = state, keep, touched, d
        self.stop, self.killed, self.err = False, False, ''
        self.done_ev = threading.Event()

    def kill(self):
        self.killed = True


def test_save_copy_concurrent_callers_do_not_collide(stream, tmp_path):
    src = make_src(tmp_path / 'src')
    errs = []

    def go():
        try:
            stream.cache.save_copy('abcdefghijk', src)
        except Exception as e:      # FileExistsError / missing files before the fix
            errs.append(e)
    ts = [threading.Thread(target=go) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert errs == []
    dst = os.path.join(stream.cache.SAVED, 'abcdefghijk')
    assert sorted(os.listdir(dst)) == sorted(['index.m3u8', 's00000.ts', 's00001.ts', 'done', 'meta.json'])
    assert sorted(os.listdir(stream.cache.SAVED)) == ['abcdefghijk']     # no .tmp / .old leftovers


def test_save_copy_replaces_old_copy(stream, tmp_path):
    make_src(os.path.join(stream.cache.SAVED, 'abcdefghijk'), names=('old.ts', 'done'))
    stream.cache.save_copy('abcdefghijk', make_src(tmp_path / 'src'))
    dst = os.path.join(stream.cache.SAVED, 'abcdefghijk')
    assert 'old.ts' not in os.listdir(dst) and 's00000.ts' in os.listdir(dst)
    assert stream.cache.saved_dir('abcdefghijk') == dst


def test_save_when_done_reports_failed_job(stream, capsys):
    j = FakeJob(state='stopped')
    j.done_ev.set()
    assert stream.cache.save_when_done(j, 'abcdefghijk') is False
    assert j.keep is True
    assert 'abcdefghijk' in capsys.readouterr().err


def test_save_when_done_logs_copy_error(stream, tmp_path, monkeypatch, capsys):
    j = FakeJob(state='done', d=str(tmp_path))
    j.done_ev.set()

    def boom(vid, src):
        raise OSError('disk full')
    monkeypatch.setattr(stream.cache, 'save_copy', boom)
    assert stream.cache.save_when_done(j, 'abcdefghijk') is False
    assert 'disk full' in capsys.readouterr().err


def test_save_when_done_saves_finished_job(stream, tmp_path):
    j = FakeJob(state='done', d=make_src(tmp_path / 'src'))
    j.done_ev.set()
    assert stream.cache.save_when_done(j, 'abcdefghijk') is True
    assert stream.cache.saved_dir('abcdefghijk')


def test_start_never_evicts_kept_job_while_another_exists(stream, monkeypatch):
    monkeypatch.setattr(stream, 'MAX_ACTIVE', 2)
    monkeypatch.setattr(stream, 'Job', lambda vid, q: FakeJob())
    kept = FakeJob(keep=True, touched=1.0)            # older, but saving on the server was requested
    plain = FakeJob(keep=False, touched=100.0)
    stream.cache.jobs.clear()
    stream.cache.jobs.update({('aaaaaaaaaaa', 360): kept, ('bbbbbbbbbbb', 360): plain})
    stream.start('ccccccccccc', 360)
    assert plain.stop and plain.killed
    assert not kept.stop and not kept.killed
    stream.cache.jobs.clear()


class FakeProc:
    def __init__(self, *a, **kw):
        self.rc = None
        self.stderr = self
        self.closed = False
        FakeProc.last = self

    def read(self):
        raise RuntimeError('stderr read failed')

    def close(self):
        self.closed = True

    def poll(self):
        return self.rc

    def kill(self):
        self.rc = -9

    def wait(self, timeout=None):
        return self.rc


def test_job_run_kills_ffmpeg_after_exception(stream, monkeypatch):
    monkeypatch.setattr(stream.yt, 'stream_info', lambda vid: {'title': 't'})
    monkeypatch.setattr(stream.yt, 'pick_formats', lambda info, q: ({'url': 'http://x/'}, None, 360, [360]))
    monkeypatch.setattr(stream, 'pump', lambda *a, **kw: None)
    monkeypatch.setattr(stream.subprocess, 'Popen', FakeProc)
    j = stream.Job('abcdefghijk', 360)
    assert j.done_ev.wait(10)
    assert j.state == 'error' and 'stderr read failed' in j.err
    assert FakeProc.last.rc == -9          # killed, not left blocked on its FIFOs
    assert FakeProc.last.closed


def test_mp4_file_removes_partial_file_on_failure(stream, tmp_path, monkeypatch):
    d = make_src(tmp_path / 'v')

    def fail(cmd, **kw):
        with open(cmd[-1], 'wb') as fh:
            fh.write(b'partial')
        raise subprocess.CalledProcessError(1, cmd)
    monkeypatch.setattr(stream.subprocess, 'run', fail)
    with pytest.raises(subprocess.CalledProcessError):
        stream.cache.mp4_file(d)
    assert not os.path.exists(os.path.join(d, 'video.tmp.mp4'))
    assert d not in stream.cache._mp4_busy


def test_set_meta_logs_write_error(stream, monkeypatch, capsys):
    os.makedirs(os.path.join(stream.cache.CACHE, 'abcdefghijk-360', 'meta.json'))     # a folder: open() for writing fails
    stream.cache.set_meta('abcdefghijk', {'title': 't'})
    assert 'meta.json' in capsys.readouterr().err
