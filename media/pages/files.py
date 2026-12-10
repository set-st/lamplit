"""The Files pages: the folder view start, folders, new files and the transcoding block."""
import json, os, urllib.parse
import episodes, jobs, lib, meta, play, web
from texts import T
from ui import P, fmt_dur, human_size, POS, page_t, page_size, file_card_data, dir_card_data, scanning, crumb_links, card_macros


def collage_ids(dirs):
    """Files shown in the folder collages, so their previews are made first."""
    ids = [i for d in dirs for i in json.loads(d['thumbs'] or '[]')]
    if not ids:
        return []
    return [r['id'] for r in lib.q('SELECT id FROM files WHERE thumb=0 AND id IN (%s)' % ','.join('?' * len(ids)), ids)]


def p_files(h, s, qs):
    """Browsing by hand: the source folders, what is being transcoded, the newest files."""
    roots = sorted(lib.q("SELECT * FROM dirs WHERE parent=''"), key=lambda d: lib.natkey(d['name']))
    ids, trs = trs_data(s)
    new = lib.q('SELECT * FROM files ORDER BY mtime DESC LIMIT ?', (page_size(NEW_PAGE),))
    jobs.want_thumbs([f['id'] for f in new if f['thumb'] == 0] + collage_ids(roots))
    return page_t(s, T(s, 'files_nav'), 'files/index.html', 'files', scanning=scanning(s), roots=[dir_card_data(s, d) for d in roots],
                  trs_ids=ids, trs=trs, new=new_cards(s, new), more_url=more_url(page_size(NEW_PAGE), len(new)))


NEW_PAGE = 20


def trs_data(s):
    """Home page: videos being transcoded now, each with a link to its folder. Returns (ids, cards)."""
    acts = {}
    for a in play.activity():
        acts.setdefault(a['id'], []).append(a)
    if not acts:
        return [], []
    fs = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(acts)), list(acts))}
    cards = []
    for i in sorted(acts, key=lambda i: min(a['idle'] for a in acts[i])):
        f = fs.get(i)
        if not f:
            continue
        c = file_card_data(s, f, ', '.join('%dp %s' % (a['q'], fmt_dur(a['done'] * play.SEG)) for a in acts[i]))
        c.update(dir_url=P + 'd/' + urllib.parse.quote(f['dir']), dir_title=lib.dir_title(f['dir'].split('/')[-1]))
        cards.append(c)
    return sorted(fs), cards


def trs_block(s):
    """The transcoding block for the activity updates: (ids, html)."""
    ids, cards = trs_data(s)
    return ids, web.macros('files/macros.html').trs(cards)


def new_cards(s, rows):
    return [file_card_data(s, f, lib.dir_title(os.path.dirname(f['path']).split('/')[-1])) for f in rows]


def more_url(offset, got):
    return '' if got < page_size(NEW_PAGE) else '%snew?o=%d' % (P, offset)


def p_new(h, s, qs):
    """Next page of recently added files (cards + the next button), inserted by the "More" button."""
    o = max(0, int(qs.get('o') or 0))
    rows = lib.q('SELECT * FROM files ORDER BY mtime DESC LIMIT ? OFFSET ?', (page_size(NEW_PAGE), o))
    jobs.want_thumbs([f['id'] for f in rows if f['thumb'] == 0])
    return card_macros().cards_more(new_cards(s, rows), more_url(o + page_size(NEW_PAGE), len(rows)))


def p_dir(h, s, path):
    d = lib.q1('SELECT * FROM dirs WHERE path=?', (path,))
    if not d:
        return None
    subs = sorted(lib.q('SELECT * FROM dirs WHERE parent=?', (path,)), key=lambda x: lib.natkey(x['name']))
    files = sorted(lib.q('SELECT * FROM files WHERE dir=?', (path,)), key=lambda f: lib.natkey(f['name']))
    jobs.want_thumbs([f['id'] for f in files if f['thumb'] == 0][:60] + collage_ids(subs))
    links, last = crumb_links(s, path)
    episodes.want([meta.get(f['id']) for f in files], s['lg'])     # episode titles in this language, for the next visit
    return page_t(s, last, 'files/dir.html', 'files', links=links, last=last, subs=[dir_card_data(s, x) for x in subs],
                  files=[file_card_data(s, f, human_size(f['size'])) for f in files],
                  seen=sum(1 for f in files if (POS().get(f['id']) or {}).get('w')))
