"""The people pages: people list, one person, the translation editor of a person's names and roles."""
import re
import lib, meta, people, web
from texts import T
from ui import page_t, page_size, art_url, cat_url
from pages.catalog import cat_data, cat_frag


def fmt_date(d):
    """'1956-07-09' -> '09.07.1956'."""
    p = (d or '').split('-')
    return '.'.join(reversed(p)) if len(p) == 3 else (d or '')


def p_person(h, s, pid, qs):
    pr = meta.person(pid)
    if not pr:
        return None
    lead = person_roles(s, pid)
    c = cat_data(s, qs, 'person/%d' % pid, {'p': str(pid)}, sdef='year_d', lead=lead)    # a filmography: the newest first
    if qs.get('frag'):
        return cat_frag(c)
    return page_t(s, pr['name'], 'persons/person.html', 'catalog', msg=qs.get('msg'), hero=hero_data(s, pid, pr, qs), **c)


def hero_data(s, pid, pr, qs):
    """The top of a person's page (persons/macros.html hero): photo, what they did, dates, place, the biography."""
    its = [x for x in meta.items() if pid in x['pids']]
    roles = sorted({x['pids'][pid] for x in its})
    inf = people.ensure(pr['tmdb'], s['lg']) or {}
    ln = [', '.join(T(s, 'as_dir' if r == 'director' else 'as_cast') for r in roles)] if roles else []
    if inf.get('born'):
        ln.append(fmt_date(inf['born']) + ((' – ' + fmt_date(inf['died'])) if inf.get('died') else ''))
    if inf.get('place'):
        ln.append(inf['place'])
    bio = {'pid': pid, 'text': inf.get('bio') or '', 'rest': '', 'orig': '', 'can_tr': False, 'err': False}
    if bio['text'] and inf.get('lang') != s['lg']:      # not in the interface language: a translation on request ("Translate")
        tr = people.bio_tr(pr['tmdb'], s['lg'])
        if tr is None and qs.get('tr') == '1':
            tr = people.translate(pr['tmdb'], s['lg'])
            bio['err'] = tr is None
        if tr:                         # a machine translation: say so, the original a tap away
            bio.update(text=tr, orig=inf['bio'])
        else:
            bio['can_tr'] = True
    if len(bio['text']) > 600:         # the beginning, the rest behind "More"
        cut = bio['text'].rfind(' ', 0, 520)
        bio.update(text=bio['text'][:cut], rest=bio['text'][cut:])
    return {'id': pid, 'name': pr['name'], 'photo': art_url('profile', inf.get('photo')), 'ini': initials(pr['name']), 'ln': ln,
            'tmdb': pr['tmdb'], 'bio': bio,
            'tr_edit': s['lg'] != 'en' and (bool(bio['orig']) or any(r['role'] for r in lib.q("SELECT role FROM credits WHERE pid=? AND role!='' LIMIT 1", (pid,))))}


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
    bio = {'tr': people.bio_tr(pr['tmdb'], s['lg']) or '', 'orig': inf['bio']} if inf.get('bio') and inf.get('lang') != s['lg'] else None
    return page_t(s, T(s, 'tr_edit'), 'persons/tr.html', 'catalog', pid=pid, name=pr['name'], roles=[(n, tr.get(n, n)) for n in names], bio=bio)


def initials(name):
    w = [x for x in name.split() if x[:1].isalpha()]
    return ''.join(x[0] for x in (w[:1] + w[-1:] if len(w) > 1 else w)).upper() or '?'


PPL_PAGE = 24


def person_card_data(s, pid, name, n, roles, inf):
    """A person among the people (persons/macros.html person_card)."""
    return {'id': pid, 'name': name, 'photo': art_url('profile', (inf or {}).get('photo')), 'ini': initials(name),
            'sub': T(s, 'coll_n') % n + ((' · ' + T(s, 'as_dir')) if 'director' in roles else '')}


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
    inf = people.infos()
    part = [person_card_data(s, p, rows[p]['name'], cnt[p], role[p], inf.get(rows[p]['tmdb'])) for p in ppl[o:o + page_size(PPL_PAGE)]]
    keep = {k: v for k, v in (('q', qs.get('q') or ''), ('r', r), ('s', srt if srt != 'count' else '')) if v}
    n = page_size(PPL_PAGE)
    more_url = cat_url('people', frag=1, o=o + n, **keep) if o + n < len(ppl) else ''
    if qs.get('frag'):
        return web.macros('persons/macros.html').cards_more(part, more_url)
    people.fill_start(s['lg'])
    return page_t(s, T(s, 'people'), 'persons/index.html', 'catalog', q=qs.get('q') or '', r=r, srt=srt, found=len(ppl), fill=people.FILL,
                  ppl=part, more_url=more_url)
