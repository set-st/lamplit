"""The profile picker ("who is watching") and the activity list."""
import lib, play, web
from texts import T
from ui import P, fmt_dur, db, REQ, avatar_data, page_t, part_title


def p_who(h, s, qs):
    m = qs.get('m') == '1'
    users = []
    for uid in db.idx['order']:
        u = db.idx['users'][uid]
        bd = (u.get('bday') or '-').split('-')
        users.append({'id': uid, 'name': u['name'], 'on': uid == REQ.uid, 'av': avatar_data(uid, 72 if m else 96), 'bm': bd[0], 'bd': bd[-1]})
    return page_t(s, T(s, 'who'), 'profiles/who.html', manage=m, users=users, can_del=len(db.idx['order']) > 1)


def activity_data(s):
    """What runs in the background: the scan, the analysis, previews, transcoding ([{title, href, sub, pct}])."""
    rows = []
    st = lib.STATUS
    if st['phase'] == 'scan':
        rows.append({'title': T(s, 'act_scan'), 'sub': '%s: %d' % (T(s, 'found'), st['found']), 'pct': None})
    if st['probe_left']:
        rows.append({'title': T(s, 'act_probe'), 'sub': '%s: %d' % (T(s, 'left'), st['probe_left']), 'pct': None})
    if st['thumb_left']:
        tot = lib.q1('SELECT count(*) c FROM files')['c'] or 1
        rows.append({'title': T(s, 'act_thumb'), 'sub': '%s: %d' % (T(s, 'left'), st['thumb_left']), 'pct': 100 - 100 * st['thumb_left'] // tot})
    for a in play.activity():
        f = lib.q1('SELECT * FROM files WHERE id=?', (a['id'],))
        rows.append({'title': part_title(s, f) if f else a['id'], 'href': '%swatch/%s' % (P, a['id']),
                     'sub': '%s %dp · %s / %s%s' % (T(s, 'act_tr'), a['q'], fmt_dur(a['done'] * play.SEG), fmt_dur(a['total'] * play.SEG),
                                                    ((' · ' + T(s, 'act_paused')) if a['paused'] else '') +
                                                    ((' · ' + T(s, 'act_closes') % fmt_dur(a['left'])) if a['idle'] >= 30 else '')),
                     'pct': min(100, 100 * a['done'] // max(1, a['total']))})
    return rows


def activity_html(s):
    """The activity list as HTML, for api/activity."""
    return web.macros('profiles/macros.html').activity(activity_data(s))
