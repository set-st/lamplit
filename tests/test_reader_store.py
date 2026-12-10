"""Reader: stored data never wiped on read errors, closed archives, library scan cache, cover markers."""
import gc, json, os, warnings, zipfile
import pytest
from conftest import ROOT, load
from test_reader_security import make_epub


@pytest.fixture()
def app(tmp_path):
    books, data = tmp_path / 'books', tmp_path / 'data'
    (books / 'Author').mkdir(parents=True)
    data.mkdir()
    make_epub(str(books / 'Author' / 'Book.epub'))
    return load('reader', 'app', BOOKS=books, DATA=data, HOST_DIR=tmp_path / 'host', CONVERTED=tmp_path / 'conv',
                SHARED=os.path.join(ROOT, 'shared'))


def write(path, text):
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(text)


def read(path):
    with open(path, encoding='utf-8') as fh:
        return fh.read()


def test_missing_file_is_empty(app):
    assert app.load_json(app.PROGRESS) == {}


@pytest.mark.parametrize('fn, args', [
    ('save_progress', ('p1', 'A/b.epub', 0, 0.5, 3)),
    ('add_mark', ('p1', 'A/b.epub', 'b', 0, 0.5, 'x')),
    ('del_mark', ('p1', 'A/b.epub', 'zz')),
])
def test_corrupt_file_is_not_overwritten(app, fn, args):
    path = app.MARKS if 'mark' in fn else app.PROGRESS
    write(path, '{"p0": {"A/b.epub": ')                  # truncated JSON with other profiles' data
    with pytest.raises(app.DataError):
        getattr(app, fn)(*args)
    assert read(path) == '{"p0": {"A/b.epub": '
    bad = [n for n in os.listdir(app.DATA) if n.startswith(os.path.basename(path) + '.bad-')]
    assert len(bad) == 1 and read(os.path.join(app.DATA, bad[0])) == '{"p0": {"A/b.epub": '


def test_corrupt_file_backed_up_once(app):
    write(app.PROGRESS, 'not json')
    for _ in range(3):
        with pytest.raises(app.DataError):
            app.progress('p1')
    assert len([n for n in os.listdir(app.DATA) if '.bad-' in n]) == 1


def test_non_object_json_is_an_error(app):
    write(app.PROGRESS, '[1, 2]')
    with pytest.raises(app.DataError):
        app.load_json(app.PROGRESS)


def test_ensure_users_does_not_replace_unreadable_profiles(app):
    write(app.PROFILES, '{"users": [{"id": "p1", "name": "A", "col')
    with pytest.raises(app.DataError):
        app.ensure_users()
    assert read(app.PROFILES).endswith('"col')


def test_ensure_users_creates_first_profile(app):
    app.ensure_users()
    assert [u['name'] for u in app.users()] == ['Читач']


def test_save_json_removes_tmp_on_failure(app):
    with pytest.raises(TypeError):
        app.save_json(app.MARKS, {'x': object()})
    assert not os.path.exists(app.MARKS + '.tmp') and not os.path.exists(app.MARKS)


def test_parse_epub_closes_the_archive(app):
    path = app.scan()[0]['path']
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter('always', ResourceWarning)
        app._cache.clear()
        info = app.parse_epub(path)
        gc.collect()
    assert info['spine'] == ['OEBPS/ch1.xhtml', 'OEBPS/ch2.xhtml']
    assert not [x for x in w if issubclass(x.category, ResourceWarning)]


def test_find_book_uses_cache_and_root_change_invalidates(app, tmp_path, monkeypatch):
    calls = []
    real = app.scan_dirs
    monkeypatch.setattr(app, 'scan_dirs', lambda top: calls.append(top) or real(top))
    bid = app.scan()[0]['id']
    for _ in range(5):
        assert app.find_book(bid)['title'] == 'Book'
    assert len(calls) == 1
    other = tmp_path / 'books' / 'Other'
    other.mkdir()
    make_epub(str(other / 'Second.epub'))
    app.set_root(str(other))
    assert [b['title'] for b in app.scan()] == ['Second']
    assert app.find_book(bid) is None


def test_scan_returns_copies(app):
    app.scan()[0]['pct'] = 50
    assert 'pct' not in app.scan()[0]


def test_cover_transient_error_writes_no_marker(app, monkeypatch):
    b = app.scan()[0]

    def boom(path):
        raise OSError('NAS went away')
    monkeypatch.setattr(app, 'cover_image', boom)
    assert app.thumb_file(b) is None
    assert not [n for n in os.listdir(app.THUMBS) if n.endswith('.none')]


def test_cover_missing_writes_marker(app):
    b = app.scan()[0]                                    # the test EPUB's images are not decodable
    assert app.thumb_file(b) is None
    assert [n for n in os.listdir(app.THUMBS) if n.endswith('.none')]


def test_cover_broken_epub_writes_marker(app, tmp_path):
    b = app.scan()[0]
    with open(b['path'], 'wb') as fh:
        fh.write(b'not a zip')
    b['mtime'] += 1
    assert app.thumb_file(b) is None
    assert [n for n in os.listdir(app.THUMBS) if n.endswith('.none')]


def test_cover_made_from_real_image(app, tmp_path):
    from PIL import Image
    import io
    buf = io.BytesIO()
    Image.new('RGB', (300, 450), 'red').save(buf, 'JPEG')
    path = str(tmp_path / 'books' / 'Author' / 'Covered.epub')
    make_epub(path, {'OEBPS/images/cover.jpg': buf.getvalue()})
    app._scan_cache.clear()
    b = next(x for x in app.scan() if x['title'] == 'Covered')
    f = app.thumb_file(b)
    assert f and f.endswith('.jpg') and os.path.getsize(f) > 0
