"""What the pages send (POST): playlists, radio stations, likes, plays, metadata searches, profiles, settings. Each handler
answers by raising common.R (JSON or a redirect)."""
import json, os, re, secrets, threading, time, urllib.parse
import lib, meta, radio
from common import COOKIE_AGE, P, REQ, R, drop_pl_art, inside, jsn
from pages_me import my_pl
from texts import LANGS, T


# ---------------------------------------------------------------- playlists
def pl_renumber(pid):
    for k, r in enumerate(lib.q('SELECT rowid FROM pl_items WHERE pl=? ORDER BY pos, rowid', (pid,))):
        lib.ex('UPDATE pl_items SET pos=? WHERE rowid=?', (k, r['rowid']))


def pl_add(pid, ids):
    top = lib.q1('SELECT MAX(pos) m FROM pl_items WHERE pl=?', (pid,))['m']
    k = -1 if top is None else top
    for tid in ids:
        if re.match(r'^\w{12}$', tid) and (lib.q1('SELECT 1 FROM tracks WHERE id=?', (tid,)) or
                                            lib.q1('SELECT 1 FROM stations WHERE id=?', (tid,))):
            k += 1
            lib.ex('INSERT INTO pl_items(pl, pos, track_id) VALUES (?,?,?)', (pid, k, tid))


def pl_rm(pid, f, ids, name):
    lib.ex('DELETE FROM pl_items WHERE pl=? AND pos=?', (pid, int(f.get('pos') or -1)))
    pl_renumber(pid)


def pl_move(pid, f, ids, name):
    rows = [r['track_id'] for r in lib.q('SELECT track_id FROM pl_items WHERE pl=? ORDER BY pos', (pid,))]
    i, j = int(f.get('pos') or 0), int(f.get('to') or 0)
    if 0 <= i < len(rows) and 0 <= j < len(rows):
        rows.insert(j, rows.pop(i))
        lib.ex('DELETE FROM pl_items WHERE pl=?', (pid,))
        for k, tid in enumerate(rows):
            lib.ex('INSERT INTO pl_items(pl, pos, track_id) VALUES (?,?,?)', (pid, k, tid))


def pl_cover(pid, f, ids, name):
    """The cover: an album's (album=id), or back to automatic (album empty)."""
    dest = lib.art_path('pl', pid)
    al = f.get('album', '')
    if re.match(r'^\w{12}$', al) and os.path.exists(lib.art_path('al', al)):
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        for small in (False, True):
            with open(lib.art_path('al', al, small), 'rb') as src, open(lib.art_path('pl', pid, small), 'wb') as out:
                out.write(src.read())
    else:
        drop_pl_art(pid)


def pl_ren(pid, f, ids, name):
    if name:
        lib.ex('UPDATE playlists SET name=? WHERE id=?', (name, pid))


def pl_del(pid, f, ids, name):
    drop_pl_art(pid)
    lib.ex('DELETE FROM pl_items WHERE pl=?', (pid,))
    lib.ex('DELETE FROM playlists WHERE id=?', (pid,))


PL_ACTIONS = {'add': lambda pid, f, ids, name: pl_add(pid, ids), 'rm': pl_rm, 'move': pl_move, 'cover': pl_cover, 'ren': pl_ren,
              'del': pl_del}


def pl_post(f):
    """api/pl: new (name, ids), add (pl, ids), rm (pl, pos), move (pl, pos, to), cover (pl, album), ren (pl, name), del (pl)."""
    a, name = f.get('a'), (f.get('name') or '').strip()[:80]
    ids = [x for x in (f.get('ids') or '').split(',') if x]
    if a == 'new' and name:
        pid = secrets.token_hex(6)
        lib.ex('INSERT INTO playlists(id, cid, name, ts) VALUES (?,?,?,?)', (pid, REQ.cid, name, time.time()))
        pl_add(pid, ids)
        return pid
    pl = my_pl(f.get('pl', ''))
    if not pl:
        return None
    pid = pl['id']
    if a in PL_ACTIONS:
        PL_ACTIONS[a](pid, f, ids, name)
    return pid


def post_pl(h, f):
    pid = pl_post(f)
    if f.get('back'):               # a form on the playlist pages: back to the page
        go = P + 'playlists' if f.get('a') == 'del' or not pid else P + 'playlist/' + pid + ('?e=1' if f.get('a') in ('ren', 'rm', 'move') else '')
        raise R(303, b'', headers={'Location': go})
    jsn({'ok': pid is not None, 'id': pid or ''})


def post_plcover(h, qs, n):
    """A picture sent as it is (the playlist's own cover), at most 15 MB."""
    pl = my_pl(qs.get('pl', ''))
    data = h.rfile.read(n) if 0 < n <= 15 * 1024 * 1024 else b''
    ok = False
    if pl and data:
        os.makedirs(os.path.dirname(lib.art_path('pl', pl['id'])), exist_ok=True)
        ok = lib.save_image(data, lib.art_path('pl', pl['id']))
    jsn({'ok': bool(ok)})


# ---------------------------------------------------------------- radio stations
def radio_add(f):
    """One station from the catalogue (its JSON) or a typed one (name + url)."""
    try:
        d = json.loads(f['d']) if f.get('d') else {'name': (f.get('name') or '').strip()[:120], 'url': (f.get('url') or '').strip()}
    except ValueError:
        raise R(400, b'')
    if not d.get('name') or not re.match(r'^https?://', d.get('url') or ''):
        raise R(400, b'')
    i = radio.add(d)
    if f.get('back'):
        raise R(303, b'', headers={'Location': P + 'radio'})
    jsn({'ok': 1, 'id': i})


def radio_addall(f):
    """Everything the catalogue page found."""
    try:
        lst = json.loads(f.get('d') or '[]')
    except ValueError:
        lst = []
    n = 0
    for d in lst[:100]:
        if d.get('name') and re.match(r'^https?://', d.get('url') or ''):
            radio.add(d)
            n += 1
    jsn({'ok': 1, 'n': n})


def post_radio(h, f):
    a = f.get('a')
    if a == 'add':
        radio_add(f)
    if a == 'addall':
        radio_addall(f)
    if a == 'del' and radio.is_station(f.get('id', '')):
        radio.remove(f['id'])
        jsn({'ok': 1})
    raise R(400, b'')


# ---------------------------------------------------------------- likes, plays, metadata
def known_track(tid):
    return re.match(r'^\w{12}$', tid) and lib.q1('SELECT 1 FROM tracks WHERE id=?', (tid,))


def post_like(h, f):
    tid = f.get('id', '')
    if known_track(tid):
        if f.get('on') == '1':
            lib.ex('INSERT OR REPLACE INTO likes(cid, track_id, ts) VALUES (?,?,?)', (REQ.cid, tid, time.time()))
        else:
            lib.ex('DELETE FROM likes WHERE cid=? AND track_id=?', (REQ.cid, tid))
    jsn({'ok': 1})


def post_played(h, f):
    tid = f.get('id', '')
    if known_track(tid):
        lib.ex('INSERT INTO plays(cid, track_id, ts) VALUES (?,?,?)', (REQ.cid, tid, time.time()))
    jsn({'ok': 1})


def post_meta(h, f):
    if re.match(r'^\w{12}$', f.get('album', '')):
        found = meta.album_now(f['album'])
    elif re.match(r'^\w{10}$', f.get('artist', '')):
        found = meta.artist_now(f['artist'])
    else:
        raise R(400, b'')
    jsn({'ok': found is not None, 'found': found or []})


# ---------------------------------------------------------------- profiles and settings
def drop_profile(uid):
    """A profile with its plays, likes and playlists."""
    lib.ex('DELETE FROM users WHERE id=?', (uid,))
    lib.ex('DELETE FROM plays WHERE cid=?', (uid,))
    lib.ex('DELETE FROM likes WHERE cid=?', (uid,))
    for r in lib.q('SELECT id FROM playlists WHERE cid=?', (uid,)):
        lib.ex('DELETE FROM pl_items WHERE pl=?', (r['id'],))
        drop_pl_art(r['id'])
    lib.ex('DELETE FROM playlists WHERE cid=?', (uid,))


def post_profile(h, f):
    a, uid, name = f.get('a'), f.get('u', ''), (f.get('name') or '').strip()[:40]
    if a == 'add' and name:
        lib.add_user(name)
    elif a == 'ren' and name:
        lib.ex('UPDATE users SET name=? WHERE id=?', (name, uid))
    elif a == 'del' and len(lib.users()) > 1:
        drop_profile(uid)
    raise R(303, b'', headers={'Location': P + 'who?m=1'})


def post_settings(h, f):
    hdr = {'Location': P + 'settings'}
    if f.get('lg') in LANGS:
        hdr['Set-Cookie'] = 'mu=lg-%s; Path=%s; Max-Age=%d; SameSite=Lax' % (f['lg'], P, COOKIE_AGE)
    if f.get('rescan'):
        threading.Thread(target=lib.scan, daemon=True).start()
    if f.get('root'):
        path = os.path.realpath(f['root'])
        if inside(path, os.path.realpath(lib.HOST)) and os.path.isdir(path):
            lib.set_root(path)
            threading.Thread(target=lib.scan, daemon=True).start()
            hdr['Location'] = P + 'settings?msg=' + urllib.parse.quote(T(REQ.s, 'root_set'))
    if f.get('meta'):
        lib.ex('UPDATE albums SET cover_try=0 WHERE cover=0')
        lib.ex('UPDATE artists SET pic_try=0 WHERE pic=0')
        lib.ex("UPDATE artists SET meta_try=0 WHERE qid=''")
        lib.ex("UPDATE albums SET mb_try=0 WHERE cover=0 OR year=0 OR genre=''")
        meta.wake()
    raise R(303, b'', headers=hdr)


# the form posts: path → handler(h, form fields); api/plcover (a raw picture) is apart
POST = {'api/radio': post_radio, 'api/pl': post_pl, 'api/like': post_like, 'api/played': post_played, 'api/meta': post_meta,
        'api/profile': post_profile, 'settings': post_settings}


def post(h, p, qs):
    n = int(h.headers.get('Content-Length') or 0)
    if p == 'api/plcover':
        post_plcover(h, qs, n)
    body = h.rfile.read(n).decode('utf-8', 'replace') if n else ''
    f = {k: v[-1] for k, v in urllib.parse.parse_qs(body).items()}
    if p in POST:
        POST[p](h, f)
    raise R(404, b'')
