"""Background work on the library's files: probing them (ffprobe) and picking preview frames, with retries of
transient failures, and the preview picker. Shared state (database, STATUS, the wake-up events and the queue of
folders being viewed) lives in lib."""
import collections, json, os, re, shutil, subprocess, threading, time
import lib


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
    src = lib.abspath(rel)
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
    lib.ex('UPDATE files SET dur=?,w=?,h=?,dar=?,vcodec=?,vprof=?,pixfmt=?,fps=?,acodec=?,fmt=?,tracks=?,probed=1,err=\'\' WHERE path=?',
       (dur, w, h, dar, v.get('codec_name', ''), v.get('profile', ''), v.get('pix_fmt', ''), fps,
        aus[0].get('codec_name', '') if aus else '', fmt.get('format_name', ''), json.dumps({'audio': audio, 'subs': subs}), rel))


def defer(col, key, keyval, e):
    """A transient failure of probing (col 'probed') or of the preview ('thumb'): try again later with a growing pause,
    give up (2) after MAX_TRIES."""
    with lib._db_lock:
        r = lib.q1('SELECT tries FROM files WHERE %s=?' % key, (keyval,))
        n = (r['tries'] if r else 0) + 1
        lib.ex('UPDATE files SET %s=?,tries=?,retry=?,err=? WHERE %s=?' % (col, key),
           (2 if n >= MAX_TRIES else 0, n, time.time() + RETRY_S * 2 ** (n - 1), str(e)[:200], keyval))


def probe_one(path):
    try:
        probe(path)
        lib.ex('UPDATE files SET tries=0,retry=0 WHERE path=?', (path,))
    except Transient as e:
        defer('probed', 'path', path, e)
    except Exception as e:
        lib.ex('UPDATE files SET probed=2,err=? WHERE path=?', (str(e)[:200], path))


def _probe_left():
    lib.STATUS['probe_left'] = lib.q1('SELECT count(*) c FROM files WHERE probed=3 OR (probed=0 AND retry<=?)', (time.time(),))['c']


def _claim_probe():
    """The next file to probe, marked as in progress (probed=3); None when nothing is due."""
    with lib._db_lock:
        r = lib.q1('SELECT path FROM files WHERE probed=0 AND retry<=? ORDER BY dir, name LIMIT 1', (time.time(),))
        if r:
            lib.ex('UPDATE files SET probed=3 WHERE path=?', (r['path'],))
    return r


def _probe_round():
    lib._probe_ev.wait(600)
    lib._probe_ev.clear()
    while True:
        r = _claim_probe()
        _probe_left()
        if not r:
            break
        try:
            lib.yield_to_viewers()
            probe_one(r['path'])
        finally:
            lib.ex('UPDATE files SET probed=0 WHERE path=? AND probed=3', (r['path'],))     # not left claimed after an error
        lib._thumb_ev.set()
    _probe_left()


def probe_loop():
    lib.forever('probe', _probe_round)



# ---------------------------------------------------------------- preview frames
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
    out = lib.thumb_path(i)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    os.replace(jpg, out)
    lib.ex('UPDATE files SET thumb=1,thumb_t=?,err=\'\' WHERE id=?', (t, i))


def make_thumb(r, pts=None):
    """Look at several frames from the middle of the video (30-70 %), keep the best: not too dark,
    not too bright, with contrast and detail (no fades, credits or motion blur)."""
    dur = r['dur'] or 0
    src = lib.abspath(r['path'])
    tmpd = lib.thumb_path(r['id']) + '.d'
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
    return os.path.join(lib.THUMBS, '_c', i)


def cand_path(i, gen, k):
    return os.path.join(cand_dir(i), '%d-%d.jpg' % (gen, k))


def start_cands(i, more=False):
    """Grab N_CANDS frames spread over the video for the picker (in the background); 'more' shifts them."""
    r = lib.q1('SELECT * FROM files WHERE id=?', (i,))
    if not r:
        return None
    if r['probed'] != 1:
        probe_one(r['path'])
        r = lib.q1('SELECT * FROM files WHERE id=?', (i,))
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
        src = lib.abspath(r['path'])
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
        lib.bg(work)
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
    r = lib.q1('SELECT * FROM files WHERE id=?', (i,))
    if not r:
        return False
    if r['probed'] != 1:
        probe_one(r['path'])
        r = lib.q1('SELECT * FROM files WHERE id=?', (i,))
    if at is not None:
        pts = [max(0.0, min(float(at), (r['dur'] or 1) - 0.5))]
    else:
        pts = other_points(r['dur'] or 0, r['thumb_t'] or 0)
    make_thumb(r, pts)
    return True


def want_thumbs(ids):
    """Folder being viewed: make its previews first."""
    for i in reversed(ids):
        lib._thumb_q.appendleft(i)
    lib._thumb_ev.set()


def _claim_thumb():
    """The next file for a preview (folders being viewed first), marked as in progress (thumb=3)."""
    r = None
    with lib._db_lock:          # claim a file (thumb=3: in progress) so the workers do not take the same one
        while lib._thumb_q:
            i = lib._thumb_q.popleft()
            r = lib.q1('SELECT * FROM files WHERE id=? AND probed IN (0,1) AND thumb=0', (i,))
            if r:
                break
        if not r:
            r = lib.q1('SELECT * FROM files WHERE probed=1 AND thumb=0 AND retry<=? ORDER BY added DESC, path LIMIT 1', (time.time(),))
        if r:
            lib.ex('UPDATE files SET thumb=3 WHERE id=?', (r['id'],))
    return r


def thumb_one(r):
    """Make the preview of a claimed file (probing it first if needed); failures are recorded, transient ones retried."""
    if r['probed'] == 0:      # a folder being viewed: probe it right here
        lib.ex('UPDATE files SET probed=3 WHERE id=? AND probed=0', (r['id'],))
        probe_one(r['path'])
        r = lib.q1('SELECT * FROM files WHERE id=?', (r['id'],))
        if r['probed'] != 1:
            lib.ex('UPDATE files SET thumb=? WHERE id=?', (0 if r['probed'] == 0 else 2, r['id']))     # 0: retried later
            return
    try:
        _reachable(lib.abspath(r['path']))
        make_thumb(r)
        lib.ex('UPDATE files SET tries=0,retry=0 WHERE id=?', (r['id'],))
    except (Transient, subprocess.TimeoutExpired, OSError) as e:
        defer('thumb', 'id', r['id'], e)
    except Exception as e:
        lib.ex('UPDATE files SET thumb=2,err=? WHERE id=?', (str(e)[:200], r['id']))


def _thumb_round():
    lib._thumb_ev.wait(600)
    lib._thumb_ev.clear()
    while True:
        r = _claim_thumb()
        lib.STATUS['thumb_left'] = lib.q1('SELECT count(*) c FROM files WHERE probed=1 AND (thumb=3 OR (thumb=0 AND retry<=?))', (time.time(),))['c']
        if not r:
            break
        try:
            lib.yield_to_viewers()
            thumb_one(r)
        finally:
            lib.ex('UPDATE files SET thumb=0 WHERE id=? AND thumb=3', (r['id'],))      # not left claimed after an error
    lib.STATUS['thumb_left'] = 0


def thumb_loop():
    lib.forever('thumb', _thumb_round)


THUMB_WORKERS = int(os.environ.get('MEDIA_THUMB_WORKERS', '2'))
PROBE_WORKERS = int(os.environ.get('MEDIA_PROBE_WORKERS', '3'))


def start():
    lib.ex('UPDATE files SET thumb=0 WHERE thumb=3')         # interrupted by a restart
    lib.ex("UPDATE files SET thumb=0 WHERE thumb=2 AND err LIKE '%CompletedProcess%'")   # old letterbox-crop bug
    shutil.rmtree(os.path.join(lib.THUMBS, '_c'), ignore_errors=True)                   # leftovers of the preview picker
    lib.ex('UPDATE files SET probed=0 WHERE probed=3')
    lib.bg(lib.scan_loop)
    for _ in range(PROBE_WORKERS):
        lib.bg(probe_loop)
    for _ in range(THUMB_WORKERS):
        lib.bg(thumb_loop)
