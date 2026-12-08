"""Local movie and TV library for any browser (down to iOS 8 Safari): folders with preview frames,
direct play when the browser can, on-demand HLS transcoding otherwise, and "open in an external player"."""
import gzip, json, os, random, re, shutil, signal, subprocess, sys, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import colls, lib, meta, people, play, seasons

P = '/movies/'
PORT = int(os.environ.get('PORT', '8096'))
HERE = os.path.dirname(os.path.abspath(__file__))

# ================================================================ texts
TEXT = {
    'app': ('Фільми', 'Movies', 'Фильмы'),
    'home': ('Головна', 'Home', 'Главная'),
    'files': ('Файли', 'Files', 'Файлы'),
    'settings': ('Налаштування', 'Settings', 'Настройки'),
    'search': ('Пошук', 'Search', 'Поиск'),
    'continue': ('Продовжити перегляд', 'Continue watching', 'Продолжить просмотр'),
    'new': ('Нові файли', 'Recently added', 'Новые файлы'),
    'trs_h': ('Зараз перекодовується', 'Being transcoded now', 'Сейчас перекодируется'),
    'folders': ('Папки', 'Folders', 'Папки'),
    'files': ('Відео', 'Videos', 'Видео'),
    'more': ('Показати ще', 'Show more', 'Показать ещё'),
    'sources': ('Папки-джерела', 'Source folders', 'Папки-источники'),
    'src_ok': ('доступна', 'available', 'доступна'),
    'src_down': ('недоступна або порожня: файли й прев\u02bcю збережено до її повернення', 'unavailable or empty: its files and previews are kept until it is back',
                 'недоступна или пуста: файлы и превью сохранены до её возвращения'),
    'src_add': ('Додати папку', 'Add a folder', 'Добавить папку'),
    'src_name': ('Назва в бібліотеці (не змінюється потім: від неї залежать позиції)', 'Name in the library (cannot be changed later: positions depend on it)',
                 'Название в библиотеке (потом не меняется: от него зависят позиции)'),
    'src_use': ('Додати як джерело', 'Add as a source', 'Добавить как источник'),
    'src_del_q': ('Прибрати джерело «%s» з бібліотеки? Файли на диску не чіпаються', 'Remove the source "%s" from the library? Files on the disk are not touched',
                  'Убрать источник «%s» из библиотеки? Файлы на диске не трогаются'),
    'exclude': ('Не сканувати', 'Do not scan', 'Не сканировать'),
    'exclude_help': ('По одному на рядок: шлях від назви джерела (tower_video/appdata) або просто назва папки, яка пропускається всюди.',
                     'One per line: a path starting with the source name (tower_video/appdata) or a bare folder name skipped everywhere.',
                     'По одному в строке: путь от названия источника (tower_video/appdata) или просто имя папки, пропускаемой везде.'),
    'rebuild': ('Повна перебудова', 'Full rebuild', 'Полная перестройка'),
    'rebuild_q': ('Заново проаналізувати всі файли й зробити всі прев\u02bcю? Це займе кілька годин.', 'Analyse all files and make all previews again? This takes a few hours.',
                  'Заново проанализировать все файлы и сделать все превью? Это займёт несколько часов.'),
    'rescan_help': ('«Пересканувати» шукає нові, змінені й видалені файли та очищає кеш перекодування й субтитрів. «Повна перебудова» ще й робить заново аналіз і всі прев\u02bcю.',
                    '"Rescan" looks for new, changed and deleted files and clears the transcoding and subtitle caches. "Full rebuild" also redoes the analysis and all previews.',
                    '«Пересканировать» ищет новые, изменённые и удалённые файлы и очищает кеш перекодирования и субтитров. «Полная перестройка» ещё и заново делает анализ и все превью.'),
    'rescan_started': ('Сканування запущено', 'Scanning started', 'Сканирование запущено'),
    'cache_change': ('Змінити папку', 'Change the folder', 'Сменить папку'),
    'cache_default': ('Повернути стандартну', 'Back to the default', 'Вернуть стандартную'),
    'cache_use': ('Використовувати цю папку', 'Use this folder', 'Использовать эту папку'),
    'cache_help': ('Тут зберігатимуться перекодовані сегменти. Старий кеш буде видалено. Найкраще — локальний диск: мережева тека ділить канал із читанням самого фільму.',
                   'Transcoded segments will be stored here. The old cache is deleted. A local disk is best: a network share shares its link with reading the movie itself.',
                   'Здесь будут храниться перекодированные сегменты. Старый кеш будет удалён. Лучше всего локальный диск: сетевая папка делит канал с чтением самого фильма.'),
    'cache_gb': ('Обмеження', 'Limit', 'Ограничение'),
    'cache_days': ('днів зберігання', 'days to keep', 'дней хранения'),
    'not_writable': ('немає права запису', 'not writable', 'нет права записи'),
    'bad_path': ('Недопустима папка', 'Folder not allowed', 'Недопустимая папка'),
    'bad_name': ('Назва порожня, зайнята або містить недопустимі символи', 'The name is empty, taken or has characters that are not allowed',
                 'Название пустое, занято или содержит недопустимые символы'),
    'bad_value': ('Неправильне число', 'Not a number', 'Неверное число'),
    'saved': ('Збережено', 'Saved', 'Сохранено'),
    'catalog': ('Каталог', 'Catalogue', 'Каталог'),
    'app_h': ('Додаток для Android і Android TV', 'App for Android and Android TV', 'Приложение для Android и Android TV'),
    'app_dl': ('Завантажити APK', 'Download the APK', 'Скачать APK'),
    'app_help': ('Відкрийте цю адресу на телевізорі чи телефоні (на Google TV — у застосунку Downloader) і встановіть файл; '
                 'під час першого запуску вкажіть адресу цієї сторінки «Фільми».',
                 'Open this address on the TV or phone (on Google TV in the Downloader app) and install the file; '
                 'on the first start enter the address of this Movies page.',
                 'Откройте этот адрес на телевизоре или телефоне (на Google TV — в приложении Downloader) и установите файл; '
                 'при первом запуске укажите адрес этой страницы «Фильмы».'),
    'app_ver': ('версія', 'version', 'версия'),
    'app_inst': ('у цьому додатку', 'in this app', 'в этом приложении'),
    'app_upd': ('Оновити додаток', 'Update the app', 'Обновить приложение'),
    'app_reinst': ('Встановити ще раз', 'Install again', 'Установить ещё раз'),
    'app_wait': ('Завантаження…', 'Downloading…', 'Загрузка…'),
    'app_set': ('Адреса сервера в додатку', 'Server address in the app', 'Адрес сервера в приложении'),
    'resume': ('&#9654; Продовжити з', '&#9654; Resume from', '&#9654; Продолжить с'),
    'fan_h': ('Постери на картках папок (профіль «%s»)', 'Posters on folder cards (profile "%s")', 'Постеры на карточках папок (профиль «%s»)'),
    'fan_n': ('Скільки постерів показувати (0–15; 0 — без постерів)', 'How many posters to show (0–15; 0 — none)',
              'Сколько постеров показывать (0–15; 0 — без постеров)'),
    'fan_deg': ('Розворот віяла, градусів між крайніми (0–60)', 'Fan spread, degrees between the outer cards (0–60)',
                'Разворот веера, градусов между крайними (0–60)'),
    'fan_ord': ('Які й у якому порядку', 'Which ones and in what order', 'Какие и в каком порядке'),
    'fan_new': ('Найновіші першими', 'Newest first', 'Сначала новые'),
    'fan_rnd': ('Випадкові, щоразу інші', 'Random, different every time', 'Случайные, каждый раз другие'),
    'fan_help': ('Що більше постерів, то щільніше вони лягають. Якщо їх понад 6, вони йдуть рівним рядом на всю ширину картки без кадрів позаду.',
                 'The more posters, the tighter they lie. Over 6, they go in a straight row across the whole card with no frames behind.',
                 'Чем больше постеров, тем плотнее они ложатся. Если их больше 6, они идут ровным рядом во всю ширину карточки без кадров сзади.'),
    'art': ('Постер і фон', 'Poster and backdrop', 'Постер и фон'),
    'art_none': ('Немає. Вони беруться з TMDB, коли вибрати результат пошуку.', 'None. They come from TMDB when you pick a search result.',
                 'Нет. Они берутся с TMDB, когда выбрать результат поиска.'),
    'art_rm': ('Прибрати', 'Remove', 'Убрать'),
    'tails': ('Залишки видалених файлів', 'Leftovers of removed files', 'Остатки удалённых файлов'),
    'tails_help': ('Дані файлів, яких уже немає в бібліотеці (видалені чи виключені зі сканування). Файли недоступного джерела сюди не потрапляють. '
                   'Залишки старші за %d днів видаляються самі після сканування; можна видалити й зараз.',
                   'Data of files that are no longer in the library (deleted or excluded from scanning). Files of an unavailable source are not counted. '
                   'Leftovers older than %d days are removed by themselves after a scan; you can remove them now as well.',
                   'Данные файлов, которых уже нет в библиотеке (удалены или исключены из сканирования). Файлы недоступного источника сюда не попадают. '
                   'Остатки старше %d дней удаляются сами после сканирования; можно удалить и сейчас.'),
    't_meta': ('описів', 'descriptions', 'описаний'),
    't_pos': ('позицій перегляду', 'watch positions', 'позиций просмотра'),
    't_segs': ('кешу перекодування', 'transcode cache', 'кеша перекодирования'),
    't_subs': ('субтитрів', 'subtitles', 'субтитров'),
    't_art': ('зайвих постерів і фонів', 'unused posters and backdrops', 'лишних постеров и фонов'),
    't_none': ('Залишків немає.', 'No leftovers.', 'Остатков нет.'),
    't_oldest': ('найстаріший: %s', 'oldest: %s', 'самый старый: %s'),
    't_clean': ('Видалити залишки', 'Remove leftovers', 'Удалить остатки'),
    't_clean_q': ('Видалити дані файлів, яких уже немає в бібліотеці? Якщо файл повернеться, його опис і позиції доведеться заповнити знову.',
                  'Remove the data of files that are no longer in the library? If a file comes back, its description and positions are gone.',
                  'Удалить данные файлов, которых уже нет в библиотеке? Если файл вернётся, его описание и позиции придётся заполнить снова.'),
    't_done': ('Видалено залишків: %d', 'Leftovers removed: %d', 'Удалено остатков: %d'),
    'years': ('Роки', 'Years', 'Годы'),
    'c_all': ('Усе', 'All', 'Все'),
    'c_movies': ('Фільми', 'Movies', 'Фильмы'),
    'c_series': ('Серіали', 'Series', 'Сериалы'),
    'c_any_genre': ('Усі жанри', 'All genres', 'Все жанры'),
    'c_any_year': ('Усі роки', 'All years', 'Все годы'),
    'c_any_w': ('Переглянуті й ні', 'Watched or not', 'Просмотренные и нет'),
    'c_unw': ('Не переглянуті', 'Not watched', 'Не просмотренные'),
    'c_w': ('Переглянуті', 'Watched', 'Просмотренные'),
    's_title': ('За назвою', 'By title', 'По названию'),
    's_year_d': ('Спершу новіші за роком', 'Newest year first', 'Сначала новые по году'),
    's_year_a': ('Спершу старіші за роком', 'Oldest year first', 'Сначала старые по году'),
    's_added': ('Нещодавно додані', 'Recently added', 'Недавно добавленные'),
    's_count': ('За кількістю відео', 'By number of videos', 'По количеству видео'),
    's_name': ('За ім\u02bcям', 'By name', 'По имени'),
    'c_find': ('Назва, жанр, актор…', 'Title, genre, actor…', 'Название, жанр, актёр…'),
    'c_found': ('Знайдено: %d', 'Found: %d', 'Найдено: %d'),
    'c_reset': ('Скинути фільтри', 'Reset filters', 'Сбросить фильтры'),
    'c_empty': ('Опису ще немає в жодного відео. Відкрийте відео й натисніть «Редагувати опис».',
                'No video has a description yet. Open a video and press "Edit description".',
                'Описания ещё нет ни у одного видео. Откройте видео и нажмите «Редактировать описание».'),
    'r_any': ('Усі ролі', 'All roles', 'Все роли'),
    'r_cast': ('Актори', 'Actors', 'Актёры'),
    'r_dir': ('Режисери й автори', 'Directors and creators', 'Режиссёры и авторы'),
    'as_cast': ('актор', 'actor', 'актёр'),
    'tr_edit': ('Виправити переклад', 'Correct the translation', 'Исправить перевод'),
    'tr_roles': ('Імена персонажів', 'Character names', 'Имена персонажей'),
    'tr_roles_help': ('Ліворуч — як у TMDB. Переклад імені спільний для всіх акторів і фільмів, де воно трапляється. Порожнє поле — показувати оригінал.',
                      'On the left as TMDB has it. A name’s translation is shared by every actor and movie it appears in. Empty: show the original.',
                      'Слева — как в TMDB. Перевод имени общий для всех актёров и фильмов, где оно встречается. Пустое поле — показывать оригинал.'),
    'tr_bio': ('Біографія (переклад)', 'Biography (translation)', 'Биография (перевод)'),
    'tr_bio_help': ('Порожнє поле — показувати оригінал із кнопкою «Перекласти».', 'Empty: show the original with the “Translate” button.',
                    'Пустое поле — показывать оригинал с кнопкой «Перевести».'),
    'as_role': ('роль: %s', 'as %s', 'роль: %s'),
    'creator': ('автор', 'creator', 'автор'),
    'as_dir': ('режисер', 'director', 'режиссёр'),
    'edit_meta': ('Редагувати опис', 'Edit description', 'Редактировать описание'),
    'meta_h': ('Опис відео', 'Video description', 'Описание видео'),
    'k_movie': ('Фільм', 'Movie', 'Фильм'),
    'k_tv': ('Серія серіалу', 'TV episode', 'Серия сериала'),
    'f_kind': ('Тип', 'Type', 'Тип'),
    'f_title': ('Назва', 'Title', 'Название'),
    'f_otitle': ('Оригінальна назва', 'Original title', 'Оригинальное название'),
    'f_year': ('Рік', 'Year', 'Год'),
    'f_genres': ('Жанри (через кому)', 'Genres (comma separated)', 'Жанры (через запятую)'),
    'f_overview': ('Опис', 'Overview', 'Описание'),
    'f_show': ('Назва серіалу', 'Series title', 'Название сериала'),
    'f_season': ('Сезон', 'Season', 'Сезон'),
    'f_episode': ('Серія', 'Episode', 'Серия'),
    'f_ep_title': ('Назва серії', 'Episode title', 'Название серии'),
    'f_directors': ('Режисери чи автори (через кому)', 'Directors or creators (comma separated)', 'Режиссёры или авторы (через запятую)'),
    'f_cast': ('Акторський склад: по одному в рядку, «Ім\u02bcя — роль»', 'Cast: one per line, "Name — role"', 'Актёры: по одному в строке, «Имя — роль»'),
    'tmdb_h': ('Пошук на TMDB', 'Search TMDB', 'Поиск на TMDB'),
    'tmdb_find': ('Шукати на TMDB', 'Search TMDB', 'Искать на TMDB'),
    'tmdb_nokey': ('Щоб шукати на TMDB, додайте ключ API в налаштуваннях.', 'To search TMDB, add an API key in Settings.',
                   'Чтобы искать на TMDB, добавьте ключ API в настройках.'),
    'tmdb_none': ('Нічого не знайдено. Спробуйте іншу назву чи без року.', 'Nothing found. Try another title or no year.',
                  'Ничего не найдено. Попробуйте другое название или без года.'),
    'tmdb_pick': ('Оберіть результат: поля нижче заповняться, перевірте їх і збережіть.', 'Pick a result: the fields below are filled in, check them and save.',
                  'Выберите результат: поля ниже заполнятся, проверьте их и сохраните.'),
    'tmdb_filled': ('Заповнено з TMDB. Перевірте й збережіть.', 'Filled in from TMDB. Check and save.', 'Заполнено с TMDB. Проверьте и сохраните.'),
    'tmdb_err': ('Помилка TMDB', 'TMDB error', 'Ошибка TMDB'),
    'parts_all': ('Застосувати до всіх частин фільму в папці (%d файлів)', 'Apply to all parts of the movie in the folder (%d files)',
                  'Применить ко всем частям фильма в папке (%d файлов)'),
    'parts': ('Частини', 'Parts', 'Части'),
    'version': ('Версія', 'Version', 'Версия'),
    'n_vers': ('версій: %d', 'versions: %d', 'версий: %d'),
    'n_parts': ('частин: %d', 'parts: %d', 'частей: %d'),
    'series_all': ('Застосувати й до інших серій цього серіалу в папці (сезон і серія з імен файлів, назви серій з TMDB)',
                   'Apply to the other episodes of this series in the folder too (season and episode from file names, episode titles from TMDB)',
                   'Применить и к другим сериям этого сериала в папке (сезон и серия из имён файлов, названия серий с TMDB)'),
    'meta_saved_p': ('Опис збережено; оновлено інших частин: %d', 'Description saved; other parts updated: %d', 'Описание сохранено; обновлено других частей: %d'),
    'meta_saved_n': ('Опис збережено; оновлено інших серій: %d', 'Description saved; other episodes updated: %d', 'Описание сохранено; обновлено других серий: %d'),
    'meta_del': ('Видалити опис', 'Delete description', 'Удалить описание'),
    'meta_del_q': ('Видалити опис цього відео? Файл не чіпається.', 'Delete the description of this video? The file stays.',
                   'Удалить описание этого видео? Файл не трогается.'),
    'cast': ('У ролях', 'Cast', 'В ролях'),
    'directors': ('Режисер', 'Director', 'Режиссёр'),
    'creators': ('Автори', 'Created by', 'Авторы'),
    'genres': ('Жанри', 'Genres', 'Жанры'),
    'series': ('Серіал', 'Series', 'Сериал'),
    'people': ('Люди', 'People', 'Люди'),
    'cancel': ('Скасувати', 'Cancel', 'Отмена'),
    'n_eps': ('серій: %d', 'episodes: %d', 'серий: %d'),
    'deepl_key': ('Ключ DeepL API (переклад біографій)', 'DeepL API key (translating biographies)', 'Ключ DeepL API (перевод биографий)'),
    'deepl_help': ('Необовʼязково. Безкоштовний ключ: deepl.com/pro-api → DeepL API Free, потім «API Keys» в обліковому записі. З ключем «Перекласти» йде через DeepL, без нього чи коли ліміт вичерпано — через Google.',
                   'Optional. A free key: deepl.com/pro-api → DeepL API Free, then “API Keys” in the account. With a key “Translate” goes through DeepL, without one or when its limit is used up, through Google.',
                   'Необязательно. Бесплатный ключ: deepl.com/pro-api → DeepL API Free, затем «API Keys» в учётной записи. С ключом «Перевести» идёт через DeepL, без него или когда лимит исчерпан — через Google.'),
    'deepl_ok': ('Ключ DeepL працює: використано %d з %d символів цього місяця.', 'The DeepL key works: %d of %d characters used this month.', 'Ключ DeepL работает: использовано %d из %d символов в этом месяце.'),
    'deepl_bad': ('Ключ DeepL не працює: %s', 'The DeepL key does not work: %s', 'Ключ DeepL не работает: %s'),
    'tmdb_key': ('Ключ TMDB API', 'TMDB API key', 'Ключ TMDB API'),
    'tmdb_help': ('Потрібен лише для кнопки «Шукати на TMDB» у формі опису відео; без нього описи можна вводити вручну. '
                  'Як отримати ключ (безкоштовно): <a href="https://developer.themoviedb.org/docs/getting-started" target="_blank" rel="noopener">developer.themoviedb.org/docs/getting-started</a>. '
                  'Підходить «API Key» або «API Read Access Token».',
                  'Only needed for the "Search TMDB" button in the video description form; without it descriptions can be typed in by hand. '
                  'How to get a key (free): <a href="https://developer.themoviedb.org/docs/getting-started" target="_blank" rel="noopener">developer.themoviedb.org/docs/getting-started</a>. '
                  'Either the "API Key" or the "API Read Access Token" works.',
                  'Нужен только для кнопки «Искать на TMDB» в форме описания видео; без него описания можно вводить вручную. '
                  'Как получить ключ (бесплатно): <a href="https://developer.themoviedb.org/docs/getting-started" target="_blank" rel="noopener">developer.themoviedb.org/docs/getting-started</a>. '
                  'Подходит «API Key» или «API Read Access Token».'),
    'tmdb_note': ('Цей продукт використовує TMDB API, але не схвалений і не сертифікований TMDB.',
                  'This product uses the TMDB API but is not endorsed or certified by TMDB.',
                  'Этот продукт использует TMDB API, но не одобрен и не сертифицирован TMDB.'),
    'key_ok': ('Ключ збережено й він працює', 'Key saved, it works', 'Ключ сохранён и работает'),
    'key_bad': ('Ключ збережено, але TMDB його не приймає: %s', 'Key saved, but TMDB does not accept it: %s', 'Ключ сохранён, но TMDB его не принимает: %s'),
    'key_none': ('Ключ видалено', 'Key removed', 'Ключ удалён'),
    'th_other': ('Інше прев\u02bcю', 'Another preview', 'Другое превью'),
    'th_here': ('Прев\u02bcю з цього кадру', 'Preview from this frame', 'Превью из этого кадра'),
    'th_pick': ('Вибрати прев\u02bcю…', 'Choose preview…', 'Выбрать превью…'),
    'th_pick_h': ('Оберіть кадр для прев\u02bcю', 'Pick a frame for the preview', 'Выберите кадр для превью'),
    'th_more': ('Інші кадри', 'Other frames', 'Другие кадры'),
    'th_wait': ('Кадри готуються…', 'Grabbing frames…', 'Кадры готовятся…'),
    'th_done': ('Прев\u02bcю оновлено', 'Preview updated', 'Превью обновлено'),
    'empty': ('Тут порожньо', 'Nothing here', 'Здесь пусто'),
    'nores': ('Нічого не знайдено', 'Nothing found', 'Ничего не найдено'),
    'scanning': ('Бібліотека сканується, список з’являтиметься поступово…', 'The library is being scanned; items will appear gradually…',
                 'Библиотека сканируется, список будет появляться постепенно…'),
    'quality': ('Якість', 'Quality', 'Качество'),
    'orig': ('Оригінал', 'Original', 'Оригинал'),
    'orig_no': ('Оригінал (браузер може не відтворити)', 'Original (the browser may not play it)', 'Оригинал (браузер может не воспроизвести)'),
    'audio': ('Звук', 'Audio', 'Звук'),
    'subs': ('Субтитри', 'Subtitles', 'Субтитры'),
    'off': ('Вимк.', 'Off', 'Выкл.'),
    'ext_cmp': ('У плеєрі (сумісно)', 'In a player (compatible)', 'В плеере (совместимо)'),
    'ext_cmp_t': ('Потік, перекодований сервером (H.264 + AAC), для плеєрів, що не відтворюють оригінал (наприклад, звук Dolby)',
                  'A stream transcoded by the server (H.264 + AAC) for players that cannot play the original (Dolby audio, for example)',
                  'Поток, перекодированный сервером (H.264 + AAC), для плееров, которые не воспроизводят оригинал (например, звук Dolby)'),
    'ext_player': ('Відкрити в плеєрі', 'Open in a player', 'Открыть в плеере'),
    'vlc': ('VLC', 'VLC', 'VLC'),
    'link': ('Посилання', 'Link', 'Ссылка'),
    'download': ('Завантажити', 'Download', 'Скачать'),
    'copy_hint': ('Скопіюйте посилання й відкрийте його в плеєрі:', 'Copy the link and open it in a player:', 'Скопируйте ссылку и откройте её в плеере:'),
    'prep': ('Готую відео…', 'Preparing video…', 'Готовлю видео…'),
    'loading': ('Завантаження…', 'Loading…', 'Загрузка…'),
    'err': ('Не вдалося відтворити', 'Playback failed', 'Не удалось воспроизвести'),
    'orig_fail': ('Браузер не відтворює оригінал, вмикаю перекодування…', 'The browser cannot play the original, switching to transcoding…',
                  'Браузер не воспроизводит оригинал, включаю перекодирование…'),
    'retry': ('Спробувати ще', 'Retry', 'Повторить'),
    'autoplay': ('Автовідтворення', 'Autoplay', 'Автовоспроизведение'),
    'prev': ('Попереднє', 'Previous', 'Предыдущее'),
    'next': ('Наступне', 'Next', 'Следующее'),
    'watched': ('Переглянуто', 'Watched', 'Просмотрено'),
    'mark_w': ('Позначити переглянутим', 'Mark as watched', 'Отметить просмотренным'),
    'mark_u': ('Позначити непереглянутим', 'Mark as unwatched', 'Отметить непросмотренным'),
    'file': ('Файл', 'File', 'Файл'),
    'files_c': ('Файли', 'Files', 'Файлы'),
    'copies_t': ('Кілька копій: %d', 'Several copies: %d', 'Несколько копий: %d'),
    'now_t': ('зараз', 'playing', 'сейчас'),
    'part_t': ('частина %d', 'part %d', 'часть %d'),
    'lang': ('Мова', 'Language', 'Язык'),
    'defq': ('Якість за замовчуванням', 'Default quality', 'Качество по умолчанию'),
    'th_l': ('Оформлення поля пошуку', 'Search field look', 'Оформление поля поиска'),
    'th_auto': ('За порою року й святами (зараз: %s)', 'By season and holidays (now: %s)', 'По времени года и праздникам (сейчас: %s)'),
    'th_off': ('Без оформлення', 'Plain', 'Без оформления'),
    'th_newyear': ('Новий рік і Різдво', 'New Year and Christmas', 'Новый год и Рождество'),
    'th_valentine': ('День закоханих', "Valentine's Day", 'День влюблённых'),
    'th_women': ('8 березня', "Women's Day", '8 марта'),
    'th_easter': ('Великдень', 'Easter', 'Пасха'),
    'th_fools': ('1 квітня', "April Fools' Day", '1 апреля'),
    'th_halloween': ('Гелловін', 'Halloween', 'Хэллоуин'),
    'th_ukraine': ('Державні свята України', 'Ukrainian state holidays', 'Государственные праздники Украины'),
    'th_bday': ('День народження профілю', "The profile's birthday", 'День рождения профиля'),
    'th_winter': ('Зима', 'Winter', 'Зима'),
    'bday_l': ('День народження', 'Birthday', 'День рождения'),
    'shelf_newyear': ('На свята', 'For the holidays', 'На праздники'),
    'shelf_halloween': ('Страшне на Гелловін', 'Scary for Halloween', 'Страшное на Хэллоуин'),
    'shelf_valentine': ('Романтичне', 'Something romantic', 'Романтичное'),
    'th_spring': ('Весна', 'Spring', 'Весна'),
    'th_summer': ('Літо', 'Summer', 'Лето'),
    'th_autumn': ('Осінь', 'Autumn', 'Осень'),
    'auto': ('Авто: оригінал, якщо браузер уміє, інакше під екран', 'Auto: original if the browser can, else to fit the screen',
             'Авто: оригинал, если браузер умеет, иначе под экран'),
    'save': ('Зберегти', 'Save', 'Сохранить'),
    'library': ('Бібліотека', 'Library', 'Библиотека'),
    'rescan': ('Пересканувати', 'Rescan', 'Пересканировать'),
    'lib_stat': ('Файлів: %d · папок: %d · превʼю: %d', 'Files: %d · folders: %d · previews: %d', 'Файлов: %d · папок: %d · превью: %d'),
    'last_scan': ('Останнє сканування', 'Last scan', 'Последнее сканирование'),
    'cache': ('Кеш перекодування', 'Transcoding cache', 'Кеш перекодирования'),
    'clear': ('Очистити', 'Clear', 'Очистить'),
    'encoder': ('Кодування', 'Encoder', 'Кодирование'),
    'gpu': ('відеокарта (VA-API)', 'graphics (VA-API)', 'видеокарта (VA-API)'),
    'cpu': ('процесор (x264)', 'processor (x264)', 'процессор (x264)'),
    'act': ('Фонові завдання', 'Background tasks', 'Фоновые задачи'),
    'act_none': ('Зараз нічого не відбувається.', 'Nothing is running now.', 'Сейчас ничего не происходит.'),
    'act_scan': ('Пошук файлів', 'Looking for files', 'Поиск файлов'),
    'act_probe': ('Аналіз файлів', 'Reading file info', 'Анализ файлов'),
    'act_thumb': ('Підбір кадрів для превʼю', 'Picking preview frames', 'Подбор кадров для превью'),
    'act_tr': ('Перекодування', 'Transcoding', 'Перекодирование'),
    'act_paused': ('пауза: попереду глядача', 'paused: ahead of the viewer', 'пауза: впереди зрителя'),
    'act_closes': ('глядач не дивиться, закриється через %s', 'nobody is watching, stops in %s', 'зритель не смотрит, закроется через %s'),
    'left': ('залишилось', 'left', 'осталось'),
    'found': ('знайдено', 'found', 'найдено'),
    'who': ('Хто дивиться?', 'Who is watching?', 'Кто смотрит?'),
    'manage': ('Керувати профілями', 'Manage profiles', 'Управлять профилями'),
    'add': ('Додати', 'Add', 'Добавить'),
    'name': ('Імʼя', 'Name', 'Имя'),
    'delete': ('Видалити', 'Delete', 'Удалить'),
    'done': ('Готово', 'Done', 'Готово'),
    'viewer': ('Глядач', 'Viewer', 'Зритель'),
    'units': ('с|хв|год|дн', 's|min|h|d', 'с|мин|ч|дн'),
    'colls': ('Колекції', 'Collections', 'Коллекции'),
    'k_franchise': ('Франшиза', 'Franchise', 'Франшиза'),
    'k_theme': ('Добірка', 'Theme', 'Подборка'),
    'colls_franchise': ('Франшизи', 'Franchises', 'Франшизы'),
    'colls_theme': ('Добірки', 'Themes', 'Подборки'),
    'coll_new': ('Назва нової колекції', 'New collection name', 'Название новой коллекции'),
    'coll_create': ('Створити', 'Create', 'Создать'),
    'coll_none': ('Колекцій ще немає. Створіть першу тут або на сторінці фільму кнопкою «До колекції».',
                  'No collections yet. Create one here or on a movie page with “Add to collection”.',
                  'Коллекций пока нет. Создайте первую здесь или на странице фильма кнопкой «В коллекцию».'),
    'coll_add': ('До колекції', 'Add to collection', 'В коллекцию'),
    'coll_pick_new': ('— нова колекція —', '— a new collection —', '— новая коллекция —'),
    'coll_new_short': ('назва нової', 'new one’s name', 'название новой'),
    'coll_edit': ('Змінити', 'Edit', 'Изменить'),
    'coll_empty': ('У колекції поки нічого немає. Натисніть «Змінити», щоб додати фільми.',
                   'The collection is empty. Press “Edit” to add videos.', 'В коллекции пока ничего нет. Нажмите «Изменить», чтобы добавить фильмы.'),
    'coll_del_q': ('Видалити колекцію? Самі фільми залишаться.', 'Delete the collection? The videos themselves stay.',
                   'Удалить коллекцию? Сами фильмы останутся.'),
    'coll_rm': ('Прибрати', 'Remove', 'Убрать'),
    'coll_in_it': ('У колекції', 'In the collection', 'В коллекции'),
    'coll_gone': ('Немає в бібліотеці', 'Not in the library', 'Нет в библиотеке'),
    'coll_gone_s': ('файлу вже немає', 'the file is gone', 'файла уже нет'),
    'coll_gone_n': ('немає: %d', 'missing: %d', 'нет: %d'),
    'coll_find': ('Додати: пошук за назвою, роком, жанром', 'Add: search by title, year, genre', 'Добавить: поиск по названию, году, жанру'),
    'coll_tmdb': ('Знайти частини в TMDB', 'Find the parts on TMDB', 'Найти части в TMDB'),
    'coll_tmdb_mv': ('Уся франшиза з TMDB', 'The whole franchise from TMDB', 'Вся франшиза из TMDB'),
    'coll_tmdb_r': ('«%s»: додано %d. Частин у TMDB: %d, з них у бібліотеці: %d.', '“%s”: %d added. Parts on TMDB: %d, in the library: %d.',
                    '«%s»: добавлено %d. Частей в TMDB: %d, из них в библиотеке: %d.'),
    'coll_tmdb_no': ('У TMDB колекції з такою назвою не знайдено.', 'No TMDB collection with this name.', 'В TMDB коллекции с таким названием не найдено.'),
    'coll_tmdb_nomv': ('У TMDB цей фільм не входить до жодної франшизи.', 'On TMDB this movie is not part of a franchise.',
                       'В TMDB этот фильм не входит ни в одну франшизу.'),
    'coll_added': ('Додано до «%s»', 'Added to “%s”', 'Добавлено в «%s»'),
    'sg_h': ('Франшизи з TMDB', 'Franchises from TMDB', 'Франшизы из TMDB'),
    'sg_help': ('Для описаних фільмів з TMDB id перевіряється, до якої колекції TMDB вони входять. Знайдене треба підтвердити: створити колекцію або відхилити.',
                'For described movies with a TMDB id, TMDB is asked which collection each belongs to. What is found waits for you: create the collection or dismiss it.',
                'Для описанных фильмов с TMDB id проверяется, в какую коллекцию TMDB они входят. Найденное нужно подтвердить: создать коллекцию или отклонить.'),
    'sg_scan': ('Знайти франшизи й теми', 'Find franchises and themes', 'Найти франшизы и темы'),
    'sg_again': ('Перевірити всі фільми заново', 'Check all movies again', 'Проверить все фильмы заново'),
    'sg_run': ('Перевіряю фільми в TMDB: %d з %d…', 'Checking movies on TMDB: %d of %d…', 'Проверяю фильмы в TMDB: %d из %d…'),
    'sg_none': ('Нових франшиз не знайдено.', 'No new franchises found.', 'Новых франшиз не найдено.'),
    'sg_new': ('у бібліотеці фільмів: %d', 'movies in the library: %d', 'фильмов в библиотеке: %d'),
    'sg_more': ('доповнити «%s»: ще %d', 'complete “%s”: %d more', 'дополнить «%s»: ещё %d'),
    'sg_ok': ('Створити', 'Create', 'Создать'),
    'sg_add': ('Додати', 'Add', 'Добавить'),
    'sg_no': ('Відхилити', 'Dismiss', 'Отклонить'),
    'sg_all': ('Прийняти всі (%d)', 'Accept all (%d)', 'Принять все (%d)'),
    'sg_back': ('Повернути відхилені (%d)', 'Bring back dismissed (%d)', 'Вернуть отклонённые (%d)'),
    'sg_done': ('Колекцій створено або доповнено: %d', 'Collections created or completed: %d', 'Коллекций создано или дополнено: %d'),
    'sg_checked': ('перевірено фільмів: %d', 'movies checked: %d', 'проверено фильмов: %d'),
    'kw_h': ('Теми за ключовими словами TMDB', 'Themes from TMDB keywords', 'Темы по ключевым словам TMDB'),
    'kw_help': ('Ключові слова TMDB (англійською), спільні для трьох і більше фільмів чи серіалів бібліотеки. Назву теми можна змінити перед створенням.',
                'TMDB keywords shared by three and more movies or series of the library. The theme’s name can be changed before creating it.',
                'Ключевые слова TMDB (по-английски), общие для трёх и более фильмов или сериалов библиотеки. Название темы можно изменить перед созданием.'),
    'kw_find': ('Пошук ключового слова (англійською): christmas, time travel…', 'Find a keyword: christmas, time travel…',
                'Поиск ключевого слова (по-английски): christmas, time travel…'),
    'kw_add_all': ('Додати всі (%d)', 'Add all (%d)', 'Добавить все (%d)'),
    'kw_all': ('Показати всі (%d)', 'Show all (%d)', 'Показать все (%d)'),
    'kw_n': ('у бібліотеці: %d', 'in the library: %d', 'в библиотеке: %d'),
    'kw_none': ('Спільних ключових слів не знайдено.', 'No shared keywords found.', 'Общих ключевых слов не найдено.'),
    'kw_back': ('Повернути відхилені теми (%d)', 'Bring back dismissed themes (%d)', 'Вернуть отклонённые темы (%d)'),
    'kw_scan_first': ('Спершу натисніть «Знайти франшизи й теми».', 'Press “Find franchises and themes” first.', 'Сначала нажмите «Найти франшизы и темы».'),
    'tl_h': ('Імпорт списку TMDB', 'Import a TMDB list', 'Импорт списка TMDB'),
    'tl_help': ('Посилання на список themoviedb.org (…/list/12345) або його номер: буде створено добірку з тих його фільмів і серіалів, що є в бібліотеці (з TMDB id в описі).',
                'A themoviedb.org list address (…/list/12345) or its number: a theme is made of its movies and series that are in the library (described with a TMDB id).',
                'Ссылка на список themoviedb.org (…/list/12345) или его номер: будет создана подборка из тех его фильмов и сериалов, что есть в библиотеке (с TMDB id в описании).'),
    'tl_go': ('Імпортувати', 'Import', 'Импортировать'),
    'tl_done': ('«%s»: додано %d із %d позицій списку.', '“%s”: %d of the list’s %d items added.', '«%s»: добавлено %d из %d позиций списка.'),
    'tl_none': ('У бібліотеці немає жодного фільму з цього списку (зі списку: %d).', 'None of the list’s items is in the library (items: %d).',
                'В библиотеке нет ни одного фильма из этого списка (в списке: %d).'),
    'tl_bad': ('Не схоже на посилання на список TMDB.', 'That does not look like a TMDB list address.', 'Не похоже на ссылку на список TMDB.'),
    'find_h': ('Пошук у TMDB', 'Find on TMDB', 'Поиск в TMDB'),
    'find_btn': ('&#128269; Знайти франшизи й теми в TMDB…', '&#128269; Find franchises and themes on TMDB…', '&#128269; Найти франшизы и темы в TMDB…'),
    'ppl_find': ('Пошук людини: імʼя або прізвище', 'Find a person: first or last name', 'Поиск человека: имя или фамилия'),
    'bio_tr_btn': ('Перекласти', 'Translate', 'Перевести'),
    'bio_tr_err': ('Не вдалося перекласти, спробуйте пізніше.', 'Could not translate, try later.', 'Не удалось перевести, попробуйте позже.'),
    'bio_tr': ('автоматичний переклад', 'machine translation', 'автоматический перевод'),
    'bio_orig': ('оригінал', 'original', 'оригинал'),
    'bio_more': ('більше', 'more', 'больше'),
    'ppl_fill': ('завантажую фото й описи з TMDB: %d з %d', 'loading photos and biographies from TMDB: %d of %d', 'загружаю фото и описания из TMDB: %d из %d'),
    'coll_n': ('назв: %d', 'titles: %d', 'названий: %d'),
    'nm_h': ('Без опису', 'Without a description', 'Без описания'),
    'nm_help': ('Фільми й серіали без опису (назва, рік, TMDB) у вибраних папках, разом із вкладеними. Серії одного серіалу — одним рядком: '
                'достатньо описати одну й поставити «Застосувати до серіалу».',
                'Movies and series without a description (title, year, TMDB) in the chosen folders and their subfolders. Episodes of a series '
                'make one line: describe one of them and tick “Apply to the series”.',
                'Фильмы и сериалы без описания (название, год, TMDB) в выбранных папках, вместе с вложенными. Серии одного сериала — одной строкой: '
                'достаточно описать одну и отметить «Применить к сериалу».'),
    'nm_dirs': ('Шукати в папках', 'Look in folders', 'Искать в папках'),
    'nm_pick': ('— вибрати папку —', '— pick a folder —', '— выбрать папку —'),
    'nm_none_dirs': ('Папок ще не вибрано.', 'No folders chosen yet.', 'Папки ещё не выбраны.'),
    'nm_all': ('Усе описано.', 'Everything is described.', 'Всё описано.'),
    'nm_found': ('Без опису: фільмів %d, серіалів %d', 'Without a description: %d movies, %d series', 'Без описания: фильмов %d, сериалов %d'),
    'nm_eps': ('серій без опису: %d з %d', 'episodes without one: %d of %d', 'серий без описания: %d из %d'),
    'nm_files': ('файлів без опису: %d з %d', 'files without one: %d of %d', 'файлов без описания: %d из %d'),
    'nm_folder': ('Папка', 'Folder', 'Папка'),
    'nm_parts': ('Частини', 'Parts', 'Части'),
    'nm_do': ('Описати', 'Describe', 'Описать'),
    'nm_more': ('…і ще %d', '…and %d more', '…и ещё %d'),
    'ago': ('тому', 'ago', 'назад'),
}
LANGS = ('uk', 'en', 'ru')


def T(s, k):
    v = TEXT.get(k)
    return v[LANGS.index(s['lg'])] if v else k


def esc(x):
    return str(x if x is not None else '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def fmt_dur(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return '%d:%02d:%02d' % (h, m, s) if h else '%d:%02d' % (m, s)


def human_size(n):
    return '%.1f GB' % (n / 1e9) if n >= 1e9 else '%d MB' % max(1, round(n / 1e6))


def ago(s, ts):
    u = T(s, 'units').split('|')
    d = max(0, time.time() - ts)
    for lim, div, k in ((60, 1, 0), (3600, 60, 1), (86400, 3600, 2), (1e12, 86400, 3)):
        if d < lim:
            return '%d %s %s' % (d // div, u[k], T(s, 'ago'))


# ================================================================ settings (cookie) and profiles
def settings(h):
    c = cookies(h)
    s = {'lg': 'uk', 'q': 'auto', 'ap': '1', 'th': 'auto'}
    al = (h.headers.get('Accept-Language') or '').lower()
    for lg in LANGS:
        if al.startswith(lg):
            s['lg'] = lg
            break
    for part in (c.get('ms') or '').split('.'):
        k, _, v = part.partition('-')
        if k == 'lg' and v in LANGS:
            s['lg'] = v
        elif k == 'q' and v in ('auto', 'orig', '1080', '720', '480', '360'):
            s['q'] = v
        elif k == 'ap' and v in ('0', '1'):
            s['ap'] = v
        elif k == 'th' and v in TH_OPTS:
            s['th'] = v
    return s


TH_OPTS = ('auto', 'off') + seasons.THEMES


def theme_of(s):
    """The search field's look: by the date, none, or one picked in Settings."""
    th = s.get('th', 'auto')
    return seasons.current(bday=my_bday()) if th == 'auto' else ('' if th == 'off' else th)


def my_bday(uid=None):
    """The birthday ('MM-DD') of the profile, '' when not set."""
    try:
        return (db.idx['users'].get(uid or REQ.uid) or {}).get('bday', '')
    except AttributeError:
        return ''


def bday_today(uid):
    b = my_bday(uid)
    return bool(b) and b == time.strftime('%m-%d')


def settings_cookie(s):
    return 'ms=%s; Path=%s; Max-Age=315360000; SameSite=Lax' % ('.'.join('%s-%s' % (k, s[k]) for k in ('lg', 'q', 'ap', 'th')), P)


def cookies(h):
    out = {}
    for part in (h.headers.get('Cookie') or '').split(';'):
        k, _, v = part.strip().partition('=')
        if k:
            out[k] = urllib.parse.unquote(v)
    return out


COLORS = ['#e53935', '#1e88e5', '#43a047', '#fb8c00', '#8e24aa', '#00897b', '#6d4c41', '#3949ab']


class Store:
    """profiles.json: {'order': [ids], 'users': {id: {name, color}}}; users/<id>.json: {'pos': {file id: {p, d, t, w}}}.
    Positions are written at most every 30 s (and on exit)."""
    def __init__(self):
        self.lock = threading.RLock()
        self.dir = os.path.join(lib.DATA, 'users')
        os.makedirs(self.dir, exist_ok=True)
        self.idx_path = os.path.join(lib.DATA, 'profiles.json')
        try:
            self.idx = json.load(open(self.idx_path))
        except Exception:
            self.idx = {'order': [], 'users': {}}
        self.data, self.dirty = {}, set()
        for u in self.idx['order']:
            try:
                self.data[u] = json.load(open(os.path.join(self.dir, u + '.json')))
            except Exception:
                self.data[u] = {'pos': {}}

    def _write(self, path, obj):
        tmp = path + '.tmp'
        with open(tmp, 'w') as fh:
            json.dump(obj, fh, ensure_ascii=False)
        os.replace(tmp, path)

    def save_index(self):
        with self.lock:
            self._write(self.idx_path, self.idx)

    def flush(self):
        with self.lock:
            for u in list(self.dirty):
                if u in self.data:
                    self._write(os.path.join(self.dir, u + '.json'), self.data[u])
            self.dirty.clear()

    def add(self, name):
        with self.lock:
            uid = 'p%d' % int(time.time() * 1000)
            used = {x['color'] for x in self.idx['users'].values()}
            color = next((c for c in COLORS if c not in used), COLORS[len(self.idx['users']) % len(COLORS)])
            self.idx['users'][uid] = {'name': name[:40], 'color': color}
            self.idx['order'].append(uid)
            self.data[uid] = {'pos': {}}
            self.dirty.add(uid)
            self.save_index()
            self.flush()
            return uid

    def remove(self, uid):
        with self.lock:
            if uid in self.idx['users'] and len(self.idx['order']) > 1:
                del self.idx['users'][uid]
                self.idx['order'].remove(uid)
                self.data.pop(uid, None)
                self.save_index()
                try:
                    os.unlink(os.path.join(self.dir, uid + '.json'))
                except OSError:
                    pass


db = Store()
REQ = threading.local()


def pick_user(h):
    uid = cookies(h).get('mu', '')
    if uid not in db.idx['users']:
        if not db.idx['order']:
            db.add(T(settings(h), 'viewer'))
        uid = db.idx['order'][0]
    return uid


def move_positions(moves, added):
    """Scan hook: positions and watched marks follow moved or renamed files."""
    if not moves:
        return
    with db.lock:
        for u, d in db.data.items():
            pos = d.get('pos') or {}
            for a, b in moves.items():
                if a in pos:
                    pos[b] = pos.pop(a)
                    db.dirty.add(u)


def POS():
    return db.data.setdefault(REQ.uid, {'pos': {}})['pos']


lib.ON_SCAN.append(move_positions)

APK = os.path.join(lib.DATA, 'app', 'movies-app.apk')   # the Android app, put there by tools/fetch-android-apk.sh
APK_VER = os.path.join(lib.DATA, 'app', 'movies-app.version')   # its versionName, written by the same script
TAIL_DAYS = int(os.environ.get('MEDIA_TAIL_DAYS', '30'))


def tails():
    """What is left of files that are no longer in the library: descriptions, positions per profile, transcode
    segments, subtitles; plus posters/backdrops no description uses. Files of an unavailable source stay in the
    library (the scan keeps them), so they are never counted here."""
    ids = {r['id'] for r in lib.q('SELECT id FROM files')}
    gone = lambda f: f not in ids
    pos = {}
    with db.lock:
        for u, d in db.data.items():
            lst = [f for f in (d.get('pos') or {}) if gone(f)]
            if lst:
                pos[u] = lst
    segs = []
    for d in play.seg_dirs():
        if gone(os.path.basename(d)[:12]):
            segs.append((d, play.cache_size_of(d)))
    subs = [os.path.join(play.SUBS, n) for n in os.listdir(play.SUBS) if gone(n[:12])] if os.path.isdir(play.SUBS) else []
    seen = {r['fid']: r['since'] for r in lib.q('SELECT fid, since FROM tails')}
    mfids = [f for f in list(meta.CACHE) if gone(f)]
    allf = set(mfids) | {f for l in pos.values() for f in l}
    return {'meta': mfids, 'pos': pos, 'segs': segs, 'subs': subs, 'art': meta.unused_art(),
            'oldest': min([seen[f] for f in allf if f in seen] or [0]), 'seen': seen, 'all': allf}


def clean_tails(older=None):
    """Remove leftovers (all of them, or only of files gone for longer than 'older' seconds). Returns how many."""
    t = tails()
    now = time.time()
    ok = (lambda f: True) if older is None else (lambda f: now - t['seen'].get(f, now) > older)
    n = 0
    mf = [f for f in t['meta'] if ok(f)]
    meta.purge(mf)
    n += len(mf)
    with db.lock:
        for u, lst in t['pos'].items():
            for f in lst:
                if ok(f):
                    db.data[u]['pos'].pop(f, None)
                    db.dirty.add(u)
                    n += 1
    for d, _ in t['segs']:
        if ok(os.path.basename(d)[:12]):
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    for fp in t['subs']:
        if ok(os.path.basename(fp)[:12]):
            try:
                os.unlink(fp)
                n += 1
            except OSError:
                pass
    for fp, _ in meta.unused_art():
        try:
            os.unlink(fp)
            n += 1
        except OSError:
            pass
    with lib._db_lock:
        lib.ex('DELETE FROM tails WHERE fid NOT IN (%s)' % ','.join('?' * len(t['all'])), list(t['all'])) if t['all'] else lib.ex('DELETE FROM tails')
    db.flush()
    return n


def track_tails(moves, added):
    """Scan hook: remember since when each leftover exists; remove the ones older than TAIL_DAYS (not while a
    source is unavailable: then the scan did not see everything)."""
    t = tails()
    now = time.time()
    with lib._db_lock:
        for f in t['all']:
            if f not in t['seen']:
                lib.ex('INSERT OR IGNORE INTO tails(fid, since) VALUES(?, ?)', (f, now))
        for f in t['seen']:
            if f not in t['all']:
                lib.ex('DELETE FROM tails WHERE fid=?', (f,))
    if not lib.STATUS.get('err'):
        n = clean_tails(TAIL_DAYS * 86400)
        if n:
            print('removed %d leftovers older than %d days' % (n, TAIL_DAYS), flush=True)


lib.ON_SCAN.append(track_tails)


def avatar(uid, size=30):
    u = db.idx['users'].get(uid, {'name': '?', 'color': '#777'})
    if bday_today(uid):        # a party hat on the birthday
        return ('<span class="pav bd" style="width:%dpx;height:%dpx;line-height:%dpx;font-size:%dpx;background:%s"><i>%s</i>'
                '<b class="hat" style="border-width:0 %dpx %dpx;top:-%dpx;left:%dpx"></b></span>') % (
            size, size, size, size * 0.5, esc(u['color']), esc((u['name'] or '?')[:1].upper()),
            int(size * .2), int(size * .42), int(size * .3), int(size * .5 - size * .2))
    return '<span class="pav" style="width:%dpx;height:%dpx;line-height:%dpx;font-size:%dpx;background:%s"><i>%s</i></span>' % (
        size, size, size, size * 0.5, esc(u['color']), esc((u['name'] or '?')[:1].upper()))


# ================================================================ HTML
ICON = {
    'home': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 11l9-8 9 8"/><path d="M5 10v10h5v-6h4v6h5V10"/></svg>',
    'copies': '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/></svg>',
    'files': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h8.5A1.5 1.5 0 0 1 21 9v9.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z"/></svg>',
    'catalog': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M14 15h7M14 19h5"/></svg>',
    'settings': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
    'back': '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" width="26" height="26"><path d="M15 4l-8 8 8 8"/></svg>',
    'search': '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>',
    'act': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 3a9 9 0 1 0 9 9"/><path d="M12 8v5l3 2"/></svg>',
    'folder': '<svg viewBox="0 0 24 24" width="40" height="40" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><path d="M3 6h6l2 2h10v11H3z"/></svg>',
    'logo': '<svg viewBox="0 0 24 24" width="26" height="26"><rect x="1.5" y="3" width="21" height="18" rx="2.5" fill="#00897b"/><g fill="#0f0f0f"><rect x="3.5" y="4.3" width="2" height="1.6" rx=".4"/><rect x="7.5" y="4.3" width="2" height="1.6" rx=".4"/><rect x="11.5" y="4.3" width="2" height="1.6" rx=".4"/><rect x="15.5" y="4.3" width="2" height="1.6" rx=".4"/><rect x="19" y="4.3" width="2" height="1.6" rx=".4"/><rect x="3.5" y="18.1" width="2" height="1.6" rx=".4"/><rect x="7.5" y="18.1" width="2" height="1.6" rx=".4"/><rect x="11.5" y="18.1" width="2" height="1.6" rx=".4"/><rect x="15.5" y="18.1" width="2" height="1.6" rx=".4"/><rect x="19" y="18.1" width="2" height="1.6" rx=".4"/></g><rect x="3.5" y="7.5" width="17" height="9" rx="1" fill="#0a3c37"/><path d="M10.2 9.2l4.6 2.8-4.6 2.8z" fill="#fff"/></svg>',
}

CSS = r'''
*{box-sizing:border-box;-webkit-tap-highlight-color:rgba(0,0,0,0)}
html,body{margin:0;background:#0f0f0f;color:#f1f1f1;font-family:-apple-system,"Helvetica Neue",Roboto,Arial,sans-serif;-webkit-text-size-adjust:100%}
a{color:inherit;text-decoration:none}
#hd{position:-webkit-sticky;position:sticky;top:0;z-index:10;background:#0f0f0f;border-bottom:1px solid #272727;padding:6px 8px;white-space:nowrap;display:-webkit-box;display:-webkit-flex;display:flex;-webkit-box-align:center;-webkit-align-items:center;align-items:center}
html.sa #hd{padding-top:26px}
#bk{display:block;padding:4px 6px 0 0;line-height:0}
.logo{display:block;font-weight:700;font-size:19px;padding:0 10px 0 2px;line-height:26px}
.logo svg{vertical-align:middle;margin-right:5px}.logo span{vertical-align:middle}
#sf{display:block;position:relative;-webkit-box-flex:1;-webkit-flex:1 1 auto;flex:1 1 auto;min-width:0;max-width:560px;margin-right:auto}
#sf input{width:100%;background:#121212;border:1px solid #303030;color:inherit;border-radius:18px;padding:7px 36px 7px 14px;font-size:15px;-webkit-appearance:none}
#sf button{position:absolute;right:4px;top:3px;background:none;border:0;color:#aaa;padding:4px 8px}
#nav{display:block;-webkit-flex-shrink:0;flex-shrink:0;margin-left:6px}
#nav a{display:inline-block;padding:6px 8px;font-size:13px;border-radius:16px}
#nav a.on{background:#272727}
#nav a i{font-style:normal;display:inline-block;vertical-align:middle;margin-right:4px;line-height:0}
#nav a span{vertical-align:middle}
#who{display:block;-webkit-flex-shrink:0;flex-shrink:0;margin-left:6px;line-height:0}
.pav{display:inline-block;border-radius:50%;color:#fff;text-align:center;font-weight:bold;vertical-align:middle}
.pav i{font-style:normal}
.pav.bd{position:relative}
#who .pav .hat{top:-5px!important}
.pav .hat{position:absolute;width:0;height:0;border-style:solid;border-color:transparent transparent #ffd23f;-webkit-transform:rotate(14deg);transform:rotate(14deg)}
.pav .hat:after{content:"";position:absolute;left:-3px;top:-4px;width:6px;height:6px;border-radius:50%;background:#ff4d6d}
/* centre the letter by its real cap height: phone fonts (Samsung and others) sit higher on line-height than desktop ones;
   older browsers (the iPad) keep the line-height centring */
@supports (text-box:trim-both cap alphabetic){.pav{display:-webkit-inline-flex;display:inline-flex;-webkit-align-items:center;align-items:center;-webkit-justify-content:center;justify-content:center}
.pav i{display:block;line-height:1;text-box:trim-both cap alphabetic}}
#act{display:block;position:relative;-webkit-flex-shrink:0;flex-shrink:0;margin-left:4px;padding:5px;line-height:0;color:#3ea6ff}
#act.off{display:none}
#act svg{-webkit-animation:spin 1.6s linear infinite;animation:spin 1.6s linear infinite}
@-webkit-keyframes spin{from{-webkit-transform:rotate(0)}to{-webkit-transform:rotate(360deg)}}
@keyframes spin{from{transform:rotate(0)}to{transform:rotate(360deg)}}
html.sa #actp{top:72px}
#actp{position:fixed;top:52px;right:8px;width:380px;z-index:30;background:#212121;border-radius:12px;box-shadow:0 6px 24px rgba(0,0,0,.6);padding:10px 12px;font-size:14px;max-height:75vh;overflow-y:auto;-webkit-overflow-scrolling:touch;white-space:normal}
#actp h4{margin:0 0 6px;font-size:15px}
#actp .x{float:right;font-size:22px;line-height:18px;padding:0 4px}
#thp{position:fixed;left:0;top:0;right:0;bottom:0;z-index:40;background:rgba(0,0,0,.75);overflow-y:auto;-webkit-overflow-scrolling:touch}
#thp .bx{max-width:900px;margin:30px auto;background:#212121;border-radius:12px;padding:12px 14px;box-shadow:0 6px 24px rgba(0,0,0,.6)}
html.sa #thp .bx{margin-top:46px}
#thp h4{margin:2px 0 10px;font-size:16px}
#thp .x{float:right;font-size:26px;line-height:20px;padding:0 4px}
#thp .g{font-size:0}
#thp .c{display:inline-block;width:32%;margin:0 1.33% 1.33% 0;vertical-align:top;position:relative;font-size:12px;cursor:pointer}
#thp .c:nth-child(3n){margin-right:0}
#thp .c i{display:block;position:relative;padding-top:56.25%;border-radius:6px;overflow:hidden;background:#111}
#thp .c img{position:absolute;left:0;top:0;width:100%;height:100%;object-fit:cover}
#thp .c span{position:absolute;left:4px;bottom:4px;background:rgba(0,0,0,.7);color:#fff;padding:1px 5px;border-radius:4px}
#thp .c.cur i{box-shadow:0 0 0 3px #00897b}
#thp .c.busy{opacity:.5}
#thp .ft{margin-top:6px}
@media (max-width:560px){#thp .c{width:49%;margin:0 2% 2% 0}#thp .c:nth-child(3n){margin-right:2%}#thp .c:nth-child(2n){margin-right:0}#thp .bx{margin:10px 6px}}
#actp .ar{padding:8px 0;border-top:1px solid #333}
#actp small{display:block;color:#aaa;font-size:12px;line-height:1.35}
.pb{display:block;height:4px;background:#444;border-radius:2px;margin-top:5px;overflow:hidden}
.pb i{display:block;height:4px;background:#3ea6ff}
@media (max-width:420px){#actp{left:6px;right:6px;width:auto}}
@media (max-width:760px){#nav a span{display:none}#nav a{padding:6px 7px}#nav a i{margin-right:0}}
@media (max-width:480px){.logo span{display:none}#hd{padding:6px 10px 6px 6px}#nav{margin-left:4px}#nav a{padding:6px 5px}#who{margin-left:8px}}
/* phones: the logo only repeats the Home button, leave its room to the search */
@media (max-width:440px){.logo{display:none}#bk{padding-right:4px}#sf{margin-left:2px}}
h2{font-size:18px;margin:16px 12px 8px}
.crumbs{padding:12px 12px 0;font-size:14px;color:#aaa;white-space:normal}
.crumbs a{color:#3ea6ff}.crumbs b{color:#f1f1f1;font-size:20px;display:block;margin-top:4px}
.muted{color:#aaa}.pad{padding:8px 12px}
.grid{padding:0 6px;font-size:0}
.card{display:inline-block;vertical-align:top;width:20%;padding:6px;font-size:14px;position:relative}
@media (max-width:1300px){.card{width:25%}}
@media (max-width:1000px){.card{width:33.33%}}
@media (max-width:640px){.card{width:50%}}
.card.pc{width:12.5%}
form.psrch input[type=search]{background:#121212;border:1px solid #303030;color:inherit;-webkit-appearance:none;outline:none;display:block;width:100%;max-width:560px;box-sizing:border-box;padding:10px 16px;border-radius:22px;font-size:16px;margin:4px 0 6px}
form.psrch span{display:block}
.card.pc .th{padding-top:150%}
.pini{position:absolute;left:0;top:0;right:0;bottom:0;display:block;text-align:center;font-size:30px;font-weight:600;color:#888;background:#2a2a2a}
.card.pc .pini{padding-top:58%}
@media (max-width:1300px){.card.pc{width:16.66%}}
@media (max-width:1000px){.card.pc{width:20%}}
@media (max-width:640px){.card.pc{width:33.33%}}
.hero.pers{margin:6px 0 0}
.hero span.pst.pini{position:relative;display:block;width:150px;height:225px;line-height:225px;padding:0;border-radius:8px;margin-right:16px;-webkit-flex-shrink:0;flex-shrink:0}
@media (max-width:560px){.hero.pers .sh{display:block}.hero.pers .pst{float:left;margin:0 12px 6px 0}
 .hero.pers img.pst,.hero span.pst.pini{width:96px;height:auto}.hero span.pst.pini{height:144px;line-height:144px}.hero.pers h1{font-size:22px}}
.th{display:block;position:relative;padding-top:56.25%;background:#222;border-radius:10px;overflow:hidden}
.th img{position:absolute;left:0;top:0;width:100%;height:100%;object-fit:cover}
.th .fan{position:absolute;left:0;top:0;right:0;bottom:0;background:rgba(0,0,0,.35)}
.th .fan img{top:auto;bottom:8%;width:auto;height:80%;max-width:none;border-radius:5px;box-shadow:3px 3px 12px rgba(0,0,0,.85);
 -webkit-transform-origin:50% 100%;transform-origin:50% 100%}
.th .strip{position:absolute;left:0;top:0;right:0;bottom:0;background:#181818}
.th .strip img{width:37.5%;height:100%;object-fit:cover;box-shadow:4px 0 12px rgba(0,0,0,.85)}
.th img.pso{width:auto;height:100%;max-width:45%;object-fit:cover;box-shadow:4px 0 14px rgba(0,0,0,.85);border-radius:10px 0 0 10px}
.th .col{position:absolute;left:0;top:0;width:100%;height:100%;font-size:0}
.th .col img{position:static;display:inline-block;width:50%;height:50%;object-fit:cover;border:1px solid #0f0f0f}
.th .fic{position:absolute;left:8px;bottom:6px;color:#fff;text-shadow:0 1px 3px #000;line-height:0}
.card .t{display:block;font-weight:600;margin:6px 0 2px;max-height:2.7em;overflow:hidden;line-height:1.35em;word-wrap:break-word}
.card small{display:block;font-size:12.5px;color:#aaa;line-height:1.4;max-height:2.8em;overflow:hidden;word-wrap:break-word}
.dur,.res{position:absolute;bottom:5px;background:rgba(0,0,0,.8);color:#fff;font-size:12px;padding:1px 4px;border-radius:4px;font-weight:600}
.dur{right:5px}.res{left:5px}
.vers{position:absolute;right:6px;top:6px;height:22px;padding:0 6px;border-radius:11px;background:rgba(0,0,0,.8);color:#fff;font-size:12px;font-weight:700;line-height:22px}
.vers svg{vertical-align:-2px;margin-right:3px}
.card.w .vers,.card.tr .vers{right:36px}.card.w.tr .vers{right:66px}
.ep{position:absolute;left:5px;top:5px;background:rgba(0,0,0,.75);color:#fff;font-size:12px;padding:1px 5px;border-radius:4px;font-weight:700}
.pg{position:absolute;left:0;right:0;bottom:0;height:4px;background:rgba(255,255,255,.35)}
.pg i{display:block;height:4px;background:#00bfa5}
.wd{position:absolute;right:6px;top:6px;width:24px;height:24px;border-radius:50%;background:#2e9d4f;color:#fff;text-align:center;line-height:24px;font-size:15px;font-weight:700}
.card.w img{opacity:.55}
.card small a{color:#3ea6ff}
.trc{display:none;position:absolute;right:6px;top:6px;width:24px;height:24px;border-radius:50%;background:#00897b;color:#fff;line-height:0;text-align:center}
.trc svg{width:16px;height:16px;margin-top:4px}
.card.tr .trc{display:block}.card.w .trc{right:36px}
.morew{display:block;width:100%;text-align:center;padding:10px 0 4px;font-size:14px}
.hrow{white-space:nowrap;overflow-x:auto;-webkit-overflow-scrolling:touch;padding:0 6px;font-size:0}
.hrow .card{width:260px;white-space:normal}
@media (max-width:640px){.hrow .card{width:200px}}
.btn{display:inline-block;padding:8px 14px;border-radius:18px;background:#272727;border:0;color:inherit;font-size:14px;font-family:inherit;margin:3px 4px 3px 0;vertical-align:middle;cursor:pointer}
.btn.red{background:#00897b;color:#fff}
select.btn{-webkit-appearance:none;padding-right:14px;max-width:100%}
#pw{position:relative;background:#000;width:100%}
/* TV mode (the Android app on a TV, or ?tv=1): a visible focus for the remote, the player over the whole screen */
.tv a:focus,.tv button:focus,.tv select:focus,.tv input:focus,.tv textarea:focus{outline:3px solid #fff;outline-offset:2px}
.tv .card a.th{-webkit-transition:-webkit-transform .12s;transition:transform .12s}
.tv .card a.th:focus{outline:none;box-shadow:0 0 0 4px #fff;-webkit-transform:scale(1.06);transform:scale(1.06);z-index:2}
.tv .btn:focus,.tv .chips a:focus,.tv .tabs a:focus,.tv #nav a:focus{background:#f1f1f1;color:#0f0f0f;outline:none}
.tv #pbig:focus{background:#00897b;outline:none;box-shadow:0 0 0 4px #fff}
.tv #pbig:focus i{border-left-color:#fff}
.tv #pres{pointer-events:none}
.tvp #hd{display:none}
.tvp #pw{position:fixed;left:0;top:0;right:0;bottom:0;z-index:100;background:#000}
.tvp #pw video{width:100%;height:100%;max-height:none}
#osd{display:none;position:absolute;left:0;right:0;bottom:0;padding:24px 32px 22px;color:#fff;font-size:18px;
 background:-webkit-linear-gradient(bottom,rgba(0,0,0,.85),rgba(0,0,0,0));background:linear-gradient(0deg,rgba(0,0,0,.85),rgba(0,0,0,0))}
#osd b{display:block;font-size:20px;margin-bottom:8px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#osd .ob{display:block;height:6px;background:rgba(255,255,255,.3);border-radius:3px;margin-top:10px}
#osd .ob i{display:block;height:6px;background:#00bfa5;border-radius:3px;width:0}
#osd .st{float:right;color:#ccc}
.tvp #osd.on{display:block}
#pw video{display:block;width:100%;max-height:78vh;background:#000}
/* iOS 8 keeps its big start button over the picture after a pause and resume: hidden while playing */
#v.pl::-webkit-media-controls-start-playback-button{display:none!important}
#v.pl::-webkit-media-controls-start-playback-background{display:none!important}
#pmsg,#pwait{display:none;position:absolute;left:50%;top:40%;-webkit-transform:translate(-50%,-50%);transform:translate(-50%,-50%);background:rgba(0,0,0,.8);color:#fff;padding:10px 16px;border-radius:10px;text-align:center;font-size:15px;max-width:90%;white-space:normal}
#pwait{pointer-events:none}
/* looks like the browser's own button on pause (Chrome/WebView): a white disc, dark triangle */
#pbig{display:none;position:absolute;left:50%;top:45%;width:72px;height:72px;margin:-36px 0 0 -36px;border-radius:50%;background:rgba(255,255,255,.92);box-shadow:0 1px 6px rgba(0,0,0,.35)}
/* while ours is shown the browser's own overlay button under it is hidden (it peeked out as a dark ring) */
#v.big::-webkit-media-controls-overlay-play-button{display:none!important}
/* the triangle is drawn, not a ▶ character: Android and iOS turn that into a grey emoji square */
#pbig i{position:absolute;left:50%;top:50%;width:0;height:0;margin:-14px 0 0 -9px;border-style:solid;border-width:14px 0 14px 24px;border-color:transparent transparent transparent #111}
@media (hover:hover){#pbig:hover{background:#fff}}
#pres{display:none;position:absolute;left:12px;top:12px;background:rgba(0,0,0,.75);color:#fff;padding:6px 12px;border-radius:16px;font-size:14px;cursor:pointer}
#wt{max-width:1280px;margin:0 auto;padding:10px}
#wt h1{font-size:20px;margin:10px 0 4px;word-wrap:break-word}
.tools{margin:8px 0}
.meta{margin:8px 0 4px;font-size:14px;line-height:1.55}
.hero{position:relative;border-radius:12px;overflow:hidden;margin:10px 0 6px;background:#181818 center/cover no-repeat}
.hero .sh{background:-webkit-linear-gradient(left,rgba(15,15,15,.95) 0%,rgba(15,15,15,.86) 55%,rgba(15,15,15,.6) 100%);
 background:linear-gradient(90deg,rgba(15,15,15,.95) 0%,rgba(15,15,15,.86) 55%,rgba(15,15,15,.6) 100%);padding:14px;display:-webkit-flex;display:flex}
.hero img.pst{width:150px;height:auto;border-radius:8px;margin-right:16px;-webkit-flex-shrink:0;flex-shrink:0;-webkit-align-self:flex-start;align-self:flex-start;box-shadow:0 4px 18px rgba(0,0,0,.6)}
.hero .meta{margin:0;-webkit-flex:1;flex:1;min-width:0}
@media (max-width:560px){.hero img.pst{width:92px;margin-right:10px}}
.artp{margin:6px 0}.artp img{height:120px;border-radius:6px;margin:0 8px 6px 0;vertical-align:top}
.meta .ln{color:#aaa}.meta .ln a{color:#3ea6ff}
.meta p.ov{margin:8px 0;color:#ddd;max-width:900px}
.chips{margin:6px 0 2px}
.chips.pts a{padding:3px 11px;margin:2px 3px 2px 0}.chips.pts a.on{background:#f1f1f1;color:#0f0f0f}
.chips a{display:inline-block;padding:5px 12px;border-radius:16px;background:#272727;margin:3px 4px 3px 0;font-size:13.5px;line-height:1.35}
.chips a small{color:#aaa;margin-left:4px}
.chips.pad{padding:0 12px}
.tabs{padding:6px 12px 0}.tabs a{display:inline-block;padding:7px 14px;border-radius:18px;margin:0 4px 4px 0;background:#1d1d1d;font-size:14px}
.tabs a.on{background:#f1f1f1;color:#0f0f0f}
form.flt{padding:6px 12px 2px}
.clist{padding:0 12px;max-width:900px}
.clist .cr{display:-webkit-box;display:-webkit-flex;display:flex;-webkit-align-items:center;align-items:center;padding:6px 0;border-bottom:1px solid #262626}
.clist .cr img{height:66px;width:auto;max-width:118px;border-radius:6px;margin-right:12px;-webkit-flex-shrink:0;flex-shrink:0;background:#222}
.clist .cr span{-webkit-flex:1;flex:1;min-width:0;font-size:15px}
.clist .cr small{display:block;color:#aaa;font-size:12.5px;margin-top:2px;word-wrap:break-word;overflow-wrap:anywhere}
.clist .cr>.btn,.clist .cr form{-webkit-flex-shrink:0;flex-shrink:0}
@media (max-width:480px){.clist .cr img{max-width:84px;height:auto;max-height:66px}}
.clist form,.ctl form{display:inline;margin:0 0 0 8px}
.clist .cr.gone{border-left:3px solid #e53935;padding-left:8px;background:rgba(229,57,53,.08)}
.clist .cr.gone small{color:#ef6b67}
.clist .cr.gone img{opacity:.5}
.clist .cr.gone .ph{display:block;height:66px;width:44px;border-radius:6px;margin-right:12px;background:#2a1a1a;-webkit-flex-shrink:0;flex-shrink:0}
.gonen{color:#ef6b67}
h2.gone{color:#ef6b67}
.sg{padding:10px 0;border-bottom:1px solid #262626;font-size:15px}
.sgp{margin:6px 0 4px;white-space:nowrap;overflow-x:auto;-webkit-overflow-scrolling:touch}
.sgp img{height:72px;width:auto;border-radius:5px;margin-right:5px;background:#222;vertical-align:top}
.sg small{display:block;font-size:12.5px;margin-bottom:6px}
.kwh{padding:12px 12px 2px;font-size:15px}.kwh form{display:inline;margin-left:8px}
.crumbs span.muted{display:block;font-size:13px;margin-top:2px}
form.flt select,form.flt input[type=text]{margin:3px 4px 3px 0;vertical-align:middle}
form.flt input[type=text]{width:220px;max-width:100%;padding:8px 12px;border-radius:18px}
.fchip{display:inline-block;padding:5px 6px 5px 12px;border-radius:16px;background:#00897b;color:#fff;margin:3px 4px 3px 0;font-size:13.5px}
.fchip a{display:inline-block;padding:0 6px;margin-left:4px;color:#fff;font-weight:700}
.yrs{padding:0 12px}.yrs h3{margin:14px 0 4px;font-size:15px;color:#aaa}
form.ed{padding:8px 12px;max-width:760px}
.trr{display:-webkit-box;display:-webkit-flex;display:flex;-webkit-align-items:center;align-items:center;margin:4px 0}
.trr span{width:42%;-webkit-flex-shrink:0;flex-shrink:0;padding-right:10px;font-size:14px;word-wrap:break-word}
form.ed .trr input[type=text]{-webkit-flex:1;flex:1;min-width:0}
form.ed label{display:block;margin:12px 0 4px;color:#aaa;font-size:14px}
form.ed input[type=text],form.ed textarea,form.ed select{width:100%;box-sizing:border-box}
form.ed .row{display:-webkit-flex;display:flex}form.ed .row>div{-webkit-flex:1;flex:1;margin-right:8px}form.ed .row>div:last-child{margin-right:0}
#tres .r{display:-webkit-flex;display:flex;padding:8px;border-radius:8px;background:#1d1d1d;margin:6px 0;cursor:pointer}
#tres .r:hover{background:#262626}
#tres .r img,#tres .r i.np{width:46px;height:69px;border-radius:4px;margin-right:10px;-webkit-flex-shrink:0;flex-shrink:0;background:#333;object-fit:cover}
#tres .r small{display:block;color:#aaa;font-size:12.5px;line-height:1.4;margin-top:2px}
.tbox{background:#181818;border-radius:10px;padding:10px 12px;margin:10px 0}
.info{font-size:13px;color:#aaa;line-height:1.6;margin-top:10px;word-wrap:break-word}
.info b{color:#ddd;font-weight:600}
.info .fl{margin:6px 0 0;padding:6px 0 0 10px;border-left:3px solid #333}
.info .fl.cur{border-left-color:#00897b}
.info .fl a{color:#ddd}
.info .fl .cv{color:#3ea6ff;font-weight:600}
.nav2{margin-top:6px}
form.set{padding:8px 12px;max-width:640px}
form.set label{display:block;margin:14px 0 6px;color:#aaa;font-size:14px}
input[type=text],input[type=number]{background:#121212;border:1px solid #303030;color:inherit;border-radius:8px;padding:8px 10px;font-size:15px;-webkit-appearance:none}
.whos{text-align:center;padding:30px 10px}
.srow{padding:8px 0;border-bottom:1px solid #272727}.srow small{color:#aaa}.srow form{margin-left:6px}
.lrow{display:block;padding:9px 4px;border-bottom:1px solid #272727;font-size:15px;word-wrap:break-word}
textarea{background:#121212;border:1px solid #303030;color:inherit;border-radius:8px;padding:8px 10px;font-size:14px;font-family:inherit}
div.set{padding:8px 12px;max-width:640px}div.set label{display:block;margin:14px 0 6px;color:#aaa;font-size:14px}
button[disabled]{opacity:.4}
.whos a.pf{display:inline-block;vertical-align:top;width:120px;margin:12px}
.whos a.pf b{display:block;margin-top:8px;font-weight:normal;font-size:16px}
.whos .pf.on .pav{box-shadow:0 0 0 3px #fff}
'''

JS = r'''
(function(){
var D=window.D||{};
function $(id){return document.getElementById(id)}
function xhr(m,u,data,cb){var x=new XMLHttpRequest();x.open(m,u,true);
 if(data)x.setRequestHeader('Content-Type','application/x-www-form-urlencoded');
 x.onreadystatechange=function(){if(x.readyState==4&&cb)cb(x.status,x.responseText)};x.send(data||null);return x}
function enc(o){var a=[];for(var k in o)a.push(encodeURIComponent(k)+'='+encodeURIComponent(o[k]));return a.join('&')}
function closest(el,cls){while(el&&el!==document){if((' '+el.className+' ').indexOf(' '+cls+' ')>=0)return el;el=el.parentNode}return null}
window.M$={xhr:xhr,enc:enc,$:$,closest:closest};
/* home-screen app (iOS): the status bar is drawn over the page, so the header gets room for it;
   links are followed inside the app (iOS would open them in Safari) */
if(window.navigator.standalone){document.documentElement.className+=' sa';
 document.addEventListener('click',function(e){var a=e.target;while(a&&a.nodeName!='A')a=a.parentNode;
  if(a&&a.href&&!e.defaultPrevented&&!a.getAttribute('target')&&!a.getAttribute('download')&&a.getAttribute('href').charAt(0)!='#'){e.preventDefault();location.href=a.href}},false)}
/* ---- the Android app and TV mode: the app adds "MediaLibApp/<version> (tv|phone)" to its user agent; ?tv=1 / ?tv=0
   switches TV mode on/off in any browser (for trying it with a keyboard) */
try{var qtv=/[?&]tv=([01])/.exec(location.search);if(qtv){if(qtv[1]=='1'){localStorage.tv='1';document.documentElement.className+=' tv'}
 else{localStorage.removeItem('tv');document.documentElement.className=document.documentElement.className.replace(/(^| )tv( |$)/,' ')}}}catch(e){}
var TV=/(^| )tv( |$)/.test(document.documentElement.className);
window.M$.TV=TV;
if(window.MediaApp){var aps=$('appset');if(aps){aps.style.display='';aps.onclick=function(e){e.preventDefault();window.MediaApp.openSettings()}}}
/* inside the app: install the APK from Settings directly (older app builds without installApk keep the plain download) */
/* nginx passes the host without its port: show the address the browser really used */
(function(){var u=$('apkurl'),d=$('apkdl');if(u&&d)u.innerHTML=d.href})();
if(window.MediaApp&&window.MediaApp.installApk){var aks=$('apkset'),akd=$('apkdl');if(aks&&akd){
 var mine='';try{mine=window.MediaApp.version()}catch(e){}var srv=aks.getAttribute('data-ver');
 if(mine){$('apkver').innerHTML=aks.getAttribute('data-inst')+': '+mine}
 if(srv&&mine)akd.innerHTML='&#8595; '+aks.getAttribute(srv==mine?'data-reinst':'data-upd');
 akd.onclick=function(e){e.preventDefault();if(akd.getAttribute('data-busy'))return;akd.setAttribute('data-busy','1');
  var t=akd.innerHTML;akd.innerHTML=aks.getAttribute('data-wait');window.MediaApp.installApk(akd.href);
  setTimeout(function(){akd.removeAttribute('data-busy');akd.innerHTML=t},8000)}}}
/* Back of the remote (the app calls tvBack; Escape in a browser): close a window or panel first; true = done here */
var backs=[];window.M$.onBack=function(f){backs.unshift(f)};
window.tvBack=function(){for(var i=0;i<backs.length;i++)if(backs[i]())return true;
 var w=document.getElementById('thp');if(w){var x=w.querySelector('.x');if(x)x.click();return true}
 if(actp){actp.parentNode.removeChild(actp);actp=null;return true}return false};
if(TV){
 /* arrows move the focus to the nearest control in that direction (inside an open window, if any) */
 var focusSel='a[href],button,select,input,textarea,[tabindex="0"]';
 function shown(e){if(e.disabled||e.tabIndex<0||e.type=='hidden'||(e.tagName=='A'&&e.className=='t'))return null;
  var r=e.getBoundingClientRect();if(r.width<2||r.height<2)return null;var st=getComputedStyle(e);if(st.visibility=='hidden')return null;return r}
 function cands(){var sc=document.getElementById('thp')||actp||document,l=sc.querySelectorAll(focusSel),o=[];
  for(var i=0;i<l.length;i++){var r=shown(l[i]);if(r)o.push([l[i],r])}return o}
 function ov(a1,a2,b1,b2){return Math.min(a2,b2)-Math.max(a1,b1)}
 function score(c,r,d){var h=d=='l'||d=='r',
   main=h?(r.left+r.width/2)-(c.left+c.width/2):(r.top+r.height/2)-(c.top+c.height/2),
   side=h?(r.top+r.height/2)-(c.top+c.height/2):(r.left+r.width/2)-(c.left+c.width/2);
  if((d=='r'||d=='d')?main<=2:main>=-2)return -1;
  var gap=d=='r'?r.left-c.right:d=='l'?c.left-r.right:d=='d'?r.top-c.bottom:c.top-r.bottom;
  var o=h?ov(c.top,c.bottom,r.top,r.bottom):ov(c.left,c.right,r.left,r.right);
  return Math.max(gap,0)+Math.abs(main)*0.05+(o>0?0:Math.abs(side)*(h?3:1.5))}
 function keep(e){var r=e.getBoundingClientRect(),top=60,bot=window.innerHeight-20;
  if(r.top<top||r.bottom>bot)window.scrollBy(0,r.top-(window.innerHeight-r.height)/2)}
 function inHd(e){while(e&&e!=document){if(e.id=='hd')return true;e=e.parentNode}return false}
 function first(){var c=document.querySelector('.card a.th');if(c&&shown(c)&&!document.getElementById('thp'))return c;
  var l=cands();for(var i=0;i<l.length;i++){var e=l[i][0];
   if(!inHd(e)&&e.id!='bk'&&!closest(e,'crumbs')&&!(e.tagName=='INPUT'&&/^(text|search|url|number)$/.test(e.type)))return e}return l.length?l[0][0]:null}
 function move(d){var a=document.activeElement,c=a&&a!=document.body?shown(a):null;
  if(!c){var f=document.getElementById('pbig');f=f&&shown(f)?f:first();if(f){f.focus();keep(f)}return}
  var l=cands(),best=null,bs=1e9;
  for(var i=0;i<l.length;i++){if(l[i][0]==a)continue;var sc=score(c,l[i][1],d);if(sc>=0&&sc<bs){bs=sc;best=l[i][0]}}
  if(best){best.focus();keep(best)}else if(d=='u')window.scrollTo(0,0);else if(d=='d')window.scrollBy(0,window.innerHeight*0.5)}
 window.M$.tvMove=move;window.M$.tvFirst=function(){var f=document.getElementById('pbig');f=f&&shown(f)?f:first();if(f){f.focus();keep(f)}};
 document.addEventListener('keydown',function(e){
  if(window.M$.tvPlayerKey&&window.M$.tvPlayerKey(e))return;
  if(e.keyCode==27){if(window.tvBack())e.preventDefault();return}
  var d={37:'l',38:'u',39:'r',40:'d'}[e.keyCode];if(!d)return;var a=document.activeElement;
  if(a&&(a.tagName=='TEXTAREA'||(a.tagName=='INPUT'&&/^(text|search|url|number|)$/.test(a.type)))&&(d=='l'||d=='r')){
   try{if(d=='l'&&a.selectionStart>0||d=='r'&&a.selectionEnd<a.value.length)return}catch(x){}}
  e.preventDefault();move(d)},true);
 setTimeout(function(){if(!document.activeElement||document.activeElement==document.body)window.M$.tvFirst()},50)}
/* background activity */
var act=$('act'),actp=null,actT=null;
/* "being transcoded" badge on the video cards */
function marks(ids){var cs=document.querySelectorAll('.card[data-id]');for(var i=0;i<cs.length;i++){var c=cs[i],on=ids.indexOf(c.getAttribute('data-id'))>=0,
 has=(' '+c.className+' ').indexOf(' tr ')>=0;if(on&&!has)c.className+=' tr';else if(!on&&has)c.className=(' '+c.className+' ').replace(' tr ',' ').replace(/^ +| +$/g,'')}}
function actPoll(){clearTimeout(actT);
 if(document.hidden){actT=setTimeout(actPoll,5000);return}
 xhr('GET',D.P+'api/activity',null,function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}
  if(r){act.className=r.n?'':'off';if(actp)actp.innerHTML=r.html;marks(r.ids||[]);trs(r.ids||[])}
  actT=setTimeout(actPoll,actp?2000:(r&&r.n?4000:8000))})}
/* home page: the "being transcoded" list follows the jobs */
function trs(ids){var b=$('trs');if(!b)return;var u={},l=[];for(var i=0;i<ids.length;i++)if(!u[ids[i]]){u[ids[i]]=1;l.push(ids[i])}
 if(l.sort().join(',')==b.getAttribute('data-ids'))return;b.setAttribute('data-ids',l.join(','));
 xhr('GET',D.P+'api/trs',null,function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}if(r){b.setAttribute('data-ids',r.ids);b.innerHTML=r.html;waitThumbs()}})}
window.M$.act=function(){if(act)actPoll()};
document.addEventListener('visibilitychange',function(){if(!document.hidden&&act)actPoll()},false);
window.addEventListener('pageshow',function(e){if(e.persisted&&act)actPoll()},false);
if(act){act.addEventListener('click',function(e){e.preventDefault();e.stopPropagation();
  if(actp){actp.parentNode.removeChild(actp);actp=null;return}
  actp=document.createElement('div');actp.id='actp';actp.innerHTML='…';document.body.appendChild(actp);actPoll()},false);
 document.addEventListener('click',function(e){if(!actp)return;var n=e.target;
  if(n.className=='x'){e.preventDefault();actp.parentNode.removeChild(actp);actp=null;return}
  while(n&&n!=actp)n=n.parentNode;if(!n){actp.parentNode.removeChild(actp);actp=null}},false);
 actT=setTimeout(actPoll,act.className=='off'?8000:4000)}
/* "Show more": the server returns the next cards and the next button */
document.addEventListener('click',function(e){var a=closest(e.target,'more');if(!a)return;e.preventDefault();
 var w=a.parentNode;a.innerHTML='…';xhr('GET',a.getAttribute('data-u'),null,function(s,t){if(s!=200){a.innerHTML='!';return}
  var d=document.createElement('div');d.innerHTML=t;var g=w.parentNode;while(d.firstChild)g.insertBefore(d.firstChild,w);g.removeChild(w);waitThumbs()})},false);
/* previews that are still being made: reload them when ready */
var pend=[],chkT=null;
function waitThumbs(){pend=document.querySelectorAll('img[data-wait]');if(pend.length&&!chkT){tries=0;chk()}}
var tries=0;
function chk(){chkT=null;var ids=[];for(var i=0;i<pend.length;i++)if(pend[i].getAttribute('data-wait'))ids.push(pend[i].getAttribute('data-wait'));
 if(!ids.length||++tries>120)return;
 xhr('GET',D.P+'api/thumbs?ids='+ids.join(','),null,function(s,t){var r={};try{r=JSON.parse(t)}catch(e){}
  for(var i=0;i<pend.length;i++){var id=pend[i].getAttribute('data-wait');if(id&&r[id]){pend[i].src=D.P+'th/'+id+'.jpg?v='+r[id];pend[i].removeAttribute('data-wait')}}
  chkT=setTimeout(chk,5000)})}
waitThumbs();
})();
'''

PLAYER_JS = r'''
(function(){
var D=window.D,M=window.M$,v=M.$('v'),msg=M.$('pmsg'),pw=M.$('pwait');if(!v)return;
var IOS=/iP(ad|hone|od)/.test(navigator.userAgent),AND=/Android/i.test(navigator.userAgent);
var NOHLS=!IOS&&!v.canPlayType('application/vnd.apple.mpegurl')&&!!(window.MediaSource||window.ManagedMediaSource);
var TVM=!!M.TV;if(TVM)v.removeAttribute('controls');
var hls=null,gen=0,want=0,applied=true,armed=false,deferred=false,lastSave=0,mode='',origFailed=false;
function canOrig(){if(!D.mime)return false;var r=v.canPlayType(D.mime);return r=='probably'||r=='maybe'}
function fit(){var s=Math.min(screen.width,screen.height)*(window.devicePixelRatio||1),cap=s>=1000?1080:(s>=700?720:480);
 for(var i=0;i<D.qs.length;i++)if(D.qs[i]<=cap)return ''+D.qs[i];return ''+D.qs[D.qs.length-1]}
function pick(){var p=D.pref;if(p=='orig'||(p=='auto'&&canOrig()))return 'orig';
 if(p!='auto'){for(var i=0;i<D.qs.length;i++)if(D.qs[i]<=+p)return ''+D.qs[i];return ''+D.qs[D.qs.length-1]}return fit()}
function srcOf(m){return m=='orig'?D.P+'f/'+D.id+'/'+encodeURIComponent(D.name):D.P+'hls/'+D.id+'/'+m+'/a'+D.a+'/'+SID+'/index.m3u8'}
var SID=Math.random().toString(36).slice(2,10)||'x';
function useHls(cb){if(window.Hls)return cb();var sc=document.createElement('script');sc.src=D.P+'hls.min.js';sc.onload=cb;document.head.appendChild(sc)}
function detach(){if(hls){try{hls.destroy()}catch(e){}hls=null}}
function play(){var p=v.play();if(p&&p.catch)p.catch(function(){})}
/* nothing that starts transcoding happens before Play: hls.js loads only the playlist (autoStartLoad off),
   native HLS gets preload=none, the original only its metadata; the resume point is shown as a label meanwhile */
function load(m,t,go){mode=m;want=t||0;applied=!want;armed=!!go||m=='orig';var g=++gen;detach();var src=srcOf(m);msg.style.display='none';
 v.preload=(m=='orig'&&!IOS)?'metadata':'none';
 /* desktop Chrome/Safari play HLS themselves and fetch the first segments despite preload=none: they get the
    address only on Play (our button over the frame, or their own control) */
 if(!go&&(TVM||(m!='orig'&&!IOS&&!NOHLS))){deferred=true;v.removeAttribute('src');try{v.load()}catch(e){}big(true);var q0=M.$('qsel');if(q0)q0.value=m;return}
 deferred=false;big(false);
 var qs=M.$('qsel');if(qs)qs.value=m;
 if(m!='orig'&&NOHLS){useHls(function(){if(g!=gen)return;
   var pol={default:{maxTimeToFirstByteMs:100000,maxLoadTimeMs:160000,timeoutRetry:{maxNumRetry:2,retryDelayMs:1000,maxRetryDelayMs:4000},errorRetry:{maxNumRetry:6,retryDelayMs:1000,maxRetryDelayMs:8000}}};
   var h=hls=new Hls({startPosition:want>0?want:-1,autoStartLoad:!!go,maxBufferLength:30,fragLoadPolicy:pol,playlistLoadPolicy:pol,manifestLoadPolicy:pol});
   h.on(Hls.Events.ERROR,function(e,d){if(!d.fatal||h!=hls)return;if(d.type==Hls.ErrorTypes.MEDIA_ERROR&&!h._r){h._r=1;h.recoverMediaError();return}fail()});
   h.loadSource(src);h.attachMedia(v);if(go)play()});return}
 v.src=src;v.load();if(go)play()}
function big(on){var b=M.$('pbig');if(b)b.style.display=on?'block':'none';v.className=v.className.replace(/(^| )big( |$)/g,' ')+(on?' big':'')}
function go(){if(deferred){deferred=false;big(false);load(mode,want,true)}else play()}
var pb=M.$('pbig');if(pb)pb.onclick=function(e){e.preventDefault();go()};
v.addEventListener('play',function(){if(deferred){go();return}if(!armed){armed=true;if(hls&&!hls._go){hls._go=1;hls.startLoad(want>0?want:-1)}apply()}
 var r=M.$('pres');if(r)r.style.display='none'},false);
function apply(){if(applied||!armed)return;var ok=false;try{var s=v.seekable;ok=s&&s.length&&s.end(s.length-1)>=want-1}catch(e){}
 if(ok||v.readyState>=1&&isFinite(v.duration)&&v.duration>=want){try{v.currentTime=want;applied=true}catch(e){}}}
['loadedmetadata','durationchange','canplay','progress'].forEach(function(n){v.addEventListener(n,apply,false)});
function fail(){if(mode=='orig'&&!origFailed){origFailed=true;msg.innerHTML=D.t.orig_fail;msg.style.display='block';
  var t=v.currentTime||want;setTimeout(function(){load(fit(),t,true)},800);return}
 msg.innerHTML=D.t.err+'<br><a class="btn" href="#" id="rt">'+D.t.retry+'</a>';msg.style.display='block';
 M.$('rt').onclick=function(e){e.preventDefault();load(mode,v.currentTime||want,true)}}
v.addEventListener('error',function(){if(!hls)fail()},false);
/* waiting indicator */
var wT=null;function wOn(){clearTimeout(wT);wT=setTimeout(function(){pw.innerHTML=v.readyState?D.t.loading:D.t.prep;pw.style.display='block'},700)}
function wOff(){clearTimeout(wT);pw.style.display='none'}
v.addEventListener('waiting',wOn,false);v.addEventListener('seeking',wOn,false);
/* the transcoding this starts shows up in the header indicator right away */
['playing','seeked'].forEach(function(n){v.addEventListener(n,function(){if(M.act)setTimeout(M.act,1500)},false)});
['playing','pause','seeked','canplay','error','ended'].forEach(function(n){v.addEventListener(n,function(){if((n=='seeked'||n=='canplay')&&v.readyState<3)return;wOff()},false)});
/* position */
/* only a position that moved here is saved: a tab left open elsewhere does not overwrite a newer one on leaving */
var lastT=D.pos||0;
function save(f){var t=v.currentTime||0,now=+new Date;if(!f&&now-lastSave<10000)return;if(t<2||Math.abs(t-lastT)<1)return;lastSave=now;lastT=t;
 M.xhr('POST',D.P+'api/pos',M.enc({id:D.id,p:Math.floor(t),d:Math.floor(D.dur||v.duration||0)}))}
v.addEventListener('timeupdate',function(){save(false)},false);
v.addEventListener('pause',function(){save(true)},false);
v.addEventListener('playing',function(){big(false);if(!/(^| )pl( |$)/.test(v.className))v.className+=' pl'},false);
['pause','ended','emptied'].forEach(function(n){v.addEventListener(n,function(){v.className=v.className.replace(/(^| )pl( |$)/g,' ')},false)});
window.addEventListener('pagehide',function(){save(true)},false);
/* controls */
var qs=M.$('qsel');if(qs){var o=qs.querySelector('option[value=orig]');if(o&&!canOrig())o.text=D.t.orig_no;
 qs.onchange=function(){origFailed=false;load(qs.value,v.currentTime||want,!v.paused);M.xhr('POST',D.P+'api/set',M.enc({q:qs.value}))}}
var as=M.$('asel');if(as)as.onchange=function(){D.a=+as.value;load(mode=='orig'?fit():mode,v.currentTime||want,!v.paused)};
var cs=M.$('csel');if(cs)cs.onchange=function(){var tr=v.textTracks||[],key=cs.value;
 for(var i=0;i<tr.length;i++)tr[i].mode='disabled';if(!key)return;
 var el=M.$('tr-'+key);if(!el){el=document.createElement('track');el.kind='subtitles';el.id='tr-'+key;el.label=cs.options[cs.selectedIndex].text;
  el.srclang='xx';el.src=D.P+'sub/'+D.id+'/'+key+'.vtt';v.appendChild(el)}
 setTimeout(function(){for(var i=0;i<tr.length;i++)tr[i].mode=(tr[i].label==el.label)?'showing':'disabled'},300)};
var ap=M.$('ap');if(ap)ap.onchange=function(){M.xhr('POST',D.P+'api/set',M.enc({ap:ap.checked?1:0}))};
v.addEventListener('ended',function(){M.xhr('POST',D.P+'api/pos',M.enc({id:D.id,p:Math.floor(D.dur||0),d:Math.floor(D.dur||0),w:1}));
 if(ap&&ap.checked&&D.next)location.href=D.P+'watch/'+D.next+'?play=1'},false);
/* external player: the built-in one stops (and its encoder with it, it would only take the NAS bandwidth the
   external player needs); on Android the app is chosen by an intent with the resume position (MX Player: int,
   VLC: long milliseconds), VLC is asked for by its package name */
var url=location.protocol+'//'+location.host+D.P+'f/'+D.id+'/'+encodeURIComponent(D.name);
function leave(){var t=v.currentTime||want||0;save(true);try{v.pause()}catch(e){}
 M.xhr('POST',D.P+'api/stop',M.enc({id:D.id,s:SID}));if(mode&&mode!='orig')load(mode,t,false)}   /* re-armed, loads again on Play */
function at(){var t=v.currentTime||0;if(t<2)t=want||0;return Math.floor(t*1000)}
function intent(extra,path){return 'intent://'+location.host+(path||D.P+'f/'+D.id+'/'+encodeURIComponent(D.name))+'#Intent;scheme='+location.protocol.replace(':','')+
 ';type=video/*;S.title='+encodeURIComponent(D.title)+';'+extra+'end'}
/* "compatible": the film remuxed for any player (video copied when it is H.264, sound to AAC), seekable */
var xc=M.$('xcmp');if(xc)xc.onclick=function(){var h=cmpPath();
 if(AND)xc.href=intent('i.position='+at()+';',h);
 else if(IOS)xc.href='vlc-x-callback://x-callback-url/stream?url='+encodeURIComponent(location.protocol+'//'+location.host+h);
 else xc.href=D.P+'m3u/'+D.id+'.m3u?c='+D.a;leave()};
/* Android players (MX Player, Samsung's) cannot play Dolby / DTS sound: for such a track the plain button gives the
   compatible stream too; VLC (its own button) plays the original */
function dolby(){return /^(ac3|eac3|dts|truehd|mlp)$/.test((D.ac||[])[D.a]||'')}
function cmpPath(){return D.P+'cmp/'+D.id+'/a'+D.a+'/'+encodeURIComponent(D.title.replace(/[\/\\?#%]/g,' '))+'.ts'}
var ex=M.$('xpl');if(ex){
 if(IOS)ex.href='vlc-x-callback://x-callback-url/stream?url='+encodeURIComponent(url);
 else if(!AND)ex.href=D.P+'m3u/'+D.id+'.m3u';
 ex.onclick=function(){if(AND)ex.href=intent('i.position='+at()+';',dolby()?cmpPath():'');leave()}}
var vl=M.$('xvlc');if(vl){
 if(IOS)vl.href='vlc-x-callback://x-callback-url/stream?url='+encodeURIComponent(url);
 else if(!AND)vl.href='vlc://'+url;
 vl.onclick=function(){if(AND)vl.href=intent('package=org.videolan.vlc;l.position='+at()+';');leave()}}
var lk=M.$('xlink');if(lk)lk.onclick=function(e){e.preventDefault();window.prompt(D.t.copy,url)};
/* TV: the player takes the whole screen while playing; OK pauses, left/right seek (longer when held),
   up/down show the bar, Back leaves the full screen; the app's media keys come as tvKey() */
if(TVM){var osd=document.createElement('div');osd.id='osd';osd.innerHTML='<span class="st"></span><b></b><span class="tm"></span><i class="ob"><i></i></i>';
 M.$('pw').appendChild(osd);osd.querySelector('b').innerHTML=document.title.replace(/</g,'&lt;');var osdT=null,held=0;
 function fmt(x){x=Math.max(0,Math.floor(x||0));var h=Math.floor(x/3600),m=Math.floor(x/60)%60,s=x%60;return (h?h+':'+(m<10?'0':''):'')+m+':'+(s<10?'0':'')+s}
 function osdDraw(){var d=v.duration||D.dur||0;osd.querySelector('.tm').innerHTML=fmt(v.currentTime)+' / '+fmt(d);
  osd.querySelector('.ob i').style.width=(d?Math.min(100,100*v.currentTime/d):0)+'%';osd.querySelector('.st').innerHTML=v.paused?'&#10074;&#10074;':''}
 function osdOn(){osdDraw();osd.className='on';clearTimeout(osdT);if(!v.paused)osdT=setTimeout(function(){osd.className=''},3500)}
 v.addEventListener('timeupdate',function(){if(osd.className)osdDraw()},false);
 v.addEventListener('pause',function(){osdOn()},false);
 v.addEventListener('play',function(){var h=document.documentElement;if(!/ tvp/.test(h.className))h.className+=' tvp';osdOn()},false);
 function leave(){var h=document.documentElement;h.className=h.className.replace(/ tvp/g,'');if(!v.paused)v.pause();big(true);var b=M.$('pbig');if(b)b.focus()}
 v.addEventListener('ended',function(){if(!(ap&&ap.checked&&D.next))leave()},false);
 function seek(dt){var d=v.duration||D.dur||0,t=Math.max(0,Math.min((v.currentTime||0)+dt,d?d-1:1e9));v.currentTime=t;want=t;osdOn()}
 function toggle(){if(deferred)go();else if(v.paused)play();else v.pause();osdOn()}
 M.tvPlayerKey=function(e){if(!/ tvp/.test(document.documentElement.className))return false;var k=e.keyCode;
  if(k==13||k==32){toggle();e.preventDefault();return true}
  if(k==37||k==39){held=e.repeat?held+1:0;seek((k==39?1:-1)*(held>20?120:held>6?60:held>2?30:10));e.preventDefault();return true}
  if(k==38||k==40){osdOn();e.preventDefault();return true}
  if(k==27){leave();e.preventDefault();return true}return false};
 M.onBack(function(){if(/ tvp/.test(document.documentElement.className)){leave();return true}return false});
 window.tvKey=function(n){if(n=='playpause')toggle();else if(n=='play'){if(deferred)go();else play()}else if(n=='pause')v.pause();
  else if(n=='ff')seek(30);else if(n=='rew')seek(-30);else if(n=='next'&&D.next)location.href=D.P+'watch/'+D.next+'?play=1';
  else if(n=='prev'&&D.prev)location.href=D.P+'watch/'+D.prev+'?play=1'}}
/* start */
load(pick(),D.pos,D.autoplay);
function ptm(x){x=Math.floor(x);var h=Math.floor(x/3600),m=Math.floor(x/60)%60,s=x%60;return (h?h+':'+(m<10?'0':''):'')+m+':'+(s<10?'0':'')+s}
var pr=M.$('pres');if(pr){if(D.pos>0&&!D.autoplay){pr.innerHTML=D.t.resume+' '+ptm(D.pos);pr.style.display='block';
 pr.onclick=function(){go()}}}
})();
'''


def page(s, title, body, active='', data=None, scripts=''):
    d = {'P': P}
    d.update(data or {})
    nact = len(play.activity()) + (1 if lib.busy() else 0)
    # the catalogue is the start page; "Files" is the folder view (what the start page used to be)
    nav = ''.join('<a href="%s" class="%s"><i>%s</i><span>%s</span></a>' % (
        P + ('' if k == 'catalog' else k), 'on' if k == active or (k == 'catalog' and active == 'home') else '', ICON[k], T(s, k))
        for k in ('catalog', 'files', 'settings'))
    th = theme_of(s)
    ph, night = T(s, 'search'), ''
    if th in seasons.PH:
        ph = seasons.PH[th][LANGS.index(s['lg'])]
    elif th == 'fools':
        ph = ph[::-1]
    elif th:
        night = seasons.NIGHT[LANGS.index(s['lg'])]
    back = '' if active == 'home' else '<a id="bk" href="%s" onclick="if(history.length>1){history.back();return false}">%s</a>' % (P, ICON['back'])
    return ('<!DOCTYPE html><html lang="%s"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="apple-mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">'
            '<meta name="apple-mobile-web-app-title" content="%s">'
            '<link rel="apple-touch-icon" href="%sicon.png"><link rel="icon" href="%sicon.png">'
            '<title>%s</title><style>%s%s</style>'
            '<script>try{if(/MediaLibApp\\/\\S+ \\(tv\\)/.test(navigator.userAgent)||localStorage.tv=="1")document.documentElement.className+=" tv"}catch(e){}'
            # old iPads (iOS 5-10): the seasonal pictures stay still, constant repainting costs them too much
            'if(/(iPad|iPhone|iPod).* OS [5-9]_|(iPad|iPhone|iPod).* OS 10_/.test(navigator.userAgent))document.documentElement.className+=" old"</script>'
            '</head><body>'
            '<div id="hd">%s<a class="logo" href="%s">%s<span>%s</span></a>'
            '<form id="sf" action="%ssearch" autocomplete="off"><input name="q" type="search" placeholder="%s" value="%s"%s>'
            '<button>%s</button></form>%s<span id="nav">%s</span>'
            '<a id="act" href="#" class="%s" title="%s">%s</a><a id="who" href="%swho">%s</a></div>'
            '%s<script>window.D=%s;</script><script>%s</script>%s</body></html>') % (
        s['lg'], esc(T(s, 'app')), P, P, esc(title), CSS, seasons.css(th), back, P, ICON['logo'], T(s, 'app'), P, esc(ph),
        esc(d.get('sq', '')), (' data-n="%s"' % esc(night)) if night else '', ICON['search'],
        # late evening by the device's clock: another hint in the empty field
        '<script>(function(){var i=document.querySelector("#sf input"),h=new Date().getHours();'
        'if(i&&i.getAttribute("data-n")&&(h>=22||h<4))i.placeholder=i.getAttribute("data-n")})()</script>' if night else '', nav, '' if nact else 'off', T(s, 'act'), ICON['act'], P, avatar(REQ.uid),
        body, json.dumps(d, ensure_ascii=False).replace('</', '<\\/'), JS, scripts)


def share_thumb(i):
    """A preview chosen for one copy of a movie goes to its other copies too (the same part of each): they are one
    movie and show one picture."""
    vs = meta.versions(i)
    me = next((u for u in vs if i in u), None)
    r = lib.q1('SELECT thumb, thumb_t FROM files WHERE id=?', (i,))
    if len(vs) < 2 or not me or not r or r['thumb'] != 1:
        return 0
    k, n = me.index(i), 0
    for u in vs:
        if u is me or len(u) != len(me):
            continue
        try:
            os.makedirs(os.path.dirname(lib.thumb_path(u[k])), exist_ok=True)
            shutil.copyfile(lib.thumb_path(i), lib.thumb_path(u[k]) + '.tmp')
            os.replace(lib.thumb_path(u[k]) + '.tmp', lib.thumb_path(u[k]))
        except OSError:
            continue
        lib.ex("UPDATE files SET thumb=1, thumb_t=?, err='' WHERE id=?", (r['thumb_t'], u[k]))
        n += 1
    return n


def thumb_img(f, cls=''):
    if f['thumb'] == 1:
        return '<img src="%sth/%s.jpg?v=%d" alt="" loading="lazy"%s>' % (P, f['id'], int(f['thumb_t'] * 10), cls)
    return '<img src="%sth/%s.jpg" alt="" data-wait="%s"%s>' % (P, f['id'], f['id'], cls) if f['thumb'] in (0, 3) else \
        '<img src="%sth/%s.jpg" alt=""%s>' % (P, f['id'], cls)


def res_label(f):
    h = f['h'] or 0
    return '4K' if h >= 1600 else ('1080p' if h >= 1000 else ('720p' if h >= 700 else ('SD' if h else '')))


def poster_over(fid, series=False):
    """A movie's TMDB poster over the left part of its preview frame (episodes keep just their frames)."""
    m = meta.get(fid)
    if not m or (m['kind'] == 'tv') != series:
        return ''
    u = art_url('poster', m.get('poster'))
    return '<img class="pso" src="%s" alt="" loading="lazy">' % u if u else ''


def part_title(s, f):
    """The title of a file; for a movie in several files, with which part it is ("Shogun · part 2/8")."""
    t = meta.display_title(f)
    pts = meta.parts(f['id'])
    if len(pts) > 1 and f['id'] in pts:
        t += ' · %s/%d' % (T(s, 'part_t') % (pts.index(f['id']) + 1), len(pts))
    return t


def file_card(s, f, sub='', sub_html=None, whole=False):
    pos = POS().get(f['id']) or {}
    watched = pos.get('w')
    pct = int(100 * pos['p'] / f['dur']) if pos.get('p') and f['dur'] and not watched else 0
    ep = lib.episode(f['name'])
    nv = len(meta.versions(f['id']))
    return ('<div class="card%s%s" data-id="%s"><a class="th" href="%swatch/%s">%s%s%s%s%s%s%s%s%s</a><a class="t" href="%swatch/%s">%s</a><small>%s</small></div>') % (
        ' w' if watched else '', ' tr' if f['id'] in play.busy_ids() else '', f['id'], P, f['id'], thumb_img(f), poster_over(f['id']),
        '<span class="trc" title="%s">%s</span>' % (T(s, 'act_tr'), ICON['act']),
        '<span class="ep">S%02dE%02d</span>' % ep if ep else '',
        '<span class="res">%s</span>' % res_label(f) if res_label(f) else '',
        '<span class="dur">%s</span>' % fmt_dur(f['dur']) if f['dur'] else '',
        '<i class="pg"><i style="width:%d%%"></i></i>' % pct if pct else '',
        '<span class="wd">&#10003;</span>' if watched else '',
        '<span class="vers" title="%s">%s%d</span>' % (T(s, 'copies_t') % nv, ICON['copies'], nv) if nv > 1 else '',
        P, f['id'], esc(meta.display_title(f) if whole else part_title(s, f)), sub_html if sub_html is not None else esc(sub))


FAN = 4          # defaults of a profile's folder fan: posters at most, degrees between the outer cards
FAN_DEG = 21
STRIP_FROM = 6   # more posters than this: a straight overlapping row instead of the fan, without the frames behind


def PREFS():
    """Settings of the current profile (kept with its positions): fan_n, fan_deg."""
    return db.data.setdefault(REQ.uid, {'pos': {}}).setdefault('prefs', {})


def poster_stack(rows):
    """Posters of the movies and series inside a folder (newest first, each poster once): one poster lies over the
    left part of the collage like on a movie card; two or more are fanned out like slightly turned playing cards."""
    pr = PREFS()
    fan_n, fan_deg = int(pr.get('fan_n', FAN)), float(pr.get('fan_deg', FAN_DEG))
    rnd = pr.get('fan_ord') == 'random'
    if fan_n <= 0:
        return ''
    seen, urls = set(), []
    for r in sorted(rows, key=lambda r: -(r['mtime'] or 0)):
        m = meta.get(r['id'])
        if not m or not m.get('poster') or m['poster'] in seen:
            continue
        u = art_url('poster', m['poster'])
        if u:
            seen.add(m['poster'])
            urls.append(u)
            if len(urls) >= fan_n and not rnd:
                break
    if rnd:                  # any of the folder's posters, shuffled on every page load
        random.shuffle(urls)
        urls = urls[:fan_n]
    if not urls:
        return ''
    if len(urls) == 1:
        return '<img class="pso" src="%s" alt="" loading="lazy">' % urls[0]
    n = len(urls)
    if n > STRIP_FROM:       # many: a straight row over the whole card, the newest on the left and on top
        w = 37.5             # % of the card width a full-height 2:3 poster takes on a 16:9 card
        return '<span class="strip">%s</span>' % ''.join(
            '<img src="%s" alt="" loading="lazy" style="left:%.2f%%">' % (urls[k], k * (100 - w) / (n - 1)) for k in range(n - 1, -1, -1))
    span = min(45.0, 10.0 + 5.0 * (n - 1))   # % of the card width the left edges cover: denser with more posters
    out = ''
    for k, u in enumerate(urls):
        a = (k / (n - 1) - 0.5) * fan_deg    # the fan opens around the middle card
        out += ('<img src="%s" alt="" loading="lazy" style="left:%.1f%%;-webkit-transform:rotate(%.1fdeg);transform:rotate(%.1fdeg)">'
                % (u, 4 + k * span / (n - 1), a, a))
    return '<span class="fan">%s</span>' % out


def dir_card(s, d, title=None, sub=None, over='', href=None, rows=None):
    ids = json.loads(d['thumbs'] or '[]')
    fs = {r['id']: r for r in lib.q('SELECT id,thumb,thumb_t FROM files WHERE id IN (%s)' % ','.join('?' * len(ids)), ids)} if ids else {}
    imgs = [fs[i] for i in ids if i in fs]
    if len(imgs) >= 4:
        inner = '<span class="col">%s</span>' % ''.join(thumb_img(f) for f in imgs[:4])
    elif imgs:
        inner = thumb_img(imgs[0])
    else:
        inner = ''
    sub_rows = rows if rows is not None else lib.q("SELECT id, mtime FROM files WHERE dir=? OR dir LIKE ? ESCAPE '\\'", (d['path'], like_prefix(d['path'])))
    st = poster_stack(sub_rows)
    inner = st if st.startswith('<span class="strip">') else inner + (st or over)
    seen = sum(1 for i in sub_rows if (POS().get(i['id']) or {}).get('w'))
    url = href or P + 'd/' + urllib.parse.quote(d['path'])
    if sub is None:
        sub = '%d %s%s' % (d['n'], T(s, 'files').lower(), (' · %s: %d' % (T(s, 'watched').lower(), seen)) if seen else '')
    return ('<div class="card"><a class="th" href="%s">%s<span class="fic">%s</span></a><a class="t" href="%s">%s</a>'
            '<small>%s</small></div>') % (esc(url), inner, ICON['folder'], esc(url), esc(title or lib.dir_title(d['name'])), sub)


def collage_ids(dirs):
    """Files shown in the folder collages, so their previews are made first."""
    ids = [i for d in dirs for i in json.loads(d['thumbs'] or '[]')]
    if not ids:
        return []
    return [r['id'] for r in lib.q('SELECT id FROM files WHERE thumb=0 AND id IN (%s)' % ','.join('?' * len(ids)), ids)]


def like_prefix(p):
    return p.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '/%'


def grid(s, cards, cls='grid'):
    return '<div class="%s">%s</div>' % (cls, ''.join(cards)) if cards else '<p class="pad muted">%s</p>' % T(s, 'empty')


# ================================================================ pages
def scanning_note(s):
    if lib.STATUS['phase'] != 'idle' and not lib.q1('SELECT 1 FROM files LIMIT 1'):
        return '<p class="pad muted">%s</p>' % T(s, 'scanning')
    return ''


def continue_row(s):
    """Started and not finished, the latest first."""
    cont = sorted(((k, v) for k, v in POS().items() if not v.get('w') and v.get('p', 0) > 10), key=lambda kv: -kv[1].get('t', 0))[:16]
    if not cont:
        return ''
    fs = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(cont)), [k for k, _ in cont])}
    cards = [file_card(s, fs[k], ago(s, v['t'])) for k, v in cont if k in fs]
    return '<h2>%s</h2>%s' % (T(s, 'continue'), grid(s, cards, 'hrow')) if cards else ''


def p_files(h, s, qs):
    """Browsing by hand: the source folders, what is being transcoded, the newest files."""
    body = scanning_note(s)
    roots = sorted(lib.q("SELECT * FROM dirs WHERE parent=''"), key=lambda d: lib.natkey(d['name']))
    body += '<h2>%s</h2>%s' % (T(s, 'folders'), grid(s, [dir_card(s, d) for d in roots]))
    ids, trs = trs_block(s)
    body += '<div id="trs" data-ids="%s">%s</div>' % (','.join(ids), trs)
    new = lib.q('SELECT * FROM files ORDER BY mtime DESC LIMIT ?', (NEW_PAGE,))
    if new:
        body += '<h2>%s</h2><div class="grid">%s%s</div>' % (T(s, 'new'), new_cards(s, new), more_btn(s, NEW_PAGE, len(new)))
    lib.want_thumbs([f['id'] for f in new if f['thumb'] == 0] + collage_ids(roots))
    return page(s, T(s, 'files'), body, 'files')


NEW_PAGE = 20

# holiday shelves on the home page: collections named like (any part), TMDB keywords (exact), genres (exact, any language)
SHELF = {
    'newyear': (('новоріч', 'новогод', 'різдв', 'рождеств', 'christmas', 'new year', 'xmas'),
                ('christmas', 'christmas eve', 'christmas party', 'christmas spirit', 'christmas tree', 'santa claus', 'new year', "new year's eve"), ()),
    'halloween': (('гелловін', 'хелловін', 'хэллоуин', 'halloween', 'жахи', 'ужас', 'horror'),
                  ('halloween', 'haunted house', 'trick or treating', 'zombie', 'vampire', 'supernatural horror', 'slasher'), ('жахи', 'ужасы', 'horror')),
    'valentine': (('романт', 'кохан', 'любов', 'romance', 'love'),
                  ('romantic comedy', 'love at first sight', "valentine's day", 'love triangle', 'wedding'),
                  ('мелодрама', 'romance')),
}


def shelf(s):
    """In the days of a holiday: a row of what the library has for it (a matching collection first, then the entries with
    its TMDB keywords, then its genre)."""
    th = theme_of(s)
    if th not in SHELF:
        return ''
    names, kws, genres = SHELF[th]
    by = {x['key']: x for x in meta.items()}
    out, link = [], ''
    for c in sorted(colls.all_(), key=lambda c: lib.natkey(c['name'])):
        if any(w in c['name'].casefold() for w in names):
            its = coll_items(c, by)
            out += [x for x in its if x not in out]
            link = link or '%scoll/%d' % (P, c['id'])
    for e in sorted(colls.kw_index().values(), key=lambda e: -len(e['items'])):
        if e['name'].casefold() in kws:
            out += [by[x['key']] for x in sorted(e['items'], key=lambda x: lib.natkey(x['title'])) if x['key'] in by and by[x['key']] not in out]
    if genres:
        out += sorted((x for x in by.values() if x not in out and any(g.casefold() in genres for g in x['genres'])), key=lambda x: -x['added'])
    out = out[:24]
    if not out:
        return ''
    fids = [x['fids'][0] for x in out]
    files = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(fids)), fids)}
    h = T(s, 'shelf_' + th)
    return '<h2>%s</h2>%s' % (('<a href="%s">%s</a>' % (link, h)) if link else h, grid(s, [item_card(s, x, files) for x in out], 'hrow'))


def trs_block(s):
    """Home page: videos being transcoded now, each with a link to its folder. Returns (ids, html)."""
    acts = {}
    for a in play.activity():
        acts.setdefault(a['id'], []).append(a)
    if not acts:
        return [], ''
    fs = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(acts)), list(acts))}
    cards = []
    for i in sorted(acts, key=lambda i: min(a['idle'] for a in acts[i])):
        f = fs.get(i)
        if not f:
            continue
        sub = '<a href="%sd/%s">%s</a> · %s' % (P, urllib.parse.quote(f['dir']), esc(lib.dir_title(f['dir'].split('/')[-1])),
                                             ', '.join('%dp %s' % (a['q'], fmt_dur(a['done'] * play.SEG)) for a in acts[i]))
        cards.append(file_card(s, f, sub_html=sub))
    ids = sorted(fs)
    return ids, '<h2>%s</h2><div class="grid">%s</div>' % (T(s, 'trs_h'), ''.join(cards)) if cards else ''



def new_cards(s, rows):
    return ''.join(file_card(s, f, lib.dir_title(os.path.dirname(f['path']).split('/')[-1])) for f in rows)


def more_btn(s, offset, got):
    if got < NEW_PAGE:
        return ''
    return '<div class="morew"><a href="#" class="btn more" data-u="%snew?o=%d">%s</a></div>' % (P, offset, T(s, 'more'))


def p_new(h, s, qs):
    """Next page of recently added files (cards + the next button), inserted by the "More" button."""
    o = max(0, int(qs.get('o') or 0))
    rows = lib.q('SELECT * FROM files ORDER BY mtime DESC LIMIT ? OFFSET ?', (NEW_PAGE, o))
    lib.want_thumbs([f['id'] for f in rows if f['thumb'] == 0])
    return new_cards(s, rows) + more_btn(s, o + NEW_PAGE, len(rows))


def crumbs(s, path, last_link=False):
    parts = path.split('/') if path else []
    out = ['<a href="%sfiles">%s</a>' % (P, T(s, 'files'))]
    for k in range(len(parts) - 1):
        out.append('<a href="%sd/%s">%s</a>' % (P, urllib.parse.quote('/'.join(parts[:k + 1])), esc(lib.dir_title(parts[k]))))
    if last_link and parts:
        out.append('<a href="%sd/%s">%s</a>' % (P, urllib.parse.quote(path), esc(lib.dir_title(parts[-1]))))
        return '<div class="crumbs">%s</div>' % ' / '.join(out)
    return '<div class="crumbs">%s<b>%s</b></div>' % (' / '.join(out), esc(lib.dir_title(parts[-1])) if parts else '')


def p_dir(h, s, path):
    d = lib.q1('SELECT * FROM dirs WHERE path=?', (path,))
    if not d:
        return None
    subs = sorted(lib.q('SELECT * FROM dirs WHERE parent=?', (path,)), key=lambda x: lib.natkey(x['name']))
    files = sorted(lib.q('SELECT * FROM files WHERE dir=?', (path,)), key=lambda f: lib.natkey(f['name']))
    lib.want_thumbs([f['id'] for f in files if f['thumb'] == 0][:60] + collage_ids(subs))
    body = crumbs(s, path)
    if subs:
        body += grid(s, [dir_card(s, x) for x in subs])
    if files:
        seen = sum(1 for f in files if (POS().get(f['id']) or {}).get('w'))
        body += '<h2>%s <small class="muted" style="font-weight:normal;font-size:14px">%d%s</small></h2>' % (
            T(s, 'files'), len(files), (' · %s: %d' % (T(s, 'watched').lower(), seen)) if seen else '')
        body += grid(s, [file_card(s, f, human_size(f['size'])) for f in files])
    return page(s, lib.dir_title(d['name']), body, 'files')


def p_search(h, s, qs):
    qq = (qs.get('q') or '').strip()
    words = qq.casefold().split()
    res = []
    ppl = []
    if words:
        names = {r['fid']: r['n'].casefold() for r in lib.q('SELECT c.fid, group_concat(p.name, \' \') n FROM credits c '
                                                             'JOIN people p ON p.id=c.pid GROUP BY c.fid')}
        for r in lib.q('SELECT * FROM files'):
            hay = r['path'].casefold().replace('.', ' ').replace('_', ' ') + ' ' + meta.search_text(r['id']) + ' ' + names.get(meta.src(r['id']), '')
            if all(w in hay for w in words):
                res.append(r)
        ppl = [r for r in lib.q('SELECT * FROM people ORDER BY name') if all(w in r['name'].casefold() for w in words)][:40]
        res.sort(key=lambda f: lib.natkey(f['path']))
    dres = [d for d in lib.q("SELECT * FROM dirs WHERE path!=''") if words and all(w in d['path'].casefold() for w in words)
            and all(w in d['name'].casefold() for w in words)]
    body = '<div class="crumbs"><b>%s: %s</b></div>' % (T(s, 'search'), esc(qq))
    if ppl:
        body += '<div class="chips pad">%s</div>' % ''.join('<a href="%sperson/%d">%s</a>' % (P, r['id'], esc(r['name'])) for r in ppl)
    if dres:
        body += grid(s, [dir_card(s, d) for d in sorted(dres, key=lambda d: lib.natkey(d['path']))[:40]])
    body += grid(s, [file_card(s, f, os.path.dirname(f['path'])) for f in res[:300]]) if res else (
        '' if dres or ppl else '<p class="pad muted">%s</p>' % T(s, 'nores'))
    lib.want_thumbs([f['id'] for f in res[:60] if f['thumb'] == 0])
    return page(s, qq, body, data={'sq': qq})


MIME = {'.mp4': 'video/mp4', '.m4v': 'video/mp4', '.mov': 'video/mp4', '.webm': 'video/webm', '.mkv': 'video/x-matroska',
        '.ogv': 'video/ogg', '.avi': 'video/x-msvideo', '.ts': 'video/mp2t', '.m2ts': 'video/mp2t', '.wmv': 'video/x-ms-wmv',
        '.mpg': 'video/mpeg', '.mpeg': 'video/mpeg', '.flv': 'video/x-flv', '.3gp': 'video/3gpp'}


def codec_mime(f):
    """MIME type with codecs for canPlayType(), or '' when no browser plays this container."""
    ext = os.path.splitext(f['name'])[1].lower()
    vc, ac, prof = f['vcodec'], f['acodec'], (f['vprof'] or '').lower()
    if vc == 'h264':
        v = 'avc1.640028' if 'high' in prof else ('avc1.4d401f' if 'main' in prof else 'avc1.42e01e')
        if '10' in (f['pixfmt'] or ''):
            v = 'avc1.6e0028'
    elif vc == 'hevc':
        v = 'hvc1.2.4.L123.B0' if '10' in prof or '10' in (f['pixfmt'] or '') else 'hvc1.1.6.L123.B0'
    elif vc in ('vp8', 'vp9'):
        v = vc if vc == 'vp8' else 'vp09.00.10.08'
    elif vc == 'av1':
        v = 'av01.0.08M.08'
    else:
        return ''
    a = {'aac': 'mp4a.40.2', 'mp3': 'mp4a.69', 'ac3': 'ac-3', 'eac3': 'ec-3', 'opus': 'opus', 'vorbis': 'vorbis', 'flac': 'flac'}.get(ac, '')
    if ac and not a:
        return ''
    if ext in ('.mp4', '.m4v', '.mov'):
        base = 'video/mp4'
    elif ext == '.webm':
        base = 'video/webm'
    elif ext == '.mkv':
        base = 'video/x-matroska' if vc in ('h264', 'hevc') else 'video/webm'
    else:
        return ''
    return '%s; codecs="%s"' % (base, ','.join(x for x in (v, a) if x))


def ensure_probed(f):
    """A file opened before the background analysis reached it: analyse it now."""
    if f and f['probed'] in (0, 3):
        lib.probe_one(f['path'])
        f = lib.q1('SELECT * FROM files WHERE id=?', (f['id'],))
    return f


def siblings(f):
    """Previous and next for the buttons and autoplay: a movie in several files goes through its parts (and stops after
    the last), an episode through its series in season/episode order, across season folders; anything else through
    its folder."""
    m = meta.get(f['id'])
    ids = None
    if m and m['kind'] == 'movie':
        pts = meta.parts(f['id'])
        if len(pts) > 1:
            ids = pts
    elif m and m['kind'] == 'tv':
        key = meta.key_of(f['id'], m)
        eps = [x for x, mx in list(meta.CACHE.items()) if mx['kind'] == 'tv' and meta.key_of(x, mx) == key]
        if len(eps) > 1:
            rows = {r['id']: r for r in lib.q('SELECT id, dir, name FROM files WHERE id IN (%s)' % ','.join('?' * len(eps)), eps)}
            known = all(meta.CACHE[x]['episode'] for x in rows)
            ids = sorted(rows, key=lambda x: ((meta.CACHE[x]['season'], meta.CACHE[x]['episode']) if known else (0, 0),
                                              lib.natkey(rows[x]['dir'] + '/' + rows[x]['name'])))
    if not ids or f['id'] not in ids:
        ids = [x['id'] for x in sorted(lib.q('SELECT id,name FROM files WHERE dir=?', (f['dir'],)), key=lambda x: lib.natkey(x['name']))]
    i = ids.index(f['id']) if f['id'] in ids else -1
    return (ids[i - 1] if i > 0 else None), (ids[i + 1] if 0 <= i < len(ids) - 1 else None)


def version_sel(s, f):
    """Several copies of one movie (1080p and 720p, another folder): pick which one to watch, from the same moment."""
    vs = meta.versions(f['id'])
    if len(vs) < 2:
        return ''
    fs = {r['id']: r for r in lib.q('SELECT id, dir, h, w, size, vcodec FROM files WHERE id IN (%s)' % ','.join('?' * sum(len(u) for u in vs)),
                                    [x for u in vs for x in u])}
    opts = ''
    for u in vs:
        r = fs.get(u[0])
        if not r:
            continue
        lbl = ' · '.join(x for x in (res_label(r) or '?', (r['vcodec'] or '').upper(), human_size(sum((fs[x]['size'] or 0) for x in u if x in fs)),
                                      T(s, 'n_parts') % len(u) if len(u) > 1 else '', lib.dir_title(r['dir'].rsplit('/', 1)[-1])) if x)
        opts += '<option value="%s"%s>%s</option>' % (u[0], ' selected' if f['id'] in u else '', esc(lbl))
    return ('<select class="btn" id="vsel" title="%s" onchange="var v=document.getElementById(\'v\');'
            'location.href=D.P+\'watch/\'+this.value+\'?t=\'+Math.floor(v&&v.currentTime||D.pos||0)">%s</select>') % (T(s, 'version'), opts)


def cands_json(i):
    c = lib.CANDS.get(i) or {'gen': 0, 'items': [], 'done': True, 'n': 0}
    r = lib.q1('SELECT thumb_t FROM files WHERE id=?', (i,)) if re.match(r'^\w{12}$', i) else None
    return json.dumps({'gen': c['gen'], 'items': list(c['items']), 'done': c['done'], 'n': c['n'],
                       'cur': r['thumb_t'] if r else -1})


def meta_block(s, f):
    """Year, genres, overview, directors and cast under the title of the watch page."""
    m = meta.get(f['id'])
    if not m:
        return ''
    ln = []
    if m['kind'] == 'tv' and m['show']:
        ln.append('%s: <b>%s</b>' % (T(s, 'series'), esc(m['show'])))
    if m['year']:
        ln.append('<a href="%scatalog?y=%d">%d</a>' % (P, m['year'], m['year']))
    if m['otitle'] and m['otitle'] not in (m['title'], m['show']):
        ln.append(esc(m['otitle']))
    if m['genres']:
        ln.append(', '.join('<a href="%sgenre/%s">%s</a>' % (P, urllib.parse.quote(g), esc(g)) for g in m['genres']))
    if m['tmdb']:
        ln.append('<a href="https://www.themoviedb.org/%s/%d" target="_blank" rel="noopener">TMDB</a>' % ('tv' if m['kind'] == 'tv' else 'movie', m['tmdb']))
    cr = meta.credits(f['id'])
    dirs = [c for c in cr if c['job'] == 'director']
    cast = [c for c in cr if c['job'] == 'cast']
    out = '<div class="meta"><div class="ln">%s</div>' % ' · '.join(ln)
    pst = art_url('poster', m.get('poster'))
    bdr = art_url('backdrop', m.get('backdrop'))
    if m['overview']:
        out += '<p class="ov">%s</p>' % esc(m['overview'])
    if dirs:
        out += '<div class="ln">%s: %s</div>' % (T(s, 'creators' if m['kind'] == 'tv' else 'directors'), ', '.join(
            '<a href="%sperson/%d">%s</a>' % (P, c['id'], esc(c['name'])) for c in dirs))
    pts = meta.parts(f['id']) if m['kind'] == 'movie' else []
    if len(pts) > 1:
        out += '<div class="ln">%s: <span class="chips pts">%s</span></div>' % (T(s, 'parts'), ''.join(
            '<a href="%swatch/%s"%s>%d</a>' % (P, x, ' class="on"' if x == f['id'] else '', k + 1) for k, x in enumerate(pts)))
    cs = colls.of_key(meta.key_of(f['id'], m))
    if cs:
        out += '<div class="ln">%s: %s</div>' % (T(s, 'colls'), ', '.join('<a href="%scoll/%d">%s</a>' % (P, c['id'], esc(c['name'])) for c in cs))
    if cast:
        tr = people.roles_in([c['role'] for c in cast if c['role']], s['lg'])    # character names in the interface language
        out += '<div class="ln" style="margin-top:6px">%s:</div><div class="chips">%s</div>' % (T(s, 'cast'), ''.join(
            '<a href="%sperson/%d">%s%s</a>' % (P, c['id'], esc(c['name']), ('<small>%s</small>' % esc(tr.get(c['role'], c['role']))) if c['role'] else '')
            for c in cast))
    out += '</div>'
    if pst or bdr:
        out = '<div class="hero"%s><div class="sh">%s%s</div></div>' % (
            (' style="background-image:url(%s)"' % bdr) if bdr else '', ('<img class="pst" src="%s" alt="">' % pst) if pst else '', out)
    return out


def art_url(kind, pth):
    """URL of the local copy of a TMDB image, or '' when there is none."""
    if not pth or not os.path.exists(meta.art_file(kind, pth)):
        return ''
    return '%sart/%s/%s' % (P, kind, pth.lstrip('/'))


CAT_PAGE = 48


def cat_url(base, **kw):
    q = {k: v for k, v in kw.items() if v not in (None, '', 0)}
    return P + base + (('?' + urllib.parse.urlencode(q)) if q else '')


def item_watched(it):
    pos = POS()
    return sum(1 for f in it['fids'] if (pos.get(f) or {}).get('w'))


def item_card(s, it, files, lead=None):
    """A movie as its file card, a series as one card for its folder. lead: a first line of the caption (a person's
    role in it, on their page)."""
    sub = ([lead] if lead else []) + ([str(it['year'])] if it['year'] else [])
    if it['genres']:
        sub.append(', '.join(it['genres'][:3]))
    if it['kind'] == 'tv' and len(it['fids']) > 1:
        d = lib.q1('SELECT * FROM dirs WHERE path=?', (it['dir'],))
        if d:
            seen = item_watched(it)
            sub.append(T(s, 'n_eps') % len(it['fids']) + ((' · %s: %d' % (T(s, 'watched').lower(), seen)) if seen else ''))
            if series_owns(it):
                return dir_card(s, d, it['title'], esc(' · '.join(sub)), poster_over(it['fids'][0], True))
            # seasons side by side among other things (TVShows/Show.S01, TVShows/Show.S02): its own page, its own posters
            sd = lib.q1('SELECT * FROM dirs WHERE path=?', (series_dirs(it)[0],)) or d
            rows = lib.q('SELECT id, mtime FROM files WHERE id IN (%s)' % ','.join('?' * len(it['fids'])), it['fids'])
            return dir_card(s, sd, it['title'], esc(' · '.join(sub)), poster_over(it['fids'][0], True),
                            P + 'series?k=' + urllib.parse.quote(it['key']), rows)
    f = files.get(it['fids'][0])
    if not f:
        return ''
    if it['kind'] == 'movie' and len(it['fids']) > 1:
        sub.append(T(s, 'n_parts') % len(it['fids']))
    if it.get('nv', 1) > 1:
        sub.append(T(s, 'n_vers') % it['nv'])
    if it['kind'] == 'tv':
        sub.insert(0, it['title'])
    return file_card(s, f, ' · '.join(sub), whole=True)   # the movie as a whole: its parts are counted below the title


def series_dirs(it):
    return sorted({r['dir'] for r in lib.q('SELECT dir FROM files WHERE id IN (%s)' % ','.join('?' * len(it['fids'])), it['fids'])},
                  key=lib.natkey)


def series_owns(it):
    """Whether the folder common to a series' episodes holds nothing but that series (described as something else)."""
    mine = set(it['fids'])
    for r in lib.q("SELECT id FROM files WHERE dir=? OR dir LIKE ? ESCAPE '\\'", (it['dir'], like_prefix(it['dir']))):
        if r['id'] in mine:
            continue
        m = meta.get(r['id'])
        if m and meta.key_of(r['id'], m) != it['key']:
            return False
    return True


def p_series(h, s, qs):
    """A series whose seasons lie in separate folders without one of their own: those folders."""
    it = next((x for x in meta.items() if x['key'] == qs.get('k')), None)
    if not it:
        raise R(404, 'not found')
    cards = []
    for dp in series_dirs(it):
        d = lib.q1('SELECT * FROM dirs WHERE path=?', (dp,))
        if d:
            cards.append(dir_card(s, d))
    f = lib.q1('SELECT * FROM files WHERE id=?', (it['fids'][0],))
    body = ('<div class="crumbs"><a href="%scatalog?k=tv">%s</a> / <b>%s</b></div>%s%s') % (
        P, T(s, 'catalog'), esc(it['title']), grid(s, cards), meta_block(s, f) if f else '')
    return page(s, it['title'], body, 'catalog')


def cat_filter(s, qs, its, sdef='title'):
    """Apply the catalogue filters of the query string to the entries; returns (entries, filters)."""
    fl = {k: (qs.get(k) or '').strip() for k in ('q', 'g', 'y', 'p', 'k', 'w', 's')}
    out = its
    if fl['k'] in ('movie', 'tv'):
        out = [x for x in out if x['kind'] == fl['k']]
    if fl['g']:
        g = fl['g'].casefold()
        out = [x for x in out if any(y.casefold() == g for y in x['genres'])]
    m = re.match(r'^(\d{4})(?:-(\d{4}))?$', fl['y'])
    if m:
        y0, y1 = int(m.group(1)), int(m.group(2) or m.group(1))
        out = [x for x in out if y0 <= (x['year'] or 0) <= y1]
    if fl['p'].isdigit():
        pid = int(fl['p'])
        out = [x for x in out if pid in x['pids']]
    if fl['w'] in ('0', '1'):
        out = [x for x in out if (item_watched(x) == len(x['fids'])) == (fl['w'] == '1')]
    if fl['q']:
        names = {r['id']: r['name'].casefold() for r in lib.q('SELECT id, name FROM people')}
        words = fl['q'].casefold().split()
        def hay(x):
            return ' '.join([x['title'], x['otitle'], str(x['year'] or '')] + x['genres'] + [names.get(p, '') for p in x['pids']]).casefold()
        out = [x for x in out if all(w in hay(x) for w in words)]
    srt = fl['s'] or sdef
    if srt == 'year_d':
        out = sorted(out, key=lambda x: (-(x['year'] or 0), lib.natkey(x['title'])))
    elif srt == 'year_a':
        out = sorted(out, key=lambda x: (x['year'] or 9999, lib.natkey(x['title'])))
    elif srt == 'added':
        out = sorted(out, key=lambda x: -x['added'])
    else:
        out = sorted(out, key=lambda x: lib.natkey(x['title']))
    return out, fl


def cat_tabs(s, on):
    return '<div class="tabs">%s</div>' % ''.join('<a href="%s%s"%s>%s</a>' % (P, u, ' class="on"' if k == on else '', T(s, k))
                                                  for k, u in (('catalog', ''), ('colls', 'colls'), ('people', 'people'), ('genres', 'genres'), ('years', 'years')))


def p_catalog(h, s, qs, base='catalog', fixed=None, head='', sdef='title', lead=None):
    """The catalogue: described videos with filters and sorting. Person and genre pages are the same with one filter fixed."""
    qs = dict(qs)
    qs.update(fixed or {})
    its = meta.items()
    res, fl = cat_filter(s, qs, its, sdef)
    o = max(0, int(qs.get('o') or 0)) if (qs.get('o') or '').isdigit() else 0
    part = res[o:o + CAT_PAGE]
    fids = [f for x in part for f in x['fids'][:1]]
    files = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(fids)), fids)} if fids else {}
    lib.want_thumbs([i for i, f in files.items() if f['thumb'] == 0])
    cards = ''.join(item_card(s, x, files, lead(x) if lead else None) for x in part)
    keep = {k: v for k, v in fl.items() if v and k not in (fixed or {}) and not (k == 's' and v == sdef)}
    more = ('<div class="morew"><a href="#" class="btn more" data-u="%s">%s</a></div>' % (
        esc(cat_url(base, frag=1, o=o + CAT_PAGE, **keep)), T(s, 'more'))) if o + CAT_PAGE < len(res) else ''
    if qs.get('frag'):
        return cards + more
    # filters
    def sel(name, opts, cur):
        return '<select class="btn" name="%s" onchange="this.form.submit()">%s</select>' % (name, ''.join(
            '<option value="%s"%s>%s</option>' % (esc(v), ' selected' if v == cur else '', esc(l)) for v, l in opts))
    gc, yc = {}, {}
    for x in its:
        for g in x['genres']:
            gc[g] = gc.get(g, 0) + 1
        if x['year']:
            yc[x['year']] = yc.get(x['year'], 0) + 1
    yopts = [('', T(s, 'c_any_year'))]
    for dec in sorted({y // 10 * 10 for y in yc}, reverse=True):
        yopts.append(('%d-%d' % (dec, dec + 9), '%d–%d (%d)' % (dec, dec + 9, sum(n for y, n in yc.items() if dec <= y <= dec + 9))))
        yopts += [(str(y), ' %d (%d)' % (y, yc[y])) for y in sorted((y for y in yc if dec <= y <= dec + 9), reverse=True)]
    if fl['y'] and fl['y'] not in [v for v, _ in yopts]:
        yopts.append((fl['y'], fl['y']))
    form = '<form class="flt" method="get" action="%s%s">' % (P, base)
    form += '<input type="text" name="q" value="%s" placeholder="%s"> ' % (esc(fl['q']), T(s, 'c_find'))
    if 'k' not in (fixed or {}):
        form += sel('k', (('', T(s, 'c_all')), ('movie', T(s, 'c_movies')), ('tv', T(s, 'c_series'))), fl['k'])
    if 'g' not in (fixed or {}):
        form += sel('g', [('', T(s, 'c_any_genre'))] + [(g, '%s (%d)' % (g, n)) for g, n in sorted(gc.items(), key=lambda kv: lib.natkey(kv[0]))], fl['g'])
    if 'y' not in (fixed or {}):
        form += sel('y', yopts, fl['y'])
    form += sel('w', (('', T(s, 'c_any_w')), ('0', T(s, 'c_unw')), ('1', T(s, 'c_w'))), fl['w'])
    form += sel('s', (('title', T(s, 's_title')), ('year_d', T(s, 's_year_d')), ('year_a', T(s, 's_year_a')), ('added', T(s, 's_added'))), fl['s'] or sdef)
    if fl['p'] and 'p' not in (fixed or {}):
        pr = meta.person(int(fl['p'])) if fl['p'].isdigit() else None
        form += '<input type="hidden" name="p" value="%s">' % esc(fl['p'])
        if pr:
            form += '<span class="fchip">%s<a href="%s">&times;</a></span>' % (esc(pr['name']), esc(cat_url(base, **{k: v for k, v in keep.items() if k != 'p'})))
    form += '<button class="btn">%s</button>' % ICON['search']
    if keep:
        form += ' <a class="btn" href="%s%s">%s</a>' % (P, base, T(s, 'c_reset'))
    form += '</form>'
    body = (head or cat_tabs(s, 'catalog')) + form
    if not its:
        body += '<p class="pad muted">%s</p>' % T(s, 'c_empty')
    else:
        body += '<p class="pad muted" style="margin:4px 0">%s</p>' % (T(s, 'c_found') % len(res))
        body += ('<div class="grid">%s%s</div>' % (cards, more)) if cards else '<p class="pad muted">%s</p>' % T(s, 'nores')
    return body


def p_catalog_page(h, s, qs, base='catalog'):
    """The start page: the catalogue, and above it (without filters) what was started and the holiday shelf."""
    body = p_catalog(h, s, qs, base)
    if qs.get('frag'):
        return body
    plain = not any(qs.get(k) for k in ('q', 'k', 'g', 'y', 'w', 's', 'p', 'o'))
    top = (scanning_note(s) + continue_row(s) + shelf(s)) if plain else ''
    if top:
        tabs = cat_tabs(s, 'catalog')
        body = tabs + top + '<h2>%s</h2>' % T(s, 'catalog') + body[len(tabs):]
    return page(s, T(s, 'app') if base == '' else T(s, 'catalog'), body, 'home' if base == '' else 'catalog')


def fmt_date(d):
    """'1956-07-09' -> '09.07.1956'."""
    p = (d or '').split('-')
    return '.'.join(reversed(p)) if len(p) == 3 else (d or '')


def p_person(h, s, pid, qs):
    pr = meta.person(pid)
    if not pr:
        return None
    lead = person_roles(s, pid)
    if qs.get('frag'):
        return p_catalog(h, s, qs, 'person/%d' % pid, {'p': str(pid)}, sdef='year_d', lead=lead)
    its = [x for x in meta.items() if pid in x['pids']]
    roles = sorted({x['pids'][pid] for x in its})
    inf = people.ensure(pr['tmdb'], s['lg']) or {}
    ph = art_url('profile', inf.get('photo'))
    ln = [', '.join(T(s, 'as_dir' if r == 'director' else 'as_cast') for r in roles)] if roles else []
    if inf.get('born'):
        ln.append(fmt_date(inf['born']) + ((' – ' + fmt_date(inf['died'])) if inf.get('died') else ''))
    if inf.get('place'):
        ln.append(esc(inf['place']))
    if pr['tmdb']:
        ln.append('<a href="https://www.themoviedb.org/person/%d" target="_blank" rel="noopener">TMDB</a>' % pr['tmdb'])
    bio, trd, can_tr, tr_err = inf.get('bio') or '', False, False, False
    if bio and inf.get('lang') != s['lg']:      # not in the interface language: a translation on request ("Translate")
        tr = people.bio_tr(pr['tmdb'], s['lg'])
        if tr is None and qs.get('tr') == '1':
            tr = people.translate(pr['tmdb'], s['lg'])
            tr_err = tr is None
        if tr:
            bio, trd = tr, True
        else:
            can_tr = True
    if len(bio) > 600:                 # the beginning, the rest behind "More"
        cut = bio.rfind(' ', 0, 520)
        bio_html = ('<p class="ov">%s<span class="bmore">… <a href="#" onclick="var p=this.parentNode;p.style.display=\'none\';'
                    'p.nextSibling.style.display=\'inline\';return false">%s</a></span><span style="display:none">%s</span></p>') % (
            esc(bio[:cut]).replace('\n', '<br>'), T(s, 'bio_more'), esc(bio[cut:]).replace('\n', '<br>'))
    else:
        bio_html = '<p class="ov">%s</p>' % esc(bio).replace('\n', '<br>') if bio else ''
    if can_tr:
        bio_html += '<p style="margin:2px 0 0">%s<a class="btn" href="%sperson/%d?tr=1">%s</a></p>' % (
            ('<span style="color:#f66;margin-right:8px">%s</span>' % T(s, 'bio_tr_err')) if tr_err else '', P, pid, T(s, 'bio_tr_btn'))
    if trd:                            # a machine translation: say so, the original a tap away
        bio_html += ('<p class="muted" style="font-size:12.5px;margin:0">%s · <a href="#" onclick="var o=this.parentNode.nextSibling;'
                     'o.style.display=o.style.display==\'none\'?\'block\':\'none\';return false">%s</a></p><p class="ov" style="display:none">%s</p>') % (
            T(s, 'bio_tr'), T(s, 'bio_orig'), esc(inf['bio']).replace('\n', '<br>'))
    hero = ('<div class="hero pers"><div class="sh">%s<div class="meta"><h1 style="margin:0 0 4px">%s</h1><div class="ln">%s</div>%s</div></div></div>') % (
        ('<img class="pst" src="%s" alt="">' % ph) if ph else '<span class="pst pini">%s</span>' % esc(initials(pr['name'])),
        esc(pr['name']), ' · '.join(ln), bio_html)
    if s['lg'] != 'en' and (trd or any(r['role'] for r in lib.q("SELECT role FROM credits WHERE pid=? AND role!='' LIMIT 1", (pid,)))):
        end = '</div></div></div>'          # into the description column, after the biography
        hero = hero[:-len(end)] + '<p style="margin:8px 0 0"><a class="btn" href="%sperson/%d/tr">&#9998; %s</a></p>' % (P, pid, T(s, 'tr_edit')) + end
    head = cat_tabs(s, 'people') + '<div class="crumbs"><a href="%speople">%s</a> /</div>%s<div class="pad">%s</div>' % (P, T(s, 'people'), msg_line(qs), hero)
    body = p_catalog(h, s, qs, 'person/%d' % pid, {'p': str(pid)}, head, sdef='year_d', lead=lead)   # a filmography: the newest first
    return page(s, pr['name'], body, 'catalog')


def person_roles(s, pid):
    """A function: catalogue entry -> what this person is in it ("director", "as Severus Snape", both)."""
    cr = {}
    for r in lib.q('SELECT fid, job, role FROM credits WHERE pid=?', (pid,)):
        cr.setdefault(r['fid'], []).append((r['job'], r['role'] or ''))
    # character names in the interface language: translated once (all of this person's at a time) and kept
    tr = people.roles_in([x for v in cr.values() for _, role in v for x in re.split(r'\s*/\s*|,\s+', role)], s['lg'])

    def lead(it):
        fids = meta.entry_fids(it['fids'][0]) if it['kind'] == 'movie' else it['fids']
        jobs, roles = set(), []
        for f in fids:
            for job, role in cr.get(f, []):
                jobs.add(job)
                for x in re.split(r'\s*/\s*|,\s+', role):     # an episode's roles: "Rick / Morty", repeated per episode
                    x = tr.get(x, x)
                    if x and x not in roles:
                        roles.append(x)
        out = []
        if 'director' in jobs:
            out.append(T(s, 'creator' if it['kind'] == 'tv' else 'as_dir'))
        if roles:
            out.append(T(s, 'as_role') % ', '.join(roles[:3]) + (' …' if len(roles) > 3 else ''))
        elif 'cast' in jobs:
            out.append(T(s, 'as_cast'))
        return ' · '.join(out)
    return lead


def role_names(pid):
    """This person's character names as TMDB has them (each once)."""
    out = []
    for r in lib.q("SELECT role FROM credits WHERE pid=? AND role!=''", (pid,)):
        for x in re.split(r'\s*/\s*|,\s+', r['role']):
            if x and x not in out:
                out.append(x)
    return sorted(out, key=lib.natkey)


def p_person_tr(h, s, pid, qs):
    """Correct the translations shown on a person's page: their character names and the biography."""
    pr = meta.person(pid)
    if not pr or s['lg'] == 'en':
        return None
    names = role_names(pid)
    tr = people.roles_in(names, s['lg'])
    inf = people.info(pr['tmdb']) or {}
    rows = ''.join(('<div class="trr"><span class="muted">%s</span><input type="hidden" name="src%d" value="%s">'
                    '<input type="text" name="tr%d" value="%s"></div>') % (esc(n), k, esc(n), k, esc(tr.get(n, n))) for k, n in enumerate(names))
    bio = ''
    if inf.get('bio') and inf.get('lang') != s['lg']:
        bio = ('<label>%s</label><textarea name="bio" rows="12">%s</textarea><p class="muted" style="font-size:12.5px">%s</p>'
               '<details><summary class="muted">%s</summary><p class="muted" style="white-space:pre-wrap">%s</p></details>') % (
            T(s, 'tr_bio'), esc(people.bio_tr(pr['tmdb'], s['lg']) or ''), T(s, 'tr_bio_help'), T(s, 'bio_orig'), esc(inf['bio']))
    body = cat_tabs(s, 'people') + ('<div class="crumbs"><a href="%speople">%s</a> / <a href="%sperson/%d">%s</a> / <b>%s</b></div>'
                                    '<form class="ed" method="post" action="%sapi/person_tr"><input type="hidden" name="pid" value="%d">'
                                    '%s%s%s<p style="margin-top:14px"><button class="btn red">%s</button> <a class="btn" href="%sperson/%d">%s</a></p></form>') % (
        P, T(s, 'people'), P, pid, esc(pr['name']), T(s, 'tr_edit'), P, pid,
        ('<label>%s</label><p class="muted" style="font-size:12.5px;margin:0 0 6px">%s</p>%s' % (T(s, 'tr_roles'), T(s, 'tr_roles_help'), rows)) if names else '',
        bio, '', T(s, 'save'), P, pid, T(s, 'cancel'))
    return page(s, T(s, 'tr_edit'), body, 'catalog')


def initials(name):
    w = [x for x in name.split() if x[:1].isalpha()]
    return ''.join(x[0] for x in (w[:1] + w[-1:] if len(w) > 1 else w)).upper() or '?'


def p_genre(h, s, name, qs):
    head = cat_tabs(s, 'genres') + '<div class="crumbs"><a href="%sgenres">%s</a> / <b>%s</b></div>' % (P, T(s, 'genres'), esc(name))
    body = p_catalog(h, s, qs, 'genre/' + urllib.parse.quote(name), {'g': name}, head)
    return body if qs.get('frag') else page(s, name, body, 'catalog')


PPL_PAGE = 24


def person_card(s, pid, name, n, roles, inf):
    url = '%sperson/%d' % (P, pid)
    ph = art_url('profile', (inf or {}).get('photo'))
    img = ('<img src="%s" alt="" loading="lazy">' % ph) if ph else '<span class="pini">%s</span>' % esc(initials(name))
    sub = T(s, 'coll_n') % n + ((' · ' + T(s, 'as_dir')) if 'director' in roles else '')
    return '<div class="card pc"><a class="th" href="%s">%s</a><a class="t" href="%s">%s</a><small>%s</small></div>' % (
        url, img, url, esc(name), sub)


def p_people(h, s, qs):
    """Everyone in the credits of the catalogue: photo cards, filtered by name and role, sorted by count or name,
    loaded a page at a time ("Show more")."""
    its = meta.items()
    cnt, role = {}, {}
    for x in its:
        for pid, job in x['pids'].items():
            cnt[pid] = cnt.get(pid, 0) + 1
            role.setdefault(pid, set()).add(job)
    rows = {r['id']: r for r in lib.q('SELECT id, name, tmdb FROM people')}
    qq = (qs.get('q') or '').strip().casefold()
    r = qs.get('r') or ''
    srt = qs.get('s') or 'count'
    ppl = [pid for pid in cnt if pid in rows and (not qq or all(w in rows[pid]['name'].casefold() for w in qq.split()))
           and (not r or ('director' if r == 'dir' else 'cast') in role[pid])]
    ppl.sort(key=(lambda p: lib.natkey(rows[p]['name'])) if srt == 'name' else (lambda p: (-cnt[p], lib.natkey(rows[p]['name']))))
    o = int(qs['o']) if (qs.get('o') or '').isdigit() else 0
    part = ppl[o:o + PPL_PAGE]
    inf = people.infos()
    cards = ''.join(person_card(s, p, rows[p]['name'], cnt[p], role[p], inf.get(rows[p]['tmdb'])) for p in part)
    keep = {k: v for k, v in (('q', qs.get('q') or ''), ('r', r), ('s', srt if srt != 'count' else '')) if v}
    more = ('<div class="morew"><a href="#" class="btn more" data-u="%s">%s</a></div>' % (
        esc(cat_url('people', frag=1, o=o + PPL_PAGE, **keep)), T(s, 'more'))) if o + PPL_PAGE < len(ppl) else ''
    if qs.get('frag'):
        return cards + more
    people.fill_start(s['lg'])
    sel = lambda name, opts, cur: '<select class="btn" name="%s" onchange="this.form.submit()">%s</select>' % (name, ''.join(
        '<option value="%s"%s>%s</option>' % (v, ' selected' if v == cur else '', esc(l)) for v, l in opts))
    body = cat_tabs(s, 'people') + ('<form class="flt psrch" method="get" action="%speople"><input type="search" name="q" value="%s" placeholder="%s" autocomplete="off">'
                                    '<span>%s%s<button class="btn">%s</button></span></form>') % (
        P, esc(qs.get('q') or ''), T(s, 'ppl_find'), sel('r', (('', T(s, 'r_any')), ('cast', T(s, 'r_cast')), ('dir', T(s, 'r_dir'))), r),
        sel('s', (('count', T(s, 's_count')), ('name', T(s, 's_name'))), srt), ICON['search'])
    fl = people.FILL
    body += '<p class="pad muted" style="margin:4px 0">%s%s</p>' % (
        T(s, 'c_found') % len(ppl), (' · ' + T(s, 'ppl_fill') % (fl['done'], fl['total'])) if fl['running'] else '')
    body += ('<div class="grid">%s%s</div>' % (cards, more)) if cards else '<p class="pad muted">%s</p>' % T(s, 'nores')
    return page(s, T(s, 'people'), body, 'catalog')


def p_genres(h, s, qs):
    gc = {}
    for x in meta.items():
        for g in x['genres']:
            gc[g] = gc.get(g, 0) + 1
    body = cat_tabs(s, 'genres') + '<div class="chips pad" style="margin-top:10px">%s</div>' % ''.join(
        '<a href="%sgenre/%s">%s<small>%d</small></a>' % (P, urllib.parse.quote(g), esc(g), n)
        for g, n in sorted(gc.items(), key=lambda kv: (-kv[1], lib.natkey(kv[0]))))
    if not gc:
        body += '<p class="pad muted">%s</p>' % T(s, 'c_empty')
    return page(s, T(s, 'genres'), body, 'catalog')


def p_years(h, s, qs):
    yc = {}
    for x in meta.items():
        if x['year']:
            yc[x['year']] = yc.get(x['year'], 0) + 1
    body = cat_tabs(s, 'years') + '<div class="yrs">'
    for dec in sorted({y // 10 * 10 for y in yc}, reverse=True):
        ys = sorted((y for y in yc if dec <= y <= dec + 9), reverse=True)
        body += '<h3><a href="%scatalog?y=%d-%d&amp;s=year_d">%d–%d</a> <small>%d</small></h3><div class="chips">%s</div>' % (
            P, dec, dec + 9, dec, dec + 9, sum(yc[y] for y in ys),
            ''.join('<a href="%scatalog?y=%d">%d<small>%d</small></a>' % (P, y, y, yc[y]) for y in ys))
    body += '</div>'
    if not yc:
        body += '<p class="pad muted">%s</p>' % T(s, 'c_empty')
    return page(s, T(s, 'years'), body, 'catalog')


# ---------------------------------------------------------------- collections
def coll_items(c, by_key):
    its = [by_key[k] for k in colls.keys(c['id']) if k in by_key]
    if c['kind'] == 'franchise':
        return sorted(its, key=lambda x: (x['year'] or 9999, lib.natkey(x['title'])))
    return sorted(its, key=lambda x: lib.natkey(x['title']))


def coll_card(s, c, its, gone=0):
    """A collection like a folder: frames of its first four entries, their posters fanned over them (in its order)."""
    first = [x['fids'][0] for x in its]
    fs = {r['id']: r for r in lib.q('SELECT id, thumb, thumb_t FROM files WHERE id IN (%s)' % ','.join('?' * len(first)), first)} if first else {}
    imgs = [fs[i] for i in first if i in fs]
    inner = ('<span class="col">%s</span>' % ''.join(thumb_img(f) for f in imgs[:4])) if len(imgs) >= 4 else (thumb_img(imgs[0]) if imgs else '')
    st = poster_stack([{'id': i, 'mtime': -k} for k, i in enumerate(first)])
    inner = st if st.startswith('<span class="strip">') else inner + st
    url = '%scoll/%d' % (P, c['id'])
    return ('<div class="card"><a class="th" href="%s">%s<span class="fic">%s</span></a><a class="t" href="%s">%s</a>'
            '<small>%s · %s%s</small></div>') % (url, inner, ICON['catalog'], url, esc(c['name']), T(s, 'k_' + c['kind']), T(s, 'coll_n') % len(its),
                                                 (' · <span class="gonen">&#9888; %s</span>' % (T(s, 'coll_gone_n') % gone)) if gone else '')


def coll_cards(s, kind=None, nonempty=False):
    by = {x['key']: x for x in meta.items()}
    out = []
    for c in sorted(colls.all_(), key=lambda c: lib.natkey(c['name'])):
        if kind and c['kind'] != kind:
            continue
        its = coll_items(c, by)
        if its or not nonempty:
            out.append(coll_card(s, c, its, 0 if nonempty else len(colls.missing(c['id'], by))))
    return out


def kind_sel(s, cur='theme'):
    return '<select class="btn" name="kind">%s</select>' % ''.join(
        '<option value="%s"%s>%s</option>' % (k, ' selected' if k == cur else '', T(s, 'k_' + k)) for k in colls.KINDS)


def msg_line(qs):
    return '<p class="pad" style="color:#3ea6ff;margin:8px 0">%s</p>' % esc(qs['msg']) if qs.get('msg') else ''


def p_colls(h, s, qs):
    body = cat_tabs(s, 'colls') + msg_line(qs)
    body += ('<form class="flt" method="post" action="%sapi/coll"><input type="hidden" name="a" value="new">'
             '<input type="text" name="name" placeholder="%s" maxlength="80"> %s<button class="btn">%s</button></form>') % (
        P, T(s, 'coll_new'), kind_sel(s, 'franchise'), T(s, 'coll_create'))
    body += '<div class="tools pad" style="margin:0"><a class="btn" href="%scolls/find">%s</a></div>' % (P, T(s, 'find_btn'))
    any_ = False
    for k in colls.KINDS:
        cards = coll_cards(s, k)
        if cards:
            any_ = True
            body += '<h2>%s</h2>%s' % (T(s, 'colls_' + k), grid(s, cards))
    if not any_:
        body += '<p class="pad muted">%s</p>' % T(s, 'coll_none')
    return page(s, T(s, 'colls'), body, 'catalog')


def p_colls_find(h, s, qs):
    """Franchises and themes found on TMDB among the described movies, and the import of a TMDB list."""
    body = cat_tabs(s, 'colls') + '<div class="crumbs"><a href="%scolls">%s</a> / <b>%s</b></div>' % (P, T(s, 'colls'), T(s, 'find_h')) + msg_line(qs)
    if not meta.key():
        body += '<p class="tbox muted pad">%s <a href="%ssettings">%s</a></p>' % (T(s, 'tmdb_nokey'), P, T(s, 'settings'))
    else:
        body += suggest_block(s) + theme_block(s, qs)
    return page(s, T(s, 'find_h'), body, 'catalog')


def theme_block(s, qs):
    """Themes from TMDB keywords (suggested, or found by a word) and the import of a TMDB list."""
    def poster_row(its):
        return '<div class="sgp">%s</div><small class="muted">%s</small>' % (''.join(
            '<img src="%s" alt="" loading="lazy" title="%s">' % (art_url('poster', (meta.get(it['fids'][0]) or {}).get('poster')) or '%sth/%s.jpg' % (P, it['fids'][0]), esc(it['title']))
            for it in its[:12]), esc(', '.join(it['title'] for it in its[:30]) + (' …' if len(its) > 30 else '')))

    def row(x):
        names = {c['id']: c['name'] for c in colls.all_()}
        sub = (T(s, 'sg_more') % (names.get(x['cid'], ''), len(x['miss']))) if x['cid'] else T(s, 'kw_n') % len(x['items'])
        return ('<div class="sg"><b>%s</b> <span class="muted">· %s</span>%s<div>'
                '<form method="post" action="%sapi/coll" style="display:inline"><input type="hidden" name="a" value="kw_ok"><input type="hidden" name="t" value="%d">'
                '%s<button class="btn red">%s</button></form> '
                '<form method="post" action="%sapi/coll" style="display:inline"><input type="hidden" name="a" value="kw_no"><input type="hidden" name="t" value="%d">'
                '<button class="btn">%s</button></form></div></div>') % (
            esc(x['name']), esc(sub), poster_row(x['miss']), P, x['kw'],
            '' if x['cid'] else '<input type="text" name="name" value="%s" maxlength="80" style="width:200px;margin-right:4px"> ' % esc(x['name'][:1].upper() + x['name'][1:]),
            T(s, 'sg_add') if x['cid'] else T(s, 'sg_ok'), P, x['kw'], T(s, 'sg_no'))

    out = '<div id="themes"><h2>%s</h2><p class="pad muted" style="margin:0;font-size:13px">%s</p>' % (T(s, 'kw_h'), T(s, 'kw_help'))
    kq = (qs.get('kq') or '').strip()
    out += ('<form class="flt" method="get" action="%scolls/find#themes"><input type="text" name="kq" value="%s" placeholder="%s" style="width:320px"> '
            '<button class="btn">%s</button></form>') % (P, esc(kq), T(s, 'kw_find'), ICON['search'])
    if not lib.q1('SELECT 1 FROM tmdb_kw LIMIT 1'):
        out += '<p class="pad muted">%s</p>' % T(s, 'kw_scan_first')
    elif kq:
        res = colls.kw_find(kq)
        out += ('<div class="clist">%s</div>' % ''.join(row(x) for x in res[:40] if x['miss'])) if any(x['miss'] for x in res) else '<p class="pad muted">%s</p>' % T(s, 'nores')
    else:
        sg = colls.kw_suggestions()
        lim = len(sg) if qs.get('kall') == '1' else 20
        out += ('<div class="clist">%s</div>' % ''.join(row(x) for x in sg[:lim])) if sg else '<p class="pad muted">%s</p>' % T(s, 'kw_none')
        nd = lib.q1('SELECT count(*) c FROM kw_dismiss')['c']
        out += '<div class="tools pad ctl">%s%s</div>' % (
            ('<a class="btn" href="%scolls/find?kall=1#themes">%s</a>' % (P, T(s, 'kw_all') % len(sg))) if len(sg) > lim else '',
            ('<form method="post" action="%sapi/coll"><input type="hidden" name="a" value="kw_back"><button class="btn">%s</button></form>' % (P, T(s, 'kw_back') % nd)) if nd else '')
    out += ('<h2 id="tlist">%s</h2><p class="pad muted" style="margin:0;font-size:13px">%s</p>'
            '<form class="flt" method="post" action="%sapi/coll"><input type="hidden" name="a" value="list">'
            '<input type="text" name="ref" placeholder="https://www.themoviedb.org/list/…" style="width:320px"> <button class="btn">%s</button></form>') % (
        T(s, 'tl_h'), T(s, 'tl_help'), P, T(s, 'tl_go'))
    return out + '</div>'


def suggest_block(s):
    """Franchises found on TMDB among the described movies, each waiting to be created (or completed) or dismissed."""
    def btn(a, label, tid=0, cls='btn', extra=''):
        return ('<form method="post" action="%sapi/coll" style="display:inline"><input type="hidden" name="a" value="%s">'
                '<input type="hidden" name="t" value="%d">%s<button class="%s">%s</button></form> ') % (P, a, tid, extra, cls, label)
    sc = colls.SCAN
    out = '<div id="sugg"><h2>%s</h2><p class="pad muted" style="margin:0;font-size:13px">%s</p>' % (T(s, 'sg_h'), T(s, 'sg_help'))
    if sc['running']:
        out += ('<p class="pad" style="color:#3ea6ff">%s</p><script>setTimeout(function(){location.reload()},2500)</script>'
                % (T(s, 'sg_run') % (sc['done'], sc['total'])))
        return out + '</div>'
    nd = lib.q1('SELECT count(*) c FROM coll_dismiss')['c']
    nc = lib.q1('SELECT count(*) c FROM tmdb_bc')['c']
    out += '<div class="tools pad ctl" style="margin:0">%s%s%s%s</div>' % (
        btn('scan', T(s, 'sg_scan'), cls='btn red'), btn('scan', T(s, 'sg_again'), extra='<input type="hidden" name="again" value="1">') if nc else '',
        btn('sg_back', T(s, 'sg_back') % nd) if nd else '', ('<span class="muted" style="font-size:13px">%s</span>' % (T(s, 'sg_checked') % nc)) if nc else '')
    if sc['err']:
        out += '<p class="pad" style="color:#f66">%s</p>' % esc(sc['err'])
    if not nc:
        return out + '</div>'
    sg = colls.suggestions()
    if not sg:
        return out + '<p class="pad muted">%s</p></div>' % T(s, 'sg_none')
    names = {c['id']: c['name'] for c in colls.all_()}
    out += '<div class="clist">'
    for x in sg:
        posters = ''.join('<img src="%s" alt="" loading="lazy" title="%s">' % (art_url('poster', (meta.get(it['fids'][0]) or {}).get('poster')) or '%sth/%s.jpg' % (P, it['fids'][0]), esc(it['title']))
                          for it in x['items'][:10])
        sub = T(s, 'sg_more') % (names.get(x['cid'], ''), len(x['keys'])) if x['cid'] else T(s, 'sg_new') % x['n']
        out += ('<div class="sg"><b>%s</b> <span class="muted">· %s</span><div class="sgp">%s</div><small class="muted">%s</small><div>%s%s</div></div>') % (
            esc(x['name']), esc(sub), posters, esc(', '.join('%s%s' % (it['title'], (' (%d)' % it['year']) if it['year'] else '') for it in x['items'])),
            btn('sg_ok', T(s, 'sg_add') if x['cid'] else T(s, 'sg_ok'), x['tid'], 'btn red'), btn('sg_no', T(s, 'sg_no'), x['tid']))
    out += '</div>'
    if len(sg) > 1:
        out += '<div class="tools pad">%s</div>' % btn('sg_all', T(s, 'sg_all') % len(sg))
    return out + '</div>'


def coll_row(s, it, btn):
    """An entry in the collection editor: poster (or frame), title, year, a button."""
    f0 = it['fids'][0]
    m = meta.get(f0) or {}
    u = art_url('poster', m.get('poster')) or '%sth/%s.jpg' % (P, f0)
    sub = ' · '.join(x for x in (str(it['year']) if it['year'] else '', T(s, 'series') if it['kind'] == 'tv' else '', ', '.join(it['genres'][:2])) if x)
    return '<div class="cr"><img src="%s" alt="" loading="lazy"><span>%s<small>%s</small></span>%s</div>' % (u, esc(it['title']), esc(sub), btn)


def gone_row(s, key, btn):
    """A collection member whose files are gone, in red: what is still known of it (its description stays for a while,
    see tails), else the bare key; a button to remove it."""
    m = None
    if key.startswith('mv:'):
        m = meta.get(key[3:])
    else:
        m = next((x for f, x in list(meta.CACHE.items()) if x['kind'] == 'tv' and meta.key_of(f, x) == key), None)
    if m:
        t = (m['show'] if m['kind'] == 'tv' else '') or m['title'] or key
        t += (' (%s)' % m['year']) if m.get('year') else ''
        u = art_url('poster', m.get('poster'))
    else:
        t, u = key, ''
    img = '<img src="%s" alt="" loading="lazy">' % u if u else '<i class="ph"></i>'
    return '<div class="cr gone">%s<span>%s<small>&#9888; %s</small></span>%s</div>' % (img, esc(t), T(s, 'coll_gone_s'), btn)


def p_coll(h, s, cid, qs):
    c = colls.get(cid)
    if not c:
        return None
    by = {x['key']: x for x in meta.items()}
    its = coll_items(c, by)
    here = '%scoll/%d' % (P, cid)
    edit = qs.get('e') == '1'
    head = cat_tabs(s, 'colls') + '<div class="crumbs"><a href="%scolls">%s</a> / <b>%s</b><span class="muted">%s · %s</span></div>' % (
        P, T(s, 'colls'), esc(c['name']), T(s, 'k_' + c['kind']), T(s, 'coll_n') % len(its))
    body = head + msg_line(qs)
    gone = colls.missing(cid, by)
    q = (qs.get('q') or '').strip()
    kq = (qs.get('kq') or '').strip()
    back = (here + '?e=1' + ('&q=' + urllib.parse.quote(q) if q else '') + ('&kq=' + urllib.parse.quote(kq) if kq else '')) if edit else here
    def form(a, label, key='', extra='', cls='btn'):
        return ('<form method="post" action="%sapi/coll"%s><input type="hidden" name="a" value="%s"><input type="hidden" name="c" value="%d">'
                '<input type="hidden" name="k" value="%s"><input type="hidden" name="back" value="%s"><button class="%s">%s</button></form>') % (
            P, extra, a, cid, esc(key), esc(back), cls, label)
    gone_html = ('<h2 class="gone">&#9888; %s · %d</h2><div class="clist">%s</div>' % (
        T(s, 'coll_gone'), len(gone), ''.join(gone_row(s, k, form('rm', T(s, 'coll_rm'), k)) for k in gone))) if gone else ''
    if not edit:
        body += '<div class="tools pad"><a class="btn" href="%s?e=1">&#9998; %s</a></div>' % (here, T(s, 'coll_edit'))
        fids = [x['fids'][0] for x in its]
        files = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(fids)), fids)} if fids else {}
        lib.want_thumbs([i for i, f in files.items() if f['thumb'] == 0])
        body += ('<div class="grid">%s</div>' % ''.join(item_card(s, x, files) for x in its)) if its else \
            ('' if gone else '<p class="pad muted">%s</p>' % T(s, 'coll_empty'))
        return page(s, c['name'], body + gone_html, 'catalog')
    body += ('<form class="flt" method="post" action="%sapi/coll"><input type="hidden" name="a" value="upd"><input type="hidden" name="c" value="%d">'
             '<input type="hidden" name="back" value="%s"><input type="text" name="name" value="%s" maxlength="80"> %s<button class="btn">%s</button></form>') % (
        P, cid, esc(back), esc(c['name']), kind_sel(s, c['kind']), T(s, 'save'))
    body += '<div class="tools pad ctl"><a class="btn red" href="%s">%s</a>%s%s</div>' % (
        here, T(s, 'done'), form('tmdb', T(s, 'coll_tmdb')) if c['kind'] == 'franchise' and meta.key() else '',
        form('del', T(s, 'delete'), extra=' onsubmit="return confirm(\'%s\')"' % T(s, 'coll_del_q').replace("'", "\\'")))
    # adding: catalogue entries matching the query
    body += ('<form class="flt" method="get" action="%s"><input type="hidden" name="e" value="1">'
             '<input type="text" name="q" value="%s" placeholder="%s" style="width:320px"> <button class="btn">%s</button></form>') % (
        here, esc(q), T(s, 'coll_find'), ICON['search'])
    if q:
        have = set(colls.keys(cid))
        res, _ = cat_filter(s, {'q': q}, [x for x in by.values() if x['key'] not in have])
        body += ('<div class="clist">%s</div>' % ''.join(coll_row(s, x, form('add', '+ ' + T(s, 'add'), x['key'])) for x in res[:40])) if res \
            else '<p class="pad muted">%s</p>' % T(s, 'nores')
    # adding by a TMDB keyword: the library entries tagged with it (keywords come from "Find franchises and themes")
    if lib.q1('SELECT 1 FROM tmdb_kw LIMIT 1'):
        body += ('<form class="flt" method="get" action="%s"><input type="hidden" name="e" value="1">'
                 '<input type="text" name="kq" value="%s" placeholder="%s" style="width:320px"> <button class="btn">%s</button></form>') % (
            here, esc(kq), T(s, 'kw_find'), ICON['search'])
        if kq:
            have = set(colls.keys(cid))
            out = ''
            for e in colls.kw_find(kq)[:12]:
                miss = [x for x in e['items'] if x['key'] not in have]
                if not miss:
                    continue
                out += ('<div class="kwh"><b>%s</b> <span class="muted">· %s</span> %s</div><div class="clist">%s</div>') % (
                    esc(e['name']), T(s, 'kw_n') % len(e['items']),
                    form('kw_add', '+ ' + T(s, 'kw_add_all') % len(miss), str(e['kw'])) if len(miss) > 1 else '',
                    ''.join(coll_row(s, x, form('add', '+ ' + T(s, 'add'), x['key'])) for x in miss))
            body += out or '<p class="pad muted">%s</p>' % T(s, 'nores')
    body += '<h2>%s</h2>' % T(s, 'coll_in_it')
    body += ('<div class="clist">%s</div>' % ''.join(coll_row(s, x, form('rm', T(s, 'coll_rm'), x['key'])) for x in its)) if its \
        else ('' if gone else '<p class="pad muted">%s</p>' % T(s, 'empty'))
    return page(s, c['name'], body + gone_html, 'catalog')


def coll_form(s, f):
    """On the watch page: put this movie or series into a collection (an existing one or a new one)."""
    m = meta.get(f['id'])
    if not m:
        return ''
    key = meta.key_of(f['id'], m)
    mine = {c['id'] for c in colls.of_key(key)}
    opts = ''.join('<option value="%d">%s</option>' % (c['id'], esc(c['name']))
                   for c in sorted(colls.all_(), key=lambda c: lib.natkey(c['name'])) if c['id'] not in mine)
    tm = ('<button class="btn" name="tm" value="1">%s</button>' % T(s, 'coll_tmdb_mv')) if m['kind'] == 'movie' and m['tmdb'] and meta.key() else ''
    return ('<form id="cfrm" class="flt" method="post" action="%sapi/coll" style="display:none;padding-left:0">'
            '<input type="hidden" name="a" value="add"><input type="hidden" name="k" value="%s"><input type="hidden" name="back" value="%swatch/%s">'
            '<select class="btn" name="c">%s<option value="">%s</option></select> <input type="text" name="name" placeholder="%s" maxlength="80"> %s'
            '<button class="btn">%s</button>%s</form>') % (
        P, esc(key), P, f['id'], opts, T(s, 'coll_pick_new'), T(s, 'coll_new_short'), kind_sel(s, 'franchise'), T(s, 'add'), tm)


def p_edit(h, s, i, qs):
    f = lib.q1('SELECT * FROM files WHERE id=?', (i,))
    if not f:
        return None
    d = meta.form_of(i)
    g = meta.guess(f)
    have = bool(meta.get(i))
    nparts = meta.name_parts(i)
    if not have:                     # an empty form starts from what the file name says
        d.update(kind=g['kind'], title=g['title'] if g['kind'] == 'movie' else '', year=g['year'] or '',
                 show=g['title'] if g['kind'] == 'tv' else '', season=g['season'] or '', episode=g['episode'] or '')
    v = lambda k: esc(str(d.get(k) if d.get(k) is not None else ''))
    people = {p['name']: p['tmdb'] for p in d['cast'] + d['directors'] if p.get('tmdb')}
    tv = d['kind'] == 'tv'
    srch = ('<div class="tbox"><b>%s</b><div class="row" style="margin-top:8px"><div style="-webkit-flex:3;flex:3"><input type="text" id="tq" value="%s"></div>'
            '<div><input type="text" id="ty" value="%s" placeholder="%s"></div></div>'
            '<p><a class="btn red" href="#" id="tgo">%s</a></p><p class="muted" id="tst"></p><div id="tres"></div></div>') % (
        T(s, 'tmdb_h'), esc(g['title']), g['year'] or '', T(s, 'f_year'), T(s, 'tmdb_find')) if meta.key() else \
        '<p class="tbox muted">%s <a href="%ssettings">%s</a></p>' % (T(s, 'tmdb_nokey'), P, T(s, 'settings'))
    body = ('<div class="crumbs"><a href="%swatch/%s">%s</a> / <b>%s</b></div>'
            '<form class="ed" method="post" action="%sapi/meta_save"><input type="hidden" name="id" value="%s">%s'
            '<input type="hidden" name="tmdb" id="m_tmdb" value="%s"><input type="hidden" name="people" id="m_people" value="%s">'
            '<input type="hidden" name="poster" id="m_poster" value="%s"><input type="hidden" name="backdrop" id="m_backdrop" value="%s">'
            '<p class="muted" style="margin:0">%s</p>%s'
            '<label>%s</label><div class="artp" id="artp"></div>'
            '<label>%s</label><select class="btn" name="kind" id="m_kind"><option value="movie"%s>%s</option><option value="tv"%s>%s</option></select>'
            '<div id="tvf"%s><div class="row"><div><label>%s</label><input type="text" name="show" id="m_show" value="%s"></div></div>'
            '<div class="row"><div><label>%s</label><input type="text" name="season" id="m_season" value="%s"></div>'
            '<div><label>%s</label><input type="text" name="episode" id="m_episode" value="%s"></div></div>'
            '<label>%s</label><input type="text" name="ep_title" id="m_ep_title" value="%s"></div>'
            '<div class="row"><div style="-webkit-flex:3;flex:3"><label>%s</label><input type="text" name="title" id="m_title" value="%s"></div>'
            '<div><label>%s</label><input type="text" name="year" id="m_year" value="%s"></div></div>'
            '<label>%s</label><input type="text" name="otitle" id="m_otitle" value="%s">'
            '<label>%s</label><input type="text" name="genres" id="m_genres" value="%s">'
            '<label>%s</label><textarea name="overview" id="m_overview" rows="5">%s</textarea>'
            '<label>%s</label><input type="text" name="directors" id="m_directors" value="%s">'
            '<label>%s</label><textarea name="cast" id="m_cast" rows="8">%s</textarea>'
            '<label id="sall"%s><input type="checkbox" name="series" value="1"%s> %s</label>%s'
            '<p style="margin-top:14px"><button class="btn red">%s</button> <a class="btn" href="%swatch/%s">%s</a></p></form>') % (
        P, i, esc(meta.display_title(f)), T(s, 'edit_meta'), P, i, '<input type="hidden" name="nm" value="1">' if qs.get('nm') == '1' else '', d['tmdb'] or '', esc(json.dumps(people, ensure_ascii=False)),
        esc(d.get('poster') or ''), esc(d.get('backdrop') or ''), esc(f['path']), srch, T(s, 'art'),
        T(s, 'f_kind'), '' if tv else ' selected', T(s, 'k_movie'), ' selected' if tv else '', T(s, 'k_tv'),
        '' if tv else ' style="display:none"', T(s, 'f_show'), v('show'), T(s, 'f_season'), v('season'), T(s, 'f_episode'), v('episode'),
        T(s, 'f_ep_title'), v('ep_title'),
        T(s, 'f_title'), v('title'), T(s, 'f_year'), v('year'), T(s, 'f_otitle'), v('otitle'),
        T(s, 'f_genres'), esc(', '.join(d['genres'])), T(s, 'f_overview'), v('overview'),
        T(s, 'f_directors'), esc(', '.join(p['name'] for p in d['directors'])),
        T(s, 'f_cast'), esc('\n'.join(p['name'] + ((' — ' + p['role']) if p.get('role') else '') for p in d['cast'])),
        '' if tv else ' style="display:none"', '' if have else ' checked', T(s, 'series_all'),
        ('<label id="pall"%s><input type="checkbox" name="parts" value="1"%s> %s</label>' % (
            ' style="display:none"' if tv else '', '' if have else ' checked', T(s, 'parts_all') % len(nparts))) if nparts else '',
        T(s, 'save'), P, i, T(s, 'cancel'))
    if have:
        body += ('<form class="ed" method="post" action="%sapi/meta_del"><input type="hidden" name="id" value="%s">'
                 '<button class="btn" onclick="return confirm(\'%s\')">%s</button></form>') % (P, i, esc(T(s, 'meta_del_q')), T(s, 'meta_del'))
    js = r'''<script>(function(){var M=window.M$,D=window.D;function $(i){return M.$(i)}
function art(){var p=$('m_poster').value,b=$('m_backdrop').value,h='';
 if(p)h+='<img src="'+(D.art[p]||D.img+'w154'+p)+'" alt="">';if(b)h+='<img src="'+(D.art[b]||D.img+'w300'+b)+'" alt="">';
 $('artp').innerHTML=h?h+'<br><a class="btn" href="#" id="artrm">'+D.t.art_rm+'</a>':'<span class="muted">'+D.t.art_none+'</span>';
 var r=$('artrm');if(r)r.onclick=function(e){e.preventDefault();$('m_poster').value='';$('m_backdrop').value='';art()}}
art();
var kd=$('m_kind');function kshow(){var tv=kd.value=='tv';$('tvf').style.display=tv?'':'none';$('sall').style.display=tv?'':'none';if($('pall'))$('pall').style.display=tv?'none':''}kd.onchange=kshow;
function put(k,v){var e=$('m_'+k);if(e)e.value=(v===null||v===undefined)?'':v}
function fill(d){kd.value=d.kind;kshow();put('tmdb',d.tmdb);put('title',d.title);put('otitle',d.otitle);put('year',d.year||'');
 put('genres',(d.genres||[]).join(', '));put('overview',d.overview);if(d.kind=='tv'){put('show',d.show);if(d.ep_title)put('ep_title',d.ep_title)}
 var ppl={},c=[],i;for(i=0;i<d.cast.length;i++){c.push(d.cast[i].name+(d.cast[i].role?' — '+d.cast[i].role:''));ppl[d.cast[i].name]=d.cast[i].tmdb}
 var ds=[];for(i=0;i<d.directors.length;i++){ds.push(d.directors[i].name);ppl[d.directors[i].name]=d.directors[i].tmdb}
 put('cast',c.join('\n'));put('directors',ds.join(', '));put('people',JSON.stringify(ppl));put('poster',d.poster||'');put('backdrop',d.backdrop||'');art()}
function esc(t){var e=document.createElement('div');e.appendChild(document.createTextNode(t||''));return e.innerHTML}
var go=$('tgo'),st=$('tst'),res=$('tres'),found=[];
if(go)go.onclick=function(e){e.preventDefault();st.innerHTML='…';res.innerHTML='';
 M.xhr('GET',D.P+'api/tmdb_search?q='+encodeURIComponent($('tq').value)+'&y='+encodeURIComponent($('ty').value)+'&k='+kd.value,null,function(code,t){
  var r={};try{r=JSON.parse(t)}catch(x){}if(code!=200){st.innerHTML=D.t.tmdb_err+': '+esc(r.err||code);return}
  found=r.items||[];if(!found.length){st.innerHTML=D.t.tmdb_none;return}st.innerHTML=D.t.tmdb_pick;var h='';
  for(var i=0;i<found.length;i++){var x=found[i];h+='<div class="r" data-i="'+i+'">'+(x.poster?'<img src="'+x.poster+'" alt="">':'<i class="np"></i>')+
   '<div><b>'+esc(x.title)+'</b>'+(x.year?' ('+x.year+')':'')+'<small>'+(x.kind=='tv'?D.t.k_tv_s:D.t.k_movie)+(x.otitle&&x.otitle!=x.title?' · '+esc(x.otitle):'')+'</small><small>'+esc(x.overview)+'</small></div></div>'}
  res.innerHTML=h})};
if(res)res.onclick=function(e){var n=e.target;while(n&&n!=res&&!n.getAttribute('data-i'))n=n.parentNode;if(!n||n==res)return;
 var x=found[+n.getAttribute('data-i')];st.innerHTML='…';
 M.xhr('GET',D.P+'api/tmdb_get?k='+x.kind+'&id='+x.id+'&s='+encodeURIComponent($('m_season').value)+'&e='+encodeURIComponent($('m_episode').value),null,function(code,t){
  var r={};try{r=JSON.parse(t)}catch(y){}if(code!=200){st.innerHTML=D.t.tmdb_err+': '+esc(r.err||code);return}
  fill(r);res.innerHTML='';st.innerHTML=D.t.tmdb_filled;window.scrollTo(0,$('m_kind').getBoundingClientRect().top+window.pageYOffset-80)})};
})();</script>'''
    data = {'t': {k: T(s, k) for k in ('tmdb_err', 'tmdb_none', 'tmdb_pick', 'tmdb_filled', 'k_movie', 'art_rm', 'art_none')} | {'k_tv_s': T(s, 'series')},
            'img': 'https://image.tmdb.org/t/p/',
            'art': {d.get(k): art_url(k, d.get(k)) for k in ('poster', 'backdrop') if art_url(k, d.get(k))}}
    return page(s, T(s, 'edit_meta'), body, data=data, scripts=js)


def file_line(f):
    """Size, length, picture and sound of a file, one line."""
    return ' · '.join(x for x in (human_size(f['size']), fmt_dur(f['dur']) if f['dur'] else '',
                                   esc('%dx%d %s' % (f['w'], f['h'], (f['vcodec'] or '').upper())) if f['w'] else esc(f['vcodec'] or ''),
                                   esc((f['acodec'] or '').upper())) if x)


def files_info(s, f, pos):
    """Under the player: the file, or every file of the movie (all its copies and parts), each with its details;
    the one playing is marked, the others open with a tap."""
    seen = (' · %s %s' % (T(s, 'watched'), ago(s, pos['t']))) if pos.get('w') and pos.get('t') else ''
    vs = meta.versions(f['id'])
    allf = [x for u in vs for x in u]
    if len(allf) < 2:
        return '<div class="info"><b>%s:</b> %s<br>%s%s</div>' % (T(s, 'file'), esc(f['path']), file_line(f), seen)
    rows = {r['id']: r for r in lib.q('SELECT * FROM files WHERE id IN (%s)' % ','.join('?' * len(allf)), allf)}
    out = ''
    for n, u in enumerate(vs, 1):
        for k, x in enumerate(u, 1):
            r = rows.get(x)
            if not r:
                continue
            lab = ' · '.join(y for y in (T(s, 'version') + ' %d' % n if len(vs) > 1 else '', T(s, 'part_t') % k if len(u) > 1 else '',
                                         res_label(r) or '') if y)
            cur = x == f['id']
            out += '<div class="fl%s"><b>%s</b>%s<br>%s<br>%s%s</div>' % (
                ' cur' if cur else '', esc(lab), (' · <span class="cv">&#9654; %s</span>' % T(s, 'now_t')) if cur else '',
                esc(r['path']) if cur else '<a href="%swatch/%s">%s</a>' % (P, x, esc(r['path'])), file_line(r), seen if cur else '')
    return '<div class="info"><b>%s: %d</b>%s</div>' % (T(s, 'files_c'), len(allf), out)


def p_watch(h, s, i, qs):
    f = lib.q1('SELECT * FROM files WHERE id=?', (i,))
    if not f:
        return None
    f = ensure_probed(f)
    tr = json.loads(f['tracks'] or '{}')
    audio, subs = tr.get('audio') or [], tr.get('subs') or []
    a0 = next((x['i'] for x in audio if x.get('def')), 0)
    qsl = play.qualities(f)
    pos = POS().get(f['id']) or {}
    start = 0 if pos.get('w') else pos.get('p', 0)
    if (qs.get('t') or '').isdigit():        # switched here from another version of the movie: go on from there
        start = int(qs['t'])
    prev, nxt = siblings(f)
    title = part_title(s, f)
    mime = codec_mime(f)

    def lbl(x):
        return ' · '.join(y for y in ((x.get('lang') or '').upper(), x.get('title') or '', x.get('codec', '').upper(),
                                       ('%sch' % x['ch']) if x.get('ch') else '') if y)
    qopts = '<option value="orig">%s</option>' % T(s, 'orig') + ''.join('<option value="%d">%dp</option>' % (x, x) for x in qsl)
    asel = ('<select class="btn" id="asel" title="%s">%s</select>' % (T(s, 'audio'), ''.join(
        '<option value="%d"%s>%s %d: %s</option>' % (x['i'], ' selected' if x['i'] == a0 else '', T(s, 'audio'), x['i'] + 1, esc(lbl(x)))
        for x in audio))) if len(audio) > 1 else ''
    sopts = [(x['key'], x['label']) for x in play.external_subs(f)]
    sopts += [('e%d' % x['i'], lbl(x) or ('#%d' % (x['i'] + 1))) for x in subs if x['codec'] in play.TEXT_SUBS]
    csel = ('<select class="btn" id="csel"><option value="">%s: %s</option>%s</select>' % (T(s, 'subs'), T(s, 'off'), ''.join(
        '<option value="%s">%s</option>' % (esc(k), esc(l)) for k, l in sopts))) if sopts else ''
    info = files_info(s, f, pos)
    navb = ''.join(x for x in (
        '<a class="btn" href="%swatch/%s">&#9664; %s</a>' % (P, prev, T(s, 'prev')) if prev else '',
        '<a class="btn" href="%swatch/%s">%s &#9654;</a>' % (P, nxt, T(s, 'next')) if nxt else '',
        '<label class="btn"><input type="checkbox" id="ap"%s> %s</label>' % (' checked' if s['ap'] == '1' else '', T(s, 'autoplay')) if nxt else '',
        '<a class="btn" href="#" id="wbtn" data-w="%d">%s</a>' % (0 if pos.get('w') else 1, T(s, 'mark_u') if pos.get('w') else T(s, 'mark_w')),
        '<a class="btn" href="#" id="thpick">%s</a><a class="btn rth" href="#" data-m="here">%s</a>' % (T(s, 'th_pick'), T(s, 'th_here')),
        '<a class="btn" href="%sedit/%s">&#9998; %s</a>' % (P, f['id'], T(s, 'edit_meta')),
        ('<a class="btn" href="#" id="cbtn" onclick="var x=document.getElementById(\'cfrm\');x.style.display=x.style.display==\'none\'?\'block\':\'none\';return false">+ %s</a>'
         % T(s, 'coll_add')) if meta.get(f['id']) else ''))
    fname = urllib.parse.quote(f['name'])
    body = ('<div id="wt"><div id="pw"><video id="v" controls preload="none" webkit-playsinline playsinline poster="%s"></video>'
            '<div id="pmsg"></div><div id="pwait"></div><div id="pres"></div><a id="pbig" href="#"><i></i></a></div>%s<h1>%s</h1>'
            '<div class="tools">%s<select class="btn" id="qsel" title="%s">%s</select>%s%s</div>'
            '<div class="tools"><a class="btn red" id="xpl" href="%sm3u/%s.m3u">&#9654; %s</a>'
            '<a class="btn" id="xcmp" href="#" title="%s">&#9654; %s</a>''<a class="btn" id="xvlc" href="#">%s</a><a class="btn" id="xlink" href="#">%s</a>'
            '<a class="btn" href="%sf/%s/%s?dl=1" download>&#8595; %s</a></div>'
            '%s%s<div class="tools nav2">%s</div>%s%s</div>') % (
        (P + 'th/%s.jpg' % f['id']) if f['thumb'] == 1 else '', crumbs(s, f['dir'], True), esc(title),
        version_sel(s, f), T(s, 'quality'), qopts, asel, csel, P, f['id'], T(s, 'ext_player'), T(s, 'ext_cmp_t'), T(s, 'ext_cmp'), T(s, 'vlc'), T(s, 'link'), P, f['id'], fname,
        T(s, 'download'), ('<p style="color:#3ea6ff;margin:8px 0">%s</p>' % esc(qs['msg'])) if qs.get('msg') else '', meta_block(s, f), navb, coll_form(s, f), info)
    wjs = r'''<script>(function(){var b=M$.$('wbtn');if(b)b.onclick=function(e){e.preventDefault();var w=b.getAttribute('data-w');
M$.xhr('POST',D.P+'api/watched',M$.enc({id:D.id,w:w,d:Math.floor(D.dur||0)}),function(){location.reload()})};
/* regenerate the preview: other frames, or exactly the frame on screen */
var bs=document.querySelectorAll('.rth');for(var i=0;i<bs.length;i++)bs[i].onclick=function(e){e.preventDefault();var b=this;if(b.getAttribute('data-busy'))return;
 var v=M$.$('v'),o={id:D.id};if(b.getAttribute('data-m')=='here')o.t=(v.currentTime||0).toFixed(2);
 var old=b.innerHTML;b.setAttribute('data-busy','1');b.innerHTML='…';
 M$.xhr('POST',D.P+'api/rethumb',M$.enc(o),function(st,t){b.removeAttribute('data-busy');var r={};try{r=JSON.parse(t)}catch(x){}
  if(st!=200){b.innerHTML='!';setTimeout(function(){b.innerHTML=old},2000);return}
  var u=D.P+'th/'+D.id+'.jpg?v='+r.v;if(v.paused&&!v.currentTime)v.poster=u;
  var pv=M$.$('thv');if(!pv){pv=document.createElement('div');pv.id='thv';b.parentNode.parentNode.insertBefore(pv,b.parentNode.nextSibling)}
  pv.innerHTML='<p class="muted" style="margin:6px 0">'+D.t.th_done+'</p><img src="'+u+'" style="width:240px;max-width:100%;border-radius:8px">';
  b.innerHTML=old})}
/* preview picker: frames spread over the video appear as they are grabbed; a tap makes one the preview */
function tm(x){x=Math.floor(x);var h=Math.floor(x/3600),m=Math.floor(x/60)%60,s=x%60;return (h?h+':'+(m<10?'0':''):'')+m+':'+(s<10?'0':'')+s}
var pk=M$.$('thpick'),box=null,pT=null,gen=0;
function shut(){clearTimeout(pT);if(box){box.parentNode.removeChild(box);box=null}}
function draw(r){if(!box||r.gen<gen)return;var g=box.querySelector('.g');if(r.gen!=gen)g.innerHTML='';gen=r.gen;
 for(var i=0;i<r.items.length;i++){var it=r.items[i];if(box.querySelector('.c[data-k="'+it.k+'"]'))continue;
  var c=document.createElement('div');c.className='c'+(Math.abs(it.t-r.cur)<0.05?' cur':'');c.setAttribute('data-k',it.k);
  c.innerHTML='<i><img src="'+D.P+'thc/'+D.id+'/'+r.gen+'-'+it.k+'.jpg"></i><span>'+tm(it.t)+'</span>';
  var nx=null,cs=g.childNodes;for(var j=0;j<cs.length;j++)if(+cs[j].getAttribute('data-k')>it.k){nx=cs[j];break}
  g.insertBefore(c,nx)}
 box.querySelector('.st').innerHTML=r.done?'':D.t.th_wait+' '+r.items.length+' / '+r.n;
 if(!r.done)pT=setTimeout(poll,1200)}
function poll(){M$.xhr('GET',D.P+'api/cands?id='+D.id,null,function(st,t){if(st==200)try{draw(JSON.parse(t))}catch(x){}})}
function start(more){clearTimeout(pT);M$.xhr('POST',D.P+'api/cands',M$.enc({id:D.id,more:more?1:0}),function(st,t){if(st==200)try{draw(JSON.parse(t))}catch(x){}})}
if(pk)pk.onclick=function(e){e.preventDefault();shut();gen=0;box=document.createElement('div');box.id='thp';
 box.innerHTML='<div class="bx"><a href="#" class="x">&times;</a><h4>'+D.t.th_pick_h+'</h4><div class="g"></div><p class="muted st"></p>'+
  '<div class="ft"><a class="btn" href="#" id="thmore">'+D.t.th_more+'</a></div></div>';
 document.body.appendChild(box);start(false);
 box.onclick=function(e){var n=e.target;if(n==box||n.className=='x'){e.preventDefault();shut();return}
  if(n.id=='thmore'){e.preventDefault();box.querySelector('.g').innerHTML='';start(true);return}
  var c=M$.closest(n,'c');if(!c||c.className.indexOf('busy')>=0)return;c.className+=' busy';
  M$.xhr('POST',D.P+'api/pick',M$.enc({id:D.id,gen:gen,k:c.getAttribute('data-k')}),function(st,t){var r={};try{r=JSON.parse(t)}catch(x){}
   if(st!=200){c.className=c.className.replace(' busy','');return}
   var u=D.P+'th/'+D.id+'.jpg?v='+r.v,v=M$.$('v');if(v.paused&&!v.currentTime)v.poster=u;shut();
   var pv=M$.$('thv');if(!pv){pv=document.createElement('div');pv.id='thv';pk.parentNode.parentNode.insertBefore(pv,pk.parentNode.nextSibling)}
   pv.innerHTML='<p class="muted" style="margin:6px 0">'+D.t.th_done+'</p><img src="'+u+'" style="width:240px;max-width:100%;border-radius:8px">'})}}
})();</script>'''
    data = {'id': f['id'], 'name': f['name'], 'title': title, 'dur': f['dur'], 'qs': qsl, 'a': a0, 'mime': mime,
            'ac': [x.get('codec') or '' for x in (json.loads(f['tracks'] or '{}').get('audio') or [])],
            'pref': s['q'], 'pos': start if start > 5 else 0, 'next': nxt, 'prev': prev, 'autoplay': qs.get('play') == '1',
            't': {k: T(s, k) for k in ('prep', 'loading', 'err', 'retry', 'orig_fail', 'orig_no', 'th_done', 'th_pick_h', 'th_more', 'th_wait', 'resume')} | {'copy': T(s, 'copy_hint')}}
    return page(s, title, body, data=data, scripts='<script>%s</script>%s' % (PLAYER_JS, wjs))


def p_settings(h, s, qs):
    sel = lambda k, opts: '<select class="btn" name="%s" onchange="this.form.submit()">%s</select>' % (k, ''.join(
        '<option value="%s"%s>%s</option>' % (v, ' selected' if s[k] == v else '', esc(l)) for v, l in opts))
    n = lib.q1('SELECT count(*) c FROM files')['c']
    nd = lib.q1("SELECT count(*) c FROM dirs WHERE path!=''")['c']
    nt = lib.q1('SELECT count(*) c FROM files WHERE thumb=1')['c']
    st = lib.STATUS
    msg = '<p class="pad" style="color:#3ea6ff">%s</p>' % esc(qs['msg']) if qs.get('msg') else ''
    body = msg + ('<form class="set" method="post" action="%sapi/settings"><label>%s</label>%s<label>%s</label>%s<label>%s</label>%s'
                  '<p><button class="btn red">%s</button></p></form>') % (
        P, T(s, 'lang'), sel('lg', (('uk', 'Українська'), ('en', 'English'), ('ru', 'Русский'))),
        T(s, 'defq'), sel('q', (('auto', T(s, 'auto')), ('orig', T(s, 'orig')), ('1080', '1080p'), ('720', '720p'), ('480', '480p'), ('360', '360p'))),
        T(s, 'th_l'), sel('th', [('auto', T(s, 'th_auto') % T(s, 'th_' + seasons.current(bday=my_bday()))), ('off', T(s, 'th_off'))] +
                         [(k, T(s, 'th_' + k)) for k in seasons.THEMES]),
        T(s, 'save'))
    # the Android app: its own address setting (only inside the app) and the APK to install
    body += '<div class="set" id="appset" style="display:none"><a class="btn red" href="#">%s</a></div>' % T(s, 'app_set')
    if os.path.exists(APK):
        host = h.headers.get('Host') or 'localhost'
        try:
            ver = open(APK_VER).read().strip()
        except OSError:
            ver = ''
        # inside the app the button installs the APK straight away (MediaApp.installApk), see JS
        body += ('<div class="set" id="apkset" data-ver="%s" data-upd="%s" data-reinst="%s" data-wait="%s" data-inst="%s">'
                 '<label>%s</label><p><a class="btn" id="apkdl" href="%sapp.apk" download>&#8595; %s</a> '
                 '<span class="muted">%s%s · <span id="apkurl">%s://%s%sapp.apk</span></span></p><p class="muted" id="apkver"></p>'
                 '<p class="muted" style="font-size:13px">%s</p></div>') % (
            esc(ver), T(s, 'app_upd'), T(s, 'app_reinst'), T(s, 'app_wait'), T(s, 'app_inst'),
            T(s, 'app_h'), P, T(s, 'app_dl'), (T(s, 'app_ver') + ' ' + esc(ver) + ' · ') if ver else '',
            human_size(os.path.getsize(APK)), 'https' if h.headers.get('X-Forwarded-Proto') == 'https' else 'http', esc(host), P, T(s, 'app_help'))
    # this profile's folder fan
    pr = PREFS()
    body += ('<form class="set" method="post" action="%sapi/prefs"><label>%s</label>'
             '<p>%s<br><input type="number" name="fan_n" min="0" max="15" value="%d" style="width:90px"></p>'
             '<p>%s<br><input type="number" name="fan_deg" min="0" max="60" value="%g" style="width:90px"></p>'
             '<p>%s<br><select class="btn" name="fan_ord"><option value="new"%s>%s</option><option value="random"%s>%s</option></select></p>'
             '<p class="muted" style="font-size:13px">%s</p><p><button class="btn">%s</button></p></form>') % (
        P, T(s, 'fan_h') % esc((db.idx['users'].get(REQ.uid) or {}).get('name', '')), T(s, 'fan_n'), int(pr.get('fan_n', FAN)),
        T(s, 'fan_deg'), float(pr.get('fan_deg', FAN_DEG)),
        T(s, 'fan_ord'), '' if pr.get('fan_ord') == 'random' else ' selected', T(s, 'fan_new'),
        ' selected' if pr.get('fan_ord') == 'random' else '', T(s, 'fan_rnd'), T(s, 'fan_help'), T(s, 'save'))
    # sources
    counts = {r['src']: r['c'] for r in lib.q("SELECT substr(path,1,instr(path,'/')-1) src, count(*) c FROM files GROUP BY src")}
    rows = ''
    for x in lib.CFG['sources']:
        ok = lib.source_ok(x['path'])
        rows += ('<div class="srow"><b>%s</b> <span class="muted">%s</span><br><small>%s · %d %s</small>'
                 '<form method="post" action="%sapi/src_del" style="display:inline"><input type="hidden" name="name" value="%s">'
                 '<button class="btn" onclick="return confirm(\'%s?\')">%s</button></form></div>') % (
            esc(x['name']), esc(x['path']), T(s, 'src_ok') if ok else '<span style="color:#f66">%s</span>' % T(s, 'src_down'),
            counts.get(x['name'], 0), T(s, 'files').lower(), P, esc(x['name']), esc(T(s, 'src_del_q') % x['name']), T(s, 'delete'))
    body += ('<div class="set"><label>%s</label>%s<p><a class="btn red" href="%ssettings/browse?m=src">+ %s</a></p></div>') % (
        T(s, 'sources'), rows or '<p class="muted">%s</p>' % T(s, 'empty'), P, T(s, 'src_add'))
    body += ('<form class="set" method="post" action="%sapi/exclude"><label>%s</label><p class="muted" style="margin:4px 0">%s</p>'
             '<textarea name="ex" rows="6" style="width:100%%">%s</textarea><p><button class="btn">%s</button></p></form>') % (
        P, T(s, 'exclude'), T(s, 'exclude_help'), esc('\n'.join(lib.CFG['exclude'])), T(s, 'save'))
    # DeepL key (translating biographies on request)
    body += ('<form class="set" method="post" action="%sapi/deepl_key"><label>%s</label>'
             '<input type="text" name="key" value="%s" style="width:100%%;box-sizing:border-box" autocomplete="off" spellcheck="false">'
             '<p class="muted" style="font-size:13px;margin:6px 0">%s</p><p><button class="btn">%s</button></p></form>') % (
        P, T(s, 'deepl_key'), esc(lib.CFG.get('deepl_key') or ''), T(s, 'deepl_help'), T(s, 'save'))
    # TMDB key
    body += ('<form class="set" method="post" action="%sapi/tmdb_key"><label>%s</label>'
             '<input type="text" name="key" value="%s" style="width:100%%;box-sizing:border-box" autocomplete="off" spellcheck="false">'
             '<p class="muted" style="font-size:13px;margin:6px 0">%s</p><p><button class="btn">%s</button></p>'
             '<p class="muted" style="font-size:12px">%s</p></form>') % (
        P, T(s, 'tmdb_key'), esc(lib.CFG.get('tmdb_key') or ''), T(s, 'tmdb_help'), T(s, 'save'), T(s, 'tmdb_note'))
    body += nometa_block(s)
    # leftovers of removed files
    t = tails()
    parts = [(len(t['meta']), T(s, 't_meta')), (sum(len(v) for v in t['pos'].values()), T(s, 't_pos')),
             (len(t['segs']), '%s (%s)' % (T(s, 't_segs'), human_size(sum(x[1] for x in t['segs'])))),
             (len(t['subs']), T(s, 't_subs')), (len(t['art']), T(s, 't_art'))]
    parts = [(n, l) for n, l in parts if n]
    body += ('<form class="set" method="post" action="%sapi/tails_clean"><label>%s</label><p class="muted" style="font-size:13px;margin:4px 0">%s</p>'
             '<p>%s</p>%s</form>') % (
        P, T(s, 'tails'), T(s, 'tails_help') % TAIL_DAYS,
        (' · '.join('%s: %d' % (l, n) for n, l in parts) + ((' · ' + T(s, 't_oldest') % ago(s, t['oldest'])) if t['oldest'] else ''))
        if parts else T(s, 't_none'),
        ('<p><button class="btn" onclick="return confirm(\'%s\')">%s</button></p>' % (esc(T(s, 't_clean_q')), T(s, 't_clean'))) if parts else '')
    # library status and rescan
    body += ('<div class="set"><label>%s</label><p>%s<br><span class="muted">%s: %s%s</span></p>'
             '<form method="post" action="%sapi/rescan" style="display:inline"><button class="btn red">%s</button></form>'
             '<form method="post" action="%sapi/rebuild" style="display:inline"><button class="btn" onclick="return confirm(\'%s\')">%s</button></form>'
             '<p class="muted" style="font-size:13px">%s</p></div>') % (
        T(s, 'library'), T(s, 'lib_stat') % (n, nd, nt), T(s, 'last_scan'),
        ago(s, st['finished']) if st['finished'] else '—', (' · ' + esc(st['err'])) if st['err'] else '', P, T(s, 'rescan'),
        P, esc(T(s, 'rebuild_q')), T(s, 'rebuild'), T(s, 'rescan_help'))
    # cache
    cd = play.cache_dir()
    wr = play.writable(cd)
    body += ('<div class="set"><label>%s</label><p><b>%s</b>%s<br>%s · %s: %s</p>'
             '<p><a class="btn" href="%ssettings/browse?m=cache">%s</a>%s</p>'
             '<form method="post" action="%sapi/cache_limits">%s <input type="text" name="gb" value="%g" size="4"> GB · '
             '%s <input type="text" name="days" value="%g" size="4"> <button class="btn">%s</button></form>'
             '<form method="post" action="%sapi/clearcache"><button class="btn">%s</button></form></div>') % (
        T(s, 'cache'), esc(cd), '' if wr else ' <span style="color:#f66">%s</span>' % T(s, 'not_writable'),
        human_size(play.cache_size()), T(s, 'encoder'), T(s, 'gpu') if play.HW['vaapi'] else T(s, 'cpu'),
        P, T(s, 'cache_change'),
        ('<form method="post" action="%sapi/cache_set" style="display:inline"><input type="hidden" name="path" value="%s"><button class="btn">%s</button></form>'
         % (P, esc(play.DEFAULT_CACHE), T(s, 'cache_default'))) if lib.CFG.get('cache_dir') else '',
        P, T(s, 'cache_gb'), lib.CFG.get('cache_gb') or 20, T(s, 'cache_days'), lib.CFG.get('cache_days') or 14, T(s, 'save'),
        P, T(s, 'clear'))
    return page(s, T(s, 'settings'), body, 'settings')


NOMETA_MAX = 300
NUMBERED = re.compile(r'^\s*\d{1,3}[\s._)-]+\S')


EPISODE = re.compile(r'(?<![a-z])S[\s._]?(\d{1,2})[\s._]?E[\s._]?(\d{1,3})(?!\d)', re.I)      # also "S.01.E.01"


def _letters(name):
    return re.sub(r'[^a-zа-яіїєґё]+', ' ', lib.title_of(name).casefold()).strip()


def nometa_list():
    """Undescribed videos in the chosen folders (recursively). Grouped, so one description (with "Apply to the series")
    covers them: episodes (SxxEyy, or three and more numbered files in a folder: "001. Пылесос") by their series folder
    (the parent of "Season N"); files of one folder that all start alike ("Segun (1980) CD2…CD8") as parts.
    The rest one by one. Each: kind (tv|parts|movie), title, dir, fid (to describe), n (undescribed), total."""
    roots = lib.CFG.get('nometa_dirs') or []
    seen, by_dir = set(), {}
    for r in roots:
        for f in lib.q("SELECT id, name, dir FROM files WHERE dir=? OR dir LIKE ? ESCAPE '\\'", (r, like_prefix(r))):
            if f['id'] not in seen:
                seen.add(f['id'])
                by_dir.setdefault(f['dir'], []).append(f)
    out, series = [], {}
    for d, fs in by_dir.items():
        nnum = sum(1 for f in fs if NUMBERED.match(f['name']))
        eps = [f for f in fs if lib.episode(f['name']) or EPISODE.search(f['name']) or (nnum >= 3 and NUMBERED.match(f['name']))]
        for f in eps:
            g = series.setdefault(meta.series_base(d), [])
            g.append(f)
        rest = [f for f in fs if f not in eps]
        bare = [f for f in rest if not meta.get(f['id'])]
        if len(rest) >= 2 and bare:
            pre = os.path.commonprefix([_letters(f['name']) for f in rest]).strip()
            if len(pre.replace(' ', '')) >= 5:
                bare.sort(key=lambda f: lib.natkey(f['name']))
                out.append({'kind': 'parts', 'title': lib.title_of(bare[0]['name']), 'dir': d, 'fid': bare[0]['id'], 'n': len(bare), 'total': len(rest)})
                continue
        if len(bare) >= 5 and len(bare) == len(rest) and d not in roots:    # a folder of clips, bonuses, home videos
            bare.sort(key=lambda f: lib.natkey(f['name']))
            out.append({'kind': 'folder', 'title': lib.dir_title(d.rsplit('/', 1)[-1]), 'dir': d, 'fid': bare[0]['id'], 'n': len(bare), 'total': len(rest)})
            continue
        out += [{'kind': 'movie', 'title': lib.title_of(f['name']), 'dir': d, 'fid': f['id'], 'n': 1, 'total': 1} for f in bare]
    for d, fs in series.items():
        bare = sorted((f for f in fs if not meta.get(f['id'])), key=lambda f: lib.natkey(f['dir'] + '/' + f['name']))
        if bare:
            out.append({'kind': 'tv', 'title': lib.dir_title(d.rsplit('/', 1)[-1]), 'dir': d, 'fid': bare[0]['id'], 'n': len(bare), 'total': len(fs)})
    order = {'tv': 0, 'parts': 1, 'folder': 2, 'movie': 3}
    return sorted(out, key=lambda x: (order[x['kind']], lib.natkey(x['title'])))


def nometa_block(s):
    roots = lib.CFG.get('nometa_dirs') or []
    dirs = sorted((r['path'] for r in lib.q("SELECT path FROM dirs WHERE path!=''")), key=lib.natkey)
    def frm(a, path, label, cls='btn'):
        return ('<form method="post" action="%sapi/nometa" style="display:inline"><input type="hidden" name="a" value="%s"><input type="hidden" name="path" value="%s">'
                '<button class="%s">%s</button></form>') % (P, a, esc(path), cls, label)
    out = '<div class="set" id="nometa"><label>%s</label><p class="muted" style="font-size:13px;margin:4px 0">%s</p><p><b>%s</b></p>' % (
        T(s, 'nm_h'), T(s, 'nm_help'), T(s, 'nm_dirs'))
    out += ''.join('<div class="srow"><a href="%sd/%s">%s</a>%s</div>' % (P, urllib.parse.quote(r), esc(r), frm('del', r, '&times;'))
                   for r in roots) or '<p class="muted">%s</p>' % T(s, 'nm_none_dirs')
    opts = ''.join('<option value="%s">%s%s</option>' % (esc(d), '&nbsp;&nbsp;&nbsp;' * d.count('/'), esc(d.rsplit('/', 1)[-1]))
                   for d in dirs if d not in roots)
    out += ('<form method="post" action="%sapi/nometa"><input type="hidden" name="a" value="add"><select class="btn" name="path" style="max-width:100%%">'
            '<option value="">%s</option>%s</select> <button class="btn">+ %s</button></form>') % (P, T(s, 'nm_pick'), opts, T(s, 'add'))
    if roots:
        its = nometa_list()
        if not its:
            out += '<p class="muted">%s</p>' % T(s, 'nm_all')
        else:
            out += '<p style="margin-top:12px">%s</p><div class="clist" style="padding:0">' % (
                T(s, 'nm_found') % (sum(1 for x in its if x['kind'] != 'tv'), sum(1 for x in its if x['kind'] == 'tv')))
            for x in its[:NOMETA_MAX]:
                sub = esc(x['dir'] if len(roots) > 1 else (x['dir'][len(roots[0]):].lstrip('/') or '.')) + ((' · ' + T(s, 'nm_eps' if x['kind'] == 'tv' else 'nm_files') % (x['n'], x['total'])) if x['kind'] != 'movie' else '')
                out += ('<div class="cr"><a href="%swatch/%s"><img src="%sth/%s.jpg" alt="" loading="lazy"></a><span>%s%s<small>%s</small></span>'
                        '<a class="btn" href="%sedit/%s?nm=1">%s</a></div>') % (
                    P, x['fid'], P, x['fid'], ('<b>%s</b> · ' % T(s, {'tv': 'series', 'parts': 'nm_parts', 'folder': 'nm_folder'}[x['kind']])) if x['kind'] != 'movie' else '', esc(x['title']), sub,
                    P, x['fid'], T(s, 'nm_do'))
            out += '</div>'
            if len(its) > NOMETA_MAX:
                out += '<p class="muted">%s</p>' % (T(s, 'nm_more') % (len(its) - NOMETA_MAX))
    return out + '</div>'


def inside(path, roots):
    rp = os.path.realpath(path)
    return any(rp == r or rp.startswith(r.rstrip('/') + '/') for r in roots)


def p_browse(h, s, qs):
    """Folder picker for a new source (m=src) or the cache folder (m=cache), limited to the host folder and /data."""
    mode = 'cache' if qs.get('m') == 'cache' else 'src'
    roots = [lib.HOST] + ([lib.DATA] if mode == 'cache' else [])
    cur = qs.get('p') or lib.HOST
    if not inside(cur, roots) or not os.path.isdir(cur):
        cur = lib.HOST
    cur = os.path.realpath(cur)
    try:
        subs = sorted((n for n in os.listdir(cur) if not n.startswith('.') and os.path.isdir(os.path.join(cur, n))), key=lib.natkey)
    except OSError:
        subs = []
    up = os.path.dirname(cur) if cur not in roots else None
    lst = ''.join('<a class="lrow" href="%ssettings/browse?m=%s&amp;p=%s">&#128193; %s</a>' % (
        P, mode, urllib.parse.quote(os.path.join(cur, n)), esc(n)) for n in subs)
    head = '<div class="crumbs"><b>%s</b>%s</div>' % (esc(cur), ''.join(
        ' <a class="btn" href="%ssettings/browse?m=%s&amp;p=%s">%s</a>' % (P, mode, urllib.parse.quote(r), esc(r)) for r in roots if r != cur))
    if up:
        lst = '<a class="lrow" href="%ssettings/browse?m=%s&amp;p=%s">&#8593; ..</a>' % (P, mode, urllib.parse.quote(up)) + lst
    if mode == 'src':
        name = re.sub(r'[^\w.\- ]', '_', os.path.basename(cur)) or 'library'
        act = ('<form class="set" method="post" action="%sapi/src_add"><input type="hidden" name="path" value="%s">'
               '<label>%s</label><input type="text" name="name" value="%s"> <button class="btn red">%s</button></form>') % (
            P, esc(cur), T(s, 'src_name'), esc(name), T(s, 'src_use'))
    else:
        wr = play.writable(cur)
        act = ('<form class="set" method="post" action="%sapi/cache_set"><input type="hidden" name="path" value="%s">'
               '<p class="muted">%s</p><button class="btn red"%s>%s</button>%s</form>') % (
            P, esc(cur), T(s, 'cache_help'), '' if wr else ' disabled', T(s, 'cache_use'),
            '' if wr else ' <span style="color:#f66">%s</span>' % T(s, 'not_writable'))
    title = T(s, 'src_add') if mode == 'src' else T(s, 'cache_change')
    return page(s, title, '<h2>%s</h2>%s%s<div class="pad">%s</div>' % (title, head, act, lst or '<p class="muted">%s</p>' % T(s, 'empty')), 'settings')


def bday_sel(name, cur, n):
    return '<select class="btn" name="%s"><option value="">—</option>%s</select>' % (name, ''.join(
        '<option value="%02d"%s>%02d</option>' % (k, ' selected' if cur == '%02d' % k else '', k) for k in range(1, n)))


def p_who(h, s, qs):
    m = qs.get('m') == '1'
    cards = ''
    for uid in db.idx['order']:
        u = db.idx['users'][uid]
        if m:
            cards += ('<div class="pf" style="display:inline-block;vertical-align:top;width:200px;margin:12px">%s<form method="post" action="%sapi/profile">'
                      '<input type="hidden" name="a" value="ren"><input type="hidden" name="u" value="%s"><p><input type="text" name="name" value="%s" style="width:160px"></p>'
                      '<p class="muted" style="margin:4px 0;font-size:13px">%s</p><p>%s %s</p>'
                      '<button class="btn">%s</button>%s</form></div>') % (
                avatar(uid, 72), P, uid, esc(u['name']), T(s, 'bday_l'), bday_sel('bd', (u.get('bday') or '-').split('-')[-1], 32),
                bday_sel('bm', (u.get('bday') or '-').split('-')[0], 13), T(s, 'save'),
                ('<button class="btn" name="a" value="del" onclick="return confirm(\'%s?\')">%s</button>' % (T(s, 'delete'), T(s, 'delete')))
                if len(db.idx['order']) > 1 else '')
        else:
            cards += '<a class="pf%s" href="%sapi/use?u=%s">%s<b>%s</b></a>' % (' on' if uid == REQ.uid else '', P, uid, avatar(uid, 96), esc(u['name']))
    if m:
        cards += ('<div style="margin-top:20px"><form method="post" action="%sapi/profile"><input type="hidden" name="a" value="add">'
                  '<input type="text" name="name" placeholder="%s"> <button class="btn red">+ %s</button></form>'
                  '<p><a class="btn" href="%swho">%s</a></p></div>') % (P, T(s, 'name'), T(s, 'add'), P, T(s, 'done'))
    else:
        cards += '<p style="margin-top:24px"><a class="btn" href="%swho?m=1">%s</a></p>' % (P, T(s, 'manage'))
    return page(s, T(s, 'who'), '<div class="whos"><h2>%s</h2>%s</div>' % (T(s, 'who'), cards))


def activity_html(s):
    rows = []
    st = lib.STATUS
    if st['phase'] == 'scan':
        rows.append('<div class="ar"><b>%s</b><small>%s: %d</small></div>' % (T(s, 'act_scan'), T(s, 'found'), st['found']))
    if st['probe_left']:
        rows.append('<div class="ar"><b>%s</b><small>%s: %d</small></div>' % (T(s, 'act_probe'), T(s, 'left'), st['probe_left']))
    if st['thumb_left']:
        tot = lib.q1('SELECT count(*) c FROM files')['c'] or 1
        rows.append('<div class="ar"><b>%s</b><small>%s: %d</small><span class="pb"><i style="width:%d%%"></i></span></div>' % (
            T(s, 'act_thumb'), T(s, 'left'), st['thumb_left'], 100 - 100 * st['thumb_left'] // tot))
    for a in play.activity():
        f = lib.q1('SELECT * FROM files WHERE id=?', (a['id'],))
        name = part_title(s, f) if f else a['id']
        rows.append('<div class="ar"><a href="%swatch/%s"><b>%s</b></a><small>%s %dp · %s / %s%s</small><span class="pb"><i style="width:%d%%"></i></span></div>' % (
            P, a['id'], esc(name), T(s, 'act_tr'), a['q'], fmt_dur(a['done'] * play.SEG), fmt_dur(a['total'] * play.SEG),
            ((' · ' + T(s, 'act_paused')) if a['paused'] else '') +
            ((' · ' + T(s, 'act_closes') % fmt_dur(a['left'])) if a['idle'] >= 30 else ''), min(100, 100 * a['done'] // max(1, a['total']))))
    return '<a href="#" class="x">&times;</a><h4>%s</h4>%s' % (T(s, 'act'), ''.join(rows) or '<p class="muted">%s</p>' % T(s, 'act_none'))


# ================================================================ HTTP
class R(Exception):
    def __init__(self, code, body=b'', ctype='text/html; charset=utf-8', headers=None):
        self.code, self.body, self.ctype, self.headers = code, body if isinstance(body, bytes) else body.encode(), ctype, headers or {}


STATIC = {}
for _n, _p in (('icon.png', os.path.join(HERE, 'icon.png')), ('hls.min.js', os.environ.get('HLSJS', '/vendor/hls.min.js'))):
    try:
        STATIC[_n] = open(_p, 'rb').read()
    except OSError:
        pass
HLSJS_GZ = gzip.compress(STATIC['hls.min.js'], 9) if 'hls.min.js' in STATIC else None
PLACEHOLDER = (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 90"><rect width="160" height="90" fill="#222"/>'
               b'<path d="M70 32l24 13-24 13z" fill="#444"/></svg>')


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def send(self, code, body=b'', ctype='text/html; charset=utf-8', headers=None):
        body = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def begin(self):
        REQ.uid = pick_user(self)
        u = urllib.parse.urlsplit(self.path)
        p = urllib.parse.unquote(u.path)
        if not p.startswith(P):
            raise R(302, b'', headers={'Location': P})
        return p[len(P):], {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            p, qs = self.begin()
            self.route(p, qs)
        except R as r:
            self.send(r.code, r.body, r.ctype, r.headers)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            import traceback
            traceback.print_exc()
            try:
                self.send(500, 'error: %s' % esc(e))
            except Exception:
                pass

    def html(self, h):
        if h is None:
            raise R(404, 'not found')
        raise R(200, h, headers={'Cache-Control': 'no-store'})

    def route(self, p, qs):
        s = settings(self)
        if p == '':
            self.html(p_catalog_page(self, s, qs, ''))
        if p == 'files':
            self.html(p_files(self, s, qs))
        if p.startswith('d/'):
            self.html(p_dir(self, s, p[2:].strip('/')))
        if p == 'search':
            self.html(p_search(self, s, qs))
        if p == 'new':
            self.html(p_new(self, s, qs))
        m = re.match(r'^watch/(\w{12})$', p)
        if m:
            self.html(p_watch(self, s, m.group(1), qs))
        if p == 'settings':
            self.html(p_settings(self, s, qs))
        m = re.match(r'^edit/(\w{12})$', p)
        if m:
            self.html(p_edit(self, s, m.group(1), qs))
        m = re.match(r'^person/(\d+)/tr$', p)
        if m:
            self.html(p_person_tr(self, s, int(m.group(1)), qs))
        m = re.match(r'^person/(\d+)$', p)
        if m:
            self.html(p_person(self, s, int(m.group(1)), qs))
        if p.startswith('genre/'):
            self.html(p_genre(self, s, p[6:], qs))
        if p == 'series':
            self.html(p_series(self, s, qs))
        if p == 'catalog':
            self.html(p_catalog_page(self, s, qs))
        if p == 'people':
            self.html(p_people(self, s, qs))
        if p == 'colls':
            self.html(p_colls(self, s, qs))
        if p == 'colls/find':
            self.html(p_colls_find(self, s, qs))
        m = re.match(r'^coll/(\d+)$', p)
        if m:
            self.html(p_coll(self, s, int(m.group(1)), qs))
        if p == 'genres':
            self.html(p_genres(self, s, qs))
        if p == 'years':
            self.html(p_years(self, s, qs))
        if p == 'api/tmdb_search':
            try:
                y = int(qs.get('y') or 0)
            except ValueError:
                y = 0
            try:
                items = meta.search((qs.get('q') or '').strip(), y, qs.get('k', 'movie'), s['lg'])
            except meta.TmdbError as e:
                raise R(502, json.dumps({'err': str(e)}), 'application/json')
            raise R(200, json.dumps({'items': items}), 'application/json')
        if p == 'api/tmdb_get':
            try:
                d = meta.details(qs.get('k', 'movie'), int(qs.get('id') or 0), s['lg'], int(qs.get('s') or 0) if (qs.get('s') or '').isdigit() else 0,
                                 int(qs.get('e') or 0) if (qs.get('e') or '').isdigit() else 0)
            except meta.TmdbError as e:
                raise R(502, json.dumps({'err': str(e)}), 'application/json')
            raise R(200, json.dumps(d), 'application/json')
        if p == 'settings/browse':
            self.html(p_browse(self, s, qs))
        if p == 'who':
            self.html(p_who(self, s, qs))
        if p == 'api/use':
            uid = qs.get('u', '')
            if uid in db.idx['users']:
                raise R(303, b'', headers={'Location': P, 'Set-Cookie': 'mu=%s; Path=%s; Max-Age=315360000; SameSite=Lax' % (uid, P)})
            raise R(303, b'', headers={'Location': P + 'who'})
        m = re.match(r'^th/(\w{12})\.jpg$', p)
        if m:
            fp = lib.thumb_path(m.group(1))
            if os.path.exists(fp):
                raise R(200, open(fp, 'rb').read(), 'image/jpeg', {'Cache-Control': 'max-age=2592000'})
            raise R(200, PLACEHOLDER, 'image/svg+xml', {'Cache-Control': 'no-store'})
        m = re.match(r'^thc/(\w{12})/(\d+)-(\d+)\.jpg$', p)
        if m:
            fp = lib.cand_path(m.group(1), int(m.group(2)), int(m.group(3)))
            if os.path.exists(fp):
                raise R(200, open(fp, 'rb').read(), 'image/jpeg', {'Cache-Control': 'max-age=3600'})
            raise R(404, 'no frame')
        if p == 'api/cands':
            raise R(200, cands_json(qs.get('id', '')), 'application/json')
        if p == 'api/thumbs':
            ids = [x for x in qs.get('ids', '').split(',') if re.match(r'^\w{12}$', x)][:200]
            rows = lib.q('SELECT id,thumb_t FROM files WHERE thumb=1 AND id IN (%s)' % ','.join('?' * len(ids)), ids) if ids else []
            raise R(200, json.dumps({r['id']: int(r['thumb_t'] * 10) for r in rows}), 'application/json')
        if p == 'api/trs':
            ids, html_ = trs_block(s)
            raise R(200, json.dumps({'ids': ','.join(ids), 'html': html_}), 'application/json')
        if p == 'api/ping':           # the Android app checks a server address with this
            raise R(200, json.dumps({'app': 'media-library'}), 'application/json')
        if p == 'api/activity':
            n = len(play.activity()) + (1 if lib.busy() else 0)
            raise R(200, json.dumps({'n': n, 'html': activity_html(s), 'ids': sorted(play.busy_ids())}), 'application/json')
        m = re.match(r'^hls/(\w{12})/(\d{3,4})/a(\d+)/(?:(\w{1,16})/)?(index\.m3u8|s(\d{5})\.ts)$', p)
        if m:
            self.hls(m)
        m = re.match(r'^f/(\w{12})(/.*)?$', p)
        if m:
            f = lib.q1('SELECT * FROM files WHERE id=?', (m.group(1),))
            if not f:
                raise R(404, 'not found')
            ext = os.path.splitext(f['name'])[1].lower()
            lib.quiet()
            extra = {'Content-Disposition': "attachment; filename*=UTF-8''%s" % urllib.parse.quote(f['name'])} if qs.get('dl') else {}
            return self.send_file(lib.abspath(f['path']), MIME.get(ext, 'application/octet-stream'), extra)
        m = re.match(r'^cmp/(\w{12})/a(\d+)/[^/]*\.ts$', p)
        if m:                                   # "In a player (compatible)": one continuous remuxed stream
            f = lib.q1('SELECT * FROM files WHERE id=?', (m.group(1),))
            if not f:
                raise R(404, 'not found')
            return self.send_compat(f, int(m.group(2)))
        m = re.match(r'^m3u/(\w{12})\.m3u$', p)
        if m:
            f = lib.q1('SELECT * FROM files WHERE id=?', (m.group(1),))
            if not f:
                raise R(404, 'not found')
            host = self.headers.get('Host') or 'localhost'
            sch = 'https' if self.headers.get('X-Forwarded-Proto') == 'https' else 'http'     # nginx says how the page came
            url = '%s://%s%sf/%s/%s' % (sch, host, P, f['id'], urllib.parse.quote(f['name']))
            cm = re.match(r'^(\d+)$', qs.get('c', ''))   # "compatible": the remuxed stream of that audio track
            if cm:
                url = '%s://%s%scmp/%s/a%s/%s.ts' % (sch, host, P, f['id'], cm.group(1), urllib.parse.quote(f['id']))
            body = '#EXTM3U\n#EXTINF:%d,%s\n%s\n' % (int(f['dur']), lib.title_of(f['name']), url)
            raise R(200, body.encode(), 'audio/x-mpegurl', {'Content-Disposition': "attachment; filename*=UTF-8''%s.m3u" % urllib.parse.quote(lib.title_of(f['name']))})
        m = re.match(r'^sub/(\w{12})/([\w]+)\.vtt$', p)
        if m:
            f = lib.q1('SELECT * FROM files WHERE id=?', (m.group(1),))
            fp = play.subtitle(f, m.group(2)) if f else None
            if not fp:
                raise R(404, 'not found')
            raise R(200, open(fp, 'rb').read(), 'text/vtt; charset=utf-8')
        if p == 'hls.min.js' and HLSJS_GZ:
            if 'gzip' in (self.headers.get('Accept-Encoding') or ''):
                raise R(200, HLSJS_GZ, 'application/javascript', {'Content-Encoding': 'gzip', 'Cache-Control': 'max-age=604800'})
            raise R(200, STATIC['hls.min.js'], 'application/javascript', {'Cache-Control': 'max-age=604800'})
        m = re.match(r'^art/(poster|backdrop|profile)/([\w.-]+\.(?:jpg|jpeg|png|webp))$', p)
        if m:
            fp = meta.art_file(m.group(1), '/' + m.group(2))
            if not os.path.exists(fp):
                raise R(404, 'not found')
            raise R(200, open(fp, 'rb').read(), 'image/png' if fp.endswith('.png') else 'image/jpeg', {'Cache-Control': 'max-age=2592000'})
        if p == 'app.apk' and os.path.exists(APK):
            raise R(200, open(APK, 'rb').read(), 'application/vnd.android.package-archive',
                    {'Content-Disposition': 'attachment; filename="movies-app.apk"', 'Cache-Control': 'no-cache'})
        if p == 'icon.png' and 'icon.png' in STATIC:
            raise R(200, STATIC['icon.png'], 'image/png', {'Cache-Control': 'max-age=604800'})
        raise R(404, 'not found')

    def hls(self, m):
        f = ensure_probed(lib.q1('SELECT * FROM files WHERE id=?', (m.group(1),)))
        q = int(m.group(2))
        if not f or not f['dur'] or q not in play.qualities(f):
            raise R(404, 'not found')
        a = int(m.group(3))
        if m.group(5) == 'index.m3u8':
            raise R(200, play.playlist(f).encode(), 'application/vnd.apple.mpegurl', {'Cache-Control': 'no-cache'})
        k = int(m.group(6))
        lib.quiet()
        if k >= play.nsegs(f['dur']):
            raise R(404, 'not found')
        fp = play.job(f, q, a, m.group(4) or '-').get(k)      # one job per player tab
        if not fp:
            raise R(503, 'segment not ready', 'text/plain', {'Retry-After': '2'})
        self.send_file(fp, 'video/mp2t')

    def send_compat(self, f, a):
        """The whole film as one MPEG-TS of an estimated size. A Range request is turned into a time (offset / size
        x duration) and ffmpeg starts there with the real timestamps (-copyts), so players can seek: they jump by
        bytes and check the timestamps they land on."""
        size, dur = play.compat_size(f), max(1.0, f['dur'] or 1.0)
        a0, b0, code = 0, size - 1, 200
        m = re.match(r'bytes=(\d*)-(\d*)', self.headers.get('Range') or '')
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                a0 = int(m.group(1))
                b0 = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
            else:
                a0 = max(0, size - int(m.group(2)))
            if a0 >= size:
                raise R(416, b'', headers={'Content-Range': 'bytes */%d' % size})
            code = 206
        self.send_response(code)
        self.send_header('Content-Type', 'video/mp2t')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(b0 - a0 + 1))
        if code == 206:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (a0, b0, size))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if self.command == 'HEAD':
            return
        self.close_connection = True            # a short stream (the size is only an estimate) must end the connection
        st = play.compat_stream(f, a, a0, size)
        pos, left = a0, b0 - a0 + 1
        try:
            while left > 0:
                chunk = st.read(pos, min(1 << 16, left))
                if not chunk:                   # end of the film, or this part has left the window
                    break
                self.wfile.write(chunk)
                pos += len(chunk)
                left -= len(chunk)
                lib.quiet()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass                                # the player closed it (stop, seek, back)

    def send_file(self, fp, ctype, extra=None):
        try:
            size = os.path.getsize(fp)
        except OSError:
            raise R(404, 'not found')
        rng = self.headers.get('Range')
        a, b, code = 0, size - 1, 200
        m = re.match(r'bytes=(\d*)-(\d*)', rng or '')
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                a = int(m.group(1))
                b = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
            else:
                a = max(0, size - int(m.group(2)))
            if a >= size:
                raise R(416, b'', headers={'Content-Range': 'bytes */%d' % size})
            code = 206
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(b - a + 1))
        if code == 206:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (a, b, size))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command == 'HEAD':
            return
        with open(fp, 'rb') as fh:
            fh.seek(a)
            left = b - a + 1
            while left > 0:
                chunk = fh.read(min(1 << 20, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)
                lib.quiet()

    def do_POST(self):
        try:
            p, qs = self.begin()
            n = int(self.headers.get('Content-Length') or 0)
            raw = self.rfile.read(n) if n else b''
            f = {k: v[-1] for k, v in urllib.parse.parse_qs(raw.decode('utf-8', 'replace'), keep_blank_values=True).items()}
            self.post(p, f)
        except R as r:
            self.send(r.code, r.body, r.ctype, r.headers)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.send(500, 'error: %s' % esc(e))

    def post(self, p, f):
        s = settings(self)
        ok = R(200, b'ok', 'text/plain')
        if p == 'api/stop':
            i, ss = f.get('id', ''), f.get('s', '')
            if re.match(r'^\w{12}$', i) and re.match(r'^[a-z0-9]{1,16}$', ss):
                play.stop(i, ss)
            raise R(204, b'')
        if p == 'api/pos':
            i = f.get('id', '')
            if re.match(r'^\w{12}$', i):
                with db.lock:
                    pos = POS()
                    e = pos.setdefault(i, {})
                    e.update(p=int(float(f.get('p') or 0)), d=int(float(f.get('d') or 0)), t=time.time())
                    if f.get('w') == '1' or (e['d'] and e['p'] >= e['d'] * 0.93):
                        e['w'] = 1
                    elif e.get('w') and e['p'] < e['d'] * 0.5 and e['p'] > 30:
                        e.pop('w', None)      # watching it again
                    db.dirty.add(REQ.uid)
            raise ok
        if p == 'api/watched':
            i = f.get('id', '')
            with db.lock:
                if f.get('w') == '1':
                    POS()[i] = {'p': 0, 'd': int(float(f.get('d') or 0)), 't': time.time(), 'w': 1}
                else:
                    POS().pop(i, None)
                db.dirty.add(REQ.uid)
            raise ok
        if p == 'api/set':
            for k in ('q', 'ap'):
                if k in f:
                    s[k] = f[k]
            raise R(200, b'ok', 'text/plain', {'Set-Cookie': settings_cookie(settings_valid(s))})
        if p == 'api/prefs':
            def num(k, lo, hi, dflt):
                try:
                    return max(lo, min(hi, float((f.get(k) or '').replace(',', '.'))))
                except ValueError:
                    return dflt
            with db.lock:
                pr = PREFS()
                pr['fan_n'] = int(num('fan_n', 0, 15, FAN))
                pr['fan_deg'] = num('fan_deg', 0, 60, FAN_DEG)
                pr['fan_ord'] = 'random' if f.get('fan_ord') == 'random' else 'new'
                db.dirty.add(REQ.uid)
            raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(T(s, 'saved'))})
        if p == 'api/settings':
            for k in ('lg', 'q', 'th'):
                if k in f:
                    s[k] = f[k]
            raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(T(settings_valid(s), 'saved')),
                                       'Set-Cookie': settings_cookie(settings_valid(s))})
        back = lambda m='': R(303, b'', headers={'Location': P + 'settings' + ('?msg=' + urllib.parse.quote(m) if m else '')})
        if p == 'api/rescan':
            play.clear()            # a rescan also drops the transcoding and subtitle caches
            play.clear_subs()
            threading.Thread(target=lib.scan, daemon=True).start()
            raise back(T(s, 'rescan_started'))
        if p == 'api/rebuild':
            play.clear()
            play.clear_subs()
            lib.reset_all()
            threading.Thread(target=lib.scan, daemon=True).start()
            raise back(T(s, 'rescan_started'))
        if p == 'api/clearcache':
            play.clear()
            raise back()
        if p == 'api/src_add':
            path, name = os.path.realpath(f.get('path', '')), f.get('name', '').strip()
            if not inside(path, [lib.HOST]) or not os.path.isdir(path):
                raise back(T(s, 'bad_path'))
            if not re.match(r'^[\w.\- ]{1,60}$', name) or name in lib.sources():
                raise back(T(s, 'bad_name'))
            lib.CFG['sources'].append({'name': name, 'path': path})
            lib.save_config()
            threading.Thread(target=lib.scan, daemon=True).start()
            raise back(T(s, 'rescan_started'))
        if p == 'api/src_del':
            lib.CFG['sources'] = [x for x in lib.CFG['sources'] if x['name'] != f.get('name')]
            lib.save_config()
            threading.Thread(target=lib.scan, daemon=True).start()
            raise back(T(s, 'rescan_started'))
        if p == 'api/exclude':
            lib.CFG['exclude'] = [x.strip().strip('/') for x in f.get('ex', '').replace(',', '\n').splitlines() if x.strip().strip('/')]
            lib.save_config()
            threading.Thread(target=lib.scan, daemon=True).start()
            raise back(T(s, 'rescan_started'))
        if p == 'api/cache_set':
            path = os.path.realpath(f.get('path', ''))
            if not inside(path, [lib.HOST, lib.DATA]) or not play.writable(path):
                raise back(T(s, 'not_writable'))
            play.move_cache(path)
            raise back(T(s, 'saved'))
        if p == 'api/cache_limits':
            try:
                lib.CFG['cache_gb'] = max(1.0, float(f.get('gb', '20').replace(',', '.')))
                lib.CFG['cache_days'] = max(1.0, float(f.get('days', '14').replace(',', '.')))
            except ValueError:
                raise back(T(s, 'bad_value'))
            lib.save_config()
            threading.Thread(target=play.prune, daemon=True).start()
            raise back(T(s, 'saved'))
        if p == 'api/meta_save':
            i = f.get('id', '')
            if not re.match(r'^\w{12}$', i) or not lib.q1('SELECT 1 FROM files WHERE id=?', (i,)):
                raise R(404, 'no file')
            try:
                ppl = json.loads(f.get('people') or '{}')
            except ValueError:
                ppl = {}
            num = lambda k: int(f.get(k)) if (f.get(k) or '').strip().isdigit() else 0
            cast = []
            for line in (f.get('cast') or '').splitlines():
                parts = re.split(r'\s+[—–-]\s+|\s*[—–]\s*', line.strip(), maxsplit=1)
                name, role = parts[0].strip(), (parts[1].strip() if len(parts) > 1 else '')
                if name:
                    cast.append({'name': name, 'role': role, 'tmdb': ppl.get(name, 0)})
            data = {'kind': 'tv' if f.get('kind') == 'tv' else 'movie', 'title': f.get('title', ''), 'otitle': f.get('otitle', ''),
                    'year': num('year'), 'genres': (f.get('genres') or '').split(','), 'overview': f.get('overview', ''),
                    'show': f.get('show', ''), 'season': num('season'), 'episode': num('episode'), 'ep_title': f.get('ep_title', ''),
                    'tmdb': num('tmdb'), 'cast': cast,
                    'directors': [{'name': x.strip(), 'tmdb': ppl.get(x.strip(), 0)} for x in (f.get('directors') or '').split(',') if x.strip()]}
            if data['kind'] == 'movie':
                data.update(show='', season=0, episode=0, ep_title='')
            data['lang'] = s['lg'] if data['tmdb'] else ''
            data['poster'], data['backdrop'] = f.get('poster', ''), f.get('backdrop', '')
            for k in ('poster', 'backdrop'):      # local copies, so pages never load images from the internet
                if data[k] and not meta.fetch_art(k, data[k]):
                    data[k] = ''
            meta.save(i, data)
            n = meta.apply_series(i, data, s['lg']) if data['kind'] == 'tv' and f.get('series') == '1' else -1
            if data['kind'] == 'movie' and f.get('parts') == '1':     # the other files of a movie in several parts
                n = 0
                for x in meta.name_parts(i):
                    if x != i:
                        meta.save(x, data)
                        n += 1
            note = T(s, 'meta_saved_p' if data['kind'] == 'movie' else 'meta_saved_n') % n if n >= 0 else T(s, 'saved')
            if f.get('nm') == '1':       # came from the "without a description" list in Settings: back to it
                raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(note) + '#nometa'})
            raise R(303, b'', headers={'Location': P + 'watch/' + i + '?msg=' + urllib.parse.quote(note)})
        if p == 'api/coll':
            self.coll_post(s, f)
        if p == 'api/nometa':
            path, roots = f.get('path', ''), list(lib.CFG.get('nometa_dirs') or [])
            if f.get('a') == 'add' and path and path not in roots and lib.q1('SELECT 1 FROM dirs WHERE path=?', (path,)):
                roots.append(path)
            elif f.get('a') == 'del':
                roots = [r for r in roots if r != path]
            lib.CFG['nometa_dirs'] = roots
            lib.save_config()
            raise R(303, b'', headers={'Location': P + 'settings#nometa'})
        if p == 'api/meta_del':
            i = f.get('id', '')
            if re.match(r'^\w{12}$', i):
                meta.remove(i)
            raise R(303, b'', headers={'Location': P + 'watch/' + i})
        if p == 'api/tails_clean':
            n = clean_tails()
            raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(T(s, 't_done') % n)})
        if p == 'api/person_tr':
            pid = int(f['pid']) if (f.get('pid') or '').isdigit() else 0
            pr = meta.person(pid)
            if not pr:
                raise R(404, 'no person')
            k = 0
            while 'src%d' % k in f:
                src, tr = f['src%d' % k].strip(), (f.get('tr%d' % k) or '').strip()
                if src:
                    people.set_role(src, s['lg'], tr or src)      # empty: the original as it is
                k += 1
            if 'bio' in f:
                people.set_bio(pr['tmdb'], s['lg'], f['bio'].strip())
            raise R(303, b'', headers={'Location': '%sperson/%d?msg=%s' % (P, pid, urllib.parse.quote(T(s, 'saved')))})
        if p == 'api/deepl_key':
            lib.CFG['deepl_key'] = (f.get('key') or '').strip()
            lib.save_config()
            note = T(s, 'saved')
            if lib.CFG['deepl_key']:
                err, use = people.deepl_check(lib.CFG['deepl_key'])
                note = T(s, 'deepl_bad') % err if err else T(s, 'deepl_ok') % use
            raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(note)})
        if p == 'api/tmdb_key':
            lib.CFG['tmdb_key'] = (f.get('key') or '').strip()
            lib.save_config()
            if not lib.CFG['tmdb_key']:
                note = T(s, 'key_none')
            else:
                try:
                    meta._get('configuration', s['lg'])
                    note = T(s, 'key_ok')
                except meta.TmdbError as e:
                    note = T(s, 'key_bad') % e
            raise R(303, b'', headers={'Location': P + 'settings?msg=' + urllib.parse.quote(note)})
        if p == 'api/cands':
            i = f.get('id', '')
            if not re.match(r'^\w{12}$', i) or not lib.start_cands(i, f.get('more') == '1'):
                raise R(404, 'no file')
            raise R(200, cands_json(i), 'application/json')
        if p == 'api/pick':
            i = f.get('id', '')
            try:
                ok_ = re.match(r'^\w{12}$', i) and lib.pick_cand(i, int(f.get('gen', 0)), int(f.get('k', -1)))
            except ValueError:
                ok_ = False
            if ok_:
                share_thumb(i)
            r = lib.q1('SELECT thumb_t FROM files WHERE id=?', (i,)) if ok_ else None
            raise R(200 if r else 409, json.dumps({'v': int(r['thumb_t'] * 10) if r else 0}), 'application/json')
        if p == 'api/rethumb':
            i = f.get('id', '')
            if not re.match(r'^\w{12}$', i):
                raise R(400, 'bad id')
            ok_ = lib.remake_thumb(i, f.get('t') if f.get('t') not in (None, '') else None)
            if ok_:
                share_thumb(i)
            r = lib.q1('SELECT thumb,thumb_t FROM files WHERE id=?', (i,))
            raise R(200 if ok_ and r and r['thumb'] == 1 else 500, json.dumps({'v': int(r['thumb_t'] * 10) if r else 0}), 'application/json')
        if p == 'api/profile':
            a, uid = f.get('a'), f.get('u', '')
            if a == 'add' and f.get('name', '').strip():
                db.add(f['name'].strip())
            elif a == 'ren' and uid in db.idx['users'] and f.get('name', '').strip():
                with db.lock:
                    db.idx['users'][uid]['name'] = f['name'].strip()[:40]
                    bm, bd = f.get('bm', ''), f.get('bd', '')
                    if bm.isdigit() and bd.isdigit() and 1 <= int(bm) <= 12 and 1 <= int(bd) <= 31:
                        db.idx['users'][uid]['bday'] = '%02d-%02d' % (int(bm), int(bd))
                    else:
                        db.idx['users'][uid].pop('bday', None)
                    db.save_index()
            elif a == 'del':
                db.remove(uid)
            raise R(303, b'', headers={'Location': P + 'who?m=1'})
        raise R(404, 'not found')


def coll_post(self, s, f):
    """Everything that changes collections; answers with a redirect back (to the page given in "back")."""
    a, key, name = f.get('a', ''), f.get('k', ''), (f.get('name') or '').strip()
    back = f.get('back') or ''
    back = back if back.startswith(P) and '\n' not in back and '\r' not in back else P + 'colls'
    cid = int(f['c']) if (f.get('c') or '').isdigit() else 0
    c = colls.get(cid) if cid else None

    def go(note='', to=None):
        u, _, frag = (to or back).partition('#')
        if note:
            u += ('&' if '?' in u else '?') + 'msg=' + urllib.parse.quote(note)
        if frag:
            u += '#' + frag
        raise R(303, b'', headers={'Location': u})

    def fill(c2, tid):
        n, tot, here = colls.tmdb_fill(c2['id'], tid, s['lg'])
        return T(s, 'coll_tmdb_r') % (c2['name'], n, tot, here)

    if a == 'new':
        if not name:
            go()
        go(to='%scoll/%d?e=1' % (P, colls.create(name, f.get('kind'))))
    if a == 'add':
        known = {x['key'] for x in meta.items()}
        if key not in known:
            go()
        if f.get('tm') == '1':            # the movie's whole franchise, as TMDB knows it
            m = meta.get(key[3:]) if key.startswith('mv:') else None
            if not m or not m['tmdb']:
                go()
            try:
                tc = colls.tmdb_of_movie(m['tmdb'], s['lg'])
                if not tc:
                    go(T(s, 'coll_tmdb_nomv'))
                c = next((x for x in colls.all_() if x['tmdb'] == tc[0]), None)
                if not c:
                    nm = colls.clean_name(tc[1])
                    c = colls.get(colls.create(nm, 'franchise', tc[0]))
                note = fill(c, tc[0])
            except meta.TmdbError as e:
                go(str(e))
            colls.add(c['id'], key)
            go(note)
        if name:
            c = colls.get(colls.create(name, f.get('kind')))
        if not c:
            go()
        colls.add(c['id'], key)
        go(T(s, 'coll_added') % c['name'])
    tid = int(f['t']) if (f.get('t') or '').isdigit() else 0
    if a == 'scan':
        colls.scan_start(s['lg'], f.get('again') == '1')
        go(to=P + 'colls/find#sugg')
    if a in ('sg_ok', 'sg_all'):
        n = 0
        for t in ([tid] if a == 'sg_ok' else [x['tid'] for x in colls.suggestions()]):
            c2, k = colls.accept(t)
            n += 1 if c2 and k else 0
        go(T(s, 'sg_done') % n, P + 'colls/find#sugg')
    if a == 'sg_no' and tid:
        colls.dismiss(tid)
        go(to=P + 'colls/find#sugg')
    if a == 'sg_back':
        colls.undismiss()
        go(to=P + 'colls/find#sugg')
    if a == 'kw_ok' and tid:
        c2, k = colls.kw_accept(tid, name)
        go(T(s, 'sg_done') % (1 if c2 and k else 0), P + 'colls/find#themes')
    if a == 'kw_no' and tid:
        colls.kw_dismiss(tid)
        go(to=P + 'colls/find#themes')
    if a == 'kw_back':
        colls.kw_undismiss()
        go(to=P + 'colls/find#themes')
    if a == 'list':
        try:
            c2, n, tot = colls.list_import(f.get('ref') or '', s['lg'])
        except meta.TmdbError as e:
            go(str(e), P + 'colls/find#tlist')
        if c2:
            go(T(s, 'tl_done') % (c2['name'], n, tot), '%scoll/%d' % (P, c2['id']))
        go(T(s, 'tl_none') % tot if tot else T(s, 'tl_bad'), P + 'colls/find#tlist')
    if not c:
        go()
    if a == 'kw_add' and key.isdigit():          # every library entry with this TMDB keyword
        e = colls.kw_index().get(int(key))
        have = set(colls.keys(c['id']))
        for it in (e or {}).get('items', []):
            if it['key'] not in have:
                colls.add(c['id'], it['key'])
        go()
    if a == 'rm':
        colls.remove(c['id'], key)
        go()
    if a == 'upd':
        if name:
            colls.update(c['id'], name, f.get('kind'))
        go(T(s, 'saved'))
    if a == 'del':
        colls.delete(c['id'])
        go(to=P + 'colls')
    if a == 'tmdb':
        try:
            tc = (c['tmdb'], c['name']) if c['tmdb'] else colls.tmdb_find(c['name'], s['lg'])
            if not tc:
                go(T(s, 'coll_tmdb_no'))
            go(fill(c, tc[0]))
        except meta.TmdbError as e:
            go(str(e))
    go()


H.coll_post = coll_post


def settings_valid(s):
    d = {'lg': 'uk', 'q': 'auto', 'ap': '1', 'th': 'auto'}
    if s.get('th') in TH_OPTS:
        d['th'] = s['th']
    if s.get('lg') in LANGS:
        d['lg'] = s['lg']
    if s.get('q') in ('auto', 'orig', '1080', '720', '480', '360'):
        d['q'] = s['q']
    if str(s.get('ap')) in ('0', '1'):
        d['ap'] = str(s['ap'])
    return d


def flusher():
    while True:
        time.sleep(30)
        db.flush()


def on_term(*a):
    db.flush()
    for j in list(play.jobs.values()):
        j.kill()
    os._exit(0)


def main():
    lib.start()
    play.start()
    threading.Thread(target=flusher, daemon=True).start()
    signal.signal(signal.SIGTERM, on_term)
    srv = ThreadingHTTPServer(('0.0.0.0', PORT), H)
    srv.daemon_threads = True
    print('Movies on :%d, sources: %s' % (PORT, ', '.join('%s=%s' % kv for kv in lib.sources().items())), flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
