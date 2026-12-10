"""Stored data (reader-data): the folders, JSON files that are never saved over when unreadable, reading progress,
bookmarks and quotes, and the profiles ("Who is reading?")."""
import hashlib, json, logging, os, threading, time

BOOKS = os.environ.get('BOOKS', '/books')       # the built-in books folder (./books); Settings may pick another
HOST = os.environ.get('HOST_DIR', '/host')        # the host's folders (/media, read-only) where another can be picked
CONVERTED = os.environ.get('CONVERTED', '/export/fb2')   # EPUBs made from FB2 files of a folder that cannot be written
DATA = os.environ.get('DATA', '/data')
PROGRESS = os.path.join(DATA, 'progress.json')
MARKS = os.path.join(DATA, 'marks.json')
PROFILES = os.path.join(DATA, 'profiles.json')
CONFIG = os.path.join(DATA, 'config.json')
log = logging.getLogger('reader')

_lock = threading.Lock()


class DataError(Exception):
    """A data file exists but cannot be read; nothing may be saved over it."""


_backed_up = set()


def backup_bad(path):
    """Keeps a copy of an unparsable data file (<name>.bad-<timestamp>), once per version of the file."""
    try:
        st = os.stat(path)
        if (path, st.st_mtime_ns, st.st_size) in _backed_up:
            return
        with open(path, 'rb') as src, open('%s.bad-%d' % (path, int(time.time())), 'wb') as dst:
            dst.write(src.read())
        _backed_up.add((path, st.st_mtime_ns, st.st_size))
    except OSError as ex:
        log.error('cannot back up %s: %s', path, ex)


def load_json(path):
    """The file's object; {} only if the file does not exist. Raises DataError if it cannot be read or parsed."""
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    except OSError as ex:
        log.error('cannot read %s: %s', path, ex)
        raise DataError('cannot read %s' % os.path.basename(path)) from ex
    except ValueError as ex:                     # broken JSON (or not UTF-8)
        data = ex
    if not isinstance(data, dict):
        log.error('%s is not a JSON object (%s); a copy is kept as .bad-*', path, data)
        backup_bad(path)
        raise DataError('%s is damaged' % os.path.basename(path))
    return data


def save_json(path, data):
    tmp = path + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise

# ----------------------------------------------------------------------------- progress, bookmarks and quotes


def progress(uid):
    """{book path: {c: chapter, y: fraction, n: chapters, t: when}} of a profile."""
    return load_json(PROGRESS).get(uid, {})


def save_progress(uid, rel, chapter, y, total):
    with _lock:
        a = load_json(PROGRESS)
        p = a.setdefault(uid, {})
        old = p.get(rel, {})
        if old.get('c') != chapter and y is None:
            y = 0.0
        p[rel] = dict(c=chapter, y=old.get('y', 0.0) if y is None else y, n=total, t=time.time())
        save_json(PROGRESS, a)


def book_marks(uid, rel):
    return load_json(MARKS).get(uid, {}).get(rel, [])


def add_mark(uid, rel, kind, c, y, text):
    m = dict(id=hashlib.sha1(('%s%s%s' % (rel, time.time(), text)).encode()).hexdigest()[:10],
             k=kind, c=c, y=round(y, 4), x=text, t=int(time.time()))
    with _lock:
        d = load_json(MARKS)
        d.setdefault(uid, {}).setdefault(rel, []).append(m)
        save_json(MARKS, d)
    return m


def del_mark(uid, rel, mid):
    with _lock:
        d = load_json(MARKS)
        u = d.setdefault(uid, {})
        u[rel] = [m for m in u.get(rel, []) if m.get('id') != mid]
        if not u[rel]:
            del u[rel]
        save_json(MARKS, d)

# ----------------------------------------------------------------------------- profiles (as in Movies and Music)


COLORS = ['#e53935', '#1e88e5', '#43a047', '#fb8c00', '#8e24aa', '#00897b', '#6d4c41', '#3949ab']


def users():
    return load_json(PROFILES).get('users') or []


def _create_user(name):
    """Saves a new profile and returns its id; the caller holds _lock."""
    us = users()
    used = set(u['color'] for u in us)
    color = next((c for c in COLORS if c not in used), COLORS[len(us) % len(COLORS)])
    uid = 'p%d' % int(time.time() * 1000)
    save_json(PROFILES, {'users': us + [dict(id=uid, name=name[:40], color=color)]})
    return uid


def add_user(name):
    with _lock:
        return _create_user(name)


def ren_user(uid, name):
    with _lock:
        us = users()
        for u in us:
            if u['id'] == uid:
                u['name'] = name[:40]
        save_json(PROFILES, {'users': us})


def del_user(uid):
    with _lock:
        us = [u for u in users() if u['id'] != uid]
        if not us:
            return
        save_json(PROFILES, {'users': us})
        for path in (PROGRESS, MARKS):
            d = load_json(path)
            d.pop(uid, None)
            save_json(path, d)


def ensure_users():
    """The first profile; reading made before profiles existed (one progress and marks for everybody) becomes its own.
    Checked again under the lock, so requests arriving together before any profile exists make only one."""
    if users():
        return
    with _lock:
        if users():
            return
        uid = _create_user('Читач')
        p = load_json(PROGRESS)
        if p and any(isinstance(v, dict) and 'c' in v for v in p.values()):
            save_json(PROGRESS, {uid: p})
        m = load_json(MARKS)
        if m and any(isinstance(v, list) for v in m.values()):
            save_json(MARKS, {uid: m})


def avatar(u, size=30):
    return {'size': size, 'fs': int(size * 0.5), 'color': u['color'], 'ini': (u['name'] or '?')[:1].upper()}
