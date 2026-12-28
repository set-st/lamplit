"""The Links pages (links.html, who.html): Jinja2 templates, the shared header from /shared and the static files."""
import hashlib, os
from datetime import datetime

import jinja2

from store import StoreError
from texts import ERROR_KEYS, LANGS, OK_CODES, T

HERE = os.path.dirname(os.path.abspath(__file__))
SHARED = os.environ.get('SHARED', '/shared')
P = '/links/'
STATIC = {}
for _d in (os.path.join(SHARED, 'static'), os.path.join(HERE, 'static')):
    if not os.path.isdir(_d):
        continue
    for _n in ('base.css', 'links.css', 'pwa.js'):
        _p = os.path.join(_d, _n)
        if os.path.exists(_p):
            with open(_p, 'rb') as _fh:
                _b = _fh.read()
            STATIC[_n] = (_b, hashlib.sha1(_b).hexdigest()[:10])


def static_url(n):
    return '%sstatic/%s?v=%s' % (P, n, STATIC[n][1])


ENV = jinja2.Environment(loader=jinja2.FileSystemLoader(
    [os.path.join(HERE, 'templates'), os.path.join(SHARED, 'templates')]),
    autoescape=True, trim_blocks=True, lstrip_blocks=True)


def fmt_time(iso):
    try:
        dt = datetime.strptime(iso[:19], '%Y-%m-%dT%H:%M:%S')
        return dt.astimezone().strftime('%d.%m.%Y %H:%M')
    except Exception:
        return iso[:16].replace('T', ' ')


def user_avatar(user, size=26):
    name = (user.get('name') or '?').strip()
    ini = name[:1].upper() or '?'
    return {
        'ini': ini,
        'color': user.get('color') or '#1e88e5',
        'size': size,
        'fs': max(11, int(round(size * 0.46))),
        'bd': False,
    }


def render_page(store, lg, user_id, q='', g='', err='', ok='', form_url='', form_title='', form_group=None,
                prefill_url='', prefill_title=''):
    lang = {'lg': lg}
    tr = lambda k: T(lang, k)
    users = store.users_list()
    if not users:
        users = [{'id': 1, 'name': 'Me', 'color': '#1e88e5', 'link_count': 0, 'group_count': 0}]
    user = next((u for u in users if u['id'] == user_id), users[0])
    groups = store.groups_list(user['id'])
    group_key = ''
    if g == 'none':
        group_key = 'none'
    elif g and str(g).isdigit():
        gid = int(g)
        if any(gr['id'] == gid for gr in groups):
            group_key = str(gid)
    try:
        links = store.all(user['id'], q=q, group=group_key or None)
    except StoreError:
        links = []
        group_key = ''
    active_group = next((gr for gr in groups if group_key == str(gr['id'])), None)
    assigned = sum(gr['count'] for gr in groups)
    ungrouped = max(0, user['link_count'] - assigned)
    if form_group is None:
        form_group = active_group['id'] if active_group else ''
    users_view = [dict(u, av=user_avatar(u, 24)) for u in users]
    nav = dict(lg=lg)
    ctx = dict(
        P=P, static=static_url, t=tr, lg=lg, langs=LANGS,
        title=tr('links'), q=q, links=links, user=user, users_view=users_view, me=user_avatar(user, 26),
        groups=groups, active_group=active_group, group_key=group_key,
        assigned=assigned, ungrouped=ungrouped, form_url=form_url, form_title=form_title,
        form_group=form_group, fmt_time=fmt_time,
        prefill_url=prefill_url, prefill_title=prefill_title, prefill=bool(prefill_url or prefill_title),
        search_hidden=('<input type="hidden" name="g" value="%s">' % group_key) if group_key else '',
        success=tr(ok) if ok in OK_CODES else '',
        error=tr(ERROR_KEYS[err]) if err in ERROR_KEYS else '',
    )
    return ENV.get_template('links.html').render(**ctx)


def render_who(store, lg, user_id, err='', ok=''):
    lang = {'lg': lg}
    tr = lambda k: T(lang, k)
    users = store.users_list()
    if not users:
        users = [{'id': 1, 'name': 'Me', 'color': '#1e88e5', 'link_count': 0, 'group_count': 0}]
    user = next((u for u in users if u['id'] == user_id), users[0])
    users_view = [dict(u, av=user_avatar(u, 64)) for u in users]
    ctx = dict(
        P=P, static=static_url, t=tr, lg=lg, langs=LANGS, title=tr('profiles'),
        users_view=users_view, user=user, me=user_avatar(user, 26),
        success=tr(ok) if ok in OK_CODES else '',
        error=tr(ERROR_KEYS[err]) if err in ERROR_KEYS else '',
    )
    return ENV.get_template('who.html').render(**ctx)


def render_groups(store, lg, user_id, ok='', err='', form_name=''):
    lang = {'lg': lg}
    tr = lambda k: T(lang, k)
    users = store.users_list()
    if not users:
        users = [{'id': 1, 'name': 'Me', 'color': '#1e88e5', 'link_count': 0, 'group_count': 0}]
    user = next((u for u in users if u['id'] == user_id), users[0])
    groups = store.groups_list(user['id'])
    assigned = sum(gr['count'] for gr in groups)
    ungrouped = max(0, user['link_count'] - assigned)
    users_view = [dict(u, av=user_avatar(u, 24)) for u in users]
    ctx = dict(
        P=P, static=static_url, t=tr, lg=lg, langs=LANGS, title=tr('groups_title'),
        users_view=users_view, user=user, me=user_avatar(user, 26),
        groups=groups, ungrouped=ungrouped, form_name=form_name,
        success=tr(ok) if ok in OK_CODES else '',
        error=tr(ERROR_KEYS[err]) if err in ERROR_KEYS else '',
    )
    return ENV.get_template('groups.html').render(**ctx)


def render_extensions(store, lg, user_id, infos, server_url=''):
    lang = {'lg': lg}
    tr = lambda k: T(lang, k)
    user = store.user(user_id) if store else None
    me = user_avatar(user, 26) if user else None
    for kind in infos:
        infos[kind] = dict(infos[kind], kb=max(1, int(round(infos[kind].get('size', 0) / 1024.0))))
    ctx = dict(
        P=P, static=static_url, t=tr, lg=lg, langs=LANGS, title=tr('ext_title'),
        me=me, ext=infos, server_url=server_url,
    )
    return ENV.get_template('extensions.html').render(**ctx)
