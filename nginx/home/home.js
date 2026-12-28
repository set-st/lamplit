/* The start page (index.html): the sections of the server and the Lamplit apps. ES5 (old iPads). */
(function () {
  var L = (navigator.language || 'en').toLowerCase(), I = /^uk/.test(L) ? 0 : /^(ru|be)/.test(L) ? 2 : 1;
  var T = {
    title: ['Домашній сервер', 'Home server', 'Домашний сервер'],
    sub: ['Фільми, музика, книги, відео й посилання з одного сервера — у браузері або в додатку Lamplit.',
      'Movies, music, books, videos and links from one server — in the browser or in the Lamplit app.',
      'Фильмы, музыка, книги, видео и ссылки с одного сервера — в браузере или в приложении Lamplit.'],
    movies: ['Фільми', 'Movies', 'Фильмы'],
    movies_d: ['Фільми й серіали з вашої бібліотеки', 'Movies and series of your library', 'Фильмы и сериалы вашей библиотеки'],
    music: ['Музика', 'Music', 'Музыка'],
    music_d: ['Альбоми, плейлисти й радіо', 'Albums, playlists and radio', 'Альбомы, плейлисты и радио'],
    books: ['Книги', 'Books', 'Книги'],
    books_d: ['Читалка EPUB і FB2', 'An EPUB and FB2 reader', 'Читалка EPUB и FB2'],
    tube: ['Tube', 'Tube', 'Tube'],
    tube_d: ['YouTube без реклами', 'YouTube without ads', 'YouTube без рекламы'],
    links: ['Посилання', 'Links', 'Ссылки'],
    links_d: ['Обмін посиланнями між пристроями', 'Links shared between your devices', 'Обмен ссылками между устройствами'],
    off: ['не запущено на сервері', 'not running on the server', 'не запущено на сервере'],
    apps: ['Додаток Lamplit', 'The Lamplit app', 'Приложение Lamplit'],
    apps_sub: ['Усі розділи сервера в одному вікні. Під час першого запуску вкажіть адресу:',
      'Every section of the server in one window. On the first start enter the address:',
      'Все разделы сервера в одном окне. При первом запуске укажите адрес:'],
    android: ['Android і Android TV', 'Android and Android TV', 'Android и Android TV'],
    android_h: ['На телефоні чи телевізорі відкрийте цю адресу (на Google TV — у застосунку Downloader) і встановіть файл:',
      'Open this address on the phone or TV (on Google TV in the Downloader app) and install the file:',
      'На телефоне или телевизоре откройте этот адрес (на Google TV — в приложении Downloader) и установите файл:'],
    apk: ['Завантажити APK', 'Download the APK', 'Скачать APK'],
    linux: ['Linux', 'Linux', 'Linux'],
    linux_h: ['AppImage працює на будь-якому дистрибутиві й оновлюється сам: зробіть файл виконуваним (chmod +x) і запустіть. Пакети встановлюються менеджером пакетів системи.',
      'The AppImage runs on any distribution and updates itself: make the file executable (chmod +x) and run it. The packages are installed with the system\'s package manager.',
      'AppImage работает на любом дистрибутиве и обновляется сам: сделайте файл исполняемым (chmod +x) и запустите. Пакеты устанавливаются менеджером пакетов системы.'],
    windows: ['Windows', 'Windows', 'Windows'],
    macos: ['macOS', 'macOS', 'macOS'],
    soon: ['Скоро', 'Coming soon', 'Скоро'],
    foot: ['домашній медіасервер з відкритим кодом', 'an open source home media server', 'домашний медиасервер с открытым кодом'],
    source: ['Код на GitHub', 'Source on GitHub', 'Код на GitHub'],
    logout: ['Вийти', 'Sign out', 'Выйти'],
    issue: ['Повідомити про проблему', 'Report a problem', 'Сообщить о проблеме'],
    exe_h: ['Якщо Windows покаже «Windows захистила ваш ПК»: «Докладніше» → «Однаково запустити» (додаток не підписано сертифікатом). Оновлюється сам.',
      'If Windows says "Windows protected your PC": "More info" → "Run anyway" (the app is not signed with a certificate). It updates itself.',
      'Если Windows покажет «Windows защитила ваш компьютер»: «Подробнее» → «Выполнить в любом случае» (приложение не подписано сертификатом). Обновляется само.'],
    dmg_h: ['Перетягніть Lamplit у «Програми». Перший запуск: правий клік → «Відкрити» (додаток не підписано). Якщо macOS пише «пошкоджено», виконайте в Терміналі:',
      'Drag Lamplit into Applications. The first start: right-click → "Open" (the app is not signed). If macOS says it is "damaged", run in Terminal:',
      'Перетащите Lamplit в «Программы». Первый запуск: правый клик → «Открыть» (приложение не подписано). Если macOS пишет «повреждено», выполните в Терминале:'],
    none: ['Ще не зібрано', 'Not built yet', 'Ещё не собрано'],
    ver: ['версія', 'version', 'версия'],
    k_AppImage: ['AppImage', 'AppImage', 'AppImage'],
    k_pacman: ['Arch, Manjaro', 'Arch, Manjaro', 'Arch, Manjaro'],
    k_deb: ['Debian, Ubuntu, Mint', 'Debian, Ubuntu, Mint', 'Debian, Ubuntu, Mint'],
    k_rpm: ['Fedora, openSUSE', 'Fedora, openSUSE', 'Fedora, openSUSE'],
    k_exe: ['Інсталятор', 'Installer', 'Установщик'],
    k_dmg: ['Intel і Apple M', 'Intel and Apple M', 'Intel и Apple M']
  };
  function t(k) { return (T[k] || [k, k, k])[I]; }
  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }
  function size(n) { return n >= 1048576 ? Math.round(n / 1048576) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB'; }
  var base = location.protocol + '//' + location.host + '/';

  document.title = t('title') + ' · Lamplit';
  $('title').innerHTML = esc(t('title'));
  $('sub').innerHTML = esc(t('sub'));
  $('apps_h').innerHTML = esc(t('apps'));
  $('apps_sub').innerHTML = esc(t('apps_sub')) + ' <code>' + esc(base) + '</code>';

  /* the sections: a section that does not answer (its icon does not load) is greyed out */
  var S = [['movies', '/movies/', '/movies/favicon.png'], ['music', '/music/', '/music/favicon.png'],
    ['books', '/books/', '/read/_favicon.png'], ['tube', '/tube/', '/tube/favicon.png'],
    ['links', '/links/', '/links/favicon.png']];
  var h = '';
  for (var i = 0; i < S.length; i++) {
    h += '<div class="svc" id="s_' + S[i][0] + '"><a href="' + S[i][1] + '"><img src="/start/' + S[i][0] + '.png" alt=""><b>' +
      esc(t(S[i][0])) + '</b><span id="d_' + S[i][0] + '">' + esc(t(S[i][0] + '_d')) + '</span></a></div>';
  }
  $('svcs').innerHTML = h;
  function probe(s) {
    var im = new Image();
    im.onerror = function () { $('s_' + s[0]).className = 'svc off'; $('d_' + s[0]).innerHTML = esc(t('off')); };
    im.src = s[2] + '?probe=' + new Date().getTime();
  }
  for (i = 0; i < S.length; i++) probe(S[i]);

  /* the apps */
  function card(icon, title, body, on) {
    return '<div class="app' + (on ? '' : ' off') + '"><img src="/start/' + icon + '" alt=""><div class="in"><b>' + esc(title) + '</b>' + body + '</div></div>';
  }
  function btn(f, label, main) {
    return '<a class="btn' + (main ? ' dl' : '') + '" href="/apps/' + esc(f.file) + '" download>&#8595; ' + esc(label) + '<small>' + size(f.size) + '</small></a>';
  }
  function show(j) {
    var a = j.android, d = j.desktop, f = (d && d.files) || {}, out = '';
    out += card('lamplit.png', t('android'), a ? '<div class="v">' + esc(t('ver')) + ' ' + esc(a.ver) + '</div>' + btn(a, t('apk'), true) +
      '<p>' + esc(t('android_h')) + ' <code>' + esc(base + 'apps/' + a.file) + '</code></p>' : '<div class="v">' + esc(t('none')) + '</div>', !!a);
    var lin = ['AppImage', 'pacman', 'deb', 'rpm'], b = '';
    for (var i = 0; i < lin.length; i++) if (f[lin[i]]) b += btn(f[lin[i]], t('k_' + lin[i]), lin[i] === 'AppImage');
    out += card('lamplit.png', t('linux'), b ? '<div class="v">' + esc(t('ver')) + ' ' + esc(d.ver) + '</div>' + b + '<p>' + esc(t('linux_h')) + '</p>'
      : '<div class="v">' + esc(t('none')) + '</div>', !!b);
    out += '<div class="halves">';
    var o = [['windows', 'exe'], ['macos', 'dmg']];
    for (i = 0; i < o.length; i++) {
      var x = f[o[i][1]];
      out += '<div class="half">' + card('lamplit.png', t(o[i][0]), x ? '<div class="v">' + esc(t('ver')) + ' ' + esc(d.ver) + '</div>' + btn(x, t('k_' + o[i][1]), true) +
          '<p>' + esc(t(o[i][1] + '_h')) + (o[i][1] === 'dmg' ? ' <code>xattr -cr /Applications/Lamplit.app</code>' : '') + '</p>'
        : '<div class="v">' + esc(t('soon')) + '</div>', !!x) + '</div>';
    }
    $('apps').innerHTML = out + '</div>';
  }
  /* the footer: the project and its repository */
  var REPO = 'https://github.com/set-st/lamplit';
  var GH = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>';
  $('foot').innerHTML = '<div class="me"><img src="/start/lamplit.png" alt=""><b>Lamplit</b> \u00b7 ' + esc(t('foot')) + '</div>' +
    '<div class="links"><a href="' + REPO + '" target="_blank" rel="noopener">' + GH + esc(t('source')) + '</a>' +
    '<a href="' + REPO + '/issues" target="_blank" rel="noopener">' + esc(t('issue')) + '</a>' +
    '<a href="/__logout">' + esc(t('logout')) + '</a></div>';

  var x = new XMLHttpRequest();
  x.open('GET', '/api/ping?' + new Date().getTime());
  x.onreadystatechange = function () {
    if (x.readyState !== 4) return;
    var j = {};
    try { j = JSON.parse(x.responseText) || {}; } catch (e) {}
    show(j);
  };
  x.send();
})();
