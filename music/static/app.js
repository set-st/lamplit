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
/* a saved queue is used only when its shape is right (another version or a broken write could leave anything there) */
function isIdx(v,n){return typeof v=='number'&&v>=0&&v<n&&v%1===0}
function okQ(q){var i;if(!q||typeof q!='object'||!(q.list instanceof Array)||!(q.order instanceof Array))return null;
 for(i=0;i<q.list.length;i++)if(!q.list[i]||typeof q.list[i]!='object'||typeof q.list[i].i!='string')return null;
 for(i=0;i<q.order.length;i++)if(!isIdx(q.order[i],q.list.length))return null;
 return {list:q.list,order:q.order,pos:isIdx(q.pos,q.order.length)?q.pos:0,shuf:!!q.shuf,rep:q.rep===1||q.rep===2?q.rep:0,
  t:typeof q.t=='number'&&q.t>=0?q.t:0}}
var QK='mq-'+D.U,Q=okQ(load(QK));   /* per profile */
if(!Q){Q=okQ(load('mq'));if(Q)store(QK,Q)}           /* the queue from before the profiles: the first profile takes it over */
try{localStorage.removeItem('mq')}catch(e){}
Q=Q||{list:[],order:[],pos:0,shuf:false,rep:0,t:0};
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
function src(t){if(t.live)return P+'radio/'+t.i+'/stream';return P+'stream/'+t.i+(t.x==2||(t.x==1&&!canFlac)?'?mp3=1':'')}
var reported='',errs=0;
function go(play){var t=cur();if(!t)return;reported='';
 if(OUT){rsend(play,Q.t||0);if(!OUT.local){show();lyrics(null);save();return}}   /* a group with this browser: both */
 au.src=src(t);if(play){var p=au.play();if(p&&p.catch)p.catch(function(){})}
 show();lyrics(null);save()}
function next(auto){if(!Q.list.length)return;if(REM()&&!auto){rcmd('next');return}
 if(auto&&Q.rep==2){au.currentTime=0;au.play();return}
 if(Q.pos<Q.order.length-1)Q.pos++;else if(Q.rep==1||!auto)Q.pos=0;else{au.pause();Q.pos=0;Q.t=0;go(false);return}
 Q.t=0;go(true)}
function prev(){if(REM()){rcmd('prev');return}if(au.currentTime>4){au.currentTime=0;return}if(Q.pos>0)Q.pos--;Q.t=0;go(true)}
function toggle(){if(!cur())return;if(REM()){rcmd('toggle');return}var on=au.paused;if(on){if(cur().live&&!au.getAttribute('src'))au.src=src(cur());var p=au.play();if(p&&p.catch)p.catch(function(){})}else au.pause();
 if(OUT)rcmd(on?'resume':'pause')}
function insertNext(t){if(!Q.list.length){playList([t],0);return}Q.list.push(t);Q.order.splice(Q.pos+1,0,Q.list.length-1);save();queueView();resend()}
function append(t){if(!Q.list.length){playList([t],0);return}Q.list.push(t);Q.order.push(Q.list.length-1);save();queueView();resend()}
window.M$={play:playList};

/* ================================================================ playing on a device in the network (music-out)
   OUT: the device chosen in this browser (per profile, localStorage), RO: its last status. The device keeps the queue
   (ids in the play order, so its pos is Q.pos); this browser sends it, commands, and asks for the status every second.
   When another browser sends the device a queue (qv changes), this one takes that queue over. */
var OK='mo-'+D.U,OUT=load(OK),RO=null,rseq=0,pollT=null,I=D.I;
function ids(){var a=[];for(var i=0;i<Q.order.length;i++)a.push(Q.list[Q.order[i]].i);return a.join(',')}
function rpost(path,body,cb){var seq=++rseq;xhr('POST',P+'api/out/'+path,body,function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}
 if(cb)cb(r);if(r&&r.d)rstat(r,seq)})}
function REM(){return !!(OUT&&!OUT.local)}      /* playing only on devices (this browser silent) */
function rsend(play,at){if(!OUT||!Q.order.length)return;
 rpost('play','d='+encodeURIComponent(OUT.d)+'&ids='+ids()+'&pos='+Q.pos+'&at='+Math.floor(at||0)+'&rep='+Q.rep+'&play='+(play?1:0)+'&u='+encodeURIComponent(OUT.local?'':D.U),
  function(r){if(r&&OUT&&r.d==OUT.d){OUT.qv=r.qv;store(OK,OUT)}})}
function resend(){if(OUT&&RO&&(RO.st=='play'||RO.st=='load'||RO.st=='pause'))rsend(RO.st!='pause',RO.at)}
function rcmd(c,v){if(!OUT)return;rpost('cmd','d='+encodeURIComponent(OUT.d)+'&c='+c+(v!=null?'&v='+v:''))}
function rstat(r,seq){if(!OUT||r.d!=OUT.d||seq!=rseq)return;RO=r;
 if(OUT.local){devLine();return}            /* this browser leads: the devices follow it */
 if(OUT.qv!=null&&r.qv!=OUT.qv&&r.n){adopt();return}
 if(r.n==Q.order.length&&r.pos!=Q.pos){Q.pos=r.pos;Q.t=0;save();show();lyrics(null)}
 progress(r.at,r.dur);playing();devLine()}
function adopt(){var seq=++rseq;xhr('GET',P+'api/out/queue?d='+encodeURIComponent(OUT.d),null,function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}
 if(!r||!OUT||r.d!=OUT.d||seq!=rseq||!r.tracks)return;var o=[];for(var i=0;i<r.tracks.length;i++)o.push(i);
 Q={list:r.tracks,order:o,pos:r.pos,shuf:false,rep:r.rep,t:r.at};OUT.qv=r.qv;store(OK,OUT);save();RO=r;show();modes();lyrics(null);progress(r.at,r.dur);playing();devLine()})}
function poll(){if(!OUT)return;var seq=rseq;xhr('GET',P+'api/out/status?d='+encodeURIComponent(OUT.d),null,function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}
 if(r&&r.d)rstat(r,seq);else if(s==404&&OUT){RO={st:'stop',at:0,dur:0,err:'—'};devLine();playing()}})}
function startPoll(){if(!pollT)pollT=setInterval(poll,1000);poll()}
function stopPoll(){if(pollT){clearInterval(pollT);pollT=null}}
/* volume: the device's when playing on one, else this browser's (iOS does not let a page change it: no slider there) */
var canVol=(function(){try{var v=au.volume;au.volume=0.5;var ok=Math.abs(au.volume-0.5)<0.01;au.volume=v;return ok}catch(e){return false}})();
if(canVol){var sv=load('mvol');if(sv!=null)au.volume=sv/100}
function volNow(){return REM()?(RO&&RO.vol!=null?RO.vol:50):Math.round(au.volume*100)}
function setVol(v){v=+v;if(REM()){if(RO)RO.vol=v;rcmd('vol',v)}else if(canVol){au.volume=v/100;store('mvol',v)}volView()}
function volView(){var box=$('npvol'),on=!!OUT||canVol;setCls(box,'off',!on);var r=box.lastChild;if(on&&document.activeElement!=r&&!r.getAttribute('data-drag'))r.value=volNow()}
(function(){var r=$('npvol').lastChild;r.addEventListener('change',function(){r.removeAttribute('data-drag');setVol(r.value)});
 r.addEventListener('input',function(){r.setAttribute('data-drag','1');if(!OUT)setVol(r.value)})})();
function devLine(){volView();var on=!!OUT;setCls($('pl'),'rem',on);setCls($('np'),'rem',on);setCls($('outb'),'on',on);setCls($('npout'),'on',on);
 var h=on?(I[OUT.k]||'')+'<span>'+esc(T.playing_on.replace('%s',OUT.n))+(RO&&RO.err?' · '+esc(T['e_'+RO.err]||RO.err):'')+'</span>':'';
 if($('pdev').innerHTML!=h){$('pdev').innerHTML=h;$('npdev').innerHTML=h}}
/* choosing where to play: the playback moves there (position and play/pause), or this browser joins what the device
   already plays when nothing plays here */
function sel(){return OUT?(OUT.m||[OUT.d]).concat(OUT.local&&!OUT.m?['']:[]):['']}   /* what plays now: ids, '' = this browser */
/* several at once (+ in the list): one queue on all of them; with this browser, it leads */
function pickSet(ids){var rem=[],loc=false,names=[];
 for(var i=0;i<ids.length;i++){if(ids[i]==='')loc=true;else rem.push(ids[i])}
 if(!rem.length){pick(null);return}
 if(rem.length==1&&!loc){for(var j=0;j<outList.length;j++)if(outList[j].d==rem[0])pick(outList[j]);return}
 var pl=isOn(),at=curTime()||Q.t||0;
 if(loc)names.push(T.this_dev);for(var k=0;k<outList.length;k++)if(rem.indexOf(outList[k].d)>=0)names.push(outList[k].name);
 function start(did,kind){if(OUT&&OUT.d!=did&&rem.indexOf(OUT.d)<0)rcmd('stop');
  OUT={d:did,n:names.join(' + '),k:kind,qv:null,local:loc,m:ids.slice()};RO=null;store(OK,OUT);devLine();startPoll();
  if(loc){if(!au.getAttribute('src')&&cur()&&(pl||!cur().live)){Q.t=at;au.src=src(cur());if(pl){var p=au.play();if(p&&p.catch)p.catch(function(){})}}}
  else{au.pause();au.removeAttribute('src');try{au.load()}catch(e){}}
  if(cur()){Q.t=at;rsend(pl,at)}playing()}
 if(rem.length==1){var kd='';for(var m=0;m<outList.length;m++)if(outList[m].d==rem[0])kd=outList[m].kind;start(rem[0],kd);return}
 xhr('POST',P+'api/out/group','ids='+rem.join(','),function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}if(r&&r.d)start(r.d,'group')})}
function pick(d){
 if(!d){if(!OUT)return;var at=RO?RO.at:Q.t,pl=isOn(),was=OUT.local;rcmd('stop');OUT=null;RO=null;store(OK,null);stopPoll();devLine();
  if(was){playing();return}                 /* this browser was playing already */
  Q.t=at;save();if(cur())go(pl);playing();return}
 if(OUT&&OUT.d==d.d)return;
 var pl=isOn(),at=curTime()||Q.t||0;
 if(OUT)rcmd('stop');if(!OUT||OUT.local){au.pause();au.removeAttribute('src');try{au.load()}catch(e){}}
 OUT={d:d.d,n:d.name,k:d.kind,qv:null};RO=null;store(OK,OUT);devLine();startPoll();
 if(!pl&&d.n&&(d.st=='play'||d.st=='pause'||d.st=='load'))adopt();
 else if(cur()){Q.t=at;rsend(pl,at)}
 playing()}
var outList=[];
function inside(n,box){while(n){if(n==box)return true;n=n.parentNode}return false}
function outsOff(){setCls($('outs'),'off',true)}
function outsOpen(btnEl){var m=$('outs');if(!hasCls(m,'off')){outsOff();return}window.__outsBtn=btnEl;
 m.innerHTML='<p class="oh">'+esc(T.out)+'</p><p class="em">…</p>';setCls(m,'off',false);place();
 xhr('GET',P+'api/out/devices',null,function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}outList=(r&&r.devices)||[];
  var S=sel(),on=function(id){return S.indexOf(id)>=0},row=function(id,icon,name,sub){var o=on(id);
   return '<div class="orow'+(o?' on':'')+'"><a href="#" data-o="'+esc(id)+'">'+icon+'<span><b>'+esc(name)+'</b>'+(sub?'<i>'+sub+'</i>':'')+'</span></a>'+
    '<a href="#" class="oadd" data-om="'+esc(id)+'" title="'+esc(o?T.grp_out:T.grp_in)+'">'+(o?'&#10003;':'+')+'</a></div>'};
  var h=['<p class="oh">'+esc(T.out)+'</p>'+row('',I['this'],T.this_dev,'')];
  for(var i=0;i<outList.length;i++){var d=outList[i],busy=(d.st=='play'||d.st=='load')&&d.title;
   h.push(row(d.d,I[d.kind]||'',d.name,esc(T[d.kind]||d.kind)+(busy?' · '+esc(d.title):'')))}
  if(!outList.length)h.push('<p class="em">'+esc(T.no_devs)+'</p>');
  /* volume: one slider per playing device (this browser's when it can) */
  var vs=[];for(var j=0;j<S.length;j++){var id=S[j];if(id===''){if(canVol)vs.push(['',T.this_dev,Math.round(au.volume*100)]);continue}
   for(var k=0;k<outList.length;k++)if(outList[k].d==id)vs.push([id,outList[k].name,outList[k].vol])}
  for(var v=0;v<vs.length;v++)h.push('<div class="ovol" title="'+esc(T.volume)+'">'+I.vol+(vs.length>1?'<small>'+esc(vs[v][1])+'</small>':'')+'<input type="range" min="0" max="100" step="2" value="'+vs[v][2]+'" data-ov="'+esc(vs[v][0])+'"></div>');
  m.innerHTML=h.join('');place();
  var rs=m.querySelectorAll('input[data-ov]');for(var q=0;q<rs.length;q++)(function(r){var id=r.getAttribute('data-ov');
   function setv(){if(id===''){if(canVol){au.volume=r.value/100;store('mvol',+r.value);volView()}}
    else xhr('POST',P+'api/out/cmd','d='+encodeURIComponent(id)+'&c=vol&v='+r.value,function(){})}
   r.addEventListener('change',setv);if(id==='')r.addEventListener('input',setv)})(rs[q])});
 function place(){var r=btnEl.getBoundingClientRect(),w=m.offsetWidth,h=m.offsetHeight;
  m.style.left=Math.max(8,Math.min(window.innerWidth-w-8,r.right-w))+'px';
  m.style.top=(r.top>h+8?r.top-h-4:Math.min(r.bottom+4,window.innerHeight-h-8))+'px'}}
$('outs').addEventListener('click',function(e){var a=e.target;while(a&&a!=this&&a.nodeName!='A')a=a.parentNode;
 if(a&&a!=this&&a.getAttribute('data-om')!=null){e.preventDefault();var om=a.getAttribute('data-om'),S=sel(),i=S.indexOf(om);
  if(i>=0)S.splice(i,1);else S.push(om);if(!S.length)S=[''];pickSet(S);outsOff();outsOpen(window.__outsBtn||$('outb'));return}
 if(!a||a==this||a.getAttribute('data-o')==null)return;e.preventDefault();var id=a.getAttribute('data-o'),d=null;
 for(var i=0;i<outList.length;i++)if(outList[i].d==id)d=outList[i];outsOff();pick(id?d:null)});

/* ================================================================ the bar and the now-playing view */
function coverOf(t,big){return P+'art/'+(t.live?'st/'+t.i:'al/'+t.b)+(big?'':'_s')+'.jpg'}
function setImg(img,u){img.onerror=function(){img.onerror=null;img.src='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect width="24" height="24" fill="#333"/><path fill="#777" d="M12 6v7.55A3 3 0 1 0 13.5 16V9h3V6z"/></svg>')};img.src=u}
function show(){var t=cur();setCls($('pl'),'off',!t);if(!t)return;
 setImg($('pcov').firstChild,coverOf(t));$('pnow').firstChild.innerHTML=esc(t.t);$('pnow').lastChild.innerHTML=esc(t.a);
 setImg($('npart').firstChild,coverOf(t,true));$('npt').querySelector('b').innerHTML=esc(t.t);var a=$('npa');a.innerHTML=esc(t.a+(t.l?' · '+t.l:''));
 a.href=t.b?P+'album/'+t.b:'#';$('npinfo').innerHTML=esc(t.q||'');document.title=t.t+' · '+t.a;marks();modes();queueView();
 npLive(t);
 if(navigator.mediaSession&&window.MediaMetadata){try{navigator.mediaSession.metadata=new MediaMetadata({title:t.t,artist:t.a,album:t.l,
  artwork:[{src:location.protocol+'//'+location.host+coverOf(t,true),sizes:'600x600',type:'image/jpeg'}]})}catch(e){}}}
function modes(){setCls($('shuf'),'on',Q.shuf);setCls($('npshuf'),'on',Q.shuf);
 var r=[$('rep'),$('nprep')];for(var i=0;i<2;i++){setCls(r[i],'on',Q.rep==1);setCls(r[i],'one',Q.rep==2)}}
function marks(){var t=cur(),l=document.querySelectorAll('.tr');for(var i=0;i<l.length;i++){var id=l[i].getAttribute('data-id');
 setCls(l[i],'on',!!t&&id==t.i);setCls(l[i],'lk',!!LK[id])}likeView()}
/* favourites (this profile's): the songs with a heart, toggled in the player, the now-playing view and a song's menu */
var LK={};(function(){for(var i=0;i<(D.L||[]).length;i++)LK[D.L[i]]=1})();
function likeView(){var t=cur(),on=!!(t&&LK[t.i]),b=[$('like'),$('nplike')];
 for(var i=0;i<2;i++){if(!b[i])continue;setCls(b[i],'lk',on);setCls(b[i],'na',!!(t&&t.live));b[i].title=on?T.fav_del:T.fav_add}}
/* a station: what it plays now (the stream's title: the song big, the artist under it, the station in the info line), asked
   every 15 s while it plays; the titles heard before are the side panel's "played before" */
function radioNow(){var t=cur();if(!t||!t.live||!isOn())return;
 xhr('GET',P+'api/radio/now?id='+t.i,null,function(s,x){var r=null;try{r=JSON.parse(x)}catch(e){}if(!r||cur()!=t)return;
  var f=r.info||{};t.q=[f.codec,f.kbps?f.kbps+' kbps':'',f.hz?(f.hz/1000)+' kHz':'',f.ch==2?'stereo':(f.ch==1?'mono':''),f.genre&&f.genre.toLowerCase()!=t.t.toLowerCase()?f.genre:''].filter(function(v){return v}).join(' · ');
  var was=t.nw?t.nw.title:null;t.nw=r;airView(t);if(r.title===was)return;
  document.title=(r.title?r.title+' · ':'')+t.t;
  if(navigator.mediaSession&&window.MediaMetadata){try{navigator.mediaSession.metadata=new MediaMetadata({title:r.song||t.t,artist:r.title?(r.artist||t.t):t.a,
   album:r.title?t.t:'',artwork:[{src:location.protocol+'//'+location.host+coverOf(t,true),sizes:'300x300',type:'image/jpeg'}]})}catch(e){}}})}
function airView(t){var r=t.nw||{},a=$('npa'),sub=r.title?(r.artist?r.artist+' · ':'')+t.t:t.a;
 $('npt').querySelector('b').innerHTML=esc(r.song||t.t);a.innerHTML=esc(r.title?(r.artist||t.t):t.a);a.href=r.ar?P+'artist/'+encodeURIComponent(r.ar):'#';
 $('pnow').firstChild.innerHTML=esc(r.song||t.t);$('pnow').lastChild.innerHTML=esc(sub);
 $('npinfo').innerHTML=esc([r.title?t.t:'',t.q||''].filter(function(v){return v}).join(' · '))+(r.tr?' <a href="'+P+'album/'+esc(r.al)+'">'+esc(T.in_lib)+'</a>':'');
 var h=r.hist||[],box=$('npair');
 box.innerHTML=h.length?'<div class="tl">'+h.map(function(x){var p=x.t.split(' - ');
   return '<div class="tr"><span class="tt"><b>'+esc(p.length>1?p.slice(1).join(' - '):x.t)+'</b><span>'+esc(p.length>1?p[0]:'')+'</span></span><span class="du">'+esc(x.ago)+'</span></div>'}).join('')+'</div>'
  :'<p class="empty">'+esc(t.nw&&!r.title?T.air_none:T.air_wait)+'</p>'}
setInterval(radioNow,15000);au.addEventListener('playing',function(){setTimeout(radioNow,1500)});
function like(id,on){if(!id)return;if(on)LK[id]=1;else delete LK[id];xhr('POST',P+'api/like','id='+id+'&on='+(on?1:0),function(){});marks()}
function isOn(){return REM()?!!(RO&&(RO.st=='play'||RO.st=='load')):!au.paused}
function curTime(){return REM()?(RO?RO.at:0):(au.currentTime||0)}
function playing(){var on=isOn();setCls($('pp'),'playing',on);setCls($('nppp'),'playing',on);
 try{if(window.MediaApp&&window.MediaApp.playing)window.MediaApp.playing(on&&!REM())}catch(e){}}  /* the app marks its Music tab */
au.addEventListener('play',playing);au.addEventListener('pause',function(){playing();save();
 /* a station on pause: close its stream (a live stream would keep downloading); play opens it again, at "now" */
 setTimeout(function(){var t=cur();if(au.paused&&t&&t.live&&au.getAttribute('src')){au.removeAttribute('src');try{au.load()}catch(e){}}},0)});
au.addEventListener('playing',function(){errs=0});
au.addEventListener('ended',function(){if(cur()&&cur().live){go(true);return}next(true)});   /* a station that dropped: again */
au.addEventListener('error',function(){if(!au.getAttribute('src'))return;if(++errs<4)setTimeout(function(){next(true)},800)});
au.addEventListener('loadedmetadata',function(){if(Q.t&&Q.t<au.duration-2){try{au.currentTime=Q.t}catch(e){}}Q.t=0});
var lastSave=0;
function progress(c,d){var lt=cur();if(lt&&lt.live){$('ptime').innerHTML=esc(T.live);$('npc').innerHTML='';$('npd').innerHTML=esc(T.live);
 $('ppos').style.width='0';$('npbar').lastChild.style.width='0';return}$('ppos').style.width=(d?Math.min(100,c/d*100):0)+'%';$('npbar').lastChild.style.width=(d?Math.min(100,c/d*100):0)+'%';
 $('ptime').innerHTML=fmt(c)+' / '+fmt(d);$('npc').innerHTML=fmt(c);$('npd').innerHTML=fmt(d);lyrTick(c)}
au.addEventListener('timeupdate',function(){if(REM())return;var d=au.duration||0,c=au.currentTime||0,t=cur();progress(c,d);
 try{if(au.buffered.length){var b=au.buffered.end(au.buffered.length-1)/d*100+'%';$('pbuf').style.width=b;$('npbar').firstChild.style.width=b}}catch(e){}
 if(t&&reported!=t.i&&(c>30||(d&&c>d/2))){reported=t.i;xhr('POST',P+'api/played','id='+t.i,function(){})}
 if(Date.now()-lastSave>5000){lastSave=Date.now();save()}});
function seekBar(bar,e){if(cur()&&cur().live)return;var r=bar.getBoundingClientRect(),x=(e.touches?e.touches[0].clientX:e.clientX),f=Math.max(0,Math.min(1,(x-r.left)/r.width));
 if(REM()){if(RO&&RO.dur)rcmd('seek',Math.floor(f*RO.dur))}else if(au.duration){au.currentTime=f*au.duration;if(OUT)rcmd('seek',Math.floor(f*au.duration))}}
function seekBy(s){if(REM()){if(RO)rcmd('seek',Math.max(0,RO.at+s))}else{au.currentTime+=s;if(OUT)rcmd('seek',Math.floor(au.currentTime))}}
$('pbar').addEventListener('click',function(e){seekBar($('pbar'),e)});
$('npbar').addEventListener('click',function(e){seekBar($('npbar'),e)});
function btn(id,f){$(id).addEventListener('click',function(e){e.preventDefault();f()})}
btn('pp',toggle);btn('nppp',toggle);btn('next',function(){next(false)});btn('npnext',function(){next(false)});btn('prev',prev);btn('npprev',prev);
function shuf(){Q.shuf=!Q.shuf;var c=Q.order[Q.pos];if(Q.shuf){Q.order=shuffled(Q.list.length,c);Q.pos=0}else{Q.order=order();Q.pos=c}save();modes();queueView();resend()}
function rep(){Q.rep=(Q.rep+1)%3;save();modes();if(OUT)rcmd('rep',Q.rep)}
btn('like',function(){var t=cur();if(t)like(t.i,!LK[t.i])});btn('nplike',function(){var t=cur();if(t)like(t.i,!LK[t.i])});
btn('shuf',shuf);btn('npshuf',shuf);btn('rep',rep);btn('nprep',rep);
$('outb').addEventListener('click',function(e){e.preventDefault();outsOpen($('outb'))});
$('npout').addEventListener('click',function(e){e.preventDefault();outsOpen($('npout'))});
function npOpen(tab){var np=$('np'),t=cur();if(t&&t.live&&tab&&tab!='r')tab='r';   /* the queue button while a station plays */
 setCls(np,'off',false);setCls(np,'side',!!tab);setCls(np,'lyr',tab=='l');setCls(np,'que',tab=='q');setCls(np,'air',tab=='r');
 setCls($('npl'),'on',tab=='l');setCls($('npq'),'on',tab=='q');setCls($('npr'),'on',tab=='r');if(tab=='l')lyrics(cur());if(tab=='q')queueView();npShown=true}
var npShown=false;
/* a station has no queue and no lyrics: its side panel is what played on it */
function npLive(t){var np=$('np'),lv=!!t.live;setCls(np,'live',lv);
 if(npShown&&hasCls(np,'side')&&(lv?!hasCls(np,'air'):hasCls(np,'air')))npOpen('');if(lv)airView(t)}
function npClose(){setCls($('np'),'off',true);npShown=false}
btn('pcov',function(){npOpen('')});btn('pnow',function(){npOpen('')});btn('qbtn',function(){npOpen('q')});btn('npx',npClose);
btn('npl',function(){npOpen(hasCls($('np'),'lyr')?'':'l')});btn('npr',function(){npOpen(hasCls($('np'),'air')?'':'r')});btn('npq',function(){npOpen(hasCls($('np'),'que')?'':'q')});
$('npa').addEventListener('click',function(e){if(this.getAttribute('href')=='#'){e.preventDefault();return}npClose()});
$('npinfo').addEventListener('click',function(e){if(e.target.tagName=='A')npClose()});

/* the queue view */
function queueView(){var box=$('npqueue');if(!npShown||!hasCls($('np'),'que'))return;
 if(!Q.list.length){box.innerHTML='<p class="empty">'+esc(T.queue_empty)+'</p>';return}
 var h=['<a href="#" class="btn clr">'+esc(T.clear)+'</a><div class="tl">'];
 for(var k=Math.max(0,Q.pos-3);k<Q.order.length&&k<Q.pos+200;k++){var t=Q.list[Q.order[k]];
  h.push('<div class="tr'+(k==Q.pos?' on':'')+'" data-k="'+k+'"><span class="tc"><img src="'+coverOf(t)+'" alt=""></span><span class="tt"><b>'+esc(t.t)+'</b><span>'+esc(t.a)+'</span></span><span class="du">'+fmt(t.d)+'</span></div>')}
 box.innerHTML=h.join('')+'</div>';
 var on=box.querySelector('.tr.on');if(on&&on.scrollIntoView)box.scrollTop=on.offsetTop-80}
$('npqueue').addEventListener('click',function(e){var c=closest(e.target,'clr');if(c){e.preventDefault();au.pause();au.removeAttribute('src');if(OUT)rcmd('stop');
  Q={list:[],order:[],pos:0,shuf:Q.shuf,rep:Q.rep,t:0};save();show();npClose();return}
 var r=closest(e.target,'tr');if(r){Q.pos=+r.getAttribute('data-k');Q.t=0;go(true)}});

/* lyrics: [mm:ss.xx] lines follow the song; plain text is shown as it is */
var L={id:'',lines:[],cur:-1};
function lyrics(t){var box=$('nplyr');if(t&&t.live){L={id:t.i,lines:[],cur:-1};box.className='plain';box.innerHTML='';return}if(!t){L={id:'',lines:[],cur:-1};box.innerHTML='';if(npShown&&hasCls($('np'),'lyr'))lyrics(cur());return}
 if(L.id==t.i)return;L={id:t.i,lines:[],cur:-1};box.className='';box.innerHTML='<p>'+esc(T.loading)+'</p>';
 xhr('GET',P+'api/lyrics/'+t.i,null,function(s,txt){if(L.id!=t.i)return;var r={};try{r=JSON.parse(txt)}catch(e){}
  if(r.synced){var out=[],re=/^((?:\[\d+:\d+(?:[.:]\d+)?\])+)(.*)$/,ls=r.synced.split(/\r?\n/);
   for(var i=0;i<ls.length;i++){var m=re.exec(ls[i]);if(!m)continue;var tags=m[1].match(/\[\d+:\d+(?:[.:]\d+)?\]/g);
    for(var j=0;j<tags.length;j++){var p=/\[(\d+):(\d+)(?:[.:](\d+))?\]/.exec(tags[j]);out.push([+p[1]*60+(+p[2])+(p[3]?+('0.'+p[3]):0),m[2]])}}
   out.sort(function(a,b){return a[0]-b[0]});L.lines=out;
   box.innerHTML=out.map(function(l,i){return '<p data-t="'+l[0]+'">'+(esc(l[1])||'&nbsp;')+'</p>'}).join('');L.cur=-1;lyrTick(curTime())}
  else if(r.plain){box.className='plain';box.innerHTML=r.plain.split(/\r?\n/).map(function(l){return '<p>'+(esc(l)||'&nbsp;')+'</p>'}).join('')}
  else box.innerHTML='<p class="empty">'+esc(T.no_lyrics)+'</p>'})}
function lyrTick(c){if(!L.lines.length||!npShown)return;var k=-1;for(var i=0;i<L.lines.length;i++){if(L.lines[i][0]<=c+0.2)k=i;else break}
 if(k==L.cur)return;var ps=$('nplyr').childNodes;
 for(var j=0;j<ps.length;j++){setCls(ps[j],'on',j==k);setCls(ps[j],'past',j<k)}   /* sung lines a little lighter */
 L.cur=k;if(k>=0&&ps[k])glide($('npside'),ps[k].offsetTop-$('npside').clientHeight/3)}
/* the current line comes up smoothly (unless the user is scrolling the lyrics themselves) */
var glideT=null,userScroll=0;
function glide(el,to){to=Math.max(0,to);if(Date.now()-userScroll<4000)return;clearInterval(glideT);var from=el.scrollTop,n=0;
 glideT=setInterval(function(){n++;var p=n/12;el.scrollTop=from+(to-from)*(p<1?1-Math.pow(1-p,3):1);if(n>=12)clearInterval(glideT)},16)}
$('npside').addEventListener('touchmove',function(){userScroll=Date.now()});
$('npside').addEventListener('wheel',function(){userScroll=Date.now()});
/* a tap on a line plays the song from there */
$('nplyr').addEventListener('click',function(e){var p=e.target;while(p&&p.parentNode!=this)p=p.parentNode;if(!p||p.getAttribute('data-t')==null)return;
 var t=+p.getAttribute('data-t');userScroll=0;if(OUT)rcmd('seek',Math.floor(t));else{au.currentTime=t;if(au.paused)toggle()}});

/* ================================================================ track rows, cards, buttons, the "…" menu */
function listOf(el){var tl=closest(el,'tl');if(!tl)return null;try{return JSON.parse(tl.getAttribute('data-q'))}catch(e){return null}}
function firstList(){var tl=document.querySelector('#main .tl');return tl?listOf(tl.querySelector('.tr')||tl):null}
function api(q){var out=[];xhr('GET',P+'api/tracks?'+q,null,function(s,t){try{out=JSON.parse(t)}catch(e){}},true);return out}  /* synchronous: */
 /* iOS lets audio start only inside the tap itself */
var menuT=null;
function menu(btnEl,t){var m=$('menu');menuT=t;
 m.innerHTML='<a href="#" data-a="next">'+esc(T.play_next)+'</a><a href="#" data-a="queue">'+esc(T.add_queue)+'</a>'+
  (t.live?'<a href="#" data-a="rdel">'+esc(T.radio_del)+'</a>':'<a href="#" data-a="like">'+esc(LK[t.i]?T.fav_del:T.fav_add)+'</a>')+'<a href="#" data-a="pl">'+esc(T.pl_add)+'</a>'+
  (t.b?'<a href="'+P+'album/'+t.b+'">'+esc(T.go_album)+'</a>':'')+(t.r?'<a href="'+P+'artist/'+t.r+'">'+esc(T.go_artist)+'</a>':'');
 setCls(m,'off',false);var r=btnEl.getBoundingClientRect(),w=m.offsetWidth,h=m.offsetHeight;
 m.style.left=Math.max(8,Math.min(window.innerWidth-w-8,r.right-w))+'px';
 m.style.top=(r.bottom+h>window.innerHeight-70?Math.max(8,r.top-h):r.bottom)+'px'}
function menuOff(){setCls($('menu'),'off',true)}
$('menu').addEventListener('click',function(e){var a=e.target.getAttribute('data-a');if(a){e.preventDefault();if(a=='pl'){e.stopPropagation();plPick(this,[menuT.i]);return}if(a=='rdel'){var rid=menuT.i;xhr('POST',P+'api/radio','a=del&id='+rid,function(){nav(location.pathname+location.search,false,window.pageYOffset)})}
 else if(a=='next')insertNext(menuT);else if(a=='like')like(menuT.i,!LK[menuT.i]);else append(menuT)}
 var pa=e.target;while(pa&&pa!=this&&!pa.getAttribute('data-pla'))pa=pa.parentNode;
 if(pa&&pa!=this){e.preventDefault();e.stopPropagation();var ids=pa.getAttribute('data-ids');plAdd(pa.getAttribute('data-pla'),ids,pa.getAttribute('data-n'));return}
 menuOff()});
/* "Add to playlist": the profile's playlists in the same menu, or a new one (its name asked) */
function toast(msg){var t=$('toast');t.innerHTML=esc(msg);setCls(t,'off',false);clearTimeout(toast.t);toast.t=setTimeout(function(){setCls(t,'off',true)},2500)}
function plPick(anchor,ids){var m=$('menu');m.innerHTML='<p class="mh">…</p>';setCls(m,'off',false);
 xhr('GET',P+'api/playlists',null,function(s,t){var l=[];try{l=JSON.parse(t)}catch(e){}var j=ids.join(',');
  var h=['<p class="mh">'+esc(T.pl_add)+'</p><a href="#" data-pla="new" data-ids="'+esc(j)+'">'+esc(T.pl_new_item)+'</a>'];
  for(var i=0;i<l.length;i++)h.push('<a href="#" data-pla="'+esc(l[i].id)+'" data-ids="'+esc(j)+'" data-n="'+esc(l[i].name)+'">'+esc(l[i].name)+' <small>'+esc(l[i].n)+'</small></a>');
  m.innerHTML=h.join('');if(anchor!=m){var r=anchor.getBoundingClientRect();m.style.left=Math.max(8,Math.min(window.innerWidth-m.offsetWidth-8,r.left))+'px';
   m.style.top=(r.bottom+m.offsetHeight>window.innerHeight-70?Math.max(8,r.top-m.offsetHeight):r.bottom)+'px'}})}
function plAdd(pl,ids,name){menuOff();if(pl=='new'){name=window.prompt(T.pl_new_q,'');if(!name)return}
 xhr('POST',P+'api/pl',(pl=='new'?'a=new&name='+encodeURIComponent(name):'a=add&pl='+pl)+'&ids='+ids,function(s){if(s==200)toast(T.pl_added.replace('%s',name))})}
document.addEventListener('click',function(e){
 var n=e.target;if(!hasCls($('menu'),'off')&&!closest(n,'mo')&&!inside(n,$('menu'))&&!closest(n,'plb'))menuOff();
 var lh=closest(n,'lh');if(lh){e.preventDefault();var tr=closest(lh,'tr'),id=tr&&tr.getAttribute('data-id');if(id)like(id,!LK[id]);return}
 var q=n;while(q&&q!=document&&!(q.getAttribute&&(q.getAttribute('data-pladd')||q.getAttribute('data-plm')||q.getAttribute('data-plr')||q.getAttribute('data-pl')||q.getAttribute('data-plplay'))))q=q.parentNode;
 if(q&&q!=document){e.preventDefault();e.stopPropagation();
  if(q.getAttribute('data-pladd')){var l=api('album='+q.getAttribute('data-album')),ids=[];for(var i=0;i<l.length;i++)ids.push(l[i].i);plPick(q,ids);return}
  if(q.getAttribute('data-pl')){playList(api('pl='+q.getAttribute('data-pl')),0);return}
  if(q.getAttribute('data-plplay')){var sh=!!q.getAttribute('data-shuffle');playList(api('pl='+q.getAttribute('data-plplay')),sh?null:0,sh);return}
  var b=q.getAttribute('data-plm')?'a=move&pl='+q.getAttribute('data-plm')+'&pos='+q.getAttribute('data-pos')+'&to='+q.getAttribute('data-to')
   :'a=rm&pl='+q.getAttribute('data-plr')+'&pos='+q.getAttribute('data-pos');
  if(hasCls(q,'off'))return;xhr('POST',P+'api/pl',b,function(){nav(location.pathname+location.search,false,window.pageYOffset)});return}
 if(!hasCls($('outs'),'off')&&!inside(n,$('outs'))&&!inside(n,$('outb'))&&!inside(n,$('npout')))outsOff();
 var mo=closest(n,'mo');if(mo){e.preventDefault();var l=listOf(mo),r=closest(mo,'tr');if(l&&r)menu(mo,l[+r.getAttribute('data-i')]);return}
 var pa=closest(n,'pa');if(pa){e.preventDefault();e.stopPropagation();playList(api('album='+pa.getAttribute('data-album')),0);return}
 var a=n;while(a&&a.tagName!='A'&&a!=document)a=a.parentNode;
 if(a&&a.tagName=='A'){
  if(a.getAttribute('data-play')!=null){e.preventDefault();playList(firstList(),0);return}
  if(a.getAttribute('data-artist')){e.preventDefault();playList(api('artist='+a.getAttribute('data-artist')),a.getAttribute('data-shuffle')?null:0,!!a.getAttribute('data-shuffle'));return}
  if(a.getAttribute('data-genre')){e.preventDefault();playList(api('genre='+encodeURIComponent(a.getAttribute('data-genre'))),null,true);return}
  if(a.getAttribute('data-shuffle')){e.preventDefault();playList(firstList(),null,true);return}
  if(a.getAttribute('data-fav')){e.preventDefault();var sh=!!a.getAttribute('data-shuffle');playList(api('fav=1'),sh?null:0,sh);return}
  if(a.getAttribute('data-u')&&closest(a,'more')){e.preventDefault();more(a);return}
  if(a.getAttribute('data-meta')){e.preventDefault();findMeta(a);return}
  var h=a.getAttribute('href');
  if(h&&h.indexOf(P)==0&&!a.target&&!a.getAttribute('data-full')&&!e.ctrlKey&&!e.metaKey&&!e.shiftKey&&h.indexOf('/stream/')<0&&h.indexOf('/settings')<0){e.preventDefault();npClose();nav(h,true)}
  return}
 var tr=closest(n,'tr');if(tr&&closest(tr,'tl')&&closest(tr,'tl').parentNode.id.indexOf('np')!=0){
  var l=listOf(tr);if(l)playList(l,+tr.getAttribute('data-i'))}
 var bio=closest(n,'bio');if(bio)setCls(bio,'open',!hasCls(bio,'open'))
},false);

/* Settings → playback devices: what music-out found in the network */
function outsList(){var box=$('outlist');if(!box)return;var L={};try{L=JSON.parse(box.getAttribute('data-t'))}catch(e){}
 xhr('GET',P+'api/out/devices',null,function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}
  if(!r){box.innerHTML='<p class="muted">'+esc(L.off)+'</p>';return}var ds=r.devices||[];
  if(!ds.length){box.innerHTML='<p class="muted">'+esc(L.none)+'</p>';return}
  var h=[];
  for(var i=0;i<ds.length;i++){var d=ds[i],st=d.alive===false?L.gone:(L[d.st]?L[d.st]+(d.title?': '+d.title:''):'');
   var q='';
   if(d.brs){q='<select class="btn obr" data-d="'+esc(d.d)+'"><option value="0">'+esc(d.kind=='squeeze'?L.q_flac:L.q_orig)+'</option>';
    for(var j=0;j<BRS.length;j++)q+='<option value="'+BRS[j]+'"'+(d.br==BRS[j]?' selected':'')+'>MP3 '+BRS[j]+' kbps</option>';q+='</select>'}
   else q='<span class="muted">'+esc(d.kind=='airplay'?L.q_ap:L.q_bt)+'</span>';
   h.push('<div class="srow">'+(I[d.kind]||'')+'<b>'+esc(d.name)+'</b> <span class="muted">'+esc(d.addr||'')+'</span><br><small>'+esc([L[d.kind]||d.kind,d.model].filter(function(x){return x}).join(' · '))+(st?' · <span class="st">'+esc(st)+'</span>':'')+'</small>'+
    '<div class="oq"><small>'+esc(L.q_h)+':</small> '+q+'</div></div>')}
  box.innerHTML=h.join('');
  var sels=box.querySelectorAll('select.obr');for(var k=0;k<sels.length;k++)sels[k].onchange=function(){xhr('POST',P+'api/out/cmd','d='+encodeURIComponent(this.getAttribute('data-d'))+'&c=br&v='+this.value,function(){})}})}
var BRS=[320,256,192,128,96];

/* Settings → Bluetooth speakers (music-out): the paired ones (forget), a 12 s search for new ones (pair) */
function btInit(){var box=$('btbox');if(!box)return;var B={};try{B=JSON.parse(box.getAttribute('data-t'))}catch(e){}
 function row(d,act,label){return '<div class="srow">'+I.bt+'<b>'+esc(d.name)+'</b> <span class="muted">'+esc(d.mac)+'</span> <a href="#" class="btn" data-a="'+act+'" data-m="'+esc(d.mac)+'">'+esc(label)+'</a></div>'}
 function list(extra){xhr('GET',P+'api/out/bt/list',null,function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}
  if(!r||!r.adapter){box.innerHTML='<p class="muted">'+esc(B.none)+'</p>';return}
  if(r.host&&$('sqhost'))$('sqhost').innerHTML=esc(r.host);
  var h=[];for(var i=0;i<r.paired.length;i++)h.push(row(r.paired[i],'forget',B.forget));
  if(!r.paired.length)h.push('<p class="muted">'+esc(B.empty)+'</p>');
  box.innerHTML=h.join('')+'<div id="btfound">'+(extra||'')+'</div><p><a href="#" class="btn red" data-a="scan">'+esc(B.scan)+'</a></p>'})}
 box.onclick=function(e){var a=e.target;while(a&&a!=box&&a.nodeName!='A')a=a.parentNode;if(!a||a==box)return;e.preventDefault();
  var act=a.getAttribute('data-a'),m=a.getAttribute('data-m');if(a.getAttribute('data-busy'))return;a.setAttribute('data-busy','1');
  if(act=='scan'){a.innerHTML=esc(B.scanning);xhr('GET',P+'api/out/bt/scan',null,function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}
    var f=(r&&r.found)||[],h=[f.length?'<p>'+esc(B.found)+'</p>':'<p class="muted">'+esc(B.nofound)+'</p>'];
    for(var i=0;i<f.length;i++)h.push(row(f[i],'pair',B.pair));list(h.join(''))})}
  else if(act=='pair'){a.innerHTML=esc(B.pairing);xhr('POST',P+'api/out/bt/pair','m='+encodeURIComponent(m),function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}
    if(r&&r.ok)list();else{a.removeAttribute('data-busy');a.innerHTML=esc(B.failed+(r&&r.msg?': '+r.msg:''))}})}
  else if(act=='forget'){xhr('POST',P+'api/out/bt/forget','m='+encodeURIComponent(m),function(){list()})}};
 list()}

/* "Find missing metadata" on an album / artist page: the server looks now (a few seconds: MusicBrainz is slow on
   purpose), then the page is shown again with what was found */
function findMeta(a){if(a.getAttribute('data-busy'))return;a.setAttribute('data-busy','1');var lbl=a.lastChild;
 var txt=lbl.nodeValue;lbl.nodeValue=a.getAttribute('data-busy-t');setCls(a,'spin',true);
 xhr('POST',P+'api/meta',a.getAttribute('data-meta'),function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}setCls(a,'spin',false);
  if(r&&r.found&&r.found.length){nav(location.pathname+location.search,false,window.pageYOffset);return}
  lbl.nodeValue=a.getAttribute(r&&r.ok?'data-none-t':'data-fail-t');setTimeout(function(){lbl.nodeValue=txt;a.removeAttribute('data-busy')},4000)})}

/* a playlist's "Add songs" search: the form is sent in place (the music goes on); + adds the song (or the whole album) and shows the list again */
document.addEventListener('click',function(e){var a=e.target;while(a&&a!=document&&!(a.className&&(' '+a.className+' ').indexOf(' plp ')>=0))a=a.parentNode;
 if(!a||a==document||!a.getAttribute('data-pla'))return;e.preventDefault();e.stopPropagation();if(a.getAttribute('data-busy'))return;a.setAttribute('data-busy','1');
 var ids=a.getAttribute('data-ids');if(a.getAttribute('data-album')){var l=api('album='+a.getAttribute('data-album')),x=[];for(var i=0;i<l.length;i++)x.push(l[i].i);ids=x.join(',')}
 xhr('POST',P+'api/pl','a=add&pl='+a.getAttribute('data-pla')+'&ids='+ids,function(){nav(location.pathname+location.search,false,window.pageYOffset)})},true);

document.addEventListener('submit',function(e){var f=e.target;if(!f.className||f.className.indexOf('plfind')<0)return;e.preventDefault();
 nav(f.getAttribute('action')+'?e=1&q='+encodeURIComponent(f.q.value),true)},false);

/* the station catalogue: ▶ listens before adding, + adds, "Add all found" adds the page */
document.addEventListener('click',function(e){var a=e.target;while(a&&a!=document&&a.nodeName!='A')a=a.parentNode;if(!a||a==document)return;
 var row=closest(a,'rrow');
 if(row&&(hasCls(a,'rplay')||hasCls(a,'radd'))){e.preventDefault();e.stopPropagation();var d={};try{d=JSON.parse(row.getAttribute('data-j'))}catch(x){}
  if(hasCls(a,'rplay')){playList([{i:row.getAttribute('data-id'),t:d.name,a:[d.tags,d.country].filter(function(x){return x}).join(' · '),live:1,d:0,x:0,b:'',r:'',l:''}],0);return}
  xhr('POST',P+'api/radio','a=add&d='+encodeURIComponent(row.getAttribute('data-j')),function(s){if(s==200){a.className='plp in';a.innerHTML=$('raddall')?'✓':'✓';toast(T.radio_added+': '+d.name)}});return}
 if(a.id=='raddall'){e.preventDefault();e.stopPropagation();a.innerHTML='…';
  xhr('POST',P+'api/radio','a=addall&d='+encodeURIComponent('['+a.getAttribute('data-d')+']'),function(){nav(P+'radio',true)})}},true);
document.addEventListener('submit',function(e){var f=e.target;if(!f.className||f.className.indexOf('rcat')<0)return;e.preventDefault();
 nav(f.getAttribute('action')+'?q='+encodeURIComponent(f.q.value)+'&cc='+encodeURIComponent(f.cc.value)+'&tag='+encodeURIComponent(f.tag.value),true)},false);

/* a playlist's cover (Edit): automatic, an album's, or a picture of one's own (sent as it is) */
document.addEventListener('click',function(e){var a=e.target;while(a&&a!=document&&!(a.getAttribute&&a.getAttribute('data-plcov')!=null))a=a.parentNode;
 if(!a||a==document)return;e.preventDefault();e.stopPropagation();
 xhr('POST',P+'api/pl','a=cover&pl='+a.getAttribute('data-pl')+'&album='+a.getAttribute('data-plcov'),function(){nav(location.pathname+location.search,false,window.pageYOffset)})},true);
document.addEventListener('change',function(e){var f=e.target;if(!f.getAttribute||!f.getAttribute('data-plup')||!f.files||!f.files[0])return;
 var x=new XMLHttpRequest();x.open('POST',P+'api/plcover?pl='+f.getAttribute('data-plup'),true);
 x.onreadystatechange=function(){if(x.readyState==4)nav(location.pathname+location.search,false,window.pageYOffset)};x.send(f.files[0])},false);

/* "Show more": the next cards or rows */
function more(a){if(a.getAttribute('data-busy'))return;a.setAttribute('data-busy','1');var p=a.parentNode,txt=a.innerHTML;a.innerHTML='…';
 xhr('GET',a.getAttribute('data-u'),null,function(s,t){if(s!=200){a.innerHTML=txt;a.removeAttribute('data-busy');return}
  var parts=t.split('<!--more-->'),prev=p.previousElementSibling;
  if(prev&&hasCls(prev,'grid'))prev.insertAdjacentHTML('beforeend',parts[0]);else p.insertAdjacentHTML('beforebegin',parts[0]);
  p.insertAdjacentHTML('afterend',parts[1]||'');p.parentNode.removeChild(p);marks();watchMore()})}
/* as in Movies: the next part comes by itself a screen before the end of the list (current browsers and the Android
   app); without IntersectionObserver (old iPads) the button stays to be pressed */
var io=window.IntersectionObserver?new IntersectionObserver(function(es){for(var i=0;i<es.length;i++)if(es[i].isIntersecting){
 io.unobserve(es[i].target);more(es[i].target)}},{rootMargin:'0px 0px 1000px 0px'}):null;
function watchMore(){if(!io)return;var b=document.querySelectorAll('#main .more a[data-u]');for(var i=0;i<b.length;i++)if(!b[i].getAttribute('data-busy'))io.observe(b[i])}

/* ================================================================ pages swapped in place */
var navX=null,navN=0;
function nav(u,push,scroll){var n=++navN;if(navX){var old=navX;navX=null;old.abort()}   /* an aborted one answers status 0: ignored below */
 if(push){try{history.replaceState({y:window.pageYOffset},'',location.href)}catch(e){}}
 navX=xhr('GET',u,null,function(s,t){if(n!=navN)return;navX=null;var r=null;try{r=JSON.parse(t)}catch(e){}
  if(!r){location.href=u;return}           /* the page itself failed (not JSON): load it the usual way */
  $('main').innerHTML=r.h;var d=document.createElement('div');d.innerHTML=r.t;document.title=cur()&&!au.paused?document.title:(d.textContent||r.t);
  if(push)history.pushState({y:0},'',u);
  document.body.setAttribute('data-nav',r.n);   /* the header's back arrow shows on Settings only (app.css) */
  var tabs=$('tabs').childNodes;for(var i=0;i<tabs.length;i++)if(tabs[i].getAttribute)setCls(tabs[i],'on',tabs[i].getAttribute('data-k')==r.n);
  var q=u.indexOf(P+'search')==0&&/[?&]q=([^&]*)/.exec(u);$('sf').q.value=q?decodeURIComponent(q[1].replace(/\+/g,' ')):'';
  window.scrollTo(0,scroll||0);marks();menuOff();outsOff();btInit();outsList();watchMore();if(TV)tvFirst()})}
/* a search suggestion (shared/static/suggest.js): a song plays at once, the rest open in place */
window.SG_pick=function(it){if(it.p){playList([it.p],0);return true}if(it.u&&it.u.indexOf(P)==0){npClose();nav(it.u,true);return true}return false};
window.addEventListener('popstate',function(e){npClose();nav(location.pathname+location.search,false,e.state&&e.state.y)});
$('sf').addEventListener('submit',function(e){e.preventDefault();var v=$('sf').q.value.replace(/^\s+|\s+$/g,'');if(!v)return;
 if($('sf').q.blur)$('sf').q.blur();nav(P+'search?q='+encodeURIComponent(v),true)});

/* ================================================================ keys: space, media keys, the TV remote (Android app) */
var TV=/(^| )tv( |$)/.test(document.documentElement.className);
document.addEventListener('keydown',function(e){var tg=e.target.tagName;if(tg=='INPUT'||tg=='TEXTAREA')return;
 if(e.keyCode==32&&!TV){e.preventDefault();toggle()}
 if(e.keyCode==27&&npShown){npClose()}});
function pause(){if(REM()){if(isOn())rcmd('pause')}else{au.pause();if(OUT)rcmd('pause')}}
window.tvKey=function(k){if(k=='playpause')toggle();else if(k=='play'){if(!isOn())toggle()}else if(k=='pause')pause();
 else if(k=='next')next(false);else if(k=='prev')prev();else if(k=='ff')seekBy(15);else if(k=='rew')seekBy(-15)};
window.tvBack=function(){if(!hasCls($('outs'),'off')){outsOff();return true}if(!hasCls($('menu'),'off')){menuOff();return true}if(npShown){npClose();return true}return false};
if(navigator.mediaSession){try{var ms=navigator.mediaSession;ms.setActionHandler('play',toggle);ms.setActionHandler('pause',pause);
 ms.setActionHandler('previoustrack',prev);ms.setActionHandler('nexttrack',function(){next(false)})}catch(e){}}
/* TV: rows become focusable; the arrows use the WebView's own focus moving */
function tvFirst(){if(!TV)return;var l=document.querySelectorAll('#main .tr');for(var i=0;i<l.length;i++)l[i].tabIndex=0;
 var f=document.querySelector('#main a.th,#main .tr,#main a');if(f&&f.focus)f.focus()}
if(TV){document.addEventListener('keydown',function(e){if(e.keyCode==13&&document.activeElement&&hasCls(document.activeElement,'tr')){document.activeElement.click()}});tvFirst()}

/* iOS home-screen app: other links are followed inside the app (iOS would open them in Safari); this listener comes
   after the page-swapping one, which marks the links it handles (defaultPrevented) */
if(window.navigator.standalone)document.addEventListener('click',function(e){var a=e.target;while(a&&a.nodeName!='A')a=a.parentNode;
 if(a&&a.href&&!e.defaultPrevented&&!a.getAttribute('target')&&(a.getAttribute('href')||'#').charAt(0)!='#'){e.preventDefault();location.href=a.href}},false);

/* a long job the user started keeps the shared loading bar running (LampBar of nginx/home/progress.js: loaded
   deferred, so it is looked up when used; held across page loads): a form with data-hold (the library scan in
   Settings, a new library folder) holds 'music-'+its value from the submit; while it is held api/scan is asked every
   2 s (the pages swap in place, the loop goes on) and the hold ends when no scan runs; not on the page that sent the
   form (leaving: the post may not have reached the server yet), the page it leads to does */
function scanHeld(){return !!window.LampBar&&LampBar.held('music-scan')}
var scanT=null,leaving=false;
function scanPoll(){clearTimeout(scanT);scanT=null;if(!scanHeld())return;
 xhr('GET',P+'api/scan',null,function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}
  if(r&&!r.scanning&&!leaving)LampBar.release('music-scan');clearTimeout(scanT);scanT=setTimeout(scanPoll,2000)})}
document.addEventListener('submit',function(e){var k=e.target.getAttribute&&e.target.getAttribute('data-hold');
 if(k&&!e.defaultPrevented&&window.LampBar){leaving=true;LampBar.hold('music-'+k)}},false);
function scanSoon(){clearTimeout(scanT);scanT=setTimeout(scanPoll,1000)}
if(document.readyState=='loading')document.addEventListener('DOMContentLoaded',scanSoon,false);else scanSoon();
window.addEventListener('pageshow',function(e){if(e.persisted){leaving=false;scanSoon()}},false);

/* start: the queue of the last visit, paused where it stopped (or the device it plays on) */
volView();
if(REM()){show();devLine();startPoll()}
else if(Q.list.length&&cur()){if(OUT){devLine();startPoll()}if(!cur().live){au.src=src(cur());au.preload='metadata'}show()}else show();   /* a station: its stream opens on play only */
playing();btInit();outsList();watchMore();
})();
