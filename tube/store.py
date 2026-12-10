"""Profiles (server side, shared by devices): the Store on disk, the profile of the current request and its history.
Use store.db (the one Store of the running app); REQ.uid is the current request's profile."""
import json, os, threading, time, traceback

import yt
from common import DATA, REQ, fmt_dur, log_err
from texts import T

COLORS = ('#e53935', '#8e24aa', '#3949ab', '#039be5', '#00897b', '#7cb342', '#fdd835', '#fb8c00', '#6d4c41', '#546e7a')


def new_user(name, color):
    return {'name': name, 'color': color, 'subs': {}, 'hist': {}, 'saved': {}, 'offline': {},
            'lists': {'wl': {'name': '', 'items': []}, 'likes': {'name': '', 'items': []}}}


class SaveError(OSError):
    """A profile could not be written to disk (it stays pending and is retried by flush())."""


def read_json(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def keep_aside(path, e):
    """A file that cannot be parsed: rename it to <path>.corrupt-<time> (kept for recovery) and say so loudly."""
    bad = '%s.corrupt-%d' % (path, time.time())
    try:
        os.replace(path, bad)
    except OSError as e2:
        bad = 'left in place (%s)' % e2
    log_err('!!! CORRUPT DATA FILE %s: %s -> %s' % (path, e, bad))


class Store:
    """Profiles on disk: tube-data/profiles.json (order) + tube-data/users/<id>.json (one file per profile).
    In memory: {'users': {id: {name, color, subs, hist, lists, saved, offline}}, 'order': [ids]}.
    A profile whose file cannot be read stays in profiles.json (self.lost), it is never dropped silently."""
    def __init__(self, data_dir):
        self.lock = threading.RLock()
        self.udir = os.path.join(data_dir, 'users')
        self.index = os.path.join(data_dir, 'profiles.json')
        self.dirty, self.lost, self.index_broken = set(), [], False
        os.makedirs(self.udir, exist_ok=True)
        old = os.path.join(data_dir, 'user.json')
        migrated = not os.path.exists(self.index)
        self.d = self._read_old(old) if migrated else self._read_profiles()
        self._complete()
        if migrated:
            self.save_all()
            if os.path.exists(old):
                os.replace(old, old + '.migrated')     # kept as a backup of the old single-file format
        elif self.index_broken:
            self.save_index()

    def _read_profiles(self):
        """profiles.json and users/<id>.json; an unreadable profile goes to self.lost."""
        users = {}
        for uid in self._read_order():
            try:
                users[uid] = read_json(os.path.join(self.udir, uid + '.json'))
                if not isinstance(users[uid], dict):
                    del users[uid]
                    raise ValueError('not a profile object')
            except ValueError as e:
                keep_aside(os.path.join(self.udir, uid + '.json'), e)
                self.lost.append(uid)
            except OSError as e:
                log_err('!!! profile', uid, 'unreadable (kept in the index):', e)
                self.lost.append(uid)
        return {'users': users, 'order': [u for u in users]}

    @staticmethod
    def _read_old(old):
        """The single file of older versions (user.json), possibly in the first single-user format."""
        try:
            d = read_json(old)
        except Exception:
            d = {}
        if 'users' not in d:            # single-user file of the first versions -> profile "u1"
            u = new_user('', COLORS[0])
            for k in ('subs', 'hist', 'lists', 'saved', 'offline'):
                if k in d:
                    u[k] = d[k]
            d = {'users': {'u1': u}, 'order': ['u1']}
        return d

    def _complete(self):
        """At least one profile, every profile with all its parts, the order listing each profile once."""
        if not self.d['users']:
            self.d = {'users': {'u1': new_user('', COLORS[0])}, 'order': ['u1']}
        for uid, u in self.d['users'].items():
            for k in ('subs', 'hist', 'saved', 'offline', 'lists'):
                u.setdefault(k, {})
            u['lists'].setdefault('wl', {'name': '', 'items': []})
            u['lists'].setdefault('likes', {'name': '', 'items': []})
        self.d.setdefault('order', list(self.d['users']))
        self.d['order'] = [x for x in self.d['order'] if x in self.d['users']] + \
            [x for x in self.d['users'] if x not in self.d['order']]

    def _read_order(self):
        """Profile ids from profiles.json; if it is corrupt, from users/*.json (u1 first, then by creation)."""
        try:
            order = read_json(self.index).get('order', [])
            if isinstance(order, list) and all(isinstance(u, str) for u in order):
                return order
            e = ValueError('no list of profile ids')
        except (ValueError, AttributeError) as e_:
            e = e_
        keep_aside(self.index, e)
        self.index_broken = True
        ids = [n[:-5] for n in os.listdir(self.udir) if n.endswith('.json')]
        return sorted(ids, key=lambda u: (len(u), u))

    @staticmethod
    def _write(path, obj):
        tmp = path + '.tmp'
        try:
            with open(tmp, 'w') as f:
                json.dump(obj, f, ensure_ascii=False)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def save_index(self):
        with self.lock:
            order = self.d['order'] + [u for u in self.lost if u not in self.d['users']]
            try:
                self._write(self.index, {'order': order})
            except Exception as e:
                log_err('profiles.json not written:', traceback.format_exc())
                raise SaveError(str(e)) from e

    def save(self, uid=None):
        """Write one profile (default: the profile of the current request) right away. On failure it stays
        pending (flush() retries) and SaveError is raised."""
        with self.lock:
            uid = uid or getattr(REQ, 'uid', None)
            if uid is None:
                return self.save_all()
            if uid in self.d['users']:
                try:
                    self._write(os.path.join(self.udir, uid + '.json'), self.d['users'][uid])
                except Exception as e:
                    self.dirty.add(uid)
                    log_err('profile', uid, 'not written:', traceback.format_exc())
                    raise SaveError(str(e)) from e
            self.dirty.discard(uid)

    def save_all(self):
        with self.lock:
            for uid in list(self.d['users']):
                self.save(uid)
            self.save_index()

    def mark(self, uid=None):
        """Changed, but can wait: written by flush() within a minute (playback positions)."""
        with self.lock:
            self.dirty.add(uid or REQ.uid)

    def flush(self):
        with self.lock:
            for uid in list(self.dirty):
                try:
                    self.save(uid)
                except SaveError:
                    pass                # logged by save(); stays dirty, retried next time

    def remove(self, uid):
        with self.lock:
            try:
                os.unlink(os.path.join(self.udir, uid + '.json'))
            except OSError:
                pass
            self.dirty.discard(uid)


db = Store(DATA)
os.makedirs(yt.COOKIES_DIR, exist_ok=True)
if os.path.exists(os.path.join(DATA, 'cookies.txt')) and not os.path.exists(yt.cookies_path(db.d['order'][0])):
    os.replace(os.path.join(DATA, 'cookies.txt'), yt.cookies_path(db.d['order'][0]))   # older single-user location


def pick_user(h):
    """Profile of this request: cookie 'tu', else the only profile; None when several exist and none is chosen."""
    c = ''
    for part in (h.headers.get('Cookie') or '').split(';'):
        k, _, v = part.strip().partition('=')
        if k == 'tu':
            c = v
    if c in db.d['users']:
        return c, True
    return db.d['order'][0], len(db.d['users']) == 1


def uname(s, uid):
    return db.d['users'][uid].get('name') or T(s, 'me')


def U():
    """Data of the profile of the current request."""
    return db.d['users'][REQ.uid]


def bind(f):
    """Run f in a pool thread with the current request's profile and YouTube context."""
    uid, ctx = getattr(REQ, 'uid', None), yt.get_ctx()

    def run(*a):
        REQ.uid = uid
        yt.set_ctx(*ctx)
        return f(*a)
    return run


def vmeta(v):
    return {k: v.get(k, '') for k in ('id', 'title', 'ch', 'cid', 'dur') if v.get(k)}


def hist_add(meta, pos=None, dur=None, flush=True):
    with db.lock:
        h = U()['hist']
        e = h.get(meta['id'], {})
        e.update({k: v for k, v in vmeta(meta).items() if v})
        if pos is not None:
            e['pos'] = pos
        if dur:
            e['len'] = dur
        if e.get('len') and not e.get('dur'):
            e['dur'] = fmt_dur(e['len'])
        e['ts'] = time.time()
        h[meta['id']] = e
        if len(h) > 3000:
            for k in sorted(h, key=lambda x: h[x].get('ts', 0))[:500]:
                del h[k]
        if flush:
            db.save()
        else:
            db.mark()


def progress(vid):
    e = U()['hist'].get(vid)
    if e and e.get('len'):
        return min(100, int(100 * e.get('pos', 0) / max(1, e['len'])))
    return 0
