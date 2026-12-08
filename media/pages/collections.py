"""The collections pages: list, finder (themes, suggestions), one collection and its form."""
import urllib.parse
import colls, lib, meta
from texts import T
from ui import P, esc, ICON, page, thumb_img, poster_stack, grid, art_url, item_card, cat_filter, cat_tabs, msg_line


# ---------------------------------------------------------------- collections
def coll_items(c, by_key):
    its = [by_key[k] for k in colls.keys(c['id']) if k in by_key]
    if c['kind'] == 'franchise':
        return sorted(its, key=lambda x: (x['year'] or 9999, lib.natkey(x['title'])))
    return sorted(its, key=lambda x: lib.natkey(x['title']))


def coll_card(s, c, its, gone=0):
    """A collection like a folder: frames of its first four entries, their posters fanned over them (in its order)."""
    first = [x['fids'][0] for x in its]
    fs = {r['id']: r for r in lib.q('SELECT id, thumb, thumb_t FROM files WHERE id IN (%s)' % ','.join('?' * len(first)), first)} if first else {}
    imgs = [fs[i] for i in first if i in fs]
    inner = ('<span class="col">%s</span>' % ''.join(thumb_img(f) for f in imgs[:4])) if len(imgs) >= 4 else (str(thumb_img(imgs[0])) if imgs else '')
    st = str(poster_stack([{'id': i, 'mtime': -k} for k, i in enumerate(first)]))
    inner = st if st.startswith('<span class="strip">') else inner + st
    url = '%scoll/%d' % (P, c['id'])
    return ('<div class="card"><a class="th" href="%s">%s<span class="fic">%s</span></a><a class="t" href="%s">%s</a>'
            '<small>%s · %s%s</small></div>') % (url, inner, ICON['catalog'], url, esc(c['name']), T(s, 'k_' + c['kind']), T(s, 'coll_n') % len(its),
                                                 (' · <span class="gonen">&#9888; %s</span>' % (T(s, 'coll_gone_n') % gone)) if gone else '')


def coll_cards(s, kind=None, nonempty=False):
    by = {x['key']: x for x in meta.items()}
    out = []
    for c in sorted(colls.all_(), key=lambda c: lib.natkey(c['name'])):
        if kind and c['kind'] != kind:
            continue
        its = coll_items(c, by)
        if its or not nonempty:
            out.append(coll_card(s, c, its, 0 if nonempty else len(colls.missing(c['id'], by))))
    return out


def kind_sel(s, cur='theme'):
    return '<select class="btn" name="kind">%s</select>' % ''.join(
        '<option value="%s"%s>%s</option>' % (k, ' selected' if k == cur else '', T(s, 'k_' + k)) for k in colls.KINDS)


def p_colls(h, s, qs):
    body = str(cat_tabs(s, 'colls')) + str(msg_line(qs))
    body += ('<form class="flt" method="post" action="%sapi/coll"><input type="hidden" name="a" value="new">'
             '<input type="text" name="name" placeholder="%s" maxlength="80"> %s<button class="btn">%s</button></form>') % (
        P, T(s, 'coll_new'), kind_sel(s, 'franchise'), T(s, 'coll_create'))
    body += '<div class="tools pad" style="margin:0"><a class="btn" href="%scolls/find">%s</a></div>' % (P, T(s, 'find_btn'))
    any_ = False
    for k in colls.KINDS:
        cards = coll_cards(s, k)
        if cards:
            any_ = True
            body += '<h2>%s</h2>%s' % (T(s, 'colls_' + k), grid(s, cards))
    if not any_:
        body += '<p class="pad muted">%s</p>' % T(s, 'coll_none')
    return page(s, T(s, 'colls'), body, 'catalog')


def p_colls_find(h, s, qs):
    """Franchises and themes found on TMDB among the described movies, and the import of a TMDB list."""
    body = str(cat_tabs(s, 'colls')) + '<div class="crumbs"><a href="%scolls">%s</a> / <b>%s</b></div>' % (P, T(s, 'colls'), T(s, 'find_h')) + str(msg_line(qs))
    if not meta.key():
        body += '<p class="tbox muted pad">%s <a href="%ssettings">%s</a></p>' % (T(s, 'tmdb_nokey'), P, T(s, 'settings'))
    else:
        body += suggest_block(s) + theme_block(s, qs)
    return page(s, T(s, 'find_h'), body, 'catalog')


def theme_block(s, qs):
    """Themes from TMDB keywords (suggested, or found by a word) and the import of a TMDB list."""
    def poster_row(its):
        return '<div class="sgp">%s</div><small class="muted">%s</small>' % (''.join(
            '<img src="%s" alt="" loading="lazy" title="%s">' % (art_url('poster', (meta.get(it['fids'][0]) or {}).get('poster')) or '%sth/%s.jpg' % (P, it['fids'][0]), esc(it['title']))
            for it in its[:12]), esc(', '.join(it['title'] for it in its[:30]) + (' …' if len(its) > 30 else '')))

    def row(x):
        names = {c['id']: c['name'] for c in colls.all_()}
        sub = (T(s, 'sg_more') % (names.get(x['cid'], ''), len(x['miss']))) if x['cid'] else T(s, 'kw_n') % len(x['items'])
        return ('<div class="sg"><b>%s</b> <span class="muted">· %s</span>%s<div>'
                '<form method="post" action="%sapi/coll" style="display:inline"><input type="hidden" name="a" value="kw_ok"><input type="hidden" name="t" value="%d">'
                '%s<button class="btn red">%s</button></form> '
                '<form method="post" action="%sapi/coll" style="display:inline"><input type="hidden" name="a" value="kw_no"><input type="hidden" name="t" value="%d">'
                '<button class="btn">%s</button></form></div></div>') % (
            esc(x['name']), esc(sub), poster_row(x['miss']), P, x['kw'],
            '' if x['cid'] else '<input type="text" name="name" value="%s" maxlength="80" style="width:200px;margin-right:4px"> ' % esc(x['name'][:1].upper() + x['name'][1:]),
            T(s, 'sg_add') if x['cid'] else T(s, 'sg_ok'), P, x['kw'], T(s, 'sg_no'))

    out = '<div id="themes"><h2>%s</h2><p class="pad muted" style="margin:0;font-size:13px">%s</p>' % (T(s, 'kw_h'), T(s, 'kw_help'))
    kq = (qs.get('kq') or '').strip()
    out += ('<form class="flt" method="get" action="%scolls/find#themes"><input type="text" name="kq" value="%s" placeholder="%s" style="width:320px"> '
            '<button class="btn">%s</button></form>') % (P, esc(kq), T(s, 'kw_find'), ICON['search'])
    if not lib.q1('SELECT 1 FROM tmdb_kw LIMIT 1'):
        out += '<p class="pad muted">%s</p>' % T(s, 'kw_scan_first')
    elif kq:
        res = colls.kw_find(kq)
        out += ('<div class="clist">%s</div>' % ''.join(row(x) for x in res[:40] if x['miss'])) if any(x['miss'] for x in res) else '<p class="pad muted">%s</p>' % T(s, 'nores')
    else:
        sg = colls.kw_suggestions()
        lim = len(sg) if qs.get('kall') == '1' else 20
        out += ('<div class="clist">%s</div>' % ''.join(row(x) for x in sg[:lim])) if sg else '<p class="pad muted">%s</p>' % T(s, 'kw_none')
        nd = lib.q1('SELECT count(*) c FROM kw_dismiss')['c']
        out += '<div class="tools pad ctl">%s%s</div>' % (
            ('<a class="btn" href="%scolls/find?kall=1#themes">%s</a>' % (P, T(s, 'kw_all') % len(sg))) if len(sg) > lim else '',
            ('<form method="post" action="%sapi/coll"><input type="hidden" name="a" value="kw_back"><button class="btn">%s</button></form>' % (P, T(s, 'kw_back') % nd)) if nd else '')
    out += ('<h2 id="tlist">%s</h2><p class="pad muted" style="margin:0;font-size:13px">%s</p>'
            '<form class="flt" method="post" action="%sapi/coll"><input type="hidden" name="a" value="list">'
            '<input type="text" name="ref" placeholder="https://www.themoviedb.org/list/…" style="width:320px"> <button class="btn">%s</button></form>') % (
        T(s, 'tl_h'), T(s, 'tl_help'), P, T(s, 'tl_go'))
    return out + '</div>'


def suggest_block(s):
    """Franchises found on TMDB among the described movies, each waiting to be created (or completed) or dismissed."""
    def btn(a, label, tid=0, cls='btn', extra=''):
        return ('<form method="post" action="%sapi/coll" style="display:inline"><input type="hidden" name="a" value="%s">'
                '<input type="hidden" name="t" value="%d">%s<button class="%s">%s</button></form> ') % (P, a, tid, extra, cls, label)
    sc = colls.SCAN
    out = '<div id="sugg"><h2>%s</h2><p class="pad muted" style="margin:0;font-size:13px">%s</p>' % (T(s, 'sg_h'), T(s, 'sg_help'))
    if sc['running']:
        out += ('<p class="pad" style="color:#3ea6ff">%s</p><script>setTimeout(function(){location.reload()},2500)</script>'
                % (T(s, 'sg_run') % (sc['done'], sc['total'])))
        return out + '</div>'
    nd = lib.q1('SELECT count(*) c FROM coll_dismiss')['c']
    nc = lib.q1('SELECT count(*) c FROM tmdb_bc')['c']
    out += '<div class="tools pad ctl" style="margin:0">%s%s%s%s</div>' % (
        btn('scan', T(s, 'sg_scan'), cls='btn red'), btn('scan', T(s, 'sg_again'), extra='<input type="hidden" name="again" value="1">') if nc else '',
        btn('sg_back', T(s, 'sg_back') % nd) if nd else '', ('<span class="muted" style="font-size:13px">%s</span>' % (T(s, 'sg_checked') % nc)) if nc else '')
    if sc['err']:
        out += '<p class="pad" style="color:#f66">%s</p>' % esc(sc['err'])
    if not nc:
        return out + '</div>'
    sg = colls.suggestions()
    if not sg:
        return out + '<p class="pad muted">%s</p></div>' % T(s, 'sg_none')
    names = {c['id']: c['name'] for c in colls.all_()}
    out += '<div class="clist">'
    for x in sg:
        posters = ''.join('<img src="%s" alt="" loading="lazy" title="%s">' % (art_url('poster', (meta.get(it['fids'][0]) or {}).get('poster')) or '%sth/%s.jpg' % (P, it['fids'][0]), esc(it['title']))
                          for it in x['items'][:10])
        sub = T(s, 'sg_more') % (names.get(x['cid'], ''), len(x['keys'])) if x['cid'] else T(s, 'sg_new') % x['n']
        out += ('<div class="sg"><b>%s</b> <span class="muted">· %s</span><div class="sgp">%s</div><small class="muted">%s</small><div>%s%s</div></div>') % (
            esc(x['name']), esc(sub), posters, esc(', '.join('%s%s' % (it['title'], (' (%d)' % it['year']) if it['year'] else '') for it in x['items'])),
            btn('sg_ok', T(s, 'sg_add') if x['cid'] else T(s, 'sg_ok'), x['tid'], 'btn red'), btn('sg_no', T(s, 'sg_no'), x['tid']))
    out += '</div>'
    if len(sg) > 1:
        out += '<div class="tools pad">%s</div>' % btn('sg_all', T(s, 'sg_all') % len(sg))
    return out + '</div>'


def coll_row(s, it, btn):
    """An entry in the collection editor: poster (or frame), title, year, a button."""
    f0 = it['fids'][0]
    m = meta.get(f0) or {}
    u = art_url('poster', m.get('poster')) or '%sth/%s.jpg' % (P, f0)
    sub = ' · '.join(x for x in (str(it['year']) if it['year'] else '', T(s, 'series') if it['kind'] == 'tv' else '', ', '.join(it['genres'][:2])) if x)
    return '<div class="cr"><img src="%s" alt="" loading="lazy"><span>%s<small>%s</small></span>%s</div>' % (u, esc(it['title']), esc(sub), btn)


def gone_row(s, key, btn):
    """A collection member whose files are gone, in red: what is still known of it (its description stays for a while,
    see tails), else the bare key; a button to remove it."""
    m = None
    if key.startswith('mv:'):
        m = meta.get(key[3:])
    else:
        m = next((x for f, x in list(meta.CACHE.items()) if x['kind'] == 'tv' and meta.key_of(f, x) == key), None)
    if m:
        t = (m['show'] if m['kind'] == 'tv' else '') or m['title'] or key
        t += (' (%s)' % m['year']) if m.get('year') else ''
        u = art_url('poster', m.get('poster'))
    else:
        t, u = key, ''
    img = '<img src="%s" alt="" loading="lazy">' % u if u else '<i class="ph"></i>'
    return '<div class="cr gone">%s<span>%s<small>&#9888; %s</small></span>%s</div>' % (img, esc(t), T(s, 'coll_gone_s'), btn)


def p_coll(h, s, cid, qs):
    c = colls.get(cid)
    if not c:
        return None
    by = {x['key']: x for x in meta.items()}
    its = coll_items(c, by)
    here = '%scoll/%d' % (P, cid)
    edit = qs.get('e') == '1'
    head = str(cat_tabs(s, 'colls')) + '<div class="crumbs"><a href="%scolls">%s</a> / <b>%s</b><span class="muted">%s · %s</span></div>' % (
        P, T(s, 'colls'), esc(c['name']), T(s, 'k_' + c['kind']), T(s, 'coll_n') % len(its))
    body = head + str(msg_line(qs))
    gone = colls.missing(cid, by)
    q = (qs.get('q') or '').strip()
    kq = (qs.get('kq') or '').strip()
    back = (here + '?e=1' + ('&q=' + urllib.parse.quote(q) if q else '') + ('&kq=' + urllib.parse.quote(kq) if kq else '')) if edit else here
    def form(a, label, key='', extra='', cls='btn'):
        return ('<form method="post" action="%sapi/coll"%s><input type="hidden" name="a" value="%s"><input type="hidden" name="c" value="%d">'
                '<input type="hidden" name="k" value="%s"><input type="hidden" name="back" value="%s"><button class="%s">%s</button></form>') % (
            P, extra, a, cid, esc(key), esc(back), cls, label)
    gone_html = ('<h2 class="gone">&#9888; %s · %d</h2><div class="clist">%s</div>' % (
        T(s, 'coll_gone'), len(gone), ''.join(gone_row(s, k, form('rm', T(s, 'coll_rm'), k)) for k in gone))) if gone else ''
    if not edit:
        body += '<div class="tools pad"><a class="btn" href="%s?e=1">&#9998; %s</a></div>' % (here, T(s, 'coll_edit'))
        fids = [x['fids'][0] for x in its]
        files = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(fids)), fids)} if fids else {}
        lib.want_thumbs([i for i, f in files.items() if f['thumb'] == 0])
        body += ('<div class="grid">%s</div>' % ''.join(item_card(s, x, files) for x in its)) if its else \
            ('' if gone else '<p class="pad muted">%s</p>' % T(s, 'coll_empty'))
        return page(s, c['name'], body + gone_html, 'catalog')
    body += ('<form class="flt" method="post" action="%sapi/coll"><input type="hidden" name="a" value="upd"><input type="hidden" name="c" value="%d">'
             '<input type="hidden" name="back" value="%s"><input type="text" name="name" value="%s" maxlength="80"> %s<button class="btn">%s</button></form>') % (
        P, cid, esc(back), esc(c['name']), kind_sel(s, c['kind']), T(s, 'save'))
    body += '<div class="tools pad ctl"><a class="btn red" href="%s">%s</a>%s%s</div>' % (
        here, T(s, 'done'), form('tmdb', T(s, 'coll_tmdb')) if c['kind'] == 'franchise' and meta.key() else '',
        form('del', T(s, 'delete'), extra=' onsubmit="return confirm(\'%s\')"' % T(s, 'coll_del_q').replace("'", "\\'")))
    # adding: catalogue entries matching the query
    body += ('<form class="flt" method="get" action="%s"><input type="hidden" name="e" value="1">'
             '<input type="text" name="q" value="%s" placeholder="%s" style="width:320px"> <button class="btn">%s</button></form>') % (
        here, esc(q), T(s, 'coll_find'), ICON['search'])
    if q:
        have = set(colls.keys(cid))
        res, _ = cat_filter(s, {'q': q}, [x for x in by.values() if x['key'] not in have])
        body += ('<div class="clist">%s</div>' % ''.join(coll_row(s, x, form('add', '+ ' + T(s, 'add'), x['key'])) for x in res[:40])) if res \
            else '<p class="pad muted">%s</p>' % T(s, 'nores')
    # adding by a TMDB keyword: the library entries tagged with it (keywords come from "Find franchises and themes")
    if lib.q1('SELECT 1 FROM tmdb_kw LIMIT 1'):
        body += ('<form class="flt" method="get" action="%s"><input type="hidden" name="e" value="1">'
                 '<input type="text" name="kq" value="%s" placeholder="%s" style="width:320px"> <button class="btn">%s</button></form>') % (
            here, esc(kq), T(s, 'kw_find'), ICON['search'])
        if kq:
            have = set(colls.keys(cid))
            out = ''
            for e in colls.kw_find(kq)[:12]:
                miss = [x for x in e['items'] if x['key'] not in have]
                if not miss:
                    continue
                out += ('<div class="kwh"><b>%s</b> <span class="muted">· %s</span> %s</div><div class="clist">%s</div>') % (
                    esc(e['name']), T(s, 'kw_n') % len(e['items']),
                    form('kw_add', '+ ' + T(s, 'kw_add_all') % len(miss), str(e['kw'])) if len(miss) > 1 else '',
                    ''.join(coll_row(s, x, form('add', '+ ' + T(s, 'add'), x['key'])) for x in miss))
            body += out or '<p class="pad muted">%s</p>' % T(s, 'nores')
    body += '<h2>%s</h2>' % T(s, 'coll_in_it')
    body += ('<div class="clist">%s</div>' % ''.join(coll_row(s, x, form('rm', T(s, 'coll_rm'), x['key'])) for x in its)) if its \
        else ('' if gone else '<p class="pad muted">%s</p>' % T(s, 'empty'))
    return page(s, c['name'], body + gone_html, 'catalog')


def coll_form(s, f):
    """On the watch page: put this movie or series into a collection (an existing one or a new one)."""
    m = meta.get(f['id'])
    if not m:
        return ''
    key = meta.key_of(f['id'], m)
    mine = {c['id'] for c in colls.of_key(key)}
    opts = ''.join('<option value="%d">%s</option>' % (c['id'], esc(c['name']))
                   for c in sorted(colls.all_(), key=lambda c: lib.natkey(c['name'])) if c['id'] not in mine)
    tm = ('<button class="btn" name="tm" value="1">%s</button>' % T(s, 'coll_tmdb_mv')) if m['kind'] == 'movie' and m['tmdb'] and meta.key() else ''
    return ('<form id="cfrm" class="flt" method="post" action="%sapi/coll" style="display:none;padding-left:0">'
            '<input type="hidden" name="a" value="add"><input type="hidden" name="k" value="%s"><input type="hidden" name="back" value="%swatch/%s">'
            '<select class="btn" name="c">%s<option value="">%s</option></select> <input type="text" name="name" placeholder="%s" maxlength="80"> %s'
            '<button class="btn">%s</button>%s</form>') % (
        P, esc(key), P, f['id'], opts, T(s, 'coll_pick_new'), T(s, 'coll_new_short'), kind_sel(s, 'franchise'), T(s, 'add'), tm)
