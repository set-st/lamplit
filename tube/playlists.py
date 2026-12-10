"""YouTube playlists for the "in the playlist" box of the video page: playlists (cached 6 h) and, per channel, which of
its playlists contain which videos (built in the background, cached 6 h)."""
import json, threading, time
from concurrent.futures import ThreadPoolExecutor

import store, yt
from common import hlg
from store import U
from ui import cards, macros

plpool = ThreadPoolExecutor(6)
_plidx = {}            # cid -> {'t', 'vids': {vid: [pid…]}}
_plc = {}              # pid -> (time, {'title', 'items'})
_pllocks = {}
PL_TTL = 6 * 3600


def get_pl(pid, hl, gl, pages=3):
    """Playlist title and videos (up to `pages` × 100), cached for 6 hours."""
    c = _plc.get(pid)
    if c and time.time() - c[0] < PL_TTL:
        return c[1]
    head, its, cont = yt.playlist(pid, None, hl, gl)
    vids = [x for x in its if x['type'] == 'video']
    n = 1
    while cont and n < pages:
        _, more, cont = yt.playlist(pid, cont, hl, gl)
        vids += [x for x in more if x['type'] == 'video']
        n += 1
    pl = {'title': head.get('title', ''), 'items': vids, 'meta': head.get('meta') or []}
    _plc[pid] = (time.time(), pl)
    if len(_plc) > 3000:
        for k in sorted(_plc, key=lambda k: _plc[k][0])[:500]:
            del _plc[k]
    return pl


def channel_playlists_index(cid, hl, gl, max_pl=100):
    c = _plidx.get(cid)
    if c and time.time() - c['t'] < PL_TTL:
        return c
    with store.db.lock:
        lk = _pllocks.setdefault(cid, threading.Lock())
    with lk:
        c = _plidx.get(cid)
        if c and time.time() - c['t'] < PL_TTL:
            return c
        _, pls, cont = yt.channel(cid, 'playlists', None, hl, gl)
        while cont and len(pls) < max_pl:              # the Playlists tab comes in pages of ~30
            _, more, cont = yt.channel(cid, 'playlists', cont, hl, gl)
            if not more:
                break
            pls += more
        ids = []
        for x in pls:
            if x['type'] == 'playlist' and x['id'].startswith(('PL', 'OL')) and x['id'] not in ids:
                ids.append(x['id'])
        ids = ids[:max_pl]

        def load(pid):
            try:
                return pid, get_pl(pid, hl, gl, pages=1)
            except Exception:
                return pid, None
        vids = {}
        for pid, pl in plpool.map(load, ids):
            if pl:
                for x in pl['items']:
                    vids.setdefault(x['id'], []).append(pid)
        c = {'t': time.time(), 'vids': vids}
        _plidx[cid] = c
        if len(_plidx) > 200:
            del _plidx[min(_plidx, key=lambda k: _plidx[k]['t'])]
        return c


def inpl_html(s, vid, cid):
    hl, gl = hlg(s)
    # 1) playlists saved by this profile, 2) the author's playlists
    cand = []
    for pid in list(U()['saved']):
        try:
            if any(x['id'] == vid for x in get_pl(pid, hl, gl)['items']):
                cand.append(pid)
        except Exception:
            pass
    if not cand:
        cand = channel_playlists_index(cid, hl, gl)['vids'].get(vid, [])
    if not cand:
        return ''
    # the most specific playlist: the shortest one that contains the video
    pid = min(cand, key=lambda p: len(get_pl(p, hl, gl)['items']))
    pl = get_pl(pid, hl, gl)
    ids = [x['id'] for x in pl['items']]
    return str(macros('watch/macros.html').inpl({
        'pid': pid, 'title': pl['title'], 'pos': ids.index(vid) + 1, 'n': len(ids), 'saved': pid in U()['saved'],
        'rows': cards([dict(x, list=pid) for x in pl['items']], row=True, cur=vid),
        'save_p': json.dumps({'id': pid, 'title': pl['title'], 'first': ids[0] if ids else '', 'count': ' · '.join(pl.get('meta') or [])})}))
