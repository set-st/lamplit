/* Search suggestions under the header's search field, shared by Movies and Music (ES5, down to iOS 8 Safari).
   The field carries data-sg="<URL of the suggestions>" (q= is added); the server answers a list of
   {u: link, t: title, s: caption, img: picture URL, r: 1 for a round picture (a person), k: what it is}.
   Arrows move through them, Enter opens the chosen one (else the form searches as before), Esc closes.
   window.SG_pick(item) may take an item over and return true (Music plays a song, swaps pages in place).
   Not in TV mode: there the arrows move between the page's elements. */
(function(){
var f=document.getElementById('sf'),box=document.getElementById('sg'),q=f&&f.q;
if(!q||!box||!q.getAttribute('data-sg')||/(^| )tv( |$)/.test(document.documentElement.className))return;
var items=[],sel=-1,timer=null,x=null,shown='';
function esc(s){return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;')}
function trim(s){return s.replace(/^\s+|\s+$/g,'')}
function hide(){box.style.display='none';sel=-1}
function mark(){var a=box.childNodes;for(var i=0;i<a.length;i++)a[i].className=(items[i].r?'r':'')+(i==sel?' on':'')}
function render(){if(!items.length){hide();return}var h=[];
 for(var i=0;i<items.length;i++){var it=items[i];
  h.push('<a href="'+esc(it.u)+'" data-i="'+i+'">'+(it.img?'<img src="'+esc(it.img)+'" alt="">':'<em></em>')+
   '<span><b>'+esc(it.t)+'</b>'+(it.s?'<small>'+esc(it.s)+'</small>':'')+'</span>'+(it.k?'<i>'+esc(it.k)+'</i>':'')+'</a>')}
 box.innerHTML=h.join('');box.style.display='block';mark()}
function load(){var v=trim(q.value);if(!v){items=[];shown='';hide();return}if(v==shown){render();return}
 if(x)x.abort();var u=q.getAttribute('data-sg');x=new XMLHttpRequest();x.open('GET',u+(u.indexOf('?')<0?'?':'&')+'q='+encodeURIComponent(v),true);
 x.onreadystatechange=function(){if(x.readyState!=4||x.status!=200)return;var a=[];try{a=JSON.parse(x.responseText)}catch(e){}
  if(trim(q.value)!=v)return;items=a||[];shown=v;sel=-1;if(document.activeElement==q)render()};x.send(null)}
function pick(it){hide();if(q.blur)q.blur();if(window.SG_pick&&window.SG_pick(it))return;location.href=it.u}
q.setAttribute('autocomplete','off');
q.addEventListener('input',function(){clearTimeout(timer);timer=setTimeout(load,150)},false);
q.addEventListener('focus',function(){if(items.length&&trim(q.value)==shown)render()},false);
q.addEventListener('blur',function(){setTimeout(hide,250)},false);
q.addEventListener('keydown',function(e){if(box.style.display!='block')return;var k=e.keyCode;
 if(k==40||k==38){e.preventDefault();sel=k==40?(sel+1)%items.length:(sel<=0?items.length-1:sel-1);mark()}
 else if(k==13&&sel>=0){e.preventDefault();pick(items[sel])}
 else if(k==27){e.preventDefault();hide()}},false);   /* the first Esc only closes the list (the field keeps its text) */
f.addEventListener('submit',hide,false);
box.addEventListener('mousedown',function(e){e.preventDefault()},false);       /* the field keeps the focus */
box.addEventListener('click',function(e){var a=e.target;while(a&&a!=box&&a.nodeName!='A')a=a.parentNode;if(!a||a==box)return;
 e.preventDefault();pick(items[+a.getAttribute('data-i')])},false);
})();
