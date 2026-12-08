window.loadInpl=function(){var b=document.getElementById('inpl');if(!b||!D.cid)return;
 T$.xhr('GET',D.P+'api/inpl?'+T$.enc({v:D.id,c:D.cid}),null,function(s,t){if(s!=200||!t)return;b.innerHTML=t;
  var q=b.querySelector('.qsel'),c=b.querySelector('.cur');if(q&&c)q.scrollTop=Math.max(0,c.offsetTop-q.offsetTop-60)})};
loadInpl();
