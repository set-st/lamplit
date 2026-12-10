"""Videos on disk: the size-limited cache of finished downloads (<CACHE>/<vid>-<q>/), copies saved on the server
(<SAVED>/<vid>/, hard links), MP4 files remuxed for saving on a device. Also the registry of running downloads
(jobs, jlock: filled by stream.start()), so cleanup never removes a folder that is still being written."""
import json, os, shutil, subprocess, sys, threading, time, traceback

CACHE = os.environ.get('TUBE_CACHE', '/data/cache')
CACHE_BYTES = float(os.environ.get('TUBE_CACHE_GB', '20')) * 1e9
CACHE_DAYS = float(os.environ.get('TUBE_CACHE_DAYS', '30'))
SAVE_WAIT = 6 * 3600    # saving on the server gives up on a download that has not finished in 6 hours

jobs = {}               # (vid, q) -> stream.Job
jlock = threading.Lock()


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def write_meta(d, meta):
    """<d>/meta.json: title etc. for the cache list in the library (a failure is logged, the video still plays)."""
    try:
        with open(os.path.join(d, 'meta.json'), 'w') as fh:
            json.dump(meta, fh)
    except (OSError, TypeError, ValueError) as e:
        log('meta.json', d, e)


def read_meta(d):
    try:
        with open(os.path.join(d, 'meta.json')) as fh:
            return json.load(fh)
    except Exception:
        return {}


def jdir(vid, q):
    return os.path.join(CACHE, '%s-%d' % (vid, q))


def cached(vid, q):
    d = jdir(vid, q)
    if os.path.exists(os.path.join(d, 'done')):
        try:
            os.utime(os.path.join(d, 'done'))
        except OSError:
            pass
        return d
    return None


def dir_size(d):
    total = 0
    for root, _, files in os.walk(d):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


# ---------------------------------------------------------------- the cache
def _cache_dirs():
    """[(last use, size, path, finished)] of every folder in the cache, and their total size."""
    ds, total = [], 0
    for n in os.listdir(CACHE):
        p = os.path.join(CACHE, n)
        if not os.path.isdir(p):
            continue
        sz = sum(os.path.getsize(os.path.join(p, f)) for f in os.listdir(p) if not f.endswith('.fifo'))
        done = os.path.join(p, 'done')
        ds.append((os.path.getmtime(done) if os.path.exists(done) else time.time(), sz, p, os.path.exists(done)))
        total += sz
    return ds, total


def prune_cache():
    try:
        ds, total = _cache_dirs()
        active = {j.dir for j in list(jobs.values()) if j.state in ('starting', 'running')}
        for mt, sz, p, done in sorted(ds):
            if not done and p not in active:      # leftovers of a restart/crash
                shutil.rmtree(p, ignore_errors=True)
                total -= sz
                continue
            if done and CACHE_DAYS and time.time() - mt > CACHE_DAYS * 86400:   # not watched for a long time
                shutil.rmtree(p, ignore_errors=True)
                total -= sz
                continue
            if total <= CACHE_BYTES:
                continue
            if done:
                shutil.rmtree(p, ignore_errors=True)
                total -= sz
    except OSError:
        pass


def prune_loop():
    while True:
        prune_cache()
        time.sleep(3600)


threading.Thread(target=prune_loop, daemon=True).start()


def clear_cache():
    with jlock:
        for j in jobs.values():
            j.stop = True
            j.kill()
        jobs.clear()
    shutil.rmtree(CACHE, ignore_errors=True)
    os.makedirs(CACHE, exist_ok=True)
    _lx['t'] = 0


def cache_size():
    return dir_size(CACHE)


_lx = {'t': 0, 'v': (set(), set())}


def local_sets():
    """(video ids finished in the cache, video ids saved on the server); re-read at most every 5 s."""
    if time.time() - _lx['t'] > 5:
        c = set()
        try:
            for n in os.listdir(CACHE):
                if '-' in n and os.path.exists(os.path.join(CACHE, n, 'done')):
                    c.add(n.rsplit('-', 1)[0])
        except OSError:
            pass
        sv = set()
        try:
            sv = {n for n in os.listdir(SAVED) if os.path.exists(os.path.join(SAVED, n, 'done'))}
        except OSError:
            pass
        _lx['v'], _lx['t'] = (c, sv), time.time()
    return _lx['v']


def cached_list():
    """Finished videos in the cache, newest first: [{id, q, size, ts, meta}] (one entry per video, all qualities summed)."""
    out = {}
    for n in os.listdir(CACHE):
        p = os.path.join(CACHE, n)
        done = os.path.join(p, 'done')
        if '-' not in n or not os.path.exists(done):
            continue
        vid, q = n.rsplit('-', 1)
        sz = dir_size(p)
        meta = read_meta(p)
        e = out.setdefault(vid, {'id': vid, 'q': [], 'size': 0, 'ts': 0, 'meta': {}})
        e['q'].append(q)
        e['size'] += sz
        e['ts'] = max(e['ts'], os.path.getmtime(done))
        e['meta'] = e['meta'] or meta
    return sorted(out.values(), key=lambda e: -e['ts'])


def set_meta(vid, meta):
    for n in os.listdir(CACHE):
        if '-' in n and n.rsplit('-', 1)[0] == vid:
            write_meta(os.path.join(CACHE, n), meta)


def remove_cached(vid):
    """Delete every cached quality of a video (saved copies are separate hard links and stay)."""
    with jlock:
        for k in [k for k in jobs if k[0] == vid]:
            jobs[k].stop = True
            jobs[k].kill()
            del jobs[k]
    for n in os.listdir(CACHE):
        if '-' in n and n.rsplit('-', 1)[0] == vid:
            shutil.rmtree(os.path.join(CACHE, n), ignore_errors=True)
    _lx['t'] = 0


# ---------------------------------------------------------------- saved videos
SAVED = os.path.join(os.path.dirname(CACHE.rstrip('/')), 'saved')
os.makedirs(SAVED, exist_ok=True)


def saved_dir(vid):
    d = os.path.join(SAVED, vid)
    return d if os.path.exists(os.path.join(d, 'done')) else None


_save_locks = {}      # vid -> lock: one save / removal of a video's saved copy at a time


def _save_lock(vid):
    with jlock:
        return _save_locks.setdefault(vid, threading.Lock())


def _link_files(src, tmp):
    """Hard-link (or copy, across file systems) a finished video's playable files from src into tmp."""
    for n in os.listdir(src):
        if n.endswith(('.ts', '.m3u8')) or n in ('done', 'meta.json'):
            try:
                os.link(os.path.join(src, n), os.path.join(tmp, n))
            except OSError:
                shutil.copy2(os.path.join(src, n), os.path.join(tmp, n))


def save_copy(vid, src):
    """Keep a finished video outside the cache (hard links: no extra space, survives cache cleanup).
    The new copy is built aside and swapped in, so an older copy keeps playing until then."""
    dst = os.path.join(SAVED, vid)
    tmp, old = dst + '.tmp', dst + '.old'
    with _save_lock(vid):
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        try:
            _link_files(src, tmp)
            shutil.rmtree(old, ignore_errors=True)
            if os.path.exists(dst):
                os.rename(dst, old)
            os.replace(tmp, dst)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        shutil.rmtree(old, ignore_errors=True)
    _lx['t'] = 0
    return dst


def save_when_done(j, vid):
    """Wait for a download, then keep it (save_copy). False (logged) if it was stopped, failed, took too long,
    or the copy failed."""
    j.keep = True
    try:
        if not j.done_ev.wait(SAVE_WAIT):
            log('save', vid, 'download not finished in %d s' % SAVE_WAIT)
            return False
        if j.state != 'done':
            log('save', vid, 'download ended:', j.state, j.err)
            return False
        save_copy(vid, j.dir)
        return True
    except Exception:
        log('save', vid, traceback.format_exc())
        return False


def remove_saved(vid):
    with _save_lock(vid):
        shutil.rmtree(os.path.join(SAVED, vid), ignore_errors=True)
    _lx['t'] = 0


# ---------------------------------------------------------------- MP4 files
_mp4_locks = {}
_mp4_busy = {}        # dir -> start time of an MP4 remux in progress


def mp4_file(d):
    """MP4 (moov at the front) remuxed from the HLS segments of a finished video; built once, kept next to them."""
    out = os.path.join(d, 'video.mp4')
    if os.path.exists(out):
        return out
    with jlock:
        lk = _mp4_locks.setdefault(d, threading.Lock())
    with lk:
        if os.path.exists(out):
            return out
        tmp = os.path.join(d, 'video.tmp.mp4')
        _mp4_busy[d] = time.time()
        try:
            subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-y', '-allowed_extensions', 'ALL',
                            '-i', os.path.join(d, 'index.m3u8'), '-c', 'copy', '-bsf:a', 'aac_adtstoasc',
                            '-movflags', '+faststart', tmp], check=True, timeout=1800)
        except BaseException:
            try:
                os.unlink(tmp)        # a partial file would be served or counted as progress later
            except OSError:
                pass
            raise
        finally:
            _mp4_busy.pop(d, None)
        os.replace(tmp, out)
    return out


def mp4_activity(now):
    """MP4 remuxes in progress, for stream.activity()."""
    out = []
    for d, t0 in list(_mp4_busy.items()):
        n = os.path.basename(d.rstrip('/'))
        vid = n.rsplit('-', 1)[0] if d.startswith(CACHE) else n
        try:
            have = os.path.getsize(os.path.join(d, 'video.tmp.mp4'))
        except OSError:
            have = 0
        want = sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d) if f.endswith('.ts')) or 1
        out.append({'kind': 'mp4', 'id': vid, 'meta': read_meta(d), 'pct': min(99, int(have * 100 / want)), 'since': int(now - t0)})
    return out
