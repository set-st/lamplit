"""Storage of the shared links: users (each has a collection), link groups and links.

Data file: link-exchange-data/links.json (version 2). Shape:
  {"version": 2,
   "users":  [{"id", "name", "color", "created_at"}],
   "groups": [{"id", "user_id", "name", "created_at"}],
   "links":  [{"id", "user_id", "group_id", "url", "title", "domain", "source_device", "created_at"}]}
Old version 1 files (only "links") are moved to a default user "Me". Links are kept oldest first in the file and
returned newest first; the same URL is stored once per user, a repeated share moves it to the top. Each user keeps
the last MAX_LINKS links.
"""
import json, os, re, threading
from datetime import datetime, timezone
from urllib.parse import urlsplit

MAX_LINKS = 500
MAX_URL = 2048
MAX_TITLE = 300
MAX_DEVICE = 80
MAX_USER = 60
MAX_GROUP = 80
DATA = os.environ.get('LINKS_DATA', '/data')
PALETTE = ('#1e88e5', '#e53935', '#43a047', '#fb8c00', '#8e24aa',
           '#00897b', '#d81b60', '#3949ab', '#6d4c41', '#00acc1')

_CTRL = re.compile(r'[\x00-\x1f\x7f]+')
_COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')
UNSET = object()


class StoreError(ValueError):
    """A refusal that the API and the pages show to the user; code selects the message."""

    def __init__(self, code, message=None):
        self.code = code
        super().__init__(message or code)

    @property
    def status(self):
        if self.code in ('duplicate_user', 'duplicate_group', 'last_user'):
            return 409
        if self.code == 'not_found':
            return 404
        return 400


def normalize_url(raw):
    """An http(s) URL; a missing scheme gets https://. Raises StoreError('bad_url')."""
    if not isinstance(raw, str):
        raise StoreError('bad_url', 'URL must be a string')
    url = raw.strip()
    if not url:
        raise StoreError('bad_url', 'URL is required')
    if any(ch.isspace() for ch in url):
        raise StoreError('bad_url', 'URL must not contain spaces')
    if '://' not in url:
        if ':' in url:                         # another scheme (javascript:, data:, mailto:) or a bare host:port
            raise StoreError('bad_url', 'Only http:// and https:// links are supported')
        url = 'https://' + url
    if len(url) > MAX_URL:
        raise StoreError('bad_url', 'URL is too long')
    try:
        parts = urlsplit(url)
        parts.port                              # raises ValueError for a bad port
    except ValueError:
        raise StoreError('bad_url', 'Invalid URL')
    if parts.scheme.lower() not in ('http', 'https') or not parts.hostname:
        raise StoreError('bad_url', 'Only http:// and https:// links are supported')
    if _CTRL.search(url):
        raise StoreError('bad_url', 'Invalid URL')
    return url, parts.hostname.lower(), parts.port


def clean_text(value, limit, field):
    if value is None:
        return ''
    if not isinstance(value, str):
        raise StoreError('bad_request', '%s must be a string' % field)
    value = _CTRL.sub(' ', value).strip()
    return value[:limit]


def clean_name(value, limit, field):
    text = clean_text(value, limit, field)
    if not text:
        raise StoreError('bad_name', '%s is required' % field)
    return text


def _id_of(value):
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def now_iso():
    now = datetime.now(timezone.utc)
    return now.strftime('%Y-%m-%dT%H:%M:%S.') + '%03dZ' % (now.microsecond // 1000)


class Store:
    def __init__(self, data_dir=None, filename='links.json'):
        self.dir = data_dir or DATA
        self.path = os.path.join(self.dir, filename)
        self.lock = threading.RLock()
        self.users = []
        self.groups = []
        self.links = []
        self.next_user_id = 1
        self.next_group_id = 1
        self.next_link_id = 1
        self._load()

    # ---------------------------------------------------------------- reading the file / migration
    def _load(self):
        if not os.path.exists(self.path):
            self.users = [self._default_user(1)]
            self._reindex()
            return
        migrated = False
        try:
            with open(self.path, 'r', encoding='utf-8') as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                raise ValueError('storage is not an object')
            if data.get('version') != 2:
                migrated = True
            users = []
            seen = set()
            for item in data.get('users') or []:
                if not isinstance(item, dict):
                    continue
                uid = _id_of(item.get('id'))
                if uid is None or uid in seen:
                    continue
                seen.add(uid)
                name = clean_text(item.get('name'), MAX_USER, 'name') or 'User'
                color = item.get('color')
                if not isinstance(color, str) or not _COLOR.match(color):
                    color = PALETTE[(uid - 1) % len(PALETTE)]
                users.append({
                    'id': uid,
                    'name': name,
                    'color': color,
                    'created_at': clean_text(item.get('created_at'), 40, 'created_at') or now_iso(),
                })
            if not users:
                users = [self._default_user(1)]
                migrated = True
            by_user = dict((u['id'], u) for u in users)
            groups = []
            gseen = set()
            for item in data.get('groups') or []:
                if not isinstance(item, dict):
                    continue
                gid = _id_of(item.get('id'))
                uid = _id_of(item.get('user_id'))
                if gid is None or gid in gseen or uid not in by_user:
                    continue
                name = clean_text(item.get('name'), MAX_GROUP, 'name')
                if not name:
                    continue
                gseen.add(gid)
                groups.append({
                    'id': gid,
                    'user_id': uid,
                    'name': name,
                    'created_at': clean_text(item.get('created_at'), 40, 'created_at') or now_iso(),
                })
            by_group = dict((g['id'], g) for g in groups)
            links = []
            lseen = set()
            for item in data.get('links') or []:
                if not isinstance(item, dict):
                    continue
                lid = _id_of(item.get('id'))
                if lid is None or lid in lseen:
                    continue
                try:
                    url, domain, _ = normalize_url(item.get('url'))
                except StoreError:
                    continue
                lseen.add(lid)
                uid = _id_of(item.get('user_id'))
                if uid not in by_user:
                    uid = users[0]['id']
                    migrated = True
                gid = _id_of(item.get('group_id'))
                if gid not in by_group or by_group[gid]['user_id'] != uid:
                    if gid is not None and gid not in by_group:
                        migrated = True
                    gid = None
                links.append({
                    'id': lid,
                    'user_id': uid,
                    'group_id': gid,
                    'url': url,
                    'title': clean_text(item.get('title'), MAX_TITLE, 'title'),
                    'domain': clean_text(item.get('domain'), 255, 'domain') or domain,
                    'source_device': clean_text(item.get('source_device'), MAX_DEVICE, 'source_device'),
                    'created_at': clean_text(item.get('created_at'), 40, 'created_at') or now_iso(),
                })
            links = self._trim_per_user(links)
            self.users, self.groups, self.links = users, groups, links
            self._reindex()
            if migrated:
                try:
                    self._write_locked_values()
                except OSError:
                    pass
        except Exception:
            # keep a broken file aside instead of overwriting it silently
            try:
                bad = '%s.corrupt-%d' % (self.path, int(datetime.now().timestamp()))
                os.replace(self.path, bad)
            except OSError:
                pass
            self.users = [self._default_user(1)]
            self.groups = []
            self.links = []
            self._reindex()

    @staticmethod
    def _default_user(uid):
        return {'id': uid, 'name': 'Me', 'color': PALETTE[(uid - 1) % len(PALETTE)], 'created_at': now_iso()}

    @staticmethod
    def _trim_per_user(links):
        counts = {}
        for l in links:
            counts[l['user_id']] = counts.get(l['user_id'], 0) + 1
        out = []
        for l in links:
            uid = l['user_id']
            if counts.get(uid, 0) > MAX_LINKS:
                counts[uid] -= 1
                continue
            out.append(l)
        return out

    def _reindex(self):
        self.next_user_id = max([u['id'] for u in self.users] or [0]) + 1
        self.next_group_id = max([g['id'] for g in self.groups] or [0]) + 1
        self.next_link_id = max([l['id'] for l in self.links] or [0]) + 1

    # ---------------------------------------------------------------- output helpers
    @staticmethod
    def _group_out(g, links):
        out = dict(g)
        out['count'] = sum(1 for l in links if l['user_id'] == g['user_id'] and l['group_id'] == g['id'])
        return out

    @staticmethod
    def _user_out(u, groups, links):
        out = dict(u)
        out['link_count'] = sum(1 for l in links if l['user_id'] == u['id'])
        out['group_count'] = sum(1 for g in groups if g['user_id'] == u['id'])
        return out

    @staticmethod
    def _link_out(l, group_names):
        out = dict(l)
        gid = l.get('group_id')
        out['group_id'] = gid
        out['group_name'] = group_names.get(gid, '') if gid else ''
        return out

    def _require_user_locked(self, user_id):
        uid = _id_of(user_id)
        user = next((u for u in self.users if u['id'] == uid), None)
        if user is None:
            raise StoreError('no_user', 'User not found')
        return user

    def _group_names_locked(self, uid):
        return dict((g['id'], g['name']) for g in self.groups if g['user_id'] == uid)

    def _resolve_group_locked(self, uid, group_id):
        """None for 'no group'; a group id of this user; raises no_group for anything else."""
        if group_id is None or group_id == '' or group_id == 0 or group_id == '0':
            return None
        gid = _id_of(group_id)
        if gid is None:
            raise StoreError('no_group', 'Group not found')
        if not any(g['id'] == gid and g['user_id'] == uid for g in self.groups):
            raise StoreError('no_group', 'Group not found')
        return gid

    # ---------------------------------------------------------------- users
    def users_list(self):
        with self.lock:
            return [self._user_out(u, self.groups, self.links) for u in self.users]

    def user(self, user_id):
        uid = _id_of(user_id)
        with self.lock:
            u = next((u for u in self.users if u['id'] == uid), None)
            return self._user_out(u, self.groups, self.links) if u else None

    def add_user(self, name):
        nm = clean_name(name, MAX_USER, 'name')
        with self.lock:
            if any(u['name'].casefold() == nm.casefold() for u in self.users):
                raise StoreError('duplicate_user', 'A user with this name already exists')
            uid = self.next_user_id
            user = {'id': uid, 'name': nm, 'color': PALETTE[(uid - 1) % len(PALETTE)], 'created_at': now_iso()}
            users = self.users + [user]
            self._write_locked_values(users=users)
            self.users = users
            self.next_user_id = uid + 1
            return self._user_out(user, self.groups, self.links)

    def rename_user(self, user_id, name):
        nm = clean_name(name, MAX_USER, 'name')
        with self.lock:
            uid = self._require_user_locked(user_id)['id']
            if any(u['id'] != uid and u['name'].casefold() == nm.casefold() for u in self.users):
                raise StoreError('duplicate_user', 'A user with this name already exists')
            users = [dict(u, name=nm) if u['id'] == uid else u for u in self.users]
            self._write_locked_values(users=users)
            self.users = users
            return self._user_out(next(u for u in users if u['id'] == uid), self.groups, self.links)

    def delete_user(self, user_id):
        with self.lock:
            uid = self._require_user_locked(user_id)['id']
            if len(self.users) <= 1:
                raise StoreError('last_user', 'The last user cannot be deleted')
            users = [u for u in self.users if u['id'] != uid]
            groups = [g for g in self.groups if g['user_id'] != uid]
            links = [l for l in self.links if l['user_id'] != uid]
            self._write_locked_values(users=users, groups=groups, links=links)
            self.users, self.groups, self.links = users, groups, links
            return True

    # ---------------------------------------------------------------- groups
    def groups_list(self, user_id):
        with self.lock:
            uid = self._require_user_locked(user_id)['id']
            return [self._group_out(g, self.links) for g in self.groups if g['user_id'] == uid]

    def add_group(self, user_id, name):
        nm = clean_name(name, MAX_GROUP, 'name')
        with self.lock:
            uid = self._require_user_locked(user_id)['id']
            if any(g['user_id'] == uid and g['name'].casefold() == nm.casefold() for g in self.groups):
                raise StoreError('duplicate_group', 'A group with this name already exists')
            gid = self.next_group_id
            group = {'id': gid, 'user_id': uid, 'name': nm, 'created_at': now_iso()}
            groups = self.groups + [group]
            self._write_locked_values(groups=groups)
            self.groups = groups
            self.next_group_id = gid + 1
            return self._group_out(group, self.links)

    def rename_group(self, user_id, group_id, name):
        nm = clean_name(name, MAX_GROUP, 'name')
        with self.lock:
            uid = self._require_user_locked(user_id)['id']
            gid = _id_of(group_id)
            group = next((g for g in self.groups if g['id'] == gid and g['user_id'] == uid), None)
            if group is None:
                raise StoreError('no_group', 'Group not found')
            if any(g['user_id'] == uid and g['id'] != gid and g['name'].casefold() == nm.casefold()
                   for g in self.groups):
                raise StoreError('duplicate_group', 'A group with this name already exists')
            groups = [dict(g, name=nm) if g['id'] == gid else g for g in self.groups]
            self._write_locked_values(groups=groups)
            self.groups = groups
            return self._group_out(next(g for g in groups if g['id'] == gid), self.links)

    def delete_group(self, user_id, group_id):
        with self.lock:
            uid = self._require_user_locked(user_id)['id']
            gid = _id_of(group_id)
            if not any(g['id'] == gid and g['user_id'] == uid for g in self.groups):
                raise StoreError('no_group', 'Group not found')
            groups = [g for g in self.groups if g['id'] != gid]
            links = [dict(l, group_id=None) if l['user_id'] == uid and l['group_id'] == gid else l
                     for l in self.links]
            self._write_locked_values(groups=groups, links=links)
            self.groups, self.links = groups, links
            return True

    # ---------------------------------------------------------------- links
    def all(self, user_id, q='', device='', group=None, limit=None):
        """Newest first for one user; group=None: all, 'none' or 0: ungrouped, number: one group."""
        with self.lock:
            uid = self._require_user_locked(user_id)['id']
            names = self._group_names_locked(uid)
            want_group = UNSET
            if group is not None and group != '':
                if group == 'none' or group == 0 or group == '0':
                    want_group = None
                else:
                    gid = _id_of(group)
                    if gid is None or gid not in names:
                        raise StoreError('no_group', 'Group not found')
                    want_group = gid
            links = [l for l in self.links if l['user_id'] == uid]
            if want_group is not UNSET:
                links = [l for l in links if l.get('group_id') == want_group]
            links = [self._link_out(l, names) for l in reversed(links)]
        q = (q or '').strip().casefold()
        if q:
            links = [l for l in links if q in ' '.join(
                (l['url'], l['title'], l['domain'], l['source_device'], l.get('group_name', ''))).casefold()]
        device = (device or '').strip().casefold()
        if device:
            links = [l for l in links if l['source_device'].casefold() == device]
        if limit is not None:
            links = links[:limit]
        return links

    def count(self):
        with self.lock:
            return len(self.links)

    def stats(self):
        with self.lock:
            return {'links': len(self.links), 'users': len(self.users), 'groups': len(self.groups)}

    def add(self, user_id, url, title=None, device=None, group_id=UNSET):
        """Add a link to a user's collection, or move an existing URL there to the top. Returns (link, created)."""
        norm_url, domain, _ = normalize_url(url)
        title_clean = clean_text(title, MAX_TITLE, 'title') if title is not None else None
        device_clean = clean_text(device, MAX_DEVICE, 'source_device') if device is not None else None
        with self.lock:
            uid = self._require_user_locked(user_id)['id']
            group_set = group_id is not UNSET
            gid = self._resolve_group_locked(uid, group_id) if group_set else None
            names = self._group_names_locked(uid)
            old = next((l for l in self.links if l['user_id'] == uid and l['url'] == norm_url), None)
            links = [l for l in self.links if not (l['user_id'] == uid and l['url'] == norm_url)]
            if old is not None:
                old_gid = old.get('group_id') if old.get('group_id') in names else None
                link = {
                    'id': old['id'],
                    'user_id': uid,
                    'group_id': gid if group_set else old_gid,
                    'url': norm_url,
                    'title': title_clean if title_clean else old['title'],
                    'domain': domain,
                    'source_device': device_clean if device_clean else old['source_device'],
                    'created_at': now_iso(),
                }
                created = False
            else:
                link = {
                    'id': self.next_link_id,
                    'user_id': uid,
                    'group_id': gid if group_set else None,
                    'url': norm_url,
                    'title': title_clean or '',
                    'domain': domain,
                    'source_device': device_clean or '',
                    'created_at': now_iso(),
                }
                created = True
            links.append(link)
            links = self._trim_per_user(links)
            self._write_locked_values(links=links)
            self.links = links
            if created:
                self.next_link_id += 1
            return self._link_out(link, names), created

    def update_link(self, user_id, link_id, title=UNSET, group_id=UNSET):
        with self.lock:
            uid = self._require_user_locked(user_id)['id']
            lid = _id_of(link_id)
            old = next((l for l in self.links if l['id'] == lid and l['user_id'] == uid), None)
            if old is None:
                raise StoreError('not_found', 'Link not found')
            names = self._group_names_locked(uid)
            link = dict(old)
            if title is not UNSET:
                link['title'] = clean_text(title if title is not None else '', MAX_TITLE, 'title')
            if group_id is not UNSET:
                link['group_id'] = self._resolve_group_locked(uid, group_id)
            links = [link if l['id'] == lid and l['user_id'] == uid else l for l in self.links]
            self._write_locked_values(links=links)
            self.links = links
            return self._link_out(link, names)

    def delete_link(self, user_id, link_id):
        with self.lock:
            uid = self._require_user_locked(user_id)['id']
            lid = _id_of(link_id)
            if lid is None:
                return False
            links = [l for l in self.links if not (l['id'] == lid and l['user_id'] == uid)]
            if len(links) == len(self.links):
                return False
            self._write_locked_values(links=links)
            self.links = links
            return True

    # kept for callers of the old store API (tests, scripts): delete by id of a user
    def delete(self, user_id, link_id):
        return self.delete_link(user_id, link_id)

    def _write_locked_values(self, users=None, groups=None, links=None):
        users = self.users if users is None else users
        groups = self.groups if groups is None else groups
        links = self.links if links is None else links
        tmp = '%s.%d.%d.tmp' % (self.path, os.getpid(), threading.get_ident())
        os.makedirs(self.dir, exist_ok=True)
        payload = {'version': 2, 'users': users, 'groups': groups, 'links': links}
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp, self.path)
