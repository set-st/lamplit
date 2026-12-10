/* Lamplit: the loading bar, a thin red line along the top edge (as on YouTube), in every section.
   It runs while something the user asked for is on its way:
   - a page loading (a link or form in this tab, or a page the scripts open right after the user's action);
   - requests the user started: XHR or fetch within a second of a press, Enter, a form or a choice (page swaps in
     Music, likes, playlists, settings); background polls on timers don't show it;
   - pictures of the first screen still loading after a page opened or a page swap;
   - audio and video started or moved by the user, until they actually play (Music, Movies, Tube);
   - long jobs on the server started by the user (LampBar.hold/release from the sections' scripts, kept across
     page loads in this tab).
   It appears at once and stays at least MIN_SHOW, so every action shows it. Loaded by the shared header
   (shared/templates/shared/ui.html), the reading page of Books and the start page.
   Plain ES5: the wall panel's old iPad (Safari 8) runs it too. */
(function () {
  if (window.LampBar) return;
  var MIN_SHOW = 400;             // ms the bar stays once shown, so even quick actions are seen
  var GESTURE_MS = 1000;          // a request or a player start this long after a user's action counts as theirs
  var NAV_GIVE_UP = 12000;        // ms: a page that never comes (a download, a cancelled navigation)
  var IMG_GIVE_UP = 8000;         // ms to wait for the pictures of the first screen
  var MEDIA_GIVE_UP = 30000;      // ms to wait for audio or video to start
  var HOLD_MAX = 30 * 60000;      // ms a server job may keep the bar (its page should release it sooner)
  var bar = null, w = 0, busy = 0, nav = false, shown = false, shownAt = 0;
  var trickleT = null, hideT = null, navT = null, finT = null, lastGesture = 0;

  function now() { return new Date().getTime(); }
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
    clearTimeout(hideT); clearTimeout(finT);
    if (shown) return;
    shown = true; shownAt = now();
    var b = el();
    b.style.webkitTransition = b.style.transition = 'none';
    set(0);
    b.offsetWidth;                                     // apply width 0 before animating
    b.style.webkitTransition = b.style.transition = '';
    b.style.opacity = '1';
    set(20);
    trickleT = setInterval(trickle, 250);
  }
  function finish() {
    if (busy > 0 || nav || !shown) return;
    var left = MIN_SHOW - (now() - shownAt);
    clearTimeout(finT);
    if (left > 0) { finT = setTimeout(finish, left); return; }
    clearInterval(trickleT);
    set(100);
    hideT = setTimeout(function () {
      bar.style.opacity = '0';
      hideT = setTimeout(function () { shown = false; set(0); }, 300);
    }, 200);
  }
  function reset() {
    busy = 0; nav = false;
    clearTimeout(navT); clearTimeout(finT); clearInterval(trickleT); clearTimeout(hideT);
    shown = false;
    if (bar) { bar.style.opacity = '0'; set(0); }
  }
  function mine() { return now() - lastGesture < GESTURE_MS; }

  // one piece of work: the bar runs until every begun piece has ended (or given up)
  function begin(maxMs) {
    var done = false, t = null;
    function end() {
      if (done) return;
      done = true; clearTimeout(t);
      busy = Math.max(0, busy - 1);
      finish();
    }
    busy++;
    show();
    if (maxMs) t = setTimeout(end, maxMs);
    return end;
  }
  function navigating() {
    nav = true;
    show();
    clearTimeout(navT);
    navT = setTimeout(function () { nav = false; finish(); }, NAV_GIVE_UP);
  }

  // what the user did, and when: pressing comes before the click the pages react to
  function gesture() { lastGesture = now(); }
  var downs = ['pointerdown', 'mousedown', 'touchstart', 'click', 'submit', 'change'];
  for (var i = 0; i < downs.length; i++) document.addEventListener(downs[i], gesture, true);
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' || e.key === ' ' || e.keyCode === 13 || e.keyCode === 32) gesture();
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
  window.addEventListener('beforeunload', function () { if (mine()) navigating(); }, false);
  window.addEventListener('pageshow', function (e) { if (e.persisted) { reset(); restoreHolds(); } }, false);

  // the pictures of the first screen: after a page opens and after the user's requests (page swaps)
  function images() {
    var list = document.images, pending = [], vh = window.innerHeight || 800;
    for (var i = 0; i < list.length; i++) {
      var im = list[i];
      if (im.complete || !(im.currentSrc || im.src)) continue;
      var r = im.getBoundingClientRect();
      if (r.bottom > 0 && r.top < vh && r.width > 0) pending.push(im);
    }
    if (!pending.length) return;
    var left = pending.length, end = begin(IMG_GIVE_UP);
    function one() { if (--left <= 0) end(); }
    for (var j = 0; j < pending.length; j++) {
      pending[j].addEventListener('load', one, false);
      pending[j].addEventListener('error', one, false);
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', images, false);
  else images();

  // requests the user started (XMLHttpRequest and fetch)
  var X = window.XMLHttpRequest && window.XMLHttpRequest.prototype;
  if (X && X.send) {
    var send = X.send;
    X.send = function () {
      if (mine()) {
        var x = this, end = begin(0), done = false;
        var stop = function () {
          if (done) return;
          done = true;
          setTimeout(function () { images(); end(); }, 0);     // after the page put the answer in place
        };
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
      var end = begin(0);
      p.then(end, end);
      return p;
    };
  }

  // audio and video the user starts or moves: until they play (media events don't bubble: listen while capturing)
  function mediaWait(m, maxMs) {
    if (m.__lampEnd) return;
    m.__lampEnd = begin(maxMs || MEDIA_GIVE_UP);
  }
  function mediaDone(e) {
    var m = e.target;
    if (!m || !m.__lampEnd) return;
    // seeking while paused ends when the seek is done; otherwise when the sound or picture comes
    if (e.type === 'seeked' && !m.paused) return;
    if (e.type === 'canplay' && !m.paused) return;
    var end = m.__lampEnd;
    m.__lampEnd = null;
    end();
  }
  function mediaStart(e) {
    var m = e.target;
    if (!m || !/^(audio|video)$/i.test(m.tagName || '') || !mine()) return;
    if (e.type === 'loadstart' && m.paused && !m.autoplay) return;      // only loading, not asked to play
    mediaWait(m);
  }
  var starts = ['play', 'seeking', 'loadstart'], ends = ['playing', 'seeked', 'canplay', 'pause', 'error', 'abort', 'emptied'];
  for (var s = 0; s < starts.length; s++) document.addEventListener(starts[s], mediaStart, true);
  for (var k = 0; k < ends.length; k++) document.addEventListener(ends[k], mediaDone, true);

  // long jobs on the server: a section's script holds the bar from the user's action until its status says done;
  // the hold survives page loads in this tab (a form posted, the page reloaded) through sessionStorage
  var holds = {}, HOLDS = 'lampHolds:' + (location.pathname.split('/')[1] || '');   // one list per section
  function store() {
    try {
      var keep = {};
      for (var key in holds) if (holds.hasOwnProperty(key)) keep[key] = holds[key].at;
      sessionStorage[HOLDS] = JSON.stringify(keep);
    } catch (e) {}
  }
  function hold(key, at) {
    if (holds[key]) return;
    at = at || now();
    var left = HOLD_MAX - (now() - at);
    if (left <= 0) return;
    holds[key] = { at: at, end: begin(left) };
    store();
  }
  function release(key) {
    var h = holds[key];
    if (!h) return;
    delete holds[key];
    store();
    h.end();
  }
  function restoreHolds() {
    var saved = {};
    try { saved = JSON.parse(sessionStorage[HOLDS] || '{}') || {}; } catch (e) {}
    for (var key in saved) if (saved.hasOwnProperty(key)) hold(key, +saved[key]);
  }
  restoreHolds();

  window.LampBar = {
    begin: begin,          // var end = LampBar.begin(maxMs): the bar runs until end() (or maxMs)
    hold: hold,            // LampBar.hold('scan'): a server job the user started; kept across page loads
    release: release,      // LampBar.release('scan'): its status says it is done (safe to call when not held)
    held: function (key) { return !!holds[key]; },
    wait: function (m, maxMs) { if (m) mediaWait(m, maxMs); },   // a player waiting for its stream (Tube)
    unwait: function (m) { if (m && m.__lampEnd) { var e = m.__lampEnd; m.__lampEnd = null; e(); } },
    images: images,
    reset: reset
  };
})();
