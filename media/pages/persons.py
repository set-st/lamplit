"""The people pages: people list, one person, the translation editor of a person's names and roles."""
import re
import lib, meta, people
from texts import T
from ui import P, esc, ICON, page, art_url, cat_url, cat_tabs, msg_line
from pages.catalog import p_catalog


def fmt_date(d):
    """'1956-07-09' -> '09.07.1956'."""
    p = (d or '').split('-')
    return '.'.join(reversed(p)) if len(p) == 3 else (d or '')


def p_person(h, s, pid, qs):
    pr = meta.person(pid)
    if not pr:
        return None
    lead = person_roles(s, pid)
    if qs.get('frag'):
        return p_catalog(h, s, qs, 'person/%d' % pid, {'p': str(pid)}, sdef='year_d', lead=lead)
    its = [x for x in meta.items() if pid in x['pids']]
    roles = sorted({x['pids'][pid] for x in its})
    inf = people.ensure(pr['tmdb'], s['lg']) or {}
    ph = art_url('profile', inf.get('photo'))
    ln = [', '.join(T(s, 'as_dir' if r == 'director' else 'as_cast') for r in roles)] if roles else []
    if inf.get('born'):
        ln.append(fmt_date(inf['born']) + ((' – ' + fmt_date(inf['died'])) if inf.get('died') else ''))
    if inf.get('place'):
        ln.append(esc(inf['place']))
    if pr['tmdb']:
        ln.append('<a href="https://www.themoviedb.org/person/%d" target="_blank" rel="noopener">TMDB</a>' % pr['tmdb'])
    bio, trd, can_tr, tr_err = inf.get('bio') or '', False, False, False
    if bio and inf.get('lang') != s['lg']:      # not in the interface language: a translation on request ("Translate")
        tr = people.bio_tr(pr['tmdb'], s['lg'])
        if tr is None and qs.get('tr') == '1':
            tr = people.translate(pr['tmdb'], s['lg'])
            tr_err = tr is None
        if tr:
            bio, trd = tr, True
        else:
            can_tr = True
    if len(bio) > 600:                 # the beginning, the rest behind "More"
        cut = bio.rfind(' ', 0, 520)
        bio_html = ('<p class="ov">%s<span class="bmore">… <a href="#" onclick="var p=this.parentNode;p.style.display=\'none\';'
                    'p.nextSibling.style.display=\'inline\';return false">%s</a></span><span style="display:none">%s</span></p>') % (
            esc(bio[:cut]).replace('\n', '<br>'), T(s, 'bio_more'), esc(bio[cut:]).replace('\n', '<br>'))
    else:
        bio_html = '<p class="ov">%s</p>' % esc(bio).replace('\n', '<br>') if bio else ''
    if can_tr:
        bio_html += '<p style="margin:2px 0 0">%s<a class="btn" href="%sperson/%d?tr=1">%s</a></p>' % (
            ('<span style="color:#f66;margin-right:8px">%s</span>' % T(s, 'bio_tr_err')) if tr_err else '', P, pid, T(s, 'bio_tr_btn'))
    if trd:                            # a machine translation: say so, the original a tap away
        bio_html += ('<p class="muted" style="font-size:12.5px;margin:0">%s · <a href="#" onclick="var o=this.parentNode.nextSibling;'
                     'o.style.display=o.style.display==\'none\'?\'block\':\'none\';return false">%s</a></p><p class="ov" style="display:none">%s</p>') % (
            T(s, 'bio_tr'), T(s, 'bio_orig'), esc(inf['bio']).replace('\n', '<br>'))
    hero = ('<div class="hero pers"><div class="sh">%s<div class="meta"><h1 style="margin:0 0 4px">%s</h1><div class="ln">%s</div>%s</div></div></div>') % (
        ('<img class="pst" src="%s" alt="">' % ph) if ph else '<span class="pst pini">%s</span>' % esc(initials(pr['name'])),
        esc(pr['name']), ' · '.join(ln), bio_html)
    if s['lg'] != 'en' and (trd or any(r['role'] for r in lib.q("SELECT role FROM credits WHERE pid=? AND role!='' LIMIT 1", (pid,)))):
        end = '</div></div></div>'          # into the description column, after the biography
        hero = hero[:-len(end)] + '<p style="margin:8px 0 0"><a class="btn" href="%sperson/%d/tr">&#9998; %s</a></p>' % (P, pid, T(s, 'tr_edit')) + end
    head = str(cat_tabs(s, 'people')) + '<div class="crumbs"><a href="%speople">%s</a> /</div>%s<div class="pad">%s</div>' % (P, T(s, 'people'), msg_line(qs), hero)
    body = p_catalog(h, s, qs, 'person/%d' % pid, {'p': str(pid)}, head, sdef='year_d', lead=lead)   # a filmography: the newest first
    return page(s, pr['name'], body, 'catalog')


def person_roles(s, pid):
    """A function: catalogue entry -> what this person is in it ("director", "as Severus Snape", both)."""
    cr = {}
    for r in lib.q('SELECT fid, job, role FROM credits WHERE pid=?', (pid,)):
        cr.setdefault(r['fid'], []).append((r['job'], r['role'] or ''))
    # character names in the interface language: translated once (all of this person's at a time) and kept
    tr = people.roles_in([x for v in cr.values() for _, role in v for x in re.split(r'\s*/\s*|,\s+', role)], s['lg'])

    def lead(it):
        fids = meta.entry_fids(it['fids'][0]) if it['kind'] == 'movie' else it['fids']
        jobs, roles = set(), []
        for f in fids:
            for job, role in cr.get(f, []):
                jobs.add(job)
                for x in re.split(r'\s*/\s*|,\s+', role):     # an episode's roles: "Rick / Morty", repeated per episode
                    x = tr.get(x, x)
                    if x and x not in roles:
                        roles.append(x)
        out = []
        if 'director' in jobs:
            out.append(T(s, 'creator' if it['kind'] == 'tv' else 'as_dir'))
        if roles:
            out.append(T(s, 'as_role') % ', '.join(roles[:3]) + (' …' if len(roles) > 3 else ''))
        elif 'cast' in jobs:
            out.append(T(s, 'as_cast'))
        return ' · '.join(out)
    return lead


def role_names(pid):
    """This person's character names as TMDB has them (each once)."""
    out = []
    for r in lib.q("SELECT role FROM credits WHERE pid=? AND role!=''", (pid,)):
        for x in re.split(r'\s*/\s*|,\s+', r['role']):
            if x and x not in out:
                out.append(x)
    return sorted(out, key=lib.natkey)


def p_person_tr(h, s, pid, qs):
    """Correct the translations shown on a person's page: their character names and the biography."""
    pr = meta.person(pid)
    if not pr or s['lg'] == 'en':
        return None
    names = role_names(pid)
    tr = people.roles_in(names, s['lg'])
    inf = people.info(pr['tmdb']) or {}
    rows = ''.join(('<div class="trr"><span class="muted">%s</span><input type="hidden" name="src%d" value="%s">'
                    '<input type="text" name="tr%d" value="%s"></div>') % (esc(n), k, esc(n), k, esc(tr.get(n, n))) for k, n in enumerate(names))
    bio = ''
    if inf.get('bio') and inf.get('lang') != s['lg']:
        bio = ('<label>%s</label><textarea name="bio" rows="12">%s</textarea><p class="muted" style="font-size:12.5px">%s</p>'
               '<details><summary class="muted">%s</summary><p class="muted" style="white-space:pre-wrap">%s</p></details>') % (
            T(s, 'tr_bio'), esc(people.bio_tr(pr['tmdb'], s['lg']) or ''), T(s, 'tr_bio_help'), T(s, 'bio_orig'), esc(inf['bio']))
    body = str(cat_tabs(s, 'people')) + ('<div class="crumbs"><a href="%speople">%s</a> / <a href="%sperson/%d">%s</a> / <b>%s</b></div>'
                                    '<form class="ed" method="post" action="%sapi/person_tr"><input type="hidden" name="pid" value="%d">'
                                    '%s%s%s<p style="margin-top:14px"><button class="btn red">%s</button> <a class="btn" href="%sperson/%d">%s</a></p></form>') % (
        P, T(s, 'people'), P, pid, esc(pr['name']), T(s, 'tr_edit'), P, pid,
        ('<label>%s</label><p class="muted" style="font-size:12.5px;margin:0 0 6px">%s</p>%s' % (T(s, 'tr_roles'), T(s, 'tr_roles_help'), rows)) if names else '',
        bio, '', T(s, 'save'), P, pid, T(s, 'cancel'))
    return page(s, T(s, 'tr_edit'), body, 'catalog')


def initials(name):
    w = [x for x in name.split() if x[:1].isalpha()]
    return ''.join(x[0] for x in (w[:1] + w[-1:] if len(w) > 1 else w)).upper() or '?'


PPL_PAGE = 24


def person_card(s, pid, name, n, roles, inf):
    url = '%sperson/%d' % (P, pid)
    ph = art_url('profile', (inf or {}).get('photo'))
    img = ('<img src="%s" alt="" loading="lazy">' % ph) if ph else '<span class="pini">%s</span>' % esc(initials(name))
    sub = T(s, 'coll_n') % n + ((' · ' + T(s, 'as_dir')) if 'director' in roles else '')
    return '<div class="card pc"><a class="th" href="%s">%s</a><a class="t" href="%s">%s</a><small>%s</small></div>' % (
        url, img, url, esc(name), sub)


def p_people(h, s, qs):
    """Everyone in the credits of the catalogue: photo cards, filtered by name and role, sorted by count or name,
    loaded a page at a time ("Show more")."""
    its = meta.items()
    cnt, role = {}, {}
    for x in its:
        for pid, job in x['pids'].items():
            cnt[pid] = cnt.get(pid, 0) + 1
            role.setdefault(pid, set()).add(job)
    rows = {r['id']: r for r in lib.q('SELECT id, name, tmdb FROM people')}
    qq = (qs.get('q') or '').strip().casefold()
    r = qs.get('r') or ''
    srt = qs.get('s') or 'count'
    ppl = [pid for pid in cnt if pid in rows and (not qq or all(w in rows[pid]['name'].casefold() for w in qq.split()))
           and (not r or ('director' if r == 'dir' else 'cast') in role[pid])]
    ppl.sort(key=(lambda p: lib.natkey(rows[p]['name'])) if srt == 'name' else (lambda p: (-cnt[p], lib.natkey(rows[p]['name']))))
    o = int(qs['o']) if (qs.get('o') or '').isdigit() else 0
    part = ppl[o:o + PPL_PAGE]
    inf = people.infos()
    cards = ''.join(person_card(s, p, rows[p]['name'], cnt[p], role[p], inf.get(rows[p]['tmdb'])) for p in part)
    keep = {k: v for k, v in (('q', qs.get('q') or ''), ('r', r), ('s', srt if srt != 'count' else '')) if v}
    more = ('<div class="morew"><a href="#" class="btn more" data-u="%s">%s</a></div>' % (
        esc(cat_url('people', frag=1, o=o + PPL_PAGE, **keep)), T(s, 'more'))) if o + PPL_PAGE < len(ppl) else ''
    if qs.get('frag'):
        return cards + more
    people.fill_start(s['lg'])
    sel = lambda name, opts, cur: '<select class="btn" name="%s" onchange="this.form.submit()">%s</select>' % (name, ''.join(
        '<option value="%s"%s>%s</option>' % (v, ' selected' if v == cur else '', esc(l)) for v, l in opts))
    body = str(cat_tabs(s, 'people')) + ('<form class="flt psrch" method="get" action="%speople"><input type="search" name="q" value="%s" placeholder="%s" autocomplete="off">'
                                    '<span>%s%s<button class="btn">%s</button></span></form>') % (
        P, esc(qs.get('q') or ''), T(s, 'ppl_find'), sel('r', (('', T(s, 'r_any')), ('cast', T(s, 'r_cast')), ('dir', T(s, 'r_dir'))), r),
        sel('s', (('count', T(s, 's_count')), ('name', T(s, 's_name'))), srt), ICON['search'])
    fl = people.FILL
    body += '<p class="pad muted" style="margin:4px 0">%s%s</p>' % (
        T(s, 'c_found') % len(ppl), (' · ' + T(s, 'ppl_fill') % (fl['done'], fl['total'])) if fl['running'] else '')
    body += ('<div class="grid">%s%s</div>' % (cards, more)) if cards else '<p class="pad muted">%s</p>' % T(s, 'nores')
    return page(s, T(s, 'people'), body, 'catalog')
