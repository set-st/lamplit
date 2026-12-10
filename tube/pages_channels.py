"""Pages: a channel, a playlist, the channel list, subscriptions."""
import json, re, urllib.parse

import store, yt
from account import acc, my_channels, sub_state, yt_subs
from common import P, hlg, img, links, notfound, redirect
from pages_home import sub_feed, yt_section
from store import U
from texts import T
from ui import cards, frag, page, strip


def p_channel(h, s, qs, cid):
    if not re.match(r'^UC[\w-]{22}$', cid):
        r = yt.resolve('https://www.youtube.com/' + cid, *hlg(s))
        if r and r[0] == 'channel':
            return redirect(P + 'channel/' + r[1])
        return notfound()
    tab = qs.get('tab', 'videos')
    if tab not in yt.CHANNEL_TABS and tab != 'about':
        tab = 'videos'
    c = qs.get('c')
    base = '%schannel/%s?tab=%s' % (P, cid, tab)
    if c:
        _, its, cont = yt.channel(cid, tab, c, *hlg(s))
        for v in its:
            v.setdefault('cid', cid)
        more = base + '&c=' + urllib.parse.quote(cont) if cont else None
        return frag(its, more)
    head, its, cont = yt.channel(cid, 'videos' if tab == 'about' else tab, None, *hlg(s))
    for v in its:
        if v['type'] == 'video':
            v['ch'] = v.get('ch') or ''
        if v['type'] == 'playlist' and tab == 'playlists':
            v['ch'] = ''
    with store.db.lock:
        sub = U()['subs'].get(cid)
        if sub is not None and head.get('thumb') and not sub.get('thumb'):
            sub['thumb'] = head['thumb']
            store.db.mark()           # written within a minute; a disk problem does not break the page
    more = base + '&c=' + urllib.parse.quote(cont) if cont else None
    return page(s, head['title'] + ' — Tube', 'channels/channel.html', '', head=head, cid=cid, tab=tab,
                tabs=('videos', 'shorts', 'streams', 'playlists', 'about'),
                banner=img(head['banner']) if head.get('banner') else '', thumb=img(head['thumb']),
                meta=' · '.join(x for x in (head.get('handle'), head.get('subs'), head.get('videos')) if x),
                sub=sub_state(s, cid, head['title'], head.get('thumb', '')), desc=links(head.get('desc', '')),
                items=cards(its), next=more)


def p_playlist(h, s, qs):
    pid = qs.get('list', '')
    if not re.match(r'^[\w-]+$', pid):
        return notfound()
    c = qs.get('c')
    base = '%splaylist?list=%s' % (P, pid)
    if c:
        _, its, cont = yt.playlist(pid, c, *hlg(s))
        for v in its:
            v['list'] = pid
        more = base + '&c=' + urllib.parse.quote(cont) if cont else None
        return frag(its, more)
    head, its, cont = yt.playlist(pid, None, *hlg(s))
    for v in its:
        v['list'] = pid
    more = base + '&c=' + urllib.parse.quote(cont) if cont else None
    first = its[0]['id'] if its else ''
    meta = ' · '.join(head.get('meta') or [])
    return page(s, head['title'] + ' — Tube', 'playlist/index.html', '', head=head, pid=pid, meta=meta, first=first,
                desc=links(head['desc']) if head.get('desc') else None, saved=pid in U()['saved'],
                save_p=json.dumps({'id': pid, 'title': head['title'], 'first': first, 'count': meta}),
                items=cards(its), next=more)


def p_channels(h, s, qs):
    chans = [dict(c, sub=sub_state(s, c['id'], c['title'], c['thumb'], True)) for c in strip(my_channels(s), None)]
    return page(s, T(s, 'channels'), 'channels/list.html', 'subs', chans=chans)


def p_subs(h, s, qs):
    if acc():
        chans = yt_subs(s, force=True)
        if chans:
            return page(s, T(s, 'subs'), 'channels/subs.html', 'subs', n=len(chans), strip=strip(my_channels(s)),
                        sec=yt_section(s, 'FEsubscriptions', 'newsubs', 36), feed=None, local=None)
    subs = sorted(U()['subs'].items(), key=lambda kv: kv[1].get('title', '').lower())
    local = [{'id': cid, 'title': x.get('title'), 'img': img(x.get('thumb')) or P + 'chimg/' + cid,
              'p': json.dumps({'cid': cid, 'title': x.get('title', ''), 'thumb': x.get('thumb', '')})} for cid, x in subs]
    fv, _ = sub_feed(s, 24) if subs else ([], False)
    return page(s, T(s, 'subs'), 'channels/subs.html', 'subs', n=len(subs), strip=strip(my_channels(s)) if subs else None,
                sec=None, feed=cards(fv) if subs else None, local=local)
