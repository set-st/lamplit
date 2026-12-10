"""API endpoints. GET (JSON and small parts for the pages' scripts): handler(h, s, qs, *URL parts), routed by app.py.
POST: handler(h, s, form, raw body), the POST table at the end."""
import json, os, re, threading, time, urllib.parse

import cache, store, stream, yt
from account import acc, after_cookie_change, do_import, parse_multipart, save_cookies, subc
from common import P, R, REQ, SPEC, _safe, cookie, hlg, log_err, notfound, pool, redirect, safe_back
from pages_library import activity_rows, p_settings
from playlists import inpl_html
from store import COLORS, SaveError, U, hist_add, new_user, vmeta
from texts import T
from ui import macros


# ================================================================ GET
def g_use(h, s, qs):
    """Choose the profile on this device (cookie 'tu')."""
    uid = qs.get('u', '')
    if uid not in store.db.d['users']:
        raise redirect(P + 'who')
    raise redirect(P, {'Set-Cookie': 'tu=%s; Path=/tube/; Max-Age=315360000' % uid})


def g_export(h, s, qs):
    rows = ['Channel Id,Channel Url,Channel Title'] + ['%s,http://www.youtube.com/channel/%s,%s' % (
        c, c, x.get('title', '').replace(',', ' ')) for c, x in U()['subs'].items()]
    raise R(200, '\n'.join(rows).encode(), 'text/csv; charset=utf-8',
            {'Content-Disposition': 'attachment; filename="subscriptions.csv"'})


def g_subs(h, s, qs):
    """A video's caption tracks."""
    vid = qs.get('v', '')
    tr = []
    if re.match(r'^[\w-]{11}$', vid):
        tr = _safe(lambda: [{'l': t['l'], 'name': t['name'], 'auto': t['auto']} for t in yt.subtitle_tracks(yt.stream_info(vid), s['lg'])], [])
    raise R(200, json.dumps(tr, ensure_ascii=False).encode(), 'application/json')


def g_inpl(h, s, qs):
    """The "in the playlist" box of the video page."""
    vid, cid = qs.get('v', ''), qs.get('c', '')
    out = ''
    if re.match(r'^[\w-]{11}$', vid) and re.match(r'^UC[\w-]{22}$', cid):
        out = _safe(lambda: inpl_html(s, vid, cid), '')
    raise R(200, out.encode())


def g_ytpl(h, s, qs):
    """The YouTube account's playlists, marked when they contain the video."""
    vid = qs.get('v', '')
    res = []
    if acc() and re.match(r'^[\w-]{11}$', vid):
        res = [{'id': i, 'title': t, 'on': c} for i, t, c in _safe(lambda: yt.my_playlists(vid, *hlg(s)), []) if i]
    raise R(200, json.dumps(res, ensure_ascii=False).encode(), 'application/json')


def g_sugg(h, s, qs):
    raise R(200, json.dumps(yt.suggest(qs.get('q', ''), s['lg']), ensure_ascii=False).encode(), 'application/json')


def g_ready(h, s, qs):
    """Wait (up to a minute) until the video can start playing."""
    vid, q = qs.get('v', ''), int(qs.get('q', '0') or 0)
    if not re.match(r'^[\w-]{11}$', vid) or q not in (360, 480, 720, 1080):
        raise notfound()
    j = stream.start(vid, q)
    res = {'ok': True}
    if not isinstance(j, str):
        stream.wait_ready(j, 60)
        if j.state == 'error':
            res = {'ok': False, 'err': j.err}
        elif not (j.planned or j.state == 'done' or os.path.exists(os.path.join(j.dir, 'index.m3u8'))):
            res = {'ok': False, 'err': 'timeout'}
    raise R(200, json.dumps(res).encode(), 'application/json')


def g_activity(h, s, qs):
    its = stream.activity()
    raise R(200, json.dumps({'n': len(its), 'html': str(macros('parts/common.html').activity(activity_rows(s, its)))}).encode(), 'application/json')


def g_status(h, s, qs):
    j = cache.jobs.get((qs.get('v', ''), int(qs.get('q', '0') or 0)))
    st = {'state': j.state, 'err': j.err, 'seg': j.segments(), 'ready_t': round(j.ready_time(), 1),
          'dur': round(j.total, 1)} if j else {'state': 'none'}
    jp = j.jump if j else None
    if jp and j.fmt:                    # a download from the seek position is running
        segs = j.fmt[4]
        st['jump_from'] = round(sum(segs[:jp.start]), 1)
        st['jump_t'] = round(sum(segs[:jp.next()]), 1)
    raise R(200, json.dumps(st).encode(), 'application/json')


# ================================================================ POST endpoints: handler(h, s, form, raw body)
MAX_BODY = 5 << 20       # the largest upload: cookies.txt or a subscriptions file (usually well under 1 MB)
SAVE_FAILED = 'Could not save the profile data on the server (disk full or read-only?). The change is kept in memory and retried.'


def ok(h):
    return h.send(200, 'ok', 'text/plain')


def post_profile(h, s, f, raw):
    a, uid = f.get('a'), f.get('u', '')
    with store.db.lock:
        if a == 'add':
            nid = 'u%d' % int(time.time() * 1000)
            used = {x.get('color') for x in store.db.d['users'].values()}
            color = next((c for c in COLORS if c not in used), COLORS[len(store.db.d['users']) % len(COLORS)])
            store.db.d['users'][nid] = new_user(f.get('name', '').strip()[:40], color)
            store.db.d['order'].append(nid)
            store.db.save(nid)
            store.db.save_index()
        elif a == 'save' and uid in store.db.d['users']:
            store.db.d['users'][uid]['name'] = f.get('name', '').strip()[:40]
            if f.get('color') in COLORS:
                store.db.d['users'][uid]['color'] = f['color']
            store.db.save(uid)
        elif a == 'del' and uid in store.db.d['users'] and len(store.db.d['users']) > 1:
            gone = store.db.d['users'].pop(uid)
            store.db.d['order'].remove(uid)
            store.db.remove(uid)
            store.db.save_index()
            for vid in gone.get('offline', {}):
                if not any(vid in x.get('offline', {}) for x in store.db.d['users'].values()):
                    cache.remove_saved(vid)
            try:
                os.unlink(yt.cookies_path(uid))
            except OSError:
                pass
        store.db.save()
    return h.send(303, '', headers={'Location': P + 'who?m=1'})


def form_back(parts):
    return urllib.parse.quote(safe_back((parts.get('back') or b'').decode('utf-8', 'replace')), safe='')


def post_cookies(h, s, f, raw):
    parts = parse_multipart(h, raw)
    text = (parts.get('file') or b'').decode('utf-8', 'replace').strip() or (parts.get('text') or b'').decode('utf-8', 'replace').strip()
    msg = T(s, 'acc_saved') if save_cookies(text) else T(s, 'acc_invalid')
    return h.send(303, '', headers={'Location': P + 'settings?amsg=' + urllib.parse.quote(msg) + '&back=' + form_back(parts) + '#account'})


def post_cookies_del(h, s, f, raw):
    try:
        os.unlink(yt.cookies_path())
    except OSError:
        pass
    after_cookie_change()
    if 'multipart' in h.headers.get('Content-Type', ''):   # the "Sign out" button lives in the upload form
        back = form_back(parse_multipart(h, raw))
    else:
        back = urllib.parse.quote(safe_back(f.get('back', '')), safe='')
    return h.send(303, '', headers={'Location': P + 'settings?back=' + back + '#account'})


def post_import(h, s, f, raw):
    parts = parse_multipart(h, raw)
    text = (parts.get('file') or b'').decode('utf-8', 'replace') + '\n' + (parts.get('text') or b'').decode('utf-8', 'replace')
    cnt = do_import(s, text)
    return h.send(200, p_settings(h, s, {'back': safe_back((parts.get('back') or b'').decode('utf-8', 'replace'))},
                                  '%s: %d' % (T(s, 'imported'), cnt)))


def post_settings(h, s, f, raw, ajax=False):
    for k in SPEC:
        if k in f:
            s[k] = f[k]
    s = {k: (s[k] if (SPEC[k][1] is None or s[k] in SPEC[k][1]) else SPEC[k][0]) for k in SPEC}
    s['gl'] = s['gl'].upper() if re.match(r'^[A-Za-z]{2}$', s['gl']) else 'UA'
    if ajax:
        return h.send(200, 'ok', 'text/plain', {'Set-Cookie': cookie(s)})
    back = f.get('back', '')
    if not back.startswith(P) or '\n' in back or '\r' in back:
        back = P
    return h.send(303, '', headers={'Location': back, 'Set-Cookie': cookie(s)})


def post_pos(h, s, f, raw):
    vid = f.get('v', '')
    if re.match(r'^[\w-]{11}$', vid):
        # periodic position updates are written within a minute; pause / leaving the page writes at once (f=1)
        hist_add({'id': vid, 'title': f.get('title', ''), 'ch': f.get('ch', ''), 'cid': f.get('cid', ''),
                  'dur': f.get('dur', '')}, int(float(f.get('pos', 0) or 0)), int(float(f.get('len', 0) or 0)),
                 flush=f.get('f') == '1')
    return ok(h)


def post_prep(h, s, f, raw):     # the player, near the end with autoplay on: get the next video ready (static/player.js)
    vid = f.get('v', '')
    if re.match(r'^[\w-]{11}$', vid):
        pool.submit(_safe, lambda: stream.prep(vid, int(s['q'])), None)
    return ok(h)


def post_sub(h, s, f, raw):
    cid = f.get('cid', '')
    if re.match(r'^UC[\w-]{22}$', cid) and acc():
        try:
            yt.subscribe(cid, f.get('on') == '1')
            (subc['ids'].add if f.get('on') == '1' else subc['ids'].discard)(cid)
            subc['t'] = 0
        except Exception as e:
            return h.send(502, str(e), 'text/plain')
    if re.match(r'^UC[\w-]{22}$', cid):
        with store.db.lock:
            if f.get('on') == '1':
                U()['subs'][cid] = {'title': f.get('title', ''), 'thumb': f.get('thumb', ''), 'ts': time.time()}
            else:
                U()['subs'].pop(cid, None)
            store.db.save()
    return ok(h)


def yt_list_edit(f, key, vid):
    """api/list for the YouTube account: True when the change lives only on YouTube (nothing local to update)."""
    on = f.get('on') == '1'
    if key == 'likes':
        yt.like(vid, on)
    elif key == 'wl':
        yt.playlist_edit('WL', vid, on)
    elif key.startswith('yt:'):
        yt.playlist_edit(key[3:], vid, on)
        return True
    else:
        yt.act('playlist/create', {'title': f.get('name', '').strip()[:100] or time.strftime('%Y-%m-%d'), 'videoIds': [vid]})
        return True
    return False


def post_list(h, s, f, raw):
    key, vid = f.get('key', ''), f.get('id', '')
    if acc() and re.match(r'^[\w-]{11}$', vid) and (key in ('wl', 'likes') or key.startswith('yt:') or key == '_new'):
        try:
            if yt_list_edit(f, key, vid):
                return ok(h)
        except Exception as e:
            return h.send(502, str(e), 'text/plain')
    with store.db.lock:
        changed = key == '_new'
        if changed:
            key = 'p%d' % int(time.time() * 1000)
            U()['lists'][key] = {'name': f.get('name', '').strip()[:100] or time.strftime('%Y-%m-%d'), 'items': []}
        if key in U()['lists'] and re.match(r'^[\w-]{11}$', vid):
            items = [x for x in U()['lists'][key]['items'] if x['id'] != vid]
            if f.get('on') == '1':
                items.append(vmeta({'id': vid, 'title': f.get('title', ''), 'ch': f.get('ch', ''),
                                    'cid': f.get('cid', ''), 'dur': f.get('dur', '')}))
            U()['lists'][key]['items'] = items
            changed = True
        if changed:
            store.db.save()
    return ok(h)


def post_newlist(h, s, f, raw):
    name = f.get('name', '').strip()[:100]
    if name:
        with store.db.lock:
            U()['lists']['p%d' % int(time.time() * 1000)] = {'name': name, 'items': []}
            store.db.save()
    return h.send(303, '', headers={'Location': P + 'library'})


def post_renlist(h, s, f, raw):
    k = f.get('key', '')
    with store.db.lock:
        if k in U()['lists'] and k not in ('wl', 'likes') and f.get('name', '').strip():
            U()['lists'][k]['name'] = f['name'].strip()[:100]
            store.db.save()
    return ok(h)


def post_dellist(h, s, f, raw):
    k = f.get('key', '')
    with store.db.lock:
        if k in U()['lists'] and k not in ('wl', 'likes'):
            del U()['lists'][k]
            store.db.save()
    return ok(h)


def post_savepl(h, s, f, raw):
    pid = f.get('id', '')
    if re.match(r'^[\w-]+$', pid):
        with store.db.lock:
            if f.get('on') == '1':
                U()['saved'][pid] = {'title': f.get('title', ''), 'first': f.get('first', ''), 'count': f.get('count', '')}
            else:
                U()['saved'].pop(pid, None)
            store.db.save()
    return ok(h)


def drop_offline(uid, vid, ts, why):
    """Saving on the server failed: remove the "saved" mark this request set (unless a copy exists after all)."""
    log_err('offline', uid, vid, 'not saved:', why)
    with store.db.lock:
        u = store.db.d['users'].get(uid)
        e = u and u['offline'].get(vid)
        if not e or e.get('ts') != ts or cache.saved_dir(vid):
            return
        del u['offline'][vid]
        try:
            store.db.save(uid)
        except SaveError:
            pass                 # logged; stays dirty


def offline_when_done(j, vid, uid, ts):
    if not cache.save_when_done(j, vid):
        drop_offline(uid, vid, ts, 'download %s %s' % (j.state, j.err))


def save_offline(vid, q, ts):
    """Copy the video into the saved folder now, or when its download finishes (in the background).
    Runs without store.db.lock: the copy can take long when hard links are not possible."""
    d = cache.cached(vid, q)
    j = d or stream.start(vid, q)
    if isinstance(j, str):
        try:
            cache.save_copy(vid, j)
        except Exception as e:
            drop_offline(REQ.uid, vid, ts, e)
            raise
        return
    j.keep = True                # before anything else can evict it
    j.used, j.touched = True, time.time()
    threading.Thread(target=offline_when_done, args=(j, vid, REQ.uid, ts), daemon=True).start()


def post_offline(h, s, f, raw):
    vid = f.get('v', '')
    if not re.match(r'^[\w-]{11}$', vid):
        return h.send(400, 'bad id', 'text/plain')
    on, q, ts = f.get('on') == '1', int(s['q']), time.time()
    with store.db.lock:
        off = U()['offline']
        if on:
            off[vid] = {'title': f.get('title', ''), 'ch': f.get('ch', ''), 'cid': f.get('cid', ''), 'q': q, 'ts': ts,
                        'dur': U()['hist'].get(vid, {}).get('dur', '')}
        else:
            off.pop(vid, None)
            if not any(vid in u.get('offline', {}) for u in store.db.d['users'].values()):
                cache.remove_saved(vid)     # quick (removes links); under the lock so a parallel save is not lost
        store.db.save()
    if on:
        save_offline(vid, q, ts)
    return ok(h)


def post_stopjob(h, s, f, raw):
    stream.stop_job(f.get('v', ''), int(f.get('q', '0') or 0))
    return ok(h)


def post_cachedel(h, s, f, raw):
    vid = f.get('v', '')
    if not re.match(r'^[\w-]{6,20}$', vid):
        return h.send_error(400)
    cache.remove_cached(vid)
    return ok(h)


def post_histrm(h, s, f, raw):
    with store.db.lock:
        U()['hist'].pop(f.get('v', ''), None)
        store.db.save()
    return ok(h)


def post_histclear(h, s, f, raw):
    with store.db.lock:
        U()['hist'] = {}
        store.db.save()
    return ok(h)


def post_clearcache(h, s, f, raw):
    cache.clear_cache()
    return h.send(303, '', headers={'Location': P + 'settings?back=' + urllib.parse.quote(safe_back(f.get('back', '')), safe='')})


POST = {'api/profile': post_profile, 'cookies': post_cookies, 'api/cookies_del': post_cookies_del, 'import': post_import,
        'api/settings': post_settings, 'api/set': lambda h, s, f, raw: post_settings(h, s, f, raw, ajax=True),
        'api/pos': post_pos, 'api/prep': post_prep, 'api/sub': post_sub, 'api/list': post_list,
        'api/newlist': post_newlist, 'api/renlist': post_renlist, 'api/dellist': post_dellist, 'api/savepl': post_savepl,
        'api/offline': post_offline, 'api/stopjob': post_stopjob, 'api/cachedel': post_cachedel,
        'api/histrm': post_histrm, 'api/histclear': post_histclear, 'api/clearcache': post_clearcache}
