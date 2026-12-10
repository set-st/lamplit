"""The library: the books folder chosen in Settings and the books in it (a scan shared for SCAN_TTL seconds)."""
import hashlib, os, threading, time
from urllib.parse import quote

from storage import BOOKS, CONFIG, CONVERTED, HOST, DataError, _lock, load_json, save_json

EXTS = ('epub', 'pdf')


def norm(s):
    return s.casefold().replace('ё', 'е')


def book_id(rel):
    return hashlib.sha1(rel.encode('utf-8')).hexdigest()[:12]


def root():
    """The books folder chosen in Settings (reader-data/config.json, also read by fb2-converter), else the built-in one."""
    try:
        r = load_json(CONFIG).get('root') or BOOKS
    except DataError:                            # logged; the built-in folder meanwhile (set_root will not save over it)
        r = BOOKS
    return r if isinstance(r, str) and os.path.isdir(r) else BOOKS


def set_root(path):
    with _lock:
        c = load_json(CONFIG)
        c['root'] = path
        save_json(CONFIG, c)
    _scan_cache.clear()


def allowed_root(path):
    path = os.path.normpath(path)
    return any(path == b or path.startswith(b + '/') for b in (BOOKS, HOST)) and os.path.isdir(path)


SCAN_TTL = 10                                   # seconds a library scan is reused (find_book runs on every request)
_scan_cache = {}
_scan_lock = threading.Lock()


def scan_cached():
    """The scan of the current root, shared (do not modify the dicts); rescanned after SCAN_TTL or a root change."""
    top = root()
    with _scan_lock:
        c = dict(_scan_cache)
        if c.get('root') == top and time.time() - c.get('t', 0) < SCAN_TTL:
            return c['books']
    books = scan_dirs(top)
    with _scan_lock:
        _scan_cache.update(root=top, t=time.time(), books=books)
    return books


def scan():
    """Books of the chosen folder (copies, free to annotate)."""
    return [dict(b) for b in scan_cached()]


def scan_dirs(top):
    """Books of the chosen folder (the author is the first folder), plus EPUBs made from its FB2 files elsewhere."""
    books, seen = [], set()
    for base in ([top, CONVERTED] if top != BOOKS else [top]):
        for d, dirs, files in os.walk(base):
            dirs[:] = [x for x in dirs if not x.startswith('.')]
            for f in files:
                b = _book_entry(top, base, d, f, seen)
                if b:
                    seen.add(b['rel'])
                    books.append(b)
    books.sort(key=lambda b: (norm(b['author']), norm(b['title'])))
    return books


def _book_entry(top, base, d, f, seen):
    """The book of file f in folder d (under base), or None if it is not a new book of this root."""
    if f.startswith('.') or '.' not in f:
        return None
    title, ext = f.rsplit('.', 1)
    if ext.lower() not in EXTS:
        return None
    path = os.path.join(d, f)
    rel = os.path.relpath(path, base).replace(os.sep, '/')
    if rel in seen:
        return None
    if base == CONVERTED and not os.path.exists(os.path.join(top, rel[:-5]) + '.fb2') and \
            not os.path.exists(os.path.join(top, rel[:-5]) + '.fb2.zip'):
        return None                              # made from another folder's FB2
    author = rel.split('/')[0] if '/' in rel else ''
    st = os.stat(path)
    return dict(id=book_id(rel), rel=rel, path=path, author=author, title=title,
                ext=ext.lower(), size=st.st_size, mtime=int(st.st_mtime))


def find_book(bid):
    b = next((b for b in scan_cached() if b['id'] == bid), None)
    return dict(b) if b else None


def file_url(b):
    return '/read/%s/file/%s' % (b['id'], quote(b['rel'].rsplit('/', 1)[-1]))
