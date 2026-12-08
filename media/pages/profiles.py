"""The profile picker ("who is watching") and the activity list."""
import lib, play
from texts import T
from ui import P, esc, fmt_dur, db, REQ, avatar, page, part_title


def bday_sel(name, cur, n):
    return '<select class="btn" name="%s"><option value="">—</option>%s</select>' % (name, ''.join(
        '<option value="%02d"%s>%02d</option>' % (k, ' selected' if cur == '%02d' % k else '', k) for k in range(1, n)))


def p_who(h, s, qs):
    m = qs.get('m') == '1'
    cards = ''
    for uid in db.idx['order']:
        u = db.idx['users'][uid]
        if m:
            cards += ('<div class="pf" style="display:inline-block;vertical-align:top;width:200px;margin:12px">%s<form method="post" action="%sapi/profile">'
                      '<input type="hidden" name="a" value="ren"><input type="hidden" name="u" value="%s"><p><input type="text" name="name" value="%s" style="width:160px"></p>'
                      '<p class="muted" style="margin:4px 0;font-size:13px">%s</p><p>%s %s</p>'
                      '<button class="btn">%s</button>%s</form></div>') % (
                avatar(uid, 72), P, uid, esc(u['name']), T(s, 'bday_l'), bday_sel('bd', (u.get('bday') or '-').split('-')[-1], 32),
                bday_sel('bm', (u.get('bday') or '-').split('-')[0], 13), T(s, 'save'),
                ('<button class="btn" name="a" value="del" onclick="return confirm(\'%s?\')">%s</button>' % (T(s, 'delete'), T(s, 'delete')))
                if len(db.idx['order']) > 1 else '')
        else:
            cards += '<a class="pf%s" href="%sapi/use?u=%s">%s<b>%s</b></a>' % (' on' if uid == REQ.uid else '', P, uid, avatar(uid, 96), esc(u['name']))
    if m:
        cards += ('<div style="margin-top:20px"><form method="post" action="%sapi/profile"><input type="hidden" name="a" value="add">'
                  '<input type="text" name="name" placeholder="%s"> <button class="btn red">+ %s</button></form>'
                  '<p><a class="btn" href="%swho">%s</a></p></div>') % (P, T(s, 'name'), T(s, 'add'), P, T(s, 'done'))
    else:
        cards += '<p style="margin-top:24px"><a class="btn" href="%swho?m=1">%s</a></p>' % (P, T(s, 'manage'))
    return page(s, T(s, 'who'), '<div class="whos"><h2>%s</h2>%s</div>' % (T(s, 'who'), cards))


def activity_html(s):
    rows = []
    st = lib.STATUS
    if st['phase'] == 'scan':
        rows.append('<div class="ar"><b>%s</b><small>%s: %d</small></div>' % (T(s, 'act_scan'), T(s, 'found'), st['found']))
    if st['probe_left']:
        rows.append('<div class="ar"><b>%s</b><small>%s: %d</small></div>' % (T(s, 'act_probe'), T(s, 'left'), st['probe_left']))
    if st['thumb_left']:
        tot = lib.q1('SELECT count(*) c FROM files')['c'] or 1
        rows.append('<div class="ar"><b>%s</b><small>%s: %d</small><span class="pb"><i style="width:%d%%"></i></span></div>' % (
            T(s, 'act_thumb'), T(s, 'left'), st['thumb_left'], 100 - 100 * st['thumb_left'] // tot))
    for a in play.activity():
        f = lib.q1('SELECT * FROM files WHERE id=?', (a['id'],))
        name = part_title(s, f) if f else a['id']
        rows.append('<div class="ar"><a href="%swatch/%s"><b>%s</b></a><small>%s %dp · %s / %s%s</small><span class="pb"><i style="width:%d%%"></i></span></div>' % (
            P, a['id'], esc(name), T(s, 'act_tr'), a['q'], fmt_dur(a['done'] * play.SEG), fmt_dur(a['total'] * play.SEG),
            ((' · ' + T(s, 'act_paused')) if a['paused'] else '') +
            ((' · ' + T(s, 'act_closes') % fmt_dur(a['left'])) if a['idle'] >= 30 else ''), min(100, 100 * a['done'] // max(1, a['total']))))
    return '<a href="#" class="x">&times;</a><h4>%s</h4>%s' % (T(s, 'act'), ''.join(rows) or '<p class="muted">%s</p>' % T(s, 'act_none'))
