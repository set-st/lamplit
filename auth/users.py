#!/usr/bin/env python3
"""Accounts of the Lamplit sign-in form: certs/tls/auth-users.json (mounted into the auth service at /tls).

{"version": 1, "enabled": true, "users": [{"login": "stas", "hash": "pbkdf2_sha256:...", "created_at": "...", "updated_at": "..."}]}
Only password hashes are stored, never plaintext; the file is written atomically with mode 600. Used by
tools/manage.sh auth (add, set, del, enable/disable) and read by auth/app.py (it re-reads the file when its mtime changes).
"""
import argparse, json, os, re, sys, tempfile
from datetime import datetime, timezone

DEFAULT = '/tls/auth-users.json'
LOGIN_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._@+-]{0,63}$')


class AccountError(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def now_iso():
    now = datetime.now(timezone.utc)
    return now.strftime('%Y-%m-%dT%H:%M:%S.') + '%03dZ' % (now.microsecond // 1000)


def check_login(login):
    login = (login or '').strip()
    if not LOGIN_RE.match(login):
        raise AccountError('bad_login', 'login must be 1..64 characters: letters, digits, . _ @ + - (start with a letter or digit)')
    return login


def check_hash(value):
    value = (value or '').strip()
    if not value or len(value) > 4096 or any(ch in value for ch in '\r\n\x00'):
        raise AccountError('bad_hash', 'invalid password hash')
    if not (value.startswith('pbkdf2_sha256:') or value.startswith('pbkdf2_sha256$')):
        raise AccountError('bad_hash', 'invalid password hash')
    return value


def load(path):
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise ValueError('not an object')
    except FileNotFoundError:
        return {'version': 1, 'enabled': True, 'users': []}
    except Exception as e:
        raise AccountError('corrupt', 'cannot read %s: %s' % (path, e))
    users = []
    seen = set()
    for item in data.get('users') or []:
        if not isinstance(item, dict):
            continue
        try:
            login = check_login(item.get('login'))
            h = check_hash(item.get('hash'))
        except AccountError:
            continue
        if login in seen:
            continue
        seen.add(login)
        users.append({
            'login': login,
            'hash': h,
            'created_at': item.get('created_at') if isinstance(item.get('created_at'), str) else now_iso(),
            'updated_at': item.get('updated_at') if isinstance(item.get('updated_at'), str) else '',
        })
    return {'version': 1, 'enabled': data.get('enabled', True) is not False, 'users': users}


def save(path, data):
    folder = os.path.dirname(path) or '.'
    os.makedirs(folder, exist_ok=True)
    payload = {'version': 1, 'enabled': data.get('enabled', True) is not False, 'users': data.get('users') or []}
    fd, tmp = tempfile.mkstemp(prefix='.auth-users-', suffix='.tmp', dir=folder)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write('\n')
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def add_user(path, login, password_hash):
    login = check_login(login)
    h = check_hash(password_hash)
    data = load(path)
    if any(u['login'] == login for u in data['users']):
        raise AccountError('exists', "user '%s' already exists (use: tools/manage.sh auth set %s)" % (login, login))
    stamp = now_iso()
    data['users'].append({'login': login, 'hash': h, 'created_at': stamp, 'updated_at': stamp})
    save(path, data)
    return login, False


def set_password(path, login, password_hash, create=False):
    login = check_login(login)
    h = check_hash(password_hash)
    data = load(path)
    stamp = now_iso()
    for u in data['users']:
        if u['login'] == login:
            u['hash'] = h
            u['updated_at'] = stamp
            save(path, data)
            return login, False
    if not create:
        raise AccountError('not_found', "user '%s' does not exist (use: tools/manage.sh auth add %s)" % (login, login))
    data['users'].append({'login': login, 'hash': h, 'created_at': stamp, 'updated_at': stamp})
    save(path, data)
    return login, True


def delete_user(path, login):
    login = check_login(login)
    data = load(path)
    users = [u for u in data['users'] if u['login'] != login]
    if len(users) == len(data['users']):
        raise AccountError('not_found', "user '%s' does not exist" % login)
    data['users'] = users
    save(path, data)
    return True


def set_enabled(path, enabled):
    data = load(path)
    data['enabled'] = bool(enabled)
    save(path, data)
    return data


def main(argv=None):
    ap = argparse.ArgumentParser(description='Lamplit login accounts (certs/tls/auth-users.json)')
    ap.add_argument('--file', default=os.environ.get('AUTH_USERS_FILE') or DEFAULT)
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list')
    p = sub.add_parser('add')
    p.add_argument('login')
    p = sub.add_parser('set')
    p.add_argument('login')
    p.add_argument('--create', action='store_true')
    p = sub.add_parser('del')
    p.add_argument('login')
    sub.add_parser('enable')
    sub.add_parser('disable')
    p = sub.add_parser('has')
    p.add_argument('login')
    sub.add_parser('count')
    sub.add_parser('status')
    args = ap.parse_args(argv)
    try:
        if args.cmd == 'list':
            data = load(args.file)
            for u in data['users']:
                print('%s\t%s' % (u['login'], u.get('created_at', '')))
            return 0
        if args.cmd == 'add':
            h = sys.stdin.readline().strip()
            login, _ = add_user(args.file, args.login, h)
            print('added %s' % login)
            return 0
        if args.cmd == 'set':
            h = sys.stdin.readline().strip()
            login, created = set_password(args.file, args.login, h, create=args.create)
            print(('added %s' if created else 'password of %s changed') % login)
            return 0
        if args.cmd == 'del':
            delete_user(args.file, args.login)
            print('deleted %s' % args.login)
            return 0
        if args.cmd == 'enable':
            set_enabled(args.file, True)
            print('enabled')
            return 0
        if args.cmd == 'disable':
            set_enabled(args.file, False)
            print('disabled')
            return 0
        if args.cmd == 'has':
            data = load(args.file)
            return 0 if any(u['login'] == args.login for u in data['users']) else 1
        if args.cmd == 'count':
            data = load(args.file)
            print(len(data['users']))
            return 0
        if args.cmd == 'status':
            data = load(args.file)
            n = len(data['users'])
            print('enabled=%d users=%d' % (1 if data.get('enabled', True) and n > 0 else 0, n))
            return 0
    except AccountError as e:
        print('error: %s' % e, file=sys.stderr)
        return 2
    return 1


if __name__ == '__main__':
    sys.exit(main())
