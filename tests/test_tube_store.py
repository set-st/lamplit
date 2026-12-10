"""Tube profiles on disk (tube/store.py Store): unreadable files never drop a profile, failed writes stay pending."""
import json, os, sys

import pytest
from conftest import ROOT, load

TUBE = os.path.join(ROOT, 'tube') + os.sep


def drop_tube_modules():
    """Forget every module of tube/ (app, store, stream, cache, yt…): each test starts from a fresh import."""
    for name in [n for n, m in list(sys.modules.items()) if (getattr(m, '__file__', None) or '').startswith(TUBE)]:
        del sys.modules[name]


@pytest.fixture
def store(tmp_path):
    drop_tube_modules()
    data = tmp_path / 'data'
    load('tube', 'app', TUBE_DATA=data, TUBE_CACHE=data / 'cache', TUBE_COOKIES_DIR=data / 'cookies',
         SHARED=os.path.join(ROOT, 'shared'))
    return sys.modules['store']


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as fh:
        fh.write(text)


def user(name):
    return json.dumps({'name': name, 'color': '#e53935', 'subs': {}, 'hist': {}, 'saved': {}, 'offline': {},
                       'lists': {'wl': {'name': '', 'items': []}, 'likes': {'name': '', 'items': []}}})


def test_corrupt_index_is_kept_aside_and_order_rebuilt(store, tmp_path):
    d = str(tmp_path / 'p')
    write(os.path.join(d, 'profiles.json'), '{"order": [')
    write(os.path.join(d, 'users', 'u1.json'), user('a'))
    write(os.path.join(d, 'users', 'u1733000000000.json'), user('b'))
    st = store.Store(d)
    assert st.d['order'] == ['u1', 'u1733000000000']
    assert any(n.startswith('profiles.json.corrupt-') for n in os.listdir(d))
    with open(os.path.join(d, 'profiles.json')) as fh:
        assert json.load(fh)['order'] == ['u1', 'u1733000000000']


def test_corrupt_profile_stays_in_index(store, tmp_path, capsys):
    d = str(tmp_path / 'p')
    write(os.path.join(d, 'profiles.json'), json.dumps({'order': ['u1', 'u2']}))
    write(os.path.join(d, 'users', 'u1.json'), user('a'))
    write(os.path.join(d, 'users', 'u2.json'), '{broken')
    st = store.Store(d)
    assert st.d['order'] == ['u1']
    assert any(n.startswith('u2.json.corrupt-') for n in os.listdir(os.path.join(d, 'users')))
    assert 'u2' in capsys.readouterr().err
    st.save_index()
    with open(os.path.join(d, 'profiles.json')) as fh:
        assert json.load(fh)['order'] == ['u1', 'u2']       # not silently dropped


def test_failed_write_keeps_profile_dirty(store, tmp_path, monkeypatch):
    st = store.Store(str(tmp_path / 'p'))

    def fail(path, obj):
        raise OSError('read-only file system')
    monkeypatch.setattr(st, '_write', fail)
    st.mark('u1')
    st.flush()                                  # logs, does not raise
    assert 'u1' in st.dirty
    with pytest.raises(store.SaveError):
        st.save('u1')
    assert 'u1' in st.dirty
    monkeypatch.undo()
    st.flush()
    assert st.dirty == set()
