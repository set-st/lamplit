"""The music library: SQLite, the scanner (tags by mutagen, folder names when tags are missing) and album covers."""
import hashlib, json, os, re, sqlite3, subprocess, tempfile, threading, time
import mutagen

DATA = os.environ.get('DATA', '/data')
HOST = os.environ.get('MUSIC_HOST', '/host')          # the host folder in which the library folder is picked (Settings)
CONFIG = os.path.join(DATA, 'config.json')            # {"root": "/host/…"}: set in Settings, read by music and music-out
_cfg = {'mtime': None, 'root': ''}


def root():
    """The library folder: Settings' choice, else MUSIC_ROOT (the first start). Track paths are kept relative to it, so
    the same music in another place keeps its plays, covers and queues."""
    try:
        mt = os.path.getmtime(CONFIG)
    except OSError:
        mt = 0
    if mt != _cfg['mtime']:
        try:
            with open(CONFIG) as f:
                _cfg['root'] = json.load(f).get('root') or ''
        except (OSError, ValueError):
            _cfg['root'] = ''
        _cfg['mtime'] = mt
    return _cfg['root'] or os.environ.get('MUSIC_ROOT', '/host/blackbox_music')


def set_root(path):
    try:
        with open(CONFIG) as f:
            c = json.load(f)
    except (OSError, ValueError):
        c = {}
    c['root'] = path
    with open(CONFIG + '.tmp', 'w') as f:
        json.dump(c, f)
    os.replace(CONFIG + '.tmp', CONFIG)


def path_of(rel):
    return os.path.join(root(), rel)

ART = os.path.join(DATA, 'art')
CACHE = os.path.join(DATA, 'cache')
AUDIO = ('.mp3', '.flac', '.m4a', '.mp4', '.aac', '.ogg', '.oga', '.opus', '.wav', '.wma', '.ape', '.wv')
IMG = ('.jpg', '.jpeg', '.png', '.webp')
RESCAN_HOURS = float(os.environ.get('MUSIC_RESCAN_HOURS', '6'))

_db = threading.local()
LOCK = threading.Lock()                 # writers
ON_SCAN = []                            # called after a scan that changed something
STATE = {'scanning': False, 'done': 0, 'total': 0, 'last': 0, 'changed': 0, 'err': ''}


def con():
    c = getattr(_db, 'c', None)
    if c is None:
        c = sqlite3.connect(os.path.join(DATA, 'music.db'), timeout=30, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.create_function('fold', 1, fold, deterministic=True)     # searching: any case, any alphabet's letters
        c.execute('PRAGMA journal_mode=WAL')
        c.execute('PRAGMA synchronous=NORMAL')
        _db.c = c
    return c


def close():
    """Closes this thread's connection (the web server's threads, one per browser connection, end with it)."""
    c = getattr(_db, 'c', None)
    if c is not None:
        _db.c = None
        c.close()


def q(sql, args=()):
    return con().execute(sql, args).fetchall()


def q1(sql, args=()):
    r = con().execute(sql, args).fetchone()
    return r


def ex(sql, args=()):
    with LOCK:
        c = con()
        c.execute(sql, args)
        c.commit()


def init():
    os.makedirs(os.path.join(ART, 'al'), exist_ok=True)
    os.makedirs(os.path.join(ART, 'ar'), exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    c = con()
    c.executescript('''
    CREATE TABLE IF NOT EXISTS tracks(id TEXT PRIMARY KEY, path TEXT UNIQUE, mtime REAL, size INTEGER,
        title TEXT, artist TEXT, album TEXT, albumartist TEXT, album_id TEXT, artist_id TEXT,
        track INTEGER, disc INTEGER, year INTEGER, genre TEXT, dur REAL, codec TEXT, bitrate INTEGER,
        pic INTEGER, added REAL, seen REAL);
    CREATE INDEX IF NOT EXISTS t_album ON tracks(album_id);
    CREATE INDEX IF NOT EXISTS t_artist ON tracks(artist_id);
    CREATE TABLE IF NOT EXISTS albums(id TEXT PRIMARY KEY, title TEXT, artist TEXT, artist_id TEXT, year INTEGER,
        genre TEXT, dir TEXT, n INTEGER, dur REAL, added REAL, cover INTEGER DEFAULT 0, cover_src TEXT DEFAULT '',
        cover_try REAL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS artists(id TEXT PRIMARY KEY, name TEXT, n_albums INTEGER, n_tracks INTEGER,
        pic INTEGER DEFAULT 0, pic_try REAL DEFAULT 0, mbid TEXT DEFAULT '', qid TEXT DEFAULT '', meta_try REAL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS bios(artist_id TEXT, lang TEXT, text TEXT, url TEXT, PRIMARY KEY(artist_id, lang));
    CREATE TABLE IF NOT EXISTS lyrics(track_id TEXT PRIMARY KEY, synced TEXT, plain TEXT, src TEXT, tried REAL);
    CREATE TABLE IF NOT EXISTS plays(cid TEXT, track_id TEXT, ts REAL);
    CREATE TABLE IF NOT EXISTS playlists(id TEXT PRIMARY KEY, cid TEXT, name TEXT, ts REAL);
    CREATE TABLE IF NOT EXISTS pl_items(pl TEXT, pos INTEGER, track_id TEXT);
    CREATE INDEX IF NOT EXISTS pli ON pl_items(pl, pos);
    CREATE TABLE IF NOT EXISTS mixes(cid TEXT, k TEXT, ids TEXT, ts REAL, PRIMARY KEY(cid, k));
    CREATE TABLE IF NOT EXISTS likes(cid TEXT, track_id TEXT, ts REAL, PRIMARY KEY(cid, track_id));
    CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, name TEXT, color TEXT, ord INTEGER);
    CREATE INDEX IF NOT EXISTS p_cid ON plays(cid, ts);
    CREATE INDEX IF NOT EXISTS p_track ON plays(track_id);
    ''')
    # MusicBrainz per album (meta.py): release group id, its year and genres (used where the tags have none)
    for col in ('mbid TEXT DEFAULT \'\'', 'mb_try REAL DEFAULT 0', 'mb_year INTEGER DEFAULT 0', 'mb_genre TEXT DEFAULT \'\''):
        try:
            c.execute('ALTER TABLE albums ADD COLUMN ' + col)
        except sqlite3.OperationalError:
            pass                              # already there
    c.commit()


def hid(s, n=12):
    return hashlib.sha1(s.encode('utf-8', 'surrogateescape')).hexdigest()[:n]


def norm(s):
    s = (s or '').lower().replace('ё', 'е')
    s = re.sub(r'[\s_]+', ' ', s)
    return s.strip(' .-')


def fold(s):
    """For searching: lower case in every alphabet (SQLite's LIKE folds only Latin), ё = е."""
    return (s or '').casefold().replace('ё', 'е')


def like(q):
    """A LIKE pattern for fold(column) LIKE ? ESCAPE '\\' (the user's % and _ are taken literally)."""
    return '%' + re.sub(r'([%_\\])', r'\\\1', fold(q.strip())) + '%'


LOOKALIKE = str.maketrans('aceiopxykmthb', 'асеіорхукмтнь')


def artist_key(name):
    n = norm(name)
    if re.search('[а-яіїєґ]', n):           # Cyrillic names typed with some Latin letters ("Скрябiн")
        n = n.translate(LOOKALIKE)
    n = re.sub(r'^the ', '', n)
    return re.sub(r'[^\w]+', '', n) or n


# ---------------------------------------------------------------- tags
def _first(t, *keys):
    for k in keys:
        v = t.get(k)
        if v:
            v = v[0] if isinstance(v, list) else v
            v = str(v).strip().strip('\x00')
            if v:
                return v
    return ''


def _num(v):
    m = re.match(r'\s*(\d+)', v or '')
    return int(m.group(1)) if m else 0


def from_path(rel):
    """Artist / album / track / title from the folders and the file name, for files without tags."""
    parts = rel.split('/')
    name = os.path.splitext(parts[-1])[0]
    m = re.match(r'^\s*(\d{1,3})[\s.\-_)]+(.*)$', name)
    num, title = (int(m.group(1)), m.group(2)) if m else (0, name)
    title = re.sub(r'_', ' ', title).strip(' -')
    folders = parts[:-1]
    if folders and re.match(r'(?i)^(cd|disc|disk)\s*\d+$', folders[-1]):
        folders = folders[:-1]
    album = folders[-1] if folders else ''
    year = 0
    m = re.match(r'^\s*[\[(]?((?:19|20)\d\d)[\])]?\s*[-.\s]+(.*)$', album)
    if m:
        year, album = int(m.group(1)), m.group(2)
    artist = folders[0] if len(folders) > 1 else ''
    if ' - ' in title and not artist:
        artist, title = title.split(' - ', 1)
    return {'artist': artist, 'album': album, 'title': title or name, 'track': num, 'year': year}


# the same fields in the three tag families mutagen gives (ID3 frames, MP4 atoms, Vorbis comments / APE)
KEYS = {
    'title': ('TIT2', '\xa9nam', 'title', 'Title'),
    'artist': ('TPE1', '\xa9ART', 'artist', 'Artist'),
    'album': ('TALB', '\xa9alb', 'album', 'Album'),
    'albumartist': ('TPE2', 'aART', 'albumartist', 'album artist', 'Album Artist'),
    'track': ('TRCK', 'trkn', 'tracknumber', 'Track'),
    'disc': ('TPOS', 'disk', 'discnumber', 'Disc'),
    'year': ('TDRC', 'TYER', 'TDOR', '\xa9day', 'date', 'originaldate', 'year', 'Year'),
    'genre': ('TCON', '\xa9gen', 'genre', 'Genre'),
}


def _val(v):
    if v is None:
        return ''
    if hasattr(v, 'text'):                  # an ID3 frame
        v = v.text
    if isinstance(v, (list, tuple)):
        if not v:
            return ''
        v = v[0]
        if isinstance(v, tuple):            # MP4 trkn / disk: (number, total)
            v = v[0]
    return str(v).strip().strip('\x00')


def fix_enc(v):
    """Cyrillic tags written in Windows-1251 but read as Latin-1 ("Ïôîôí÷åñòàí" -> "Пропоганда"): decoded again."""
    if not v or any(ord(c) > 255 for c in v):
        return v
    hi = sum(1 for c in v if ord(c) >= 0xC0)
    if hi < 2 or hi * 3 < sum(1 for c in v if c.isalpha()):
        return v
    try:
        w = v.encode('latin-1').decode('cp1251')
    except (UnicodeError, ValueError):
        return v
    return w if sum(1 for c in w if 'а' <= c.lower() <= 'я' or c in 'іїєґІЇЄҐёЁ') >= hi * 0.8 else v


def tag(tags, field):
    for k in KEYS[field]:
        try:
            if k in tags:
                v = fix_enc(_val(tags[k]))
                if v:
                    return v
        except (KeyError, ValueError, TypeError):
            pass
    return ''


def open_small(fp):
    """A file for reading a few kilobytes here and there (tags): unbuffered and without read-ahead. On a network share
    the kernel otherwise fetches megabytes around every read: tags of a 4 MB song cost 6 MB of traffic instead of 40 KB."""
    fh = open(fp, 'rb', buffering=0)
    try:
        os.posix_fadvise(fh.fileno(), 0, 0, os.POSIX_FADV_RANDOM)
    except (AttributeError, OSError):
        pass
    return fh


def read_tags(fp, rel):
    """Tags of an audio file, opened once (on a network share every opening costs a lot)."""
    try:
        with open_small(fp) as fh:
            m = mutagen.File(fh)
    except Exception:
        m = None
    tags = getattr(m, 'tags', None) or {}
    fb = from_path(rel)
    info = getattr(m, 'info', None)
    out = {
        'title': tag(tags, 'title') or fb['title'],
        'artist': tag(tags, 'artist') or tag(tags, 'albumartist') or fb['artist'],
        'album': tag(tags, 'album') or fb['album'],
        'albumartist': tag(tags, 'albumartist'),
        'track': _num(tag(tags, 'track')) or fb['track'],
        'disc': _num(tag(tags, 'disc')),
        'year': _num(tag(tags, 'year')) or fb['year'],
        'genre': tag(tags, 'genre'),
        'dur': float(getattr(info, 'length', 0) or 0),
        'bitrate': int((getattr(info, 'bitrate', 0) or 0) / 1000),
        'codec': (type(m).__name__ if m is not None else '').lower(),
        'pic': 0,
    }
    if out['year'] < 1000 or out['year'] > 2100:
        out['year'] = 0
    try:
        keys = [str(k) for k in tags.keys()]
        if getattr(m, 'pictures', None) or any(k.startswith('APIC') for k in keys) or 'covr' in keys \
                or 'METADATA_BLOCK_PICTURE' in keys or 'metadata_block_picture' in keys:
            out['pic'] = 1
        if out['codec'] == 'mp4' and getattr(info, 'codec', '') == 'alac':
            out['codec'] = 'alac'
    except Exception:
        pass
    return out


def embedded_picture(fp):
    """Bytes of the picture inside an audio file (front cover first), or None."""
    try:
        with open_small(fp) as fh:
            m = mutagen.File(fh)
    except Exception:
        return None
    if m is None:
        return None
    pics = list(getattr(m, 'pictures', None) or [])
    tags = getattr(m, 'tags', None) or {}
    try:
        for k in list(tags.keys()):
            if str(k).startswith('APIC'):
                pics.append(tags[k])
        if 'covr' in tags and tags['covr']:
            return bytes(tags['covr'][0])
        for k in ('METADATA_BLOCK_PICTURE', 'metadata_block_picture'):
            if k in tags:
                import base64
                from mutagen.flac import Picture
                for v in tags[k]:
                    pics.append(Picture(base64.b64decode(v)))
    except Exception:
        pass
    if not pics:
        return None
    pics.sort(key=lambda p: 0 if getattr(p, 'type', 3) == 3 else 1)
    return pics[0].data


# ---------------------------------------------------------------- images (resized by ffmpeg, no Python imaging)
# what a picture starts with -> the ffmpeg demuxer of that format only (a "picture" that is really a playlist or anything
# else ffmpeg could open never reaches a demuxer that would read other files or URLs)
MAGIC = ((b'\xff\xd8\xff', 'jpeg_pipe'), (b'\x89PNG\r\n\x1a\n', 'png_pipe'), (b'GIF87a', 'gif'), (b'GIF89a', 'gif'),
         (b'BM', 'bmp_pipe'))


def image_format(data):
    """The ffmpeg demuxer for these bytes (JPEG, PNG, GIF, WebP, BMP), else None."""
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'webp_pipe'
    return next((f for m, f in MAGIC if data.startswith(m)), None)


def save_image(data, dest, size=600):
    """Write an image (bytes) as a JPEG at most size px wide (and a 240 px copy dest_s.jpg). True when done."""
    fmt = image_format(data or b'')
    if not fmt:
        return False
    for px, out in ((size, dest), (240, dest[:-4] + '_s.jpg')):
        try:
            fd, tmp = tempfile.mkstemp(suffix='.tmp.jpg', dir=os.path.dirname(out))      # unique: two savers never share it
        except OSError:
            return False
        os.close(fd)
        try:
            r = subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', fmt, '-i', 'pipe:0', '-frames:v', '1',
                                '-vf', "scale='min(%d,iw)':-2" % px, '-q:v', '4', '-update', '1', tmp],
                               input=data, capture_output=True, timeout=60)
            if r.returncode != 0 or not os.path.getsize(tmp):
                return False
            os.replace(tmp, out)
        except (OSError, subprocess.SubprocessError):
            return False
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    return True


def art_path(kind, i, small=False):
    return os.path.join(ART, kind, i + ('_s' if small else '') + '.jpg')


def folder_image(d):
    """The cover picture of an album folder: cover / folder / front first, else the biggest picture in it."""
    try:
        names = [n for n in os.listdir(d) if n.lower().endswith(IMG)]
    except OSError:
        return None
    if not names:
        return None
    def rank(n):
        b = n.lower()
        for i, w in enumerate(('cover', 'folder', 'front', 'albumart')):
            if w in b:
                return (i, 0)
        try:
            return (9, -os.path.getsize(os.path.join(d, n)))
        except OSError:
            return (9, 0)
    names.sort(key=rank)
    return os.path.join(d, names[0])


def ensure_local_cover(al):
    """Cover of an album from its files: embedded picture, else a picture in its folder (or a CD subfolder)."""
    dest = art_path('al', al['id'])
    rows = q('SELECT path FROM tracks WHERE album_id=? AND pic=1 ORDER BY disc, track LIMIT 1', (al['id'],))
    if rows:
        data = embedded_picture(path_of(rows[0]['path']))
        if data and save_image(data, dest):
            return 'tag'
    d = path_of(al['dir'])
    cands = [d]
    try:
        cands += [os.path.join(d, n) for n in sorted(os.listdir(d)) if os.path.isdir(os.path.join(d, n))
                  and re.match(r'(?i)^(cd|disc|disk|covers?|scans?|artwork)', n)]
    except OSError:
        pass
    for c in cands:
        fp = folder_image(c)
        if fp:
            try:
                with open(fp, 'rb') as f:
                    if save_image(f.read(), dest):
                        return 'folder'
            except OSError:
                pass
    return ''


# ---------------------------------------------------------------- scanning
def album_dir(rel):
    d = os.path.dirname(rel)
    if re.match(r'(?i)^(cd|disc|disk)\s*\d+', os.path.basename(d)):
        d = os.path.dirname(d)
    return d


_scan_lock = threading.Lock()
_again = threading.Event()              # asked for while a scan ran (the folder changed in Settings): one more after it


def scan():
    _again.set()
    while _again.is_set() and _scan_lock.acquire(blocking=False):     # busy: the running scan sees the flag
        try:
            _again.clear()
            STATE.update(scanning=True, done=0, total=0, changed=0)
            _scan()
        except Exception:
            import traceback
            traceback.print_exc()
        finally:
            STATE.update(scanning=False, last=time.time())
            _scan_lock.release()


def _walk(top, errs):
    """Audio files under top (relative paths); folders that could not be read go to errs."""
    files = []
    for d, dirs, fs in os.walk(top, onerror=errs.append):
        dirs[:] = sorted(x for x in dirs if not x.startswith('.') and x != '@eaDir')
        for f in fs:
            if f.lower().endswith(AUDIO) and not f.startswith('._'):
                files.append(os.path.relpath(os.path.join(d, f), top))
    return files


def _changed(top, files, old, errs):
    """The files to read again: (rel, stat, new). Every file found leaves `old` (even one stat cannot read now), so what
    stays in `old` is gone for sure."""
    todo = []
    for rel in files:                        # unchanged files (same time and size) are not opened
        o = old.pop(rel, None)
        try:
            st = os.stat(os.path.join(top, rel))
        except OSError as e:
            errs.append(e)
            continue
        if o and abs(o[0] - st.st_mtime) < 1 and o[1] == st.st_size:
            continue
        todo.append((rel, st, o is None))
    return todo


def _scan():
    ROOT = root()
    if not os.path.isdir(ROOT):
        print('music: the music folder %s is not there (not mounted?), nothing changed' % ROOT)
        STATE['err'] = 'missing'
        return
    STATE['err'] = ''
    errs = []
    files = _walk(ROOT, errs)
    if not files and not os.listdir(ROOT):
        print('music: the music folder is empty or not mounted, nothing changed')
        return
    STATE['total'] = len(files)
    old = {r['path']: (r['mtime'], r['size']) for r in q('SELECT path, mtime, size FROM tracks')}
    todo = _changed(ROOT, files, old, errs)
    STATE.update(done=len(files) - len(todo))
    changed = _read_all(ROOT, todo)
    if errs:                 # a folder or file could not be read: what seems gone may be there, nothing is removed
        print('music: %d folders / files could not be read (%s), no track removed this time' % (len(errs), errs[0]))
    elif old:                # files that are gone
        with LOCK:
            c = con()
            c.executemany('DELETE FROM tracks WHERE path=?', [(p,) for p in old])
            c.commit()
        changed += len(old)
    STATE['changed'] = changed
    if changed or not q1('SELECT 1 FROM albums LIMIT 1'):
        group()
        for f in ON_SCAN:
            try:
                f()
            except Exception:
                import traceback
                traceback.print_exc()
    print('music: scan done, %d files, %d changed' % (len(files), changed))


def _read_all(top, todo):
    """Tags of the new and changed files into the database; how many."""
    now = time.time()

    def one(job):
        rel, st, new = job
        t = read_tags(os.path.join(top, rel), rel)
        return (hid(rel), rel, st.st_mtime, st.st_size, t['title'], t['artist'], t['album'], t['albumartist'],
                t['track'], t['disc'], t['year'], t['genre'], t['dur'], t['codec'], t['bitrate'], t['pic'],
                now if new else None)
    # several files at once: a network share answers slowly, but to many requests in parallel
    from concurrent.futures import ThreadPoolExecutor
    batch, changed = [], 0
    with ThreadPoolExecutor(8) as pool:
        for row in pool.map(one, todo):
            batch.append(row)
            STATE['done'] += 1
            changed += 1
            if len(batch) >= 200:
                _write(batch)
                batch = []
    _write(batch)
    return changed


def _write(batch):
    if not batch:
        return
    with LOCK:
        c = con()
        for b in batch:
            c.execute('''INSERT INTO tracks(id, path, mtime, size, title, artist, album, albumartist, track, disc, year,
                genre, dur, codec, bitrate, pic, added) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET mtime=excluded.mtime, size=excluded.size, title=excluded.title,
                artist=excluded.artist, album=excluded.album, albumartist=excluded.albumartist, track=excluded.track,
                disc=excluded.disc, year=excluded.year, genre=excluded.genre, dur=excluded.dur, codec=excluded.codec,
                bitrate=excluded.bitrate, pic=excluded.pic''', b[:16] + ((b[16] or time.time()),))
        c.commit()


def clean_album(t):
    """Release details some rips put into the album tag ("Back In Black [1997, Albert, 7243 8 23766 2 0]", "Hardwired [BLCKND031-2D]") are dropped."""
    t = (t or '').strip()
    return re.sub(r'\s*\[[^\]]*(?:,|\d{3})[^\]]*\]\s*$', '', t) or t


def fix_encodings():
    """Tags already in the database with that mistake."""
    rows = q('SELECT id, title, artist, album, albumartist, genre FROM tracks')
    upd = []
    for r in rows:
        new = [fix_enc(r[k]) for k in ('title', 'artist', 'album', 'albumartist', 'genre')]
        if new != [r[k] for k in ('title', 'artist', 'album', 'albumartist', 'genre')]:
            upd.append(tuple(new) + (r['id'],))
    if upd:
        with LOCK:
            c = con()
            c.executemany('UPDATE tracks SET title=?, artist=?, album=?, albumartist=?, genre=? WHERE id=?', upd)
            c.commit()
    return len(upd)


def group():
    """Albums: the tracks of one folder (CD1/CD2 subfolders joined) with the same album tag; the album's artist is the
    album artist tag, else the artist of most of its tracks, else "Various Artists". Artists come from both."""
    rows = q('SELECT id, path, title, artist, album, albumartist, year, genre, dur, added, track, disc FROM tracks')
    albums = {}
    for r in rows:
        k = album_dir(r['path']) + '\x00' + norm(r['album'])
        albums.setdefault(k, []).append(r)
    al_rows, tr_upd, artists = [], [], {}

    def add_artist(name, album=False):
        key = artist_key(name)
        if not key:
            return ''
        a = artists.setdefault(key, {'id': hid('ar:' + key, 10), 'names': {}, 'albums': 0, 'tracks': 0})
        a['names'][name] = a['names'].get(name, 0) + 1
        if album:
            a['albums'] += 1
        return a['id']

    for k, trs in albums.items():
        d, _, an = k.partition('\x00')
        aa = [t['albumartist'] for t in trs if t['albumartist']]
        if aa:
            artist = max(set(aa), key=aa.count)
        else:
            names = [t['artist'] for t in trs if t['artist']]
            top = max(set(names), key=names.count) if names else ''
            artist = top if names and names.count(top) * 2 >= len(names) else ('Various Artists' if names else '')
        title = clean_album(trs[0]['album']) or os.path.basename(d) or '—'
        aid = hid('al:' + k)
        arid = add_artist(artist, True) if artist else ''
        years = [t['year'] for t in trs if t['year']]
        genres = [t['genre'] for t in trs if t['genre']]
        al_rows.append((aid, title, artist, arid, max(set(years), key=years.count) if years else 0,
                        max(set(genres), key=genres.count) if genres else '', d, len(trs), sum(t['dur'] or 0 for t in trs),
                        min(t['added'] or 0 for t in trs)))
        for t in trs:
            tid = add_artist(t['artist']) if t['artist'] else arid
            tr_upd.append((aid, tid, t['id']))
    store_groups(al_rows, tr_upd, artists)
    fill_from_mb()
    covers()


def store_groups(al_rows, tr_upd, artists):
    """group()'s albums and artists into the database (what metadata found for them is kept), the tracks linked."""
    # track counts per artist
    cnt = {}
    for _, tid, _ in tr_upd:
        cnt[tid] = cnt.get(tid, 0) + 1
    with LOCK:
        c = con()
        keep_al = {r['id']: r for r in c.execute('SELECT id, cover, cover_src, cover_try, mbid, mb_try, mb_year, mb_genre FROM albums').fetchall()}
        keep_ar = {r['id']: r for r in c.execute('SELECT id, pic, pic_try, mbid, qid, meta_try FROM artists').fetchall()}
        c.execute('DELETE FROM albums')
        for r in al_rows:
            o = keep_al.get(r[0])
            c.execute('INSERT INTO albums(id, title, artist, artist_id, year, genre, dir, n, dur, added, cover, cover_src, cover_try, '
                      'mbid, mb_try, mb_year, mb_genre) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                      r + ((o['cover'], o['cover_src'], o['cover_try'], o['mbid'], o['mb_try'], o['mb_year'], o['mb_genre'])
                           if o else (0, '', 0, '', 0, 0, '')))
        c.execute('DELETE FROM artists')
        for key, a in artists.items():
            name = max(a['names'], key=a['names'].get)
            o = keep_ar.get(a['id'])
            c.execute('INSERT INTO artists(id, name, n_albums, n_tracks, pic, pic_try, mbid, qid, meta_try) VALUES (?,?,?,?,?,?,?,?,?)',
                      (a['id'], name, a['albums'], cnt.get(a['id'], 0)) + ((o['pic'], o['pic_try'], o['mbid'], o['qid'], o['meta_try']) if o else (0, 0, '', '', 0)))
        c.executemany('UPDATE tracks SET album_id=?, artist_id=? WHERE id=?', tr_upd)
        c.commit()


def fill_from_mb():
    """Year and genre found in MusicBrainz, for the albums whose tags have none (the tags win)."""
    ex("UPDATE albums SET year=mb_year WHERE year=0 AND mb_year>0")
    ex("UPDATE albums SET genre=mb_genre WHERE genre='' AND mb_genre!=''")


def covers():
    """Local covers (embedded or folder pictures) of the albums that have none yet."""
    for al in q("SELECT id, dir FROM albums WHERE cover=0 AND cover_src=''"):
        src = ensure_local_cover(al)
        ex('UPDATE albums SET cover=?, cover_src=? WHERE id=?', (1 if src else 0, src or 'none', al['id']))


def scanner_loop():
    while True:
        scan()
        time.sleep(max(0.25, RESCAN_HOURS) * 3600)


# ---------------------------------------------------------------- profiles (as in Movies: a name and a colour)
COLORS = ['#e53935', '#1e88e5', '#43a047', '#fb8c00', '#8e24aa', '#00897b', '#6d4c41', '#3949ab']


def users():
    return q('SELECT * FROM users ORDER BY ord, id')


def add_user(name):
    used = {u['color'] for u in users()}
    n = len(used)
    color = next((c for c in COLORS if c not in used), COLORS[n % len(COLORS)])
    uid = 'p%d' % int(time.time() * 1000)
    ex('INSERT INTO users(id, name, color, ord) VALUES (?,?,?,?)', (uid, name[:40], color, n))
    return uid


def ensure_user(default_name):
    """The first profile; plays made before profiles existed (a cookie per browser) become its own."""
    us = users()
    if us:
        return us[0]['id']
    uid = add_user(default_name)
    ex('UPDATE plays SET cid=?', (uid,))
    return uid
