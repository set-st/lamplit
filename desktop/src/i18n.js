/* The app's own words (the pages of the server have theirs): Ukrainian, English, Russian, by the system's language. */
'use strict';

const T = {
  movies: ['Фільми', 'Movies', 'Фильмы'],
  music: ['Музика', 'Music', 'Музыка'],
  books: ['Книги', 'Books', 'Книги'],
  tube: ['Tube', 'Tube', 'Tube'],
  links: ['Посилання', 'Links', 'Ссылки'],
  settings: ['Налаштування', 'Settings', 'Настройки'],
  server: ['Сервер', 'Server', 'Сервер'],
  server_help: ['Адреса вашого сервера, наприклад http://192.168.1.10:8080/',
    'The address of your server, for example http://192.168.1.10:8080/',
    'Адрес вашего сервера, например http://192.168.1.10:8080/'],
  save: ['Зберегти', 'Save', 'Сохранить'],
  save_anyway: ['Зберегти все одно', 'Save anyway', 'Сохранить всё равно'],
  saved: ['Збережено', 'Saved', 'Сохранено'],
  saved_as: ['Збережено як %s', 'Saved as %s', 'Сохранено как %s'],
  checking: ['Перевірка…', 'Checking…', 'Проверка…'],
  bad_url: ['Адреса має починатися з http:// або https://', 'The address must start with http:// or https://',
    'Адрес должен начинаться с http:// или https://'],
  check_down: ['Сервер не відповідає: %s', 'The server does not answer: %s', 'Сервер не отвечает: %s'],
  check_notours: ['За цією адресою не сервер Lamplit (%s). Перевірте адресу й порт, наприклад http://192.168.1.10:8080/',
    'This address is not a Lamplit server (%s). Check the address and the port, for example http://192.168.1.10:8080/',
    'По этому адресу не сервер Lamplit (%s). Проверьте адрес и порт, например http://192.168.1.10:8080/'],
  check_ssl: ['Сервер не відповідає по https. Спробуйте адресу з http://', 'The server does not answer over https. Try the address with http://',
    'Сервер не отвечает по https. Попробуйте адрес с http://'],
  tabs: ['Вкладки', 'Tabs', 'Вкладки'],
  not_running: ['не запущено на сервері', 'not running on the server', 'не запущено на сервере'],
  labels: ['Підписи під значками', 'Captions under the icons', 'Подписи под значками'],
  read_full: ['Читати книги на весь екран', 'Read books in full screen', 'Читать книги во весь экран'],
  read_full_help: ['Відкрита сторінка книги займає весь екран, без рамки вікна й панелі завдань. Вийти: F11, Esc або кнопка «Вийти» вгорі (без клавіатури — торкніться верхнього краю екрана); після закриття книги вікно повертається само.',
    'A book\'s page takes the whole screen, without the window frame and the taskbar. To leave: F11, Esc or the "Exit" button at the top (without a keyboard, touch the top edge of the screen); closing the book brings the window back.',
    'Открытая страница книги занимает весь экран, без рамки окна и панели задач. Выйти: F11, Esc или кнопка «Выйти» вверху (без клавиатуры — коснитесь верхнего края экрана); после закрытия книги окно возвращается само.'],
  fs_hint: ['На весь екран. Вийти: F11, Esc або кнопка (дотик до верхнього краю покаже її знову)',
    'Full screen. To leave: F11, Esc or the button (a touch at the top edge shows it again)',
    'Во весь экран. Выйти: F11, Esc или кнопка (касание верхнего края покажет её снова)'],
  fs_exit: ['Вийти', 'Exit', 'Выйти'],
  app: ['Додаток', 'App', 'Приложение'],
  ver_installed: ['Встановлено: %s', 'Installed: %s', 'Установлено: %s'],
  ver_server: ['На сервері: %s', 'On the server: %s', 'На сервере: %s'],
  ver_none: ['Сервер не пропонує збірку для цієї системи', 'The server offers no build for this system', 'Сервер не предлагает сборку для этой системы'],
  update_to: ['Оновити до %s', 'Update to %s', 'Обновить до %s'],
  reinstall: ['Встановити ще раз', 'Install again', 'Установить ещё раз'],
  downloading: ['Завантаження… %s', 'Downloading… %s', 'Загрузка… %s'],
  restart: ['Готово, перезапуск…', 'Done, restarting…', 'Готово, перезапуск…'],
  pkg_ready: ['Завантажено: %s\nВстановіть командою:\n%s', 'Downloaded: %s\nInstall it with:\n%s', 'Загружено: %s\nУстановите командой:\n%s'],
  dmg_ready: ['Образ відкрито: перетягніть Lamplit у «Програми», замінивши старий, і запустіть знову.',
    'The disk image is open: drag Lamplit into Applications, replacing the old one, and start it again.',
    'Образ открыт: перетащите Lamplit в «Программы», заменив старый, и запустите снова.'],
  open_folder: ['Відкрити теку', 'Open the folder', 'Открыть папку'],
  failed: ['Не вдалося: %s', 'Failed: %s', 'Не удалось: %s'],
  close: ['Закрити', 'Close', 'Закрыть'],
  load_error: ['Не вдається відкрити %s', 'Cannot open %s', 'Не удаётся открыть %s'],
  timeout: ['Сторінка не відкрилася за 30 секунд.', 'The page did not open in 30 seconds.', 'Страница не открылась за 30 секунд.'],
  ssl_error: ['Не вдалося захищене з\'єднання. Якщо на сервері немає https, вкажіть адресу з http://',
    'Secure connection failed. If the server has no https, use an address with http://',
    'Не удалось защищённое соединение. Если на сервере нет https, укажите адрес с http://'],
  retry: ['Повторити', 'Retry', 'Повторить'],
  cut: ['Вирізати', 'Cut', 'Вырезать'],
  copy: ['Копіювати', 'Copy', 'Копировать'],
  paste: ['Вставити', 'Paste', 'Вставить'],
  select_all: ['Виділити все', 'Select all', 'Выделить всё'],
  copy_link: ['Копіювати посилання', 'Copy the link', 'Копировать ссылку'],
  open_browser: ['Відкрити в браузері', 'Open in the browser', 'Открыть в браузере'],
  back: ['Назад', 'Back', 'Назад'],
  forward: ['Вперед', 'Forward', 'Вперёд'],
  reload: ['Оновити', 'Reload', 'Обновить'],
  keys: ['Клавіші: F11 — на весь екран (Esc — вийти), Ctrl+1…4 — вкладки, Alt+← — назад, Ctrl+R — оновити сторінку, Ctrl+, — налаштування.',
    'Keys: F11 — full screen (Esc to leave), Ctrl+1…5 — tabs, Alt+← — back, Ctrl+R — reload the page, Ctrl+, — settings.',
    'Клавиши: F11 — на весь экран (Esc — выйти), Ctrl+1…4 — вкладки, Alt+← — назад, Ctrl+R — обновить страницу, Ctrl+, — настройки.'],
};

let lang = 1;

function setLocale(loc) {
  const l = (loc || '').toLowerCase();
  lang = l.startsWith('uk') ? 0 : l.startsWith('ru') || l.startsWith('be') ? 2 : 1;
}

function t(key, ...args) {
  let s = (T[key] || [key, key, key])[lang];
  for (const a of args) s = s.replace('%s', a);
  return s;
}

function all() {
  const o = {};
  for (const k of Object.keys(T)) o[k] = T[k][lang];
  return o;
}

module.exports = { setLocale, t, all };
