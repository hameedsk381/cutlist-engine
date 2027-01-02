// Runs before the first paint: picks the app stylesheet or the landing page ones.
(function () {
  var qs = location.search || '';
  var hasSession = false;
  try { hasSession = !!localStorage.getItem('cutlist_saas_token'); } catch (e) {}
  var isApp = hasSession || qs.indexOf('reset=') !== -1 || qs.indexOf('join=') !== -1;
  if (isApp) {
    var appCss = document.getElementById('app-css');
    if (appCss) appCss.media = 'all';
    document.querySelectorAll('[data-taste]').forEach(function (el) { el.disabled = true; });
  } else {
    document.documentElement.classList.add('m-enter');
    setTimeout(function () { document.documentElement.classList.add('m-enter-done'); }, 700);
    document.documentElement.classList.add('mo-js');
    setTimeout(function () { document.documentElement.classList.add('mo-safe'); }, 2500);
  }
})();
