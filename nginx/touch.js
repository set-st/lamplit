/* iPad touch shim for Browservice (ES5, Safari 8). */
(function () {
  if (!('ontouchstart' in window)) return;
  var mode = null, down = false, lastY = 0, lastX = 0;

  function xy(t) { return [t.clientX | 0, t.clientY | 0]; }
  function isUi(e) {
    var el = e.target;
    while (el && el.getAttribute) {
      if (el.getAttribute('data-bsui')) return true;
      el = el.parentNode;
    }
    return false;
  }

  /* ---- On-screen keyboard helpers: iOS can't open the keyboard for the
     image-based view, so text goes through prompt() and is sent as key events. */
  function key(code) {
    putEvent('KDN_' + encodeKey(code));
    putEvent('KUP_' + encodeKey(code));
  }
  function typeText(text) {
    for (var i = 0; i < text.length; ++i) {
      var c = text.charCodeAt(i);
      if (c === 32) key(32);
      else if (c > 32) putEvent('KPR_' + encodeKey(c));
    }
  }
  /* Floating keyboard control: a small round handle that expands into a pill
     with [keyboard] [backspace] [enter], and collapses after inactivity. */
  var SVG_HEAD = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#fff" ' +
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">';
  var ICONS = {
    keyboard: SVG_HEAD + '<rect x="2" y="5" width="20" height="14" rx="2"/>' +
      '<path d="M6 9h.01M10 9h.01M14 9h.01M18 9h.01M6 13h.01M10 13h.01M14 13h.01M18 13h.01M8 16h8"/></svg>',
    backspace: SVG_HEAD + '<path d="M21 5H8l-6 7 6 7h13a1 1 0 0 0 1-1V6a1 1 0 0 0-1-1z"/>' +
      '<path d="M17 9l-6 6M11 9l6 6"/></svg>',
    enter: SVG_HEAD + '<path d="M9 10l-5 5 5 5"/><path d="M20 4v7a4 4 0 0 1-4 4H4"/></svg>',
    close: SVG_HEAD + '<path d="M9 6l6 6-6 6"/></svg>'
  };

  function addButtons() {
    var css = document.createElement('style');
    css.innerHTML =
      '#bsKbd{position:fixed;right:10px;bottom:10px;z-index:100;height:44px;' +
      'border-radius:22px;background:rgba(20,20,20,0.55);opacity:0.55;' +
      '-webkit-transition:opacity .2s;white-space:nowrap;font-size:0;' +
      'box-shadow:0 1px 4px rgba(0,0,0,0.3)}' +
      '#bsKbd.open{opacity:1;background:rgba(20,20,20,0.8)}' +
      '#bsKbd .b{display:inline-block;width:44px;height:44px;vertical-align:top}' +
      '#bsKbd .b svg{display:block;margin:11px}' +
      '#bsKbd .b.on{background:rgba(255,255,255,0.18);border-radius:22px}' +
      '#bsKbd .x{display:none}#bsKbd.open .x{display:inline-block}' +
      '#bsKbd.open .h{display:none}';
    document.getElementsByTagName('head')[0].appendChild(css);

    var bar = document.createElement('div');
    bar.id = 'bsKbd';
    bar.setAttribute('data-bsui', '1');
    var timer = null;

    function collapse() { bar.className = ''; if (timer) { clearTimeout(timer); timer = null; } }
    function poke() {
      bar.className = 'open';
      if (timer) clearTimeout(timer);
      timer = setTimeout(collapse, 6000);
    }

    var defs = [
      ['h', 'keyboard', function () { poke(); }],
      ['x', 'keyboard', function () {
        poke();
        var t = window.prompt('Текст / Text:', '');
        if (t) typeText(t);
        poke();
      }],
      ['x', 'backspace', function () { key(8); poke(); }],
      ['x', 'enter', function () { key(13); poke(); }],
      ['x', 'close', collapse]
    ];
    for (var i = 0; i < defs.length; ++i) {
      var b = document.createElement('div');
      b.className = 'b ' + defs[i][0];
      b.setAttribute('data-bsui', '1');
      b.innerHTML = ICONS[defs[i][1]];
      (function (el, fn) {
        el.addEventListener('touchstart', function (e) {
          e.preventDefault(); el.className += ' on';
        }, false);
        el.addEventListener('touchend', function (e) {
          e.preventDefault(); el.className = el.className.replace(' on', ''); fn();
        }, false);
        el.addEventListener('click', function (e) { e.preventDefault(); fn(); }, false);
      })(b, defs[i][2]);
      bar.appendChild(b);
    }
    document.body.appendChild(bar);
  }
  window.addEventListener('load', addButtons, false);

  /* Watchdog: if the server window is gone (restart / timeout), start a new one
     instead of hanging on "Invalid window handle" / "Connection lost". */
  window.addEventListener('load', function () {
    var errors = 0, leaving = false;
    window.addEventListener('pagehide', function () { leaving = true; }, false);
    function restart() { if (!leaving) { leaving = true; location.replace('/'); } }
    for (var i = 0; i < document.images.length; ++i) {
      document.images[i].addEventListener('load', function () { errors = 0; }, false);
      document.images[i].addEventListener('error', function () {
        if (++errors >= 2) restart();
      }, false);
    }
    setInterval(function () {
      if (typeof shutdown !== 'undefined' && shutdown) restart();
    }, 1000);
  }, false);

  /* One finger:
       - quick swipe          -> scroll (mouse wheel, 1:1 pixels)
       - tap                  -> click
       - hold still 250ms     -> mouse down (long press / drag sliders)
     Two fingers: always scroll. */
  var HOLD_MS = 250, MOVE_PX = 10;
  var holdTimer = null, sx = 0, sy = 0;

  function wheel(dy) {
    while (dy !== 0) {
      var d = Math.max(-180, Math.min(180, dy));
      putEvent('MWH_' + mouseX + '_' + mouseY + '_' + d);
      dy -= d;
    }
  }
  function clearHold() { if (holdTimer) { clearTimeout(holdTimer); holdTimer = null; } }

  document.addEventListener('touchstart', function (e) {
    if (typeof putEvent !== 'function') return;
    if (isUi(e)) return;
    e.preventDefault();
    if (e.touches.length >= 2) {
      clearHold();
      if (down) { putEvent('MUP_' + mouseX + '_' + mouseY + '_0'); down = false; }
      mode = 'scroll';
      lastY = (e.touches[0].clientY + e.touches[1].clientY) / 2;
      return;
    }
    var p = xy(e.changedTouches[0]);
    mouseX = sx = p[0]; mouseY = sy = p[1]; lastY = p[1];
    mode = 'pending';
    putEvent('MMO_' + mouseX + '_' + mouseY);
    clearHold();
    holdTimer = setTimeout(function () {
      holdTimer = null;
      if (mode !== 'pending') return;
      mode = 'mouse'; down = true;
      putEvent('MDN_' + mouseX + '_' + mouseY + '_0');
    }, HOLD_MS);
  }, false);

  document.addEventListener('touchmove', function (e) {
    if (isUi(e)) { e.preventDefault(); return; }
    e.preventDefault();
    var y;
    if (e.touches.length >= 2) {
      y = (e.touches[0].clientY + e.touches[1].clientY) / 2;
    } else {
      var p = xy(e.touches[0]);
      y = p[1];
      if (mode === 'pending' &&
          Math.abs(p[0] - sx) + Math.abs(p[1] - sy) > MOVE_PX) {
        clearHold();
        mode = 'scroll';
      }
      if (mode === 'mouse' && down) {
        mouseX = p[0]; mouseY = p[1];
        putEvent('MMO_' + mouseX + '_' + mouseY);
        return;
      }
    }
    if (mode === 'scroll') {
      var dy = Math.round(y - lastY);
      if (dy !== 0) { lastY = y; wheel(dy); }
    }
  }, false);

  function end(e) {
    if (isUi(e)) return;
    e.preventDefault();
    clearHold();
    if (mode === 'pending') {
      putEvent('MDN_' + sx + '_' + sy + '_0');
      putEvent('MUP_' + sx + '_' + sy + '_0');
    } else if (mode === 'mouse' && down) {
      var p = xy(e.changedTouches[0]);
      mouseX = p[0]; mouseY = p[1];
      putEvent('MUP_' + mouseX + '_' + mouseY + '_0');
    }
    down = false;
    if (e.touches.length === 0) mode = null;
  }
  document.addEventListener('touchend', end, false);
  document.addEventListener('touchcancel', end, false);
})();
