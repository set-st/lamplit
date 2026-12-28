'use strict';
const $ = id => document.getElementById(id);
let T = {}, force = false, cfg = null;

function msg(text, cls) { $('msg').textContent = text; $('msg').className = 'help ' + (cls || ''); }

function tabs() {
  const box = $('tabs');
  box.textContent = '';
  for (const k of ['movies', 'music', 'books', 'tube', 'links']) {
    const l = document.createElement('label'), s = document.createElement('span'), c = document.createElement('input'), i = document.createElement('i');
    l.className = 'sw'; s.textContent = T[k]; c.type = 'checkbox'; c.checked = !!cfg.tabs[k];
    if (cfg.avail && cfg.avail[k] === false) {        // the section does not run on the server: no tab for it
      const n = document.createElement('small'); n.className = 'muted'; n.textContent = ' · ' + T.not_running; s.appendChild(n);
    }
    c.onchange = () => {
      const on = {};
      for (const x of box.querySelectorAll('input')) on[x.dataset.k] = x.checked;
      UI.invoke('ui:setTabs', on).then(r => { cfg.tabs = r; for (const x of box.querySelectorAll('input')) x.checked = !!r[x.dataset.k]; });
    };
    c.dataset.k = k;
    l.append(s, c, i);
    box.appendChild(l);
  }
}

function versions() {
  UI.invoke('ui:versions').then(v => {
    let s = T.ver_installed.replace('%s', v.mine);
    s += '\n' + (v.server ? T.ver_server.replace('%s', v.server) : T.ver_none);
    $('ver').textContent = s;
    const b = $('upd');
    if (!v.server) { b.style.display = 'none'; return; }
    b.style.display = '';
    b.textContent = newer(v.server, v.mine) ? T.update_to.replace('%s', v.server) : T.reinstall;
    b.onclick = () => update(v.file, b);
  });
}
function newer(a, b) {
  const x = a.split('.').map(Number), y = b.split('.').map(Number);
  for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0);
  return false;
}
function update(file, b) {
  const label = b.textContent;
  b.disabled = true;
  b.textContent = T.downloading.replace('%s', '');
  UI.invoke('ui:update', file).then(r => {
    if (r.restart) { b.textContent = T.restart; return; }
    b.disabled = false; b.textContent = label;
    if (r.error) { $('ver').textContent += '\n' + T.failed.replace('%s', r.error); return; }
    $('pkg').style.display = '';
    $('cmd').textContent = r.msg || T.pkg_ready.replace('%s', r.file).replace('%s', r.cmd);
    $('copy').style.display = r.cmd ? '' : 'none';
    $('copy').onclick = () => UI.send('ui:copy', r.cmd);
    $('folder').onclick = () => UI.send('ui:showFile', r.file);
  });
}
UI.on('progress', p => { const b = $('upd'); if (b.disabled) b.textContent = T.downloading.replace('%s', p); });

$('f').onsubmit = e => {
  e.preventDefault();
  $('save').disabled = true;
  msg(T.checking);
  UI.invoke('ui:setUrl', $('url').value, force).then(r => {
    $('save').disabled = false;
    if (r.error) {
      msg(r.error, 'err');
      if (r.force) { force = true; $('save').textContent = T.save_anyway; }
      return;
    }
    $('url').value = r.url;
    msg(r.msg, 'ok');
    cfg.url = r.url;
    if (r.avail) { cfg.avail = r.avail; tabs(); }
    $('close').style.display = '';
    versions();
  });
};
$('url').oninput = () => { if (force) { force = false; $('save').textContent = T.save; } msg(T.server_help); };
$('close').onclick = () => UI.send('ui:close');
$('labels').onchange = () => UI.invoke('ui:setLabels', $('labels').checked);
$('readfull').onchange = () => UI.invoke('ui:setReadFull', $('readfull').checked);

Promise.all([UI.invoke('ui:texts'), UI.invoke('ui:config')]).then(([t, c]) => {
  T = t; cfg = c;
  $('title').textContent = t.settings;
  $('close').title = t.close;
  $('h_server').textContent = t.server;
  $('save').textContent = t.save;
  $('h_tabs').textContent = t.tabs;
  $('l_labels').textContent = t.labels;
  $('h_app').textContent = t.app;
  $('copy').textContent = t.copy;
  $('folder').textContent = t.open_folder;
  $('keys').textContent = t.keys;
  $('url').value = c.url || 'http://';
  $('labels').checked = c.labels;
  $('l_readfull').textContent = t.read_full;
  $('readfull_help').textContent = t.read_full_help;
  $('readfull').checked = !!c.readFull;
  if (c.first) $('close').style.display = 'none';
  msg(t.server_help);
  tabs();
  versions();
  $('url').focus();
  if (!c.first) $('url').blur();
});
