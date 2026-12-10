"""Movies (media/): transactions, background threads, profile store, probing retries, API keys, cache folder."""
import glob, os, sqlite3, subprocess, time
import pytest
from conftest import load, ROOT


@pytest.fixture(scope='module')
def m(tmp_path_factory):
    d = tmp_path_factory.mktemp('media-data')
    host = tmp_path_factory.mktemp('host')
    app = load('media', 'app', MEDIA_DATA=d, MEDIA_HOST=host, SHARED=os.path.join(ROOT, 'shared'), MEDIA_SOURCES='')
    import ui, jobs, episodes, pages.settings, pages.api
    return {'lib': app.lib, 'ui': ui, 'app': app, 'play': app.play, 'settings': pages.settings, 'jobs': jobs,
            'api': pages.api, 'episodes': episodes, 'data': str(d), 'host': str(host)}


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
    lib, jobs = m['lib'], m['jobs']

    def slow(*a, **k):
        raise subprocess.TimeoutExpired('ffprobe', 120)
    monkeypatch.setattr(jobs.subprocess, 'run', slow)
    jobs.probe_one(source)
    r = row(lib, source)
    assert r['probed'] == 0 and r['tries'] == 1 and r['retry'] > time.time()
    for _ in range(jobs.MAX_TRIES):
        jobs.probe_one(source)
    assert row(lib, source)['probed'] == 2                # gives up after MAX_TRIES


def test_probe_of_unreachable_file_is_retried(m, source):
    lib, jobs = m['lib'], m['jobs']
    os.unlink(os.path.join(m['host'], 'v.mkv'))
    jobs.probe_one(source)
    assert row(lib, source)['probed'] == 0


def test_probe_without_video_is_final(m, source, monkeypatch):
    lib, jobs = m['lib'], m['jobs']
    monkeypatch.setattr(jobs.subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, b'{"streams": []}', b''))
    jobs.probe_one(source)
    assert row(lib, source)['probed'] == 2


def test_probe_unparsable_file_is_final(m, source, monkeypatch):
    lib, jobs = m['lib'], m['jobs']
    monkeypatch.setattr(jobs.subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 1, b'', b'Invalid data found'))
    jobs.probe_one(source)
    r = row(lib, source)
    assert r['probed'] == 2 and 'Invalid data' in r['err']


def test_thumb_timeout_is_retried(m, source, monkeypatch):
    lib, jobs = m['lib'], m['jobs']
    lib.ex('UPDATE files SET probed=1, dur=100, thumb=3 WHERE path=?', (source,))

    def slow(*a, **k):
        raise subprocess.TimeoutExpired('ffmpeg', 90)
    monkeypatch.setattr(jobs.subprocess, 'run', slow)
    jobs.thumb_one(row(lib, source))
    r = row(lib, source)
    assert r['thumb'] == 0 and r['retry'] > time.time()


def test_probe_queue_skips_files_waiting_for_a_retry(m, source):
    lib, jobs = m['lib'], m['jobs']
    lib.ex('UPDATE files SET probed=0, retry=? WHERE path<>?', (time.time() + 999, ''))
    assert jobs._claim_probe() is None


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


def test_failing_background_task_of_a_feature_is_logged(m, monkeypatch, capsys):
    lib, episodes = m['lib'], m['episodes']
    monkeypatch.setitem(lib.STATUS, 'err', '')
    monkeypatch.setattr(episodes, '_due', lambda *a: True)

    def bad(*a):
        raise ValueError('season kaput')
    monkeypatch.setattr(episodes, 'season', bad)
    episodes.want([{'kind': 'tv', 'tmdb': 1, 'season': 1}], 'en')
    for _ in range(50):
        if lib.STATUS['err']:
            break
        time.sleep(0.1)
    assert 'season kaput' in lib.STATUS['err'] and '_seasons' in lib.STATUS['err']
    assert 'season kaput' in capsys.readouterr().err


# ---------------------------------------------------------------- 9. API keys are not shown
def test_mask_and_update_key(m):
    st, api = m['settings'], m['api']
    assert st.mask_key('abcdefgh1234') == '•••• 1234'
    assert st.mask_key('') == ''
    assert api.new_key('old', {'key': ''}) == 'old'
    assert api.new_key('old', {'key': ' new '}) == 'new'
    assert api.new_key('old', {'key': '', 'clear': '1'}) == ''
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
    app, api = m['app'], m['api']
    assert app.POST is api.POST
    for route, fn in api.POST.items():
        assert route.startswith('api/')
        for n in fn.__code__.co_names:      # globals and attributes; leftovers of the old method's locals would be here
            assert n not in ('p', 'ok', 'back', 'self') or hasattr(api, n), (route, n)


def test_post_routes_answer_as_before(m, monkeypatch):
    app = m['app']
    app.REQ.uid = app.pick_user(FakeReq())
    assert post(app, 'api/nothing', {}).code == 404
    assert post(app, 'api/pos', {'id': 'abcdefabcdef', 'p': '50', 'd': '100'}).code == 200
    assert m['ui'].POS()['abcdefabcdef']['p'] == 50
    monkeypatch.setattr(app.lib, 'save_config', lambda: None)
    monkeypatch.setattr(m['api'].people, 'deepl_check', lambda k: (None, (1, 2)))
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


def test_coll_post_actions_redirect_as_before(m):
    app = m['app']
    app.REQ.uid = app.pick_user(FakeReq())
    back = app.P + 'colls?x=1'
    assert post(app, 'api/coll', {'a': 'new', 'back': back}).headers['Location'] == back
    r = post(app, 'api/coll', {'a': 'new', 'name': 'Test set', 'kind': 'theme'})
    assert r.code == 303 and r.headers['Location'].endswith('?e=1') and '/coll/' in r.headers['Location']
    cid = r.headers['Location'].split('/coll/')[1].split('?')[0]
    assert post(app, 'api/coll', {'a': 'sg_no', 'back': back}).headers['Location'] == back     # no id: just back
    assert post(app, 'api/coll', {'a': 'rm', 'k': 'x'}).headers['Location'] == app.P + 'colls'  # no collection
    r = post(app, 'api/coll', {'a': 'upd', 'c': cid, 'name': 'Renamed', 'back': back + '#top'})
    loc = r.headers['Location']
    assert loc.startswith(back + '&msg=') and loc.endswith('#top') and m['api'].colls.get(int(cid))['name'] == 'Renamed'
    assert post(app, 'api/coll', {'a': 'del', 'c': cid}).headers['Location'] == app.P + 'colls'
    assert m['api'].colls.get(int(cid)) is None


# ---------------------------------------------------------------- 12. GET route table
def test_get_routes_are_found(m):
    app = m['app']
    assert app.find_route('')[0] is app.GET['']
    assert app.find_route('settings')[0] is app.GET['settings']
    fn, mt = app.find_route('watch/abcdefabcdef')
    assert fn and mt.group(1) == 'abcdefabcdef'
    assert app.find_route('person/12/tr')[1].re.pattern == r'^person/(\d+)/tr$'
    assert app.find_route('d/src/x')[0] is app.GET_RE[0][1]
    assert app.find_route('nothing/here') == (None, None)
