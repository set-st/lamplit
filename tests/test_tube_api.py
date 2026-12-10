"""Tube POST endpoints over a local HTTP server (tube/app.py, api.py): offline saving, locking, body cap, save errors."""
import http.client, os, sys, threading, time, urllib.parse
from http.server import ThreadingHTTPServer

import pytest
from conftest import ROOT, load

VID = 'abcdefghijk'
TUBE = os.path.join(ROOT, 'tube') + os.sep


def drop_tube_modules():
    """Forget every module of tube/ (app, store, stream, cache, yt…): each test starts from a fresh import."""
    for name in [n for n, m in list(sys.modules.items()) if (getattr(m, '__file__', None) or '').startswith(TUBE)]:
        del sys.modules[name]


@pytest.fixture
def app(tmp_path):
    drop_tube_modules()
    data = tmp_path / 'data'
    return load('tube', 'app', TUBE_DATA=data, TUBE_CACHE=data / 'cache', TUBE_COOKIES_DIR=data / 'cookies',
                SHARED=os.path.join(ROOT, 'shared'))


def mod(name):
    """A tube module loaded by the app fixture (store, cache, common, account, media_routes…)."""
    return sys.modules[name]


@pytest.fixture
def server(app):
    srv = ThreadingHTTPServer(('127.0.0.1', 0), app.H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()


def post(port, path, form=None, headers=None, body=None):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    if body is None:
        body = urllib.parse.urlencode(form or {}).encode()
    h = {'Content-Type': 'application/x-www-form-urlencoded'}
    h.update(headers or {})
    c.request('POST', '/tube/' + path, body=body, headers=h)
    r = c.getresponse()
    out = r.status, r.read().decode('utf-8', 'replace')
    c.close()
    return out


class FakeJob:
    def __init__(self):
        self.state, self.keep, self.used, self.touched, self.err = 'running', False, False, 0, ''
        self.dir = ''
        self.done_ev = threading.Event()


def wait_for(cond, t=5):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_offline_entry_removed_when_download_fails(app, server, monkeypatch):
    j = FakeJob()
    monkeypatch.setattr(mod('cache'), 'cached', lambda vid, q: None)
    monkeypatch.setattr(mod('stream'), 'start', lambda vid, q: j)
    assert post(server, 'api/offline', {'v': VID, 'on': '1', 'title': 'T'})[0] == 200
    assert VID in mod('store').db.d['users']['u1']['offline']
    assert j.keep                                   # protected from eviction right away
    j.state = 'stopped'                             # evicted by another download
    j.done_ev.set()
    assert wait_for(lambda: VID not in mod('store').db.d['users']['u1']['offline'])


def test_offline_copy_runs_outside_db_lock(app, server, monkeypatch, tmp_path):
    seen = {}

    def save_copy(vid, src):
        got = []

        def probe():
            got.append(mod('store').db.lock.acquire(timeout=1))
            if got[0]:
                mod('store').db.lock.release()
        t = threading.Thread(target=probe)
        t.start()
        t.join()
        seen['free'] = got[0]
    monkeypatch.setattr(mod('cache'), 'cached', lambda vid, q: str(tmp_path))
    monkeypatch.setattr(mod('cache'), 'save_copy', save_copy)
    assert post(server, 'api/offline', {'v': VID, 'on': '1'})[0] == 200
    assert seen == {'free': True}
    assert VID in mod('store').db.d['users']['u1']['offline']


def test_offline_entry_removed_when_copy_fails(app, server, monkeypatch, tmp_path):
    def save_copy(vid, src):
        raise OSError('disk full')
    monkeypatch.setattr(mod('cache'), 'cached', lambda vid, q: str(tmp_path))
    monkeypatch.setattr(mod('cache'), 'save_copy', save_copy)
    assert post(server, 'api/offline', {'v': VID, 'on': '1'})[0] == 500
    assert VID not in mod('store').db.d['users']['u1']['offline']


def test_body_cap(server):
    c = http.client.HTTPConnection('127.0.0.1', server, timeout=10)
    c.putrequest('POST', '/tube/api/pos')
    c.putheader('Content-Length', str(6 << 20))
    c.endheaders()
    assert c.getresponse().status == 413
    c.close()


def test_bad_content_length(server):
    assert post(server, 'api/pos', headers={'Content-Length': '-5'}, body=b'')[0] == 400


def test_save_error_gives_clear_message(app, server, monkeypatch):
    def fail(path, obj):
        raise OSError('read-only file system')
    monkeypatch.setattr(mod('store').db, '_write', fail)
    code, text = post(server, 'api/histclear')
    assert code == 500 and 'save' in text.lower()
    assert 'u1' in mod('store').db.dirty


def test_pos_sets_duration_text(app, server):
    assert post(server, 'api/pos', {'v': VID, 'pos': '10', 'len': '125', 'f': '1'})[0] == 200
    assert mod('store').db.d['users']['u1']['hist'][VID]['dur'] == '2:05'


def test_unknown_post_is_404(server):
    assert post(server, 'api/nope')[0] == 404


def test_channel_thumb_written_under_lock(app, monkeypatch):
    cid = 'UC' + 'a' * 22
    mod('store').db.d['users']['u1']['subs'][cid] = {'title': 'C', 'thumb': '', 'ts': 0}
    monkeypatch.setattr(app.yt, 'channel', lambda *a, **k: ({'title': 'C', 'thumb': 'https://yt3.ggpht.com/x'}, [], None))
    held, release = threading.Event(), threading.Event()

    def hold():
        with mod('store').db.lock:
            held.set()
            release.wait(5)
    threading.Thread(target=hold).start()
    held.wait(5)

    def visit():
        req = mod('common').REQ
        req.uid, req.s, req.path = 'u1', {'lg': 'en', 'th': 'dark', 'q': '720', 'ap': '1', 'sp': '1', 'fs': '1', 'gl': 'UA'}, '/tube/'
        app.p_channel(None, req.s, {}, cid)
    t = threading.Thread(target=visit)
    t.start()
    time.sleep(0.3)
    assert mod('store').db.d['users']['u1']['subs'][cid]['thumb'] == ''      # waits for the lock
    release.set()
    t.join(5)
    assert mod('store').db.d['users']['u1']['subs'][cid]['thumb'] == 'https://yt3.ggpht.com/x'


def test_cookie_import_removes_tmp_on_failure(app, monkeypatch):
    mod('common').REQ.uid = 'u1'
    app.yt.set_ctx('u1', False)

    def fail(*a):
        raise OSError('disk full')
    monkeypatch.setattr(app.os, 'replace', fail)
    with pytest.raises(OSError):
        mod('account').save_cookies('.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tx')
    assert not os.path.exists(app.yt.cookies_path() + '.tmp')


def test_fetch_img_removes_tmp_on_failure(app, monkeypatch):
    monkeypatch.setattr(app.yt, 'http', lambda url, timeout=0: b'img')

    def fail(*a):
        raise OSError('disk full')
    monkeypatch.setattr(app.os, 'replace', fail)
    with pytest.raises(OSError):
        mod('media_routes').fetch_img('https://i.ytimg.com/vi/x/mq.jpg')
    left = [f for _, _, fs in os.walk(mod('common').IMG) for f in fs]
    assert left == []
