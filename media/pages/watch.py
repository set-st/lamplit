"""The watch page: the player, versions, files info, the description block, siblings, shared previews."""
import json, os, shutil, urllib.parse
import colls, lib, meta, people, play, web
from texts import T
from ui import P, esc, fmt_dur, human_size, ago, POS, page, res_label, part_title, crumbs, art_url
from pages.collections import coll_form


def share_thumb(i):
    """A preview chosen for one copy of a movie goes to its other copies too (the same part of each): they are one
    movie and show one picture."""
    vs = meta.versions(i)
    me = next((u for u in vs if i in u), None)
    r = lib.q1('SELECT thumb, thumb_t FROM files WHERE id=?', (i,))
    if len(vs) < 2 or not me or not r or r['thumb'] != 1:
        return 0
    k, n = me.index(i), 0
    for u in vs:
        if u is me or len(u) != len(me):
            continue
        try:
            os.makedirs(os.path.dirname(lib.thumb_path(u[k])), exist_ok=True)
            shutil.copyfile(lib.thumb_path(i), lib.thumb_path(u[k]) + '.tmp')
            os.replace(lib.thumb_path(u[k]) + '.tmp', lib.thumb_path(u[k]))
        except OSError:
            continue
        lib.ex("UPDATE files SET thumb=1, thumb_t=?, err='' WHERE id=?", (r['thumb_t'], u[k]))
        n += 1
    return n


def codec_mime(f):
    """MIME type with codecs for canPlayType(), or '' when no browser plays this container."""
    ext = os.path.splitext(f['name'])[1].lower()
    vc, ac, prof = f['vcodec'], f['acodec'], (f['vprof'] or '').lower()
    if vc == 'h264':
        v = 'avc1.640028' if 'high' in prof else ('avc1.4d401f' if 'main' in prof else 'avc1.42e01e')
        if '10' in (f['pixfmt'] or ''):
            v = 'avc1.6e0028'
    elif vc == 'hevc':
        v = 'hvc1.2.4.L123.B0' if '10' in prof or '10' in (f['pixfmt'] or '') else 'hvc1.1.6.L123.B0'
    elif vc in ('vp8', 'vp9'):
        v = vc if vc == 'vp8' else 'vp09.00.10.08'
    elif vc == 'av1':
        v = 'av01.0.08M.08'
    else:
        return ''
    a = {'aac': 'mp4a.40.2', 'mp3': 'mp4a.69', 'ac3': 'ac-3', 'eac3': 'ec-3', 'opus': 'opus', 'vorbis': 'vorbis', 'flac': 'flac'}.get(ac, '')
    if ac and not a:
        return ''
    if ext in ('.mp4', '.m4v', '.mov'):
        base = 'video/mp4'
    elif ext == '.webm':
        base = 'video/webm'
    elif ext == '.mkv':
        base = 'video/x-matroska' if vc in ('h264', 'hevc') else 'video/webm'
    else:
        return ''
    return '%s; codecs="%s"' % (base, ','.join(x for x in (v, a) if x))


def ensure_probed(f):
    """A file opened before the background analysis reached it: analyse it now."""
    if f and f['probed'] in (0, 3):
        lib.probe_one(f['path'])
        f = lib.q1('SELECT * FROM files WHERE id=?', (f['id'],))
    return f


def siblings(f):
    """Previous and next for the buttons and autoplay: a movie in several files goes through its parts (and stops after
    the last), an episode through its series in season/episode order, across season folders; anything else through
    its folder."""
    m = meta.get(f['id'])
    ids = None
    if m and m['kind'] == 'movie':
        pts = meta.parts(f['id'])
        if len(pts) > 1:
            ids = pts
    elif m and m['kind'] == 'tv':
        key = meta.key_of(f['id'], m)
        eps = [x for x, mx in list(meta.CACHE.items()) if mx['kind'] == 'tv' and meta.key_of(x, mx) == key]
        if len(eps) > 1:
            rows = {r['id']: r for r in lib.q('SELECT id, dir, name FROM files WHERE id IN (%s)' % ','.join('?' * len(eps)), eps)}
            known = all(meta.CACHE[x]['episode'] for x in rows)
            ids = sorted(rows, key=lambda x: ((meta.CACHE[x]['season'], meta.CACHE[x]['episode']) if known else (0, 0),
                                              lib.natkey(rows[x]['dir'] + '/' + rows[x]['name'])))
    if not ids or f['id'] not in ids:
        ids = [x['id'] for x in sorted(lib.q('SELECT id,name FROM files WHERE dir=?', (f['dir'],)), key=lambda x: lib.natkey(x['name']))]
    i = ids.index(f['id']) if f['id'] in ids else -1
    return (ids[i - 1] if i > 0 else None), (ids[i + 1] if 0 <= i < len(ids) - 1 else None)


def version_sel(s, f):
    """Several copies of one movie (1080p and 720p, another folder): pick which one to watch, from the same moment."""
    vs = meta.versions(f['id'])
    if len(vs) < 2:
        return ''
    fs = {r['id']: r for r in lib.q('SELECT id, dir, h, w, size, vcodec FROM files WHERE id IN (%s)' % ','.join('?' * sum(len(u) for u in vs)),
                                    [x for u in vs for x in u])}
    opts = ''
    for u in vs:
        r = fs.get(u[0])
        if not r:
            continue
        lbl = ' · '.join(x for x in (res_label(r) or '?', (r['vcodec'] or '').upper(), human_size(sum((fs[x]['size'] or 0) for x in u if x in fs)),
                                      T(s, 'n_parts') % len(u) if len(u) > 1 else '', lib.dir_title(r['dir'].rsplit('/', 1)[-1])) if x)
        opts += '<option value="%s"%s>%s</option>' % (u[0], ' selected' if f['id'] in u else '', esc(lbl))
    return ('<select class="btn" id="vsel" title="%s" onchange="var v=document.getElementById(\'v\');'
            'location.href=D.P+\'watch/\'+this.value+\'?t=\'+Math.floor(v&&v.currentTime||D.pos||0)">%s</select>') % (T(s, 'version'), opts)


def meta_block(s, f):
    """Year, genres, overview, directors and cast under the title of the watch page."""
    m = meta.get(f['id'])
    if not m:
        return ''
    ln = []
    if m['kind'] == 'tv' and m['show']:
        ln.append('%s: <b>%s</b>' % (T(s, 'series'), esc(m['show'])))
    if m['year']:
        ln.append('<a href="%scatalog?y=%d">%d</a>' % (P, m['year'], m['year']))
    if m['otitle'] and m['otitle'] not in (m['title'], m['show']):
        ln.append(esc(m['otitle']))
    if m['genres']:
        ln.append(', '.join('<a href="%sgenre/%s">%s</a>' % (P, urllib.parse.quote(g), esc(g)) for g in m['genres']))
    if m['tmdb']:
        ln.append('<a href="https://www.themoviedb.org/%s/%d" target="_blank" rel="noopener">TMDB</a>' % ('tv' if m['kind'] == 'tv' else 'movie', m['tmdb']))
    cr = meta.credits(f['id'])
    dirs = [c for c in cr if c['job'] == 'director']
    cast = [c for c in cr if c['job'] == 'cast']
    out = '<div class="meta"><div class="ln">%s</div>' % ' · '.join(ln)
    pst = art_url('poster', m.get('poster'))
    bdr = art_url('backdrop', m.get('backdrop'))
    if m['overview']:
        out += '<p class="ov">%s</p>' % esc(m['overview'])
    if dirs:
        out += '<div class="ln">%s: %s</div>' % (T(s, 'creators' if m['kind'] == 'tv' else 'directors'), ', '.join(
            '<a href="%sperson/%d">%s</a>' % (P, c['id'], esc(c['name'])) for c in dirs))
    pts = meta.parts(f['id']) if m['kind'] == 'movie' else []
    if len(pts) > 1:
        out += '<div class="ln">%s: <span class="chips pts">%s</span></div>' % (T(s, 'parts'), ''.join(
            '<a href="%swatch/%s"%s>%d</a>' % (P, x, ' class="on"' if x == f['id'] else '', k + 1) for k, x in enumerate(pts)))
    cs = colls.of_key(meta.key_of(f['id'], m))
    if cs:
        out += '<div class="ln">%s: %s</div>' % (T(s, 'colls'), ', '.join('<a href="%scoll/%d">%s</a>' % (P, c['id'], esc(c['name'])) for c in cs))
    if cast:
        tr = people.roles_in([c['role'] for c in cast if c['role']], s['lg'])    # character names in the interface language
        out += '<div class="ln" style="margin-top:6px">%s:</div><div class="chips">%s</div>' % (T(s, 'cast'), ''.join(
            '<a href="%sperson/%d">%s%s</a>' % (P, c['id'], esc(c['name']), ('<small>%s</small>' % esc(tr.get(c['role'], c['role']))) if c['role'] else '')
            for c in cast))
    out += '</div>'
    if pst or bdr:
        out = '<div class="hero"%s><div class="sh">%s%s</div></div>' % (
            (' style="background-image:url(%s)"' % bdr) if bdr else '', ('<img class="pst" src="%s" alt="">' % pst) if pst else '', out)
    return out


def file_line(f):
    """Size, length, picture and sound of a file, one line."""
    return ' · '.join(x for x in (human_size(f['size']), fmt_dur(f['dur']) if f['dur'] else '',
                                   esc('%dx%d %s' % (f['w'], f['h'], (f['vcodec'] or '').upper())) if f['w'] else esc(f['vcodec'] or ''),
                                   esc((f['acodec'] or '').upper())) if x)


def files_info(s, f, pos):
    """Under the player: the file, or every file of the movie (all its copies and parts), each with its details;
    the one playing is marked, the others open with a tap."""
    seen = (' · %s %s' % (T(s, 'watched'), ago(s, pos['t']))) if pos.get('w') and pos.get('t') else ''
    vs = meta.versions(f['id'])
    allf = [x for u in vs for x in u]
    if len(allf) < 2:
        return '<div class="info"><b>%s:</b> %s<br>%s%s</div>' % (T(s, 'file'), esc(f['path']), file_line(f), seen)
    rows = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(allf)), allf)}
    out = ''
    for n, u in enumerate(vs, 1):
        for k, x in enumerate(u, 1):
            r = rows.get(x)
            if not r:
                continue
            lab = ' · '.join(y for y in (T(s, 'version') + ' %d' % n if len(vs) > 1 else '', T(s, 'part_t') % k if len(u) > 1 else '',
                                         res_label(r) or '') if y)
            cur = x == f['id']
            out += '<div class="fl%s"><b>%s</b>%s<br>%s<br>%s%s</div>' % (
                ' cur' if cur else '', esc(lab), (' · <span class="cv">&#9654; %s</span>' % T(s, 'now_t')) if cur else '',
                esc(r['path']) if cur else '<a href="%swatch/%s">%s</a>' % (P, x, esc(r['path'])), file_line(r), seen if cur else '')
    return '<div class="info"><b>%s: %d</b>%s</div>' % (T(s, 'files_c'), len(allf), out)


def p_watch(h, s, i, qs):
    f = lib.q1('SELECT * FROM files WHERE id=?', (i,))
    if not f:
        return None
    f = ensure_probed(f)
    tr = json.loads(f['tracks'] or '{}')
    audio, subs = tr.get('audio') or [], tr.get('subs') or []
    a0 = next((x['i'] for x in audio if x.get('def')), 0)
    qsl = play.qualities(f)
    pos = POS().get(f['id']) or {}
    start = 0 if pos.get('w') else pos.get('p', 0)
    if (qs.get('t') or '').isdigit():        # switched here from another version of the movie: go on from there
        start = int(qs['t'])
    prev, nxt = siblings(f)
    title = part_title(s, f)
    mime = codec_mime(f)

    def lbl(x):
        return ' · '.join(y for y in ((x.get('lang') or '').upper(), x.get('title') or '', x.get('codec', '').upper(),
                                       ('%sch' % x['ch']) if x.get('ch') else '') if y)
    qopts = '<option value="orig">%s</option>' % T(s, 'orig') + ''.join('<option value="%d">%dp</option>' % (x, x) for x in qsl)
    asel = ('<select class="btn" id="asel" title="%s">%s</select>' % (T(s, 'audio'), ''.join(
        '<option value="%d"%s>%s %d: %s</option>' % (x['i'], ' selected' if x['i'] == a0 else '', T(s, 'audio'), x['i'] + 1, esc(lbl(x)))
        for x in audio))) if len(audio) > 1 else ''
    sopts = [(x['key'], x['label']) for x in play.external_subs(f)]
    sopts += [('e%d' % x['i'], lbl(x) or ('#%d' % (x['i'] + 1))) for x in subs if x['codec'] in play.TEXT_SUBS]
    csel = ('<select class="btn" id="csel"><option value="">%s: %s</option>%s</select>' % (T(s, 'subs'), T(s, 'off'), ''.join(
        '<option value="%s">%s</option>' % (esc(k), esc(l)) for k, l in sopts))) if sopts else ''
    info = files_info(s, f, pos)
    navb = ''.join(x for x in (
        '<a class="btn" href="%swatch/%s">&#9664; %s</a>' % (P, prev, T(s, 'prev')) if prev else '',
        '<a class="btn" href="%swatch/%s">%s &#9654;</a>' % (P, nxt, T(s, 'next')) if nxt else '',
        '<label class="btn"><input type="checkbox" id="ap"%s> %s</label>' % (' checked' if s['ap'] == '1' else '', T(s, 'autoplay')) if nxt else '',
        '<a class="btn" href="#" id="wbtn" data-w="%d">%s</a>' % (0 if pos.get('w') else 1, T(s, 'mark_u') if pos.get('w') else T(s, 'mark_w')),
        '<a class="btn" href="#" id="thpick">%s</a><a class="btn rth" href="#" data-m="here">%s</a>' % (T(s, 'th_pick'), T(s, 'th_here')),
        '<a class="btn" href="%sedit/%s">&#9998; %s</a>' % (P, f['id'], T(s, 'edit_meta')),
        ('<a class="btn" href="#" id="cbtn" onclick="var x=document.getElementById(\'cfrm\');x.style.display=x.style.display==\'none\'?\'block\':\'none\';return false">+ %s</a>'
         % T(s, 'coll_add')) if meta.get(f['id']) else ''))
    fname = urllib.parse.quote(f['name'])
    body = ('<div id="wt"><div id="pw"><video id="v" controls preload="none" webkit-playsinline playsinline poster="%s"></video>'
            '<div id="pmsg"></div><div id="pwait"></div><div id="pres"></div><a id="pbig" href="#"><i></i></a></div>%s<h1>%s</h1>'
            '<div class="tools">%s<select class="btn" id="qsel" title="%s">%s</select>%s%s</div>'
            '<div class="tools"><a class="btn red" id="xpl" href="%sm3u/%s.m3u">&#9654; %s</a>'
            '<a class="btn" id="xcmp" href="#" title="%s">&#9654; %s</a>''<a class="btn" id="xvlc" href="#">%s</a><a class="btn" id="xlink" href="#">%s</a>'
            '<a class="btn" href="%sf/%s/%s?dl=1" download>&#8595; %s</a></div>'
            '%s%s<div class="tools nav2">%s</div>%s%s</div>') % (
        (P + 'th/%s.jpg' % f['id']) if f['thumb'] == 1 else '', crumbs(s, f['dir'], True), esc(title),
        version_sel(s, f), T(s, 'quality'), qopts, asel, csel, P, f['id'], T(s, 'ext_player'), T(s, 'ext_cmp_t'), T(s, 'ext_cmp'), T(s, 'vlc'), T(s, 'link'), P, f['id'], fname,
        T(s, 'download'), ('<p style="color:#3ea6ff;margin:8px 0">%s</p>' % esc(qs['msg'])) if qs.get('msg') else '', meta_block(s, f), navb, coll_form(s, f), info)
    wjs = r'''<script>(function(){var b=M$.$('wbtn');if(b)b.onclick=function(e){e.preventDefault();var w=b.getAttribute('data-w');
M$.xhr('POST',D.P+'api/watched',M$.enc({id:D.id,w:w,d:Math.floor(D.dur||0)}),function(){location.reload()})};
/* regenerate the preview: other frames, or exactly the frame on screen */
var bs=document.querySelectorAll('.rth');for(var i=0;i<bs.length;i++)bs[i].onclick=function(e){e.preventDefault();var b=this;if(b.getAttribute('data-busy'))return;
 var v=M$.$('v'),o={id:D.id};if(b.getAttribute('data-m')=='here')o.t=(v.currentTime||0).toFixed(2);
 var old=b.innerHTML;b.setAttribute('data-busy','1');b.innerHTML='…';
 M$.xhr('POST',D.P+'api/rethumb',M$.enc(o),function(st,t){b.removeAttribute('data-busy');var r={};try{r=JSON.parse(t)}catch(x){}
  if(st!=200){b.innerHTML='!';setTimeout(function(){b.innerHTML=old},2000);return}
  var u=D.P+'th/'+D.id+'.jpg?v='+r.v;if(v.paused&&!v.currentTime)v.poster=u;
  var pv=M$.$('thv');if(!pv){pv=document.createElement('div');pv.id='thv';b.parentNode.parentNode.insertBefore(pv,b.parentNode.nextSibling)}
  pv.innerHTML='<p class="muted" style="margin:6px 0">'+D.t.th_done+'</p><img src="'+u+'" style="width:240px;max-width:100%;border-radius:8px">';
  b.innerHTML=old})}
/* preview picker: frames spread over the video appear as they are grabbed; a tap makes one the preview */
function tm(x){x=Math.floor(x);var h=Math.floor(x/3600),m=Math.floor(x/60)%60,s=x%60;return (h?h+':'+(m<10?'0':''):'')+m+':'+(s<10?'0':'')+s}
var pk=M$.$('thpick'),box=null,pT=null,gen=0;
function shut(){clearTimeout(pT);if(box){box.parentNode.removeChild(box);box=null}}
function draw(r){if(!box||r.gen<gen)return;var g=box.querySelector('.g');if(r.gen!=gen)g.innerHTML='';gen=r.gen;
 for(var i=0;i<r.items.length;i++){var it=r.items[i];if(box.querySelector('.c[data-k="'+it.k+'"]'))continue;
  var c=document.createElement('div');c.className='c'+(Math.abs(it.t-r.cur)<0.05?' cur':'');c.setAttribute('data-k',it.k);
  c.innerHTML='<i><img src="'+D.P+'thc/'+D.id+'/'+r.gen+'-'+it.k+'.jpg"></i><span>'+tm(it.t)+'</span>';
  var nx=null,cs=g.childNodes;for(var j=0;j<cs.length;j++)if(+cs[j].getAttribute('data-k')>it.k){nx=cs[j];break}
  g.insertBefore(c,nx)}
 box.querySelector('.st').innerHTML=r.done?'':D.t.th_wait+' '+r.items.length+' / '+r.n;
 if(!r.done)pT=setTimeout(poll,1200)}
function poll(){M$.xhr('GET',D.P+'api/cands?id='+D.id,null,function(st,t){if(st==200)try{draw(JSON.parse(t))}catch(x){}})}
function start(more){clearTimeout(pT);M$.xhr('POST',D.P+'api/cands',M$.enc({id:D.id,more:more?1:0}),function(st,t){if(st==200)try{draw(JSON.parse(t))}catch(x){}})}
if(pk)pk.onclick=function(e){e.preventDefault();shut();gen=0;box=document.createElement('div');box.id='thp';
 box.innerHTML='<div class="bx"><a href="#" class="x">&times;</a><h4>'+D.t.th_pick_h+'</h4><div class="g"></div><p class="muted st"></p>'+
  '<div class="ft"><a class="btn" href="#" id="thmore">'+D.t.th_more+'</a></div></div>';
 document.body.appendChild(box);start(false);
 box.onclick=function(e){var n=e.target;if(n==box||n.className=='x'){e.preventDefault();shut();return}
  if(n.id=='thmore'){e.preventDefault();box.querySelector('.g').innerHTML='';start(true);return}
  var c=M$.closest(n,'c');if(!c||c.className.indexOf('busy')>=0)return;c.className+=' busy';
  M$.xhr('POST',D.P+'api/pick',M$.enc({id:D.id,gen:gen,k:c.getAttribute('data-k')}),function(st,t){var r={};try{r=JSON.parse(t)}catch(x){}
   if(st!=200){c.className=c.className.replace(' busy','');return}
   var u=D.P+'th/'+D.id+'.jpg?v='+r.v,v=M$.$('v');if(v.paused&&!v.currentTime)v.poster=u;shut();
   var pv=M$.$('thv');if(!pv){pv=document.createElement('div');pv.id='thv';pk.parentNode.parentNode.insertBefore(pv,pk.parentNode.nextSibling)}
   pv.innerHTML='<p class="muted" style="margin:6px 0">'+D.t.th_done+'</p><img src="'+u+'" style="width:240px;max-width:100%;border-radius:8px">'})}}
})();</script>'''
    data = {'id': f['id'], 'name': f['name'], 'title': title, 'dur': f['dur'], 'qs': qsl, 'a': a0, 'mime': mime,
            'ac': [x.get('codec') or '' for x in (json.loads(f['tracks'] or '{}').get('audio') or [])],
            'pref': s['q'], 'pos': start if start > 5 else 0, 'next': nxt, 'prev': prev, 'autoplay': qs.get('play') == '1',
            't': {k: T(s, k) for k in ('prep', 'loading', 'err', 'retry', 'orig_fail', 'orig_no', 'th_done', 'th_pick_h', 'th_more', 'th_wait', 'resume')} | {'copy': T(s, 'copy_hint')}}
    return page(s, title, body, data=data, scripts='<script src="%s"></script>%s' % (web.static_url('player.js'), wjs))
