"""Tube home page: the slow YouTube sections come from a per-profile snapshot and are refreshed in the background."""
import os, sys, threading, time

import pytest
from conftest import ROOT, load

TUBE = os.path.join(ROOT, 'tube') + os.sep
S = {'lg': 'uk', 'gl': 'UA', 'fs': '0'}


@pytest.fixture
def home(tmp_path):
    for name in [n for n, m in list(sys.modules.items()) if (getattr(m, '__file__', None) or '').startswith(TUBE)]:
        del sys.modules[name]
    data = tmp_path / 'data'
    load('tube', 'app', TUBE_DATA=data, TUBE_CACHE=data / 'cache', TUBE_COOKIES_DIR=data / 'cookies',
         SHARED=os.path.join(ROOT, 'shared'))
    ph, common, store = sys.modules['pages_home'], sys.modules['common'], sys.modules['store']
    common.REQ.uid = store.db.d['order'][0]
    calls = []

    def fake_fetch(s):
        calls.append(time.time())
        return {'ytrec': [], 'ytmore': None, 'sec': None, 'feed': None,
                'rec': [{'type': 'video', 'id': 'v%d' % len(calls)}, {'type': 'video', 'id': 'seen'}]}
    real = ph.fetch_sections
    ph.fetch_sections = fake_fetch
    ph._home.clear()
    ph.real_fetch = real
    yield ph, store, calls


def wait_for(cond, timeout=3):
    end = time.time() + timeout
    while time.time() < end and not cond():
        time.sleep(0.02)
    return cond()


def test_first_open_computes_then_serves_the_snapshot(home):
    ph, store, calls = home
    a = ph.home_sections(S)
    b = ph.home_sections(S)
    assert len(calls) == 1 and a['rec'][0]['id'] == b['rec'][0]['id'] == 'v1'


def test_stale_snapshot_is_served_at_once_and_refreshed_in_background(home):
    ph, store, calls = home
    ph.home_sections(S)
    for e in ph._home.values():
        e['t'] -= ph.HOME_FRESH + 1
    t = time.time()
    r = ph.home_sections(S)
    assert time.time() - t < 0.5 and r['rec'][0]['id'] == 'v1'       # the old snapshot, no waiting
    assert wait_for(lambda: len(calls) == 2)
    assert wait_for(lambda: ph.home_sections(S)['rec'][0]['id'] == 'v2')
    assert len(calls) == 2                                            # one refresh, not one per request


def test_watched_videos_leave_the_snapshot_without_a_refresh(home):
    ph, store, calls = home
    ph.home_sections(S)
    store.U()['hist']['seen'] = {'id': 'seen', 'ts': time.time()}
    ids = [v['id'] for v in ph.home_sections(S)['rec']]
    assert 'seen' not in ids and len(calls) == 1


def test_new_subscription_or_other_settings_get_their_own_snapshot(home):
    ph, store, calls = home
    ph.home_sections(S)
    store.U()['subs']['UC' + 'x' * 22] = {'title': 'new'}
    ph.home_sections(S)
    ph.home_sections(dict(S, fs='1'))
    assert len(calls) == 3


def test_profiles_do_not_share_snapshots(home):
    ph, store, calls = home
    ph.home_sections(S)
    store.db.d['users']['u2'] = store.new_user('B', '#e53935')
    sys.modules['common'].REQ.uid = 'u2'
    ph.home_sections(S)
    assert len(calls) == 2


def test_first_fetch_runs_feed_and_recommended_together(home, monkeypatch):
    ph, store, calls = home
    store.U()['subs']['UC' + 'y' * 22] = {'title': 'c'}
    store.U()['hist']['h1'] = {'id': 'h1', 'ts': 1}
    monkeypatch.setattr(ph, 'acc', lambda: False)
    started = []
    gate = threading.Barrier(2, timeout=2)

    def slow(name, value):
        def f(*a, **k):
            started.append(name)
            gate.wait()                         # both must run at the same time, else this times out
            return value
        return f
    monkeypatch.setattr(ph, 'sub_feed', slow('feed', ([], False)))
    monkeypatch.setattr(ph, 'recommended', slow('rec', []))
    r = ph.real_fetch(S)
    assert sorted(started) == ['feed', 'rec'] and r['feed'] == [] and r['rec'] == []
