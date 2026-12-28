/* The menu of the sections of the server, opened by the button #apps of the shared header (shared/templates/shared/
   ui.html), in every section: Movies, Music, Books, Tube, Links, and the start page. A section that does not answer (its
   icon does not load) is greyed out. ES5 (old iPads); the words by the page's language (<html lang>). */
(function () {
  var b = document.getElementById('apps');
  if (!b || window.MediaApp) return;
  var lg = (document.documentElement.lang || navigator.language || 'en').toLowerCase(), I = /^uk/.test(lg) ? 0 : /^(ru|be)/.test(lg) ? 2 : 1;
  var W = { movies: ['Фільми', 'Movies', 'Фильмы'], music: ['Музика', 'Music', 'Музыка'], books: ['Книги', 'Books', 'Книги'],
    tube: ['Tube', 'Tube', 'Tube'], links: ['Посилання', 'Links', 'Ссылки'],
    all: ['Усі розділи й додатки', 'All sections and apps', 'Все разделы и приложения'],
    title: ['Розділи сервера', 'Sections of the server', 'Разделы сервера'] };
  var S = [['movies', '/movies/', '/movies/favicon.png'], ['music', '/music/', '/music/favicon.png'],
    ['books', '/books/', '/read/_favicon.png'], ['tube', '/tube/', '/tube/favicon.png'],
    ['links', '/links/', '/links/favicon.png']];
  var p = location.pathname, here = /^\/movies\//.test(p) ? 'movies' : /^\/music\//.test(p) ? 'music' :
    /^\/(books|read)\//.test(p) ? 'books' : /^\/tube\//.test(p) ? 'tube' : /^\/links\//.test(p) ? 'links' : '';
  b.title = W.title[I];
  var m = null;
  function close() {
    if (!m) return;
    m.parentNode.removeChild(m); m = null; b.className = '';
    document.removeEventListener('click', outside, true);
  }
  function outside(e) { var t = e.target; while (t) { if (t === m || t === b) return; t = t.parentNode; } close(); }
  function open() {
    m = document.createElement('div');
    m.id = 'appsm';
    var h = '';
    for (var i = 0; i < S.length; i++) {
      h += '<a href="' + S[i][1] + '" id="appsm_' + S[i][0] + '"' + (S[i][0] === here ? ' class="on"' : '') + '><img src="/start/' + S[i][0] + '.png" alt="">' + W[S[i][0]][I] + '</a>';
    }
    m.innerHTML = h + '<a class="all" href="/start/">' + W.all[I] + ' &#8250;</a>';
    document.body.appendChild(m);
    var r = b.getBoundingClientRect(), w = m.offsetWidth;
    m.style.top = Math.round(r.bottom + 6) + 'px';
    m.style.left = Math.max(8, Math.min(Math.round(r.right - w), (window.innerWidth || document.documentElement.clientWidth) - w - 8)) + 'px';
    b.className = 'on';
    document.addEventListener('click', outside, true);
    for (i = 0; i < S.length; i++) probe(S[i]);
  }
  function probe(s) {
    if (s[0] === here) return;
    var im = new Image();
    im.onerror = function () { var a = document.getElementById('appsm_' + s[0]); if (a) a.className = 'off'; };
    im.src = s[2] + '?probe=' + new Date().getTime();
  }
  b.onclick = function (e) { if (e && e.preventDefault) e.preventDefault(); if (m) close(); else open(); return false; };
  document.addEventListener('keydown', function (e) { if (e.keyCode === 27) close(); });
  window.addEventListener('resize', close);
})();
