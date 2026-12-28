"""The interface texts in Ukrainian, English and Russian, and the language of a request."""
from http.cookies import SimpleCookie

LANGS = [('uk', 'УКР'), ('en', 'EN'), ('ru', 'РУС')]
# id: (Ukrainian, English, Russian)
TEXT = {
    'links': ('Посилання', 'Links', 'Ссылки'),
    'search': ('Пошук посилань', 'Search links', 'Поиск ссылок'),
    'collection': ('Колекція', 'Collection', 'Коллекция'),
    'profiles': ('Профілі', 'Profiles', 'Профили'),
    'who': ('Хто це?', 'Who is this?', 'Кто это?'),
    'who_help': ('Оберіть користувача, щоб відкрити його колекцію. Паролів немає — як і в інших розділах Lamplit.',
                 'Pick a user to open their collection. There are no passwords, as in the other sections of Lamplit.',
                 'Выберите пользователя, чтобы открыть его коллекцию. Паролей нет — как и в других разделах Lamplit.'),
    'add_user': ('Додати користувача', 'Add a user', 'Добавить пользователя'),
    'user_name': ('Імʼя', 'Name', 'Имя'),
    'add': ('Додати посилання', 'Add a link', 'Добавить ссылку'),
    'url': ('Адреса', 'Address', 'Адрес'),
    'url_ph': ('https://...', 'https://...', 'https://...'),
    'title_ph': ('Назва (необовʼязково)', 'Title (optional)', 'Название (необязательно)'),
    'send': ('Поділитися', 'Share', 'Поделиться'),
    'empty': ('Посилань ще немає. Надішліть перше з розширення Chrome або Firefox чи додайте тут.',
              'No links yet. Send the first one from the Chrome or Firefox extension, or add it here.',
              'Ссылок пока нет. Отправьте первую из расширения Chrome или Firefox или добавьте здесь.'),
    'no_q': ('Нічого не знайдено.', 'Nothing found.', 'Ничего не найдено.'),
    'from': ('з', 'from', 'с'),
    'delete': ('Видалити', 'Delete', 'Удалить'),
    'added': ('Посилання додано', 'Link added', 'Ссылка добавлена'),
    'deleted': ('Посилання видалено', 'Link deleted', 'Ссылка удалена'),
    'moved': ('Посилання перенесено', 'Link moved', 'Ссылка перенесена'),
    'found': ('Знайдено: %d', 'Found: %d', 'Найдено: %d'),
    'count': ('Посилань: %d', 'Links: %d', 'Ссылок: %d'),
    'all': ('Усі', 'All', 'Все'),
    'no_group': ('Без групи', 'No group', 'Без группы'),
    'group': ('Група', 'Group', 'Группа'),
    'new_group': ('Нова група', 'New group', 'Новая группа'),
    'add_group': ('Створити', 'Create', 'Создать'),
    'rename_group': ('Перейменувати групу', 'Rename group', 'Переименовать группу'),
    'delete_group': ('Видалити групу', 'Delete group', 'Удалить группу'),
    'delete_group_note': ('Посилання з видаленої групи залишаться без групи.',
                          'Links of a deleted group stay without a group.',
                          'Ссылки удалённой группы останутся без группы.'),
    'confirm_delete_group': ('Видалити групу? Посилання залишаться.',
                             'Delete the group? Its links will remain.',
                             'Удалить группу? Ссылки останутся.'),
    'move': ('Перенести', 'Move', 'Перенести'),
    'save': ('Зберегти', 'Save', 'Сохранить'),
    'open': ('Відкрити', 'Open', 'Открыть'),
    'user_added': ('Користувача додано', 'User added', 'Пользователь добавлен'),
    'user_renamed': ('Імʼя змінено', 'Name changed', 'Имя изменено'),
    'user_deleted': ('Користувача видалено', 'User deleted', 'Пользователь удалён'),
    'group_added': ('Групу створено', 'Group created', 'Группа создана'),
    'group_renamed': ('Групу перейменовано', 'Group renamed', 'Группа переименована'),
    'group_deleted': ('Групу видалено', 'Group deleted', 'Группа удалена'),
    'delete_user_note': ('Видалення користувача прибирає його посилання й групи.',
                         'Deleting a user removes their links and groups.',
                         'Удаление пользователя убирает его ссылки и группы.'),
    'last_user_note': ('Потрібен принаймні один користувач.', 'At least one user is needed.',
                       'Нужен хотя бы один пользователь.'),
    'confirm_delete_user': ('Видалити користувача разом із його посиланнями й групами?',
                            'Delete the user together with their links and groups?',
                            'Удалить пользователя вместе с его ссылками и группами?'),
    'bad_url': ('Потрібна адреса http:// або https://', 'An http:// or https:// address is required',
                'Нужен адрес http:// или https://'),
    'bad_name': ('Вкажіть назву', 'A name is required', 'Укажите название'),
    'bad_request': ('Некоректні дані', 'Invalid data', 'Некорректные данные'),
    'duplicate_user': ('Користувач із таким імʼям уже є', 'A user with this name already exists',
                       'Пользователь с таким именем уже есть'),
    'duplicate_group': ('Група з такою назвою вже є', 'A group with this name already exists',
                        'Группа с таким названием уже есть'),
    'last_user': ('Не можна видалити останнього користувача', 'The last user cannot be deleted',
                  'Нельзя удалить последнего пользователя'),
    'not_found': ('Посилання не знайдено', 'Link not found', 'Ссылка не найдена'),
    'no_user': ('Користувача не знайдено', 'User not found', 'Пользователь не найден'),
    'group_not_found': ('Групу не знайдено', 'Group not found', 'Группа не найдена'),
    'save_fail': ('Не вдалося зберегти', 'Could not save', 'Не удалось сохранить'),
    'manage_groups': ('Групи', 'Groups', 'Группы'),
    'groups_title': ('Групи посилань', 'Link groups', 'Группы ссылок'),
    'groups_help': ('Групи належать поточному користувачу. Посилання видаленої групи залишаються без групи.',
                    'Groups belong to the current user. Links of a deleted group stay without a group.',
                    'Группы принадлежат текущему пользователю. Ссылки удалённой группы остаются без группы.'),
    'no_groups': ('Груп ще немає. Створіть першу групу нижче.', 'No groups yet. Create the first one below.',
                  'Групп пока нет. Создайте первую ниже.'),
    'open_group': ('Відкрити посилання групи', 'Open the group\'s links', 'Открыть ссылки группы'),
    'ext_title': ('Розширення для Chrome і Firefox', 'Extensions for Chrome and Firefox', 'Расширения для Chrome и Firefox'),
    'ext_sub': ('Надсилайте поточну вкладку в колекцію Lamplit одним дотиком і відкривайте її на будь-якому пристрої.',
                'Send the current tab to a Lamplit collection in one click and open it on any device.',
                'Отправляйте текущую вкладку в коллекцию Lamplit в один клик и открывайте её на любом устройстве.'),
    'ext_chrome': ('Chrome, Chromium, Edge', 'Chrome, Chromium, Edge', 'Chrome, Chromium, Edge'),
    'ext_firefox': ('Firefox', 'Firefox', 'Firefox'),
    'ext_download': ('Завантажити', 'Download', 'Скачать'),
    'ext_version': ('Версія %s', 'Version %s', 'Версия %s'),
    'ext_size': ('%s КБ', '%s KB', '%s КБ'),
    'ext_chrome_1': ('Завантажте архів .zip і розпакуйте його в будь-яку теку.',
                     'Download the .zip archive and unpack it into any folder.',
                     'Скачайте архив .zip и распакуйте его в любую папку.'),
    'ext_chrome_2': ('Відкрийте chrome://extensions і увімкніть «Режим розробника».',
                     'Open chrome://extensions and turn on Developer mode.',
                     'Откройте chrome://extensions и включите «Режим разработчика».'),
    'ext_chrome_3': ('Натисніть «Завантажити розпаковане» й оберіть розпаковану теку.',
                     'Press Load unpacked and choose the unpacked folder.',
                     'Нажмите «Загрузить распакованное» и выберите распакованную папку.'),
    'ext_chrome_4': ('Закріпіть «Lamplit Links» на панелі браузера й відкрийте його.',
                     'Pin Lamplit Links to the browser toolbar and open it.',
                     'Закрепите «Lamplit Links» на панели браузера и откройте его.'),
    'ext_firefox_1': ('Завантажте архів .xpi (це звичайний zip-архів).',
                      'Download the .xpi archive (a plain zip archive).',
                      'Скачайте архив .xpi (это обычный zip-архив).'),
    'ext_firefox_2': ('Відкрийте about:debugging#/runtime/this-firefox → «Завантажити тимчасовий додаток…».',
                      'Open about:debugging#/runtime/this-firefox → “Load Temporary Add-on…”.',
                      'Откройте about:debugging#/runtime/this-firefox → «Загрузить временное дополнение…».'),
    'ext_firefox_3': ('Оберіть manifest.json із розпакованої теки або сам архів .xpi.',
                      'Choose manifest.json from the unpacked folder or the .xpi archive itself.',
                      'Выберите manifest.json из распакованной папки или сам архив .xpi.'),
    'ext_firefox_4': ('Тимчасовий додаток живе до закриття Firefox. Для постійного встановлення потрібен підпис (addons.mozilla.org) або Firefox Developer Edition / ESR із xpinstall.signatures.required = false.',
                      'The temporary add-on lives until Firefox closes. A permanent install needs signing (addons.mozilla.org) or Firefox Developer Edition / ESR with xpinstall.signatures.required = false.',
                      'Временное дополнение живёт до закрытия Firefox. Для постоянной установки нужна подпись (addons.mozilla.org) или Firefox Developer Edition / ESR с xpinstall.signatures.required = false.'),
    'ext_after_title': ('Після встановлення', 'After installing', 'После установки'),
    'ext_after': ('Натисніть значок розширення, вкажіть адресу сервера й дозвольте доступ до нього. Оберіть колекцію та групу (їх можна створити кнопкою +) і натисніть «Поділитися вкладкою».',
                  'Click the extension icon, enter the server address and allow access to it. Choose the collection and group (both can be created with +) and press “Share current tab”.',
                  'Нажмите значок расширения, укажите адрес сервера и разрешите доступ к нему. Выберите коллекцию и группу (их можно создать кнопкой +) и нажмите «Поделиться вкладкой».'),
    'ext_server_label': ('Адреса сервера Lamplit:', 'Lamplit server address:', 'Адрес сервера Lamplit:'),
    'ext_note': ('Розширення працюють лише в домашній мережі; посилання зберігаються на вашому сервері.',
                 'The extensions work on the home network only; the links are stored on your server.',
                 'Расширения работают только в домашней сети; ссылки хранятся на вашем сервере.'),
    'ext_unavailable': ('Архів розширення не знайдено на сервері.', 'The extension archive is not available on the server.',
                        'Архив расширения не найден на сервере.'),
    'share_prefill': ('Посилання вже підставлене — оберіть колекцію й групу та натисніть «Поділитися».',
                      'The link is filled in — choose the collection and group and press “Share”.',
                      'Ссылка уже подставлена — выберите коллекцию и группу и нажмите «Поделиться».'),
    'mobile_title': ('Телефон (Chrome для Android)', 'Phone (Chrome for Android)', 'Телефон (Chrome для Android)'),
    'mobile_text': ('Chrome для Android не поддерживает расширения. Откройте Lamplit Links по https-адресу сервера (например, из меню Chrome → «Установить приложение» / «Добавить на главный экран»), и в системном меню «Поделиться» появится Lamplit Links: текущая ссылка откроется с уже подставленным адресом и названием. Без https (по IP в домашней сети) расширение не установится, но страница /links/ работает в браузере. В браузере Kiwi, который поддерживает расширения Chrome, можно загрузить тот же .zip.',
                   'Chrome for Android does not support extensions. Open Lamplit Links over the server\'s https address and install it from Chrome\'s menu (“Install app” / “Add to Home screen”); then the system share menu will offer Lamplit Links and open the page with the shared URL and title filled in. Without https (a plain LAN IP) the app cannot be installed, but the /links/ page works in the browser. In Kiwi Browser, which supports Chrome extensions, the same .zip can be loaded.',
                   'Chrome для Android не поддерживает расширения. Откройте Lamplit Links по https-адресу сервера (например, из меню Chrome → «Установить приложение» / «Добавить на главный экран»), и в системном меню «Поделиться» появится Lamplit Links: текущая ссылка откроется с уже подставленными адресом и названием. Без https (по IP в домашней сети) расширение не установится, но страница /links/ работает в браузере. В браузере Kiwi, который поддерживает расширения Chrome, можно загрузить тот же .zip.'),
    'ext_h': ('Обмін із Chrome і Firefox', 'Sharing with Chrome and Firefox', 'Обмен с Chrome и Firefox'),
    'ext_help': ('Розширення в теках chrome-extension/ і firefox-extension/ надсилають поточну вкладку в колекцію обраного користувача й показують останні посилання.',
                 'The extensions in chrome-extension/ and firefox-extension/ send the current tab to the chosen user\'s collection and list the latest links.',
                 'Расширения в папках chrome-extension/ и firefox-extension/ отправляют текущую вкладку в коллекцию выбранного пользователя и показывают последние ссылки.'),
    'lang': ('Мова', 'Language', 'Язык'),
}
LANG_IDX = dict((k, i) for i, (k, _) in enumerate(LANGS))
ERROR_KEYS = {
    'bad_url': 'bad_url', 'bad_name': 'bad_name', 'bad_request': 'bad_request',
    'duplicate_user': 'duplicate_user', 'duplicate_group': 'duplicate_group', 'last_user': 'last_user',
    'not_found': 'not_found', 'no_user': 'no_user', 'no_group': 'group_not_found', 'save_fail': 'save_fail',
}
ERROR_CODES = tuple(ERROR_KEYS)
OK_CODES = ('added', 'deleted', 'moved', 'user_added', 'user_renamed', 'user_deleted',
            'group_added', 'group_renamed', 'group_deleted')


def T(s, key):
    return TEXT[key][LANG_IDX.get(s.get('lg'), 0)]


def accept_lang(handler):
    """Initial language from the browser (uk / en / ru), Ukrainian otherwise."""
    for part in (handler.headers.get('Accept-Language') or '').lower().split(','):
        code = part.strip()[:2]
        if code in LANG_IDX:
            return code
    return 'uk'


def lang_of(handler, query=None):
    """Language from the ?l= switch (kept in the cookie ll), else the cookie, else the browser."""
    cookie = SimpleCookie()
    try:
        cookie.load(handler.headers.get('Cookie') or '')
    except Exception:
        pass
    picked = ''
    if query:
        picked = query.get('l', [''])[0]
        if picked not in LANG_IDX:
            picked = ''
    if not picked and 'll' in cookie and cookie['ll'].value in LANG_IDX:
        picked = cookie['ll'].value
    return picked or accept_lang(handler)
