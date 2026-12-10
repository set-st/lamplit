(function(){
var D=window.D,v=document.getElementById('v'),msg=document.getElementById('pmsg');
if(!v)return;
var X=window.T$.xhr,E=window.T$.enc,want=D.pos>5?D.pos:0,applied=false,lastSave=0,errs=0,wantPlay=false,gen=0;
var IOS=/iP(ad|hone|od)/.test(navigator.userAgent);
/* Browsers without native HLS (Firefox) play through hls.js (Media Source Extensions), loaded only when needed. */
var NOHLS=!IOS&&!v.canPlayType('application/vnd.apple.mpegurl')&&!!(window.MediaSource||window.ManagedMediaSource),hls=null,hlsQ=null;
function useHls(cb){if(window.Hls)return cb();if(hlsQ){hlsQ.push(cb);return}hlsQ=[cb];
 var sc=document.createElement('script');sc.src=D.P+'hls.min.js';sc.onload=function(){var q=hlsQ;hlsQ=[];for(var i=0;i<q.length;i++)q[i]()};
 sc.onerror=function(){hlsQ=null;msg.innerHTML=D.t.err;msg.style.display='block'};document.head.appendChild(sc)}
function detach(){if(hls){try{hls.destroy()}catch(e){}hls=null}}
function attach(src,play){detach();
 if(!NOHLS||!/\.m3u8/.test(src)){v.src=src;v.load();if(play){var p=v.play();if(p&&p.catch)p.catch(function(){})}return}
 var g=gen;useHls(function(){if(g!=gen||!window.Hls||!Hls.isSupported()){if(g==gen){v.src=src;v.load()}return}
  /* the server may hold a segment request for up to 100 s while it downloads that part */
  var pol={default:{maxTimeToFirstByteMs:110000,maxLoadTimeMs:180000,timeoutRetry:{maxNumRetry:2,retryDelayMs:1000,maxRetryDelayMs:4000},
   errorRetry:{maxNumRetry:6,retryDelayMs:1000,maxRetryDelayMs:8000}}};
  var h=hls=new Hls({startPosition:want>0?want:-1,enableCEA708Captions:false,renderTextTracksNatively:true,maxBufferLength:30,
   fragLoadPolicy:pol,playlistLoadPolicy:pol,manifestLoadPolicy:pol});
  h.on(Hls.Events.ERROR,function(ev,d){if(!d.fatal||h!=hls)return;
   if(d.type==Hls.ErrorTypes.MEDIA_ERROR&&!h._rec){h._rec=1;h.recoverMediaError();return}
   onErr()});
  h.loadSource(src);h.attachMedia(v);
  if(play){var p=v.play();if(p&&p.catch)p.catch(function(){})}})}
/* Set the stream. iOS: right away (Safari waits for the playlist, and play() must run inside the tap).
   Other browsers give up on a slow playlist after ~3 s, so wait until the server says it is ready. */
function setSrc(src,t,play){want=t||0;applied=false;errs=0;v.setAttribute('data-src',src);
 if(IOS){v.src=src;v.load();if(play)v.play();return}
 if(D.live){++gen;attach(src,play);return}
 var g=++gen;detach();v.removeAttribute('src');try{v.load()}catch(e){}msg.innerHTML=D.t.prep;msg.style.display='block';wantPlay=wantPlay||play;
 if(wantPlay&&window.LampBar)LampBar.wait(v,120000);   /* the top loading bar until the picture comes */
 X('GET',D.P+'api/ready?'+E({v:D.id,q:D.q}),null,function(s,txt){if(g!=gen)return;var j={};try{j=JSON.parse(txt)}catch(e){}
  if(!j.ok){if(window.LampBar)LampBar.unwait(v);msg.innerHTML=D.t.err+'<br><small>'+(j.err||'').replace(/</g,'&lt;')+'</small>';return}
  msg.style.display='none';attach(src,wantPlay)})}
msg.onclick=function(){wantPlay=true};
/* waiting indicator: seeking into a part the server has not downloaded yet can take a while */
var pw=document.getElementById('pwait'),wT=null,pT=null,target=0,busy=false;
function fmt(t){t=Math.floor(t);var h=Math.floor(t/3600),m=Math.floor(t/60)%60,s=t%60;return (h?h+':'+(m<10?'0':''):'')+m+':'+(s<10?'0':'')+s}
function poll(){clearTimeout(pT);if(!busy)return;
 X('GET',D.P+'api/status?'+E({v:D.id,q:D.q}),null,function(st,t){if(!busy)return;var j={};try{j=JSON.parse(t)}catch(e){}
  if(j.jump_from!=null&&target>=j.jump_from-1)
   pw.innerHTML='<b>'+(target>j.jump_t+1?D.t.jump:D.t.loading)+'</b>';
  else if(j.state=='running'&&j.dur&&target>j.ready_t+1)
   pw.innerHTML='<b>'+D.t.dlsrv+'</b>'+fmt(j.ready_t)+' / '+fmt(j.dur)+' &middot; '+D.t.dlto+' '+fmt(target)+' ('+Math.floor(100*j.ready_t/j.dur)+'%)';
  else pw.innerHTML='<b>'+D.t.loading+'</b>';
  pT=setTimeout(poll,1500)})}
function waitOn(){if(D.live)return;target=v.currentTime||target;if(busy)return;busy=true;clearTimeout(wT);
 wT=setTimeout(function(){if(busy){pw.innerHTML='<b>'+D.t.loading+'</b>';pw.style.display='block';poll()}},700)}
function waitOff(){busy=false;clearTimeout(wT);clearTimeout(pT);pw.style.display='none'}
v.addEventListener('seeking',function(){target=v.currentTime;waitOn()},false);
v.addEventListener('waiting',waitOn,false);
['playing','seeked','pause','error','ended','canplay'].forEach(function(n){v.addEventListener(n,function(){if((n=='seeked'||n=='canplay')&&(v.readyState<3||v.seeking))return;waitOff()},false)});
v.addEventListener('timeupdate',function(){if(busy&&!v.seeking&&v.readyState>=3)waitOff()},false);
function seekable(){try{var s=v.seekable;return s&&s.length?s.end(s.length-1):0}catch(e){return 0}}
function apply(){if(applied)return;var end=seekable();
 if(want<=0){if(end>0&&v.currentTime>8&&!D.live){try{v.currentTime=0}catch(e){}}applied=end>0;return}
 if(end>=want+1||v.duration&&isFinite(v.duration)&&v.duration>=want){try{v.currentTime=want;applied=true}catch(e){}}}
['loadedmetadata','durationchange','progress','playing','timeupdate','canplay'].forEach(function(n){v.addEventListener(n,apply,false)});
function save(force){var t=v.currentTime||0,now=+new Date;if(!force&&now-lastSave<10000)return;lastSave=now;
 if(t<1||D.live)return;var dur=isFinite(v.duration)?v.duration:(D.len||0);
 X('POST',D.P+'api/pos',E({v:D.id,pos:Math.floor(t),len:Math.floor(D.len||dur||0),title:D.title,ch:D.ch,cid:D.cid,dur:D.dur||'',f:force?1:0}))}
v.addEventListener('timeupdate',function(){save(false)},false);
v.addEventListener('pause',function(){save(true)},false);
window.addEventListener('pagehide',function(){save(true)},false);
v.addEventListener('playing',function(){msg.style.display='none'},false);
v.addEventListener('waiting',function(){},false);
v.addEventListener('ratechange',function(){},false);
v.addEventListener('loadedmetadata',function(){if(D.sp&&D.sp!=1){try{v.playbackRate=+D.sp}catch(e){}}},false);
function onErr(){if(++errs>2)return;
 X('GET',D.P+'api/status?'+E({v:D.id,q:D.q}),null,function(s,t){var j={};try{j=JSON.parse(t)}catch(e){}
  if(j.state=='running'||j.state=='starting'){setTimeout(function(){reload(v.currentTime||want)},2000);return}
  msg.innerHTML=D.t.err+'<br><small>'+(j.err||'').replace(/</g,'&lt;')+'</small><br><a class="btn" href="#" id="rt">'+D.t.retry+'</a>';msg.style.display='block';
  document.getElementById('rt').onclick=function(e){e.preventDefault();msg.style.display='none';errs=0;reload(want)}})}
v.addEventListener('error',function(){if(!hls)onErr()},false);
function reload(t){setSrc(v.getAttribute('data-src').replace(/[?&]r=\d+$/,''),t,true)}
/* Desktop browsers: read the stream before play, so the resume position and its frame show right away
   (hls.js does this anyway). iOS keeps preload="none": the old iPad saves traffic and play() must come from the tap. */
if(!IOS)v.preload='auto';
if(!v.getAttribute('src'))setSrc(v.getAttribute('data-src'),want,false);
else if(NOHLS){var s0=v.getAttribute('src');v.removeAttribute('src');++gen;attach(s0,false)}   /* ready already: saved, cached, live */
else if(!IOS)v.load();
/* captions list arrives once the server has the stream info */
var cw=document.getElementById('cwrap');
if(cw)X('GET',D.P+'api/subs?v='+D.id,null,function(s,t){var a=[];try{a=JSON.parse(t)}catch(e){}if(!a||!a.length)return;
 var sel=document.createElement('select');sel.className='btn';sel.id='csel';
 function opt(val,txt){var o=document.createElement('option');o.value=val;o.text=txt;sel.appendChild(o)}
 opt('',D.t.cc);for(var i=0;i<a.length;i++)opt(String(a[i].l),String(a[i].name)+(a[i].auto?' (auto)':''));
 cw.innerHTML='';cw.appendChild(sel);cs=sel;cs.onchange=ccs});
/* quality / speed / captions */
var qs=document.getElementById('qsel');if(qs)qs.onchange=function(){D.q=qs.value;
 X('POST',D.P+'api/set',E({q:qs.value}));var src=D.P+'hls/'+D.id+'/'+qs.value+'/index.m3u8';setSrc(src,v.currentTime||want,true)};
var ss=document.getElementById('ssel');if(ss)ss.onchange=function(){try{v.playbackRate=+ss.value}catch(e){}D.sp=ss.value;X('POST',D.P+'api/set',E({sp:ss.value}))};
var cs=document.getElementById('csel');function ccs(){var tr=v.textTracks||[];
 for(var i=0;i<tr.length;i++)tr[i].mode=(tr[i].language==cs.value)?'showing':'disabled';
 if(cs.value&&!document.getElementById('tr-'+cs.value)){var t=document.createElement('track');t.kind='subtitles';t.srclang=cs.value;t.id='tr-'+cs.value;
  t.src=D.P+'subs/'+D.id+'/'+cs.value+'.vtt';t.label=cs.options[cs.selectedIndex].text;v.appendChild(t);
  setTimeout(function(){var tr=v.textTracks;for(var i=0;i<tr.length;i++)tr[i].mode=(tr[i].language==cs.value)?'showing':'disabled'},300)}}
if(cs)cs.onchange=ccs;
/* timestamps and chapters */
document.addEventListener('click',function(e){var a=e.target;while(a&&a.nodeName!='A')a=a.parentNode;
 if(a&&a.getAttribute('data-t')!==null){e.preventDefault();var t=+a.getAttribute('data-t');
  try{v.currentTime=t}catch(x){want=t;applied=false}v.play();window.scrollTo(0,0)}},false);
/* autoplay: next video in the same <video> element (iOS allows play() after the first user tap) */
/* near the end, with autoplay on: the server gets the next video ready, so it starts without "Preparing video…" */
var prepped='';
v.addEventListener('timeupdate',function(){
 if(D.ap!='1'||!D.next||D.live)return;var d=D.len||v.duration||0,m=/[?&]v=([\w-]{11})/.exec(D.next);
 if(!m||m[1]==prepped||!d||!isFinite(d)||d-v.currentTime>30)return;prepped=m[1];X('POST',D.P+'api/prep',E({v:m[1]}))},false);
var ap=document.getElementById('ap');if(ap)ap.onchange=function(){D.ap=ap.checked?'1':'0';X('POST',D.P+'api/set',E({ap:D.ap}))};
v.addEventListener('ended',function(){save(true);X('POST',D.P+'api/pos',E({v:D.id,pos:Math.floor(D.len||v.duration||0),len:Math.floor(D.len||v.duration||0),title:D.title,ch:D.ch,cid:D.cid,dur:D.dur||'',f:1}));
 if(D.ap!='1'||!D.next)return;
 X('GET',D.next,null,function(s,t){if(s!=200){location.href=D.next;return}
  var d=document.createElement('div');d.innerHTML=t.replace(/^[\s\S]*?<body[^>]*>/,'').replace(/<\/body>[\s\S]*$/,'');
  var nd=d.querySelector('#pd');if(!nd){location.href=D.next;return}
  var nD;try{nD=JSON.parse(nd.textContent||nd.innerHTML)}catch(x){location.href=D.next;return}
  ['info','side'].forEach(function(id){var a=document.getElementById(id),b=d.querySelector('#'+id);if(a&&b)a.innerHTML=b.innerHTML});
  var url=D.next;for(var k in nD)D[k]=nD[k];document.title=D.title;
  try{history.replaceState(null,'',url)}catch(x){}
  v.poster=D.poster;while(v.firstChild)v.removeChild(v.firstChild);
  setSrc(D.src,D.pos>5?D.pos:0,true);window.scrollTo(0,0);if(window.loadInpl)loadInpl();
  var q2=document.getElementById('qsel'),s2=document.getElementById('ssel'),c2=document.getElementById('csel'),a2=document.getElementById('ap');
  if(q2)q2.onchange=qs.onchange,qs=q2;if(s2)s2.onchange=ss.onchange,ss=s2;if(c2&&cs)c2.onchange=cs.onchange,cs=c2;if(a2&&ap)a2.onchange=ap.onchange,ap=a2;
  })},false);
})();
