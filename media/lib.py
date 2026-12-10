"""Library: configuration, the database (SQLite in /data/media.db), scanning the folders, the status shown in the UI
and the background-thread helpers. Probing files and picking preview frames: jobs.py."""
import collections, contextlib, hashlib, json, os, re, shutil, sqlite3, threading, time, traceback

DATA = os.environ.get('MEDIA_DATA', '/data')
THUMBS = os.path.join(DATA, 'thumbs')
VIDEO_EXT = {'.mkv', '.mp4', '.m4v', '.avi', '.mov', '.wmv', '.mpg', '.mpeg', '.ts', '.m2ts', '.webm', '.flv', '.vob', '.3gp', '.divx', '.ogv'}
SUB_EXT = {'.srt', '.vtt', '.ass', '.ssa'}
SKIP_NAMES = {'lost+found', '@eaDir', '#recycle', '$RECYCLE.BIN', 'System Volume Information', '.AppleDouble', 'Thumbs.db'}
RESCAN_H = float(os.environ.get('MEDIA_RESCAN_HOURS', '6'))
os.makedirs(THUMBS, exist_ok=True)

# ---------------------------------------------------------------- configuration (edited in Settings)
HOST = os.environ.get('MEDIA_HOST', '/host')          # the host folder mounted into the container
CONFIG_PATH = os.path.join(DATA, 'config.json')


def _env_list(name):
    return [x.strip() for x in os.environ.get(name, '').split(',') if x.strip()]


def _default_config():
    """First start: sources from MEDIA_SOURCES ('name=/host/path,...'), the rest from the environment."""
    src = []
    for item in _env_list('MEDIA_SOURCES'):
        n, _, pth = item.partition('=')
        if n and pth:
            src.append({'name': n.strip(), 'path': pth.strip()})
    return {'sources': src, 'exclude': [x.strip('/') for x in _env_list('MEDIA_EXCLUDE')], 'cache_dir': '',
            'cache_gb': float(os.environ.get('MEDIA_CACHE_GB', '20')), 'cache_days': float(os.environ.get('MEDIA_CACHE_DAYS', '14'))}


def load_json(path, default):
    """A JSON file, or default when it is missing. A file that cannot be read is renamed to <name>.corrupt-<time>
    (and logged) before starting empty, so the next save does not overwrite what may still be rescued."""
    try:
        with open(path) as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        bad = '%s.corrupt-%d' % (path, time.time())
        print('unreadable %s (%s), moved to %s' % (path, e, bad), flush=True)
        try:
            os.replace(path, bad)
        except OSError as e2:
            print('cannot move %s: %s' % (path, e2), flush=True)
        return default


CFG = load_json(CONFIG_PATH, None) or _default_config()
for _k, _v in _default_config().items():
    CFG.setdefault(_k, _v)


def save_config():
    tmp = CONFIG_PATH + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump(CFG, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, CONFIG_PATH)


if not os.path.exists(CONFIG_PATH):
    save_config()


def sources():
    return {x['name']: x['path'] for x in CFG['sources']}


def source_ok(path):
    """A source counts as available only if it is a folder with something in it (an unmounted share looks empty)."""
    try:
        return os.path.isdir(path) and bool(os.listdir(path))
    except OSError:
        return False

_db_lock = threading.RLock()
_db = sqlite3.connect(os.path.join(DATA, 'media.db'), check_same_thread=False, isolation_level=None)
_db.row_factory = sqlite3.Row
_db.execute('PRAGMA journal_mode=WAL')
_db.executescript('''
CREATE TABLE IF NOT EXISTS files(
  id TEXT PRIMARY KEY, path TEXT UNIQUE, dir TEXT, name TEXT, size INTEGER, mtime REAL, added REAL,
  dur REAL DEFAULT 0, w INTEGER DEFAULT 0, h INTEGER DEFAULT 0, dar REAL DEFAULT 0, vcodec TEXT DEFAULT '', vprof TEXT DEFAULT '',
  pixfmt TEXT DEFAULT '', fps REAL DEFAULT 0, acodec TEXT DEFAULT '', fmt TEXT DEFAULT '', tracks TEXT DEFAULT '{}',
  probed INTEGER DEFAULT 0, thumb INTEGER DEFAULT 0, thumb_t REAL DEFAULT 0, err TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS files_dir ON files(dir);
CREATE TABLE IF NOT EXISTS subfiles(dir TEXT, name TEXT, src TEXT);
CREATE INDEX IF NOT EXISTS subfiles_dir ON subfiles(dir);
CREATE TABLE IF NOT EXISTS dirs(path TEXT PRIMARY KEY, parent TEXT, name TEXT, n INTEGER, newest REAL, thumbs TEXT);
CREATE INDEX IF NOT EXISTS dirs_parent ON dirs(parent);
''')
for _c, _t in (('tries', 'INTEGER DEFAULT 0'), ('retry', 'REAL DEFAULT 0')):    # transient probe/preview failures
    if _c not in [r[1] for r in _db.execute('PRAGMA table_info(files)')]:
        _db.execute('ALTER TABLE files ADD COLUMN %s %s' % (_c, _t))


@contextlib.contextmanager
def tx():
    """One transaction on the shared connection: COMMIT at the end, ROLLBACK (and re-raise) on any error, so a failed
    block never leaves the connection inside an open transaction."""
    with _db_lock:
        _db.execute('BEGIN')
        try:
            yield _db
            _db.execute('COMMIT')
        except BaseException:
            if _db.in_transaction:
                _db.execute('ROLLBACK')
            raise


def q(sql, args=()):
    with _db_lock:
        return _db.execute(sql, args).fetchall()


def q1(sql, args=()):
    r = q(sql, args)
    return r[0] if r else None


def ex(sql, args=()):
    with _db_lock:
        _db.execute(sql, args)


def fid(path):
    return hashlib.sha1(path.encode('utf-8', 'surrogateescape')).hexdigest()[:12]


def abspath(rel):
    """Library paths are '<source name>/<path inside the source>'."""
    name, _, rest = rel.partition('/')
    base = sources().get(name)
    return os.path.join(base, rest) if base else os.path.join('/nonexistent', rel)


def natkey(s):
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r'(\d+)', s)]


# ---------------------------------------------------------------- names
TAGS = re.compile(r'\b(2160p|1080p|1080i|720p|576p|480p|4k|uhd|bluray|blu-ray|bdrip|brrip|bdremux|remux|web-?dl|webrip|web|hdtv|hdrip|dvdrip|dvd5|dvd9|'
                  r'xvid|divx|x264|x265|h\.?264|h\.?265|hevc|avc|aac|ac3|dts|dd5\.1|10bit|hdr|sdr|lostfilm|newstudio|rus|eng|ukr)\b.*$', re.I)


def title_of(name):
    """Readable title from a file name, without any lookup: 'StarGate.SG-1.S05E01.HEVC.mkv' -> 'StarGate SG-1 S05E01'."""
    stem = os.path.splitext(name)[0]
    t = stem
    if ' ' not in t.strip():
        t = re.sub(r'[._]', ' ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    m = re.search(r'\bS\d{1,2}\s?E\d{1,3}\b', t, re.I)
    cut = TAGS.sub('', t).strip(' -[(')
    if m and m.end() > len(cut):          # keep the episode code even if a tag came first
        cut = t[:m.end()]
    return cut or stem


def dir_title(name):
    """Readable folder name: no [site] prefixes, dots/underscores as spaces, release tags cut off."""
    t = re.sub(r'^\s*(\[[^\]]*\]\s*)+', '', name).strip() or name
    if ' ' not in t:
        t = re.sub(r'[._]', ' ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    cut = TAGS.sub('', t).strip(' -[(')
    return cut or t


def episode(name):
    m = re.search(r'\bS(\d{1,2})\s?E(\d{1,3})\b', name, re.I) or re.search(r'\b(\d{1,2})x(\d{2,3})\b', name)
    return (int(m.group(1)), int(m.group(2))) if m else None


# ---------------------------------------------------------------- status shared with the UI
STATUS = {'phase': 'idle', 'found': 0, 'probe_left': 0, 'thumb_left': 0, 'started': 0, 'finished': 0, 'err': ''}
_scan_lock = threading.Lock()
_thumb_q = collections.deque()
QUIET = {'until': 0}       # somebody is watching: background reading of the library waits (slow network shares)


def quiet(sec=30):
    QUIET['until'] = time.time() + sec


def yield_to_viewers():
    while time.time() < QUIET['until']:
        time.sleep(2)
_thumb_ev = threading.Event()
_probe_ev = threading.Event()


def excluded(rel):
    for e in CFG['exclude']:
        if rel == e or rel.startswith(e + '/') or ('/' not in e and os.path.basename(rel) == e):
            return True
    return False


def walk():
    """({relative path: (size, mtime)} of all video files, names of unavailable sources)."""
    out, down = {}, set()
    subs = []            # (folder, file name) of subtitle files, so pages never list folders on the slow share
    stack = []
    for name, base in sources().items():
        if source_ok(base):
            stack.append(name)
        else:
            down.add(name)
    while stack:
        rel = stack.pop()
        try:
            it = list(os.scandir(abspath(rel)))
        except OSError:
            continue
        for e in it:
            if e.name.startswith('.') or e.name in SKIP_NAMES:
                continue
            r = (rel + '/' + e.name) if rel else e.name
            if excluded(r):
                continue
            try:
                if e.is_dir(follow_symlinks=False):
                    stack.append(r)
                elif os.path.splitext(e.name)[1].lower() in VIDEO_EXT and e.is_file():
                    st = e.stat()
                    if st.st_size > 1024 * 1024:            # skip tiny samples/broken files
                        out[r] = (st.st_size, st.st_mtime)
                elif os.path.splitext(e.name)[1].lower() in SUB_EXT:
                    subs.append((rel, e.name))
            except OSError:
                pass
        STATUS['found'] = len(out)
    with tx() as db:     # folders of an unavailable source keep their list
        db.execute('DELETE FROM subfiles WHERE src NOT IN (%s)' % ','.join('?' * len(down)), sorted(down)) if down else db.execute('DELETE FROM subfiles')
        db.executemany('INSERT INTO subfiles(dir, name, src) VALUES(?, ?, ?)', [(d, n, d.split('/')[0]) for d, n in subs])
    return out, down


ON_SCAN = []         # hook(moves {old id: new id}, added [ids]) after every scan


def find_moves(gone, new):
    """{old path: new path} for files that were moved or renamed: same size and the same name or modification time
    (and only one candidate), so their descriptions, positions and previews are kept."""
    by_size = {}
    for p, (sz, mt) in new.items():
        by_size.setdefault(sz, []).append((p, mt))
    out, taken = {}, set()
    for old, (sz, mt) in gone.items():
        cands = [(p, m) for p, m in by_size.get(sz, []) if p not in taken]
        same = [p for p, m in cands if os.path.basename(p) == os.path.basename(old)] or [p for p, m in cands if abs(m - mt) < 2]
        if len(same) == 1 and sz:
            out[old] = same[0]
            taken.add(same[0])
    return out


def scan():
    if not _scan_lock.acquire(blocking=False):
        return
    try:
        STATUS.update(phase='scan', found=0, started=time.time(), err='')
        files, down = walk()
        files = {p: v for p, v in files.items() if not excluded(p)}
        if down:
            STATUS['err'] = 'unavailable: ' + ', '.join(sorted(down))
        names = set(sources())
        # files of an unavailable source are kept (a share that is down for a while must not wipe its previews);
        # files of a removed source go away
        known = {r['path']: (r['size'], r['mtime']) for r in q('SELECT path,size,mtime FROM files')
                 if r['path'].split('/')[0] not in down or r['path'].split('/')[0] not in names}
        now = time.time()
        gone, new = set(known) - set(files), set(files) - set(known)
        moves = find_moves({p: known[p] for p in gone}, {p: files[p] for p in new})
        _store_scan(files, known, gone, moves, now)
        _move_thumbs(gone, moves)
        _run_scan_hooks({fid(a): fid(b) for a, b in moves.items()}, [fid(p) for p in new - set(moves.values())])
        build_dirs()
        STATUS.update(phase='idle', finished=time.time())
        _probe_ev.set()
        _thumb_ev.set()
    except Exception as e:
        STATUS.update(phase='idle', err=str(e)[:200])
    finally:
        _scan_lock.release()


def _store_scan(files, known, gone, moves, now):
    """The scan's result into the files table: moved rows renamed, gone ones deleted, new ones added, changed ones
    marked for probing again."""
    with tx() as db:
        for old, p in moves.items():         # moved or renamed: the same row (analysis, preview) under the new path
            db.execute('UPDATE files SET id=?,path=?,dir=?,name=? WHERE path=?', (fid(p), p, os.path.dirname(p), os.path.basename(p), old))
        for p in gone - set(moves):
            db.execute('DELETE FROM files WHERE path=?', (p,))
        for p, (sz, mt) in files.items():
            if p in moves.values():
                continue
            if p not in known:
                d = os.path.dirname(p)
                db.execute('INSERT INTO files(id,path,dir,name,size,mtime,added) VALUES(?,?,?,?,?,?,?)',
                            (fid(p), p, d, os.path.basename(p), sz, mt, now))
            elif known[p] != (sz, mt):
                db.execute('UPDATE files SET size=?,mtime=?,probed=0,thumb=0,tries=0,retry=0 WHERE path=?', (sz, mt, p))


def _move_thumbs(gone, moves):
    """Previews follow moved files; those of deleted files go."""
    for old in gone:
        try:
            if old in moves:
                os.makedirs(os.path.dirname(thumb_path(fid(moves[old]))), exist_ok=True)
                os.replace(thumb_path(fid(old)), thumb_path(fid(moves[old])))
            else:
                os.unlink(thumb_path(fid(old)))
        except OSError:
            pass


def _run_scan_hooks(idmoves, added):
    for hook in ON_SCAN:                     # descriptions and positions follow moved files; new episodes get described
        try:
            hook(idmoves, added)
        except Exception as e:
            print('scan hook', hook, e, flush=True)


def build_dirs():
    """Folder table: video count (recursive), newest file, up to 4 files for the preview collage."""
    rows = q('SELECT id,path,dir,added,thumb FROM files')
    agg = {}
    for r in rows:
        d = r['dir']
        while True:
            a = agg.setdefault(d, {'n': 0, 'newest': 0, 'files': []})
            a['n'] += 1
            a['newest'] = max(a['newest'], r['added'])
            a['files'].append((r['path'], r['id']))
            if not d:
                break
            d = os.path.dirname(d)
    with tx() as db:
        db.execute('DELETE FROM dirs')
        for d, a in agg.items():
            fs = sorted(a['files'], key=lambda x: natkey(x[0]))
            # spread the collage over the folder (first files of different subfolders/seasons)
            pick, seen = [], set()
            for p, i in fs:
                sub = p[len(d):].lstrip('/').split('/')[0]
                if sub not in seen:
                    seen.add(sub)
                    pick.append(i)
                if len(pick) == 4:
                    break
            for p, i in fs:
                if len(pick) >= 4:
                    break
                if i not in pick:
                    pick.append(i)
            db.execute('INSERT INTO dirs VALUES(?,?,?,?,?,?)', (d, os.path.dirname(d) if d else None, os.path.basename(d),
                                                                  a['n'], a['newest'], json.dumps(pick)))


# ---------------------------------------------------------------- preview files (made by jobs.py)
def thumb_path(i):
    return os.path.join(THUMBS, i[:2], i + '.jpg')


def reset_all():
    """Full rebuild: forget the analysis and previews of every file (they are made again in the background)."""
    ex("UPDATE files SET probed=0, thumb=0, thumb_t=0, err='', tries=0, retry=0")
    shutil.rmtree(THUMBS, ignore_errors=True)
    os.makedirs(THUMBS, exist_ok=True)


def _scan_round():
    scan()
    time.sleep(max(600, RESCAN_H * 3600))


def scan_loop():
    forever('scan', _scan_round)


# ---------------------------------------------------------------- background work that must not die silently
ERR_PAUSE = 30           # seconds a loop waits after an unexpected error


def forever(name, step):
    """Run step() again and again; an error is logged and the loop goes on after a pause (one bad file or a
    database hiccup must not stop the thread for good)."""
    while True:
        try:
            step()
        except Exception as e:
            traceback.print_exc()
            STATUS['err'] = ('%s: %s' % (name, e))[:200]
            time.sleep(ERR_PAUSE)


def bg(fn, *args):
    """Run fn(*args) in a background thread; an error is logged and shown in Settings (STATUS['err'])."""
    def run():
        try:
            fn(*args)
        except Exception as e:
            traceback.print_exc()
            STATUS['err'] = ('%s: %s' % (getattr(fn, '__name__', 'task'), e))[:200]
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def busy():
    return STATUS['phase'] != 'idle' or STATUS['probe_left'] > 0 or STATUS['thumb_left'] > 0
