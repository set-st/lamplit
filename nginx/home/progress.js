/* Lamplit: the loading bar, a thin red line along the top edge (as on YouTube), in every section.
   It shows while a page loads (a link followed or a form sent in this tab) and while requests started by the user
   run (a click, Enter, a form, a choice in a list, within a second before the request): page swaps in Music,
   saving settings, likes, playlists, searches. Background requests on timers (device status, what's on the radio,
   the activity panel) don't show it. Loaded by the shared header (shared/templates/shared/ui.html), the reading
   page of Books and the start page. Plain ES5: the wall panel's old Safari runs it too. */
(function () {
  if (window.LampBar) return;
  var SHOW_AFTER = 120;           // ms: quicker actions don't flash the bar
  var GESTURE_MS = 1000;          // a request started this long after a user's action counts as theirs
  var NAV_GIVE_UP = 12000;        // ms: a page that never comes (a download, a cancelled navigation) hides the bar
  var bar = null, w = 0, busy = 0, nav = false, shown = false;
  var showT = null, trickleT = null, hideT = null, navT = null, lastGesture = 0;

  function el() {
    if (bar) return bar;
    var st = document.createElement('style');
    st.textContent = '#lampbar{position:fixed;top:0;left:0;height:3px;width:0;background:#f00;z-index:2147483647;' +
      'pointer-events:none;opacity:0;box-shadow:0 0 6px rgba(255,0,0,.55);' +
      '-webkit-transition:width .2s ease-out,opacity .3s;transition:width .2s ease-out,opacity .3s}';
    (document.head || document.documentElement).appendChild(st);
    bar = document.createElement('div');
    bar.id = 'lampbar';
    (document.body || document.documentElement).appendChild(bar);
    return bar;
  }
  function set(x) { w = x; el().style.width = x + '%'; }
  function trickle() { if (w < 90) set(w + (90 - w) * (w < 50 ? 0.12 : 0.04)); }
  function show() {
    showT = null;
    if (shown) return;
    shown = true;
    clearTimeout(hideT);
    var b = el();
    b.style.webkitTransition = b.style.transition = 'none';
    set(0);
    b.offsetWidth;                                     // apply width 0 before animating
    b.style.webkitTransition = b.style.transition = '';
    b.style.opacity = '1';
    set(20);
    trickleT = setInterval(trickle, 250);
  }
  function start() {
    clearTimeout(hideT);
    if (!shown && !showT) showT = setTimeout(show, SHOW_AFTER);
  }
  function finish() {
    if (busy > 0 || nav) return;
    if (showT) { clearTimeout(showT); showT = null; }
    if (!shown) return;
    clearInterval(trickleT);
    set(100);
    hideT = setTimeout(function () {
      bar.style.opacity = '0';
      hideT = setTimeout(function () { shown = false; set(0); }, 300);
    }, 200);
  }
  function reset() {
    busy = 0; nav = false;
    clearTimeout(navT); clearTimeout(showT); clearInterval(trickleT); clearTimeout(hideT);
    showT = null; shown = false;
    if (bar) { bar.style.opacity = '0'; set(0); }
  }
  function navigating() {
    nav = true;
    start();
    clearTimeout(navT);
    navT = setTimeout(function () { nav = false; finish(); }, NAV_GIVE_UP);
  }
  function mine() { return new Date().getTime() - lastGesture < GESTURE_MS; }
  function begin() { busy++; start(); }
  function end() { busy = Math.max(0, busy - 1); finish(); }

  function gesture() { lastGesture = new Date().getTime(); }
  // pressing comes before the click the pages react to (their handlers may run before this deferred script's)
  var downs = ['pointerdown', 'mousedown', 'touchstart', 'click'];
  for (var i = 0; i < downs.length; i++) document.addEventListener(downs[i], gesture, true);
  document.addEventListener('submit', gesture, true);
  document.addEventListener('change', gesture, true);
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' || e.keyCode === 13) gesture();
  }, true);

  // following a link in this tab: after the page's own handlers (a handled click is prevented: Music swaps pages)
  window.addEventListener('click', function (e) {
    if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var a = e.target;
    while (a && !(a.tagName && a.tagName.toLowerCase() === 'a')) a = a.parentNode;
    if (!a || !a.href || a.hasAttribute('download')) return;
    var t = a.getAttribute('target');
    if (t && t !== '_self') return;
    if (!/^https?:/i.test(a.href) || a.host !== location.host) return;
    if (a.pathname === location.pathname && a.search === location.search && a.hash) return;   // an anchor on the page
    navigating();
  }, false);
  window.addEventListener('submit', function (e) {
    var f = e.target, t = f && f.getAttribute && f.getAttribute('target');
    if (!e.defaultPrevented && !(t && t !== '_self')) navigating();
  }, false);
  window.addEventListener('pageshow', reset, false);     // back to a page from the browser's cache
  // a page the scripts open themselves (location.href = …) right after the user's action
  window.addEventListener('beforeunload', function () { if (mine()) navigating(); }, false);

  // requests the user started (XMLHttpRequest and fetch)
  var X = window.XMLHttpRequest && window.XMLHttpRequest.prototype;
  if (X && X.send) {
    var send = X.send;
    X.send = function () {
      if (mine()) {
        var x = this, done = false;
        var stop = function () { if (!done) { done = true; end(); } };
        begin();
        // loadend, and readyState 4 for old browsers that lack it (the iPad's Safari 8): whichever comes first
        x.addEventListener('loadend', stop, false);
        x.addEventListener('readystatechange', function () { if (x.readyState === 4) stop(); }, false);
      }
      return send.apply(this, arguments);
    };
  }
  if (window.fetch) {
    var f0 = window.fetch;
    window.fetch = function () {
      var p = f0.apply(this, arguments);
      if (!mine()) return p;
      begin();
      p.then(end, end);
      return p;
    };
  }

  window.LampBar = { start: begin, done: end, reset: reset };     // for scripts that wait on something else
})();
