"""Pages: the library (history, lists, saved, cache), a list, the background tasks panel, settings, profiles."""
import json, os, re, urllib.parse

import cache, store, yt
from account import acc
from common import P, REQ, SPEC, _safe, esc, fmt_dur, hlg, human_size, img, notfound, pool
from pages_home import yt_section
from store import COLORS, U, bind, uname
from texts import T
from ui import av, cards, page


def p_who(h, s, qs):
    manage = qs.get('m') == '1'
    users = [{'id': uid, 'on': uid == REQ.uid and getattr(REQ, 'chosen', False), 'name': uname(s, uid),
              'raw_name': store.db.d['users'][uid].get('name', ''), 'color': store.db.d['users'][uid].get('color'),
              'av': av(uid, 36 if manage else 96)} for uid in store.db.d['order']]
    return page(s, T(s, 'profiles' if manage else 'who'), 'profiles/who.html', '', manage=manage, users=users,
                colors=COLORS, plus={'size': 96, 'fs': 48, 'color': '#333', 'ini': '+'})


def list_items(key):
    return [dict(x, type='video', list='local:' + key) for x in U()['lists'][key]['items']]


def cached_cards(s, cl):
    """The videos in the server's cache (cache.cached_list()) as library cards; titles from the profiles, else
    (cache made before titles were stored) asked from YouTube once and kept next to the video."""
    known = {}
    for u in store.db.d['users'].values():
        for k, x in list(u.get('offline', {}).items()) + list(u.get('hist', {}).items()):
            known.setdefault(k, x)
    miss = [e for e in cl if not e['meta'].get('title') and not known.get(e['id'], {}).get('title')]

    def look(e):
        v = _safe(lambda: yt.video_page(e['id'], esc, None, *hlg(s)), None)
        if v and v.get('title'):
            e['meta'] = {'title': v['title'], 'ch': v.get('ch', ''), 'cid': v.get('cid', '')}
            cache.set_meta(e['id'], e['meta'])
    list(pool.map(bind(look), miss[:12]))
    its = []
    for e in cl:
        m, k = e['meta'], known.get(e['id'], {})
        its.append({'type': 'video', 'id': e['id'], 'title': m.get('title') or k.get('title') or e['id'],
                    'ch': m.get('ch') or k.get('ch', ''), 'cid': m.get('cid') or k.get('cid', ''),
                    'dur': fmt_dur(m['len']) if m.get('len') else k.get('dur', ''),
                    'views': '%s · %s' % (human_size(e['size']), ', '.join(q + 'p' for q in sorted(e['q'], key=int))),
                    'rm': {'a': 'cachedel', 'p': 'v=' + urllib.parse.quote(e['id'])}})
    return its


def p_library(h, s, qs):
    hist = sorted(U()['hist'].values(), key=lambda e: -e.get('ts', 0))[:24]
    yt_secs = []
    if acc():
        yt_secs = [x for x in pool.map(bind(lambda a: yt_section(s, *a)), (
            ('FEhistory', 'history', 24, True), ('VLWL', 'wl', 24, True), ('VLLL', 'likes', 24, True),
            ('FEplaylist_aggregation', 'ytpl', 24, False))) if x]
    lists = [{'key': key, 'n': len(U()['lists'][key]['items']), 'items': cards(list_items(key)[::-1][:24])} for key in ('wl', 'likes')]
    mylists = [{'type': 'playlist', 'id': k, 'title': L['name'], 'count': str(len(L['items'])), 'href': P + 'list/' + k,
                'first': L['items'][0]['id'] if L['items'] else ''}
               for k, L in U()['lists'].items() if k not in ('wl', 'likes')]
    offl = [dict(x, id=k, type='video', rm={'a': 'offline', 'p': urllib.parse.urlencode({'v': k, 'on': 0})})
            for k, x in sorted(U()['offline'].items(), key=lambda kv: -kv[1].get('ts', 0))]
    sv = [dict(x, type='playlist', id=k) for k, x in U()['saved'].items()]
    cl = cache.cached_list()
    its = cached_cards(s, cl) if cl else []
    return page(s, T(s, 'library'), 'library/index.html', 'library', yt_secs=yt_secs, hist=cards([dict(e, type='video') for e in hist]),
                lists=lists, mylists=cards(mylists), offline=cards(offl), saved=cards(sv), cached=cards(its),
                cache_size='%s — %s' % (T(s, 'nvid1' if len(cl) == 1 else 'nvid') % len(cl), human_size(sum(e['size'] for e in cl))) if cl else '')


def activity_rows(s, its):
    """Background jobs for the activity macro (parts/common.html): title, status lines, progress, the stop button."""
    known = U()['offline']
    rows = []
    for e in its:
        m = e.get('meta') or {}
        k = known.get(e['id']) or U()['hist'].get(e['id']) or {}
        r = {'id': e['id'], 'title': m.get('title') or k.get('title') or e['id'], 'jump': None, 'stop': None}
        if e['kind'] == 'mp4':
            lines, pct = [T(s, 'act_mp4') + ' · %d%%' % e['pct']], e['pct']
        elif e['state'] == 'starting':
            lines, pct = [T(s, 'act_prep') + ' · %dp' % e['q']], 0
        else:
            tot = e['total'] or m.get('len') or 0
            pct = int(e['done'] * 100 / tot) if tot else 0
            lines = ['%s · %dp · %s%s' % (T(s, 'act_dl'), e['q'], fmt_dur(e['done']), ' / %s (%d%%)' % (fmt_dur(tot), pct) if tot else '')]
            if 'jump_from' in e:
                lines.append('+ %s: %s → %s' % (T(s, 'act_jump'), fmt_dur(e['jump_from']), fmt_dur(e['jump_t'])))
                if tot:   # the jump download: an orange piece at its place
                    r['jump'] = ('%.1f' % (e['jump_from'] * 100 / tot), '%.1f' % max(0.5, (e['jump_t'] - e['jump_from']) * 100 / tot))
            lines.append(', '.join(x for x in (T(s, 'act_keep') if e['keep'] else '',
                                               T(s, 'act_watch') if e['watching'] else T(s, 'act_bg')) if x))
            r['stop'] = urllib.parse.urlencode({'v': e['id'], 'q': e['q']})
        r.update(lines=lines, pct='%.1f' % pct)
        rows.append(r)
    return rows


def p_list(h, s, qs, key):
    if key == 'hist':
        its = [dict(e, type='video', rm={'a': 'histrm', 'p': 'v=' + e['id']})
               for e in sorted(U()['hist'].values(), key=lambda e: -e.get('ts', 0))[:300]]
        return page(s, T(s, 'history'), 'library/list.html', 'library', key=key, items=cards(its))
    L = U()['lists'].get(key)
    if not L:
        return notfound()
    name = L['name'] or T(s, key)
    its = []
    for x in L['items'][::-1] if key in ('wl', 'likes') else L['items']:
        its.append(dict(x, type='video', list='local:' + key,
                        rm={'a': 'list', 'p': urllib.parse.urlencode({'key': key, 'id': x['id'], 'on': 0})}))
    n = len(its)
    meta = ' · '.join(x for x in (T(s, 'myl1') if key not in ('wl', 'likes') else '',
                                  T(s, 'nvid1' if n == 1 else 'nvid') % n) if x)
    return page(s, name, 'library/list.html', 'library', key=key, name=name, name_json=json.dumps(name), meta=meta,
                own=key not in ('wl', 'likes'), items=cards(its))


def p_settings(h, s, qs, msg=''):
    ref = h.headers.get('Referer', '') if h else ''
    m = re.search(r'(/tube/[^#]*)$', ref)
    back = qs.get('back') or (m.group(1) if m and '/tube/settings' not in m.group(1) else P)
    if not back.startswith(P) or '\n' in back or back.startswith(P + 'settings'):
        back = P
    a = yt.account(*hlg(s))
    sels = [(('lg', 'lang'), (('uk', 'Українська'), ('en', 'English'), ('ru', 'Русский'))),
            (('th', 'theme'), (('dark', T(s, 'dark')), ('light', T(s, 'light')))),
            (('q', 'quality'), [(x, x + 'p') for x in SPEC['q'][1]]),
            (('ap', 'autoplay'), (('1', T(s, 'on')), ('0', T(s, 'off')))),
            (('fs', 'feedshorts'), (('1', T(s, 'on')), ('0', T(s, 'off'))))]
    return page(s, T(s, 'settings'), 'settings/index.html', 'settings', data={'back': back}, back_to=back, sels=sels,
                acc=dict(a, thumb=img(a['thumb']) if a.get('thumb') else '') if a else None, amsg=qs.get('amsg', ''),
                logged_in=yt.logged_in(), has_cookies=os.path.exists(yt.cookies_path()), msg=msg,
                saved_gb='%.1f' % (cache.dir_size(cache.SAVED) / 1e9), cache_gb='%.1f' % (cache.cache_size() / 1e9))
