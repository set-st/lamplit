/* Registers the Links service worker so Chrome can install the page as an app and use it as a share target. */
(function () {
  if (!('serviceWorker' in navigator)) return;
  window.addEventListener('load', function () {
    var ctl = null;
    try { ctl = navigator.serviceWorker.register('/links/sw.js', { scope: '/links/' }); } catch (e) { return; }
    if (ctl && ctl.catch) ctl.catch(function () {});
  });
})();
