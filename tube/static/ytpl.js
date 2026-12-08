(function(){var X=window.T$.xhr;X('GET',D.P+'api/ytpl?v='+D.id,null,function(s,t){var a=[];try{a=JSON.parse(t)}catch(e){}
 var sel=document.getElementById('addl'),nw=sel&&sel.querySelector('option[value=_new]');
 for(var i=0;i<a.length;i++){var p=a[i];
  if(p.id=='WL'){var b=document.querySelector('.tg[data-p*="\\"wl\\""]');if(b&&p.on&&b.className.indexOf(' on')<0){b.className+=' on';b.innerHTML=b.getAttribute('data-on')}continue}
  if(!sel)continue;var o=document.createElement('option');o.value='yt:'+p.id;o.text=(p.on?'\u2713 ':'')+p.title;o.setAttribute('data-on',p.on?'1':'0');sel.insertBefore(o,nw)}})})();
