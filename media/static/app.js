(function(){
var D=window.D||{};
function $(id){return document.getElementById(id)}
function xhr(m,u,data,cb){var x=new XMLHttpRequest();x.open(m,u,true);
 if(data)x.setRequestHeader('Content-Type','application/x-www-form-urlencoded');
 x.onreadystatechange=function(){if(x.readyState==4&&cb)cb(x.status,x.responseText)};x.send(data||null);return x}
function enc(o){var a=[];for(var k in o)a.push(encodeURIComponent(k)+'='+encodeURIComponent(o[k]));return a.join('&')}
function closest(el,cls){while(el&&el!==document){if((' '+el.className+' ').indexOf(' '+cls+' ')>=0)return el;el=el.parentNode}return null}
window.M$={xhr:xhr,enc:enc,$:$,closest:closest};
/* home-screen app (iOS): the status bar is drawn over the page, so the header gets room for it;
   links are followed inside the app (iOS would open them in Safari) */
if(window.navigator.standalone){document.documentElement.className+=' sa';
 document.addEventListener('click',function(e){var a=e.target;while(a&&a.nodeName!='A')a=a.parentNode;
  if(a&&a.href&&!e.defaultPrevented&&!a.getAttribute('target')&&!a.getAttribute('download')&&a.getAttribute('href').charAt(0)!='#'){e.preventDefault();location.href=a.href}},false)}
/* ---- the Android app and TV mode: the app adds "MediaLibApp/<version> (tv|phone)" to its user agent; ?tv=1 / ?tv=0
   switches TV mode on/off in any browser (for trying it with a keyboard) */
try{var qtv=/[?&]tv=([01])/.exec(location.search);if(qtv){if(qtv[1]=='1'){localStorage.tv='1';document.documentElement.className+=' tv'}
 else{localStorage.removeItem('tv');document.documentElement.className=document.documentElement.className.replace(/(^| )tv( |$)/,' ')}}}catch(e){}
var TV=/(^| )tv( |$)/.test(document.documentElement.className);
window.M$.TV=TV;
if(window.MediaApp){var aps=$('appset');if(aps){aps.style.display='';aps.onclick=function(e){e.preventDefault();window.MediaApp.openSettings()}}}
/* inside the app: install the APK from Settings directly (older app builds without installApk keep the plain download) */
/* nginx passes the host without its port: show the address the browser really used */
(function(){var u=$('apkurl'),d=$('apkdl');if(u&&d)u.innerHTML=d.href})();
if(window.MediaApp&&window.MediaApp.installApk){var aks=$('apkset'),akd=$('apkdl');if(aks&&akd){
 var mine='';try{mine=window.MediaApp.version()}catch(e){}var srv=aks.getAttribute('data-ver');
 if(mine){$('apkver').innerHTML=aks.getAttribute('data-inst')+': '+mine}
 if(srv&&mine)akd.innerHTML='&#8595; '+aks.getAttribute(srv==mine?'data-reinst':'data-upd');
 akd.onclick=function(e){e.preventDefault();if(akd.getAttribute('data-busy'))return;akd.setAttribute('data-busy','1');
  var t=akd.innerHTML;akd.innerHTML=aks.getAttribute('data-wait');window.MediaApp.installApk(akd.href);
  setTimeout(function(){akd.removeAttribute('data-busy');akd.innerHTML=t},8000)}}}
/* app builds from 1.0.11 install updates only from their own Settings screen (a web page cannot start an install);
   the desktop app (MediaApp.desktop) just downloads the APK */
else if(window.MediaApp&&!window.MediaApp.desktop){var akd2=$('apkdl');if(akd2)akd2.onclick=function(e){e.preventDefault();window.MediaApp.openSettings()}}
/* Back of the remote (the app calls tvBack; Escape in a browser): close a window or panel first; true = done here */
var backs=[];window.M$.onBack=function(f){backs.unshift(f)};
window.tvBack=function(){if(window.M$.tvEditOff&&window.M$.tvEditOff())return true;
 for(var i=0;i<backs.length;i++)if(backs[i]())return true;
 var w=document.getElementById('thp');if(w){var x=w.querySelector('.x');if(x)x.click();return true}
 if(actp){actp.parentNode.removeChild(actp);actp=null;return true}return false};
if(TV){
 /* arrows move the focus to the nearest control in that direction (inside an open window, if any) */
 var focusSel='a[href],button,select,input,textarea,[tabindex="0"]';
 function shown(e){if(e.disabled||e.tabIndex<0||e.type=='hidden'||(e.tagName=='A'&&e.className=='t'))return null;
  var r=e.getBoundingClientRect();if(r.width<2||r.height<2)return null;var st=getComputedStyle(e);if(st.visibility=='hidden')return null;return r}
 function cands(){var sc=document.getElementById('thp')||actp||document,l=sc.querySelectorAll(focusSel),o=[];
  for(var i=0;i<l.length;i++){var r=shown(l[i]);if(r)o.push([l[i],r])}return o}
 function ov(a1,a2,b1,b2){return Math.min(a2,b2)-Math.max(a1,b1)}
 function score(c,r,d){var h=d=='l'||d=='r',
   main=h?(r.left+r.width/2)-(c.left+c.width/2):(r.top+r.height/2)-(c.top+c.height/2),
   side=h?(r.top+r.height/2)-(c.top+c.height/2):(r.left+r.width/2)-(c.left+c.width/2);
  if((d=='r'||d=='d')?main<=2:main>=-2)return -1;
  var gap=d=='r'?r.left-c.right:d=='l'?c.left-r.right:d=='d'?r.top-c.bottom:c.top-r.bottom;
  var o=h?ov(c.top,c.bottom,r.top,r.bottom):ov(c.left,c.right,r.left,r.right);
  return Math.max(gap,0)+Math.abs(main)*0.05+(o>0?0:Math.abs(side)*(h?3:1.5))}
 function keep(e){var r=e.getBoundingClientRect(),top=60,bot=window.innerHeight-20;
  if(r.top<top||r.bottom>bot)window.scrollBy(0,r.top-(window.innerHeight-r.height)/2)}
 function inHd(e){while(e&&e!=document){if(e.id=='hd')return true;e=e.parentNode}return false}
 function first(){var c=document.querySelector('.card a.th');if(c&&shown(c)&&!document.getElementById('thp'))return c;
  var l=cands();for(var i=0;i<l.length;i++){var e=l[i][0];
   if(!inHd(e)&&e.id!='bk'&&!closest(e,'crumbs')&&!(e.tagName=='INPUT'&&/^(text|search|url|number)$/.test(e.type)))return e}return l.length?l[0][0]:null}
 /* text fields: the focus passes through them (read-only, so Android shows no keyboard); OK starts editing
    (keyboard, the arrows left/right move the cursor), up/down, Back or Enter end it */
 function isText(a){return a&&(a.tagName=='TEXTAREA'||(a.tagName=='INPUT'&&/^(text|search|url|number|email|password|tel|)$/.test(a.type)))}
 function passive(a){if(isText(a)&&!a.readOnly&&!a.getAttribute('data-ed')){a.readOnly=true;a.setAttribute('data-ro','1')}}
 function kb(on){try{if(window.MediaApp&&window.MediaApp.keyboard)window.MediaApp.keyboard(on)}catch(x){}}
 function editOn(a){a.readOnly=false;a.setAttribute('data-ed','1');a.className+=' edit';
  try{var n=a.value.length;a.setSelectionRange(n,n)}catch(x){}kb(true)}
 function editOff(a){if(!a||!a.getAttribute('data-ed'))return false;a.removeAttribute('data-ed');
  a.className=a.className.replace(/(^| )edit( |$)/,' ');a.readOnly=true;kb(false);return true}
 window.M$.tvEditOff=function(){return editOff(document.activeElement)};
 var tl=document.querySelectorAll('input,textarea');for(var ti=0;ti<tl.length;ti++)passive(tl[ti]);
 document.addEventListener('focus',function(e){passive(e.target)},true);
 document.addEventListener('blur',function(e){editOff(e.target)},true);
 function move(d){var a=document.activeElement,c=a&&a!=document.body?shown(a):null;
  if(!c){var f=document.getElementById('pbig');f=f&&shown(f)?f:first();if(f){f.focus();keep(f)}return}
  var l=cands(),best=null,bs=1e9;
  for(var i=0;i<l.length;i++){if(l[i][0]==a)continue;var sc=score(c,l[i][1],d);if(sc>=0&&sc<bs){bs=sc;best=l[i][0]}}
  if(best){passive(best);best.focus();keep(best)}else if(d=='u')window.scrollTo(0,0);else if(d=='d')window.scrollBy(0,window.innerHeight*0.5)}
 window.M$.tvMove=move;window.M$.tvFirst=function(){var f=document.getElementById('pbig');f=f&&shown(f)?f:first();if(f){f.focus();keep(f)}};
 document.addEventListener('keydown',function(e){
  if(window.M$.tvPlayerKey&&window.M$.tvPlayerKey(e))return;
  if(e.keyCode==27){if(window.tvBack())e.preventDefault();return}
  var a=document.activeElement;
  if(e.keyCode==13&&isText(a)){
   if(!a.getAttribute('data-ed')){e.preventDefault();editOn(a);return}
   if(a.tagName!='TEXTAREA'){setTimeout(function(){editOff(a)},0);return}}      /* Enter submits, then editing ends */
  var d={37:'l',38:'u',39:'r',40:'d'}[e.keyCode];if(!d)return;
  if(isText(a)&&a.getAttribute('data-ed')){
   if(d=='l'||d=='r'){try{if(d=='l'&&a.selectionStart>0||d=='r'&&a.selectionEnd<a.value.length)return}catch(x){}}
   if(a.tagName=='TEXTAREA'&&(d=='u'||d=='d'))return;
   editOff(a)}
  e.preventDefault();move(d)},true);
 setTimeout(function(){if(!document.activeElement||document.activeElement==document.body)window.M$.tvFirst()},50)}
/* background activity */
var act=$('act'),actp=null,actT=null,actBusy=false;   /* one request at a time: its answer schedules the next */
/* "being transcoded" badge on the video cards */
function marks(ids){var cs=document.querySelectorAll('.card[data-id]');for(var i=0;i<cs.length;i++){var c=cs[i],on=ids.indexOf(c.getAttribute('data-id'))>=0,
 has=(' '+c.className+' ').indexOf(' tr ')>=0;if(on&&!has)c.className+=' tr';else if(!on&&has)c.className=(' '+c.className+' ').replace(' tr ',' ').replace(/^ +| +$/g,'')}}
function actPoll(){clearTimeout(actT);actT=null;
 if(actBusy)return;
 if(document.hidden){actT=setTimeout(actPoll,5000);return}
 actBusy=true;
 xhr('GET',D.P+'api/activity',null,function(s,t){actBusy=false;var r=null;try{r=JSON.parse(t)}catch(e){}
  if(r){act.className=r.n?'':'off';if(actp)actp.innerHTML=r.html;marks(r.ids||[]);trs(r.ids||[]);
   if(scanHeld()&&!leaving&&String(r.html).indexOf('data-k="scan"')<0)LampBar.release('movies-scan')}
  clearTimeout(actT);actT=setTimeout(actPoll,actp||scanHeld()?2000:(r&&r.n?4000:8000))})}
/* home page: the "being transcoded" list follows the jobs */
function trs(ids){var b=$('trs');if(!b)return;var u={},l=[];for(var i=0;i<ids.length;i++)if(!u[ids[i]]){u[ids[i]]=1;l.push(ids[i])}
 if(l.sort().join(',')==b.getAttribute('data-ids'))return;b.setAttribute('data-ids',l.join(','));
 xhr('GET',D.P+'api/trs',null,function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}if(r){b.setAttribute('data-ids',r.ids);b.innerHTML=r.html;waitThumbs()}})}
window.M$.act=function(){if(act)actPoll()};
document.addEventListener('visibilitychange',function(){if(!document.hidden&&act)actPoll()},false);
window.addEventListener('pageshow',function(e){if(e.persisted){if(act)actPoll();setTimeout(holdsNow,0)}},false);   /* holdsNow: after progress.js put its holds back */
if(act){act.addEventListener('click',function(e){e.preventDefault();e.stopPropagation();
  if(actp){actp.parentNode.removeChild(actp);actp=null;return}
  actp=document.createElement('div');actp.id='actp';actp.innerHTML='…';document.body.appendChild(actp);actPoll()},false);
 document.addEventListener('click',function(e){if(!actp)return;var n=e.target;
  if(n.className=='x'){e.preventDefault();actp.parentNode.removeChild(actp);actp=null;return}
  while(n&&n!=actp)n=n.parentNode;if(!n){actp.parentNode.removeChild(actp);actp=null}},false);
 actT=setTimeout(actPoll,act.className=='off'?8000:4000)}
/* long jobs the user started keep the shared loading bar running (LampBar of nginx/home/progress.js: loaded deferred,
   so it is looked up when used; held across page loads): a form with data-hold holds 'movies-'+its value from the
   submit. 'scan' (rescan, rebuild, sources, exclusions) ends when the activity list has no scan row (data-k="scan"),
   asked every 2 s while held; 'colls' (the TMDB collection search) while colls/find shows it running (#sugg data-run,
   that page reloads itself meanwhile), on any other page it ends. The page that sent the form ends nothing (leaving):
   the job may not have started yet while the post is on its way; the page it leads to does */
var leaving=false;
function scanHeld(){return !!window.LampBar&&LampBar.held('movies-scan')}
document.addEventListener('submit',function(e){var k=e.target.getAttribute&&e.target.getAttribute('data-hold');
 if(k&&!e.defaultPrevented&&window.LampBar&&(act||k!='scan')){leaving=true;LampBar.hold('movies-'+k)}},false);
function holdsNow(){leaving=false;if(!window.LampBar)return;var sg=$('sugg');
 if(LampBar.held('movies-colls')&&!(sg&&sg.getAttribute('data-run')))LampBar.release('movies-colls');
 if(scanHeld()){if(act){clearTimeout(actT);actT=setTimeout(actPoll,1000)}else LampBar.release('movies-scan')}}
if(document.readyState=='loading')document.addEventListener('DOMContentLoaded',holdsNow,false);else setTimeout(holdsNow,0);
/* "Show more": the server returns the next cards and the next button */
function more(a){if(a.getAttribute('data-busy'))return;a.setAttribute('data-busy','1');
 var w=a.parentNode,txt=a.innerHTML;a.innerHTML='…';xhr('GET',a.getAttribute('data-u'),null,function(s,t){
  if(s!=200){a.innerHTML='!';setTimeout(function(){a.innerHTML=txt;a.removeAttribute('data-busy')},3000);if(io)io.unobserve(a);return}
  var d=document.createElement('div');d.innerHTML=t;var g=w.parentNode;while(d.firstChild)g.insertBefore(d.firstChild,w);g.removeChild(w);
  g.setAttribute('data-grown','1');waitThumbs();watchMore();keepSpot(true)})}
document.addEventListener('click',function(e){var a=closest(e.target,'more');if(!a)return;e.preventDefault();more(a)},false);
/* current browsers and the Android app: the next cards come by themselves a screen before the end of the list (the
   button stays for a failed load); old iPads (no IntersectionObserver, or iOS 10 and older) keep pressing the button */
var io=null;
if(window.IntersectionObserver&&!/(^|\s)old(\s|$)/.test(document.documentElement.className))
 io=new IntersectionObserver(function(es){for(var i=0;i<es.length;i++)if(es[i].isIntersecting){io.unobserve(es[i].target);more(es[i].target)}},
  {rootMargin:'0px 0px 1000px 0px'});
function watchMore(){if(!io)return;var b=document.querySelectorAll('a.more[data-u]');for(var i=0;i<b.length;i++)if(!b[i].getAttribute('data-busy'))io.observe(b[i])}
watchMore();
/* "Back" to a long list returns to the same place: the history entry keeps the scroll position, and the session keeps
   the tiles loaded with "Show more" (they are put back before scrolling); a new visit by a link starts at the top */
function spotId(){var st=history.state||{};return st.sid||('s'+(+new Date())+Math.floor(Math.random()*1e6))}
function keepSpot(grids){if(!history.replaceState)return;var sid=spotId();
 try{if(grids){var gs=document.querySelectorAll('.grid'),out=[];
   for(var i=0;i<gs.length;i++)if(gs[i].getAttribute('data-grown'))out.push([i,gs[i].innerHTML]);
   saveSpot(sid,JSON.stringify(out))}}catch(e){}
 try{history.replaceState({sid:sid,y:window.pageYOffset||0},'')}catch(e){}}
/* the saved grids of the newest SPOTS visits only (the list of their ids is kept in 'spots') */
var SPOTS=20;
function saveSpot(sid,v){var l=[];try{l=JSON.parse(sessionStorage.getItem('spots')||'[]')}catch(e){}
 for(var i=l.length-1;i>=0;i--)if(l[i]==sid)l.splice(i,1);l.push(sid);
 while(l.length>SPOTS)sessionStorage.removeItem('spot:'+l.shift());
 try{sessionStorage.setItem('spot:'+sid,v)}catch(e){while(l.length>1)sessionStorage.removeItem('spot:'+l.shift());sessionStorage.setItem('spot:'+sid,v)}
 sessionStorage.setItem('spots',JSON.stringify(l))}
var spotT=null;
window.addEventListener('scroll',function(){clearTimeout(spotT);spotT=setTimeout(function(){keepSpot(false)},250)},false);
(function(){var st=history.state;if(!st||!st.sid)return;
 if('scrollRestoration' in history)history.scrollRestoration='manual';
 try{var gs=JSON.parse(sessionStorage.getItem('spot:'+st.sid)||'[]'),all=document.querySelectorAll('.grid');
  for(var i=0;i<gs.length;i++){var g=all[gs[i][0]];if(g){g.innerHTML=gs[i][1];g.setAttribute('data-grown','1')}}
  if(gs.length){waitThumbs();watchMore()}}catch(e){}
 var y=st.y||0;window.scrollTo(0,y);setTimeout(function(){window.scrollTo(0,y)},60)})();
/* previews that are still being made: reload them when ready */
/* one check loop: new images join it (the in-flight request or the timer picks them up) instead of starting another */
var pend=[],chkT=null,chkBusy=false,tries=0;
function waitThumbs(){pend=document.querySelectorAll('img[data-wait]');tries=0;if(pend.length&&!chkT&&!chkBusy)chk()}
function chk(){chkT=null;var ids=[];for(var i=0;i<pend.length;i++)if(pend[i].getAttribute('data-wait'))ids.push(pend[i].getAttribute('data-wait'));
 if(!ids.length||++tries>120)return;
 chkBusy=true;
 xhr('GET',D.P+'api/thumbs?ids='+ids.join(','),null,function(s,t){chkBusy=false;var r={};try{r=JSON.parse(t)}catch(e){}
  for(var i=0;i<pend.length;i++){var id=pend[i].getAttribute('data-wait');if(id&&r[id]){pend[i].src=D.P+'th/'+id+'.jpg?v='+r[id];pend[i].removeAttribute('data-wait')}}
  clearTimeout(chkT);chkT=setTimeout(chk,5000)})}
waitThumbs();
})();
