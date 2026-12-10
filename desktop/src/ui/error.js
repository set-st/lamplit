'use strict';
const $ = id => document.getElementById(id);
let T = {};
function show(e) {
  if (!e) return;
  $('h').textContent = (T.load_error || '%s').replace('%s', e.url);
  $('what').textContent = e.what;
}
UI.invoke('ui:texts').then(t => {
  T = t;
  $('retry').textContent = t.retry;
  $('set').textContent = t.settings;
  return UI.invoke('ui:error');
}).then(show);
UI.on('error', show);
$('retry').onclick = () => UI.send('ui:retry');
$('set').onclick = () => UI.send('ui:settings');
$('retry').focus();
