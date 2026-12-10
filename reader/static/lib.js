/* Library pages: cover thumbnails loaded when they come near the screen (no IntersectionObserver on iOS 8) and
   the search field filtering the books. */
(function () {
  var q = document.getElementById('q'), pending = [], i, all = document.getElementsByTagName('*');
  for (i = 0; i < all.length; ++i) if (all[i].getAttribute('data-c')) pending.push(all[i]);
  function load() {
    var h = window.innerHeight + 500, w = window.innerWidth + 300, k, el, r;
    for (k = pending.length - 1; k >= 0; --k) {
      el = pending[k];
      if (el.offsetParent === null) continue;
      r = el.getBoundingClientRect();
      if (r.bottom < -300 || r.top > h || r.right < -300 || r.left > w) continue;
      pending.splice(k, 1);
      (function (el) {
        var im = new Image();
        im.onload = function () { el.style.backgroundImage = 'url(' + im.src + ')'; el.className += ' has'; };
        im.src = el.getAttribute('data-c');
      })(el);
    }
  }
  var t = null;
  function later() { if (t) clearTimeout(t); t = setTimeout(load, 80); }
  window.addEventListener('scroll', later, false);
  window.addEventListener('resize', later, false);
  var strips = document.querySelectorAll('.strip');
  for (i = 0; i < strips.length; ++i) strips[i].addEventListener('scroll', later, false);
  load();
  if (!q) return;
  var items = document.querySelectorAll('[data-s]'), groups = document.querySelectorAll('.g'), cont = document.getElementById('cont');
  function filter() {
    var v = q.value.toLowerCase().replace(/ё/g, 'е'), j, k, any;
    for (j = 0; j < items.length; ++j)
      items[j].style.display = (!v || items[j].getAttribute('data-s').indexOf(v) !== -1) ? '' : 'none';
    for (j = 0; j < groups.length; ++j) {
      var its = groups[j].querySelectorAll('[data-s]');
      for (any = false, k = 0; k < its.length; ++k) if (its[k].style.display !== 'none') { any = true; break; }
      groups[j].style.display = any ? '' : 'none';
    }
    if (cont) cont.style.display = v ? 'none' : '';
    later();
  }
  q.onkeyup = filter; q.onsearch = filter; q.oninput = filter;
})();
