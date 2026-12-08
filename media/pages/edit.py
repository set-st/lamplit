"""The description editor page and its search candidates."""
import json, re
import lib, meta
from texts import T
from ui import P, esc, page, art_url


def cands_json(i):
    c = lib.CANDS.get(i) or {'gen': 0, 'items': [], 'done': True, 'n': 0}
    r = lib.q1('SELECT thumb_t FROM files WHERE id=?', (i,)) if re.match(r'^\w{12}$', i) else None
    return json.dumps({'gen': c['gen'], 'items': list(c['items']), 'done': c['done'], 'n': c['n'],
                       'cur': r['thumb_t'] if r else -1})


def p_edit(h, s, i, qs):
    f = lib.q1('SELECT * FROM files WHERE id=?', (i,))
    if not f:
        return None
    d = meta.form_of(i)
    g = meta.guess(f)
    have = bool(meta.get(i))
    nparts = meta.name_parts(i)
    if not have:                     # an empty form starts from what the file name says
        d.update(kind=g['kind'], title=g['title'] if g['kind'] == 'movie' else '', year=g['year'] or '',
                 show=g['title'] if g['kind'] == 'tv' else '', season=g['season'] or '', episode=g['episode'] or '')
    v = lambda k: esc(str(d.get(k) if d.get(k) is not None else ''))
    people = {p['name']: p['tmdb'] for p in d['cast'] + d['directors'] if p.get('tmdb')}
    tv = d['kind'] == 'tv'
    srch = ('<div class="tbox"><b>%s</b><div class="row" style="margin-top:8px"><div style="-webkit-flex:3;flex:3"><input type="text" id="tq" value="%s"></div>'
            '<div><input type="text" id="ty" value="%s" placeholder="%s"></div></div>'
            '<p><a class="btn red" href="#" id="tgo">%s</a></p><p class="muted" id="tst"></p><div id="tres"></div></div>') % (
        T(s, 'tmdb_h'), esc(g['title']), g['year'] or '', T(s, 'f_year'), T(s, 'tmdb_find')) if meta.key() else \
        '<p class="tbox muted">%s <a href="%ssettings">%s</a></p>' % (T(s, 'tmdb_nokey'), P, T(s, 'settings'))
    body = ('<div class="crumbs"><a href="%swatch/%s">%s</a> / <b>%s</b></div>'
            '<form class="ed" method="post" action="%sapi/meta_save"><input type="hidden" name="id" value="%s">%s'
            '<input type="hidden" name="tmdb" id="m_tmdb" value="%s"><input type="hidden" name="people" id="m_people" value="%s">'
            '<input type="hidden" name="poster" id="m_poster" value="%s"><input type="hidden" name="backdrop" id="m_backdrop" value="%s">'
            '<p class="muted" style="margin:0">%s</p>%s'
            '<label>%s</label><div class="artp" id="artp"></div>'
            '<label>%s</label><select class="btn" name="kind" id="m_kind"><option value="movie"%s>%s</option><option value="tv"%s>%s</option></select>'
            '<div id="tvf"%s><div class="row"><div><label>%s</label><input type="text" name="show" id="m_show" value="%s"></div></div>'
            '<div class="row"><div><label>%s</label><input type="text" name="season" id="m_season" value="%s"></div>'
            '<div><label>%s</label><input type="text" name="episode" id="m_episode" value="%s"></div></div>'
            '<label>%s</label><input type="text" name="ep_title" id="m_ep_title" value="%s"></div>'
            '<div class="row"><div style="-webkit-flex:3;flex:3"><label>%s</label><input type="text" name="title" id="m_title" value="%s"></div>'
            '<div><label>%s</label><input type="text" name="year" id="m_year" value="%s"></div></div>'
            '<label>%s</label><input type="text" name="otitle" id="m_otitle" value="%s">'
            '<label>%s</label><input type="text" name="genres" id="m_genres" value="%s">'
            '<label>%s</label><textarea name="overview" id="m_overview" rows="5">%s</textarea>'
            '<label>%s</label><input type="text" name="directors" id="m_directors" value="%s">'
            '<label>%s</label><textarea name="cast" id="m_cast" rows="8">%s</textarea>'
            '<label id="sall"%s><input type="checkbox" name="series" value="1"%s> %s</label>%s'
            '<p style="margin-top:14px"><button class="btn red">%s</button> <a class="btn" href="%swatch/%s">%s</a></p></form>') % (
        P, i, esc(meta.display_title(f)), T(s, 'edit_meta'), P, i, '<input type="hidden" name="nm" value="1">' if qs.get('nm') == '1' else '', d['tmdb'] or '', esc(json.dumps(people, ensure_ascii=False)),
        esc(d.get('poster') or ''), esc(d.get('backdrop') or ''), esc(f['path']), srch, T(s, 'art'),
        T(s, 'f_kind'), '' if tv else ' selected', T(s, 'k_movie'), ' selected' if tv else '', T(s, 'k_tv'),
        '' if tv else ' style="display:none"', T(s, 'f_show'), v('show'), T(s, 'f_season'), v('season'), T(s, 'f_episode'), v('episode'),
        T(s, 'f_ep_title'), v('ep_title'),
        T(s, 'f_title'), v('title'), T(s, 'f_year'), v('year'), T(s, 'f_otitle'), v('otitle'),
        T(s, 'f_genres'), esc(', '.join(d['genres'])), T(s, 'f_overview'), v('overview'),
        T(s, 'f_directors'), esc(', '.join(p['name'] for p in d['directors'])),
        T(s, 'f_cast'), esc('\n'.join(p['name'] + ((' — ' + p['role']) if p.get('role') else '') for p in d['cast'])),
        '' if tv else ' style="display:none"', '' if have else ' checked', T(s, 'series_all'),
        ('<label id="pall"%s><input type="checkbox" name="parts" value="1"%s> %s</label>' % (
            ' style="display:none"' if tv else '', '' if have else ' checked', T(s, 'parts_all') % len(nparts))) if nparts else '',
        T(s, 'save'), P, i, T(s, 'cancel'))
    if have:
        body += ('<form class="ed" method="post" action="%sapi/meta_del"><input type="hidden" name="id" value="%s">'
                 '<button class="btn" onclick="return confirm(\'%s\')">%s</button></form>') % (P, i, esc(T(s, 'meta_del_q')), T(s, 'meta_del'))
    js = r'''<script>(function(){var M=window.M$,D=window.D;function $(i){return M.$(i)}
function art(){var p=$('m_poster').value,b=$('m_backdrop').value,h='';
 if(p)h+='<img src="'+(D.art[p]||D.img+'w154'+p)+'" alt="">';if(b)h+='<img src="'+(D.art[b]||D.img+'w300'+b)+'" alt="">';
 $('artp').innerHTML=h?h+'<br><a class="btn" href="#" id="artrm">'+D.t.art_rm+'</a>':'<span class="muted">'+D.t.art_none+'</span>';
 var r=$('artrm');if(r)r.onclick=function(e){e.preventDefault();$('m_poster').value='';$('m_backdrop').value='';art()}}
art();
var kd=$('m_kind');function kshow(){var tv=kd.value=='tv';$('tvf').style.display=tv?'':'none';$('sall').style.display=tv?'':'none';if($('pall'))$('pall').style.display=tv?'none':''}kd.onchange=kshow;
function put(k,v){var e=$('m_'+k);if(e)e.value=(v===null||v===undefined)?'':v}
function fill(d){kd.value=d.kind;kshow();put('tmdb',d.tmdb);put('title',d.title);put('otitle',d.otitle);put('year',d.year||'');
 put('genres',(d.genres||[]).join(', '));put('overview',d.overview);if(d.kind=='tv'){put('show',d.show);if(d.ep_title)put('ep_title',d.ep_title)}
 var ppl={},c=[],i;for(i=0;i<d.cast.length;i++){c.push(d.cast[i].name+(d.cast[i].role?' — '+d.cast[i].role:''));ppl[d.cast[i].name]=d.cast[i].tmdb}
 var ds=[];for(i=0;i<d.directors.length;i++){ds.push(d.directors[i].name);ppl[d.directors[i].name]=d.directors[i].tmdb}
 put('cast',c.join('\n'));put('directors',ds.join(', '));put('people',JSON.stringify(ppl));put('poster',d.poster||'');put('backdrop',d.backdrop||'');art()}
function esc(t){var e=document.createElement('div');e.appendChild(document.createTextNode(t||''));return e.innerHTML}
var go=$('tgo'),st=$('tst'),res=$('tres'),found=[];
if(go)go.onclick=function(e){e.preventDefault();st.innerHTML='…';res.innerHTML='';
 M.xhr('GET',D.P+'api/tmdb_search?q='+encodeURIComponent($('tq').value)+'&y='+encodeURIComponent($('ty').value)+'&k='+kd.value,null,function(code,t){
  var r={};try{r=JSON.parse(t)}catch(x){}if(code!=200){st.innerHTML=D.t.tmdb_err+': '+esc(r.err||code);return}
  found=r.items||[];if(!found.length){st.innerHTML=D.t.tmdb_none;return}st.innerHTML=D.t.tmdb_pick;var h='';
  for(var i=0;i<found.length;i++){var x=found[i];h+='<div class="r" data-i="'+i+'">'+(x.poster?'<img src="'+x.poster+'" alt="">':'<i class="np"></i>')+
   '<div><b>'+esc(x.title)+'</b>'+(x.year?' ('+x.year+')':'')+'<small>'+(x.kind=='tv'?D.t.k_tv_s:D.t.k_movie)+(x.otitle&&x.otitle!=x.title?' · '+esc(x.otitle):'')+'</small><small>'+esc(x.overview)+'</small></div></div>'}
  res.innerHTML=h})};
if(res)res.onclick=function(e){var n=e.target;while(n&&n!=res&&!n.getAttribute('data-i'))n=n.parentNode;if(!n||n==res)return;
 var x=found[+n.getAttribute('data-i')];st.innerHTML='…';
 M.xhr('GET',D.P+'api/tmdb_get?k='+x.kind+'&id='+x.id+'&s='+encodeURIComponent($('m_season').value)+'&e='+encodeURIComponent($('m_episode').value),null,function(code,t){
  var r={};try{r=JSON.parse(t)}catch(y){}if(code!=200){st.innerHTML=D.t.tmdb_err+': '+esc(r.err||code);return}
  fill(r);res.innerHTML='';st.innerHTML=D.t.tmdb_filled;window.scrollTo(0,$('m_kind').getBoundingClientRect().top+window.pageYOffset-80)})};
})();</script>'''
    data = {'t': {k: T(s, k) for k in ('tmdb_err', 'tmdb_none', 'tmdb_pick', 'tmdb_filled', 'k_movie', 'art_rm', 'art_none')} | {'k_tv_s': T(s, 'series')},
            'img': 'https://image.tmdb.org/t/p/',
            'art': {d.get(k): art_url(k, d.get(k)) for k in ('poster', 'backdrop') if art_url(k, d.get(k))}}
    return page(s, T(s, 'edit_meta'), body, data=data, scripts=js)
