"""The Files pages: the folder view start, folders, new files and the transcoding block."""
import json, os, urllib.parse
import lib, play
from texts import T
from ui import P, esc, fmt_dur, human_size, POS, page, file_card, dir_card, grid, scanning_note, crumbs


def collage_ids(dirs):
    """Files shown in the folder collages, so their previews are made first."""
    ids = [i for d in dirs for i in json.loads(d['thumbs'] or '[]')]
    if not ids:
        return []
    return [r['id'] for r in lib.q('SELECT id FROM files WHERE thumb=0 AND id IN (%s)' % ','.join('?' * len(ids)), ids)]


def p_files(h, s, qs):
    """Browsing by hand: the source folders, what is being transcoded, the newest files."""
    body = scanning_note(s)
    roots = sorted(lib.q("SELECT * FROM dirs WHERE parent=''"), key=lambda d: lib.natkey(d['name']))
    body += '<h2>%s</h2>%s' % (T(s, 'folders'), grid(s, [dir_card(s, d) for d in roots]))
    ids, trs = trs_block(s)
    body += '<div id="trs" data-ids="%s">%s</div>' % (','.join(ids), trs)
    new = lib.q('SELECT * FROM files ORDER BY mtime DESC LIMIT ?', (NEW_PAGE,))
    if new:
        body += '<h2>%s</h2><div class="grid">%s%s</div>' % (T(s, 'new'), new_cards(s, new), more_btn(s, NEW_PAGE, len(new)))
    lib.want_thumbs([f['id'] for f in new if f['thumb'] == 0] + collage_ids(roots))
    return page(s, T(s, 'files_nav'), body, 'files')


NEW_PAGE = 20


def trs_block(s):
    """Home page: videos being transcoded now, each with a link to its folder. Returns (ids, html)."""
    acts = {}
    for a in play.activity():
        acts.setdefault(a['id'], []).append(a)
    if not acts:
        return [], ''
    fs = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(acts)), list(acts))}
    cards = []
    for i in sorted(acts, key=lambda i: min(a['idle'] for a in acts[i])):
        f = fs.get(i)
        if not f:
            continue
        sub = '<a href="%sd/%s">%s</a> · %s' % (P, urllib.parse.quote(f['dir']), esc(lib.dir_title(f['dir'].split('/')[-1])),
                                             ', '.join('%dp %s' % (a['q'], fmt_dur(a['done'] * play.SEG)) for a in acts[i]))
        cards.append(file_card(s, f, sub_html=sub))
    ids = sorted(fs)
    return ids, '<h2>%s</h2><div class="grid">%s</div>' % (T(s, 'trs_h'), ''.join(cards)) if cards else ''



def new_cards(s, rows):
    return ''.join(file_card(s, f, lib.dir_title(os.path.dirname(f['path']).split('/')[-1])) for f in rows)


def more_btn(s, offset, got):
    if got < NEW_PAGE:
        return ''
    return '<div class="morew"><a href="#" class="btn more" data-u="%snew?o=%d">%s</a></div>' % (P, offset, T(s, 'more'))


def p_new(h, s, qs):
    """Next page of recently added files (cards + the next button), inserted by the "More" button."""
    o = max(0, int(qs.get('o') or 0))
    rows = lib.q('SELECT * FROM files ORDER BY mtime DESC LIMIT ? OFFSET ?', (NEW_PAGE, o))
    lib.want_thumbs([f['id'] for f in rows if f['thumb'] == 0])
    return new_cards(s, rows) + more_btn(s, o + NEW_PAGE, len(rows))


def p_dir(h, s, path):
    d = lib.q1('SELECT * FROM dirs WHERE path=?', (path,))
    if not d:
        return None
    subs = sorted(lib.q('SELECT * FROM dirs WHERE parent=?', (path,)), key=lambda x: lib.natkey(x['name']))
    files = sorted(lib.q('SELECT * FROM files WHERE dir=?', (path,)), key=lambda f: lib.natkey(f['name']))
    lib.want_thumbs([f['id'] for f in files if f['thumb'] == 0][:60] + collage_ids(subs))
    body = crumbs(s, path)
    if subs:
        body += grid(s, [dir_card(s, x) for x in subs])
    if files:
        seen = sum(1 for f in files if (POS().get(f['id']) or {}).get('w'))
        body += '<h2>%s <small class="muted" style="font-weight:normal;font-size:14px">%d%s</small></h2>' % (
            T(s, 'files'), len(files), (' · %s: %d' % (T(s, 'watched').lower(), seen)) if seen else '')
        body += grid(s, [file_card(s, f, human_size(f['size'])) for f in files])
    return page(s, lib.dir_title(d['name']), body, 'files')
