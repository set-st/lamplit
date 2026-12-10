(function(){
var D=window.D||{};
function $(id){return document.getElementById(id)}
function xhr(m,u,data,cb){var x=new XMLHttpRequest();x.open(m,u,true);
 if(data)x.setRequestHeader('Content-Type','application/x-www-form-urlencoded');
 x.onreadystatechange=function(){if(x.readyState==4&&cb)cb(x.status,x.responseText)};x.send(data||null);return x}
function enc(o){var a=[];for(var k in o)a.push(k+'='+encodeURIComponent(o[k]));return a.join('&')}
function closest(el,cls){while(el&&el!==document){if((' '+el.className+' ').indexOf(' '+cls+' ')>=0)return el;el=el.parentNode}return null}
window.T$={xhr:xhr,enc:enc};
/* standalone (home screen) mode: keep navigation inside the app */
if(window.navigator.standalone){document.documentElement.className+=' sa';
 document.addEventListener('click',function(e){var a=e.target;while(a&&a.nodeName!='A')a=a.parentNode;
  if(a&&a.href&&!a.getAttribute('target')&&a.getAttribute('href').charAt(0)!='#'&&!a.getAttribute('data-u')&&a.className.indexOf('ts')<0&&!e.defaultPrevented){e.preventDefault();location.href=a.href}},false)}
/* load more */
document.addEventListener('click',function(e){var a=e.target;
 if(a.className=='more'&&a.getAttribute('data-u')){e.preventDefault();var u=a.getAttribute('data-u');a.innerHTML='…';
  xhr('GET',u,null,function(st,t){if(st!=200){a.innerHTML='!';return}var d=document.createElement('div');d.innerHTML=t;
   var p=a.parentNode;while(d.firstChild)p.insertBefore(d.firstChild,a);p.removeChild(a)})}
 /* toggles: subscribe, lists */
 var b=closest(e.target,'tg');if(b){e.preventDefault();var on=b.className.indexOf(' on')<0;
  var data=JSON.parse(b.getAttribute('data-p'));data.on=on?1:0;
  xhr('POST',D.P+'api/'+b.getAttribute('data-a'),enc(data),function(st){if(st==200){
   if(on){b.className+=' on'}else{b.className=b.className.replace(' on','')}
   var l=b.getAttribute(on?'data-on':'data-off');if(l)b.innerHTML=l;
   if(b.getAttribute('data-gone')&&!on){var c=closest(b,'card');if(c)c.parentNode.removeChild(c)}}})}
 var r=closest(e.target,'rm');if(r){e.preventDefault();xhr('POST',D.P+'api/'+r.getAttribute('data-a'),r.getAttribute('data-p'),function(st){
   if(st==200){var c=closest(r,'card')||closest(r,'lrow');if(c)c.parentNode.removeChild(c)}})}
},false);
/* search suggestions */
var q=$('q'),sg=$('sg'),st,sx=null;
if(q&&sg){q.addEventListener('input',function(){clearTimeout(st);var v=q.value;
 if(sx){try{sx.abort()}catch(e){}sx=null}   /* an older answer must not replace a newer one */
 if(!v){sg.style.display='none';return}
 st=setTimeout(function(){sx=xhr('GET',D.P+'api/sugg?q='+encodeURIComponent(v),null,function(s,t){
  if(!s||q.value!==v)return;
  var a=[];try{a=JSON.parse(t)}catch(e){}var h='';
  for(var i=0;i<a.length;i++)h+='<a href="'+D.P+'search?q='+encodeURIComponent(a[i])+'">'+a[i].replace(/&/g,'&amp;').replace(/</g,'&lt;')+'</a>';
  sg.innerHTML=h;sg.style.display=h?'block':'none'})},250)},false);
 q.addEventListener('blur',function(){setTimeout(function(){sg.style.display='none'},300)},false)}
/* background activity indicator and panel */
var act=$('act'),actp=null,actT=null,actBusy=false;
/* one request at a time: a call while one is in flight (panel opened, job stopped) only clears the timer,
   the answer of the request in flight schedules the next one, so polling loops never multiply */
function actPoll(){clearTimeout(actT);if(actBusy)return;
 if(document.hidden){actT=setTimeout(actPoll,5000);return}
 actBusy=true;
 xhr('GET',D.P+'api/activity',null,function(s,t){actBusy=false;clearTimeout(actT);var r=null;try{r=JSON.parse(t)}catch(e){}
  if(r){act.className=r.n?'':'off';$('actn').innerHTML=r.n||'';if(actp)actp.innerHTML=r.html}
  actT=setTimeout(actPoll,actp?2000:(r&&r.n?4000:20000))})}
if(act){act.addEventListener('click',function(e){e.preventDefault();e.stopPropagation();
  if(actp){actp.parentNode.removeChild(actp);actp=null;return}
  actp=document.createElement('div');actp.id='actp';actp.innerHTML='…';document.body.appendChild(actp);actPoll()},false);
 document.addEventListener('click',function(e){if(!actp)return;var n=e.target;
  if(n.className=='x'){e.preventDefault();actp.parentNode.removeChild(actp);actp=null;return}
  var st=closest(n,'st');if(st){e.preventDefault();if(confirm(st.getAttribute('title')+'?'))
   xhr('POST',D.P+'api/stopjob',st.getAttribute('data-p'),function(){actPoll()});return}
  while(n&&n!=actp)n=n.parentNode;if(!n){actp.parentNode.removeChild(actp);actp=null}},false);
 actT=setTimeout(actPoll,act.className=='off'?20000:4000)}
/* description expand */
document.addEventListener('click',function(e){var b=closest(e.target,'box');
 if(b&&b.className.indexOf('open')<0&&e.target.nodeName!='A'){b.className+=' open'}},false);
})();
