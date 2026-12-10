/* The reading page: pagination, footnotes, menu, settings sheet, bookmarks and quotes. ES5 only (iOS 8 Safari);
   the page data is window.D (read.html). */
(function () {
  var D = window.D;
  var L = D.t, B = D.b, C = D.c, N = D.n, S = D.s, CUM = D.cum, TITLES = D.titles, MARKS = D.marks, NUM = D.num, FONTS = D.fonts, NOTES = D.notes;
  var root = document.documentElement, PAGED = S.md === 'pages';
  var vp, tx, page = 0, pages = 1, step = 1, W = 0, H = 0, top = 0, saveT = null, swipedAt = 0;
  function $(id) { return document.getElementById(id); }
  function has(el, c) { return (' ' + el.className + ' ').indexOf(' ' + c + ' ') >= 0; }
  function add(el, c) { if (!has(el, c)) el.className += ' ' + c; }
  function rm(el, c) { el.className = (' ' + el.className + ' ').replace(' ' + c + ' ', ' ').replace(/^\s+|\s+$/g, ''); }
  function xhr(url, body, cb) {
    var x = new XMLHttpRequest();
    x.open('POST', url, true);
    x.setRequestHeader('Content-Type', 'application/x-www-form-urlencoded');
    x.onreadystatechange = function () { if (x.readyState === 4 && cb) cb(x.status, x.responseText); };
    x.send(body || '');
  }
  function go(url) { location.href = url; }
  function toast(t) {
    var el = $('toast'); el.innerHTML = t; el.style.display = 'block';
    clearTimeout(toast.t); toast.t = setTimeout(function () { el.style.display = 'none'; }, 1300);
  }
  function scrollMax() { return Math.max(document.body.scrollHeight - window.innerHeight, 0); }
  function frac() {
    if (PAGED) return pages > 1 ? page / pages : 0;
    var h = scrollMax(); return h > 0 ? window.pageYOffset / h : 0;
  }
  function gpct(f) { return CUM[C] + f * (CUM[C + 1] - CUM[C]); }
  function savePos() {
    if (saveT) clearTimeout(saveT);
    saveT = setTimeout(function () { xhr('/read/_pos?b=' + B + '&c=' + C + '&y=' + frac().toFixed(4)); }, 800);
  }
  function pct(g) { return (g * 100).toFixed(1).replace('.', ',') + '%'; }

  /* ---------- settings, theme ---------- */
  function saveS() {
    var a = [], k;
    for (k in S) if (S.hasOwnProperty(k)) a.push(k + '=' + encodeURIComponent(S[k]));
    document.cookie = D.ck + '=' + encodeURIComponent(a.join('&')) + '; path=/; max-age=31536000';   /* per profile */
  }
  function isNight() {
    if (S.dn === 'night') return true;
    if (S.dn !== 'auto') return false;
    var h = new Date().getHours(), a = +S.nf, b = +S.nto;
    return a > b ? (h >= a || h < b) : (h >= a && h < b);
  }
  function applyTheme() {
    var t = 't-' + (isNight() ? S.nt : S.dt);
    if (!has(root, t)) root.className = root.className.replace(/\bt-\w+/g, '').replace(/\s+/g, ' ') + ' ' + t;
  }
  function dynCss() {
    var h = S.hy === '1' ? 'auto' : 'manual';
    return '.text{font-family:' + FONTS[S.ff] + ';font-size:' + S.fs + 'px;line-height:' + S.lh +
      ';-webkit-hyphens:' + h + ';hyphens:' + h + '}' +
      '.text p{text-indent:' + S.ind + 'em;margin:0 0 ' + S.ps + 'em;text-align:' + S.al + '}' +
      '.wrap{padding-left:' + S.mh + 'px;padding-right:' + S.mh + 'px}' +
      'html.t-custom body{background:' + S.cbg + ';color:' + S.cfg + '}' +
      'html.t-custom .pnl{background-color:' + S.cbg + ';color:' + S.cfg + '}' +
      'html.t-custom #fnl{background:' + rgbaJs(S.cbg, 0.94) + ';color:' + S.cfg + '}' +
      '#fnl{font-family:' + FONTS[S.ff] + ';font-size:' + Math.max(14, Math.round(S.fs * 0.85)) + 'px}';
  }
  function rgbaJs(h, a) {
    return 'rgba(' + parseInt(h.substr(1, 2), 16) + ',' + parseInt(h.substr(3, 2), 16) + ',' + parseInt(h.substr(5, 2), 16) + ',' + a + ')';
  }
  function applyDim() { var d = $('dim'); d.style.opacity = S.dim / 100; d.style.display = +S.dim > 0 ? 'block' : 'none'; }
  function fmt(k, v) {
    if (k === 'nf' || k === 'nto') return v + ':00';
    if (k === 'lh') return (+v).toFixed(2);
    if (k === 'ind' || k === 'ps') return (+v).toFixed(1);
    if (k === 'dim') return v + '%';
    return String(v);
  }
  function updButtons() {
    var els = $('set').getElementsByTagName('a'), i, e, k, v;
    for (i = 0; i < els.length; ++i) {
      e = els[i]; k = e.getAttribute('data-k'); v = e.getAttribute('data-v');
      if (k && v !== null) { if (String(S[k]) === v) add(e, 'on'); else rm(e, 'on'); }
      if (has(e, 'swc')) { e.style.background = S.cbg; e.style.color = S.cfg; }
    }
    for (k in NUM) if ($('v-' + k)) $('v-' + k).innerHTML = fmt(k, S[k]);
    $('dimr').value = S.dim;
    $('bdn').innerHTML = isNight() ? D.svg.sun + '<br>' + L.day : D.svg.moon + '<br>' + L.night;
  }
  function changed(k) {
    saveS();
    if (k === 'md' || k === 'lg') { go('/read/' + B + '/' + C + '?y=' + frac().toFixed(4)); return; }
    var f = frac();
    $('dyn').textContent = dynCss();
    applyTheme(); applyDim(); updButtons();
    if (!PAGED) { if (S.st === '1') add($('hdr'), 'corner'); else rm($('hdr'), 'corner'); }
    if (PAGED) layout(f);
    else window.scrollTo(0, Math.round(f * scrollMax()));
  }

  /* ---------- pagination ---------- */
  function setT(x, anim) {
    var a = anim && S.an === 'slide';
    tx.style.webkitTransition = a ? '-webkit-transform .22s ease-out' : 'none';
    tx.style.transition = a ? 'transform .22s ease-out' : 'none';
    var v = 'translate3d(' + x + 'px,0,0)';
    tx.style.webkitTransform = v; tx.style.transform = v;
  }
  function status() {
    var f = PAGED ? (page + 1) / pages : frac(), g = gpct(f);
    if (PAGED) $('pn').innerHTML = (page + 1) + ' / ' + pages + (FN ? '&hellip;' : '');
    $('pc').innerHTML = pct(g);
    $('pbf').style.width = (g * 100).toFixed(2) + '%';
    markState();
  }
  function show(anim) { setT(-page * step, anim); status(); savePos(); }
  /* The Android app draws the book under the camera and to the rounded corners of the screen; it tells where they
     are (MediaApp.screen(): the top cutout {l, t, r, b} and the corner radii, CSS px), so the status lines go around
     the camera and stay clear of the corners, and the text starts below the camera */
  function screenInfo() {
    try { if (window.MediaApp && window.MediaApp.screen) return JSON.parse(window.MediaApp.screen()) || {}; } catch (e) {}
    return {};
  }
  function cornerInset(r, y) {           /* how far a corner of radius r cuts into the line at height y from the edge */
    if (!r || y >= r) return 0;
    return Math.ceil(r - Math.sqrt(r * r - (r - y) * (r - y)));
  }
  function edges(st) {
    var sc = screenInfo(), c = sc.cut, h = $('hdr'), ft = $('ftr'), hc = $('hc'), mt = $('mtop');
    if (!(c && c.b > 0 && c.b < window.innerHeight / 4)) c = null;
    /* the status text's middle as far from the top as the bottom line's is from the bottom (13.5 px), or on the
       camera's middle when that is lower; the text starts below both */
    var mid = Math.max(13.5, c ? (c.t + c.b) / 2 : 0);
    var band = st ? Math.ceil(mid * 2) : 0, line = Math.round(mid * 2);
    if (c) band = Math.max(band, Math.ceil(c.b) + 2);
    var pt = Math.max(14, cornerInset(sc.rt || 0, 6) + 6), pb = Math.max(14, cornerInset(sc.rb || 0, 6) + 6);
    h.style.height = band + 'px'; h.style.lineHeight = line + 'px';
    h.style.paddingLeft = h.style.paddingRight = pt + 'px';
    ft.style.paddingLeft = ft.style.paddingRight = pb + 'px';
    ft.style.bottom = Math.round(mid - 10.5) + 'px';          /* the bottom line as far from the edge as the top one */
    EDGE = mid;
    hc.style.maxWidth = c && c.l > W * 0.25 ? Math.max(40, Math.floor(c.l - pt - 10)) + 'px' : '';
    /* a camera at the top: the menu's top bar keeps Back and the bookmark on its first row (at the sides of the
       camera) and puts the title on a row of its own below them */
    if (c) add(mt, 'cut'); else rm(mt, 'cut');
    if (!PAGED) document.body.style.paddingTop = (c ? Math.ceil(c.b) : 0) + 'px';
    if (!PAGED) { h.style.top = (c && c.r > W - 120 ? Math.ceil(c.b) + 4 : 4) + 'px'; h.style.right = Math.max(6, cornerInset(sc.rt || 0, 4)) + 'px'; h.style.height = ''; h.style.lineHeight = ''; h.style.paddingLeft = h.style.paddingRight = ''; }
    return band;
  }
  var EDGE = 13.5;
  window.screenChanged = function () { if (PAGED) layout(frac()); else edges(S.st === '1'); };
  function layout(f, anchorId) {
    W = window.innerWidth; H = window.innerHeight;
    resetText();
    var st = S.st === '1', mv = +S.mv, mh = +S.mh;
    top = edges(st) + mv;
    var bot = (st ? Math.ceil(EDGE + 12.5) : 0) + mv, cw = W - 2 * mh, ch = H - top - bot, gap = Math.max(2 * mh, 20);
    $('hdr').style.display = $('ftr').style.display = $('pb').style.display = st ? 'block' : 'none';
    vp.style.width = W + 'px'; vp.style.height = (top + ch) + 'px';
    vp.scrollLeft = vp.scrollTop = 0;   /* the browser scrolls it to a #fragment; pages are moved by transform */
    tx.style.marginLeft = mh + 'px'; tx.style.marginTop = top + 'px';
    tx.style.width = cw + 'px'; tx.style.height = ch + 'px';
    var cols = S.co === '2' ? 2 : S.co === '1' ? 1 : (W >= 900 ? 2 : 1);
    var colw = Math.floor((cw - gap * (cols - 1)) / cols);
    tx.style.webkitColumnWidth = colw + 'px'; tx.style.columnWidth = colw + 'px';
    tx.style.webkitColumnGap = gap + 'px'; tx.style.columnGap = gap + 'px';
    var media = tx.querySelectorAll('img,svg'), i;
    for (i = 0; i < media.length; ++i) media[i].style.maxHeight = (ch - 4) + 'px';
    step = cw + gap; COLS = cols; GAP = gap;
    setT(0);
    if (hasNotes && S.fn === 'page') fnStart(ch, colw + gap, colw);
    var anchor = anchorId ? document.getElementById(anchorId) : null;
    for (;;) {                       /* footnotes: lay out only up to the page that is shown */
      countPages();
      if (anchor) {
        var r = anchor.getBoundingClientRect(), base = tx.getBoundingClientRect();
        page = Math.floor((r.left - base.left + 1) / step);
      } else if (f === 'last') page = FN ? 1e9 : pages - 1;
      else page = Math.floor(f * pages + 0.0001);
      if (!FN || fnFinalCol() >= (page + 1) * cols - 1) break;
      fnStep();
    }
    countPages();
    page = Math.max(0, Math.min(pages - 1, page));
    show(false);
    if (FN) fnBackground();
  }
  /* ---------- footnotes: a layer at the bottom, shown on tap ---------- */
  function esc(t) { return String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
  var curRef = null, ORIG = '', placed = false, hasNotes = false;
  /* A note box shows pieces of notes: [key, from, to] in the note text (paragraphs joined by
     "\n"), so a long note can start under its page and continue at the bottom of the next one. */
  function noteText(k) { return NOTES[k] ? NOTES[k].p.join('\n') : ''; }
  function segsOf(refs) {
    var s = [], i, k;
    for (i = 0; i < refs.length; ++i) { k = refs[i].getAttribute('data-n'); if (NOTES[k]) s.push([k, 0, noteText(k).length]); }
    return s;
  }
  function noteBox(segs) {
    var box = document.createElement('div'), h = '', i, j, s, p;
    box.className = 'fnbox';
    for (i = 0; i < segs.length; ++i) {
      s = segs[i]; p = noteText(s[0]).slice(s[1], s[2]).split('\n');
      h += '<div class="fni">' + (s[1] ? '' : '<b>' + esc(NOTES[s[0]].l) + '</b>');
      for (j = 0; j < p.length; ++j) h += (j ? '<br>' : '') + esc(p[j]);
      h += '</div>';
    }
    box.innerHTML = h;
    return box;
  }
  function blockOf(n) {
    var re = /^(P|DIV|H[1-6]|LI|BLOCKQUOTE|TABLE|PRE|DL|UL|OL|SECTION|FIGURE)$/;
    while (n && n !== tx && !(n.nodeType === 1 && re.test(n.tagName))) n = n.parentNode;
    return n;
  }
  function hasBlockChild(el) {
    for (var c = el.firstChild; c; c = c.nextSibling) if (c.nodeType === 1 && /^(P|DIV|H[1-6]|TABLE|UL|OL|BLOCKQUOTE)$/.test(c.tagName)) return true;
    return false;
  }
  function firstChar(n) { var i = 0; while (i < n.data.length - 1 && /\s/.test(n.data.charAt(i))) i++; return i; }
  /* first character of the line at height y in column col (binary search over character boxes) */
  function posAt(col, y, cstep) {
    var base = tx.getBoundingClientRect(), ty = base.top + y, rg = document.createRange();
    function before(n, o) {
      rg.setStart(n, o); rg.setEnd(n, o + 1);
      var rs = rg.getClientRects(), r = rs.length ? rs[0] : rg.getBoundingClientRect();
      var c = Math.floor((r.left - base.left + 1) / cstep);
      return c < col || (c === col && r.bottom <= ty);
    }
    var w = document.createTreeWalker(tx, 4, null, false), nodes = [], n;
    while ((n = w.nextNode())) {     /* raised text (footnote marks, sup/sub) would confuse the line search */
      var pt = n.parentNode;
      if (/\S/.test(n.data) && !inBox(n) && !(pt && (pt.className === 'fn' || /^(SUP|SUB)$/.test(pt.tagName)))) nodes.push(n);
    }
    var lo = 0, hi = nodes.length, mid;
    while (lo < hi) { mid = (lo + hi) >> 1; if (before(nodes[mid], firstChar(nodes[mid]))) lo = mid + 1; else hi = mid; }
    if (lo > 0) {
      var pn = nodes[lo - 1], a = firstChar(pn), z = pn.data.length;
      while (a < z) { mid = (a + z) >> 1; if (before(pn, mid)) a = mid + 1; else z = mid; }
      if (a < pn.data.length) return [pn, a];
    }
    return lo < nodes.length ? [nodes[lo], firstChar(nodes[lo])] : null;
  }
  /* character offset of (node, off) in the chapter text, ignoring inserted note boxes, and back */
  function inBox(n) { for (var p = n.parentNode; p && p !== tx; p = p.parentNode) if (p.className === 'fnbox') return true; return false; }
  function allText() {
    var w = document.createTreeWalker(tx, 4, null, false), a = [], n;
    while ((n = w.nextNode())) if (!inBox(n)) a.push(n);
    return a;
  }
  function offsetOf(node, off) {
    var a = allText(), g = 0, i;
    for (i = 0; i < a.length; ++i) { if (a[i] === node) return g + off; g += a[i].data.length; }
    return -1;
  }
  function posOf(g) {
    var a = allText(), i;
    for (i = 0; i < a.length; ++i) { if (g < a[i].data.length) return [a[i], g]; g -= a[i].data.length; }
    return null;
  }
  /* move a text position back to the start of its word, across inline tags (but not into
     the previous block): splitting inside "word[1]," would leave a lone comma on the next page */
  function wordStart(pos) {
    if (!pos) return pos;
    var a = allText(), k = a.indexOf(pos[0]), n = pos[0], off = pos[1], blk = blockOf(n.parentNode);
    for (;;) {
      while (off > 0 && /\S/.test(n.data.charAt(off - 1))) off--;
      if (off > 0 || k <= 0) break;
      var pn = a[k - 1];
      if (blockOf(pn.parentNode) !== blk || !pn.data.length || /\s/.test(pn.data.charAt(pn.data.length - 1))) break;
      k--; n = pn; off = pn.data.length;
    }
    return [n, off];
  }
  function precedes(el, pos) { return !!(pos[0].compareDocumentPosition(el) & 2); }
  /* insert node into the text flow at a text position (splits the paragraph); returns the
     position actually used (moved back to the start of the word) as a character offset */
  function insertAtPos(pos, node) {
    if (!pos) { tx.appendChild(node); return 1e9; }   /* the text ends earlier: put it at the end */
    var c = pos[0], off = pos[1];
    while (off > 0 && /\S/.test(c.data.charAt(off - 1))) off--;      /* never split a word */
    var g = offsetOf(c, off), blk = blockOf(c.parentNode);
    if (!blk || blk === tx) return -1;
    if ((blk.tagName === 'P' || blk.tagName === 'DIV') && !hasBlockChild(blk)) {
      var pre = document.createRange();
      pre.setStart(blk, 0); pre.setEnd(c, off);
      if (pre.toString().replace(/\s+/g, '')) {
        var post = document.createRange();
        post.setStart(c, off); post.setEnd(blk, blk.childNodes.length);
        var nb = blk.cloneNode(false);
        nb.removeAttribute('id'); nb.className = (nb.className ? nb.className + ' ' : '') + 'cont';
        nb.appendChild(post.extractContents());
        blk.parentNode.insertBefore(nb, blk.nextSibling);
        blk.parentNode.insertBefore(node, nb);
        return g;
      }
    }
    blk.parentNode.insertBefore(node, blk);
    return g;
  }
  /* Footnotes at the bottom of each column: the text is cut where the notes start.
     Each insertion makes the browser lay out the whole chapter again, which is slow on old
     devices, so: one layout per step (boxes are measured outside the text, all reads come
     before the writes), only the pages up to the current one are done before showing it,
     the rest is done in the background, and the finished list of cuts is cached per
     chapter + screen + settings (replaying it costs a single layout). */
  var FN = null, fnTimer = null, COLS = 1, GAP = 0;
  function fnKey(ch, cstep) {
    var k = ['fs', 'lh', 'mh', 'mv', 'ind', 'ps', 'al', 'hy', 'ff', 'co', 'st'], v = [], i;
    for (i = 0; i < k.length; ++i) v.push(S[k[i]]);
    return 'fn4:' + B + ':' + C + ':' + W + 'x' + ch + ':' + cstep + ':' + v.join(',') + ':' + ORIG.length;
  }
  function colOf(el, base, cstep) { return Math.floor((el.getBoundingClientRect().left - base.left + 1) / cstep); }
  function fitBox(box, col, base, ch, cstep) {      /* returns the margin that puts the box on the column bottom */
    var rb = box.getBoundingClientRect(), bottom = base.top + ch;
    return Math.floor((rb.left - base.left + 1) / cstep) === col && rb.bottom < bottom - 1 ? bottom - rb.bottom - 1 : 0;
  }
  function fnStart(ch, cstep, colw) {
    var refs = tx.querySelectorAll('a.fn'), key = fnKey(ch, cstep), ops = null, maxh = Math.floor(ch * 0.5), i;
    placed = true;
    try { ops = JSON.parse(localStorage.getItem(key) || 'null'); } catch (e) {}
    if (ops) {                                     /* replay the cached cuts */
      var boxes = [], base, m = [];
      for (i = 0; i < ops.length; ++i) {
        var o = ops[i], el;
        if (o.k === 'r') { el = document.createElement('div'); el.className = 'fnbr'; }
        else {
          el = noteBox(o.s);
          boxes.push([el, o.c]);
        }
        insertAtPos(posOf(o.g), el);
      }
      base = tx.getBoundingClientRect();
      for (i = 0; i < boxes.length; ++i) m.push(fitBox(boxes[i][0], boxes[i][1], base, ch, cstep));
      for (i = 0; i < boxes.length; ++i) if (m[i]) boxes[i][0].style.marginTop = m[i] + 'px';
      return;
    }
    var meas = document.createElement('div');
    meas.className = 'text';
    meas.style.cssText = 'position:absolute;left:-9999px;top:0;visibility:hidden;width:' + colw + 'px';
    document.body.appendChild(meas);
    FN = {refs: refs, i: 0, ops: [], key: key, ch: ch, cstep: cstep, maxh: maxh, meas: meas, guard: 0,
          pm: Math.ceil(+S.ps * +S.fs) + 6, last: null, carry: null};
    if (!refs.length) fnFinish();
  }
  function fnMeasure(segs) {
    if (!segs.length) return 0;
    FN.meas.innerHTML = '';
    var bx = noteBox(segs);
    FN.meas.appendChild(bx);
    return bx.offsetHeight;
  }
  /* end of the last whole word of t[a..b) */
  function wordEnd(t, a, b) {
    if (b < t.length && !/\s/.test(t.charAt(b))) while (b > a && !/\s/.test(t.charAt(b))) b--;
    while (b > a && /\s/.test(t.charAt(b - 1))) b--;
    return b;
  }
  /* split note pieces into [what fits in lim pixels, the rest] (cut between words) */
  function fnSplit(segs, lim) {
    if (fnMeasure(segs) <= lim) return [segs, []];
    var fit = [], k, s, t, lo, hi, mid, b;
    for (k = 0; k < segs.length - 1; ++k) {
      if (fnMeasure(fit.concat([segs[k]])) > lim) break;
      fit.push(segs[k]);
    }
    s = segs[k]; t = noteText(s[0]); lo = s[1]; hi = s[2];
    while (hi - lo > 1) {
      mid = (lo + hi) >> 1;
      if (fnMeasure(fit.concat([[s[0], s[1], wordEnd(t, s[1], mid)]])) <= lim) lo = mid; else hi = mid;
    }
    b = wordEnd(t, s[1], lo);
    if (b > s[1]) fit.push([s[0], s[1], b]);
    while (b < s[2] && /\s/.test(t.charAt(b))) b++;
    return [fit, [[s[0], b, s[2]]].concat(segs.slice(k + 1))];
  }
  function fnFinish() {
    if (!FN) return;
    if (FN.last) {
      var mt = fitBox(FN.last[0], FN.last[1], tx.getBoundingClientRect(), FN.ch, FN.cstep);
      if (mt) FN.last[0].style.marginTop = mt + 'px';
    }
    if (FN.meas.parentNode) FN.meas.parentNode.removeChild(FN.meas);
    try { localStorage.setItem(FN.key, JSON.stringify(FN.ops)); } catch (e) {}
    FN = null;
  }
  function fnCancel() {
    if (fnTimer) { clearTimeout(fnTimer); fnTimer = null; }
    if (FN && FN.meas.parentNode) FN.meas.parentNode.removeChild(FN.meas);
    FN = null;
  }
  /* last column whose layout is final (all columns before the next unplaced reference) */
  function fnFinalCol() {
    if (!FN) return 1e9;
    if (FN.carry) return FN.carry.col - 1;
    return colOf(FN.refs[FN.i], tx.getBoundingClientRect(), FN.cstep) - 1;
  }
  /* [column, bottom] of the last line of the chapter text */
  function textEnd(base, cstep) {
    var a = allText(), i, n, k, rg = document.createRange(), r;
    for (i = a.length - 1; i >= 0; --i) {
      n = a[i]; k = n.data.length;
      while (k > 0 && /\s/.test(n.data.charAt(k - 1))) k--;
      if (!k) continue;
      rg.setStart(n, k - 1); rg.setEnd(n, k); r = rg.getBoundingClientRect();
      return [Math.floor((r.left - base.left + 1) / cstep), r.bottom - base.top];
    }
    return null;
  }
  function fnStep() {
    var F = FN, refs = F.refs, ch = F.ch, cstep = F.cstep, i = F.i, carry = F.carry;
    if ((i >= refs.length && !carry) || F.guard++ > 1000) { fnFinish(); return; }
    /* reads (one full layout) */
    var base = tx.getBoundingClientRect(), group = [], j, el, sp;
    var col = carry ? carry.col : colOf(refs[i], base, cstep), pre = carry ? carry.segs : [];
    var lastMargin = F.last ? fitBox(F.last[0], F.last[1], base, ch, cstep) : 0;
    for (j = i; j < refs.length; ++j) { if (colOf(refs[j], base, cstep) !== col) break; group.push(refs[j]); }
    /* the text carried over from the previous page goes first; what does not fit in half a
       page is carried on to the next one */
    if (!group.length && !posAt(col, 2, cstep)) {    /* the text has ended: the notes fill whole pages */
      sp = fnSplit(pre, ch - F.pm);
      el = noteBox(sp[0].length ? sp[0] : pre);
      if (lastMargin) F.last[0].style.marginTop = lastMargin + 'px';
      insertAtPos(null, el);
      F.ops.push({k: 'b', g: 1e9, s: sp[0].length ? sp[0] : pre, c: -1});
      F.last = null;
      F.carry = sp[0].length && sp[1].length ? {segs: sp[1], col: col + 1} : null;
      if (!F.carry) fnFinish();
      return;
    }
    var te = textEnd(base, cstep), lim = te && te[0] === col ? Math.max(F.maxh, ch - te[1] - F.pm - 4) : F.maxh;
    sp = fnSplit(pre.concat(segsOf(group)), lim); var cut = ch - fnMeasure(sp[0]) - F.pm, popTop = 1e9;
    while (group.length > 1 && group[group.length - 1].getBoundingClientRect().bottom - base.top > cut) {
      popTop = group.pop().getBoundingClientRect().top - base.top;
      sp = fnSplit(pre.concat(segsOf(group)), lim); cut = ch - fnMeasure(sp[0]) - F.pm;
    }
    var first = group.length ? group[0].getBoundingClientRect() : null, pos, g, y = Math.min(cut, popTop + 2);
    var moveRef = false;
    if (first && first.bottom - base.top > cut) {   /* the reference itself does not fit: move it on */
      y = first.top - base.top + 2;
      if (carry) { group = []; sp = fnSplit(pre, Math.min(lim, ch - y - F.pm)); } /* the carried text still goes here */
      else moveRef = true;
    }
    pos = wordStart(posAt(col, y, cstep));
    if (!moveRef && group.length && pos) {      /* only references that stay above the cut go into this box */
      j = group.length;
      while (group.length && !precedes(group[group.length - 1], pos)) group.pop();
      if (!group.length && !carry) moveRef = true;
      else if (group.length !== j) sp = fnSplit(pre.concat(segsOf(group)), lim);
    }
    if (!sp[0].length) moveRef = true;      /* no room at all */
    /* writes */
    if (lastMargin) F.last[0].style.marginTop = lastMargin + 'px';
    if (moveRef) {
      el = document.createElement('div'); el.className = 'fnbr';
      g = insertAtPos(pos, el);
      if (g >= 0) F.ops.push({k: 'r', g: g});
      if (g < 0 || F.guard > 900) { F.i += group.length; F.carry = null; }
      else if (carry) F.carry = {segs: pre, col: col + 1};
      F.last = null;
    } else {
      el = noteBox(sp[0]);
      g = insertAtPos(pos, el);
      if (g >= 0) { F.ops.push({k: 'b', g: g, s: sp[0], c: col}); F.last = [el, col]; }
      else F.last = null;
      F.i += group.length;
      F.carry = sp[1].length ? {segs: sp[1], col: col + 1} : null;
    }
    if (F.i >= refs.length && !F.carry) fnFinish();
  }
  function fnEnsure(col) { while (FN && fnFinalCol() < col) fnStep(); }
  function countPages() { pages = Math.max(1, Math.round((tx.scrollWidth + GAP) / step)); }
  function fnBackground() {
    if (fnTimer) clearTimeout(fnTimer);
    fnTimer = setTimeout(function () {
      fnTimer = null;
      if (!FN) return;
      fnStep(); countPages(); status();
      if (FN) fnBackground();
    }, 40);
  }
  function resetText() {
    fnCancel();
    if (!placed) return;
    tx.innerHTML = ORIG;
    for (var i = 0; i < MARKS.length; ++i) if (MARKS[i].k === 'q' && MARKS[i].c === C) highlight(MARKS[i].x);
    placed = false;
  }
  function fnOpen() { return has(root, 'fnopen'); }
  function showNote(a) {
    var o = NOTES[a.getAttribute('data-n')], h = '<div class="fni"><b>' + esc(o.l) + '</b>', j;
    for (j = 0; j < o.p.length; ++j) h += (j ? '<br>' : '') + esc(o.p[j]);
    h += '</div>';
    var l = $('fnl'), ln = document.createElement('a');
    l.innerHTML = h; l.scrollTop = 0;
    ln.className = 'fnlink'; ln.setAttribute('href', a.getAttribute('href') || '#');   /* no markup built from the href */
    ln.innerHTML = L.open_notes + ' &#8250;';
    l.appendChild(ln);
    if (curRef) rm(curRef, 'cur');
    curRef = a; add(a, 'cur');
    add(root, 'fnopen');
  }
  function hideNote() { rm(root, 'fnopen'); if (curRef) { rm(curRef, 'cur'); curRef = null; } }

  function next() {
    if (FN) { fnEnsure((page + 2) * COLS - 1); countPages(); }
    if (page < pages - 1) { page++; show(true); }
    else if (C + 1 < N) go('/read/' + B + '/' + (C + 1));
    else toast(L.end_book);
  }
  function prev() {
    if (page > 0) { page--; show(true); }
    else if (C > 0) go('/read/' + B + '/' + (C - 1) + '?last=1');
  }

  /* ---------- menu, slider ---------- */
  function menuOpen() { return has(root, 'menu') || has(root, 'sets'); }
  function openMenu() { add(root, 'menu'); syncSlider(); updButtons(); markState(); }
  function closeMenu() { rm(root, 'menu'); rm(root, 'sets'); }
  function locate(g) {
    var c = 0;
    while (c < N - 1 && CUM[c + 1] <= g) c++;
    var w = CUM[c + 1] - CUM[c];
    return [c, w > 0 ? Math.min(1, Math.max(0, (g - CUM[c]) / w)) : 0];
  }
  function slLabel(g) {
    var l = locate(g);
    $('sll').textContent = (TITLES[l[0]] || L.part.replace('%d', l[0] + 1)) + ' · ' + pct(g);
  }
  function syncSlider() { var g = gpct(frac()); $('sl').value = Math.round(g * 1000); slLabel(g); }
  function jump(g) {
    var l = locate(g);
    if (l[0] !== C) { go('/read/' + B + '/' + l[0] + '?y=' + l[1].toFixed(4)); return; }
    if (PAGED) {
      while (FN && fnFinalCol() < (Math.floor(l[1] * pages + 0.0001) + 1) * COLS - 1) { fnStep(); countPages(); }
      page = Math.max(0, Math.min(pages - 1, Math.floor(l[1] * pages + 0.0001))); show(false);
    }
    else { window.scrollTo(0, Math.round(l[1] * scrollMax())); }
  }

  /* ---------- bookmarks, quotes ---------- */
  function pageMarks() {
    var r = [], i, m;
    for (i = 0; i < MARKS.length; ++i) {
      m = MARKS[i];
      if (m.k !== 'b' || m.c !== C) continue;
      if (PAGED ? Math.floor(m.y * pages + 0.0001) === page : Math.abs(m.y - frac()) < 0.02) r.push(m);
    }
    return r;
  }
  function markState() { var b = $('bmb'); if (pageMarks().length) add(b, 'on'); else rm(b, 'on'); }
  function snippet() {
    var t = '', had = menuOpen();
    closeMenu();
    var x = PAGED ? +S.mh + 4 : 12, y = PAGED ? top + 6 : 12;
    var r = document.caretRangeFromPoint ? document.caretRangeFromPoint(x, y) : null;
    if (r && r.startContainer && inTx(r.startContainer)) {
      var n = r.startContainer;
      if (n.nodeType === 3) t = n.data.substring(r.startOffset);
      var w = document.createTreeWalker(tx, 4, null, false);
      w.currentNode = n;
      while (t.length < 140 && (n = w.nextNode())) t += ' ' + n.data;
    }
    if (had) openMenu();
    return t.replace(/\s+/g, ' ').replace(/^\s+/, '').substring(0, 140);
  }
  function addMark(k, text, y) {
    xhr('/read/_mark?b=' + B + '&c=' + C + '&y=' + y.toFixed(4) + '&k=' + k, 'x=' + encodeURIComponent(text),
      function (st, res) {
        var m = null;
        if (st === 200) { try { m = JSON.parse(res); } catch (e) { m = null; } }
        if (m) { MARKS.push(m); markState(); toast(k === 'b' ? L.bm_added : L.q_saved); }
        else toast(L.save_fail);
      });
  }
  function delMark(id) {
    xhr('/read/_mark?b=' + B + '&del=' + encodeURIComponent(id), '', function (st) {
      if (st < 200 || st >= 300) toast(L.save_fail);
    });
    for (var i = MARKS.length - 1; i >= 0; --i) if (MARKS[i].id === id) MARKS.splice(i, 1);
  }
  function toggleBm() {
    var pm = pageMarks(), i;
    if (pm.length) { for (i = 0; i < pm.length; ++i) delMark(pm[i].id); markState(); toast(L.bm_removed); }
    else addMark('b', snippet(), frac());
  }
  function inTx(n) { while (n) { if (n === tx) return true; n = n.parentNode; } return false; }
  function selText() {
    var s = window.getSelection ? window.getSelection() : null;
    return s && s.rangeCount && !s.isCollapsed ? String(s) : '';
  }
  /* wrap the first occurrence of text (whitespace-insensitive) in <mark> */
  function highlight(text) {
    var want = text.replace(/\s+/g, '');
    if (want.length < 2) return;
    var w = document.createTreeWalker(tx, 4, null, false), nodes = [], map = [], s = '', n, i;
    while ((n = w.nextNode())) {
      nodes.push(n);
      for (i = 0; i < n.data.length; ++i) {
        if (!/\s/.test(n.data.charAt(i))) { s += n.data.charAt(i); map.push([nodes.length - 1, i]); }
      }
    }
    var at = s.indexOf(want);
    if (at < 0) return;
    var segs = {}, order = [], k, p;
    for (k = at; k < at + want.length; ++k) {
      p = map[k];
      if (!segs[p[0]]) { segs[p[0]] = [p[1], p[1]]; order.push(p[0]); }
      segs[p[0]][1] = p[1];
    }
    for (k = order.length - 1; k >= 0; --k) {
      var node = nodes[order[k]], a = segs[order[k]][0], b = segs[order[k]][1] + 1;
      if (a > 0) node = node.splitText(a);
      if (b - a < node.data.length) node.splitText(b - a);
      var mk = document.createElement('mark');
      node.parentNode.insertBefore(mk, node); mk.appendChild(node);
    }
  }
  var lastSel = '', lastSelY = 0, qT = null;
  function selY() {
    if (!PAGED) return frac();
    try {
      var r = window.getSelection().getRangeAt(0).getBoundingClientRect();
      var abs = r.left - (+S.mh - page * step);
      return Math.max(0, Math.min(pages - 1, Math.floor(abs / step))) / pages;
    } catch (e) { return frac(); }
  }
  function saveQuote() {
    var t = lastSel.replace(/^\s+|\s+$/g, '');
    if (!t) return;
    highlight(t); addMark('q', t.substring(0, 3000), lastSelY);
    if (window.getSelection) window.getSelection().removeAllRanges();
    lastSel = ''; $('qbar').style.display = 'none';
  }

  /* ---------- start ---------- */
  window.onload = function () {
    vp = $('vp'); tx = $('tx');
    if ('ontouchstart' in window) vp.style.cursor = 'pointer';
    vp.addEventListener('scroll', function () { if (PAGED && (vp.scrollLeft || vp.scrollTop)) vp.scrollLeft = vp.scrollTop = 0; }, false);   /* iOS: makes divs clickable */
    applyDim();
    ORIG = tx.innerHTML;
    for (var k in NOTES) if (NOTES.hasOwnProperty(k)) { hasNotes = true; break; }
    for (var i = 0; i < MARKS.length; ++i) if (MARKS[i].k === 'q' && MARKS[i].c === C) highlight(MARKS[i].x);

    if (PAGED) {
      layout(D.last ? 'last' : D.y, location.hash ? decodeURIComponent(location.hash.substring(1)) : null);
    } else {

      if (D.y > 0 && !location.hash) window.scrollTo(0, Math.round(D.y * scrollMax()));
      if (S.st === '1') add($('hdr'), 'corner');
      edges(S.st === '1');
      window.onscroll = function () { savePos(); };
    }

    /* touch: swipes turn pages, vertical drag on the left edge dims the screen */
    var sx = 0, sy = 0, mode = null, d0 = 0, moved = false;
    vp.addEventListener('touchstart', function (e) {
      if (e.touches.length > 1) return;
      sx = e.touches[0].clientX; sy = e.touches[0].clientY; moved = false; d0 = +S.dim;
      mode = PAGED && sx < W * 0.1 && !selText() ? 'dim' : null;
    }, false);
    vp.addEventListener('touchmove', function (e) {
      if (!PAGED || selText()) return;
      e.preventDefault();
      var t = e.touches[0];
      if (Math.abs(t.clientX - sx) > 10 || Math.abs(t.clientY - sy) > 10) moved = true;
      if (mode === 'dim' && moved) {
        var v = Math.round((d0 + (t.clientY - sy) / H * 120) / 5) * 5;
        S.dim = Math.max(0, Math.min(80, v)); applyDim(); toast(L.dimming + ' ' + S.dim + '%');
      }
    }, false);
    vp.addEventListener('touchend', function (e) {
      if (!PAGED) return;
      if (mode === 'dim') { mode = null; if (moved) { saveS(); swipedAt = +new Date(); } return; }
      if (selText()) return;
      var dx = e.changedTouches[0].clientX - sx, dy = e.changedTouches[0].clientY - sy;
      if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy)) {
        swipedAt = +new Date();
        hideNote();
        if (menuOpen()) closeMenu(); else if (dx < 0) next(); else prev();
      }
    }, false);
    vp.addEventListener('click', function (e) {
      if (+new Date() - swipedAt < 500 || selText()) return;
      var el = e.target;
      while (el && el !== tx) {
        if (el.tagName && el.tagName.toLowerCase() === 'a' && el.getAttribute('href')) {
          if (has(el, 'fn') && S.fn !== 'link' && NOTES[el.getAttribute('data-n')]) { e.preventDefault(); showNote(el); }
          return;
        }
        el = el.parentNode;
      }
      if (fnOpen()) { hideNote(); return; }
      if (menuOpen()) { closeMenu(); return; }
      if (!PAGED) { openMenu(); return; }
      var x = e.clientX;
      if (x < W * 0.3) { if (S.tz === 'fwd') next(); else prev(); }
      else if (x > W * 0.7) next();
      else openMenu();
    }, false);
    document.addEventListener('keydown', function (e) {
      var k = e.keyCode;
      if (k === 27) { hideNote(); closeMenu(); return; }
      if (!PAGED || menuOpen()) return;
      if (k === 39 || k === 34 || k === 32) { e.preventDefault(); next(); }
      else if (k === 37 || k === 33) { e.preventDefault(); prev(); }
    }, false);
    var rt = null;
    window.addEventListener('resize', function () {
      if (!PAGED) return;
      if (rt) clearTimeout(rt);
      rt = setTimeout(function () { if (window.innerWidth !== W || window.innerHeight !== H) layout(frac()); }, 250);
    }, false);

    /* menu */
    $('bmb').onclick = toggleBm;
    $('bset').onclick = function () { rm(root, 'menu'); add(root, 'sets'); updButtons(); };
    $('sclose').onclick = closeMenu;
    $('bdn').onclick = function () { S.dn = isNight() ? 'day' : 'night'; changed('dn'); };
    $('chp').onclick = function () { if (C > 0) go('/read/' + B + '/' + (C - 1)); else jump(0); };
    $('chn').onclick = function () { if (C + 1 < N) go('/read/' + B + '/' + (C + 1)); };
    var sl = $('sl'), dragging = false;
    function slMove() { slLabel(sl.value / 1000); }
    function slCommit() { jump(sl.value / 1000); }
    sl.addEventListener('touchstart', function () { dragging = true; }, false);
    sl.addEventListener('mousedown', function () { dragging = true; }, false);
    sl.addEventListener('input', slMove, false);
    sl.addEventListener('change', function () { slMove(); if (!dragging) slCommit(); }, false);
    function slEnd() { if (dragging) { dragging = false; setTimeout(slCommit, 0); } }
    sl.addEventListener('touchend', slEnd, false);
    document.addEventListener('mouseup', slEnd, false);

    /* settings sheet: elements with data-k + data-v (value) or data-d (step) */
    $('set').onclick = function (e) {
      var el = e.target;
      while (el && el !== this && !(el.getAttribute && el.getAttribute('data-k'))) el = el.parentNode;
      if (!el || el === this) return;
      var k = el.getAttribute('data-k'), v = el.getAttribute('data-v'), d = el.getAttribute('data-d');
      if (d !== null) {
        var n = NUM[k], x = +S[k] + (+d) * n[2];
        if (k === 'nf' || k === 'nto') x = (x + 24) % 24;
        x = Math.max(n[0], Math.min(n[1], Math.round(x / n[2]) * n[2]));
        S[k] = +x.toFixed(2);
      } else S[k] = v;
      if (k === 'cbg' || k === 'cfg') { if (isNight()) S.nt = 'custom'; else S.dt = 'custom'; }
      changed(k);
    };
    var dimr = $('dimr');
    function dimInput() { S.dim = +dimr.value; applyDim(); $('v-dim').innerHTML = fmt('dim', S.dim); }
    dimr.addEventListener('input', dimInput, false);
    dimr.addEventListener('change', function () { dimInput(); saveS(); }, false);

    /* quotes */
    document.addEventListener('selectionchange', function () {
      var t = selText();
      if (t.replace(/\s+/g, '').length > 1 && inTx(window.getSelection().anchorNode)) {
        clearTimeout(qT); lastSel = t; lastSelY = selY(); $('qbar').style.display = 'block';
      } else if (lastSel) {
        clearTimeout(qT); qT = setTimeout(function () { lastSel = ''; $('qbar').style.display = 'none'; }, 600);
      }
    }, false);
    var qs = $('qsave'), qc = $('qcancel');
    qs.addEventListener('touchstart', function (e) { e.preventDefault(); saveQuote(); }, false);
    qs.addEventListener('click', saveQuote, false);
    function qCancel(e) { if (e) e.preventDefault(); if (window.getSelection) window.getSelection().removeAllRanges(); lastSel = ''; $('qbar').style.display = 'none'; }
    qc.addEventListener('touchstart', qCancel, false);
    qc.addEventListener('click', qCancel, false);

    /* clock, night schedule */
    function tick() {
      var d = new Date(), m = d.getMinutes();
      $('clk').innerHTML = d.getHours() + ':' + (m < 10 ? '0' : '') + m;
      applyTheme();
    }
    tick(); setInterval(tick, 20000);

    /* the battery, next to the clock: from the Android app (window.MediaApp.battery(): {"l": %, "c": charging}),
       else from the browser where it tells (Chrome); iOS Safari does not */
    var bat = $('bat');
    function batShow(l, c) {
      if (l == null || l < 0) { bat.style.display = 'none'; return; }
      bat.style.display = 'inline';
      bat.className = (c ? 'chg' : '') + (l <= 15 && !c ? ' low' : '');
      bat.innerHTML = '<i><b style="width:' + Math.max(4, Math.min(100, l)) + '%"></b></i>' + Math.round(l) + '%';
    }
    function batApp() {
      try { var r = JSON.parse(window.MediaApp.battery()); batShow(r.l, r.c); } catch (e) { batShow(null); }
    }
    if (window.MediaApp && window.MediaApp.battery) { batApp(); setInterval(batApp, 60000); }
    else if (navigator.getBattery) navigator.getBattery().then(function (b) {
      function u() { batShow(b.level * 100, b.charging); }
      u(); b.addEventListener('levelchange', u); b.addEventListener('chargingchange', u);
    });
  };
})();
