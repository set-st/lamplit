"""Library: scanning the folders, probing files (ffprobe) and picking preview frames. SQLite in /data/media.db."""
import collections, contextlib, hashlib, json, os, re, shutil, sqlite3, subprocess, threading, time, traceback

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
        for old in gone:
            try:
                if old in moves:
                    os.makedirs(os.path.dirname(thumb_path(fid(moves[old]))), exist_ok=True)
                    os.replace(thumb_path(fid(old)), thumb_path(fid(moves[old])))
                else:
                    os.unlink(thumb_path(fid(old)))
            except OSError:
                pass
        idmoves = {fid(a): fid(b) for a, b in moves.items()}
        added = [fid(p) for p in new - set(moves.values())]
        for hook in ON_SCAN:                     # descriptions and positions follow moved files; new episodes get described
            try:
                hook(idmoves, added)
            except Exception as e:
                print('scan hook', hook, e, flush=True)
        build_dirs()
        STATUS.update(phase='idle', finished=time.time())
        _probe_ev.set()
        _thumb_ev.set()
    except Exception as e:
        STATUS.update(phase='idle', err=str(e)[:200])
    finally:
        _scan_lock.release()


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


# ---------------------------------------------------------------- probing
class Transient(Exception):
    """A failure worth another try later (share down, timeout, read error), not a broken file."""


MAX_TRIES = 5            # transient failures before a file is given up (probed/thumb = 2)
RETRY_S = 900            # first retry after 15 min, then doubling


def _reachable(src):
    """Raise Transient when the file cannot be reached now (its share is down or it is being moved)."""
    if not os.path.isfile(src):
        raise Transient('file not reachable')


def probe(rel):
    src = abspath(rel)
    _reachable(src)
    try:
        r = subprocess.run(['ffprobe', '-v', 'error', '-print_format', 'json', '-show_format', '-show_streams', src],
                           capture_output=True, timeout=120)
    except (subprocess.TimeoutExpired, OSError) as e:
        raise Transient(str(e)) from e
    err = r.stderr.decode('utf-8', 'replace').strip()
    if r.returncode != 0 and ('Input/output error' in err or not os.path.isfile(src)):
        raise Transient(err or 'ffprobe failed')
    try:
        j = json.loads(r.stdout or b'{}')
    except ValueError:
        j = {}
    if r.returncode != 0 and not j.get('streams'):
        raise RuntimeError(err or 'ffprobe exit %d' % r.returncode)
    fmt = j.get('format') or {}
    vs = [s for s in j.get('streams', []) if s.get('codec_type') == 'video' and not (s.get('disposition') or {}).get('attached_pic')]
    aus = [s for s in j.get('streams', []) if s.get('codec_type') == 'audio']
    sus = [s for s in j.get('streams', []) if s.get('codec_type') == 'subtitle']
    if not vs:
        raise RuntimeError('no video stream')
    v = vs[0]
    dur = float(fmt.get('duration') or v.get('duration') or 0)
    w, h = int(v.get('width') or 0), int(v.get('height') or 0)
    dar = 0.0
    m = re.match(r'(\d+):(\d+)$', v.get('display_aspect_ratio') or '')
    if m and int(m.group(2)):
        dar = int(m.group(1)) / int(m.group(2))
    if not dar or dar < 0.3 or dar > 4:
        dar = w / h if h else 16 / 9
    fps = 0.0
    m = re.match(r'(\d+)/(\d+)$', v.get('avg_frame_rate') or '')
    if m and int(m.group(2)):
        fps = int(m.group(1)) / int(m.group(2))

    def tags(s):
        t = s.get('tags') or {}
        return t.get('language', ''), t.get('title', '')
    audio = [{'i': k, 'codec': s.get('codec_name', ''), 'ch': s.get('channels', 0), 'lang': tags(s)[0], 'title': tags(s)[1],
              'def': (s.get('disposition') or {}).get('default', 0)} for k, s in enumerate(aus)]
    subs = [{'i': k, 'codec': s.get('codec_name', ''), 'lang': tags(s)[0], 'title': tags(s)[1],
             'forced': (s.get('disposition') or {}).get('forced', 0)} for k, s in enumerate(sus)]
    ex('UPDATE files SET dur=?,w=?,h=?,dar=?,vcodec=?,vprof=?,pixfmt=?,fps=?,acodec=?,fmt=?,tracks=?,probed=1,err=\'\' WHERE path=?',
       (dur, w, h, dar, v.get('codec_name', ''), v.get('profile', ''), v.get('pix_fmt', ''), fps,
        aus[0].get('codec_name', '') if aus else '', fmt.get('format_name', ''), json.dumps({'audio': audio, 'subs': subs}), rel))


def defer(col, key, keyval, e):
    """A transient failure of probing (col 'probed') or of the preview ('thumb'): try again later with a growing pause,
    give up (2) after MAX_TRIES."""
    with _db_lock:
        r = q1('SELECT tries FROM files WHERE %s=?' % key, (keyval,))
        n = (r['tries'] if r else 0) + 1
        ex('UPDATE files SET %s=?,tries=?,retry=?,err=? WHERE %s=?' % (col, key),
           (2 if n >= MAX_TRIES else 0, n, time.time() + RETRY_S * 2 ** (n - 1), str(e)[:200], keyval))


def probe_one(path):
    try:
        probe(path)
        ex('UPDATE files SET tries=0,retry=0 WHERE path=?', (path,))
    except Transient as e:
        defer('probed', 'path', path, e)
    except Exception as e:
        ex('UPDATE files SET probed=2,err=? WHERE path=?', (str(e)[:200], path))


def _probe_left():
    STATUS['probe_left'] = q1('SELECT count(*) c FROM files WHERE probed=3 OR (probed=0 AND retry<=?)', (time.time(),))['c']


def _claim_probe():
    """The next file to probe, marked as in progress (probed=3); None when nothing is due."""
    with _db_lock:
        r = q1('SELECT path FROM files WHERE probed=0 AND retry<=? ORDER BY dir, name LIMIT 1', (time.time(),))
        if r:
            ex('UPDATE files SET probed=3 WHERE path=?', (r['path'],))
    return r


def _probe_round():
    _probe_ev.wait(600)
    _probe_ev.clear()
    while True:
        r = _claim_probe()
        _probe_left()
        if not r:
            break
        try:
            yield_to_viewers()
            probe_one(r['path'])
        finally:
            ex('UPDATE files SET probed=0 WHERE path=? AND probed=3', (r['path'],))     # not left claimed after an error
        _thumb_ev.set()
    _probe_left()


def probe_loop():
    forever('probe', _probe_round)


# ---------------------------------------------------------------- preview frames
def thumb_path(i):
    return os.path.join(THUMBS, i[:2], i + '.jpg')


def frame_stats(gray, w, h):
    """Mean brightness, contrast (std) and sharpness of a small grayscale frame; letterbox bars are ignored."""
    rows = [gray[y * w:(y + 1) * w] for y in range(h)]
    def dark(r):                     # a letterbox row is black across the whole width, not just a dark picture
        return max(r) < 34
    top, bot = 0, h
    while top < h // 3 and dark(rows[top]):
        top += 1
    while bot > h - h // 3 and dark(rows[bot - 1]):
        bot -= 1
    bar = min(top, h - bot)          # bars are symmetric; a dark edge of the picture on one side is not a bar
    top, bot = bar, h - bar
    rows = rows[top:bot] or rows
    px = [p for r in rows for p in r]
    n = len(px)
    mean = sum(px) / n
    std = (sum((p - mean) ** 2 for p in px) / n) ** 0.5
    sh = 0
    for r in rows:
        sh += sum(abs(r[x] - r[x + 1]) for x in range(0, w - 1))
    for y in range(len(rows) - 1):
        a, b = rows[y], rows[y + 1]
        sh += sum(abs(a[x] - b[x]) for x in range(w))
    sharp = sh / (2 * n)
    return mean, std, sharp, top, bot


def score(mean, std, sharp):
    good = 50 <= mean <= 185 and std >= 22
    return good, std + 2.5 * sharp - 0.7 * abs(mean - 112)


GW, GH = 96, 54          # size of the grayscale copy a frame is judged by


def grab(src, t, jpg):
    """Save the frame at second t as a 480px JPEG; return (mean, std, sharp, top, bot) or None."""
    p = subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-ss', '%.2f' % t, '-i', src, '-an', '-sn', '-dn',
                        '-filter_complex', '[0:v:0]scale=480:trunc(480/dar/2)*2,setsar=1,split[a][b];[b]scale=%d:%d,format=gray[g]' % (GW, GH),
                        '-map', '[a]', '-frames:v', '1', '-q:v', '4', '-y', jpg,
                        '-map', '[g]', '-frames:v', '1', '-f', 'rawvideo', '-'], capture_output=True, timeout=90)
    if p.returncode != 0 or len(p.stdout) < GW * GH or not os.path.exists(jpg):
        return None
    return frame_stats(p.stdout[:GW * GH], GW, GH)


def crop_bars(jpg, top, bot):
    """Cut letterbox bars (found by frame_stats) off a saved frame."""
    if (top + GH - bot) <= GH * 0.08:
        return
    cj = jpg + '.c.jpg'
    p = subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-i', jpg, '-vf',
                        'crop=iw:trunc(ih*%d/%d/2)*2:0:trunc(ih*%d/%d)' % (bot - top, GH, top, GH), '-q:v', '4', '-y', cj],
                       capture_output=True, timeout=30)
    if p.returncode == 0 and os.path.exists(cj):
        os.replace(cj, jpg)


def set_thumb(i, jpg, t):
    out = thumb_path(i)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    os.replace(jpg, out)
    ex('UPDATE files SET thumb=1,thumb_t=?,err=\'\' WHERE id=?', (t, i))


def make_thumb(r, pts=None):
    """Look at several frames from the middle of the video (30-70 %), keep the best: not too dark,
    not too bright, with contrast and detail (no fades, credits or motion blur)."""
    dur = r['dur'] or 0
    src = abspath(r['path'])
    tmpd = thumb_path(r['id']) + '.d'
    os.makedirs(tmpd, exist_ok=True)
    forced = pts is not None and len(pts) == 1          # "this frame": take it as it is
    if pts is None:
        pts = [dur * (0.30 + 0.05 * k) for k in range(9)] if dur > 30 else [min(5, dur / 2)]
        pts.sort(key=lambda t: abs(t - dur / 2))         # middle first, then outwards
    best = None
    try:
        for k, t in enumerate(pts):
            jpg = os.path.join(tmpd, '%d.jpg' % k)
            st = grab(src, t, jpg)
            if not st:
                continue
            m, s, sh, top, bot = st
            good, sc = score(m, s, sh)
            if forced:
                good = True
            if not best or (good, sc) > (best[0], best[1]):
                best = (good, sc, jpg, t, top, bot)
            if good and k >= 2 and s > 45 and sh > 9:     # good enough, stop early
                break
        if not best:
            raise RuntimeError('no frame')
        crop_bars(best[2], best[4], best[5])
        set_thumb(r['id'], best[2], best[3])
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)


# ---------------------------------------------------------------- choosing a preview by hand
CANDS = {}               # file id -> {'gen': n, 'items': [{'k', 't', 'ok'}], 'done': bool}
_cands_lock = threading.Lock()
N_CANDS = 6


def cand_dir(i):
    return os.path.join(THUMBS, '_c', i)


def cand_path(i, gen, k):
    return os.path.join(cand_dir(i), '%d-%d.jpg' % (gen, k))


def start_cands(i, more=False):
    """Grab N_CANDS frames spread over the video for the picker (in the background); 'more' shifts them."""
    r = q1('SELECT * FROM files WHERE id=?', (i,))
    if not r:
        return None
    if r['probed'] != 1:
        probe_one(r['path'])
        r = q1('SELECT * FROM files WHERE id=?', (i,))
    dur = r['dur'] or 0
    with _cands_lock:
        old = CANDS.get(i)
        gen = (old['gen'] + 1) if old else 1
        if old and not more and old['items']:
            return old                                   # reopening the window: show what is there
        import random
        off = random.uniform(0, 1) if more else 0.5
        pts = [dur * (0.05 + 0.9 * (k + off) / N_CANDS) for k in range(N_CANDS)] if dur > 30 else [min(5, dur / 2)]
        c = CANDS[i] = {'gen': gen, 'items': [], 'done': False, 'n': len(pts)}
    shutil.rmtree(cand_dir(i), ignore_errors=True)
    os.makedirs(cand_dir(i), exist_ok=True)

    todo = collections.deque(enumerate(pts))
    left = [3]

    def work():                                         # 3 grabbers at once: a frame takes 1-4 s from the NAS
        src = abspath(r['path'])
        while CANDS.get(i) is c:                         # stop when replaced by a newer request
            try:
                k, t = todo.popleft()
            except IndexError:
                break
            jpg = cand_path(i, gen, k)
            try:
                st = grab(src, t, jpg)
                if st:
                    crop_bars(jpg, st[3], st[4])
                    c['items'].append({'k': k, 't': round(t, 2), 'ok': score(st[0], st[1], st[2])[0]})
            except Exception:
                pass
        with _cands_lock:
            left[0] -= 1
            if not left[0]:
                c['done'] = True
    for _ in range(3):
        threading.Thread(target=work, daemon=True).start()
    return c


def pick_cand(i, gen, k):
    c = CANDS.get(i)
    if not c or c['gen'] != gen:
        return False
    it = [x for x in c['items'] if x['k'] == k]
    jpg = cand_path(i, gen, k)
    if not it or not os.path.exists(jpg):
        return False
    set_thumb(i, jpg, it[0]['t'])
    with _cands_lock:
        if CANDS.get(i) is c:
            del CANDS[i]                 # stops the grabbers; the next opening grabs fresh frames
    return True


def other_points(dur, avoid):
    """Another set of frames for "a different preview": random points over 15-85 %, away from the current one."""
    import random
    out = []
    while len(out) < 9 and dur > 30:
        t = dur * random.uniform(0.15, 0.85)
        if abs(t - avoid) > dur * 0.04 and all(abs(t - x) > dur * 0.02 for x in out):
            out.append(t)
    return out or None


def remake_thumb(i, at=None):
    """Regenerate one preview: at a given second, or automatically from other frames than the current one."""
    r = q1('SELECT * FROM files WHERE id=?', (i,))
    if not r:
        return False
    if r['probed'] != 1:
        probe_one(r['path'])
        r = q1('SELECT * FROM files WHERE id=?', (i,))
    if at is not None:
        pts = [max(0.0, min(float(at), (r['dur'] or 1) - 0.5))]
    else:
        pts = other_points(r['dur'] or 0, r['thumb_t'] or 0)
    make_thumb(r, pts)
    return True


def reset_all():
    """Full rebuild: forget the analysis and previews of every file (they are made again in the background)."""
    ex("UPDATE files SET probed=0, thumb=0, thumb_t=0, err='', tries=0, retry=0")
    shutil.rmtree(THUMBS, ignore_errors=True)
    os.makedirs(THUMBS, exist_ok=True)


def want_thumbs(ids):
    """Folder being viewed: make its previews first."""
    for i in reversed(ids):
        _thumb_q.appendleft(i)
    _thumb_ev.set()


def _claim_thumb():
    """The next file for a preview (folders being viewed first), marked as in progress (thumb=3)."""
    r = None
    with _db_lock:          # claim a file (thumb=3: in progress) so the workers do not take the same one
        while _thumb_q:
            i = _thumb_q.popleft()
            r = q1('SELECT * FROM files WHERE id=? AND probed IN (0,1) AND thumb=0', (i,))
            if r:
                break
        if not r:
            r = q1('SELECT * FROM files WHERE probed=1 AND thumb=0 AND retry<=? ORDER BY added DESC, path LIMIT 1', (time.time(),))
        if r:
            ex('UPDATE files SET thumb=3 WHERE id=?', (r['id'],))
    return r


def thumb_one(r):
    """Make the preview of a claimed file (probing it first if needed); failures are recorded, transient ones retried."""
    if r['probed'] == 0:      # a folder being viewed: probe it right here
        ex('UPDATE files SET probed=3 WHERE id=? AND probed=0', (r['id'],))
        probe_one(r['path'])
        r = q1('SELECT * FROM files WHERE id=?', (r['id'],))
        if r['probed'] != 1:
            ex('UPDATE files SET thumb=? WHERE id=?', (0 if r['probed'] == 0 else 2, r['id']))     # 0: retried later
            return
    try:
        _reachable(abspath(r['path']))
        make_thumb(r)
        ex('UPDATE files SET tries=0,retry=0 WHERE id=?', (r['id'],))
    except (Transient, subprocess.TimeoutExpired, OSError) as e:
        defer('thumb', 'id', r['id'], e)
    except Exception as e:
        ex('UPDATE files SET thumb=2,err=? WHERE id=?', (str(e)[:200], r['id']))


def _thumb_round():
    _thumb_ev.wait(600)
    _thumb_ev.clear()
    while True:
        r = _claim_thumb()
        STATUS['thumb_left'] = q1('SELECT count(*) c FROM files WHERE probed=1 AND (thumb=3 OR (thumb=0 AND retry<=?))', (time.time(),))['c']
        if not r:
            break
        try:
            yield_to_viewers()
            thumb_one(r)
        finally:
            ex('UPDATE files SET thumb=0 WHERE id=? AND thumb=3', (r['id'],))      # not left claimed after an error
    STATUS['thumb_left'] = 0


def thumb_loop():
    forever('thumb', _thumb_round)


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


THUMB_WORKERS = int(os.environ.get('MEDIA_THUMB_WORKERS', '2'))
PROBE_WORKERS = int(os.environ.get('MEDIA_PROBE_WORKERS', '3'))


def start():
    ex('UPDATE files SET thumb=0 WHERE thumb=3')         # interrupted by a restart
    ex("UPDATE files SET thumb=0 WHERE thumb=2 AND err LIKE '%CompletedProcess%'")   # old letterbox-crop bug
    shutil.rmtree(os.path.join(THUMBS, '_c'), ignore_errors=True)                   # leftovers of the preview picker
    ex('UPDATE files SET probed=0 WHERE probed=3')
    threading.Thread(target=scan_loop, daemon=True).start()
    for _ in range(PROBE_WORKERS):
        threading.Thread(target=probe_loop, daemon=True).start()
    for _ in range(THUMB_WORKERS):
        threading.Thread(target=thumb_loop, daemon=True).start()


def busy():
    return STATUS['phase'] != 'idle' or STATUS['probe_left'] > 0 or STATUS['thumb_left'] > 0
