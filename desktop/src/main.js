/*
 * Lamplit for desktops (Electron): the sections of the home server in one window, as the Android app does it.
 * - A rail on the left: Movies, Music, Books, Tube (each in its own view that keeps its page while another one is
 *   shown) and the gear of the app's settings. A click on the open tab returns it to its start page.
 * - The server address is the server itself ("http://host:8080/"); the tabs are its "movies/", "music/", "books/",
 *   "tube/" and "links/". It is asked for on the first start and checked (/api/ping, nginx) before it is kept. Only the sections
 *   that run on the server get a tab (each is tried: its icon), and each can be turned off in the settings.
 * - The pages learn they run in the app from window.MediaApp and the user agent ("MediaLibApp/<version> (desktop)").
 * - A book's page (/read/<book>/<chapter>) is read without the rail; full-screen video covers the whole window and the
 *   screen. Links to other sites open in the system browser; a link to another section opens in its tab.
 * - Updates: the server offers the newest build (tools/fetch-desktop-app.sh); an AppImage replaces itself and starts
 *   again, a package (deb, rpm, pacman) is downloaded and the command that installs it is shown.
 */
'use strict';

const crypto = require('crypto');
const { app, BaseWindow, WebContentsView, ipcMain, shell, Menu, net, session, clipboard } = require('electron');
const path = require('path');
const fs = require('fs');
const i18n = require('./i18n');

const BG = '#0f0f0f';
const RAIL = { labels: 76, icons: 56 };
const KEYS = ['movies', 'music', 'books', 'tube', 'links'];
const UI_DIR = path.join(__dirname, 'ui');
const DEBUG = !!process.env.LAMPLIT_DEBUG;
/** A small file of each section: it answers when the section runs (the server's start page does the same). */
const PROBE = { movies: 'movies/favicon.png', music: 'music/favicon.png', books: 'read/_favicon.png', tube: 'tube/favicon.png', links: 'links/favicon.png' };

if (!app.requestSingleInstanceLock()) { app.quit(); process.exit(0); }

// ------------------------------------------------------------------ settings (a JSON file in the app's data folder)
const CFG_FILE = () => path.join(app.getPath('userData'), 'config.json');
let cfg = { url: '', tabs: { movies: true, music: true, books: true, tube: true, links: true }, last: 'movies', labels: true, readFull: false, bounds: null, max: false };
function loadCfg() {
  try { cfg = Object.assign(cfg, JSON.parse(fs.readFileSync(CFG_FILE(), 'utf8'))); } catch (e) { /* first start */ }
  if (process.env.LAMPLIT_URL && !cfg.url) cfg.url = process.env.LAMPLIT_URL;
  cfg.url = serverOf(cfg.url);
}
/** The server's address from what was typed or kept: a section's address works too (".../movies/" -> "..."/). */
function serverOf(u) {
  u = (u || '').trim();
  if (!u) return '';
  u = u.replace(/[?#].*$/, '').replace(/\/+$/, '');
  u = u.replace(/\/(movies|music|books|tube|links|read|start)$/, '');
  return u + '/';
}
let saveTimer = null;
function saveCfg() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    try { fs.mkdirSync(path.dirname(CFG_FILE()), { recursive: true }); fs.writeFileSync(CFG_FILE(), JSON.stringify(cfg, null, 1)); } catch (e) { console.error(e); }
  }, 300);
}
const root = () => cfg.url;
const homeOf = key => cfg.url + key + '/';

/** Which sections run on the server (false: it does not answer); a tab is shown when it is on and running. */
const avail = {};
const shown = k => !!cfg.tabs[k] && avail[k] !== false;
const firstShown = () => KEYS.find(shown) || KEYS.find(k => cfg.tabs[k]) || 'movies';
async function probeAll() {
  if (!cfg.url) return;
  const u = cfg.url;
  await Promise.all(KEYS.map(async k => {
    let ok = false;
    try { ok = (await timed(u + PROBE[k], 5000)).status === 200; } catch (e) { /* down */ }
    if (u === cfg.url) avail[k] = ok;
  }));
}
async function timed(url, ms) {
  const ctl = new AbortController();
  const tm = setTimeout(() => ctl.abort(), ms);
  try { return await net.fetch(url, { signal: ctl.signal, cache: 'no-store' }); } finally { clearTimeout(tm); }
}

// ------------------------------------------------------------------ the window
let win = null, rail = null, panel = null, panelKind = '';
const tabs = {};          // key -> {view, done, error, reading}
let cur = 'movies';
let full = false;         // full-screen video of a page
let wasFull = false;      // the window was in full screen before the video asked for it
let readFull = false;     // the window went full screen because a book is read (Settings: "Read books in full screen")
let readOut = false;      // ... and the reader left it (F11, Esc, "Exit"): not again until the book is closed
let musicPlaying = false;
let watchdog = null;

function railWidth() { return full || (tabs[cur] && tabs[cur].reading && !panelKind) ? 0 : (cfg.labels ? RAIL.labels : RAIL.icons); }

function layout() {
  if (!win) return;
  const [w, h] = win.getContentSize();
  const rw = railWidth();
  rail.setVisible(rw > 0);
  rail.setBounds({ x: 0, y: 0, width: rw, height: h });
  for (const k of KEYS) {
    const t = tabs[k];
    if (!t) continue;
    t.view.setVisible(k === cur);
    t.view.setBounds({ x: rw, y: 0, width: Math.max(1, w - rw), height: h });
  }
  if (panel) panel.setBounds({ x: rw, y: 0, width: Math.max(1, w - rw), height: h });
  syncRead();
}

/** A book's page in full screen when Settings ask for it; out of it when the book, the tab or the settings take over. */
function syncRead() {
  const want = cfg.readFull && !readOut && !!(tabs[cur] && tabs[cur].reading) && !panelKind && !full;
  if (want && !readFull && !win.isFullScreen()) { readFull = true; win.setFullScreen(true); }
  else if (!want && readFull && !full) { readFull = false; if (win.isFullScreen()) win.setFullScreen(false); }
}
function exitFullScreen() {
  if (full) { const t = tabs[cur]; if (t) t.view.webContents.executeJavaScript('document.fullscreenElement&&document.exitFullscreen()'); return; }
  if (win.isFullScreen()) win.setFullScreen(false);
}

/** In the window's full screen (not a video's): "Full screen: F11 or Esc to leave" with an Exit button over the page
 *  for a few seconds; a touch at the top edge of the screen shows it again (a tablet without its keyboard). */
function fsArm(show) {
  const t = tabs[cur];
  if (!t || panelKind) return;
  const s = JSON.stringify([i18n.t('fs_hint'), i18n.t('fs_exit')]);
  t.view.webContents.executeJavaScript(`(function(w){
    if(!window.__lamplitFs){
      window.__lamplitFs=function(){var o=document.getElementById('lamplit-fs');if(o)o.remove();
        var d=document.createElement('div');d.id='lamplit-fs';
        d.style.cssText='position:fixed;top:14px;left:50%;transform:translateX(-50%);z-index:2147483647;background:rgba(20,20,20,.88);color:#fff;font:15px/1.3 sans-serif;padding:8px 8px 8px 16px;border-radius:24px;display:flex;align-items:center;gap:12px;box-shadow:0 4px 18px rgba(0,0,0,.4);transition:opacity .4s;white-space:nowrap';
        var sp=document.createElement('span');sp.textContent=w[0];var b=document.createElement('button');b.textContent=w[1];
        b.style.cssText='background:#00897b;color:#fff;border:0;border-radius:18px;padding:9px 18px;font:inherit;cursor:pointer';
        b.onclick=function(e){e.stopPropagation();window.MediaApp&&window.MediaApp.exitFullScreen&&window.MediaApp.exitFullScreen();d.remove()};
        ['pointerdown','click'].forEach(function(n){d.addEventListener(n,function(e){e.stopPropagation()})});
        d.appendChild(sp);d.appendChild(b);document.body.appendChild(d);
        clearTimeout(window.__lamplitFsT);
        window.__lamplitFsT=setTimeout(function(){d.style.opacity='0';setTimeout(function(){d.remove()},500)},6000)};
      var edge=false;
      var down=function(e){var y=e.touches?e.touches[0].clientY:e.clientY;if(e.type==='pointerdown'||e.touches)edge=window.__lamplitFsOn&&y<36;
        if(edge){e.stopPropagation();e.preventDefault();if(e.type==='pointerdown')window.__lamplitFs()}};
      window.addEventListener('touchstart',down,{capture:true,passive:false});window.addEventListener('pointerdown',down,true);window.addEventListener('mousedown',down,true);
      ['pointerup','click','touchend','mouseup'].forEach(function(n){window.addEventListener(n,function(e){if(edge){e.stopPropagation();e.preventDefault()}},true)});
    }
    window.__lamplitFsOn=true;
    if(${show ? 1 : 0})window.__lamplitFs()})(${s})`).catch(() => {});
}
function fsHintOff() {
  for (const k of KEYS) if (tabs[k]) tabs[k].view.webContents.executeJavaScript("window.__lamplitFsOn=false;var o=document.getElementById('lamplit-fs');o&&o.remove()").catch(() => {});
}

function railState() {
  if (!rail) return;
  rail.webContents.send('state', {
    tabs: KEYS.filter(shown).map(k => ({ key: k, label: i18n.t(k) })),
    cur: panelKind === 'settings' ? 'settings' : cur, labels: cfg.labels, playing: musicPlaying && cfg.tabs.music,
    settings: i18n.t('settings'),
  });
}

function uiView(file) {
  const v = new WebContentsView({ webPreferences: { preload: path.join(__dirname, 'ui-preload.js'), contextIsolation: true, sandbox: true } });
  v.setBackgroundColor(BG);
  v.webContents.loadFile(path.join(UI_DIR, file));
  keys(v.webContents);
  return v;
}

function createWindow() {
  const b = cfg.bounds || { width: 1280, height: 820 };
  win = new BaseWindow(Object.assign({ minWidth: 480, minHeight: 360, backgroundColor: BG, title: 'Lamplit',
    icon: path.join(__dirname, 'icon.png'), autoHideMenuBar: true }, b));
  if (cfg.max) win.maximize();
  rail = uiView('rail.html');
  win.contentView.addChildView(rail);
  rail.webContents.on('did-finish-load', railState);
  win.on('resize', layout);
  const keep = () => {
    if (!win.isFullScreen() && !win.isMaximized() && !win.isMinimized()) cfg.bounds = win.getBounds();
    cfg.max = win.isMaximized();
    saveCfg();
  };
  win.on('resize', keep); win.on('move', keep);
  win.on('enter-full-screen', () => { if (DEBUG) console.log('full screen on'); layout(); if (!full) fsArm(true); });
  win.on('leave-full-screen', () => {
    if (DEBUG) console.log('full screen off');
    if (readFull) { readFull = false; readOut = true; }     // the reader left it: the book stays in a window
    fsHintOff();
    if (full) leaveFull();
    layout();
  });
  win.on('closed', () => { win = null; app.quit(); });
  layout();
  start();
}

/** (Re)open the pages: the first start asks for the address; a new address starts every tab again. */
async function start() {
  for (const k of KEYS) drop(k);
  if (!cfg.url) { openSettings(); return; }
  await probeAll();
  railState();
  select(shown(cfg.last) ? cfg.last : firstShown());
}

// ------------------------------------------------------------------ tabs
function select(key, url) {
  if (!cfg.url) { openSettings(); return; }
  if (full) leaveFull();
  if (panel) { win.contentView.removeChildView(panel); panel.webContents.close(); panel = null; panelKind = ''; }
  let t = tabs[key];
  const first = !t;
  if (first) t = tabs[key] = makeTab(key);
  if (cur !== key) readOut = false;
  cur = key;
  cfg.last = key; saveCfg();
  if (url) load(key, url);
  else if (first) load(key, homeOf(key));
  if (t.error) showError(t.error.url, t.error.what); else closePanel();
  layout();
  railState();
  t.view.webContents.focus();
}

// thin dark scroll bars, as on a phone (Chromium on Linux draws wide light ones, on the rows of cards too)
const SCROLLBARS = '::-webkit-scrollbar{width:8px;height:6px;background:transparent}' +
  '::-webkit-scrollbar-thumb{background:rgba(255,255,255,.18);border-radius:4px}' +
  '::-webkit-scrollbar-thumb:hover{background:rgba(255,255,255,.32)}' +
  '::-webkit-scrollbar-button,::-webkit-scrollbar-corner{display:none;background:transparent}';

function makeTab(key) {
  const view = new WebContentsView({ webPreferences: {
    preload: path.join(__dirname, 'page-preload.js'), contextIsolation: true, sandbox: true, nodeIntegration: false,
    spellcheck: false, autoplayPolicy: 'no-user-gesture-required' } });
  view.setBackgroundColor(BG);
  const t = { key, view, done: false, error: null, reading: false };
  win.contentView.addChildView(view, 0);          // under the rail and the panel
  const wc = view.webContents;
  keys(wc);
  wc.setWindowOpenHandler(({ url }) => { route(t, url, true); return { action: 'deny' }; });
  wc.on('will-navigate', (e, url) => { if (route(t, url, false)) e.preventDefault(); });
  // a redirect off the server: as a link (http(s) to the browser, mailto/magnet to their apps, anything else nowhere)
  wc.on('will-redirect', (e, url) => { if (!sameServer(url)) { e.preventDefault(); route(t, url, false); } });
  const visited = url => {
    const r = key === 'books' && /\/read\/[0-9a-f]{12}\/\d+$/.test(new URL(url).pathname);
    if (r !== t.reading) { t.reading = r; if (!r) readOut = false; layout(); }
  };
  wc.on('did-navigate', (e, url, code, status) => {
    visited(url);
    if (code >= 400) fail(t, url, 'HTTP ' + code + ' ' + (status || ''));
  });
  wc.on('did-navigate-in-page', (e, url, main) => { if (main) visited(url); });
  wc.on('did-fail-load', (e, code, what, url, main) => {
    if (!main || code === -3) return;              // -3: aborted (a new page was asked for)
    fail(t, url, code <= -200 && code > -300 ? i18n.t('ssl_error') : what + ' (' + code + ')');
  });
  wc.on('did-finish-load', () => {
    if (!t.error) { t.done = true; if (t.key === cur) clearTimeout(watchdog); }
    if (t.key === cur && win.isFullScreen() && !full) fsArm(false);    // the next chapter: the top edge works again
  });
  wc.on('enter-html-full-screen', enterFull);
  wc.on('leave-html-full-screen', leaveFull);
  wc.on('dom-ready', () => wc.insertCSS(SCROLLBARS).catch(() => {}));
  wc.on('context-menu', (e, p) => contextMenu(wc, p));
  wc.on('render-process-gone', () => fail(t, wc.getURL() || homeOf(key), 'crashed'));
  return t;
}

function load(key, url) {
  const t = tabs[key];
  t.done = false; t.error = null;
  if (key === cur) {
    closePanel();
    clearTimeout(watchdog);
    watchdog = setTimeout(() => { if (!t.done && !t.error) fail(t, url, i18n.t('timeout')); }, 30000);
  }
  t.view.webContents.loadURL(url);
}

function drop(key) {
  const t = tabs[key];
  if (!t) return;
  if (key === 'music' && musicPlaying) { musicPlaying = false; railState(); }
  win.contentView.removeChildView(t.view);
  t.view.webContents.close();
  delete tabs[key];
}

function sameServer(url) {
  try {
    const a = new URL(url), b = new URL(cfg.url);
    return a.protocol === b.protocol && a.host === b.host;
  } catch (e) { return false; }
}

/** The tab a page of our server belongs to (null: none, e.g. the wall panel at "/"). */
function ownerOf(url) {
  const p = new URL(url).pathname, rp = new URL(root()).pathname;
  if (!p.startsWith(rp)) return null;
  const rest = p.slice(rp.length);
  if (rest.startsWith('movies')) return 'movies';
  if (rest.startsWith('music')) return 'music';
  if (rest.startsWith('books') || rest.startsWith('read/')) return 'books';
  if (rest.startsWith('tube')) return 'tube';
  if (rest.startsWith('links')) return 'links';
  return null;
}

/** A link: true when it was handled here (another tab, the system browser), false to let the page open it. */
function route(t, url, newWindow) {
  let u;
  try { u = new URL(url); } catch (e) { return true; }
  if (u.protocol === 'http:' || u.protocol === 'https:') {
    if (sameServer(url)) {
      const to = ownerOf(url);
      if (to && to !== t.key && shown(to)) { select(to, url); return true; }
      if (newWindow) { load(t.key, url); return true; }
      return false;
    }
    shell.openExternal(url);
    return true;
  }
  if (u.protocol === 'mailto:' || u.protocol === 'magnet:') shell.openExternal(url);
  return true;                                       // intent:// (Android players) and the like: nothing here
}

function fail(t, url, what) {
  t.error = { url, what };
  if (t.key === cur) { clearTimeout(watchdog); showError(url, what); }
}

// ------------------------------------------------------------------ full screen
function enterFull() {
  if (full) return;
  full = true;
  wasFull = win.isFullScreen();
  if (!wasFull) win.setFullScreen(true);
  layout();
}
function leaveFull() {
  if (!full) return;
  full = false;
  if (!wasFull && win.isFullScreen()) win.setFullScreen(false);
  layout();
}

// ------------------------------------------------------------------ the panel over the pages: settings, "cannot open"
function showPanel(kind, file) {
  if (!panel || panelKind !== kind) {
    closePanel();
    panel = uiView(file);
    panelKind = kind;
    win.contentView.addChildView(panel);
  }
  layout();
  railState();
  return panel;
}
function closePanel() {
  if (!panel) return;
  const was = panelKind;
  win.contentView.removeChildView(panel);
  panel.webContents.close();
  panel = null; panelKind = '';
  layout(); railState();
  if (was !== 'settings' || !cfg.url) return;
  // back from the settings: the open tab (made again after a new address or after it was turned off), or its error
  if (!tabs[cur] || !shown(cur)) { select(shown(cur) ? cur : firstShown()); return; }
  if (tabs[cur].error) showError(tabs[cur].error.url, tabs[cur].error.what);
  else tabs[cur].view.webContents.focus();
}
function openSettings() {
  if (panelKind === 'settings') return;
  showPanel('settings', 'settings.html').webContents.focus();
}
let errorInfo = null;
function showError(url, what) {
  errorInfo = { url, what };
  const p = showPanel('error', 'error.html');
  if (!p.webContents.isLoading()) p.webContents.send('error', errorInfo);
}

// ------------------------------------------------------------------ keys and the context menu
function keys(wc) {
  wc.on('before-input-event', (e, i) => {
    if (i.type !== 'keyDown') return;
    const ctrl = i.control || i.meta, k = i.key;
    let done = true;
    if (k === 'F11') win.setFullScreen(!win.isFullScreen());
    else if (ctrl && !i.shift && k >= '1' && k <= '9') { const on = KEYS.filter(shown); if (on[k - 1]) select(on[k - 1]); }
    else if (ctrl && k === ',') openSettings();
    else if (k === 'Escape' && panelKind === 'settings' && cfg.url) closePanel();
    else if (k === 'Escape' && full) { const t = tabs[cur]; if (t) t.view.webContents.executeJavaScript('document.exitFullscreen&&document.fullscreenElement&&document.exitFullscreen()'); done = false; }
    else if (k === 'Escape' && win.isFullScreen()) { win.setFullScreen(false); done = false; }
    else if (!tabs[cur] || panel) done = false;
    else if ((i.alt && k === 'ArrowLeft') || k === 'BrowserBack') tabs[cur].view.webContents.navigationHistory.goBack();
    else if ((i.alt && k === 'ArrowRight') || k === 'BrowserForward') tabs[cur].view.webContents.navigationHistory.goForward();
    else if (k === 'F5' || (ctrl && k.toLowerCase() === 'r')) load(cur, tabs[cur].error ? tabs[cur].error.url : tabs[cur].view.webContents.getURL() || homeOf(cur));
    else if (ctrl && (k === '=' || k === '+')) zoom(0.5);
    else if (ctrl && k === '-') zoom(-0.5);
    else if (ctrl && k === '0') tabs[cur].view.webContents.setZoomLevel(0);
    else if (ctrl && i.shift && k.toLowerCase() === 'i') tabs[cur].view.webContents.toggleDevTools();
    else done = false;
    if (done) e.preventDefault();
  });
}
function zoom(d) {
  const wc = tabs[cur].view.webContents;
  wc.setZoomLevel(Math.max(-3, Math.min(4, wc.getZoomLevel() + d)));
}

function contextMenu(wc, p) {
  const T = i18n.t, m = [];
  if (p.linkURL) {
    m.push({ label: T('copy_link'), click: () => clipboard.writeText(p.linkURL) });
    if (/^https?:/.test(p.linkURL)) m.push({ label: T('open_browser'), click: () => shell.openExternal(p.linkURL) });
    m.push({ type: 'separator' });
  }
  if (p.isEditable) {
    m.push({ label: T('cut'), role: 'cut', enabled: p.editFlags.canCut }, { label: T('copy'), role: 'copy', enabled: p.editFlags.canCopy },
      { label: T('paste'), role: 'paste', enabled: p.editFlags.canPaste }, { label: T('select_all'), role: 'selectAll' });
  } else if (p.selectionText) {
    m.push({ label: T('copy'), role: 'copy' });
  }
  if (!p.isEditable) {
    if (m.length) m.push({ type: 'separator' });
    const h = wc.navigationHistory;
    m.push({ label: T('back'), enabled: h.canGoBack(), click: () => h.goBack() },
      { label: T('forward'), enabled: h.canGoForward(), click: () => h.goForward() },
      { label: T('reload'), click: () => wc.reload() });
  }
  Menu.buildFromTemplate(m).popup();
}

// ------------------------------------------------------------------ what the pages ask (window.MediaApp)
const fromTab = e => KEYS.find(k => tabs[k] && tabs[k].view.webContents === e.sender);
ipcMain.on('page:openSettings', () => openSettings());
ipcMain.on('page:playing', (e, on) => { if (fromTab(e) === 'music') { musicPlaying = !!on; railState(); } });
ipcMain.on('page:exitFullScreen', e => { if (fromTab(e) === cur) exitFullScreen(); });
ipcMain.on('page:version', e => { e.returnValue = app.getVersion(); });
ipcMain.on('page:battery', e => { e.returnValue = battery(); });

/** The laptop's battery for the reading page: {"l": percent, "c": charging}; {} on a computer without one. */
function battery() {
  try {
    const base = '/sys/class/power_supply';
    for (const d of fs.readdirSync(base)) {
      const rd = f => { try { return fs.readFileSync(path.join(base, d, f), 'utf8').trim(); } catch (e) { return ''; } };
      if (rd('type') !== 'Battery' || rd('scope') === 'Device') continue;   // not a mouse's or a headset's battery
      const l = parseInt(rd('capacity'), 10);
      if (isNaN(l)) continue;
      const st = rd('status');
      return JSON.stringify({ l, c: st === 'Charging' || st === 'Full' });
    }
  } catch (e) { /* no such folder */ }
  return '{}';
}

// ------------------------------------------------------------------ the rail and the panels
ipcMain.on('ui:tab', (e, key) => {
  if (key === cur && tabs[key] && !panelKind) load(key, homeOf(key));    // the open tab again: its start page
  else select(key);
});
ipcMain.on('ui:settings', () => (panelKind === 'settings' && cfg.url ? closePanel() : openSettings()));
ipcMain.on('ui:close', () => { if (cfg.url) closePanel(); });
ipcMain.handle('ui:texts', () => i18n.all());
ipcMain.handle('ui:error', () => errorInfo);
ipcMain.on('ui:retry', () => {
  const t = tabs[cur];
  if (!t) { start(); return; }
  load(cur, t.error ? t.error.url : homeOf(cur));
});
ipcMain.handle('ui:config', async () => {
  await probeAll();
  railState();
  return { url: cfg.url, tabs: cfg.tabs, avail, labels: cfg.labels, readFull: cfg.readFull, version: app.getVersion(), first: !cfg.url };
});
ipcMain.handle('ui:setTabs', (e, on) => {
  if (!KEYS.some(k => on[k])) return cfg.tabs;
  for (const k of KEYS) { cfg.tabs[k] = !!on[k]; if (!on[k]) drop(k); }
  saveCfg(); railState();
  return cfg.tabs;
});
ipcMain.handle('ui:setLabels', (e, on) => { cfg.labels = !!on; saveCfg(); layout(); railState(); });
ipcMain.handle('ui:setReadFull', (e, on) => { cfg.readFull = !!on; saveCfg(); });

/** Check an address and keep it: the server (a section's address is cut to it), over http when https was typed. */
ipcMain.handle('ui:setUrl', async (e, typed, force) => {
  const raw = (typed || '').trim();
  if (!/^https?:\/\/.{3,}/.test(raw)) return { error: i18n.t('bad_url') };
  const u = serverOf(raw);
  let ok = force ? u : null, why = null;
  if (!ok) {
    const c = [u];
    if (u.startsWith('https://')) c.push('http://' + u.slice(8));
    for (const x of c) {
      const r = await probe(x);
      if (r === null) { ok = x; break; }
      if (!why) why = r;
    }
  }
  if (!ok) return { error: why, force: true };
  const changed = ok !== cfg.url, first = !cfg.url;
  cfg.url = ok; saveCfg();
  if (changed) for (const k of KEYS) { drop(k); delete avail[k]; }   // every tab starts again (when Settings close)
  await probeAll();
  railState();
  if (first) { cur = firstShown(); closePanel(); }
  return { url: ok, msg: ok !== raw.replace(/\/*$/, '/') ? i18n.t('saved_as', ok) : i18n.t('saved'), first, avail };
});

/** The server's /api/ping (nginx: {"app": "lamplit", "android": …, "desktop": …}). */
async function ping(u) {
  const r = await timed(u + 'api/ping', 6000);
  return { code: r.status, body: r.status === 200 ? await r.text() : '' };
}
async function probe(u) {
  try {
    const r = await ping(u);
    if (r.code === 200 && r.body.includes('"lamplit"')) return null;
    // a server set up before /api/ping: its Movies answer
    const m = await timed(u + 'movies/api/ping', 6000).then(x => x.status === 200 ? x.text() : '').catch(() => '');
    return m.includes('media-library') ? null : i18n.t('check_notours', 'HTTP ' + r.code);
  } catch (e) {
    const m = String(e && e.message || e);
    return /SSL|CERT|TLS/i.test(m) ? i18n.t('check_ssl') : i18n.t('check_down', m.replace(/^net::/, ''));
  }
}

// ------------------------------------------------------------------ updates
/** How this copy was installed: the AppImage replaces itself, the packages are installed by the system. */
function kind() {
  if (process.platform === 'win32') return 'exe';             // the NSIS installer: it replaces the app and starts it
  if (process.platform === 'darwin') return 'dmg';            // the disk image: Lamplit is dragged into Applications
  if (process.platform !== 'linux') return '';
  if (process.env.APPIMAGE) return 'AppImage';
  const has = f => fs.existsSync(f);
  if (has('/usr/bin/pacman')) return 'pacman';
  if (has('/usr/bin/dpkg')) return 'deb';
  if (has('/usr/bin/rpm')) return 'rpm';
  return 'AppImage';
}
const INSTALL = { pacman: 'sudo pacman -U "%s"', deb: 'sudo apt install "%s"', rpm: 'sudo dnf install "%s"' };

ipcMain.handle('ui:versions', async () => {
  const out = { mine: app.getVersion(), kind: kind(), server: '' };
  if (!cfg.url) return out;
  try {
    const d = JSON.parse((await ping(cfg.url)).body || '{}').desktop || {};
    const f = d.files && d.files[out.kind];
    if (d.ver && f && f.file) { out.server = d.ver; out.file = f.file; }
  } catch (e) { /* the server is down or older */ }
  return out;
});

/** The server's entry for [file] in its /api/ping ({"file", "size", "sha256"}); null when it does not offer it. */
async function offered(file) {
  const d = JSON.parse((await ping(cfg.url)).body || '{}').desktop || {};
  return Object.values(d.files || {}).find(f => f && f.file === file) || null;
}

let updating = false;
ipcMain.handle('ui:update', async (e, file) => {
  if (updating || !cfg.url || !/^desktop\/[\w.+-]+$/.test(file || '') || file.includes('..')) return { error: 'busy' };
  updating = true;
  const k = kind(), sender = e.sender;
  const dest = k === 'AppImage' ? process.env.APPIMAGE
    : path.join(app.getPath(k === 'exe' ? 'temp' : 'downloads'), path.basename(file));
  const tmp = dest + '.part';
  try {
    if (k === 'AppImage' && !dest) throw new Error('APPIMAGE is not set');
    // the size and the sha256 the server lists for the file (tools/apps-index.py); an older server lists no sha256
    const want = await offered(file);
    if (!want) throw new Error('the server does not offer ' + file);
    const sha = typeof want.sha256 === 'string' && /^[0-9a-f]{64}$/i.test(want.sha256) ? want.sha256.toLowerCase() : '';
    if (!sha) console.warn('update: the server lists no sha256 for ' + file + ', only its size is checked');
    const r = await net.fetch(cfg.url + 'apps/' + file, { cache: 'no-store', redirect: 'error' });
    if (r.status !== 200) throw new Error('HTTP ' + r.status);
    const len = Number.isSafeInteger(want.size) && want.size > 0 ? want.size : (+r.headers.get('content-length') || 0);
    // the AppImage replaces the running app: never with a file whose end cannot be checked
    if (k === 'AppImage' && !sha && !len) throw new Error('the size of the download is unknown');
    const hash = crypto.createHash('sha256');
    const fd = fs.openSync(tmp, 'w', 0o755);
    let got = 0, shown = 0;
    try {
      const rd = r.body.getReader();
      for (;;) {
        const { done, value } = await rd.read();
        if (done) break;
        fs.writeSync(fd, value);
        hash.update(value);
        got += value.length;
        if (len && got - shown > len / 50) { shown = got; if (!sender.isDestroyed()) sender.send('progress', Math.round(got * 100 / len) + '%'); }
      }
      fs.fsyncSync(fd);
    } finally { fs.closeSync(fd); }
    if (!got || (len && got !== len)) throw new Error('incomplete download');
    if (sha && hash.digest('hex') !== sha) throw new Error('the download is damaged (sha256 mismatch)');
    fs.renameSync(tmp, dest);
    if (k === 'AppImage') {
      fs.chmodSync(dest, 0o755);
      setTimeout(() => { app.relaunch({ execPath: dest, args: process.argv.slice(1) }); app.exit(0); }, 800);
      return { restart: true };
    }
    if (k === 'exe') {      // the installer closes this copy, installs the new one over it and starts it
      require('child_process').spawn(dest, [], { detached: true, stdio: 'ignore' }).unref();
      setTimeout(() => app.quit(), 800);
      return { restart: true };
    }
    if (k === 'dmg') { shell.openPath(dest); return { file: dest, cmd: '', msg: i18n.t('dmg_ready') }; }
    const cmd = k === 'rpm' && fs.existsSync('/usr/bin/zypper') && !fs.existsSync('/usr/bin/dnf') ? 'sudo zypper install "%s"' : INSTALL[k] || '%s';
    return { file: dest, cmd: cmd.replace('%s', dest) };
  } catch (err) {
    try { fs.unlinkSync(tmp); } catch (x) { /* nothing was written */ }
    return { error: String(err && err.message || err) };
  } finally { updating = false; }
});
ipcMain.on('ui:showFile', (e, f) => shell.showItemInFolder(f));
ipcMain.on('ui:copy', (e, s) => clipboard.writeText(String(s)));

// ------------------------------------------------------------------ start
app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
app.on('window-all-closed', () => app.quit());

app.whenReady().then(() => {
  i18n.setLocale(app.getLocale());
  loadCfg();
  // macOS: its menu bar carries Copy/Paste/Quit (Cmd+C, Cmd+V, Cmd+Q); elsewhere there is no menu
  Menu.setApplicationMenu(process.platform === 'darwin'
    ? Menu.buildFromTemplate([{ role: 'appMenu' }, { role: 'editMenu' }, { role: 'windowMenu' }]) : null);
  // the pages learn they run in the app (like "MediaLibApp/1.0.19 (phone)" of the Android app); no "Electron/…"
  const ua = session.defaultSession.getUserAgent().replace(/\s(Electron|lamplit|Lamplit)\/\S+/g, '');
  session.defaultSession.setUserAgent(ua + ' MediaLibApp/' + app.getVersion() + ' (desktop)');
  session.defaultSession.setSpellCheckerEnabled(false);       // it would download dictionaries from Google
  // "Open in a player" (.m3u): straight to the system's player; other files: the usual "Save as" dialog
  session.defaultSession.on('will-download', (e, item) => {
    if (/\.m3u8?$/i.test(item.getFilename())) {
      const f = path.join(app.getPath('temp'), 'lamplit-' + Date.now() + '-' + item.getFilename());
      item.setSavePath(f);
      item.once('done', (ev, state) => { if (state === 'completed') shell.openPath(f); });
    }
  });
  if (DEBUG) console.log('config', CFG_FILE());
  createWindow();
});
