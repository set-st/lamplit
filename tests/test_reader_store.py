"""Reader: stored data never wiped on read errors, closed archives, library scan cache, cover markers."""
import gc, json, os, threading, time, warnings, zipfile
import pytest
from test_reader_security import load_reader, make_epub


@pytest.fixture()
def rd(tmp_path):
    return load_reader(tmp_path)


def write(path, text):
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(text)


def read(path):
    with open(path, encoding='utf-8') as fh:
        return fh.read()


def test_missing_file_is_empty(rd):
    assert rd.storage.load_json(rd.storage.PROGRESS) == {}


@pytest.mark.parametrize('fn, args', [
    ('save_progress', ('p1', 'A/b.epub', 0, 0.5, 3)),
    ('add_mark', ('p1', 'A/b.epub', 'b', 0, 0.5, 'x')),
    ('del_mark', ('p1', 'A/b.epub', 'zz')),
])
def test_corrupt_file_is_not_overwritten(rd, fn, args):
    path = rd.storage.MARKS if 'mark' in fn else rd.storage.PROGRESS
    write(path, '{"p0": {"A/b.epub": ')                  # truncated JSON with other profiles' data
    with pytest.raises(rd.storage.DataError):
        getattr(rd.storage, fn)(*args)
    assert read(path) == '{"p0": {"A/b.epub": '
    bad = [n for n in os.listdir(rd.storage.DATA) if n.startswith(os.path.basename(path) + '.bad-')]
    assert len(bad) == 1 and read(os.path.join(rd.storage.DATA, bad[0])) == '{"p0": {"A/b.epub": '


def test_corrupt_file_backed_up_once(rd):
    write(rd.storage.PROGRESS, 'not json')
    for _ in range(3):
        with pytest.raises(rd.storage.DataError):
            rd.storage.progress('p1')
    assert len([n for n in os.listdir(rd.storage.DATA) if '.bad-' in n]) == 1


def test_non_object_json_is_an_error(rd):
    write(rd.storage.PROGRESS, '[1, 2]')
    with pytest.raises(rd.storage.DataError):
        rd.storage.load_json(rd.storage.PROGRESS)


def test_ensure_users_does_not_replace_unreadable_profiles(rd):
    write(rd.storage.PROFILES, '{"users": [{"id": "p1", "name": "A", "col')
    with pytest.raises(rd.storage.DataError):
        rd.storage.ensure_users()
    assert read(rd.storage.PROFILES).endswith('"col')


def test_ensure_users_creates_first_profile(rd):
    rd.storage.ensure_users()
    assert [u['name'] for u in rd.storage.users()] == ['Читач']


def test_save_json_removes_tmp_on_failure(rd):
    with pytest.raises(TypeError):
        rd.storage.save_json(rd.storage.MARKS, {'x': object()})
    assert not os.path.exists(rd.storage.MARKS + '.tmp') and not os.path.exists(rd.storage.MARKS)


def test_parse_epub_closes_the_archive(rd):
    path = rd.library.scan()[0]['path']
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter('always', ResourceWarning)
        rd.epub._cache.clear()
        info = rd.epub.parse_epub(path)
        gc.collect()
    assert info['spine'] == ['OEBPS/ch1.xhtml', 'OEBPS/ch2.xhtml']
    assert not [x for x in w if issubclass(x.category, ResourceWarning)]


def test_find_book_uses_cache_and_root_change_invalidates(rd, tmp_path, monkeypatch):
    calls = []
    real = rd.library.scan_dirs
    monkeypatch.setattr(rd.library, 'scan_dirs', lambda top: calls.append(top) or real(top))
    bid = rd.library.scan()[0]['id']
    for _ in range(5):
        assert rd.library.find_book(bid)['title'] == 'Book'
    assert len(calls) == 1
    other = tmp_path / 'books' / 'Other'
    other.mkdir()
    make_epub(str(other / 'Second.epub'))
    rd.library.set_root(str(other))
    assert [b['title'] for b in rd.library.scan()] == ['Second']
    assert rd.library.find_book(bid) is None


def test_scan_returns_copies(rd):
    rd.library.scan()[0]['pct'] = 50
    assert 'pct' not in rd.library.scan()[0]


def test_cover_transient_error_writes_no_marker(rd, monkeypatch):
    b = rd.library.scan()[0]

    def boom(path):
        raise OSError('NAS went away')
    monkeypatch.setattr(rd.epub, 'cover_image', boom)
    assert rd.epub.thumb_file(b) is None
    assert not [n for n in os.listdir(rd.epub.THUMBS) if n.endswith('.none')]


def test_cover_missing_writes_marker(rd):
    b = rd.library.scan()[0]                                    # the test EPUB's images are not decodable
    assert rd.epub.thumb_file(b) is None
    assert [n for n in os.listdir(rd.epub.THUMBS) if n.endswith('.none')]


def test_cover_broken_epub_writes_marker(rd, tmp_path):
    b = rd.library.scan()[0]
    with open(b['path'], 'wb') as fh:
        fh.write(b'not a zip')
    b['mtime'] += 1
    assert rd.epub.thumb_file(b) is None
    assert [n for n in os.listdir(rd.epub.THUMBS) if n.endswith('.none')]


def test_cover_made_from_real_image(rd, tmp_path):
    from PIL import Image
    import io
    buf = io.BytesIO()
    Image.new('RGB', (300, 450), 'red').save(buf, 'JPEG')
    path = str(tmp_path / 'books' / 'Author' / 'Covered.epub')
    make_epub(path, {'OEBPS/images/cover.jpg': buf.getvalue()})
    rd.library._scan_cache.clear()
    b = next(x for x in rd.library.scan() if x['title'] == 'Covered')
    f = rd.epub.thumb_file(b)
    assert f and f.endswith('.jpg') and os.path.getsize(f) > 0


def test_ensure_users_concurrent_first_requests_make_one_profile(rd, monkeypatch):
    real = rd.storage.users

    def slow_users():                                    # a slow disk: every request sees "no profiles" first
        us = real()
        time.sleep(0.2)
        return us
    monkeypatch.setattr(rd.storage, 'users', slow_users)
    start = threading.Barrier(4)

    def first_request():
        start.wait()
        rd.storage.ensure_users()
    threads = [threading.Thread(target=first_request) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert [u['name'] for u in real()] == ['Читач']
