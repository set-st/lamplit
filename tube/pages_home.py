"""Pages: home, the subscriptions feed, YouTube feeds (yt/<id>), search."""
import re, threading, time, traceback, urllib.parse

import yt
from account import acc, my_channels
from common import P, REQ, _safe, ago, esc, hlg, notfound, pool, redirect, short_num
from store import U, bind
from texts import T
from ui import cards, frag, page, strip


def recommended(s, limit=36):
    hist = sorted(U()['hist'].values(), key=lambda e: -e.get('ts', 0))[:6]
    seeds = [e['id'] for e in hist]
    watched = set(U()['hist'])
    res = list(pool.map(bind(lambda vid: _safe(lambda: yt.video_page(vid, esc, None, *hlg(s))['related'], [])), seeds))
    out, seen = [], set()
    i = 0
    while len(out) < limit and any(i < len(r) for r in res):
        for r in res:
            if i < len(r):
                v = r[i]
                if v['type'] == 'video' and v['id'] not in seen and v['id'] not in watched:
                    seen.add(v['id'])
                    out.append(v)
        i += 1
    return out[:limit]


def sub_feed(s, limit=60, offset=0):
    cids = list(U()['subs'])
    lists = list(pool.map(yt.rss, cids))
    allv = [v for l in lists for v in l]
    if s['fs'] != '1':
        allv = [v for v in allv if not v.get('short')]
    allv.sort(key=lambda v: -v.get('ts', 0))
    out = []
    for v in allv[offset:offset + limit]:
        v = dict(v)
        v['when'] = ago(s, v['ts']) if v.get('ts') else ''
        v['views'] = '%s %s' % (short_num(v['nviews']), T(s, 'views_n')) if v.get('nviews') else ''
        out.append(v)
    return out, len(allv) > offset + limit

YT_FEEDS = {'FEwhat_to_watch': 'rec', 'FEsubscriptions': 'newsubs', 'FEhistory': 'history', 'VLWL': 'wl', 'VLLL': 'likes',
            'FEplaylist_aggregation': 'ytpl', 'FElibrary': 'library'}


def p_ytfeed(h, s, qs, bid):
    if bid not in YT_FEEDS:
        return notfound()
    its, cont = yt.feed(bid, qs.get('c'), *hlg(s))
    if bid in ('VLWL', 'VLLL'):
        for v in its:
            v['list'] = bid[2:]
    more = '%syt/%s?c=%s' % (P, bid, urllib.parse.quote(cont)) if cont else None
    if qs.get('frag') or qs.get('c'):
        return frag(its, more)
    playall = {'v': its[0]['id'], 'list': bid[2:]} if bid in ('VLWL', 'VLLL') and its else None
    return page(s, T(s, YT_FEEDS[bid]), 'home/feed.html',
                'subs' if bid == 'FEsubscriptions' else ('home' if bid == 'FEwhat_to_watch' else 'library'),
                heading=T(s, YT_FEEDS[bid]), playall=playall, items=cards(its), next=more)


def yt_section(s, bid, title_key, limit=12, row=False):
    """A YouTube feed's first cards for the cd.section macro, or None when it is empty."""
    its, cont = _safe(lambda: yt.feed(bid, None, *hlg(s)), ([], None))
    if bid in ('VLWL', 'VLLL'):
        for v in its:
            v['list'] = bid[2:]
    if not its:
        return None
    return {'title': T(s, title_key), 'href': '%syt/%s' % (P, bid), 'items': cards(its[:limit]), 'row': row}


HOME_FRESH = 600            # seconds a home snapshot is served as it is; older ones are refreshed in the background
_home = {}                  # (uid, language, region, shorts, signed in, subscriptions) -> {'t', 'data', 'busy'}
_home_lock = threading.Lock()


def fetch_sections(s):
    """The slow parts of the home page, from YouTube: recommendations and the subscriptions feed (in parallel)."""
    hist = U()['hist']
    if acc():
        out = {}
        jobs = [threading.Thread(target=bind(lambda: out.update(rc=_safe(lambda: yt.feed('FEwhat_to_watch', None, *hlg(s)),
                                                                          ([], None))))),
                threading.Thread(target=bind(lambda: out.update(sec=yt_section(s, 'FEsubscriptions', 'newsubs', 12))))]
        for j in jobs:
            j.start()
        for j in jobs:
            j.join()
        ytrec, rc = out.get('rc') or ([], None)
        ytrec = [x for x in ytrec if x['type'] != 'channel']
        ytmore = '%syt/FEwhat_to_watch?c=%s' % (P, urllib.parse.quote(rc)) if ytrec and rc else None
        rec = recommended(s) if hist and not ytrec else []
        return {'ytrec': ytrec, 'ytmore': ytmore, 'sec': out.get('sec'), 'feed': None, 'rec': rec}
    out = {'feed': None, 'rec': []}
    jobs = []
    if U()['subs']:
        jobs.append(threading.Thread(target=bind(lambda: out.update(feed=sub_feed(s, 12)[0]))))
    if hist:
        jobs.append(threading.Thread(target=bind(lambda: out.update(rec=recommended(s)))))
    for j in jobs:
        j.start()
    for j in jobs:
        j.join()
    return {'ytrec': [], 'ytmore': None, 'sec': None, 'feed': out['feed'], 'rec': out['rec']}


def _home_key(s):
    return (REQ.uid,) + tuple(hlg(s)) + (s.get('fs'), bool(acc()), tuple(sorted(U()['subs'])))


def _refresh(key, s):
    try:
        data = fetch_sections(s)
        with _home_lock:
            _home[key] = {'t': time.time(), 'data': data, 'busy': False}
    except Exception:
        traceback.print_exc()
        with _home_lock:
            if key in _home:
                _home[key]['busy'] = False


def home_sections(s):
    """The home page's YouTube sections at once: the profile's last snapshot, refreshed in the background once it is
    older than HOME_FRESH. Only the very first open of a profile waits for YouTube. Videos watched since the
    snapshot are left out of it."""
    key = _home_key(s)
    with _home_lock:
        e = _home.get(key)
        stale = e is not None and time.time() - e['t'] > HOME_FRESH and not e['busy']
        if stale:
            e['busy'] = True
    if e is None:
        _refresh(key, s)
        e = _home.get(key) or {'data': {'ytrec': [], 'ytmore': None, 'sec': None, 'feed': None, 'rec': []}}
    elif stale:
        threading.Thread(target=bind(lambda: _refresh(key, s)), daemon=True).start()
    seen = U()['hist']
    return dict(e['data'], rec=[v for v in e['data']['rec'] if v['id'] not in seen])


def p_home(h, s, qs):
    hist = sorted(U()['hist'].values(), key=lambda e: -e.get('ts', 0))
    cont = [dict(e, type='video') for e in hist if e.get('len') and 20 < e.get('pos', 0) < e['len'] - 30][:12]
    chans = my_channels(s)
    d = home_sections(s)
    ytrec, ytmore, sec, feed, rec = d['ytrec'], d['ytmore'], d['sec'], d['feed'], d['rec']
    chips = [{'q': urllib.parse.quote(c), 'label': c} for c in T(s, 'chips').split('|')]
    return page(s, 'Tube', 'home/index.html', 'home', chips=chips, cont=cards(cont), chans=strip(chans, 30), sec=sec,
                ytrec=cards(ytrec), ytrec_more=ytmore, feed=None if feed is None else cards(feed), rec=cards(rec),
                welcome=not (cont or chans or sec or ytrec or feed is not None or rec))


def p_search(h, s, qs):
    q = qs.get('q', '').strip()
    if not q:
        return redirect(P)
    m = re.search(r'(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/|embed/|v/)|youtu\.be/)([\w-]{11})', q)
    if m:
        return redirect(P + 'watch?v=' + m.group(1))
    # a bare code: video (11 characters, checked: it can be an ordinary word), channel or playlist
    m = re.match(r'^(?:v=)?([\w-]{11})$', q)
    if m and yt.video_exists(m.group(1), *hlg(s)):
        return redirect(P + 'watch?v=' + m.group(1))
    if re.match(r'^UC[\w-]{22}$', q):
        return redirect(P + 'channel/' + q)
    if re.match(r'^(?:PL|OLAK5uy_|UU|FL|LL|RD)[\w-]{10,}$', q):
        return redirect(P + 'playlist?list=' + q)
    m = re.search(r'youtube\.com/(?:playlist\?list=|watch\?.*list=)([\w-]+)', q)
    if m:
        return redirect(P + 'playlist?list=' + m.group(1))
    m = re.search(r'youtube\.com/(channel/UC[\w-]{22}|@[\w.-]+|c/[\w.-]+|user/[\w.-]+)', q) or re.match(r'^(@[\w.-]+)$', q)
    if m:
        r = yt.resolve('https://www.youtube.com/' + m.group(1), *hlg(s))
        if r and r[0] == 'channel':
            return redirect(P + 'channel/' + r[1])
    typ, sort, c = qs.get('type', ''), qs.get('sort', ''), qs.get('c')
    its, cont, sugg = yt.search(q, typ, sort, c, *hlg(s))
    base = '%ssearch?%s' % (P, urllib.parse.urlencode({'q': q, 'type': typ, 'sort': sort}))
    more = base + '&c=' + urllib.parse.quote(cont) if cont else None
    if qs.get('frag'):
        return frag(its, more)
    types = [{'on': typ == t, 'key': k, 'qs': urllib.parse.urlencode({'q': q, 'type': t, 'sort': sort})}
             for t, k in (('', 'all'), ('video', 'videos'), ('channel', 'channels'), ('playlist', 'playlists'))]
    sorts = [{'on': sort == t, 'key': k, 'qs': urllib.parse.urlencode({'q': q, 'type': typ, 'sort': t})}
             for t, k in (('', 'relevance'), ('date', 'date'), ('views', 'views'))]
    return page(s, q + ' — Tube', 'search/index.html', '', data={'sq': q}, types=types, sorts=sorts, sugg=sugg,
                sugg_q=urllib.parse.quote(sugg or ''), items=cards(its), next=more)


def p_feed(h, s, qs):
    if acc():
        return p_ytfeed(h, s, qs, 'FEsubscriptions')
    off = int(qs.get('o', '0') or 0)
    its, more = sub_feed(s, 60, off)
    murl = '%sfeed?o=%d' % (P, off + 60) if more else None
    if qs.get('frag'):
        return frag(its, murl)
    return page(s, T(s, 'newsubs'), 'home/feed.html', 'subs', heading=T(s, 'newsubs'), items=cards(its), next=murl)
