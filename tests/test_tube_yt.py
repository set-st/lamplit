"""Tube: the video description HTML (tube/yt.py _desc_html) links only http(s) URLs."""
import html, os, sys

from conftest import ROOT, load

TUBE = os.path.join(ROOT, 'tube') + os.sep


def drop_tube_modules():
    """Forget every module of tube/ (app, store, stream, cache, yt…): each test starts from a fresh import."""
    for name in [n for n, m in list(sys.modules.items()) if (getattr(m, '__file__', None) or '').startswith(TUBE)]:
        del sys.modules[name]


def desc(tmp_path, url):
    drop_tube_modules()
    yt = load('tube', 'yt', TUBE_COOKIES_DIR=tmp_path / 'cookies')
    ad = {'content': 'see here now', 'commandRuns': [
        {'startIndex': 4, 'length': 4, 'onTap': {'innertubeCommand': {'commandMetadata': {'webCommandMetadata': {'url': url}}}}}]}
    return yt._desc_html(ad, 'abcdefghijk', lambda s: html.escape(str(s or ''), quote=True))


def test_http_link_kept(tmp_path):
    assert '<a href="https://example.com/a"' in desc(tmp_path, 'https://example.com/a')


def test_other_schemes_are_text(tmp_path):
    for url in ('javascript:alert(1)', 'JavaScript:alert(1)', 'data:text/html,x', 'vbscript:x'):
        out = desc(tmp_path, url)
        assert '<a' not in out and 'here' in out, url
