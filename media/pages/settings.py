"""The settings page, the list of files without a description, the folder browser and leftovers (tails) cleanup."""
import os, re, shutil, time, urllib.parse
import lib, meta, play, seasons
from texts import T
from ui import P, human_size, ago, my_bday, db, REQ, page_t, FAN, FAN_DEG, PREFS, like_prefix


# the Android app and its versionName, put there by tools/fetch-android-apk.sh (apps-data/, also served by nginx at
# /apps/, see nginx/home/); older setups kept it in media-data/app/
APK = '/apps/android/lamplit.apk' if os.path.exists('/apps/android/lamplit.apk') else os.path.join(lib.DATA, 'app', 'movies-app.apk')
APK_VER = os.path.join(os.path.dirname(APK), 'version' if APK.startswith('/apps/') else 'movies-app.version')
TAIL_DAYS = int(os.environ.get('MEDIA_TAIL_DAYS', '30'))


def tails():
    """What is left of files that are no longer in the library: descriptions, positions per profile, transcode
    segments, subtitles; plus posters/backdrops no description uses. Files of an unavailable source stay in the
    library (the scan keeps them), so they are never counted here."""
    ids = {r['id'] for r in lib.q('SELECT id FROM files')}
    gone = lambda f: f not in ids
    pos = {}
    with db.lock:
        for u, d in db.data.items():
            lst = [f for f in (d.get('pos') or {}) if gone(f)]
            if lst:
                pos[u] = lst
    segs = []
    for d in play.seg_dirs():
        if gone(os.path.basename(d)[:12]):
            segs.append((d, play.cache_size_of(d)))
    subs = [os.path.join(play.SUBS, n) for n in os.listdir(play.SUBS) if gone(n[:12])] if os.path.isdir(play.SUBS) else []
    seen = {r['fid']: r['since'] for r in lib.q('SELECT fid, since FROM tails')}
    mfids = [f for f in list(meta.CACHE) if gone(f)]
    allf = set(mfids) | {f for l in pos.values() for f in l}
    return {'meta': mfids, 'pos': pos, 'segs': segs, 'subs': subs, 'art': meta.unused_art(),
            'oldest': min([seen[f] for f in allf if f in seen] or [0]), 'seen': seen, 'all': allf}


def clean_tails(older=None):
    """Remove leftovers (all of them, or only of files gone for longer than 'older' seconds). Returns how many."""
    t = tails()
    now = time.time()
    ok = (lambda f: True) if older is None else (lambda f: now - t['seen'].get(f, now) > older)
    n = 0
    mf = [f for f in t['meta'] if ok(f)]
    meta.purge(mf)
    n += len(mf)
    with db.lock:
        for u, lst in t['pos'].items():
            for f in lst:
                if ok(f):
                    db.data[u]['pos'].pop(f, None)
                    db.dirty.add(u)
                    n += 1
    for d, _ in t['segs']:
        if ok(os.path.basename(d)[:12]):
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    for fp in t['subs']:
        if ok(os.path.basename(fp)[:12]):
            try:
                os.unlink(fp)
                n += 1
            except OSError:
                pass
    for fp, _ in meta.unused_art():
        try:
            os.unlink(fp)
            n += 1
        except OSError:
            pass
    with lib._db_lock:
        lib.ex('DELETE FROM tails WHERE fid NOT IN (%s)' % ','.join('?' * len(t['all'])), list(t['all'])) if t['all'] else lib.ex('DELETE FROM tails')
    db.flush()
    return n


def track_tails(moves, added):
    """Scan hook: remember since when each leftover exists; remove the ones older than TAIL_DAYS (not while a
    source is unavailable: then the scan did not see everything)."""
    t = tails()
    now = time.time()
    with lib._db_lock:
        for f in t['all']:
            if f not in t['seen']:
                lib.ex('INSERT OR IGNORE INTO tails(fid, since) VALUES(?, ?)', (f, now))
        for f in t['seen']:
            if f not in t['all']:
                lib.ex('DELETE FROM tails WHERE fid=?', (f,))
    if not lib.STATUS.get('err'):
        n = clean_tails(TAIL_DAYS * 86400)
        if n:
            print('removed %d leftovers older than %d days' % (n, TAIL_DAYS), flush=True)


lib.ON_SCAN.append(track_tails)


def p_settings(h, s, qs):
    st = lib.STATUS
    apk = None
    if os.path.exists(APK):
        host = h.headers.get('Host') or 'localhost'
        try:
            ver = open(APK_VER).read().strip()
        except OSError:
            ver = ''
        apk = {'ver': ver, 'size': human_size(os.path.getsize(APK)),
               'url': '%s://%s%sapp.apk' % ('https' if h.headers.get('X-Forwarded-Proto') == 'https' else 'http', host, P)}
    pr = PREFS()
    counts = {r['src']: r['c'] for r in lib.q("SELECT substr(path,1,instr(path,'/')-1) src, count(*) c FROM files GROUP BY src")}
    # leftovers of removed files
    t = tails()
    parts = [(len(t['meta']), T(s, 't_meta')), (sum(len(v) for v in t['pos'].values()), T(s, 't_pos')),
             (len(t['segs']), '%s (%s)' % (T(s, 't_segs'), human_size(sum(x[1] for x in t['segs'])))),
             (len(t['subs']), T(s, 't_subs')), (len(t['art']), T(s, 't_art'))]
    parts = [(n, l) for n, l in parts if n]
    tline = (' · '.join('%s: %d' % (l, n) for n, l in parts) + ((' · ' + T(s, 't_oldest') % ago(s, t['oldest'])) if t['oldest'] else '')) if parts else ''
    cd = play.cache_dir()
    return page_t(s, T(s, 'settings'), 'settings/index.html', 'settings', msg=qs.get('msg') or '', cur=s,
                  langs=(('uk', 'Українська'), ('en', 'English'), ('ru', 'Русский')),
                  quals=(('auto', T(s, 'auto')), ('orig', T(s, 'orig')), ('1080', '1080p'), ('720', '720p'), ('480', '480p'), ('360', '360p')),
                  themes=[('auto', T(s, 'th_auto') % T(s, 'th_' + seasons.current(bday=my_bday()))), ('off', T(s, 'th_off'))] +
                         [(k, T(s, 'th_' + k)) for k in seasons.THEMES],
                  apk=apk,
                  page_n=pr.get('page_n'), fan={'name': (db.idx['users'].get(REQ.uid) or {}).get('name', ''), 'n': int(pr.get('fan_n', FAN)),
                       'deg': '%g' % float(pr.get('fan_deg', FAN_DEG)), 'rnd': pr.get('fan_ord') == 'random'},
                  sources=[{'name': x['name'], 'path': x['path'], 'ok': lib.source_ok(x['path']), 'n': counts.get(x['name'], 0)} for x in lib.CFG['sources']],
                  exclude='\n'.join(lib.CFG['exclude']), deepl_key=mask_key(lib.CFG.get('deepl_key')), tmdb_key=mask_key(lib.CFG.get('tmdb_key')),
                  nometa=nometa_data(s), tails={'days': TAIL_DAYS, 'line': tline},
                  libst={'counts': (lib.q1('SELECT count(*) c FROM files')['c'], lib.q1("SELECT count(*) c FROM dirs WHERE path!=''")['c'],
                                    lib.q1('SELECT count(*) c FROM files WHERE thumb=1')['c']),
                         'last': ago(s, st['finished']) if st['finished'] else '—', 'err': st['err']},
                  cache={'dir': cd, 'wr': play.writable(cd), 'size': human_size(play.cache_size()), 'gpu': bool(play.HW['vaapi']),
                         'default': play.DEFAULT_CACHE if lib.CFG.get('cache_dir') else '',
                         'gb': '%g' % (lib.CFG.get('cache_gb') or 20), 'days': '%g' % (lib.CFG.get('cache_days') or 14)})


NOMETA_MAX = 300
NUMBERED = re.compile(r'^\s*\d{1,3}[\s._)-]+\S')


EPISODE = re.compile(r'(?<![a-z])S[\s._]?(\d{1,2})[\s._]?E[\s._]?(\d{1,3})(?!\d)', re.I)      # also "S.01.E.01"


def _letters(name):
    return re.sub(r'[^a-zа-яіїєґё]+', ' ', lib.title_of(name).casefold()).strip()


def nometa_list():
    """Undescribed videos in the chosen folders (recursively). Grouped, so one description (with "Apply to the series")
    covers them: episodes (SxxEyy, or three and more numbered files in a folder: "001. Пылесос") by their series folder
    (the parent of "Season N"); files of one folder that all start alike ("Segun (1980) CD2…CD8") as parts.
    The rest one by one. Each: kind (tv|parts|movie), title, dir, fid (to describe), n (undescribed), total."""
    roots = lib.CFG.get('nometa_dirs') or []
    seen, by_dir = set(), {}
    for r in roots:
        for f in lib.q("SELECT id, name, dir FROM files WHERE dir=? OR dir LIKE ? ESCAPE '\\'", (r, like_prefix(r))):
            if f['id'] not in seen:
                seen.add(f['id'])
                by_dir.setdefault(f['dir'], []).append(f)
    out, series = [], {}
    for d, fs in by_dir.items():
        nnum = sum(1 for f in fs if NUMBERED.match(f['name']))
        eps = [f for f in fs if lib.episode(f['name']) or EPISODE.search(f['name']) or (nnum >= 3 and NUMBERED.match(f['name']))]
        for f in eps:
            g = series.setdefault(meta.series_base(d), [])
            g.append(f)
        rest = [f for f in fs if f not in eps]
        bare = [f for f in rest if not meta.get(f['id'])]
        if len(rest) >= 2 and bare:
            pre = os.path.commonprefix([_letters(f['name']) for f in rest]).strip()
            if len(pre.replace(' ', '')) >= 5:
                bare.sort(key=lambda f: lib.natkey(f['name']))
                out.append({'kind': 'parts', 'title': lib.title_of(bare[0]['name']), 'dir': d, 'fid': bare[0]['id'], 'n': len(bare), 'total': len(rest)})
                continue
        if len(bare) >= 5 and len(bare) == len(rest) and d not in roots:    # a folder of clips, bonuses, home videos
            bare.sort(key=lambda f: lib.natkey(f['name']))
            out.append({'kind': 'folder', 'title': lib.dir_title(d.rsplit('/', 1)[-1]), 'dir': d, 'fid': bare[0]['id'], 'n': len(bare), 'total': len(rest)})
            continue
        out += [{'kind': 'movie', 'title': lib.title_of(f['name']), 'dir': d, 'fid': f['id'], 'n': 1, 'total': 1} for f in bare]
    for d, fs in series.items():
        bare = sorted((f for f in fs if not meta.get(f['id'])), key=lambda f: lib.natkey(f['dir'] + '/' + f['name']))
        if bare:
            out.append({'kind': 'tv', 'title': lib.dir_title(d.rsplit('/', 1)[-1]), 'dir': d, 'fid': bare[0]['id'], 'n': len(bare), 'total': len(fs)})
    order = {'tv': 0, 'parts': 1, 'folder': 2, 'movie': 3}
    return sorted(out, key=lambda x: (order[x['kind']], lib.natkey(x['title'])))


def nometa_data(s):
    """The block of videos without a description (settings/macros.html nometa): the chosen folders, the folders to
    choose from, and what is undescribed in them."""
    roots = lib.CFG.get('nometa_dirs') or []
    dirs = sorted((r['path'] for r in lib.q("SELECT path FROM dirs WHERE path!=''")), key=lib.natkey)
    out = {'roots': [{'path': r, 'q': urllib.parse.quote(r)} for r in roots],
           'dirs': [{'path': d, 'depth': d.count('/'), 'name': d.rsplit('/', 1)[-1]} for d in dirs if d not in roots], 'rows': []}
    if roots:
        its = nometa_list()
        out.update(n_movies=sum(1 for x in its if x['kind'] != 'tv'), n_series=sum(1 for x in its if x['kind'] == 'tv'),
                   more=max(0, len(its) - NOMETA_MAX))
        for x in its[:NOMETA_MAX]:
            sub = (x['dir'] if len(roots) > 1 else (x['dir'][len(roots[0]):].lstrip('/') or '.')) + \
                ((' · ' + T(s, 'nm_eps' if x['kind'] == 'tv' else 'nm_files') % (x['n'], x['total'])) if x['kind'] != 'movie' else '')
            out['rows'].append({'fid': x['fid'], 'title': x['title'], 'sub': sub,
                                 'kind_t': {'tv': 'series', 'parts': 'nm_parts', 'folder': 'nm_folder'}.get(x['kind'], '')})
    return out


def mask_key(k):
    """What Settings shows of a saved API key: only its last 4 characters (the page never carries the key)."""
    k = (k or '').strip()
    return ('\u2022\u2022\u2022\u2022 ' + k[-4:]) if k else ''


def inside(path, roots):
    rp = os.path.realpath(path)
    return any(rp == r or rp.startswith(r.rstrip('/') + '/') for r in roots)


def p_browse(h, s, qs):
    """Folder picker for a new source (m=src) or the cache folder (m=cache), limited to the host folder and /data."""
    mode = 'cache' if qs.get('m') == 'cache' else 'src'
    roots = [lib.HOST] + ([lib.DATA] if mode == 'cache' else [])
    home = lib.DATA if mode == 'cache' else lib.HOST      # the host folder is read-only: the cache picker starts in /data
    cur = qs.get('p') or home
    if not inside(cur, roots) or not os.path.isdir(cur):
        cur = home
    cur = os.path.realpath(cur)
    try:
        subs = sorted((n for n in os.listdir(cur) if not n.startswith('.') and os.path.isdir(os.path.join(cur, n))), key=lib.natkey)
    except OSError:
        subs = []
    up = os.path.dirname(cur) if cur not in roots else None
    name = re.sub(r'[^\w.\- ]', '_', os.path.basename(cur)) or 'library'
    title = T(s, 'src_add') if mode == 'src' else T(s, 'cache_change')
    return page_t(s, title, 'settings/browse.html', 'settings', mode=mode, cur=cur, up=urllib.parse.quote(up) if up else '',
                  roots=[{'path': r, 'q': urllib.parse.quote(r)} for r in roots if r != cur],
                  subs=[{'name': n, 'q': urllib.parse.quote(os.path.join(cur, n))} for n in subs],
                  name=name, wr=play.writable(cur) if mode == 'cache' else True)
