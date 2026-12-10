"""YouTube data: InnerTube (search, channels, playlists, video page, comments), RSS feeds, yt-dlp streams."""
import gzip, hashlib, json, os, re, shutil, tempfile, threading, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36')
WEB_VERSION = '2.20260708.00.00'


def http(url, data=None, headers=None, timeout=20):
    h = {'User-Agent': UA, 'Accept-Encoding': 'gzip', 'Accept-Language': 'en'}
    h.update(headers or {})
    req = urllib.request.Request(url, data, h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        b = r.read()
        if r.headers.get('Content-Encoding') == 'gzip':
            b = gzip.decompress(b)
        return b


# ---------------------------------------------------------------- small TTL cache
class Cache:
    def __init__(self, ttl, size=500):
        self.ttl, self.size, self.d, self.lock = ttl, size, {}, threading.Lock()

    def get(self, k):
        with self.lock:
            v = self.d.get(k)
            if v and time.time() - v[0] < self.ttl:
                return v[1]

    def put(self, k, v):
        with self.lock:
            if len(self.d) >= self.size:
                for old in sorted(self.d, key=lambda x: self.d[x][0])[:self.size // 4]:
                    del self.d[old]
            self.d[k] = (time.time(), v)
        return v


_it_cache = Cache(600, 400)


# ---------------------------------------------------------------- Google account via cookies.txt
COOKIES_DIR = os.environ.get('TUBE_COOKIES_DIR', '/data/cookies')
_ck = {}            # path -> (mtime, jar)

# Per-request context: which local profile is active, its cookies file and whether they are confirmed to work.
CTX = threading.local()


def set_ctx(uid, auth_ok):
    CTX.uid, CTX.auth = uid, auth_ok


def get_ctx():
    return getattr(CTX, 'uid', ''), getattr(CTX, 'auth', False)


def cookies_path(uid=None):
    return os.path.join(COOKIES_DIR, '%s.txt' % (uid if uid is not None else getattr(CTX, 'uid', '') or 'none'))


def cookie_jar():
    """name -> value for youtube.com cookies from a Netscape cookies.txt (re-read when the file changes)."""
    path = cookies_path()
    try:
        mt = os.path.getmtime(path)
    except OSError:
        _ck.pop(path, None)
        return {}
    if path not in _ck or _ck[path][0] != mt:
        jar = {}
        now = time.time()
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                if line.startswith('#HttpOnly_'):
                    line = line[10:]
                elif line.startswith('#') or not line.strip():
                    continue
                parts = line.rstrip('\r\n').split('\t')
                if len(parts) < 7:
                    continue
                dom, _, _, _, exp, name, value = parts[:7]
                if not dom.lstrip('.').endswith('youtube.com'):
                    continue
                try:
                    if int(exp or 0) and int(exp) < now:
                        continue
                except ValueError:
                    pass
                jar[name] = value
        _ck[path] = (mt, jar)
    return _ck[path][1]


def logged_in():
    j = cookie_jar()
    return bool(j.get('SAPISID') or j.get('__Secure-3PAPISID'))


def auth_headers(force=False):
    if not (getattr(CTX, 'auth', False) or force):
        return {}
    j = cookie_jar()
    if not (j.get('SAPISID') or j.get('__Secure-3PAPISID')):
        return {}
    ts = str(int(time.time()))
    origin = 'https://www.youtube.com'
    parts = []
    for name, scheme in (('SAPISID', 'SAPISIDHASH'), ('__Secure-1PAPISID', 'SAPISID1PHASH'),
                         ('__Secure-3PAPISID', 'SAPISID3PHASH')):
        val = j.get(name) or (j.get('__Secure-3PAPISID') if name == 'SAPISID' else None)
        if val:
            parts.append('%s %s_%s' % (scheme, ts, hashlib.sha1(('%s %s %s' % (ts, val, origin)).encode()).hexdigest()))
    return {'Cookie': '; '.join('%s=%s' % kv for kv in j.items()), 'Authorization': ' '.join(parts),
            'X-Origin': origin, 'X-Goog-AuthUser': '0'}


def clear_cache():
    with _it_cache.lock:
        _it_cache.d.clear()


def innertube(ep, body, hl='uk', gl='UA', cache=True, force_auth=False):
    body = dict(body)
    body['context'] = {'client': {'clientName': 'WEB', 'clientVersion': WEB_VERSION, 'hl': hl, 'gl': gl}}
    auth = auth_headers(force_auth)
    key = (('A%s:' % getattr(CTX, 'uid', '')) if auth else '') + ep + json.dumps(body, sort_keys=True)
    if cache:
        v = _it_cache.get(key)
        if v is not None:
            return v
    d = json.loads(http('https://www.youtube.com/youtubei/v1/' + ep + '?prettyPrint=false',
                        json.dumps(body).encode(),
                        dict({'Content-Type': 'application/json', 'X-Youtube-Client-Name': '1',
                              'X-Youtube-Client-Version': WEB_VERSION,
                              'Origin': 'https://www.youtube.com'}, **auth)))
    return _it_cache.put(key, d) if cache else d


# ---------------------------------------------------------------- generic helpers
def find(o, key, out=None, first=False):
    if out is None:
        out = []
    st = [o]
    while st:
        x = st.pop()
        if isinstance(x, dict):
            for k, v in x.items():
                if k == key:
                    out.append(v)
                    if first:
                        return out
                if isinstance(v, (dict, list)):
                    st.append(v)
        elif isinstance(x, list):
            st.extend(reversed(x))
    return out


def find1(o, key, default=None):
    r = find(o, key, first=True)
    return r[0] if r else default


def txt(o):
    if o is None:
        return ''
    if isinstance(o, str):
        return o
    if isinstance(o, dict):
        if 'simpleText' in o:
            return o['simpleText']
        if 'runs' in o:
            return ''.join(r.get('text', '') for r in o['runs'])
        if 'content' in o:
            return o['content']
        if 'text' in o:
            return txt(o['text'])
    return ''


def thumb_url(thumbs):
    if isinstance(thumbs, dict):
        thumbs = thumbs.get('thumbnails') or thumbs.get('sources') or []
    if not thumbs:
        return ''
    best = None
    for t in thumbs:
        w = t.get('width') or 0
        if best is None or (w <= 400 and w > (best.get('width') or 0)):
            best = t
    u = (best or thumbs[0]).get('url', '')
    return 'https:' + u if u.startswith('//') else u


def channel_of(o):
    for b in find(o, 'browseEndpoint'):
        bid = b.get('browseId', '')
        if bid.startswith('UC'):
            return bid
    return ''


def parse_seconds(s):
    if not s or not re.match(r'^[\d:]+$', s.strip()):
        return 0
    n = 0
    for p in s.strip().split(':'):
        n = n * 60 + int(p)
    return n


# ---------------------------------------------------------------- renderer parsers
def p_video(r):
    vid = r.get('videoId')
    if not vid:
        return None
    by = r.get('ownerText') or r.get('shortBylineText') or r.get('longBylineText')
    length = txt(r.get('lengthText'))
    live = any(find1(b, 'style', '') in ('BADGE_STYLE_TYPE_LIVE_NOW',) for b in r.get('badges', [])) or \
        'LIVE' in json.dumps(r.get('thumbnailOverlays', []))[:2000] and not length
    return {'type': 'video', 'id': vid, 'title': txt(r.get('title')), 'ch': txt(by), 'cid': channel_of(by or {}),
            'dur': length, 'views': txt(r.get('shortViewCountText') or r.get('viewCountText')),
            'when': txt(r.get('publishedTimeText')), 'live': bool(live),
            'desc': txt(find1(r, 'detailedMetadataSnippets', [{}])[0].get('snippetText') if r.get('detailedMetadataSnippets') else r.get('descriptionSnippet'))}


def p_lockup(r):
    ct = r.get('contentType', '')
    cid = r.get('contentId')
    md = find1(r, 'lockupMetadataViewModel', {})
    title = txt(md.get('title'))
    parts = []
    for row in find1(md, 'metadataRows', []) or []:
        parts.append([txt(p.get('text')) for p in row.get('metadataParts', []) if p.get('text')])
    badges = [b.get('text', '') for b in find(r.get('contentImage', {}), 'thumbnailBadgeViewModel')]
    img = find1(r.get('contentImage', {}), 'image', {})
    if ct == 'LOCKUP_CONTENT_TYPE_VIDEO':
        ch, views, when = '', '', ''
        flat = [x for row in parts for x in row]
        if len(parts) >= 2:
            ch = parts[0][0] if parts[0] else ''
            rest = parts[1]
        else:
            rest = flat
        if rest:
            views = rest[0]
            when = rest[1] if len(rest) > 1 else ''
        dur = next((b for b in badges if re.match(r'^[\d:]+$', b)), '')
        live = any(b and not re.match(r'^[\d:]+$', b) and b.upper() in ('LIVE', 'НАЖИВО', 'В ЭФИРЕ', 'ПРЯМИЙ ЕФІР') for b in badges)
        return {'type': 'video', 'id': cid, 'title': title, 'ch': ch, 'cid': channel_of(md), 'dur': dur,
                'views': views, 'when': when, 'live': live}
    if ct in ('LOCKUP_CONTENT_TYPE_PLAYLIST', 'LOCKUP_CONTENT_TYPE_PODCAST', 'LOCKUP_CONTENT_TYPE_ALBUM'):
        first = find1(r, 'watchEndpoint', {}).get('videoId', '')
        flat = [x for row in parts for x in row]
        return {'type': 'playlist', 'id': cid, 'title': title, 'ch': flat[0] if flat else '', 'cid': channel_of(md),
                'count': next((b for b in badges if b), ''), 'thumb': thumb_url(img), 'first': first}
    return None


def p_short(r):
    vid = find1(r, 'reelWatchEndpoint', {}).get('videoId') or \
        (r.get('entityId', '').rsplit('-item-', 1)[-1] if '-item-' in r.get('entityId', '') else '')
    if not vid:
        return None
    om = r.get('overlayMetadata', {})
    return {'type': 'video', 'id': vid, 'title': txt(om.get('primaryText')), 'ch': '', 'cid': '',
            'dur': '', 'views': txt(om.get('secondaryText')), 'when': '', 'short': True}


def p_channel(r):
    sub, vids = txt(r.get('subscriberCountText')), txt(r.get('videoCountText'))
    handle = ''
    if sub.startswith('@'):         # YouTube puts the handle into subscriberCountText nowadays
        handle, sub = sub, vids
        vids = ''
    return {'type': 'channel', 'id': r.get('channelId'), 'title': txt(r.get('title')), 'handle': handle,
            'subs': sub, 'videos': vids, 'thumb': thumb_url(r.get('thumbnail')),
            'desc': txt(r.get('descriptionSnippet'))}


def p_playlist(r):
    return {'type': 'playlist', 'id': r.get('playlistId'), 'title': txt(r.get('title')),
            'ch': txt(r.get('shortBylineText') or r.get('longBylineText')),
            'cid': channel_of(r.get('shortBylineText') or {}), 'count': r.get('videoCount', ''),
            'thumb': thumb_url(find1(r, 'thumbnails', [])), 'first': find1(r, 'watchEndpoint', {}).get('videoId', '')}


def p_plvideo(r):
    v = p_video(r)
    if v:
        v['idx'] = txt(r.get('index'))
    return v


def p_panel(r):
    v = p_video(r)
    if v:
        v['idx'] = txt(r.get('indexText'))
        v['sel'] = bool(r.get('selected'))
    return v


PARSERS = {
    'videoRenderer': p_video, 'compactVideoRenderer': p_video, 'gridVideoRenderer': p_video,
    'playlistVideoRenderer': p_plvideo, 'playlistPanelVideoRenderer': p_panel,
    'lockupViewModel': p_lockup, 'shortsLockupViewModel': p_short, 'reelItemRenderer': p_video,
    'channelRenderer': p_channel, 'gridChannelRenderer': p_channel,
    'playlistRenderer': p_playlist, 'gridPlaylistRenderer': p_playlist,
}
SKIP = {'menu', 'thumbnailOverlays', 'header', 'frameworkUpdates', 'microformat', 'responseContext', 'topbar',
        'onResponseReceivedCommands', 'engagementPanels', 'playerOverlays', 'overlay', 'refinements'}


def items(o):
    """All content items (videos, channels, playlists) in document order, plus the last continuation token."""
    out, cont, seen = [], [None], set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in PARSERS and isinstance(v, dict):
                    try:
                        it = PARSERS[k](v)
                    except Exception:
                        it = None
                    if it and it.get('id') and (it['type'], it['id']) not in seen:
                        seen.add((it['type'], it['id']))
                        out.append(it)
                    continue
                if k == 'continuationItemRenderer':
                    t = find1(v, 'continuationCommand', {}).get('token') or find1(v, 'token')
                    if t:
                        cont[0] = t
                    continue
                if k in SKIP:
                    continue
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(o)
    return out, cont[0]


# ---------------------------------------------------------------- endpoints
SEARCH_PARAMS = {  # (type, sort) -> sp
    ('video', ''): 'EgIQAQ%3D%3D', ('channel', ''): 'EgIQAg%3D%3D', ('playlist', ''): 'EgIQAw%3D%3D',
    ('', 'date'): 'CAISAhAB', ('', 'views'): 'CAMSAhAB', ('video', 'date'): 'CAISAhAB', ('video', 'views'): 'CAMSAhAB',
}


def search(q, typ='', sort='', cont=None, hl='uk', gl='UA'):
    if cont:
        d = innertube('search', {'continuation': cont}, hl, gl)
    else:
        b = {'query': q}
        sp = SEARCH_PARAMS.get((typ, sort))
        if sp:
            b['params'] = urllib.parse.unquote(sp)
        d = innertube('search', b, hl, gl)
    its, c = items(d.get('onResponseReceivedCommands') if cont else d.get('contents'))
    if cont and not its:
        its, c = items(d)
    sugg = txt(find1(d, 'correctedQuery')) if not cont else ''
    return its, c, sugg


def suggest(q, hl='uk'):
    try:
        b = http('https://suggestqueries-clients6.youtube.com/complete/search?client=youtube&ds=yt&hl=%s&q=%s'
                 % (hl, urllib.parse.quote(q)), timeout=5).decode('utf-8', 'replace')
        m = re.search(r'\((.*)\)\s*$', b, re.S)
        return [x[0] for x in json.loads(m.group(1))[1]][:10]
    except Exception:
        return []


CHANNEL_TABS = {
    'videos': 'EgZ2aWRlb3PyBgQKAjoA', 'shorts': 'EgZzaG9ydHPyBgUKA5oBAA==',
    'streams': 'EgdzdHJlYW1z8gYECgJ6AA==', 'playlists': 'EglwbGF5bGlzdHPyBgQKAkIA', 'home': '',
}


def channel(cid, tab='videos', cont=None, hl='uk', gl='UA'):
    if cont:
        d = innertube('browse', {'continuation': cont}, hl, gl)
        its, c = items(d.get('onResponseReceivedActions') or d)
        return None, its, c
    b = {'browseId': cid}
    if CHANNEL_TABS.get(tab):
        b['params'] = CHANNEL_TABS[tab]
    d = innertube('browse', b, hl, gl)
    md = find1(d, 'channelMetadataRenderer', {})
    ph = find1(d.get('header', {}), 'pageHeaderViewModel', {})
    rows = [[txt(p.get('text')) for p in row.get('metadataParts', [])] for row in find1(ph, 'metadataRows', []) or []]
    flat = [x for r in rows for x in r]
    handle = next((x for x in flat if x.startswith('@')), '')
    rest = [x for x in flat if not x.startswith('@')]
    av = thumb_url(md.get('avatar')) or thumb_url(find1(find1(ph, 'avatar', {}), 'image', {}))
    banner = thumb_url(find1(find1(ph, 'banner', {}), 'image', {}))
    head = {'id': md.get('externalId', cid), 'title': md.get('title') or txt(find1(ph, 'title', {})),
            'desc': md.get('description', ''), 'thumb': av, 'banner': banner, 'handle': handle,
            'subs': rest[0] if rest else '', 'videos': rest[1] if len(rest) > 1 else ''}
    tabs_el = find1(d.get('contents', {}), 'tabs', [])
    sel = None
    for t in tabs_el:
        tr = t.get('tabRenderer')
        if tr and tr.get('selected'):
            sel = tr
    its, c = items(sel.get('content') if sel else d.get('contents'))
    return head, its, c


def resolve(url, hl='uk', gl='UA'):
    try:
        d = innertube('navigation/resolve_url', {'url': url}, hl, gl)
    except Exception:
        return None
    ep = d.get('endpoint', {})
    if 'browseEndpoint' in ep:
        return ('channel', ep['browseEndpoint'].get('browseId'))
    if 'watchEndpoint' in ep:
        return ('video', ep['watchEndpoint'].get('videoId'))
    return None


def video_exists(vid, hl='uk', gl='UA'):
    """True if vid is the ID of a real video (a search for an 11-letter word must stay a search)."""
    try:
        return bool(find1(innertube('next', {'videoId': vid}, hl, gl), 'videoPrimaryInfoRenderer'))
    except Exception:
        return False


def playlist(pid, cont=None, hl='uk', gl='UA'):
    if cont:
        d = innertube('browse', {'continuation': cont}, hl, gl)
        its, c = items(d.get('onResponseReceivedActions') or d)
        return None, its, c
    d = innertube('browse', {'browseId': 'VL' + pid}, hl, gl)
    md = find1(d, 'playlistMetadataRenderer', {})
    ph = find1(d.get('header', {}), 'pageHeaderViewModel', {})
    rows = [txt(p.get('text')) for row in find1(ph, 'metadataRows', []) or [] for p in row.get('metadataParts', [])]
    side = find1(d, 'playlistSidebarPrimaryInfoRenderer', {})
    stats = [txt(s) for s in side.get('stats', [])]
    head = {'id': pid, 'title': md.get('title') or txt(find1(ph, 'title', {})),
            'desc': md.get('description', '') or txt(side.get('description')),
            'meta': [x for x in rows if x] or stats, 'cid': channel_of(ph)}
    its, c = items(d.get('contents'))
    return head, its, c


def _desc_html(ad, vid, esc):
    """attributedDescription -> safe HTML with links and timestamps."""
    s = ad.get('content', '') if ad else ''
    runs = sorted(ad.get('commandRuns', []) if ad else [], key=lambda r: r.get('startIndex', 0))
    out, pos = [], 0
    for r in runs:
        a, n = r.get('startIndex', 0), r.get('length', 0)
        if a < pos:
            continue
        out.append(esc(s[pos:a]))
        label = s[a:a + n]
        cmd = find1(r, 'innertubeCommand', {}) or {}
        we, url = cmd.get('watchEndpoint'), find1(cmd, 'url', '') or ''
        be = cmd.get('browseEndpoint')
        if we and we.get('videoId') == vid and 'startTimeSeconds' in we:
            out.append('<a href="#" class="ts" data-t="%d">%s</a>' % (we['startTimeSeconds'], esc(label)))
        elif we and we.get('videoId'):
            out.append('<a href="/tube/watch?v=%s">%s</a>' % (esc(we['videoId']), esc(label)))
        elif be and be.get('browseId', '').startswith('UC'):
            out.append('<a href="/tube/channel/%s">%s</a>' % (esc(be['browseId']), esc(label)))
        elif be and be.get('browseId', '').startswith('VL'):
            out.append('<a href="/tube/playlist?list=%s">%s</a>' % (esc(be['browseId'][2:]), esc(label)))
        elif url:
            if '/redirect?' in url:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get('q', [''])[0]
                url = q or url
            if url.startswith('/'):
                url = 'https://www.youtube.com' + url
            m = re.match(r'https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?v=|shorts/|live/)|youtu\.be/)([\w-]{11})', url)
            if m:
                out.append('<a href="/tube/watch?v=%s">%s</a>' % (m.group(1), esc(label)))
            elif re.match(r'https?://', url, re.I):
                out.append('<a href="%s" target="_blank" rel="noreferrer">%s</a>' % (esc(url), esc(label)))
            else:            # javascript:, data: etc.: never a link
                out.append(esc(label))
        else:
            out.append(esc(label))
        pos = a + n
    out.append(esc(s[pos:]))
    return ''.join(out)


def video_page(vid, esc, plist=None, hl='uk', gl='UA'):
    b = {'videoId': vid}
    if plist:
        b['playlistId'] = plist
    d = innertube('next', b, hl, gl)
    pri = find1(d, 'videoPrimaryInfoRenderer', {})
    sec = find1(d, 'videoSecondaryInfoRenderer', {})
    own = find1(sec, 'videoOwnerRenderer', {})
    likes = ''
    for bv in find(find1(pri, 'segmentedLikeDislikeButtonViewModel', {}), 'buttonViewModel'):
        if bv.get('iconName') == 'LIKE' and bv.get('title'):
            likes = bv['title']
            break
    v = {'id': vid, 'title': txt(pri.get('title')),
         'views': txt(find1(pri, 'shortViewCount')) or txt(find1(pri, 'viewCount')),
         'date': txt(pri.get('dateText')), 'ago': txt(pri.get('relativeDateText')), 'likes': likes,
         'ch': txt(own.get('title')), 'cid': channel_of(own.get('title') or own), 'chthumb': thumb_url(own.get('thumbnail')),
         'subs': txt(own.get('subscriberCountText')),
         'desc': _desc_html(sec.get('attributedDescription'), vid, esc),
         'live': bool(find1(pri, 'isLive') or 'videoViewCountRenderer' in pri and find1(pri, 'isLive', False))}
    sb = find1(sec, 'subscribeButtonRenderer', {}) or {}
    v['subscribed'] = sb.get('subscribed') if 'subscribed' in sb else find1(d.get('frameworkUpdates', {}), 'subscribed')
    v['liked'] = find1(pri, 'likeStatus') == 'LIKE' 
    # chapters
    ch = []
    for m in find(d.get('engagementPanels', []), 'macroMarkersListItemRenderer'):
        t = find1(m.get('onTap', {}), 'watchEndpoint', {}).get('startTimeSeconds')
        if t is not None:
            ch.append({'t': t, 'title': txt(m.get('title')), 'time': txt(m.get('timeDescription'))})
    seen, v['chapters'] = set(), []
    for c in ch:
        if c['t'] not in seen:
            seen.add(c['t'])
            v['chapters'].append(c)
    # comments
    v['ccount'] = txt(find1(d, 'commentsEntryPointHeaderRenderer', {}).get('commentCount'))
    v['ctoken'] = None
    for sct in find(d.get('contents', {}), 'itemSectionRenderer'):
        if sct.get('sectionIdentifier') == 'comment-item-section':
            v['ctoken'] = find1(sct, 'token')
    # related (secondary results only) and playlist queue
    sr = find1(d.get('contents', {}), 'secondaryResults', {})
    v['related'], v['rcont'] = items(sr)
    v['related'] = [x for x in v['related'] if x['id'] != vid]
    pp = find1(d.get('contents', {}), 'playlist', {})
    v['queue'] = []
    if pp:
        v['qtitle'] = pp.get('title', '')
        v['queue'], _ = items(pp.get('contents', []))
    return v


def related_more(token, hl='uk', gl='UA'):
    d = innertube('next', {'continuation': token}, hl, gl)
    return items(d.get('onResponseReceivedEndpoints') or d)


def comments(token, hl='uk', gl='UA'):
    d = innertube('next', {'continuation': token}, hl, gl)
    pay = {}
    for p in find(d.get('frameworkUpdates', {}), 'commentEntityPayload'):
        pay[p.get('key')] = p
    out, cont = [], None
    acts = d.get('onResponseReceivedEndpoints', [])
    conts = find(acts, 'continuationItems')
    seq = [x for c in conts for x in c]
    for x in seq:
        th = x.get('commentThreadRenderer')
        cvm = (find1(th, 'commentViewModel') if th else x.get('commentViewModel')) or {}
        if 'commentViewModel' in cvm:
            cvm = cvm['commentViewModel']
        if cvm:
            p = pay.get(cvm.get('commentKey'))
            if not p:
                continue
            pr, au, tb = p.get('properties', {}), p.get('author', {}), p.get('toolbar', {})
            rtok = None
            if th and th.get('replies'):
                rtok = find1(th['replies'], 'token')
            out.append({'author': au.get('displayName') or pr.get('authorButtonA11y') or '',
                        'cid': au.get('channelId', ''), 'thumb': au.get('avatarThumbnailUrl', ''),
                        'text': find1(pr, 'content', {}).get('content', '') if isinstance(find1(pr, 'content'), dict) else '',
                        'when': pr.get('publishedTime', ''), 'likes': tb.get('likeCountNotliked', ''),
                        'replies': tb.get('replyCount', ''), 'rtok': rtok,
                        'creator': au.get('isCreator', False), 'pinned': bool(find1(cvm, 'pinnedText'))})
        elif 'continuationItemRenderer' in x:
            cont = find1(x, 'token')
    # "Show more replies" buttons
    if not cont:
        for b in find(acts, 'continuationItemRenderer'):
            cont = find1(b, 'token') or cont
    return out, cont


# ---------------------------------------------------------------- RSS (subscriptions feed)
_rss_cache = Cache(1200, 2000)
NS = {'a': 'http://www.w3.org/2005/Atom', 'yt': 'http://www.youtube.com/xml/schemas/2015',
      'm': 'http://search.yahoo.com/mrss/'}


def rss(cid):
    v = _rss_cache.get(cid)
    if v is not None:
        return v
    out = []
    try:
        root = ET.fromstring(http('https://www.youtube.com/feeds/videos.xml?channel_id=' + cid, timeout=15))
        chname = root.findtext('a:title', '', NS)
        for e in root.findall('a:entry', NS):
            link = e.find('a:link', NS)
            href = link.get('href', '') if link is not None else ''
            st = e.find('m:group/m:community/m:statistics', NS)
            pub = e.findtext('a:published', '', NS)
            try:
                ts = time.mktime(time.strptime(pub[:19], '%Y-%m-%dT%H:%M:%S')) - time.timezone
            except Exception:
                ts = 0
            out.append({'type': 'video', 'id': e.findtext('yt:videoId', '', NS), 'title': e.findtext('a:title', '', NS),
                        'ch': e.findtext('a:author/a:name', chname, NS), 'cid': cid, 'ts': ts,
                        'nviews': int(st.get('views', '0')) if st is not None else 0,
                        'short': '/shorts/' in href, 'dur': '', 'views': '', 'when': ''})
    except Exception:
        return _rss_cache.put(cid, [])  # cached for a while; avoid hammering on errors
    return _rss_cache.put(cid, out)


# ---------------------------------------------------------------- yt-dlp: stream info
_info_cache = Cache(3 * 3600, 300)
_info_locks = {}
_info_glock = threading.Lock()


def stream_info(vid):
    v = _info_cache.get(vid)
    if v is not None:
        return v
    with _info_glock:
        lk = _info_locks.setdefault(vid, threading.Lock())
    with lk:
        v = _info_cache.get(vid)
        if v is not None:
            return v
        import yt_dlp
        opts = {'quiet': True, 'no_warnings': True, 'skip_download': True, 'noplaylist': True,
                'socket_timeout': 20}
        tmp = None
        if logged_in() and getattr(CTX, 'auth', False):
            # a private copy: yt-dlp writes cookies back on exit, parallel extractions must not clash
            fd, tmp = tempfile.mkstemp(suffix='.txt')
            os.close(fd)
            shutil.copyfile(cookies_path(), tmp)
            opts.update(cookiefile=tmp, mark_watched=True)   # also adds the video to the YouTube history
        try:
            with yt_dlp.YoutubeDL(opts) as y:
                info = y.extract_info('https://www.youtube.com/watch?v=' + vid, download=False)
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        keep = {k: info.get(k) for k in ('id', 'title', 'duration', 'is_live', 'live_status', 'formats',
                                         'subtitles', 'automatic_captions', 'language', 'channel', 'channel_id')}
        return _info_cache.put(vid, keep)


def forget_info(vid):
    with _info_cache.lock:
        _info_cache.d.pop(vid, None)


def pick_formats(info, q):
    """(video, audio or None, height). H.264 + AAC only: what iOS plays natively."""
    fs = info.get('formats') or []
    vids = [f for f in fs if (f.get('vcodec') or '').startswith('avc1') and f.get('acodec') in (None, 'none')
            and f.get('protocol') == 'https' and f.get('height') and not f.get('has_drm')]
    auds = [f for f in fs if (f.get('acodec') or '').startswith('mp4a') and f.get('vcodec') in (None, 'none')
            and f.get('protocol') == 'https' and 'drc' not in (f.get('format_id') or '')]
    heights = sorted({f['height'] for f in vids})
    if vids and auds:
        cand = [f for f in vids if f['height'] <= q] or [min(vids, key=lambda f: f['height'])]
        best = max(cand, key=lambda f: (f['height'], -(f.get('fps') or 30) if (f.get('fps') or 30) > 30 else 0, f.get('tbr') or 0))
        # original audio track first, then the default one, then bitrate (140 = 128k AAC)
        def ak(f):
            note = (f.get('format_note') or '').lower()
            return ('original' in note, (f.get('language_preference') or 0), f.get('format_id', '').startswith('140'),
                    f.get('abr') or 0)
        return best, max(auds, key=ak), best['height'], heights
    muxed = [f for f in fs if (f.get('vcodec') or '').startswith('avc1') and (f.get('acodec') or '').startswith('mp4a')
             and f.get('protocol') == 'https']
    if muxed:
        m = max(muxed, key=lambda f: f.get('height') or 0)
        return m, None, m.get('height') or 360, sorted({m.get('height') or 360})
    return None, None, 0, []


def live_hls(info, q):
    """(video playlist format, audio playlist format or None) for a live stream; H.264 + AAC, TS segments."""
    hls = [f for f in info.get('formats') or [] if f.get('protocol') in ('m3u8_native', 'm3u8')]
    vids = sorted([f for f in hls if (f.get('vcodec') or '').startswith('avc1')], key=lambda f: f.get('height') or 0)
    if not vids:
        return None, None
    v = ([f for f in vids if (f.get('height') or 0) <= q] or vids[:1])[-1]
    if (v.get('acodec') or 'none') != 'none':
        return v, None
    auds = [f for f in hls if f.get('vcodec') in (None, 'none')]
    a = max(auds, key=lambda f: f.get('format_id') == '234' and 2 or f.get('format_id') == '233' and 1 or 0) if auds else None
    return v, a


def subtitle_tracks(info, ui_lang):
    out = []
    for kind, src in (('', info.get('subtitles') or {}), ('auto', info.get('automatic_captions') or {})):
        for lang, lst in src.items():
            if lang == 'live_chat':
                continue
            vtt = next((x for x in lst if x.get('ext') == 'vtt'), None)
            if not vtt:
                continue
            if kind == 'auto':
                # automatic captions: the original language only (YouTube rate-limits auto-translations)
                orig = info.get('language') or ''
                has_orig = (orig + '-orig') in src
                if lang != (orig + '-orig' if has_orig else orig):
                    continue
            out.append({'l': lang, 'auto': kind == 'auto', 'name': vtt.get('name') or lang, 'url': vtt['url']})
    return out


# ---------------------------------------------------------------- account features (need cookies)
def account(hl='uk', gl='UA'):
    """{'name', 'handle', 'thumb'} of the signed-in account or None."""
    if not logged_in():
        return None
    try:
        d = innertube('account/account_menu', {}, hl, gl, cache=False, force_auth=True)
    except Exception as e:
        return {'error': str(e)}
    h = find1(d, 'activeAccountHeaderRenderer')
    if not h:
        return {'error': 'not signed in (cookies expired?)'}
    return {'name': txt(h.get('accountName')), 'handle': txt(h.get('channelHandle')),
            'thumb': thumb_url(h.get('accountPhoto'))}


def feed(browse_id, cont=None, hl='uk', gl='UA'):
    """Personal feeds: FEwhat_to_watch (home), FEsubscriptions, FEhistory, VLWL, VLLL, FEchannels, FEplaylist_aggregation."""
    if cont:
        d = innertube('browse', {'continuation': cont}, hl, gl, cache=False)
        return items(d.get('onResponseReceivedActions') or d)
    d = innertube('browse', {'browseId': browse_id}, hl, gl, cache=False)
    return items(d.get('contents'))


def subscribed_channels(hl='uk', gl='UA'):
    out, cont, n = [], None, 0
    while n < 20:
        its, cont = feed('FEchannels', cont, hl, gl)
        out += [x for x in its if x['type'] == 'channel']
        n += 1
        if not cont:
            break
    return out


def act(ep, body):
    d = innertube(ep, body, cache=False)
    clear_cache()
    return d


def subscribe(cid, on):
    return act('subscription/subscribe' if on else 'subscription/unsubscribe', {'channelIds': [cid]})


def like(vid, on):
    return act('like/like' if on else 'like/removelike', {'target': {'videoId': vid}})


def playlist_edit(pid, vid, on):
    a = {'action': 'ACTION_ADD_VIDEO', 'addedVideoId': vid} if on else \
        {'action': 'ACTION_REMOVE_VIDEO_BY_VIDEO_ID', 'removedVideoId': vid}
    return act('browse/edit_playlist', {'playlistId': pid, 'actions': [a]})


def my_playlists(vid, hl='uk', gl='UA'):
    """Own playlists for the "add to playlist" menu: [(id, title, contains_video)]."""
    d = innertube('playlist/get_add_to_playlist', {'videoIds': [vid]}, hl, gl, cache=False)
    out = []
    for r in find(d, 'playlistAddToOptionRenderer'):
        out.append((r.get('playlistId'), txt(r.get('title')), r.get('containsSelectedVideos') == 'ALL'))
    if not out:
        for r in find(d, 'listItemViewModel'):
            pid = find1(r, 'playlistId')
            if pid:
                out.append((pid, txt(r.get('title')), bool(find1(r, 'isSelected', False))))
    return out
