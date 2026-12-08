"""The settings page, the list of files without a description, the folder browser and leftovers (tails) cleanup."""
import os, re, shutil, time, urllib.parse
import lib, meta, play, seasons
from texts import T
from ui import P, esc, human_size, ago, my_bday, db, REQ, page, FAN, FAN_DEG, PREFS, like_prefix


APK = os.path.join(lib.DATA, 'app', 'movies-app.apk')   # the Android app, put there by tools/fetch-android-apk.sh
APK_VER = os.path.join(lib.DATA, 'app', 'movies-app.version')   # its versionName, written by the same script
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
    sel = lambda k, opts: '<select class="btn" name="%s" onchange="this.form.submit()">%s</select>' % (k, ''.join(
        '<option value="%s"%s>%s</option>' % (v, ' selected' if s[k] == v else '', esc(l)) for v, l in opts))
    n = lib.q1('SELECT count(*) c FROM files')['c']
    nd = lib.q1("SELECT count(*) c FROM dirs WHERE path!=''")['c']
    nt = lib.q1('SELECT count(*) c FROM files WHERE thumb=1')['c']
    st = lib.STATUS
    msg = '<p class="pad" style="color:#3ea6ff">%s</p>' % esc(qs['msg']) if qs.get('msg') else ''
    body = msg + ('<form class="set" method="post" action="%sapi/settings"><label>%s</label>%s<label>%s</label>%s<label>%s</label>%s'
                  '<p><button class="btn red">%s</button></p></form>') % (
        P, T(s, 'lang'), sel('lg', (('uk', 'Українська'), ('en', 'English'), ('ru', 'Русский'))),
        T(s, 'defq'), sel('q', (('auto', T(s, 'auto')), ('orig', T(s, 'orig')), ('1080', '1080p'), ('720', '720p'), ('480', '480p'), ('360', '360p'))),
        T(s, 'th_l'), sel('th', [('auto', T(s, 'th_auto') % T(s, 'th_' + seasons.current(bday=my_bday()))), ('off', T(s, 'th_off'))] +
                         [(k, T(s, 'th_' + k)) for k in seasons.THEMES]),
        T(s, 'save'))
    # the Android app: its own address setting (only inside the app) and the APK to install
    body += '<div class="set" id="appset" style="display:none"><a class="btn red" href="#">%s</a></div>' % T(s, 'app_set')
    if os.path.exists(APK):
        host = h.headers.get('Host') or 'localhost'
        try:
            ver = open(APK_VER).read().strip()
        except OSError:
            ver = ''
        # inside the app the button installs the APK straight away (MediaApp.installApk), see JS
        body += ('<div class="set" id="apkset" data-ver="%s" data-upd="%s" data-reinst="%s" data-wait="%s" data-inst="%s">'
                 '<label>%s</label><p><a class="btn" id="apkdl" href="%sapp.apk" download>&#8595; %s</a> '
                 '<span class="muted">%s%s · <span id="apkurl">%s://%s%sapp.apk</span></span></p><p class="muted" id="apkver"></p>'
                 '<p class="muted" style="font-size:13px">%s</p></div>') % (
            esc(ver), T(s, 'app_upd'), T(s, 'app_reinst'), T(s, 'app_wait'), T(s, 'app_inst'),
            T(s, 'app_h'), P, T(s, 'app_dl'), (T(s, 'app_ver') + ' ' + esc(ver) + ' · ') if ver else '',
            human_size(os.path.getsize(APK)), 'https' if h.headers.get('X-Forwarded-Proto') == 'https' else 'http', esc(host), P, T(s, 'app_help'))
    # this profile's folder fan
    pr = PREFS()
    body += ('<form class="set" method="post" action="%sapi/prefs"><label>%s</label>'
             '<p>%s<br><input type="number" name="fan_n" min="0" max="15" value="%d" style="width:90px"></p>'
             '<p>%s<br><input type="number" name="fan_deg" min="0" max="60" value="%g" style="width:90px"></p>'
             '<p>%s<br><select class="btn" name="fan_ord"><option value="new"%s>%s</option><option value="random"%s>%s</option></select></p>'
             '<p class="muted" style="font-size:13px">%s</p><p><button class="btn">%s</button></p></form>') % (
        P, T(s, 'fan_h') % esc((db.idx['users'].get(REQ.uid) or {}).get('name', '')), T(s, 'fan_n'), int(pr.get('fan_n', FAN)),
        T(s, 'fan_deg'), float(pr.get('fan_deg', FAN_DEG)),
        T(s, 'fan_ord'), '' if pr.get('fan_ord') == 'random' else ' selected', T(s, 'fan_new'),
        ' selected' if pr.get('fan_ord') == 'random' else '', T(s, 'fan_rnd'), T(s, 'fan_help'), T(s, 'save'))
    # sources
    counts = {r['src']: r['c'] for r in lib.q("SELECT substr(path,1,instr(path,'/')-1) src, count(*) c FROM files GROUP BY src")}
    rows = ''
    for x in lib.CFG['sources']:
        ok = lib.source_ok(x['path'])
        rows += ('<div class="srow"><b>%s</b> <span class="muted">%s</span><br><small>%s · %d %s</small>'
                 '<form method="post" action="%sapi/src_del" style="display:inline"><input type="hidden" name="name" value="%s">'
                 '<button class="btn" onclick="return confirm(\'%s?\')">%s</button></form></div>') % (
            esc(x['name']), esc(x['path']), T(s, 'src_ok') if ok else '<span style="color:#f66">%s</span>' % T(s, 'src_down'),
            counts.get(x['name'], 0), T(s, 'files').lower(), P, esc(x['name']), esc(T(s, 'src_del_q') % x['name']), T(s, 'delete'))
    body += ('<div class="set"><label>%s</label>%s<p><a class="btn red" href="%ssettings/browse?m=src">+ %s</a></p></div>') % (
        T(s, 'sources'), rows or '<p class="muted">%s</p>' % T(s, 'empty'), P, T(s, 'src_add'))
    body += ('<form class="set" method="post" action="%sapi/exclude"><label>%s</label><p class="muted" style="margin:4px 0">%s</p>'
             '<textarea name="ex" rows="6" style="width:100%%">%s</textarea><p><button class="btn">%s</button></p></form>') % (
        P, T(s, 'exclude'), T(s, 'exclude_help'), esc('\n'.join(lib.CFG['exclude'])), T(s, 'save'))
    # DeepL key (translating biographies on request)
    body += ('<form class="set" method="post" action="%sapi/deepl_key"><label>%s</label>'
             '<input type="text" name="key" value="%s" style="width:100%%;box-sizing:border-box" autocomplete="off" spellcheck="false">'
             '<p class="muted" style="font-size:13px;margin:6px 0">%s</p><p><button class="btn">%s</button></p></form>') % (
        P, T(s, 'deepl_key'), esc(lib.CFG.get('deepl_key') or ''), T(s, 'deepl_help'), T(s, 'save'))
    # TMDB key
    body += ('<form class="set" method="post" action="%sapi/tmdb_key"><label>%s</label>'
             '<input type="text" name="key" value="%s" style="width:100%%;box-sizing:border-box" autocomplete="off" spellcheck="false">'
             '<p class="muted" style="font-size:13px;margin:6px 0">%s</p><p><button class="btn">%s</button></p>'
             '<p class="muted" style="font-size:12px">%s</p></form>') % (
        P, T(s, 'tmdb_key'), esc(lib.CFG.get('tmdb_key') or ''), T(s, 'tmdb_help'), T(s, 'save'), T(s, 'tmdb_note'))
    body += nometa_block(s)
    # leftovers of removed files
    t = tails()
    parts = [(len(t['meta']), T(s, 't_meta')), (sum(len(v) for v in t['pos'].values()), T(s, 't_pos')),
             (len(t['segs']), '%s (%s)' % (T(s, 't_segs'), human_size(sum(x[1] for x in t['segs'])))),
             (len(t['subs']), T(s, 't_subs')), (len(t['art']), T(s, 't_art'))]
    parts = [(n, l) for n, l in parts if n]
    body += ('<form class="set" method="post" action="%sapi/tails_clean"><label>%s</label><p class="muted" style="font-size:13px;margin:4px 0">%s</p>'
             '<p>%s</p>%s</form>') % (
        P, T(s, 'tails'), T(s, 'tails_help') % TAIL_DAYS,
        (' · '.join('%s: %d' % (l, n) for n, l in parts) + ((' · ' + T(s, 't_oldest') % ago(s, t['oldest'])) if t['oldest'] else ''))
        if parts else T(s, 't_none'),
        ('<p><button class="btn" onclick="return confirm(\'%s\')">%s</button></p>' % (esc(T(s, 't_clean_q')), T(s, 't_clean'))) if parts else '')
    # library status and rescan
    body += ('<div class="set"><label>%s</label><p>%s<br><span class="muted">%s: %s%s</span></p>'
             '<form method="post" action="%sapi/rescan" style="display:inline"><button class="btn red">%s</button></form>'
             '<form method="post" action="%sapi/rebuild" style="display:inline"><button class="btn" onclick="return confirm(\'%s\')">%s</button></form>'
             '<p class="muted" style="font-size:13px">%s</p></div>') % (
        T(s, 'library'), T(s, 'lib_stat') % (n, nd, nt), T(s, 'last_scan'),
        ago(s, st['finished']) if st['finished'] else '—', (' · ' + esc(st['err'])) if st['err'] else '', P, T(s, 'rescan'),
        P, esc(T(s, 'rebuild_q')), T(s, 'rebuild'), T(s, 'rescan_help'))
    # cache
    cd = play.cache_dir()
    wr = play.writable(cd)
    body += ('<div class="set"><label>%s</label><p><b>%s</b>%s<br>%s · %s: %s</p>'
             '<p><a class="btn" href="%ssettings/browse?m=cache">%s</a>%s</p>'
             '<form method="post" action="%sapi/cache_limits">%s <input type="text" name="gb" value="%g" size="4"> GB · '
             '%s <input type="text" name="days" value="%g" size="4"> <button class="btn">%s</button></form>'
             '<form method="post" action="%sapi/clearcache"><button class="btn">%s</button></form></div>') % (
        T(s, 'cache'), esc(cd), '' if wr else ' <span style="color:#f66">%s</span>' % T(s, 'not_writable'),
        human_size(play.cache_size()), T(s, 'encoder'), T(s, 'gpu') if play.HW['vaapi'] else T(s, 'cpu'),
        P, T(s, 'cache_change'),
        ('<form method="post" action="%sapi/cache_set" style="display:inline"><input type="hidden" name="path" value="%s"><button class="btn">%s</button></form>'
         % (P, esc(play.DEFAULT_CACHE), T(s, 'cache_default'))) if lib.CFG.get('cache_dir') else '',
        P, T(s, 'cache_gb'), lib.CFG.get('cache_gb') or 20, T(s, 'cache_days'), lib.CFG.get('cache_days') or 14, T(s, 'save'),
        P, T(s, 'clear'))
    return page(s, T(s, 'settings'), body, 'settings')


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


def nometa_block(s):
    roots = lib.CFG.get('nometa_dirs') or []
    dirs = sorted((r['path'] for r in lib.q("SELECT path FROM dirs WHERE path!=''")), key=lib.natkey)
    def frm(a, path, label, cls='btn'):
        return ('<form method="post" action="%sapi/nometa" style="display:inline"><input type="hidden" name="a" value="%s"><input type="hidden" name="path" value="%s">'
                '<button class="%s">%s</button></form>') % (P, a, esc(path), cls, label)
    out = '<div class="set" id="nometa"><label>%s</label><p class="muted" style="font-size:13px;margin:4px 0">%s</p><p><b>%s</b></p>' % (
        T(s, 'nm_h'), T(s, 'nm_help'), T(s, 'nm_dirs'))
    out += ''.join('<div class="srow"><a href="%sd/%s">%s</a>%s</div>' % (P, urllib.parse.quote(r), esc(r), frm('del', r, '&times;'))
                   for r in roots) or '<p class="muted">%s</p>' % T(s, 'nm_none_dirs')
    opts = ''.join('<option value="%s">%s%s</option>' % (esc(d), '&nbsp;&nbsp;&nbsp;' * d.count('/'), esc(d.rsplit('/', 1)[-1]))
                   for d in dirs if d not in roots)
    out += ('<form method="post" action="%sapi/nometa"><input type="hidden" name="a" value="add"><select class="btn" name="path" style="max-width:100%%">'
            '<option value="">%s</option>%s</select> <button class="btn">+ %s</button></form>') % (P, T(s, 'nm_pick'), opts, T(s, 'add'))
    if roots:
        its = nometa_list()
        if not its:
            out += '<p class="muted">%s</p>' % T(s, 'nm_all')
        else:
            out += '<p style="margin-top:12px">%s</p><div class="clist" style="padding:0">' % (
                T(s, 'nm_found') % (sum(1 for x in its if x['kind'] != 'tv'), sum(1 for x in its if x['kind'] == 'tv')))
            for x in its[:NOMETA_MAX]:
                sub = esc(x['dir'] if len(roots) > 1 else (x['dir'][len(roots[0]):].lstrip('/') or '.')) + ((' · ' + T(s, 'nm_eps' if x['kind'] == 'tv' else 'nm_files') % (x['n'], x['total'])) if x['kind'] != 'movie' else '')
                out += ('<div class="cr"><a href="%swatch/%s"><img src="%sth/%s.jpg" alt="" loading="lazy"></a><span>%s%s<small>%s</small></span>'
                        '<a class="btn" href="%sedit/%s?nm=1">%s</a></div>') % (
                    P, x['fid'], P, x['fid'], ('<b>%s</b> · ' % T(s, {'tv': 'series', 'parts': 'nm_parts', 'folder': 'nm_folder'}[x['kind']])) if x['kind'] != 'movie' else '', esc(x['title']), sub,
                    P, x['fid'], T(s, 'nm_do'))
            out += '</div>'
            if len(its) > NOMETA_MAX:
                out += '<p class="muted">%s</p>' % (T(s, 'nm_more') % (len(its) - NOMETA_MAX))
    return out + '</div>'


def inside(path, roots):
    rp = os.path.realpath(path)
    return any(rp == r or rp.startswith(r.rstrip('/') + '/') for r in roots)


def p_browse(h, s, qs):
    """Folder picker for a new source (m=src) or the cache folder (m=cache), limited to the host folder and /data."""
    mode = 'cache' if qs.get('m') == 'cache' else 'src'
    roots = [lib.HOST] + ([lib.DATA] if mode == 'cache' else [])
    cur = qs.get('p') or lib.HOST
    if not inside(cur, roots) or not os.path.isdir(cur):
        cur = lib.HOST
    cur = os.path.realpath(cur)
    try:
        subs = sorted((n for n in os.listdir(cur) if not n.startswith('.') and os.path.isdir(os.path.join(cur, n))), key=lib.natkey)
    except OSError:
        subs = []
    up = os.path.dirname(cur) if cur not in roots else None
    lst = ''.join('<a class="lrow" href="%ssettings/browse?m=%s&amp;p=%s">&#128193; %s</a>' % (
        P, mode, urllib.parse.quote(os.path.join(cur, n)), esc(n)) for n in subs)
    head = '<div class="crumbs"><b>%s</b>%s</div>' % (esc(cur), ''.join(
        ' <a class="btn" href="%ssettings/browse?m=%s&amp;p=%s">%s</a>' % (P, mode, urllib.parse.quote(r), esc(r)) for r in roots if r != cur))
    if up:
        lst = '<a class="lrow" href="%ssettings/browse?m=%s&amp;p=%s">&#8593; ..</a>' % (P, mode, urllib.parse.quote(up)) + lst
    if mode == 'src':
        name = re.sub(r'[^\w.\- ]', '_', os.path.basename(cur)) or 'library'
        act = ('<form class="set" method="post" action="%sapi/src_add"><input type="hidden" name="path" value="%s">'
               '<label>%s</label><input type="text" name="name" value="%s"> <button class="btn red">%s</button></form>') % (
            P, esc(cur), T(s, 'src_name'), esc(name), T(s, 'src_use'))
    else:
        wr = play.writable(cur)
        act = ('<form class="set" method="post" action="%sapi/cache_set"><input type="hidden" name="path" value="%s">'
               '<p class="muted">%s</p><button class="btn red"%s>%s</button>%s</form>') % (
            P, esc(cur), T(s, 'cache_help'), '' if wr else ' disabled', T(s, 'cache_use'),
            '' if wr else ' <span style="color:#f66">%s</span>' % T(s, 'not_writable'))
    title = T(s, 'src_add') if mode == 'src' else T(s, 'cache_change')
    return page(s, title, '<h2>%s</h2>%s%s<div class="pad">%s</div>' % (title, head, act, lst or '<p class="muted">%s</p>' % T(s, 'empty')), 'settings')
