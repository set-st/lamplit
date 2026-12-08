(function(){
var D=window.D,M=window.M$,v=M.$('v'),msg=M.$('pmsg'),pw=M.$('pwait');if(!v)return;
var IOS=/iP(ad|hone|od)/.test(navigator.userAgent),AND=/Android/i.test(navigator.userAgent);
var NOHLS=!IOS&&!v.canPlayType('application/vnd.apple.mpegurl')&&!!(window.MediaSource||window.ManagedMediaSource);
var TVM=!!M.TV;if(TVM)v.removeAttribute('controls');
var hls=null,gen=0,want=0,applied=true,armed=false,deferred=false,lastSave=0,mode='',origFailed=false;
function canOrig(){if(!D.mime)return false;var r=v.canPlayType(D.mime);return r=='probably'||r=='maybe'}
function fit(){var s=Math.min(screen.width,screen.height)*(window.devicePixelRatio||1),cap=s>=1000?1080:(s>=700?720:480);
 for(var i=0;i<D.qs.length;i++)if(D.qs[i]<=cap)return ''+D.qs[i];return ''+D.qs[D.qs.length-1]}
function pick(){var p=D.pref;if(p=='orig'||(p=='auto'&&canOrig()))return 'orig';
 if(p!='auto'){for(var i=0;i<D.qs.length;i++)if(D.qs[i]<=+p)return ''+D.qs[i];return ''+D.qs[D.qs.length-1]}return fit()}
function srcOf(m){return m=='orig'?D.P+'f/'+D.id+'/'+encodeURIComponent(D.name):D.P+'hls/'+D.id+'/'+m+'/a'+D.a+'/'+SID+'/index.m3u8'}
var SID=Math.random().toString(36).slice(2,10)||'x';
function useHls(cb){if(window.Hls)return cb();var sc=document.createElement('script');sc.src=D.P+'hls.min.js';sc.onload=cb;document.head.appendChild(sc)}
function detach(){if(hls){try{hls.destroy()}catch(e){}hls=null}}
function play(){var p=v.play();if(p&&p.catch)p.catch(function(){})}
/* nothing that starts transcoding happens before Play: hls.js loads only the playlist (autoStartLoad off),
   native HLS gets preload=none, the original only its metadata; the resume point is shown as a label meanwhile */
function load(m,t,go){mode=m;want=t||0;applied=!want;armed=!!go||m=='orig';var g=++gen;detach();var src=srcOf(m);msg.style.display='none';
 v.preload=(m=='orig'&&!IOS)?'metadata':'none';
 /* desktop Chrome/Safari play HLS themselves and fetch the first segments despite preload=none: they get the
    address only on Play (our button over the frame, or their own control) */
 if(!go&&(TVM||(m!='orig'&&!IOS&&!NOHLS))){deferred=true;v.removeAttribute('src');try{v.load()}catch(e){}big(true);var q0=M.$('qsel');if(q0)q0.value=m;return}
 deferred=false;big(false);
 var qs=M.$('qsel');if(qs)qs.value=m;
 if(m!='orig'&&NOHLS){useHls(function(){if(g!=gen)return;
   var pol={default:{maxTimeToFirstByteMs:100000,maxLoadTimeMs:160000,timeoutRetry:{maxNumRetry:2,retryDelayMs:1000,maxRetryDelayMs:4000},errorRetry:{maxNumRetry:6,retryDelayMs:1000,maxRetryDelayMs:8000}}};
   var h=hls=new Hls({startPosition:want>0?want:-1,autoStartLoad:!!go,maxBufferLength:30,fragLoadPolicy:pol,playlistLoadPolicy:pol,manifestLoadPolicy:pol});
   h.on(Hls.Events.ERROR,function(e,d){if(!d.fatal||h!=hls)return;if(d.type==Hls.ErrorTypes.MEDIA_ERROR&&!h._r){h._r=1;h.recoverMediaError();return}fail()});
   h.loadSource(src);h.attachMedia(v);if(go)play()});return}
 v.src=src;v.load();if(go)play()}
function big(on){var b=M.$('pbig');if(b)b.style.display=on?'block':'none';v.className=v.className.replace(/(^| )big( |$)/g,' ')+(on?' big':'')}
function go(){if(deferred){deferred=false;big(false);load(mode,want,true)}else play()}
var pb=M.$('pbig');if(pb)pb.onclick=function(e){e.preventDefault();go()};
v.addEventListener('play',function(){if(deferred){go();return}if(!armed){armed=true;if(hls&&!hls._go){hls._go=1;hls.startLoad(want>0?want:-1)}apply()}
 var r=M.$('pres');if(r)r.style.display='none'},false);
function apply(){if(applied||!armed)return;var ok=false;try{var s=v.seekable;ok=s&&s.length&&s.end(s.length-1)>=want-1}catch(e){}
 if(ok||v.readyState>=1&&isFinite(v.duration)&&v.duration>=want){try{v.currentTime=want;applied=true}catch(e){}}}
['loadedmetadata','durationchange','canplay','progress'].forEach(function(n){v.addEventListener(n,apply,false)});
function fail(){if(mode=='orig'&&!origFailed){origFailed=true;msg.innerHTML=D.t.orig_fail;msg.style.display='block';
  var t=v.currentTime||want;setTimeout(function(){load(fit(),t,true)},800);return}
 msg.innerHTML=D.t.err+'<br><a class="btn" href="#" id="rt">'+D.t.retry+'</a>';msg.style.display='block';
 M.$('rt').onclick=function(e){e.preventDefault();load(mode,v.currentTime||want,true)}}
v.addEventListener('error',function(){if(!hls)fail()},false);
/* waiting indicator */
var wT=null;function wOn(){clearTimeout(wT);wT=setTimeout(function(){pw.innerHTML=v.readyState?D.t.loading:D.t.prep;pw.style.display='block'},700)}
function wOff(){clearTimeout(wT);pw.style.display='none'}
v.addEventListener('waiting',wOn,false);v.addEventListener('seeking',wOn,false);
/* the transcoding this starts shows up in the header indicator right away */
['playing','seeked'].forEach(function(n){v.addEventListener(n,function(){if(M.act)setTimeout(M.act,1500)},false)});
['playing','pause','seeked','canplay','error','ended'].forEach(function(n){v.addEventListener(n,function(){if((n=='seeked'||n=='canplay')&&v.readyState<3)return;wOff()},false)});
/* position */
/* only a position that moved here is saved: a tab left open elsewhere does not overwrite a newer one on leaving */
var lastT=D.pos||0;
function save(f){var t=v.currentTime||0,now=+new Date;if(!f&&now-lastSave<10000)return;if(t<2||Math.abs(t-lastT)<1)return;lastSave=now;lastT=t;
 M.xhr('POST',D.P+'api/pos',M.enc({id:D.id,p:Math.floor(t),d:Math.floor(D.dur||v.duration||0)}))}
v.addEventListener('timeupdate',function(){save(false)},false);
v.addEventListener('pause',function(){save(true)},false);
v.addEventListener('playing',function(){big(false);if(!/(^| )pl( |$)/.test(v.className))v.className+=' pl'},false);
['pause','ended','emptied'].forEach(function(n){v.addEventListener(n,function(){v.className=v.className.replace(/(^| )pl( |$)/g,' ')},false)});
window.addEventListener('pagehide',function(){save(true)},false);
/* controls */
var qs=M.$('qsel');if(qs){var o=qs.querySelector('option[value=orig]');if(o&&!canOrig())o.text=D.t.orig_no;
 qs.onchange=function(){origFailed=false;load(qs.value,v.currentTime||want,!v.paused);M.xhr('POST',D.P+'api/set',M.enc({q:qs.value}))}}
var as=M.$('asel');if(as)as.onchange=function(){D.a=+as.value;load(mode=='orig'?fit():mode,v.currentTime||want,!v.paused)};
var cs=M.$('csel');if(cs)cs.onchange=function(){var tr=v.textTracks||[],key=cs.value;
 for(var i=0;i<tr.length;i++)tr[i].mode='disabled';if(!key)return;
 var el=M.$('tr-'+key);if(!el){el=document.createElement('track');el.kind='subtitles';el.id='tr-'+key;el.label=cs.options[cs.selectedIndex].text;
  el.srclang='xx';el.src=D.P+'sub/'+D.id+'/'+key+'.vtt';v.appendChild(el)}
 setTimeout(function(){for(var i=0;i<tr.length;i++)tr[i].mode=(tr[i].label==el.label)?'showing':'disabled'},300)};
var ap=M.$('ap');if(ap)ap.onchange=function(){M.xhr('POST',D.P+'api/set',M.enc({ap:ap.checked?1:0}))};
v.addEventListener('ended',function(){M.xhr('POST',D.P+'api/pos',M.enc({id:D.id,p:Math.floor(D.dur||0),d:Math.floor(D.dur||0),w:1}));
 if(ap&&ap.checked&&D.next)location.href=D.P+'watch/'+D.next+'?play=1'},false);
/* external player: the built-in one stops (and its encoder with it, it would only take the NAS bandwidth the
   external player needs); on Android the app is chosen by an intent with the resume position (MX Player: int,
   VLC: long milliseconds), VLC is asked for by its package name */
var url=location.protocol+'//'+location.host+D.P+'f/'+D.id+'/'+encodeURIComponent(D.name);
function leave(){var t=v.currentTime||want||0;save(true);try{v.pause()}catch(e){}
 M.xhr('POST',D.P+'api/stop',M.enc({id:D.id,s:SID}));if(mode&&mode!='orig')load(mode,t,false)}   /* re-armed, loads again on Play */
function at(){var t=v.currentTime||0;if(t<2)t=want||0;return Math.floor(t*1000)}
function intent(extra,path){return 'intent://'+location.host+(path||D.P+'f/'+D.id+'/'+encodeURIComponent(D.name))+'#Intent;scheme='+location.protocol.replace(':','')+
 ';type=video/*;S.title='+encodeURIComponent(D.title)+';'+extra+'end'}
/* "compatible": the film remuxed for any player (video copied when it is H.264, sound to AAC), seekable */
var xc=M.$('xcmp');if(xc)xc.onclick=function(){var h=cmpPath();
 if(AND)xc.href=intent('i.position='+at()+';',h);
 else if(IOS)xc.href='vlc-x-callback://x-callback-url/stream?url='+encodeURIComponent(location.protocol+'//'+location.host+h);
 else xc.href=D.P+'m3u/'+D.id+'.m3u?c='+D.a;leave()};
/* Android players (MX Player, Samsung's) cannot play Dolby / DTS sound: for such a track the plain button gives the
   compatible stream too; VLC (its own button) plays the original */
function dolby(){return /^(ac3|eac3|dts|truehd|mlp)$/.test((D.ac||[])[D.a]||'')}
function cmpPath(){return D.P+'cmp/'+D.id+'/a'+D.a+'/'+encodeURIComponent(D.title.replace(/[\/\\?#%]/g,' '))+'.ts'}
var ex=M.$('xpl');if(ex){
 if(IOS)ex.href='vlc-x-callback://x-callback-url/stream?url='+encodeURIComponent(url);
 else if(!AND)ex.href=D.P+'m3u/'+D.id+'.m3u';
 ex.onclick=function(){if(AND)ex.href=intent('i.position='+at()+';',dolby()?cmpPath():'');leave()}}
var vl=M.$('xvlc');if(vl){
 if(IOS)vl.href='vlc-x-callback://x-callback-url/stream?url='+encodeURIComponent(url);
 else if(!AND)vl.href='vlc://'+url;
 vl.onclick=function(){if(AND)vl.href=intent('package=org.videolan.vlc;l.position='+at()+';');leave()}}
var lk=M.$('xlink');if(lk)lk.onclick=function(e){e.preventDefault();window.prompt(D.t.copy,url)};
/* TV: the player takes the whole screen while playing; OK pauses, left/right seek (longer when held),
   up/down show the bar, Back leaves the full screen; the app's media keys come as tvKey() */
if(TVM){var osd=document.createElement('div');osd.id='osd';osd.innerHTML='<span class="st"></span><b></b><span class="tm"></span><i class="ob"><i></i></i>';
 M.$('pw').appendChild(osd);osd.querySelector('b').innerHTML=document.title.replace(/</g,'&lt;');var osdT=null,held=0;
 function fmt(x){x=Math.max(0,Math.floor(x||0));var h=Math.floor(x/3600),m=Math.floor(x/60)%60,s=x%60;return (h?h+':'+(m<10?'0':''):'')+m+':'+(s<10?'0':'')+s}
 function osdDraw(){var d=v.duration||D.dur||0;osd.querySelector('.tm').innerHTML=fmt(v.currentTime)+' / '+fmt(d);
  osd.querySelector('.ob i').style.width=(d?Math.min(100,100*v.currentTime/d):0)+'%';osd.querySelector('.st').innerHTML=v.paused?'&#10074;&#10074;':''}
 function osdOn(){osdDraw();osd.className='on';clearTimeout(osdT);if(!v.paused)osdT=setTimeout(function(){osd.className=''},3500)}
 v.addEventListener('timeupdate',function(){if(osd.className)osdDraw()},false);
 v.addEventListener('pause',function(){osdOn()},false);
 v.addEventListener('play',function(){var h=document.documentElement;if(!/ tvp/.test(h.className))h.className+=' tvp';osdOn()},false);
 function leave(){var h=document.documentElement;h.className=h.className.replace(/ tvp/g,'');if(!v.paused)v.pause();big(true);var b=M.$('pbig');if(b)b.focus()}
 v.addEventListener('ended',function(){if(!(ap&&ap.checked&&D.next))leave()},false);
 function seek(dt){var d=v.duration||D.dur||0,t=Math.max(0,Math.min((v.currentTime||0)+dt,d?d-1:1e9));v.currentTime=t;want=t;osdOn()}
 function toggle(){if(deferred)go();else if(v.paused)play();else v.pause();osdOn()}
 M.tvPlayerKey=function(e){if(!/ tvp/.test(document.documentElement.className))return false;var k=e.keyCode;
  if(k==13||k==32){toggle();e.preventDefault();return true}
  if(k==37||k==39){held=e.repeat?held+1:0;seek((k==39?1:-1)*(held>20?120:held>6?60:held>2?30:10));e.preventDefault();return true}
  if(k==38||k==40){osdOn();e.preventDefault();return true}
  if(k==27){leave();e.preventDefault();return true}return false};
 M.onBack(function(){if(/ tvp/.test(document.documentElement.className)){leave();return true}return false});
 window.tvKey=function(n){if(n=='playpause')toggle();else if(n=='play'){if(deferred)go();else play()}else if(n=='pause')v.pause();
  else if(n=='ff')seek(30);else if(n=='rew')seek(-30);else if(n=='next'&&D.next)location.href=D.P+'watch/'+D.next+'?play=1';
  else if(n=='prev'&&D.prev)location.href=D.P+'watch/'+D.prev+'?play=1'}}
/* start */
load(pick(),D.pos,D.autoplay);
function ptm(x){x=Math.floor(x);var h=Math.floor(x/3600),m=Math.floor(x/60)%60,s=x%60;return (h?h+':'+(m<10?'0':''):'')+m+':'+(s<10?'0':'')+s}
var pr=M.$('pres');if(pr){if(D.pos>0&&!D.autoplay){pr.innerHTML=D.t.resume+' '+ptm(D.pos);pr.style.display='block';
 pr.onclick=function(){go()}}}
})();
