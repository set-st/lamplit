/* Lamplit Links: share the current tab into a user's collection and group on the server, see the latest links.
   Works as a Chrome (chrome.*, callbacks) and Firefox (browser.*, promises) Manifest V3 popup. */
(function () {
  'use strict';

  var api = globalThis.browser || globalThis.chrome;
  var usePromises = typeof globalThis.browser !== 'undefined' && api === globalThis.browser;

  var TEXTS = {
    en: {
      appName: 'Lamplit Links',
      server: 'Server address',
      device: 'Device name',
      serverPh: 'http://192.168.1.10:8080',
      save: 'Save',
      saving: 'Connecting…',
      saved: 'Connected',
      badServer: 'Enter the server address, e.g. http://192.168.1.10:8080',
      permDenied: 'Allow access to this server to continue',
      connFail: 'Cannot reach the server: %s',
      settingsTitle: 'Server settings',
      collection: 'Collection',
      group: 'Group',
      noGroup: 'No group',
      newUser: 'New user',
      newGroup: 'New group',
      userName: 'User name',
      groupName: 'Group name',
      cancel: 'Cancel',
      linkLabel: 'Link',
      titleLabel: 'Title',
      urlPh: 'https://example.com/article',
      titlePh: 'Page title (optional)',
      share: 'Share current tab',
      sharing: 'Sharing…',
      shared: 'Link shared',
      already: 'Already shared — moved to the top',
      sendFail: 'Could not share: %s',
      needUrl: 'Enter a link to share',
      badUrl: 'A link must start with http:// or https://',
      recent: 'Recent links',
      refresh: 'Refresh',
      loading: 'Loading…',
      empty: 'No links yet. Share the first one!',
      loadFail: 'Could not load links',
      delete: 'Delete',
      deleted: 'Link deleted',
      deleteFail: 'Could not delete the link',
      openSite: 'Open all links on the server',
      notConfigured: 'Not configured',
      needServer: 'Set up the server above to see recent links.',
      loginRequired: 'Sign in on the Lamplit site in this browser first',
      needUser: 'Choose a collection user first',
      hintFirst: 'Enter your Lamplit server address once, then share any page in one click.',
      hintEdit: 'Change the server address or this device’s name.',
      userAdded: 'User added',
      groupAdded: 'Group created',
      duplicateUser: 'A user with this name already exists',
      duplicateGroup: 'A group with this name already exists',
      badName: 'A name is required',
      badRequest: 'Invalid data',
      lastUser: 'The last user cannot be deleted',
      groupNotFound: 'Group not found',
      notFound: 'Link not found',
      usersFail: 'Could not load users',
      groupsFail: 'Could not load groups',
      createFail: 'Could not save: %s',
      justNow: 'just now',
      minAgo: '%s min ago',
      hourAgo: '%s h ago',
      dayAgo: '%s d ago',
      timeout: 'timeout'
    },
    uk: {
      appName: 'Lamplit Посилання',
      server: 'Адреса сервера',
      device: 'Назва пристрою',
      serverPh: 'http://192.168.1.10:8080',
      save: 'Зберегти',
      saving: 'Підключення…',
      saved: 'Підключено',
      badServer: 'Вкажіть адресу сервера, наприклад http://192.168.1.10:8080',
      permDenied: 'Дозвольте доступ до цього сервера, щоб продовжити',
      connFail: 'Сервер не відповідає: %s',
      settingsTitle: 'Налаштування сервера',
      collection: 'Колекція',
      group: 'Група',
      noGroup: 'Без групи',
      newUser: 'Новий користувач',
      newGroup: 'Нова група',
      userName: 'Імʼя користувача',
      groupName: 'Назва групи',
      cancel: 'Скасувати',
      linkLabel: 'Посилання',
      titleLabel: 'Назва',
      urlPh: 'https://example.com/article',
      titlePh: 'Назва сторінки (необовʼязково)',
      share: 'Поділитися вкладкою',
      sharing: 'Надсилання…',
      shared: 'Посилання надіслано',
      already: 'Уже було — переміщено вгору',
      sendFail: 'Не вдалося надіслати: %s',
      needUrl: 'Вкажіть посилання',
      badUrl: 'Посилання має починатися з http:// або https://',
      recent: 'Останні посилання',
      refresh: 'Оновити',
      loading: 'Завантаження…',
      empty: 'Посилань ще немає. Надішліть перше!',
      loadFail: 'Не вдалося завантажити посилання',
      delete: 'Видалити',
      deleted: 'Посилання видалено',
      deleteFail: 'Не вдалося видалити посилання',
      openSite: 'Відкрити всі посилання на сервері',
      notConfigured: 'Не налаштовано',
      needServer: 'Налаштуйте сервер вище, щоб побачити останні посилання.',
      loginRequired: 'Спочатку увійдіть на сайті Lamplit у цьому браузері',
      needUser: 'Спочатку оберіть користувача колекції',
      hintFirst: 'Один раз вкажіть адресу сервера Lamplit — далі діліться будь-якою сторінкою одним дотиком.',
      hintEdit: 'Змінити адресу сервера або назву цього пристрою.',
      userAdded: 'Користувача додано',
      groupAdded: 'Групу створено',
      duplicateUser: 'Користувач із таким імʼям уже є',
      duplicateGroup: 'Група з такою назвою вже є',
      badName: 'Вкажіть назву',
      badRequest: 'Некоректні дані',
      lastUser: 'Не можна видалити останнього користувача',
      groupNotFound: 'Групу не знайдено',
      notFound: 'Посилання не знайдено',
      usersFail: 'Не вдалося завантажити користувачів',
      groupsFail: 'Не вдалося завантажити групи',
      createFail: 'Не вдалося зберегти: %s',
      justNow: 'щойно',
      minAgo: '%s хв тому',
      hourAgo: '%s год тому',
      dayAgo: '%s дн. тому',
      timeout: 'час вичерпано'
    },
    ru: {
      appName: 'Lamplit Ссылки',
      server: 'Адрес сервера',
      device: 'Название устройства',
      serverPh: 'http://192.168.1.10:8080',
      save: 'Сохранить',
      saving: 'Подключение…',
      saved: 'Подключено',
      badServer: 'Укажите адрес сервера, например http://192.168.1.10:8080',
      permDenied: 'Разрешите доступ к этому серверу, чтобы продолжить',
      connFail: 'Сервер не отвечает: %s',
      settingsTitle: 'Настройки сервера',
      collection: 'Коллекция',
      group: 'Группа',
      noGroup: 'Без группы',
      newUser: 'Новый пользователь',
      newGroup: 'Новая группа',
      userName: 'Имя пользователя',
      groupName: 'Название группы',
      cancel: 'Отмена',
      linkLabel: 'Ссылка',
      titleLabel: 'Название',
      urlPh: 'https://example.com/article',
      titlePh: 'Название страницы (необязательно)',
      share: 'Поделиться вкладкой',
      sharing: 'Отправка…',
      shared: 'Ссылка отправлена',
      already: 'Уже было — перемещено вверх',
      sendFail: 'Не удалось отправить: %s',
      needUrl: 'Укажите ссылку',
      badUrl: 'Ссылка должна начинаться с http:// или https://',
      recent: 'Последние ссылки',
      refresh: 'Обновить',
      loading: 'Загрузка…',
      empty: 'Ссылок пока нет. Отправьте первую!',
      loadFail: 'Не удалось загрузить ссылки',
      delete: 'Удалить',
      deleted: 'Ссылка удалена',
      deleteFail: 'Не удалось удалить ссылку',
      openSite: 'Открыть все ссылки на сервере',
      notConfigured: 'Не настроено',
      needServer: 'Настройте сервер выше, чтобы увидеть последние ссылки.',
      loginRequired: 'Сначала войдите на сайте Lamplit в этом браузере',
      needUser: 'Сначала выберите пользователя коллекции',
      hintFirst: 'Один раз укажите адрес сервера Lamplit — дальше делитесь любой страницей в один клик.',
      hintEdit: 'Изменить адрес сервера или название этого устройства.',
      userAdded: 'Пользователь добавлен',
      groupAdded: 'Группа создана',
      duplicateUser: 'Пользователь с таким именем уже есть',
      duplicateGroup: 'Группа с таким названием уже есть',
      badName: 'Укажите название',
      badRequest: 'Некорректные данные',
      lastUser: 'Нельзя удалить последнего пользователя',
      groupNotFound: 'Группа не найдена',
      notFound: 'Ссылка не найдена',
      usersFail: 'Не удалось загрузить пользователей',
      groupsFail: 'Не удалось загрузить группы',
      createFail: 'Не удалось сохранить: %s',
      justNow: 'только что',
      minAgo: '%s мин назад',
      hourAgo: '%s ч назад',
      dayAgo: '%s дн. назад',
      timeout: 'время вышло'
    }
  };

  var ERROR_KEYS = {
    bad_url: 'badUrl', bad_name: 'badName', bad_request: 'badRequest',
    duplicate_user: 'duplicateUser', duplicate_group: 'duplicateGroup',
    last_user: 'lastUser', no_user: 'needUser', no_group: 'groupNotFound', not_found: 'notFound'
  };

  var nav = (navigator.language || 'en').toLowerCase();
  var LANG = /^uk/.test(nav) ? 'uk' : /^(ru|be)/.test(nav) ? 'ru' : 'en';
  var T = TEXTS[LANG];
  var state = {
    server: null, device: '', users: [], user: null, groups: [], groupId: null,
    links: [], loaded: false, storedUserId: null, storedGroupId: ''
  };

  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }
  function t(key) { return T[key] === undefined ? key : T[key]; }

  /* ---- browser APIs (callbacks in Chrome, promises in Firefox) ---- */
  function call(target, method) {
    var args = Array.prototype.slice.call(arguments, 2);
    return new Promise(function (resolve, reject) {
      if (usePromises) {
        try { Promise.resolve(target[method].apply(target, args)).then(resolve, reject); }
        catch (e) { reject(e); }
        return;
      }
      try {
        target[method].apply(target, args.concat(function (res) {
          var err = api.runtime && api.runtime.lastError;
          if (err) reject(new Error(err.message || String(err))); else resolve(res);
        }));
      } catch (e) { reject(e); }
    });
  }

  /* Ask for the host permission synchronously inside a click/submit handler (user gesture). */
  function askPermission(server) {
    if (!server || !api.permissions || !api.permissions.request) return Promise.resolve(false);
    try {
      if (usePromises) {
        return Promise.resolve(api.permissions.request({ origins: [server.pattern] }))
          .then(function (ok) { return !!ok; }, function () { return false; });
      }
      return new Promise(function (resolve) {
        api.permissions.request({ origins: [server.pattern] }, function (ok) {
          void (api.runtime && api.runtime.lastError);
          resolve(!!ok);
        });
      });
    } catch (e) { return Promise.resolve(false); }
  }

  function requestJson(url, options) {
    var ctl = new AbortController();
    var timer = setTimeout(function () { ctl.abort(); }, 8000);
    var opts = Object.assign({ signal: ctl.signal, cache: 'no-store', credentials: 'include' }, options || {});
    return fetch(url, opts).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        if (text) { try { data = JSON.parse(text); } catch (e) { /* not JSON */ } }
        clearTimeout(timer);
        var ctype = (res.headers && res.headers.get('content-type')) || '';
        if (!data && ctype.indexOf('text/html') !== -1) {
          // the login form of a protected https host instead of the API answer
          return { ok: false, status: 401, data: { error: 'Login required', code: 'auth_required' } };
        }
        return { ok: res.ok, status: res.status, data: data };
      });
    }, function (err) {
      clearTimeout(timer);
      throw err;
    });
  }

  function netErr(err) {
    if (err && err.name === 'AbortError') return t('timeout');
    return (err && err.message) ? err.message : String(err);
  }
  function apiErr(res, fallback) {
    var code = res && res.data && res.data.code;
    if (code && ERROR_KEYS[code]) return t(ERROR_KEYS[code]);
    return (res && res.data && res.data.error) || fallback || ('HTTP ' + (res && res.status || '?'));
  }

  /* ---- helpers ---- */
  function parseServer(raw) {
    var s = String(raw || '').trim();
    if (!s) return null;
    if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(s)) s = 'http://' + s;
    var u;
    try { u = new URL(s); } catch (e) { return null; }
    if ((u.protocol !== 'http:' && u.protocol !== 'https:') || !u.hostname) return null;
    var origin = u.protocol + '//' + u.host;
    return {
      origin: origin,
      api: origin + '/links/api',
      site: origin + '/links/',
      pattern: u.protocol + '//' + u.hostname + '/*'
    };
  }

  function defaultDevice() {
    var ua = navigator.userAgent || '';
    var browser = /Firefox\//.test(ua) ? 'Firefox' : /Edg\//.test(ua) ? 'Edge' : /Chrome\//.test(ua) ? 'Chrome' : 'Browser';
    var plat = /Windows/.test(ua) ? 'Windows' : /Android/.test(ua) ? 'Android' :
      /iPhone|iPad|iPod/.test(ua) ? 'iOS' : /Mac OS X|Macintosh/.test(ua) ? 'macOS' : /Linux/.test(ua) ? 'Linux' : '';
    return plat ? browser + ' · ' + plat : browser;
  }

  function isLamplitUrl(u) {
    var p = u.pathname || '';
    return p === '/links' || p.indexOf('/links/') === 0 || p === '/start' || p.indexOf('/start/') === 0 ||
      p.indexOf('/movies/') === 0 || p.indexOf('/music/') === 0 || p.indexOf('/books/') === 0 ||
      p.indexOf('/read/') === 0 || p.indexOf('/tube/') === 0;
  }

  function fmtAgo(iso) {
    var ms = Date.parse(iso);
    if (!isFinite(ms)) return '';
    var s = Math.max(0, Math.round((Date.now() - ms) / 1000));
    if (s < 45) return t('justNow');
    if (s < 3600) return t('minAgo').replace('%s', String(Math.floor(s / 60)));
    if (s < 86400) return t('hourAgo').replace('%s', String(Math.floor(s / 3600)));
    if (s < 86400 * 7) return t('dayAgo').replace('%s', String(Math.floor(s / 86400)));
    var d = new Date(ms);
    try { return d.toLocaleDateString(LANG, { day: '2-digit', month: '2-digit', year: 'numeric' }); }
    catch (e) { return d.toISOString().slice(0, 10); }
  }
  function fullDate(iso) {
    var ms = Date.parse(iso);
    if (!isFinite(ms)) return '';
    try { return new Date(ms).toLocaleString(LANG); } catch (e) { return iso; }
  }

  function setMsg(node, text, kind) {
    node.textContent = text || '';
    node.className = 'msg' + (kind ? ' ' + kind : '');
  }

  function headersForUser(extra) {
    var h = {};
    if (state.user) h['X-Links-User'] = String(state.user.id);
    if (extra) {
      for (var k in extra) if (Object.prototype.hasOwnProperty.call(extra, k)) h[k] = extra[k];
    }
    return h;
  }

  function applyTexts() {
    document.documentElement.lang = LANG;
    var nodes = document.querySelectorAll('[data-i18n]');
    for (var i = 0; i < nodes.length; i++) {
      var k = nodes[i].getAttribute('data-i18n');
      if (T[k] !== undefined) nodes[i].textContent = T[k];
    }
    $('serverUrl').placeholder = T.serverPh;
    $('url').placeholder = T.urlPh;
    $('title').placeholder = T.titlePh;
    $('newUserName').placeholder = T.userName;
    $('newGroupName').placeholder = T.groupName;
    $('settingsBtn').title = T.settingsTitle;
    $('settingsBtn').setAttribute('aria-label', T.settingsTitle);
    $('refreshBtn').title = T.refresh;
    $('refreshBtn').setAttribute('aria-label', T.refresh);
    $('newUserBtn').title = T.newUser;
    $('newUserBtn').setAttribute('aria-label', T.newUser);
    $('newGroupBtn').title = T.newGroup;
    $('newGroupBtn').setAttribute('aria-label', T.newGroup);
    $('userSelect').setAttribute('aria-label', T.collection);
    $('groupSelect').setAttribute('aria-label', T.group);
  }

  function setSetup(open) {
    $('setup').hidden = !open;
    $('settingsBtn').setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) {
      $('setupHint').textContent = state.server ? T.hintEdit : T.hintFirst;
      if (state.server) $('serverUrl').value = state.server.origin;
    }
  }

  function showMiniForm(which, open) {
    var form = $(which + 'Form');
    var btn = $(which + 'Btn');
    form.hidden = !open;
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) $(which + 'Name').focus();
    else $(which + 'Name').value = '';
  }

  function updateServerUi() {
    var configured = !!state.server;
    $('serverInfo').textContent = configured ? new URL(state.server.origin).host : T.notConfigured;
    $('serverInfo').title = configured ? state.server.origin : '';
    var foot = document.querySelector('.foot');
    if (configured) {
      $('openSite').href = state.server.site;
      foot.classList.remove('hidden');
      if (document.activeElement !== $('serverUrl')) $('serverUrl').value = state.server.origin;
    } else {
      $('openSite').removeAttribute('href');
      foot.classList.add('hidden');
    }
    $('context').hidden = !configured;
  }

  function renderEmpty(text, isError) {
    var list = $('list');
    list.textContent = '';
    var box = $('empty');
    box.hidden = false;
    box.textContent = text;
    box.className = 'empty' + (isError ? ' error' : '');
  }

  function renderUserSelect() {
    var sel = $('userSelect');
    sel.textContent = '';
    for (var i = 0; i < state.users.length; i++) {
      var opt = el('option', '', state.users[i].name);
      opt.value = String(state.users[i].id);
      sel.appendChild(opt);
    }
    if (state.user) sel.value = String(state.user.id);
  }

  function renderGroupSelect() {
    var sel = $('groupSelect');
    sel.textContent = '';
    var none = el('option', '', T.noGroup);
    none.value = '';
    sel.appendChild(none);
    for (var i = 0; i < state.groups.length; i++) {
      var opt = el('option', '', state.groups[i].name);
      opt.value = String(state.groups[i].id);
      sel.appendChild(opt);
    }
    sel.value = state.groupId == null ? '' : String(state.groupId);
  }

  function renderLinks() {
    var list = $('list');
    var box = $('empty');
    list.textContent = '';
    if (!state.links.length) {
      renderEmpty(t('empty'), false);
      return;
    }
    box.hidden = true;
    box.textContent = '';
    for (var i = 0; i < state.links.length; i++) {
      var link = state.links[i];
      if (!link || typeof link.url !== 'string' || !/^https?:\/\//i.test(link.url)) continue;
      var li = el('li', 'item');
      var main = el('div', 'item-main');
      var a = el('a', 'item-title', link.title || link.url);
      a.href = link.url;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      a.title = link.url;
      main.appendChild(a);
      if (link.title) main.appendChild(el('div', 'item-url', link.url));
      var meta = el('div', 'item-meta');
      if (link.domain) meta.appendChild(el('span', 'domain', link.domain));
      if (link.group_name) meta.appendChild(el('span', 'item-group', link.group_name));
      if (link.source_device) meta.appendChild(el('span', 'item-dev', link.source_device));
      if (link.created_at) {
        var tm = el('time', 'item-time', fmtAgo(link.created_at));
        tm.dateTime = link.created_at;
        tm.title = fullDate(link.created_at);
        meta.appendChild(tm);
      }
      if (meta.childNodes.length) main.appendChild(meta);
      li.appendChild(main);
      var del = el('button', 'delete-btn', '\u00d7');
      del.type = 'button';
      del.title = T.delete;
      del.setAttribute('aria-label', T.delete + ': ' + (link.title || link.url));
      (function (l, b) {
        b.addEventListener('click', function () { deleteLink(l, b); });
      })(link, del);
      li.appendChild(del);
      list.appendChild(li);
    }
  }

  function loadLinks() {
    if (!state.server) { renderEmpty(t('needServer'), false); return Promise.resolve(); }
    if (!state.user) { renderEmpty(t('needUser'), false); return Promise.resolve(); }
    if (state.links.length === 0) renderEmpty(t('loading'), false);
    $('refreshBtn').classList.add('busy');
    $('refreshBtn').disabled = true;
    $('list').setAttribute('aria-busy', 'true');
    return requestJson(state.server.api + '/links', { headers: headersForUser() }).then(function (res) {
      if (!res.ok) throw new Error(apiErr(res));
      state.links = Array.isArray(res.data) ? res.data : [];
      state.loaded = true;
      renderLinks();
    }, function (err) {
      if (state.links.length) {
        setMsg($('msg'), t('loadFail') + ' (' + netErr(err) + ')', 'err');
      } else {
        renderEmpty(t('loadFail') + ' (' + netErr(err) + ')', true);
      }
    }).then(function () {
      $('refreshBtn').classList.remove('busy');
      $('refreshBtn').disabled = false;
      $('list').removeAttribute('aria-busy');
    });
  }

  function loadGroups() {
    if (!state.server || !state.user) {
      state.groups = []; state.groupId = null; renderGroupSelect();
      return Promise.resolve();
    }
    return requestJson(state.server.api + '/groups', { headers: headersForUser() }).then(function (res) {
      if (!res.ok) throw new Error(apiErr(res));
      state.groups = Array.isArray(res.data) ? res.data : [];
      var want = state.storedGroupId;
      var found = null;
      for (var i = 0; i < state.groups.length; i++) {
        if (String(state.groups[i].id) === String(want)) { found = state.groups[i]; break; }
      }
      state.groupId = found ? found.id : null;
      if (!found && want) state.storedGroupId = '';
      renderGroupSelect();
    }).catch(function (err) {
      state.groups = []; state.groupId = null; renderGroupSelect();
      setMsg($('contextMsg'), t('groupsFail') + ': ' + netErr(err), 'err');
    });
  }

  function loadContext() {
    if (!state.server) { $('context').hidden = true; return Promise.resolve(); }
    $('context').hidden = false;
    setMsg($('contextMsg'), '', '');
    return requestJson(state.server.api + '/users').then(function (res) {
      if (!res.ok) throw new Error(apiErr(res));
      state.users = Array.isArray(res.data) ? res.data : [];
      if (!state.users.length) throw new Error(t('needUser'));
      var chosen = null;
      for (var i = 0; i < state.users.length; i++) {
        if (String(state.users[i].id) === String(state.storedUserId)) { chosen = state.users[i]; break; }
      }
      if (!chosen) chosen = state.users[0];
      state.user = chosen;
      state.storedUserId = chosen.id;
      renderUserSelect();
      return call(api.storage.local, 'set', { userId: chosen.id }).catch(function () {});
    }).then(function () {
      return loadGroups();
    }).then(function () {
      return loadLinks();
    }).catch(function (err) {
      state.users = []; state.user = null; state.groups = []; state.groupId = null;
      renderUserSelect(); renderGroupSelect();
      setMsg($('contextMsg'), t('usersFail') + ': ' + netErr(err), 'err');
      renderEmpty(t('usersFail'), true);
    });
  }

  function deleteLink(link, btn) {
    if (!state.server || !state.user) return;
    btn.disabled = true;
    var perm = askPermission(state.server);
    perm.then(function (granted) {
      if (!granted) { btn.disabled = false; setMsg($('msg'), t('permDenied'), 'err'); return; }
      return requestJson(state.server.api + '/links/' + encodeURIComponent(link.id),
        { method: 'DELETE', headers: headersForUser() }).then(function (res) {
        if (!res.ok) throw new Error(apiErr(res));
        setMsg($('msg'), t('deleted'), 'ok');
        return loadLinks();
      });
    }).catch(function (err) {
      btn.disabled = false;
      setMsg($('msg'), t('deleteFail') + ' (' + netErr(err) + ')', 'err');
    });
  }

  function getActiveTab() {
    return call(api.tabs, 'query', { active: true, currentWindow: true }).then(function (tabs) {
      return tabs && tabs[0] ? tabs[0] : null;
    }, function () { return null; });
  }

  function fillFromTab(tab) {
    if (!tab || !tab.url || !/^https?:\/\//i.test(tab.url)) return;
    $('url').value = tab.url;
    $('title').value = tab.title || '';
  }

  function saveLocal(server, device) {
    state.server = server;
    state.device = device;
    return call(api.storage.local, 'set', { serverUrl: server.origin, deviceName: device });
  }

  /* ---- events ---- */
  function bind() {
    $('settingsBtn').addEventListener('click', function () {
      setSetup($('setup').hidden);
      if (!$('setup').hidden) $('serverUrl').focus();
    });

    $('userSelect').addEventListener('change', function () {
      var id = $('userSelect').value;
      var chosen = null;
      for (var i = 0; i < state.users.length; i++) {
        if (String(state.users[i].id) === String(id)) { chosen = state.users[i]; break; }
      }
      if (!chosen) return;
      state.user = chosen;
      state.storedUserId = chosen.id;
      state.storedGroupId = '';
      state.groupId = null;
      state.links = [];
      setMsg($('contextMsg'), '', '');
      setMsg($('msg'), '', '');
      renderEmpty(t('loading'), false);
      call(api.storage.local, 'set', { userId: chosen.id, groupId: '' }).catch(function () {});
      loadGroups().then(function () { return loadLinks(); });
    });

    $('groupSelect').addEventListener('change', function () {
      var v = $('groupSelect').value;
      state.groupId = v ? Number(v) : null;
      state.storedGroupId = v || '';
      call(api.storage.local, 'set', { groupId: state.storedGroupId }).catch(function () {});
    });

    $('newUserBtn').addEventListener('click', function () {
      var open = $('newUserForm').hidden;
      setMsg($('contextMsg'), '', '');
      showMiniForm('newUser', open);
      if (open) {
        $('newUserForm').hidden = false;
        $('newUserBtn').setAttribute('aria-expanded', 'true');
        $('newUserName').focus();
      }
    });
    $('cancelUserBtn').addEventListener('click', function () {
      $('newUserForm').hidden = true;
      $('newUserBtn').setAttribute('aria-expanded', 'false');
      $('newUserName').value = '';
      setMsg($('contextMsg'), '', '');
    });
    $('newGroupBtn').addEventListener('click', function () {
      setMsg($('contextMsg'), '', '');
      var form = $('newGroupForm');
      form.hidden = !form.hidden;
      $('newGroupBtn').setAttribute('aria-expanded', form.hidden ? 'false' : 'true');
      if (!form.hidden) $('newGroupName').focus();
    });
    $('cancelGroupBtn').addEventListener('click', function () {
      $('newGroupForm').hidden = true;
      $('newGroupBtn').setAttribute('aria-expanded', 'false');
      $('newGroupName').value = '';
      setMsg($('contextMsg'), '', '');
    });

    $('newUserForm').addEventListener('submit', function (e) {
      e.preventDefault();
      if (!state.server) { setMsg($('contextMsg'), t('needServer'), 'err'); return; }
      var name = ($('newUserName').value || '').trim().slice(0, 60);
      if (!name) { setMsg($('contextMsg'), t('badName'), 'err'); $('newUserName').focus(); return; }
      var perm = askPermission(state.server);
      $('newUserForm').querySelector('button[type=submit]').disabled = true;
      perm.then(function (granted) {
        if (!granted) throw new Error(t('permDenied'));
        return requestJson(state.server.api + '/users', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: name })
        }).then(function (res) {
          if (!res.ok) throw new Error(apiErr(res, t('createFail').replace('%s', '')));
          var user = res.data;
          state.users.push(user);
          state.user = user;
          state.storedUserId = user.id;
          state.storedGroupId = '';
          state.groupId = null;
          state.links = [];
          $('newUserForm').hidden = true;
          $('newUserBtn').setAttribute('aria-expanded', 'false');
          $('newUserName').value = '';
          renderUserSelect();
          setMsg($('contextMsg'), t('userAdded'), 'ok');
          return call(api.storage.local, 'set', { userId: user.id, groupId: '' }).catch(function () {});
        }).then(function () {
          return loadGroups();
        }).then(function () {
          return loadLinks();
        });
      }).catch(function (err) {
        setMsg($('contextMsg'), t('createFail').replace('%s', netErr(err)), 'err');
      }).then(function () {
        $('newUserForm').querySelector('button[type=submit]').disabled = false;
      });
    });

    $('newGroupForm').addEventListener('submit', function (e) {
      e.preventDefault();
      if (!state.server || !state.user) { setMsg($('contextMsg'), t('needUser'), 'err'); return; }
      var name = ($('newGroupName').value || '').trim().slice(0, 80);
      if (!name) { setMsg($('contextMsg'), t('badName'), 'err'); $('newGroupName').focus(); return; }
      var perm = askPermission(state.server);
      $('newGroupForm').querySelector('button[type=submit]').disabled = true;
      perm.then(function (granted) {
        if (!granted) throw new Error(t('permDenied'));
        return requestJson(state.server.api + '/groups', {
          method: 'POST',
          headers: headersForUser({ 'Content-Type': 'application/json' }),
          body: JSON.stringify({ name: name })
        }).then(function (res) {
          if (!res.ok) throw new Error(apiErr(res, t('createFail').replace('%s', '')));
          var group = res.data;
          state.groups.push(group);
          state.groupId = group.id;
          state.storedGroupId = String(group.id);
          $('newGroupForm').hidden = true;
          $('newGroupBtn').setAttribute('aria-expanded', 'false');
          $('newGroupName').value = '';
          renderGroupSelect();
          setMsg($('contextMsg'), t('groupAdded'), 'ok');
          return call(api.storage.local, 'set', { groupId: state.storedGroupId }).catch(function () {});
        });
      }).catch(function (err) {
        setMsg($('contextMsg'), t('createFail').replace('%s', netErr(err)), 'err');
      }).then(function () {
        $('newGroupForm').querySelector('button[type=submit]').disabled = false;
      });
    });

    $('setupForm').addEventListener('submit', function (e) {
      e.preventDefault();
      var server = parseServer($('serverUrl').value);
      if (!server) { setMsg($('setupMsg'), t('badServer'), 'err'); $('serverUrl').focus(); return; }
      var device = ($('deviceName').value || '').trim().slice(0, 80) || defaultDevice();
      var perm = askPermission(server);
      $('saveBtn').disabled = true;
      setMsg($('setupMsg'), t('saving'), '');
      perm.then(function (granted) {
        if (!granted) {
          setMsg($('setupMsg'), t('permDenied'), 'err');
          $('saveBtn').disabled = false;
          return null;
        }
        return requestJson(server.api + '/health').then(function (res) {
          if (!res.ok) throw new Error('HTTP ' + res.status);
          return saveLocal(server, device).then(function () {
            $('serverUrl').value = server.origin;
            updateServerUi();
            setMsg($('setupMsg'), t('saved'), 'ok');
            setSetup(false);
            setMsg($('msg'), '', '');
            return loadContext();
          });
        });
      }).catch(function (err) {
        setMsg($('setupMsg'), t('connFail').replace('%s', netErr(err)), 'err');
      }).then(function () { $('saveBtn').disabled = false; });
    });

    $('shareForm').addEventListener('submit', function (e) {
      e.preventDefault();
      var server = state.server;
      if (!server) {
        server = parseServer($('serverUrl').value);
        if (!server) {
          setSetup(true);
          setMsg($('setupMsg'), t('badServer'), 'err');
          $('serverUrl').focus();
          return;
        }
      }
      var raw = ($('url').value || '').trim();
      var normalized;
      try {
        if (!raw) throw new Error('empty');
        var s = raw;
        if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(s)) {
          if (s.indexOf(':') !== -1) throw new Error('scheme');
          s = 'https://' + s;
        }
        var u = new URL(s);
        if ((u.protocol !== 'http:' && u.protocol !== 'https:') || !u.hostname) throw new Error('scheme');
        normalized = s;
      } catch (err) {
        setMsg($('msg'), raw ? t('badUrl') : t('needUrl'), 'err');
        return;
      }
      var title = ($('title').value || '').trim().slice(0, 300);
      var device = ($('deviceName').value || '').trim().slice(0, 80) || state.device || defaultDevice();
      var perm = askPermission(server);
      $('shareBtn').disabled = true;
      setMsg($('msg'), t('sharing'), '');
      perm.then(function (granted) {
        if (!granted) {
          setMsg($('msg'), t('permDenied'), 'err');
          return;
        }
        if (!state.server) {
          return saveLocal(server, device).then(function () {
            $('serverUrl').value = server.origin;
            updateServerUi();
            setSetup(false);
            return loadContext();
          });
        }
        if (device !== state.device) {
          state.device = device;
          return call(api.storage.local, 'set', { deviceName: device }).catch(function () {});
        }
        return null;
      }).then(function () {
        if (!state.user) throw new Error(t('needUser'));
        var gid = state.groupId == null ? null : state.groupId;
        return requestJson(server.api + '/links', {
          method: 'POST',
          headers: headersForUser({ 'Content-Type': 'application/json' }),
          body: JSON.stringify({ url: normalized, title: title, device: device, group_id: gid })
        }).then(function (res) {
          if (!res.ok) throw new Error(apiErr(res));
          setMsg($('msg'), res.status === 200 ? t('already') : t('shared'), 'ok');
          setMsg($('contextMsg'), '', '');
          return loadLinks();
        });
      }).catch(function (err) {
        setMsg($('msg'), t('sendFail').replace('%s', netErr(err)), 'err');
      }).then(function () { $('shareBtn').disabled = false; });
    });

    $('refreshBtn').addEventListener('click', function () {
      if (!state.server) return;
      var perm = askPermission(state.server);
      perm.then(function (granted) {
        if (!granted) { setMsg($('msg'), t('permDenied'), 'err'); return; }
        if (state.user) state.storedUserId = state.user.id;
        return loadContext();
      });
    });
  }

  function init() {
    applyTexts();
    bind();
    renderGroupSelect();
    var storedPromise = call(api.storage.local, 'get', ['serverUrl', 'deviceName', 'userId', 'groupId'])
      .catch(function () { return {}; });
    Promise.all([storedPromise, getActiveTab()]).then(function (res) {
      var stored = res[0] || {};
      var tab = res[1];
      var device = stored.deviceName || defaultDevice();
      $('deviceName').value = device;
      state.device = device;
      state.storedUserId = stored.userId || null;
      state.storedGroupId = stored.groupId || '';
      var server = stored.serverUrl ? parseServer(stored.serverUrl) : null;
      fillFromTab(tab);
      if (server) {
        state.server = server;
        $('serverUrl').value = server.origin;
        updateServerUi();
        setSetup(false);
        return loadContext();
      }
      // first start: if the current tab is already a Lamplit page, offer its address
      if (tab && tab.url) {
        try {
          var u = new URL(tab.url);
          if ((u.protocol === 'http:' || u.protocol === 'https:') && isLamplitUrl(u)) {
            $('serverUrl').value = u.protocol + '//' + u.host;
          }
        } catch (e) { /* ignore */ }
      }
      $('openSite').removeAttribute('href');
      document.querySelector('.foot').classList.add('hidden');
      $('context').hidden = true;
      $('serverInfo').textContent = T.notConfigured;
      setSetup(true);
      renderEmpty(t('needServer'), false);
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
