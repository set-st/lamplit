"""Pages: the video page, the MP4 download page, and its parts loaded later (related videos, comments)."""
import json, re, time, urllib.parse

import cache, stream, yt
from account import acc, sub_state
from common import P, R, SPEC, _safe, esc, hlg, img, links, notfound, pool
from playlists import channel_playlists_index, plpool
from store import SaveError, U, bind, hist_add, vmeta
from texts import T
from ui import cards, frag, macros, page


def _video(vid, lst, local, off, s):
    """The video's data from YouTube; for a video saved on the server, a stand-in when YouTube fails."""
    try:
        v = yt.video_page(vid, esc, lst if lst and not local else None, *hlg(s))
        if not v['title'] and off:
            raise RuntimeError('unavailable')
    except Exception:
        if not off:
            raise
        # saved on the server: play it even when YouTube is unreachable or the video was deleted
        v = {'id': vid, 'title': off.get('title', ''), 'ch': off.get('ch', ''), 'cid': off.get('cid', ''), 'views': '',
             'date': '', 'ago': '', 'likes': '', 'chthumb': '', 'subs': '', 'desc': '', 'live': False, 'chapters': [],
             'ccount': '', 'ctoken': None, 'related': [], 'rcont': None, 'queue': []}
    return v


def _start_pos(qs, e):
    """Where playback starts: ?t=, else the saved position (from the start when it was near the end)."""
    pos = int(qs.get('t', '0') or 0) if re.match(r'^\d+$', qs.get('t', '') or '') else e.get('pos', 0)
    if e.get('len') and pos > e['len'] - 15:
        pos = 0
    return pos


def _queue(s, v, lst, local):
    """The play queue and its title: a local list (list=local:<key>) or the YouTube playlist."""
    queue, qtitle = [], ''
    if local:
        key = lst[6:]
        L = U()['lists'].get(key)
        if L:
            queue = [dict(x, type='video', list=lst) for x in L['items']]
            qtitle = L['name'] or T(s, key if key in ('wl', 'likes') else 'myl')
    elif v['queue']:
        queue = [dict(x, list=lst) for x in v['queue']]
        qtitle = v.get('qtitle', '')
    return queue, qtitle


def _next_url(v, vid, lst, queue):
    """The next video: the next in the queue, else the first related video not watched yet."""
    nxt = None
    if queue:
        ids = [x['id'] for x in queue]
        if vid in ids and ids.index(vid) + 1 < len(ids):
            nxt = '%swatch?v=%s&list=%s' % (P, ids[ids.index(vid) + 1], urllib.parse.quote(lst))
    if not nxt:
        cand = [x for x in v['related'] if x['type'] == 'video' and not x.get('live')]
        unseen = [x for x in cand if x['id'] not in U()['hist']]
        pick = (unseen or cand or [None])[0]
        if pick:
            nxt = '%swatch?v=%s' % (P, pick['id'])
    return nxt


def _source(h, v, vid, q, saved):
    """The player's HLS URL, and whether the page can set it right away (else the player waits for api/ready)."""
    src = (P + 'live/%s.m3u8' % vid) if v['live'] else (P + 'saved/%s/index.m3u8' % vid if saved else P + 'hls/%s/%d/index.m3u8' % (vid, q))
    ua = h.headers.get('User-Agent', '')
    jb = cache.jobs.get((vid, q))
    src_now = bool(saved) or v['live'] or bool(re.search(r'iP(ad|hone|od)', ua)) or bool(cache.cached(vid, q)) or \
        bool(jb and (jb.planned or jb.state == 'done') and jb.state != 'error')
    return src, src_now


def _controls(s, v, vid, q, saved):
    """The info block: quality / speed / captions, and the download / save button's state (None for live)."""
    try:
        info = yt._info_cache.get(vid)
    except Exception:
        info = None
    ctl = {'qs': SPEC['q'][1], 'q': q, 'sps': SPEC['sp'][1], 'sp': s['sp'], 'ap': s['ap'] == '1',
           'subs': yt.subtitle_tracks(info, s['lg']) if info else []}
    dl = None
    if not v.get('live'):
        dl = {'v': vid, 'q': q, 'on': bool(saved) or vid in U()['offline'],
              'p': urllib.parse.urlencode({'v': vid, 'title': v['title'], 'ch': v['ch'], 'cid': v['cid']}),
              'confirm': json.dumps(T(s, 'offline_del') + '?')}
    return ctl, dl


def _toggle(v, vid, meta, key):
    """A likes / watch later toggle: in the local list, or (signed in) liked on YouTube."""
    on = any(x['id'] == vid for x in U()['lists'][key]['items'])
    if key == 'likes' and acc() and v.get('liked') is not None:
        on = v['liked']
    return {'on': on, 'p': json.dumps(dict(meta, key=key))}


def _player_texts(s):
    return {'err': T(s, 'err'), 'retry': T(s, 'retry'), 'prep': T(s, 'prep'), 'loading': T(s, 'loading'),
            'dlsrv': T(s, 'dl_server'), 'dlto': T(s, 'dl_to'), 'jump': T(s, 'jump'),
            'cc': T(s, 'captions') + ': ' + T(s, 'off')}


def p_watch(h, s, qs):
    vid = qs.get('v', '')
    if not re.match(r'^[\w-]{11}$', vid):
        return notfound()
    lst = qs.get('list', '')
    local = lst.startswith('local:')
    v = _video(vid, lst, local, U()['offline'].get(vid), s)
    q = int(s['q'])
    saved = cache.saved_dir(vid)
    if not v['live'] and not saved:
        pool.submit(_safe, lambda: stream.start(vid, q), None)   # start downloading right away
    e = U()['hist'].get(vid, {})
    pos = _start_pos(qs, e)
    try:
        hist_add({'id': vid, 'title': v['title'], 'ch': v['ch'], 'cid': v['cid']})
    except SaveError:
        pass                # logged; the history entry stays pending and the video still plays
    queue, qtitle = _queue(s, v, lst, local)
    nxt = _next_url(v, vid, lst, queue)
    src, src_now = _source(h, v, vid, q, saved)
    poster = P + 'vi/%s/hq' % vid
    meta = vmeta({'id': vid, 'title': v['title'], 'ch': v['ch'], 'cid': v['cid']})
    ctl, dl = _controls(s, v, vid, q, saved)
    comments = '%scomments?c=%s' % (P, urllib.parse.quote(v['ctoken'])) if v['ctoken'] else None
    inpl = not queue and v.get('cid') and not v.get('live')
    if inpl:
        plpool.submit(bind(lambda: _safe(lambda: channel_playlists_index(v['cid'], *hlg(s)), None)))
    data = {'id': vid, 'title': v['title'], 'ch': v['ch'], 'cid': v['cid'], 'pos': pos, 'len': e.get('len', 0),
            'q': q, 'sp': s['sp'], 'ap': s['ap'], 'next': nxt, 'live': v['live'], 'src': src, 'poster': poster,
            't': _player_texts(s)}
    # page-specific scripts (static/player.js, inpl.js, ytpl.js) come after app.js (they use T$ and D)
    return page(s, v['title'] + ' — Tube', 'watch/index.html', '', data=data, v=v, poster=poster, src=src, src_now=src_now,
                stats=' · '.join(x for x in (v['views'], v['date'] or v['ago']) if x), ctl=ctl, chthumb=img(v['chthumb']),
                sub=sub_state(s, v['cid'], v['ch'], v['chthumb'], v.get('subscribed') if acc() else None),
                likes=_toggle(v, vid, meta, 'likes'), wl=_toggle(v, vid, meta, 'wl'), dl=dl, comments=comments,
                mylists=[(k, L['name']) for k, L in U()['lists'].items() if k not in ('wl', 'likes')],
                queue=cards(queue, row=True, cur=vid), qtitle=qtitle, inpl=inpl, related=cards(v['related'], row=True),
                related_next='%srelated?c=%s' % (P, urllib.parse.quote(v['rcont'])) if v.get('rcont') else None,
                pd_json=json.dumps(data, ensure_ascii=False).replace('</', '<\\/'), signed_in=acc())


def safe_filename(t):
    t = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', t or 'video').strip()[:120] or 'video'
    return t + '.mp4'


def p_download(h, s, qs, vid, q):
    """MP4 for saving on the device: remuxed from the finished HLS segments; waits (auto-refresh) while downloading."""
    if q not in (360, 480, 720, 1080):
        return notfound()
    d = cache.saved_dir(vid) or cache.cached(vid, q)
    if not d:
        j = stream.start(vid, q)
        if isinstance(j, str):
            d = j
        else:
            j.used, j.touched = True, time.time()          # keep the job alive while the page polls
            if j.state == 'error':
                return R(502, str(macros('parts/common.html').error(T(s, 'err'), j.err)).encode())
            pct = int(100 * j.segments() / j.planned) if j.planned else 0
            return page(s, T(s, 'dl_prep'), 'watch/download.html', '', vid=vid, pct=('%d%%' % pct) if pct else '',
                        vtitle=U()['hist'].get(vid, {}).get('title', ''))
    f = cache.mp4_file(d)
    title = (U()['offline'].get(vid) or U()['hist'].get(vid) or {}).get('title') or vid
    fn = safe_filename(title)
    h.send_file(f, 'video/mp4', {'Content-Disposition': "attachment; filename=\"%s.mp4\"; filename*=UTF-8''%s" % (
        vid, urllib.parse.quote(fn))})
    return None


def p_related(h, s, qs):
    its, cont = yt.related_more(qs.get('c', ''), *hlg(s))
    more = '%srelated?c=%s' % (P, urllib.parse.quote(cont)) if cont else None
    return frag(its, more, row=True)


def p_comments(h, s, qs):
    cms, cont = yt.comments(qs.get('c', ''), *hlg(s))
    out = [dict(c, thumb=img(c['thumb']), text=links(c['text']),
                rurl='%scomments?c=%s&r=1' % (P, urllib.parse.quote(c['rtok'])) if c.get('rtok') else None) for c in cms]
    more = '%scomments?c=%s%s' % (P, urllib.parse.quote(cont), '&r=1' if qs.get('r') else '') if cont else None
    return frag(html=macros('watch/macros.html').comments(out, more, bool(qs.get('r'))))
