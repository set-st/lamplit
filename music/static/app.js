/* Music: the player and the page swapping. ES5 only (iOS 8 Safari).
   - Links inside /music/ swap only #main (XHR with X-Pjax, history.pushState), so the <audio> keeps playing.
   - The queue (tracks, the play order, shuffle, repeat, the position) lives in localStorage and survives reloads.
   - A track list (.tl) carries its tracks in data-q; a tap on a row plays the list from that row. */
(function(){
var P=D.P,T=D.T,au=document.getElementById('au');
function $(id){return document.getElementById(id)}
function xhr(m,u,body,cb,sync){var x=new XMLHttpRequest();x.open(m,u,!sync);
 if(body)x.setRequestHeader('Content-Type','application/x-www-form-urlencoded');
 if(m=='GET'&&u.indexOf('frag=1')<0&&u.indexOf('/api/')<0)x.setRequestHeader('X-Pjax','1');
 x.onreadystatechange=function(){if(x.readyState==4)cb(x.status,x.responseText)};x.send(body||null);return x}
function esc(s){return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;')}
function closest(n,cls,stop){while(n&&n!=stop&&n!=document){if(n.className&&(' '+n.className+' ').indexOf(' '+cls+' ')>=0)return n;n=n.parentNode}return null}
function hasCls(n,c){return (' '+n.className+' ').indexOf(' '+c+' ')>=0}
function setCls(n,c,on){if(!n)return;var h=hasCls(n,c);if(on&&!h)n.className=(n.className+' '+c).replace(/^ /,'');
 else if(!on&&h)n.className=(' '+n.className+' ').replace(' '+c+' ',' ').replace(/^ +| +$/g,'')}
function fmt(s){s=Math.max(0,Math.floor(s||0));var m=Math.floor(s/60);return m+':'+(s%60<10?'0':'')+s%60}
function store(k,v){try{localStorage[k]=JSON.stringify(v)}catch(e){}}
function load(k){try{return JSON.parse(localStorage[k]||'null')}catch(e){return null}}

/* ================================================================ the queue */
var QK='mq-'+D.U,Q=load(QK)||load('mq')||{list:[],order:[],pos:0,shuf:false,rep:0,t:0};   /* per profile */
var canFlac=!!(au.canPlayType&&au.canPlayType('audio/flac').replace(/no/,''));
function cur(){return Q.list[Q.order[Q.pos]]}
function save(){Q.t=au.currentTime||Q.t||0;store(QK,Q)}
function shuffled(n,first){var a=[],i;for(i=0;i<n;i++)if(i!==first)a.push(i);
 for(i=a.length-1;i>0;i--){var j=Math.floor(Math.random()*(i+1)),x=a[i];a[i]=a[j];a[j]=x}
 if(first!=null&&first>=0)a.unshift(first);return a}
function order(start){var o=[];if(Q.shuf)return shuffled(Q.list.length,start);for(var i=0;i<Q.list.length;i++)o.push(i);return o}
function playList(list,start,shuf){if(!list||!list.length)return;Q.list=list;Q.shuf=!!shuf;
 if(shuf){Q.order=shuffled(list.length,start==null?-1:start);Q.pos=0}else{Q.order=order();Q.pos=start||0}
 Q.t=0;go(true)}
function src(t){return P+'stream/'+t.i+(t.x==2||(t.x==1&&!canFlac)?'?mp3=1':'')}
var reported='',errs=0;
function go(play){var t=cur();if(!t)return;reported='';
 au.src=src(t);if(play){var p=au.play();if(p&&p.catch)p.catch(function(){})}
 show();lyrics(null);save()}
function next(auto){if(!Q.list.length)return;
 if(auto&&Q.rep==2){au.currentTime=0;au.play();return}
 if(Q.pos<Q.order.length-1)Q.pos++;else if(Q.rep==1||!auto)Q.pos=0;else{au.pause();Q.pos=0;Q.t=0;go(false);return}
 Q.t=0;go(true)}
function prev(){if(au.currentTime>4){au.currentTime=0;return}if(Q.pos>0)Q.pos--;Q.t=0;go(true)}
function toggle(){if(!cur())return;if(au.paused){var p=au.play();if(p&&p.catch)p.catch(function(){})}else au.pause()}
function insertNext(t){if(!Q.list.length){playList([t],0);return}Q.list.push(t);Q.order.splice(Q.pos+1,0,Q.list.length-1);save();queueView()}
function append(t){if(!Q.list.length){playList([t],0);return}Q.list.push(t);Q.order.push(Q.list.length-1);save();queueView()}
window.M$={play:playList};

/* ================================================================ the bar and the now-playing view */
function coverOf(t,big){return P+'art/al/'+t.b+(big?'':'_s')+'.jpg'}
function setImg(img,u){img.onerror=function(){img.onerror=null;img.src='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect width="24" height="24" fill="#333"/><path fill="#777" d="M12 6v7.55A3 3 0 1 0 13.5 16V9h3V6z"/></svg>')};img.src=u}
function show(){var t=cur();setCls($('pl'),'off',!t);if(!t)return;
 setImg($('pcov').firstChild,coverOf(t));$('pnow').firstChild.innerHTML=esc(t.t);$('pnow').lastChild.innerHTML=esc(t.a);
 setImg($('npart').firstChild,coverOf(t,true));$('npt').firstChild.innerHTML=esc(t.t);var a=$('npa');a.innerHTML=esc(t.a+(t.l?' · '+t.l:''));
 a.href=t.b?P+'album/'+t.b:'#';document.title=t.t+' · '+t.a;marks();modes();queueView();
 if(navigator.mediaSession&&window.MediaMetadata){try{navigator.mediaSession.metadata=new MediaMetadata({title:t.t,artist:t.a,album:t.l,
  artwork:[{src:location.protocol+'//'+location.host+coverOf(t,true),sizes:'600x600',type:'image/jpeg'}]})}catch(e){}}}
function modes(){setCls($('shuf'),'on',Q.shuf);setCls($('npshuf'),'on',Q.shuf);
 var r=[$('rep'),$('nprep')];for(var i=0;i<2;i++){setCls(r[i],'on',Q.rep==1);setCls(r[i],'one',Q.rep==2)}}
function marks(){var t=cur(),l=document.querySelectorAll('.tr');for(var i=0;i<l.length;i++)setCls(l[i],'on',!!t&&l[i].getAttribute('data-id')==t.i)}
function playing(){var on=!au.paused;setCls($('pp'),'playing',on);setCls($('nppp'),'playing',on);
 try{if(window.MediaApp&&window.MediaApp.playing)window.MediaApp.playing(on)}catch(e){}}  /* the app marks its Music tab */
au.addEventListener('play',playing);au.addEventListener('pause',function(){playing();save()});
au.addEventListener('playing',function(){errs=0});
au.addEventListener('ended',function(){next(true)});
au.addEventListener('error',function(){if(!au.getAttribute('src'))return;if(++errs<4)setTimeout(function(){next(true)},800)});
au.addEventListener('loadedmetadata',function(){if(Q.t&&Q.t<au.duration-2){try{au.currentTime=Q.t}catch(e){}}Q.t=0});
var lastSave=0;
au.addEventListener('timeupdate',function(){var d=au.duration||0,c=au.currentTime||0,t=cur();
 $('ppos').style.width=(d?c/d*100:0)+'%';$('npbar').lastChild.style.width=(d?c/d*100:0)+'%';
 $('ptime').innerHTML=fmt(c)+' / '+fmt(d);$('npc').innerHTML=fmt(c);$('npd').innerHTML=fmt(d);
 try{if(au.buffered.length){var b=au.buffered.end(au.buffered.length-1)/d*100+'%';$('pbuf').style.width=b;$('npbar').firstChild.style.width=b}}catch(e){}
 if(t&&reported!=t.i&&(c>30||(d&&c>d/2))){reported=t.i;xhr('POST',P+'api/played','id='+t.i,function(){})}
 if(Date.now()-lastSave>5000){lastSave=Date.now();save()}
 lyrTick(c)});
function seekBar(bar,e){var r=bar.getBoundingClientRect(),x=(e.touches?e.touches[0].clientX:e.clientX);
 if(au.duration)au.currentTime=Math.max(0,Math.min(1,(x-r.left)/r.width))*au.duration}
$('pbar').addEventListener('click',function(e){seekBar($('pbar'),e)});
$('npbar').addEventListener('click',function(e){seekBar($('npbar'),e)});
function btn(id,f){$(id).addEventListener('click',function(e){e.preventDefault();f()})}
btn('pp',toggle);btn('nppp',toggle);btn('next',function(){next(false)});btn('npnext',function(){next(false)});btn('prev',prev);btn('npprev',prev);
function shuf(){Q.shuf=!Q.shuf;var c=Q.order[Q.pos];if(Q.shuf){Q.order=shuffled(Q.list.length,c);Q.pos=0}else{Q.order=order();Q.pos=c}save();modes();queueView()}
function rep(){Q.rep=(Q.rep+1)%3;save();modes()}
btn('shuf',shuf);btn('npshuf',shuf);btn('rep',rep);btn('nprep',rep);
function npOpen(tab){var np=$('np');setCls(np,'off',false);setCls(np,'side',!!tab);setCls(np,'lyr',tab=='l');setCls(np,'que',tab=='q');
 setCls($('npl'),'on',tab=='l');setCls($('npq'),'on',tab=='q');if(tab=='l')lyrics(cur());if(tab=='q')queueView();npShown=true}
var npShown=false;
function npClose(){setCls($('np'),'off',true);npShown=false}
btn('pcov',function(){npOpen('')});btn('pnow',function(){npOpen('')});btn('qbtn',function(){npOpen('q')});btn('npx',npClose);
btn('npl',function(){npOpen(hasCls($('np'),'lyr')?'':'l')});btn('npq',function(){npOpen(hasCls($('np'),'que')?'':'q')});
$('npa').addEventListener('click',function(){npClose()});

/* the queue view */
function queueView(){var box=$('npqueue');if(!npShown||!hasCls($('np'),'que'))return;
 if(!Q.list.length){box.innerHTML='<p class="empty">'+esc(T.queue_empty)+'</p>';return}
 var h=['<a href="#" class="btn clr">'+esc(T.clear)+'</a><div class="tl">'];
 for(var k=Math.max(0,Q.pos-3);k<Q.order.length&&k<Q.pos+200;k++){var t=Q.list[Q.order[k]];
  h.push('<div class="tr'+(k==Q.pos?' on':'')+'" data-k="'+k+'"><span class="tc"><img src="'+coverOf(t)+'" alt=""></span><span class="tt"><b>'+esc(t.t)+'</b><span>'+esc(t.a)+'</span></span><span class="du">'+fmt(t.d)+'</span></div>')}
 box.innerHTML=h.join('')+'</div>';
 var on=box.querySelector('.tr.on');if(on&&on.scrollIntoView)box.scrollTop=on.offsetTop-80}
$('npqueue').addEventListener('click',function(e){var c=closest(e.target,'clr');if(c){e.preventDefault();au.pause();au.removeAttribute('src');
  Q={list:[],order:[],pos:0,shuf:Q.shuf,rep:Q.rep,t:0};save();show();npClose();return}
 var r=closest(e.target,'tr');if(r){Q.pos=+r.getAttribute('data-k');Q.t=0;go(true)}});

/* lyrics: [mm:ss.xx] lines follow the song; plain text is shown as it is */
var L={id:'',lines:[],cur:-1};
function lyrics(t){var box=$('nplyr');if(!t){L={id:'',lines:[],cur:-1};box.innerHTML='';if(npShown&&hasCls($('np'),'lyr'))lyrics(cur());return}
 if(L.id==t.i)return;L={id:t.i,lines:[],cur:-1};box.className='';box.innerHTML='<p>'+esc(T.loading)+'</p>';
 xhr('GET',P+'api/lyrics/'+t.i,null,function(s,txt){if(L.id!=t.i)return;var r={};try{r=JSON.parse(txt)}catch(e){}
  if(r.synced){var out=[],re=/^((?:\[\d+:\d+(?:[.:]\d+)?\])+)(.*)$/,ls=r.synced.split(/\r?\n/);
   for(var i=0;i<ls.length;i++){var m=re.exec(ls[i]);if(!m)continue;var tags=m[1].match(/\[\d+:\d+(?:[.:]\d+)?\]/g);
    for(var j=0;j<tags.length;j++){var p=/\[(\d+):(\d+)(?:[.:](\d+))?\]/.exec(tags[j]);out.push([+p[1]*60+(+p[2])+(p[3]?+('0.'+p[3]):0),m[2]])}}
   out.sort(function(a,b){return a[0]-b[0]});L.lines=out;
   box.innerHTML=out.map(function(l){return '<p>'+(esc(l[1])||'&nbsp;')+'</p>'}).join('');lyrTick(au.currentTime||0)}
  else if(r.plain){box.className='plain';box.innerHTML=r.plain.split(/\r?\n/).map(function(l){return '<p>'+(esc(l)||'&nbsp;')+'</p>'}).join('')}
  else box.innerHTML='<p class="empty">'+esc(T.no_lyrics)+'</p>'})}
function lyrTick(c){if(!L.lines.length||!npShown)return;var k=-1;for(var i=0;i<L.lines.length;i++){if(L.lines[i][0]<=c+0.2)k=i;else break}
 if(k==L.cur)return;var ps=$('nplyr').childNodes;if(L.cur>=0&&ps[L.cur])setCls(ps[L.cur],'on',false);L.cur=k;
 if(k>=0&&ps[k]){setCls(ps[k],'on',true);var side=$('npside');side.scrollTop=ps[k].offsetTop-side.clientHeight/3}}

/* ================================================================ track rows, cards, buttons, the "…" menu */
function listOf(el){var tl=closest(el,'tl');if(!tl)return null;try{return JSON.parse(tl.getAttribute('data-q'))}catch(e){return null}}
function firstList(){var tl=document.querySelector('#main .tl');return tl?listOf(tl.querySelector('.tr')||tl):null}
function api(q){var out=[];xhr('GET',P+'api/tracks?'+q,null,function(s,t){try{out=JSON.parse(t)}catch(e){}},true);return out}  /* synchronous: */
 /* iOS lets audio start only inside the tap itself */
var menuT=null;
function menu(btnEl,t){var m=$('menu');menuT=t;
 m.innerHTML='<a href="#" data-a="next">'+esc(T.play_next)+'</a><a href="#" data-a="queue">'+esc(T.add_queue)+'</a>'+
  (t.b?'<a href="'+P+'album/'+t.b+'">'+esc(T.go_album)+'</a>':'')+(t.r?'<a href="'+P+'artist/'+t.r+'">'+esc(T.go_artist)+'</a>':'');
 setCls(m,'off',false);var r=btnEl.getBoundingClientRect(),w=m.offsetWidth,h=m.offsetHeight;
 m.style.left=Math.max(8,Math.min(window.innerWidth-w-8,r.right-w))+'px';
 m.style.top=(r.bottom+h>window.innerHeight-70?Math.max(8,r.top-h):r.bottom)+'px'}
function menuOff(){setCls($('menu'),'off',true)}
$('menu').addEventListener('click',function(e){var a=e.target.getAttribute('data-a');if(a){e.preventDefault();if(a=='next')insertNext(menuT);else append(menuT)}menuOff()});
document.addEventListener('click',function(e){
 var n=e.target;if(!hasCls($('menu'),'off')&&!closest(n,'mo'))menuOff();
 var mo=closest(n,'mo');if(mo){e.preventDefault();var l=listOf(mo),r=closest(mo,'tr');if(l&&r)menu(mo,l[+r.getAttribute('data-i')]);return}
 var pa=closest(n,'pa');if(pa){e.preventDefault();e.stopPropagation();playList(api('album='+pa.getAttribute('data-album')),0);return}
 var a=n;while(a&&a.tagName!='A'&&a!=document)a=a.parentNode;
 if(a&&a.tagName=='A'){
  if(a.getAttribute('data-play')!=null){e.preventDefault();playList(firstList(),0);return}
  if(a.getAttribute('data-artist')){e.preventDefault();playList(api('artist='+a.getAttribute('data-artist')),a.getAttribute('data-shuffle')?null:0,!!a.getAttribute('data-shuffle'));return}
  if(a.getAttribute('data-genre')){e.preventDefault();playList(api('genre='+encodeURIComponent(a.getAttribute('data-genre'))),null,true);return}
  if(a.getAttribute('data-shuffle')){e.preventDefault();playList(firstList(),null,true);return}
  if(a.getAttribute('data-mix')){e.preventDefault();playList(api('mix=1'),0);return}
  if(a.getAttribute('data-u')&&closest(a,'more')){e.preventDefault();more(a);return}
  var h=a.getAttribute('href');
  if(h&&h.indexOf(P)==0&&!a.target&&!a.getAttribute('data-full')&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey&&h.indexOf('/stream/')<0&&h.indexOf('/settings')<0){e.preventDefault();npClose();nav(h,true)}
  return}
 var tr=closest(n,'tr');if(tr&&closest(tr,'tl')&&closest(tr,'tl').parentNode.id!='npqueue'){
  var l=listOf(tr);if(l)playList(l,+tr.getAttribute('data-i'))}
 var bio=closest(n,'bio');if(bio)setCls(bio,'open',!hasCls(bio,'open'))
},false);

/* "Show more": the next cards or rows */
function more(a){if(a.getAttribute('data-busy'))return;a.setAttribute('data-busy','1');var p=a.parentNode,txt=a.innerHTML;a.innerHTML='…';
 xhr('GET',a.getAttribute('data-u'),null,function(s,t){if(s!=200){a.innerHTML=txt;a.removeAttribute('data-busy');return}
  var parts=t.split('<!--more-->'),prev=p.previousElementSibling;
  if(prev&&hasCls(prev,'grid'))prev.insertAdjacentHTML('beforeend',parts[0]);else p.insertAdjacentHTML('beforebegin',parts[0]);
  p.insertAdjacentHTML('afterend',parts[1]||'');p.parentNode.removeChild(p);marks()})}

/* ================================================================ pages swapped in place */
var navX=null;
function nav(u,push,scroll){if(navX)navX.abort();
 if(push){try{history.replaceState({y:window.pageYOffset},'',location.href)}catch(e){}}
 navX=xhr('GET',u,null,function(s,t){navX=null;var r=null;try{r=JSON.parse(t)}catch(e){}
  if(!r){location.href=u;return}
  $('main').innerHTML=r.h;var d=document.createElement('div');d.innerHTML=r.t;document.title=cur()&&!au.paused?document.title:(d.textContent||r.t);
  if(push)history.pushState({y:0},'',u);
  var tabs=$('tabs').childNodes;for(var i=0;i<tabs.length;i++)if(tabs[i].getAttribute)setCls(tabs[i],'on',tabs[i].getAttribute('data-k')==r.n);
  var q=/[?&]q=([^&]*)/.exec(u);$('sf').q.value=q?decodeURIComponent(q[1].replace(/\+/g,' ')):'';
  window.scrollTo(0,scroll||0);marks();menuOff();if(TV)tvFirst()})}
window.addEventListener('popstate',function(e){npClose();nav(location.pathname+location.search,false,e.state&&e.state.y)});
$('sf').addEventListener('submit',function(e){e.preventDefault();var v=$('sf').q.value.replace(/^\s+|\s+$/g,'');if(!v)return;
 if($('sf').q.blur)$('sf').q.blur();nav(P+'search?q='+encodeURIComponent(v),true)});

/* ================================================================ keys: space, media keys, the TV remote (Android app) */
var TV=/(^| )tv( |$)/.test(document.documentElement.className);
document.addEventListener('keydown',function(e){var tg=e.target.tagName;if(tg=='INPUT'||tg=='TEXTAREA')return;
 if(e.keyCode==32&&!TV){e.preventDefault();toggle()}
 if(e.keyCode==27&&npShown){npClose()}});
window.tvKey=function(k){if(k=='playpause')toggle();else if(k=='play'){if(au.paused)toggle()}else if(k=='pause')au.pause();
 else if(k=='next')next(false);else if(k=='prev')prev();else if(k=='ff')au.currentTime+=15;else if(k=='rew')au.currentTime-=15};
window.tvBack=function(){if(!hasCls($('menu'),'off')){menuOff();return true}if(npShown){npClose();return true}return false};
if(navigator.mediaSession){try{var ms=navigator.mediaSession;ms.setActionHandler('play',toggle);ms.setActionHandler('pause',function(){au.pause()});
 ms.setActionHandler('previoustrack',prev);ms.setActionHandler('nexttrack',function(){next(false)})}catch(e){}}
/* TV: rows become focusable; the arrows use the WebView's own focus moving */
function tvFirst(){if(!TV)return;var l=document.querySelectorAll('#main .tr');for(var i=0;i<l.length;i++)l[i].tabIndex=0;
 var f=document.querySelector('#main a.th,#main .tr,#main a');if(f&&f.focus)f.focus()}
if(TV){document.addEventListener('keydown',function(e){if(e.keyCode==13&&document.activeElement&&hasCls(document.activeElement,'tr')){document.activeElement.click()}});tvFirst()}

/* start: the queue of the last visit, paused where it stopped */
if(Q.list.length&&cur()){au.src=src(cur());au.preload='metadata';show()}else show();
playing();
})();
