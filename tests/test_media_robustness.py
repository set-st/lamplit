"""Movies (media/): transactions, background threads, profile store, probing retries, API keys, cache folder."""
import glob, os, sqlite3, subprocess, time
import pytest
from conftest import load, ROOT


@pytest.fixture(scope='module')
def m(tmp_path_factory):
    d = tmp_path_factory.mktemp('media-data')
    host = tmp_path_factory.mktemp('host')
    app = load('media', 'app', MEDIA_DATA=d, MEDIA_HOST=host, SHARED=os.path.join(ROOT, 'shared'), MEDIA_SOURCES='')
    import ui, pages.settings
    return {'lib': app.lib, 'ui': ui, 'app': app, 'play': app.play, 'settings': pages.settings, 'data': str(d), 'host': str(host)}


def add_file(lib, path, i=None):
    lib.ex('INSERT INTO files(id,path,dir,name,size,mtime,added) VALUES(?,?,?,?,?,?,?)',
           (i or lib.fid(path), path, os.path.dirname(path), os.path.basename(path), 10, 1, 1))


# ---------------------------------------------------------------- 1. transactions
def test_tx_rolls_back_on_error_and_next_transaction_works(m):
    lib = m['lib']
    add_file(lib, 'src/a.mkv')
    with pytest.raises(sqlite3.IntegrityError):
        with lib.tx() as db:
            db.execute('INSERT INTO files(id,path) VALUES(?,?)', ('zzzzzzzzzzzz', 'src/b.mkv'))
            db.execute('INSERT INTO files(id,path) VALUES(?,?)', ('yyyyyyyyyyyy', 'src/a.mkv'))   # UNIQUE path
    assert not lib._db.in_transaction
    assert lib.q1('SELECT 1 FROM files WHERE path=?', ('src/b.mkv',)) is None             # rolled back
    with lib.tx() as db:
        db.execute('INSERT INTO files(id,path,dir,added) VALUES(?,?,?,1)', ('xxxxxxxxxxxx', 'src/c.mkv', 'src'))
    assert lib.q1('SELECT 1 FROM files WHERE path=?', ('src/c.mkv',))
    lib.build_dirs()                                                                        # uses tx too
    assert not lib._db.in_transaction


# ---------------------------------------------------------------- 2. flusher survives errors
def test_safe_flush_survives_an_error(m, monkeypatch, capsys):
    app = m['app']
    monkeypatch.setattr(app.db, 'flush', lambda: (_ for _ in ()).throw(OSError('disk full')))
    app.safe_flush()                                     # no exception
    assert 'disk full' in capsys.readouterr().err


# ---------------------------------------------------------------- 3. profile store
def test_store_flush_keeps_failing_user_dirty(m, monkeypatch):
    ui = m['ui']
    st = ui.Store()
    st.data.update({'pa': {'pos': {}}, 'pb': {'pos': {}}})
    st.dirty.update({'pa', 'pb'})
    real = st._write

    def write(path, obj):
        if path.endswith('pa.json'):
            raise OSError('no space')
        real(path, obj)
    monkeypatch.setattr(st, '_write', write)
    st.flush()
    assert st.dirty == {'pa'}
    assert os.path.exists(os.path.join(st.dir, 'pb.json'))


def test_store_keeps_a_corrupt_file_aside(m, monkeypatch, tmp_path):
    ui = m['ui']
    monkeypatch.setattr(ui.lib, 'DATA', str(tmp_path))
    os.makedirs(tmp_path / 'users')
    (tmp_path / 'profiles.json').write_text('{"order": ["p1"], "users": {"p1": {"name": "A", "color": "#fff"}}}')
    (tmp_path / 'users' / 'p1.json').write_text('{broken')
    st = ui.Store()
    assert st.data['p1'] == {'pos': {}}
    assert glob.glob(str(tmp_path / 'users' / 'p1.json.corrupt-*'))
    (tmp_path / 'profiles.json').write_text('not json')
    st = ui.Store()
    assert st.idx == {'order': [], 'users': {}}
    assert glob.glob(str(tmp_path / 'profiles.json.corrupt-*'))
    assert not os.path.exists(tmp_path / 'profiles.json')


# ---------------------------------------------------------------- 4. probing: transient errors are retried
@pytest.fixture
def source(m, monkeypatch):
    lib = m['lib']
    monkeypatch.setitem(lib.CFG, 'sources', [{'name': 'src', 'path': m['host']}])
    open(os.path.join(m['host'], 'v.mkv'), 'wb').write(b'x' * 100)
    lib.ex("DELETE FROM files WHERE path='src/v.mkv'")
    add_file(lib, 'src/v.mkv')
    return 'src/v.mkv'


def row(lib, p):
    return lib.q1('SELECT * FROM files WHERE path=?', (p,))


def test_probe_timeout_is_retried_later(m, source, monkeypatch):
    lib = m['lib']

    def slow(*a, **k):
        raise subprocess.TimeoutExpired('ffprobe', 120)
    monkeypatch.setattr(lib.subprocess, 'run', slow)
    lib.probe_one(source)
    r = row(lib, source)
    assert r['probed'] == 0 and r['tries'] == 1 and r['retry'] > time.time()
    for _ in range(lib.MAX_TRIES):
        lib.probe_one(source)
    assert row(lib, source)['probed'] == 2                # gives up after MAX_TRIES


def test_probe_of_unreachable_file_is_retried(m, source):
    lib = m['lib']
    os.unlink(os.path.join(m['host'], 'v.mkv'))
    lib.probe_one(source)
    assert row(lib, source)['probed'] == 0


def test_probe_without_video_is_final(m, source, monkeypatch):
    lib = m['lib']
    monkeypatch.setattr(lib.subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, b'{"streams": []}', b''))
    lib.probe_one(source)
    assert row(lib, source)['probed'] == 2


def test_probe_unparsable_file_is_final(m, source, monkeypatch):
    lib = m['lib']
    monkeypatch.setattr(lib.subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 1, b'', b'Invalid data found'))
    lib.probe_one(source)
    r = row(lib, source)
    assert r['probed'] == 2 and 'Invalid data' in r['err']


def test_thumb_timeout_is_retried(m, source, monkeypatch):
    lib = m['lib']
    lib.ex('UPDATE files SET probed=1, dur=100, thumb=3 WHERE path=?', (source,))

    def slow(*a, **k):
        raise subprocess.TimeoutExpired('ffmpeg', 90)
    monkeypatch.setattr(lib.subprocess, 'run', slow)
    lib.thumb_one(row(lib, source))
    r = row(lib, source)
    assert r['thumb'] == 0 and r['retry'] > time.time()


def test_probe_queue_skips_files_waiting_for_a_retry(m, source):
    lib = m['lib']
    lib.ex('UPDATE files SET probed=0, retry=? WHERE path<>?', (time.time() + 999, ''))
    assert lib._claim_probe() is None


# ---------------------------------------------------------------- 5. loops survive errors
def test_loop_goes_on_after_an_error(m, monkeypatch):
    lib = m['lib']
    monkeypatch.setattr(lib, 'ERR_PAUSE', 0)
    calls = []

    class Stop(BaseException):
        pass

    def step():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError('boom')
        raise Stop()
    with pytest.raises(Stop):
        lib.forever('test', step)
    assert len(calls) == 2


# ---------------------------------------------------------------- 6. background tasks report errors
def test_bg_logs_and_sets_status(m):
    lib = m['lib']

    def bad():
        raise ValueError('kaput')
    lib.bg(bad).join(5)
    assert 'kaput' in lib.STATUS['err']


# ---------------------------------------------------------------- 9. API keys are not shown
def test_mask_and_update_key(m):
    st, app = m['settings'], m['app']
    assert st.mask_key('abcdefgh1234') == '•••• 1234'
    assert st.mask_key('') == ''
    assert app.new_key('old', {'key': ''}) == 'old'
    assert app.new_key('old', {'key': ' new '}) == 'new'
    assert app.new_key('old', {'key': '', 'clear': '1'}) == ''
    tpl = open(os.path.join(ROOT, 'media', 'templates', 'settings', 'index.html')).read()
    assert 'value="{{ tmdb_key }}"' not in tpl and 'value="{{ deepl_key }}"' not in tpl


# ---------------------------------------------------------------- 10. cache folder must be writable
def test_writable_rejects_a_folder_that_cannot_be_made(m, tmp_path):
    play = m['play']
    (tmp_path / 'f').write_text('x')
    assert not play.writable(str(tmp_path / 'f' / 'cache'))
    assert play.writable(str(tmp_path))


def test_cache_dir_falls_back_when_not_writable(m, monkeypatch, tmp_path):
    play = m['play']
    (tmp_path / 'f').write_text('x')
    monkeypatch.setitem(play.lib.CFG, 'cache_dir', str(tmp_path / 'f' / 'cache'))
    assert play.cache_dir() == play.DEFAULT_CACHE


# ---------------------------------------------------------------- 11. POST route table
class FakeReq:
    headers = {'Cookie': '', 'Accept-Language': 'en'}


def post(app, route, form):
    with pytest.raises(app.R) as e:
        app.H.post(FakeReq(), route, form)
    return e.value


def test_post_handlers_refer_only_to_known_names(m):
    import builtins
    app = m['app']
    for route, fn in app.POST.items():
        assert route.startswith('api/')
        for n in fn.__code__.co_names:      # globals and attributes; leftovers of the old method's locals would be here
            assert n not in ('p', 'ok', 'back', 'self') or hasattr(app, n), (route, n)


def test_post_routes_answer_as_before(m, monkeypatch):
    app = m['app']
    app.REQ.uid = app.pick_user(FakeReq())
    assert post(app, 'api/nothing', {}).code == 404
    assert post(app, 'api/pos', {'id': 'abcdefabcdef', 'p': '50', 'd': '100'}).code == 200
    assert app.POS()['abcdefabcdef']['p'] == 50
    monkeypatch.setattr(app.lib, 'save_config', lambda: None)
    monkeypatch.setattr(app.people, 'deepl_check', lambda k: (None, (1, 2)))
    monkeypatch.setitem(app.lib.CFG, 'deepl_key', 'secret-1234')
    r = post(app, 'api/deepl_key', {'key': ''})
    assert r.code == 303 and app.lib.CFG['deepl_key'] == 'secret-1234'
    post(app, 'api/deepl_key', {'key': '', 'clear': '1'})
    assert app.lib.CFG['deepl_key'] == ''


def test_cache_set_rejects_unwritable_folder(m, monkeypatch, tmp_path):
    app = m['app']
    monkeypatch.setattr(app.lib, 'HOST', str(tmp_path))
    monkeypatch.setattr(app.play, 'writable', lambda p: False)
    moved = []
    monkeypatch.setattr(app.play, 'move_cache', moved.append)
    r = post(app, 'api/cache_set', {'path': str(tmp_path)})
    assert r.code == 303 and 'not%20writable' in r.headers['Location'] and not moved
