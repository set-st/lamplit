"""Reader: chapter sanitising, EPUB resources, redirects and request limits (regressions of the security review)."""
import http.client, os, sys, threading, types, zipfile
import pytest
from conftest import ROOT, load

READER = os.path.join(ROOT, 'reader')

CHAPTER = '''<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>T</title><style>p{}</style></head><body>
<h1 id="top" class="c1" style="color:red">Chapter</h1>
<p onclick="alert(1)">Text<a href="ch2.xhtml#n1" id="r1">[1]</a>.</p>
<p><img src=x onerror=alert(2)><img src="images/pic.png" alt="pic"/></p>
<p><a href="javascript:alert(3)">js</a><a href=" JaVaScRiPt:alert(4)">js2</a><a href="https://example.org/">web</a></p>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 10 10">
<image width="10" height="10" xlink:href="images/cover.jpg"/></svg>
<svg onload="alert(5)"><script>alert(6)</script></svg>
<iframe src="evil.html"></iframe><form action="/x"><input name="a"/></form><object data="x.swf"></object>
<div/>after<script>alert(7)</script><ruby>漢<rt>kan</rt></ruby>
<table><tr><td colspan="2">cell</td></tr></table>
</body></html>'''
NOTES = '''<html xmlns="http://www.w3.org/1999/xhtml"><body><p id="n1">1. The note text.</p></body></html>'''
OPF = '''<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Book</dc:title></metadata>
<manifest><item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/>
<item id="c2" href="ch2.xhtml" media-type="application/xhtml+xml"/>
<item id="p" href="images/pic.png" media-type="image/png"/></manifest>
<spine><itemref idref="c1"/><itemref idref="c2"/></spine></package>'''


def make_epub(path, extra=None):
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip')
        z.writestr('META-INF/container.xml', '<container><rootfiles><rootfile full-path="OEBPS/content.opf"/>'
                                             '</rootfiles></container>')
        z.writestr('OEBPS/content.opf', OPF)
        z.writestr('OEBPS/ch1.xhtml', CHAPTER)
        z.writestr('OEBPS/ch2.xhtml', NOTES)
        z.writestr('OEBPS/images/pic.png', b'\x89PNG fake')
        z.writestr('OEBPS/images/c.svg', '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
        z.writestr('OEBPS/evil.xhtml', '<html><script>alert(1)</script></html>')
        for name, data in (extra or {}).items():
            z.writestr(name, data)


def load_reader(tmp_path):
    """The reader's modules imported fresh (all of them: they read the data folders on import) for a library of one
    book in tmp_path; a namespace of the modules by name."""
    books, data = tmp_path / 'books', tmp_path / 'data'
    (books / 'Author').mkdir(parents=True)
    data.mkdir()
    make_epub(str(books / 'Author' / 'Book.epub'))
    for name, mod in list(sys.modules.items()):
        if (getattr(mod, '__file__', None) or '').startswith(READER + os.sep):
            del sys.modules[name]
    app = load('reader', 'app', BOOKS=books, DATA=data, HOST_DIR=tmp_path / 'host', CONVERTED=tmp_path / 'conv',
               SHARED=os.path.join(ROOT, 'shared'))
    return types.SimpleNamespace(app=app, **{n: sys.modules[n] for n in
                                            ('storage', 'library', 'epub', 'chapter', 'pages', 'prefs', 'texts')})


@pytest.fixture()
def rd(tmp_path):
    return load_reader(tmp_path)


@pytest.fixture()
def server(rd):
    srv = rd.app.ThreadingHTTPServer(('127.0.0.1', 0), rd.app.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield rd, srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def request(port, method, path, body=None, headers=None):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    c.request(method, path, body=body, headers=headers or {})
    r = c.getresponse()
    out = r.status, dict(r.getheaders()), r.read()
    c.close()
    return out


def chapter(rd):
    b = rd.library.scan()[0]
    info = rd.epub.parse_epub(b['path'])
    with zipfile.ZipFile(b['path']) as z:
        return b, rd.chapter.render_chapter(z, info, info['spine'][0], b['id'])


def test_render_chapter_strips_scripts_handlers_and_dangerous_elements(rd):
    b, (body, notes) = chapter(rd)
    low = body.lower()
    for bad in ('alert', 'onerror', 'onclick', 'onload', 'javascript:', '<script', '<iframe', '<form', '<input',
                '<object', '<svg', 'style=', 'class="c1"', '<style'):
        assert bad not in low, bad


def test_render_chapter_keeps_structure_and_rewrites_links(rd):
    b, (body, notes) = chapter(rd)
    bid = b['id']
    assert '<h1 id="top">Chapter</h1>' in body
    assert 'src="/read/%s/res/OEBPS/images/pic.png"' % bid in body
    assert 'src="/read/%s/res/OEBPS/images/cover.jpg"' % bid in body       # the SVG cover wrapper became <img>
    assert 'href="https://example.org/"' in body
    assert '<ruby>' in body and '<rt>kan</rt>' in body and 'colspan="2"' in body
    assert '<div></div>after' in body or '<div>after</div>' in body
    # the footnote link points to the second spine item and is marked as a note
    assert 'class="fn" data-n="0"' in body and 'href="/read/%s/1#n1"' % bid in body
    assert notes['0']['p'] == ['The note text.']


def test_res_serves_images_and_neutralises_active_content(server):
    rd, port = server
    bid = rd.library.scan()[0]['id']
    st, hd, data = request(port, 'GET', '/read/%s/res/OEBPS/images/pic.png' % bid)
    assert st == 200 and hd['Content-Type'] == 'image/png' and hd['X-Content-Type-Options'] == 'nosniff'
    assert 'Content-Disposition' not in hd
    st, hd, _ = request(port, 'GET', '/read/%s/res/OEBPS/evil.xhtml' % bid)
    assert st == 200 and hd['Content-Type'] == 'application/octet-stream'
    assert hd['Content-Disposition'].startswith('attachment')
    st, hd, _ = request(port, 'GET', '/read/%s/res/OEBPS/images/c.svg' % bid)
    assert hd['Content-Type'] == 'image/svg+xml' and hd['Content-Security-Policy'].startswith('sandbox')
    st, _, _ = request(port, 'GET', '/read/%s/res/OEBPS/missing.png' % bid)
    assert st == 404


def test_res_refuses_huge_members(server, monkeypatch):
    rd, port = server
    monkeypatch.setattr(rd.app, 'MAX_RES', 5)
    bid = rd.library.scan()[0]['id']
    st, _, _ = request(port, 'GET', '/read/%s/res/OEBPS/images/pic.png' % bid)
    assert st == 413


@pytest.mark.parametrize('target', ['//evil.com', '/\\evil.com', '/\t/evil.com', 'https://evil.com'])
def test_set_rejects_offsite_redirects(server, target):
    rd, port = server
    from urllib.parse import quote
    st, hd, _ = request(port, 'GET', '/read/_set?fs=20&r=' + quote(target, safe=''))
    assert st == 302 and hd['Location'] == '/books/'


def test_set_keeps_local_redirect(server):
    rd, port = server
    st, hd, _ = request(port, 'GET', '/read/_set?fs=20&r=%2Fread%2Fsettings')
    assert hd['Location'] == '/read/settings'


@pytest.mark.parametrize('target', ['//evil.com', '/\\evil.com'])
def test_mark_delete_rejects_offsite_redirects(server, target):
    rd, port = server
    from urllib.parse import quote
    bid = rd.library.scan()[0]['id']
    st, hd, _ = request(port, 'POST', '/read/_mark?b=%s&del=x&r=%s' % (bid, quote(target, safe='')),
                        headers={'Content-Length': '0'})
    assert st == 204 and 'Location' not in hd


def test_post_body_is_capped(server):
    rd, port = server
    bid = rd.library.scan()[0]['id']
    st, _, _ = request(port, 'POST', '/read/_mark?b=%s&c=0&y=0&k=q' % bid,
                       headers={'Content-Length': str(rd.app.MAX_BODY + 1)})
    assert st == 413


def test_mark_roundtrip_over_http(server):
    rd, port = server
    bid = rd.library.scan()[0]['id']
    st, _, body = request(port, 'POST', '/read/_mark?b=%s&c=0&y=0.5&k=q' % bid, body=b'x=hello',
                          headers={'Content-Type': 'application/x-www-form-urlencoded'})
    assert st == 200 and b'hello' in body


def test_safe_back(rd):
    assert rd.app.safe_back('/read/x?y=1') == '/read/x?y=1'
    for bad in ('//e.com', '/\\e.com', 'http://e.com', '', '/x\r\nSet-Cookie: a=b'):
        assert rd.app.safe_back(bad, 'D') == 'D'


def test_chapter_and_book_pages_render(server):
    rd, port = server
    bid = rd.library.scan()[0]['id']
    st, _, body = request(port, 'GET', '/read/%s/0' % bid)
    assert st == 200 and b'/read/%s/res/OEBPS/images/pic.png' % bid.encode() in body and b'alert(' not in body
    st, _, _ = request(port, 'GET', '/read/%s/toc' % bid)
    assert st == 200
    st, _, _ = request(port, 'GET', '/books/')
    assert st == 200
