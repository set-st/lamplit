#!/usr/bin/env python3
"""Light Tube: a YouTube client for old browsers (iOS 8 Safari and up).
Pages are rendered on the server; video is remuxed to HLS (H.264 + AAC) that old iOS plays natively.

How the HTML is made (every page comes from templates/, Jinja2; Python builds no page markup):
- templates/base.html is the frame (header, page data window.D, scripts). A page template extends it and fills its body:
  {% extends 'base.html' %}{% block body %}...{% endblock %}; Python renders it with page(s, title, 'area/name.html',
  active, data, **values). A page's own scripts go into {% block scripts %} (after app.js).
- One folder per area: home/ (home, feeds), search/, channels/ (channel, channel list, subscriptions), playlist/,
  watch/ (the video page, its macros.html: controls, download / save buttons, "in the playlist" box, comments; the MP4
  download page), library/ (library, lists, history), settings/, profiles/ ("who is watching"). parts/cards.html holds
  the cards, grids, "More", section titles, the channel strip and the toggle buttons; parts/common.html the linkified
  text, the bare error page and the background tasks panel. The header and the avatar come from shared/ui.html and the
  common styles from base.css, both in shared/ (mounted at /shared): the same files for Movies, Music and Tube.
- static/: app.css (Tube's own styles, after base.css), app.js (every page), player.js, inpl.js, ytpl.js (the video page),
  served as static/<name>?v=<content hash>, gzipped, cached for a year.
- Globals in every template and macro: t(key) (the text in the visitor's language, by REQ.s, set for every request),
  icon (the SVG icons), P (the URL prefix), static(name) (a static file's URL).
- Python computes (YouTube data, the profile's lists, progress, which marks) and passes plain values: cards() prepares
  videos / channels / playlists for the card macro. Autoescape is on: never pass pre-escaped text. |safe only for
  trusted HTML: icons, the JSON blob, the video description made by yt.video_page(); labels with entities are Markup.
- Parts sent alone (the next cards of a grid, comments, "in the playlist", the activity panel) come from a macro:
  macros(name).macro(...) returns Markup; frag() sends it."""
import base64, gzip, hashlib, html, json, os, re, sys, threading, time, traceback, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import jinja2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import yt, stream

DATA = os.environ.get('TUBE_DATA', '/data')
P = '/tube/'
PORT = int(os.environ.get('PORT', '8095'))
IMG = os.path.join(DATA, 'img')
os.makedirs(IMG, exist_ok=True)
os.makedirs(stream.CACHE, exist_ok=True)
esc = lambda s: html.escape(str(s or ''), quote=True)
pool = ThreadPoolExecutor(8)

# ================================================================ i18n
TEXT = {
    'home': ('Головна', 'Home', 'Главная'),
    'subs': ('Підписки', 'Subscriptions', 'Подписки'),
    'library': ('Бібліотека', 'Library', 'Библиотека'),
    'settings': ('Налаштування', 'Settings', 'Настройки'),
    'search': ('Пошук', 'Search', 'Поиск'),
    'cont': ('Продовжити перегляд', 'Continue watching', 'Продолжить просмотр'),
    'newsubs': ('Нове на підписках', 'New from subscriptions', 'Новое в подписках'),
    'rec': ('Рекомендовано', 'Recommended', 'Рекомендации'),
    'all': ('Усі', 'All', 'Все'),
    'more': ('Ще', 'More', 'Ещё'),
    'welcome': ('Почніть з пошуку або підпишіться на канали — тут з’являться нові відео й рекомендації.',
                'Start with a search or subscribe to channels — new videos and recommendations will appear here.',
                'Начните с поиска или подпишитесь на каналы — здесь появятся новые видео и рекомендации.'),
    'videos': ('Відео', 'Videos', 'Видео'), 'shorts': ('Shorts', 'Shorts', 'Shorts'),
    'streams': ('Трансляції', 'Live', 'Трансляции'), 'playlists': ('Плейлисти', 'Playlists', 'Плейлисты'),
    'channels': ('Канали', 'Channels', 'Каналы'), 'about': ('Про канал', 'About', 'О канале'),
    'subscribe': ('Підписатися', 'Subscribe', 'Подписаться'),
    'subscribed': ('Ви підписані', 'Subscribed', 'Вы подписаны'),
    'wl': ('Переглянути пізніше', 'Watch later', 'Смотреть позже'),
    'likes': ('Сподобалися', 'Liked', 'Понравившиеся'),
    'like': ('Подобається', 'Like', 'Нравится'),
    'history': ('Історія', 'History', 'История'),
    'saved': ('Збережені плейлисти', 'Saved playlists', 'Сохранённые плейлисты'),
    'myl': ('Мої плейлисти', 'My playlists', 'Мои плейлисты'),
    'newl': ('Новий плейлист', 'New playlist', 'Новый плейлист'),
    'myl1': ('Мій плейлист', 'My playlist', 'Мой плейлист'),
    'nvid': ('%d відео', '%d videos', '%d видео'), 'nvid1': ('%d відео', '%d video', '%d видео'),
    'addto': ('Додати до плейлиста…', 'Add to playlist…', 'Добавить в плейлист…'),
    'save': ('Зберегти', 'Save', 'Сохранить'), 'savedp': ('Збережено', 'Saved', 'Сохранено'),
    'playall': ('Відтворити все', 'Play all', 'Воспроизвести всё'),
    'clear': ('Очистити', 'Clear', 'Очистить'), 'remove': ('Прибрати', 'Remove', 'Убрать'),
    'delete': ('Видалити', 'Delete', 'Удалить'), 'rename': ('Перейменувати', 'Rename', 'Переименовать'),
    'comments': ('Коментарі', 'Comments', 'Комментарии'),
    'replies': ('відповідей', 'replies', 'ответов'),
    'showc': ('Показати коментарі', 'Show comments', 'Показать комментарии'),
    'related': ('Схожі відео', 'Related', 'Похожие'),
    'queue': ('Черга', 'Queue', 'Очередь'),
    'chapters': ('Розділи', 'Chapters', 'Главы'),
    'desc': ('Опис', 'Description', 'Описание'),
    'quality': ('Якість', 'Quality', 'Качество'), 'speed': ('Швидкість', 'Speed', 'Скорость'),
    'captions': ('Субтитри', 'Captions', 'Субтитры'), 'off': ('Вимк.', 'Off', 'Выкл.'),
    'autoplay': ('Автовідтворення', 'Autoplay', 'Автовоспроизведение'),
    'up_next': ('Далі', 'Up next', 'Далее'),
    'live': ('НАЖИВО', 'LIVE', 'В ЭФИРЕ'),
    'nores': ('Нічого не знайдено', 'Nothing found', 'Ничего не найдено'),
    'empty': ('Поки порожньо', 'Nothing here yet', 'Пока пусто'),
    'err': ('Не вдалося відтворити відео', 'Could not play the video', 'Не удалось воспроизвести видео'),
    'retry': ('Повторити', 'Retry', 'Повторить'),
    'prep': ('Готую відео…', 'Preparing video…', 'Готовлю видео…'),
    'lang': ('Мова', 'Language', 'Язык'), 'theme': ('Тема', 'Theme', 'Тема'),
    'dark': ('Темна', 'Dark', 'Тёмная'), 'light': ('Світла', 'Light', 'Светлая'),
    'region': ('Регіон', 'Region', 'Регион'),
    'feedshorts': ('Shorts у стрічці підписок', 'Shorts in the subscription feed', 'Shorts в ленте подписок'),
    'on': ('Увімк.', 'On', 'Вкл.'),
    'cache': ('Кеш відео на сервері', 'Video cache on the server', 'Кеш видео на сервере'),
    'import': ('Імпорт підписок', 'Import subscriptions', 'Импорт подписок'),
    'import_help': ('Файл subscriptions.csv з Google Takeout (YouTube → підписки), OPML або просто список посилань на канали — по одному в рядку.',
                    'subscriptions.csv from Google Takeout (YouTube → subscriptions), an OPML file, or just channel links, one per line.',
                    'Файл subscriptions.csv из Google Takeout (YouTube → подписки), OPML или просто список ссылок на каналы — по одному в строке.'),
    'imported': ('Імпортовано каналів', 'Channels imported', 'Импортировано каналов'),
    'export': ('Експорт підписок (CSV)', 'Export subscriptions (CSV)', 'Экспорт подписок (CSV)'),
    'filter': ('Фільтр', 'Filter', 'Фильтр'), 'type': ('Тип', 'Type', 'Тип'),
    'sort': ('Сортування', 'Sort', 'Сортировка'), 'relevance': ('За релевантністю', 'Relevance', 'По релевантности'),
    'date': ('За датою', 'Upload date', 'По дате'), 'views': ('За переглядами', 'View count', 'По просмотрам'),
    'ago': ('тому', 'ago', 'назад'),
    'views_n': ('переглядів', 'views', 'просмотров'),
    'did_you_mean': ('Можливо, ви мали на увазі', 'Did you mean', 'Возможно, вы имели в виду'),
    'open_yt': ('Відкрити на YouTube', 'Open on YouTube', 'Открыть на YouTube'),
    'name': ('Назва', 'Name', 'Название'),
    'chips': ('Музика|Новини|Ігри|Фільми|Наука|Подкасти|Спорт|Кулінарія|Подорожі|Технології',
              'Music|News|Gaming|Movies|Science|Podcasts|Sports|Cooking|Travel|Technology',
              'Музыка|Новости|Игры|Фильмы|Наука|Подкасты|Спорт|Кулинария|Путешествия|Технологии'),
    'account': ('Обліковий запис YouTube', 'YouTube account', 'Аккаунт YouTube'),
    'acc_help': ('Вхід через cookies: на комп’ютері увійдіть у YouTube у браузері, експортуйте cookies у файл cookies.txt '
                 '(розширення «Get cookies.txt LOCALLY» для Chrome/Firefox) і завантажте його сюди. Краще окремий обліковий запис: '
                 'Google іноді обмежує акаунти, що користуються такими програмами. Файл зберігається лише на вашому сервері.',
                 'Sign-in via cookies: sign in to YouTube in a desktop browser, export cookies to cookies.txt '
                 '(e.g. the “Get cookies.txt LOCALLY” extension for Chrome/Firefox) and upload it here. A separate account is safer: '
                 'Google sometimes restricts accounts used with such tools. The file stays on your server only.',
                 'Вход через cookies: на компьютере войдите в YouTube в браузере, выгрузите cookies в файл cookies.txt '
                 '(расширение «Get cookies.txt LOCALLY» для Chrome/Firefox) и загрузите его сюда. Лучше отдельный аккаунт: '
                 'Google иногда ограничивает аккаунты, которые пользуются такими программами. Файл хранится только на вашем сервере.'),
    'acc_in': ('Ви увійшли як', 'Signed in as', 'Вы вошли как'),
    'acc_none': ('Вхід не виконано', 'Not signed in', 'Вход не выполнен'),
    'acc_bad': ('Cookies не підходять', 'Cookies do not work', 'Cookies не подходят'),
    'acc_upload': ('Завантажити cookies', 'Upload cookies', 'Загрузить cookies'),
    'acc_replace': ('Замінити cookies', 'Replace cookies', 'Заменить cookies'),
    'acc_remove': ('Вийти (видалити cookies)', 'Sign out (delete cookies)', 'Выйти (удалить cookies)'),
    'acc_saved': ('Cookies збережено', 'Cookies saved', 'Cookies сохранены'),
    'acc_invalid': ('Це не схоже на cookies YouTube (потрібен формат Netscape cookies.txt або JSON з youtube.com)',
                    'This does not look like YouTube cookies (Netscape cookies.txt or JSON with youtube.com is needed)',
                    'Это не похоже на cookies YouTube (нужен формат Netscape cookies.txt или JSON с youtube.com)'),
    'ytpl': ('Плейлисти YouTube', 'YouTube playlists', 'Плейлисты YouTube'),
    'download': ('Завантажити MP4', 'Download MP4', 'Скачать MP4'),
    'offline': ('Зберегти на сервері', 'Save on the server', 'Сохранить на сервере'),
    'offline_on': ('Збережено на сервері', 'Saved on the server', 'Сохранено на сервере'),
    'offline_list': ('Збережені на сервері', 'Saved on the server', 'Сохранённые на сервере'),
    'offline_help': ('Збережені відео не видаляються під час очищення кешу й відтворюються, навіть якщо їх видалили з YouTube.',
                     'Saved videos are not removed by the cache cleanup and play even if they were deleted from YouTube.',
                     'Сохранённые видео не удаляются при очистке кеша и воспроизводятся, даже если их удалили с YouTube.'),
    'dl_prep': ('Готую файл', 'Preparing the file', 'Готовлю файл'),
    'dl_wait': ('Завантаження почнеться автоматично.', 'The download will start automatically.', 'Загрузка начнётся автоматически.'),
    'saved_mb': ('Збережені відео', 'Saved videos', 'Сохранённые видео'),
    'who': ('Хто дивиться?', 'Who is watching?', 'Кто смотрит?'),
    'profiles': ('Профілі', 'Profiles', 'Профили'),
    'add_profile': ('Додати профіль', 'Add profile', 'Добавить профиль'),
    'manage': ('Керувати', 'Manage', 'Управлять'),
    'done': ('Готово', 'Done', 'Готово'),
    'profile_help': ('Профілі без паролів: у кожного свої підписки, історія, списки, збережені відео й вхід у YouTube. '
                     'Вибраний профіль запам’ятовується на цьому пристрої.',
                     'Profiles without passwords: each has its own subscriptions, history, lists, saved videos and YouTube sign-in. '
                     'The chosen profile is remembered on this device.',
                     'Профили без паролей: у каждого свои подписки, история, списки, сохранённые видео и вход в YouTube. '
                     'Выбранный профиль запоминается на этом устройстве.'),
    'del_profile': ('Видалити профіль з усіма його даними', 'Delete the profile with all its data', 'Удалить профиль со всеми его данными'),
    'me': ('Я', 'Me', 'Я'),
    'act': ('Фонові завдання', 'Background tasks', 'Фоновые задачи'),
    'act_none': ('Зараз нічого не відбувається.', 'Nothing is running now.', 'Сейчас ничего не происходит.'),
    'act_prep': ('Підготовка…', 'Preparing…', 'Подготовка…'),
    'act_dl': ('Завантаження в кеш', 'Downloading to the cache', 'Загрузка в кеш'),
    'act_jump': ('з місця перемотки', 'from the seek position', 'с места перемотки'),
    'act_keep': ('для збереження на сервері', 'to save on the server', 'для сохранения на сервере'),
    'act_watch': ('зараз дивляться', 'being watched', 'сейчас смотрят'),
    'act_bg': ('у фоні', 'in the background', 'в фоне'),
    'act_mp4': ('Створення MP4 для скачування', 'Making the MP4 for download', 'Создание MP4 для скачивания'),
    'act_stop': ('Зупинити завантаження', 'Stop the download', 'Остановить загрузку'),
    'act_help': ('Завантаження йдуть на сервері й не залежать від сторінки. Якщо відео не дивляться, завантаження зупиняється через 10 хвилин, крім збереження на сервері.',
                 'Downloads run on the server and do not depend on the page. If nobody watches, a download stops after 10 minutes, except when saving on the server.',
                 'Загрузки идут на сервере и не зависят от страницы. Если видео не смотрят, загрузка останавливается через 10 минут, кроме сохранения на сервере.'),
    'b_cached': ('У кеші сервера: відкриється одразу', 'In the server cache: opens at once', 'В кеше сервера: откроется сразу'),
    'cache_list': ('Кеш на сервері', 'Cached on the server', 'Кеш на сервере'),
    'cache_help': ('Повністю завантажені відео, спільні для всіх профілів. Відкриваються одразу; старі видаляються автоматично.',
                   'Fully downloaded videos, shared by all profiles. They open at once; old ones are removed automatically.',
                   'Полностью загруженные видео, общие для всех профилей. Открываются сразу; старые удаляются автоматически.'),
    'offline_del': ('Видалити з сервера', 'Delete from the server', 'Удалить с сервера'),
    'allch': ('Усі канали', 'All channels', 'Все каналы'),
    'filter_ch': ('Знайти канал', 'Find a channel', 'Найти канал'),
    'in_playlist': ('Список відтворення', 'Playlist', 'Плейлист'),
    'loading': ('Завантаження…', 'Loading…', 'Загрузка…'),
    'dl_server': ('Відео ще завантажується на сервер', 'The video is still downloading to the server', 'Видео ещё загружается на сервер'),
    'dl_to': ('до', 'to', 'до'),
    'jump': ('Завантажую з місця перемотки…', 'Downloading from the seek position…', 'Загружаю с места перемотки…'),
    'local': ('На сервері (локально)', 'On the server (local)', 'На сервере (локально)'),
    'units': ('с|хв|год|дн|тиж|міс|р', 's|min|h|d|w|mo|y', 'с|мин|ч|дн|нед|мес|г'),
}
LANGS = ('uk', 'en', 'ru')


def T(s, k):
    return TEXT[k][LANGS.index(s.get('lg', 'uk')) if s.get('lg') in LANGS else 0]


# ================================================================ settings (cookie)
SPEC = {'lg': ('uk', LANGS), 'th': ('dark', ('dark', 'light')), 'q': ('720', ('360', '480', '720', '1080')),
        'ap': ('1', ('0', '1')), 'sp': ('1', ('0.75', '1', '1.25', '1.5', '1.75', '2')),
        'fs': ('1', ('0', '1')), 'gl': ('UA', None)}


def settings(h):
    c = {}
    for part in (h.headers.get('Cookie') or '').split(';'):
        k, _, v = part.strip().partition('=')
        if k == 'ts':
            for kv in urllib.parse.unquote(v).split('&'):
                a, _, b = kv.partition('=')
                c[a] = b
    s = {}
    for k, (d, allowed) in SPEC.items():
        v = c.get(k, '')
        if allowed is None:
            v = v.upper() if re.match(r'^[A-Za-z]{2}$', v) else d
        elif v not in allowed:
            v = d
        s[k] = v
    if 'lg' not in c:
        al = (h.headers.get('Accept-Language') or '').lower()
        for code in re.findall(r'[a-z]{2}', al):
            if code in LANGS:
                s['lg'] = code
                break
    return s


def cookie(s):
    v = urllib.parse.quote('&'.join('%s=%s' % (k, s[k]) for k in SPEC))
    return 'ts=%s; Path=/tube/; Max-Age=315360000' % v


def hlg(s):
    return s['lg'], s['gl']


# ================================================================ user data (server side, shared by devices)
COLORS = ('#e53935', '#8e24aa', '#3949ab', '#039be5', '#00897b', '#7cb342', '#fdd835', '#fb8c00', '#6d4c41', '#546e7a')


def new_user(name, color):
    return {'name': name, 'color': color, 'subs': {}, 'hist': {}, 'saved': {}, 'offline': {},
            'lists': {'wl': {'name': '', 'items': []}, 'likes': {'name': '', 'items': []}}}


class SaveError(OSError):
    """A profile could not be written to disk (it stays pending and is retried by flush())."""


def log_err(*a):
    print(*a, file=sys.stderr, flush=True)


def read_json(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def keep_aside(path, e):
    """A file that cannot be parsed: rename it to <path>.corrupt-<time> (kept for recovery) and say so loudly."""
    bad = '%s.corrupt-%d' % (path, time.time())
    try:
        os.replace(path, bad)
    except OSError as e2:
        bad = 'left in place (%s)' % e2
    log_err('!!! CORRUPT DATA FILE %s: %s -> %s' % (path, e, bad))


class Store:
    """Profiles on disk: tube-data/profiles.json (order) + tube-data/users/<id>.json (one file per profile).
    In memory: {'users': {id: {name, color, subs, hist, lists, saved, offline}}, 'order': [ids]}.
    A profile whose file cannot be read stays in profiles.json (self.lost), it is never dropped silently."""
    def __init__(self, data_dir):
        self.lock = threading.RLock()
        self.udir = os.path.join(data_dir, 'users')
        self.index = os.path.join(data_dir, 'profiles.json')
        self.dirty, self.lost, self.index_broken = set(), [], False
        os.makedirs(self.udir, exist_ok=True)
        old = os.path.join(data_dir, 'user.json')
        if os.path.exists(self.index):
            users = {}
            for uid in self._read_order():
                try:
                    users[uid] = read_json(os.path.join(self.udir, uid + '.json'))
                    if not isinstance(users[uid], dict):
                        del users[uid]
                        raise ValueError('not a profile object')
                except ValueError as e:
                    keep_aside(os.path.join(self.udir, uid + '.json'), e)
                    self.lost.append(uid)
                except OSError as e:
                    log_err('!!! profile', uid, 'unreadable (kept in the index):', e)
                    self.lost.append(uid)
            self.d = {'users': users, 'order': [u for u in users]}
            migrated = False
        else:
            try:
                d = read_json(old)
            except Exception:
                d = {}
            if 'users' not in d:            # single-user file of the first versions -> profile "u1"
                u = new_user('', COLORS[0])
                for k in ('subs', 'hist', 'lists', 'saved', 'offline'):
                    if k in d:
                        u[k] = d[k]
                d = {'users': {'u1': u}, 'order': ['u1']}
            self.d = d
            migrated = True
        if not self.d['users']:
            self.d = {'users': {'u1': new_user('', COLORS[0])}, 'order': ['u1']}
        for uid, u in self.d['users'].items():
            for k in ('subs', 'hist', 'saved', 'offline', 'lists'):
                u.setdefault(k, {})
            u['lists'].setdefault('wl', {'name': '', 'items': []})
            u['lists'].setdefault('likes', {'name': '', 'items': []})
        self.d.setdefault('order', list(self.d['users']))
        self.d['order'] = [x for x in self.d['order'] if x in self.d['users']] + \
            [x for x in self.d['users'] if x not in self.d['order']]
        if migrated:
            self.save_all()
            if os.path.exists(old):
                os.replace(old, old + '.migrated')     # kept as a backup of the old single-file format
        elif self.index_broken:
            self.save_index()

    def _read_order(self):
        """Profile ids from profiles.json; if it is corrupt, from users/*.json (u1 first, then by creation)."""
        try:
            order = read_json(self.index).get('order', [])
            if isinstance(order, list) and all(isinstance(u, str) for u in order):
                return order
            e = ValueError('no list of profile ids')
        except (ValueError, AttributeError) as e_:
            e = e_
        keep_aside(self.index, e)
        self.index_broken = True
        ids = [n[:-5] for n in os.listdir(self.udir) if n.endswith('.json')]
        return sorted(ids, key=lambda u: (len(u), u))

    @staticmethod
    def _write(path, obj):
        tmp = path + '.tmp'
        try:
            with open(tmp, 'w') as f:
                json.dump(obj, f, ensure_ascii=False)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def save_index(self):
        with self.lock:
            order = self.d['order'] + [u for u in self.lost if u not in self.d['users']]
            try:
                self._write(self.index, {'order': order})
            except Exception as e:
                log_err('profiles.json not written:', traceback.format_exc())
                raise SaveError(str(e)) from e

    def save(self, uid=None):
        """Write one profile (default: the profile of the current request) right away. On failure it stays
        pending (flush() retries) and SaveError is raised."""
        with self.lock:
            uid = uid or getattr(REQ, 'uid', None)
            if uid is None:
                return self.save_all()
            if uid in self.d['users']:
                try:
                    self._write(os.path.join(self.udir, uid + '.json'), self.d['users'][uid])
                except Exception as e:
                    self.dirty.add(uid)
                    log_err('profile', uid, 'not written:', traceback.format_exc())
                    raise SaveError(str(e)) from e
            self.dirty.discard(uid)

    def save_all(self):
        with self.lock:
            for uid in list(self.d['users']):
                self.save(uid)
            self.save_index()

    def mark(self, uid=None):
        """Changed, but can wait: written by flush() within a minute (playback positions)."""
        with self.lock:
            self.dirty.add(uid or REQ.uid)

    def flush(self):
        with self.lock:
            for uid in list(self.dirty):
                try:
                    self.save(uid)
                except SaveError:
                    pass                # logged by save(); stays dirty, retried next time

    def remove(self, uid):
        with self.lock:
            try:
                os.unlink(os.path.join(self.udir, uid + '.json'))
            except OSError:
                pass
            self.dirty.discard(uid)


REQ = threading.local()
db = Store(DATA)
os.makedirs(yt.COOKIES_DIR, exist_ok=True)
if os.path.exists(os.path.join(DATA, 'cookies.txt')) and not os.path.exists(yt.cookies_path(db.d['order'][0])):
    os.replace(os.path.join(DATA, 'cookies.txt'), yt.cookies_path(db.d['order'][0]))   # older single-user location

def pick_user(h):
    """Profile of this request: cookie 'tu', else the only profile; None when several exist and none is chosen."""
    c = ''
    for part in (h.headers.get('Cookie') or '').split(';'):
        k, _, v = part.strip().partition('=')
        if k == 'tu':
            c = v
    if c in db.d['users']:
        return c, True
    return db.d['order'][0], len(db.d['users']) == 1


def uname(s, uid):
    return db.d['users'][uid].get('name') or T(s, 'me')


def U():
    """Data of the profile of the current request."""
    return db.d['users'][REQ.uid]


def bind(f):
    """Run f in a pool thread with the current request's profile and YouTube context."""
    uid, ctx = getattr(REQ, 'uid', None), yt.get_ctx()

    def run(*a):
        REQ.uid = uid
        yt.set_ctx(*ctx)
        return f(*a)
    return run


def vmeta(v):
    return {k: v.get(k, '') for k in ('id', 'title', 'ch', 'cid', 'dur') if v.get(k)}


def hist_add(meta, pos=None, dur=None, flush=True):
    with db.lock:
        h = U()['hist']
        e = h.get(meta['id'], {})
        e.update({k: v for k, v in vmeta(meta).items() if v})
        if pos is not None:
            e['pos'] = pos
        if dur:
            e['len'] = dur
        if e.get('len') and not e.get('dur'):
            e['dur'] = fmt_dur(e['len'])
        e['ts'] = time.time()
        h[meta['id']] = e
        if len(h) > 3000:
            for k in sorted(h, key=lambda x: h[x].get('ts', 0))[:500]:
                del h[k]
        if flush:
            db.save()
        else:
            db.mark()


def progress(vid):
    e = U()['hist'].get(vid)
    if e and e.get('len'):
        return min(100, int(100 * e.get('pos', 0) / max(1, e['len'])))
    return 0


# ================================================================ formatting
def fmt_dur(sec):
    sec = int(sec or 0)
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return '%d:%02d:%02d' % (h, m, s) if h else '%d:%02d' % (m, s)


def ago(s, ts):
    u = T(s, 'units').split('|')
    d = max(0, time.time() - ts)
    for lim, div, i in ((60, 1, 0), (3600, 60, 1), (86400, 3600, 2), (604800, 86400, 3), (2629800, 604800, 4),
                        (31557600, 2629800, 5), (1e12, 31557600, 6)):
        if d < lim:
            n = int(d // div)
            return '%d %s %s' % (n, u[i], T(s, 'ago')) if s['lg'] != 'en' else '%d %s ago' % (n, u[i])
    return ''


def short_num(n):
    for lim, suf in ((1e9, 'B'), (1e6, 'M'), (1e3, 'K')):
        if n >= lim:
            v = n / lim
            return ('%.1f' % v).rstrip('0').rstrip('.') + suf
    return str(n)


def img(u):
    if not u:
        return ''
    if u.startswith('//'):
        u = 'https:' + u
    return P + 'img?u=' + urllib.parse.quote(u, safe='')


# ================================================================ HTML: templates and static files
HERE = os.path.dirname(os.path.abspath(__file__))
SHARED = os.environ.get('SHARED', '/shared')     # shared/ (the same for Movies, Music and Tube): base.css, shared/ui.html

ICON = {'home': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 11l9-8 9 8"/><path d="M5 10v10h5v-6h4v6h5V10"/></svg>', 'subs': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="13" rx="2"/><path d="M10 9l5 2.5-5 2.5z" fill="currentColor"/><path d="M7 21h10"/></svg>', 'library': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6h11M4 11h11M4 16h7"/><path d="M16 14l5 3-5 3z" fill="currentColor"/></svg>', 'settings': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
        # the background tasks button; the marks on a card: saved on the server, in the server's cache
        'act': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 3a9 9 0 1 0 9 9" /><path d="M12 8v5l3 2"/></svg>',
        'saved': '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11M7 10l5 5 5-5M5 20h14"/></svg>',
        'cached': '<svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M13 2L4 14h7l-1 8 9-12h-7z"/></svg>'}

STATIC = {}       # styles and scripts: name -> (bytes, gzipped bytes, short hash); served as static/<name>?v=<hash>
for _d in (os.path.join(SHARED, 'static'), os.path.join(HERE, 'static')):
    for _n in sorted(os.listdir(_d)):
        _b = open(os.path.join(_d, _n), 'rb').read()
        STATIC[_n] = (_b, gzip.compress(_b, 9), hashlib.sha1(_b).hexdigest()[:10])
CTYPE = {'.css': 'text/css; charset=utf-8', '.js': 'application/javascript; charset=utf-8'}


def static_url(name):
    return '%sstatic/%s?v=%s' % (P, name, STATIC[name][2])


env = jinja2.Environment(loader=jinja2.FileSystemLoader([os.path.join(HERE, 'templates'), os.path.join(SHARED, 'templates')]),
                         autoescape=True, trim_blocks=True, lstrip_blocks=True)
env.globals.update(P=P, static=static_url, icon=ICON, t=lambda k: T(REQ.s, k))


def render(name, /, **kw):
    return env.get_template(name).render(**kw)


def macros(name):
    """A template's macros as a module: macros('parts/cards.html').grid(cards) -> Markup."""
    return env.get_template(name).module


def av(uid, size=30):
    """A profile's avatar, for ui.avatar() (shared/ui.html)."""
    u = db.d['users'][uid]
    return {'size': size, 'fs': int(size * .5), 'color': u.get('color', COLORS[0]), 'ini': uname(REQ.s, uid)[:1].upper()}


def cards(its, row=False, cur=None):
    """Videos, channels and playlists as the card macro (parts/cards.html) wants them: links, watched %, marks."""
    cset, sset = stream.local_sets()
    out = []
    for v in its:
        c = dict(v)
        if v['type'] == 'channel':
            c['img'] = img(v.get('thumb'))
        elif v['type'] == 'playlist':
            c['href'] = v.get('href') or '%splaylist?list=%s' % (P, v['id'])
            m = re.search(r'(\d[\d\s\u00a0.,]*)\s*(?:відео|видео|videos?)', v.get('count') or '')
            if m:      # the playlist page's meta line ("Playlist · 89 videos · 1,329,255 views") -> 89
                c['count'] = m.group(1).strip()
            c['th'] = img(v.get('thumb')) or (P + 'vi/%s/mq' % v['first'] if v.get('first') else '')
        else:
            c['href'] = '%swatch?v=%s' % (P, v['id']) + ('&list=' + v['list'] if v.get('list') else '')
            c.update(row=row, cur=v['id'] == cur, pr=progress(v['id']), saved=v['id'] in sset, cached=v['id'] in cset,
                     meta=' · '.join(x for x in (v.get('views'), v.get('when')) if x))
        out.append(c)
    return out


def frag(its=None, more=None, row=False, html=None):
    """A part of a page sent alone: the next cards with the next "More", or ready HTML (Markup from a macro)."""
    if html is None:
        html = macros('parts/cards.html').frag(cards(its, row), more)
    return R(200, str(html).encode())


def page(s, title, tpl, active='', data=None, **kw):
    """A whole page: templates/<tpl> (extends base.html) with the header's values and the page data (window.D)."""
    d = {'P': P}
    if data:
        d.update(data)
    # the settings link remembers where it was opened from (its close button returns there)
    cur = getattr(REQ, 'path', P)
    back = (data or {}).get('back') if active == 'settings' else cur
    if not back or not back.startswith(P) or back.startswith(P + 'settings'):
        back = P
    href = {k: P + ('' if k == 'home' else k) for k in ('home', 'subs', 'library')}
    href['settings'] = P + 'settings?back=' + urllib.parse.quote(back, safe='')
    nav = [{'href': href[k], 'on': k == active, 'icon': ICON[k], 'label': T(s, k)} for k in ('home', 'subs', 'library', 'settings')]
    return render(tpl, s=s, lg=s['lg'], title=title, light=s['th'] == 'light', back=active != 'home',
                  sq=(data or {}).get('sq', ''), nav=nav, nact=len(stream.activity()), me=av(REQ.uid, 30),
                  who_title=uname(s, REQ.uid), data_json=json.dumps(d, ensure_ascii=False).replace('</', '<\\/'), **kw)


def links(t):
    """Text with its http(s) links, for the linkify macro (parts/common.html): [{'t': text} or {'u': url}]."""
    out, pos = [], 0
    for m in re.finditer(r'https?://[^\s<>"]+', t or ''):
        out += [{'t': t[pos:m.start()]}, {'u': m.group(0)}]
        pos = m.end()
    return out + [{'t': (t or '')[pos:]}]


# ================================================================ pages
def recommended(s, limit=36):
    hist = sorted(U()['hist'].values(), key=lambda e: -e.get('ts', 0))[:6]
    seeds = [e['id'] for e in hist]
    watched = set(U()['hist'])
    res = list(pool.map(bind(lambda vid: _safe(lambda: yt.video_page(vid, esc, None, *hlg(s))['related'], [])), seeds))
    out, seen = [], set()
    i = 0
    while len(out) < limit and any(i < len(r) for r in res):
        for r in res:
            if i < len(r):
                v = r[i]
                if v['type'] == 'video' and v['id'] not in seen and v['id'] not in watched:
                    seen.add(v['id'])
                    out.append(v)
        i += 1
    return out[:limit]


def _safe(f, default):
    try:
        return f()
    except Exception as e:
        print('error:', e, file=sys.stderr)
        return default


def sub_feed(s, limit=60, offset=0):
    cids = list(U()['subs'])
    lists = list(pool.map(yt.rss, cids))
    allv = [v for l in lists for v in l]
    if s['fs'] != '1':
        allv = [v for v in allv if not v.get('short')]
    allv.sort(key=lambda v: -v.get('ts', 0))
    out = []
    for v in allv[offset:offset + limit]:
        v = dict(v)
        v['when'] = ago(s, v['ts']) if v.get('ts') else ''
        v['views'] = '%s %s' % (short_num(v['nviews']), T(s, 'views_n')) if v.get('nviews') else ''
        out.append(v)
    return out, len(allv) > offset + limit


_subcs = {}     # uid -> {'t', 'list', 'ids'}


class _SubC(object):
    def __getitem__(self, k):
        return _subcs.setdefault(REQ.uid, {'t': 0, 'list': [], 'ids': set()})[k]

    def __setitem__(self, k, v):
        _subcs.setdefault(REQ.uid, {'t': 0, 'list': [], 'ids': set()})[k] = v

    def update(self, **kw):
        _subcs.setdefault(REQ.uid, {'t': 0, 'list': [], 'ids': set()}).update(kw)


_subc = _SubC()


def yt_subs(s, force=False):
    """Channels the YouTube account is subscribed to (cached 10 min)."""
    if force or time.time() - _subc['t'] > 600:
        lst = _safe(lambda: yt.subscribed_channels(*hlg(s)), None)
        if lst is not None:
            _subc.update(t=time.time(), list=lst, ids={x['id'] for x in lst})
    return _subc['list']


_accc = {}      # uid -> {'t', 'ok', 'mt'}


def acc():
    """Signed in with working cookies? (checked against YouTube, cached for 10 minutes per profile)"""
    uid = REQ.uid
    c = _accc.setdefault(uid, {'t': 0, 'ok': False, 'mt': None})
    if not yt.logged_in():
        c['ok'] = False
        yt.set_ctx(uid, False)
        return False
    mt = os.path.getmtime(yt.cookies_path())
    if mt != c['mt'] or time.time() - c['t'] > 600:
        a = _safe(lambda: yt.account(), None)
        c.update(t=time.time(), mt=mt, ok=bool(a and not a.get('error')))
    yt.set_ctx(uid, c['ok'])
    return c['ok']


YT_FEEDS = {'FEwhat_to_watch': 'rec', 'FEsubscriptions': 'newsubs', 'FEhistory': 'history', 'VLWL': 'wl', 'VLLL': 'likes',
            'FEplaylist_aggregation': 'ytpl', 'FElibrary': 'library'}


def p_ytfeed(h, s, qs, bid):
    if bid not in YT_FEEDS:
        return notfound()
    its, cont = yt.feed(bid, qs.get('c'), *hlg(s))
    if bid in ('VLWL', 'VLLL'):
        for v in its:
            v['list'] = bid[2:]
    more = '%syt/%s?c=%s' % (P, bid, urllib.parse.quote(cont)) if cont else None
    if qs.get('frag') or qs.get('c'):
        return frag(its, more)
    playall = {'v': its[0]['id'], 'list': bid[2:]} if bid in ('VLWL', 'VLLL') and its else None
    return page(s, T(s, YT_FEEDS[bid]), 'home/feed.html',
                'subs' if bid == 'FEsubscriptions' else ('home' if bid == 'FEwhat_to_watch' else 'library'),
                heading=T(s, YT_FEEDS[bid]), playall=playall, items=cards(its), next=more)


def yt_section(s, bid, title_key, limit=12, row=False):
    """A YouTube feed's first cards for the cd.section macro, or None when it is empty."""
    its, cont = _safe(lambda: yt.feed(bid, None, *hlg(s)), ([], None))
    if bid in ('VLWL', 'VLLL'):
        for v in its:
            v['list'] = bid[2:]
    if not its:
        return None
    return {'title': T(s, title_key), 'href': '%syt/%s' % (P, bid), 'items': cards(its[:limit]), 'row': row}


def p_home(h, s, qs):
    hist = sorted(U()['hist'].values(), key=lambda e: -e.get('ts', 0))
    cont = [dict(e, type='video') for e in hist if e.get('len') and 20 < e.get('pos', 0) < e['len'] - 30][:12]
    ytrec, ytmore, sec, feed = [], None, None, None
    chans = my_channels(s)
    if acc():
        ytrec, rc = _safe(lambda: yt.feed('FEwhat_to_watch', None, *hlg(s)), ([], None))
        ytrec = [x for x in ytrec if x['type'] != 'channel']
        sec = yt_section(s, 'FEsubscriptions', 'newsubs', 12)
        if ytrec:
            ytmore = '%syt/FEwhat_to_watch?c=%s' % (P, urllib.parse.quote(rc)) if rc else None
    elif U()['subs']:
        feed, _ = sub_feed(s, 12)
    rec = recommended(s) if hist and not ytrec else []
    chips = [{'q': urllib.parse.quote(c), 'label': c} for c in T(s, 'chips').split('|')]
    return page(s, 'Tube', 'home/index.html', 'home', chips=chips, cont=cards(cont), chans=strip(chans, 30), sec=sec,
                ytrec=cards(ytrec), ytrec_more=ytmore, feed=None if feed is None else cards(feed), rec=cards(rec),
                welcome=not (cont or chans or sec or ytrec or feed is not None or rec))


def p_search(h, s, qs):
    q = qs.get('q', '').strip()
    if not q:
        return redirect(P)
    m = re.search(r'(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/|embed/|v/)|youtu\.be/)([\w-]{11})', q)
    if m:
        return redirect(P + 'watch?v=' + m.group(1))
    # a bare code: video (11 characters, checked: it can be an ordinary word), channel or playlist
    m = re.match(r'^(?:v=)?([\w-]{11})$', q)
    if m and yt.video_exists(m.group(1), *hlg(s)):
        return redirect(P + 'watch?v=' + m.group(1))
    if re.match(r'^UC[\w-]{22}$', q):
        return redirect(P + 'channel/' + q)
    if re.match(r'^(?:PL|OLAK5uy_|UU|FL|LL|RD)[\w-]{10,}$', q):
        return redirect(P + 'playlist?list=' + q)
    m = re.search(r'youtube\.com/(?:playlist\?list=|watch\?.*list=)([\w-]+)', q)
    if m:
        return redirect(P + 'playlist?list=' + m.group(1))
    m = re.search(r'youtube\.com/(channel/UC[\w-]{22}|@[\w.-]+|c/[\w.-]+|user/[\w.-]+)', q) or re.match(r'^(@[\w.-]+)$', q)
    if m:
        r = yt.resolve('https://www.youtube.com/' + m.group(1), *hlg(s))
        if r and r[0] == 'channel':
            return redirect(P + 'channel/' + r[1])
    typ, sort, c = qs.get('type', ''), qs.get('sort', ''), qs.get('c')
    its, cont, sugg = yt.search(q, typ, sort, c, *hlg(s))
    base = '%ssearch?%s' % (P, urllib.parse.urlencode({'q': q, 'type': typ, 'sort': sort}))
    more = base + '&c=' + urllib.parse.quote(cont) if cont else None
    if qs.get('frag'):
        return frag(its, more)
    types = [{'on': typ == t, 'key': k, 'qs': urllib.parse.urlencode({'q': q, 'type': t, 'sort': sort})}
             for t, k in (('', 'all'), ('video', 'videos'), ('channel', 'channels'), ('playlist', 'playlists'))]
    sorts = [{'on': sort == t, 'key': k, 'qs': urllib.parse.urlencode({'q': q, 'type': typ, 'sort': t})}
             for t, k in (('', 'relevance'), ('date', 'date'), ('views', 'views'))]
    return page(s, q + ' — Tube', 'search/index.html', '', data={'sq': q}, types=types, sorts=sorts, sugg=sugg,
                sugg_q=urllib.parse.quote(sugg or ''), items=cards(its), next=more)


def sub_state(s, cid, title, thumb, state=None):
    """The subscribe button's state for the cd.sub_btn macro: {on, p (its data for api/sub)}."""
    if state is not None:
        on = bool(state)
    elif acc():
        yt_subs(s)
        on = cid in _subc['ids']
    else:
        on = cid in U()['subs']
    return {'on': on, 'p': json.dumps({'cid': cid, 'title': title, 'thumb': thumb})}


def p_channel(h, s, qs, cid):
    if not re.match(r'^UC[\w-]{22}$', cid):
        r = yt.resolve('https://www.youtube.com/' + cid, *hlg(s))
        if r and r[0] == 'channel':
            return redirect(P + 'channel/' + r[1])
        return notfound()
    tab = qs.get('tab', 'videos')
    if tab not in yt.CHANNEL_TABS and tab != 'about':
        tab = 'videos'
    c = qs.get('c')
    base = '%schannel/%s?tab=%s' % (P, cid, tab)
    if c:
        _, its, cont = yt.channel(cid, tab, c, *hlg(s))
        for v in its:
            v.setdefault('cid', cid)
        more = base + '&c=' + urllib.parse.quote(cont) if cont else None
        return frag(its, more)
    head, its, cont = yt.channel(cid, 'videos' if tab == 'about' else tab, None, *hlg(s))
    for v in its:
        if v['type'] == 'video':
            v['ch'] = v.get('ch') or ''
        if v['type'] == 'playlist' and tab == 'playlists':
            v['ch'] = ''
    with db.lock:
        sub = U()['subs'].get(cid)
        if sub is not None and head.get('thumb') and not sub.get('thumb'):
            sub['thumb'] = head['thumb']
            db.mark()           # written within a minute; a disk problem does not break the page
    more = base + '&c=' + urllib.parse.quote(cont) if cont else None
    return page(s, head['title'] + ' — Tube', 'channels/channel.html', '', head=head, cid=cid, tab=tab,
                tabs=('videos', 'shorts', 'streams', 'playlists', 'about'),
                banner=img(head['banner']) if head.get('banner') else '', thumb=img(head['thumb']),
                meta=' · '.join(x for x in (head.get('handle'), head.get('subs'), head.get('videos')) if x),
                sub=sub_state(s, cid, head['title'], head.get('thumb', '')), desc=links(head.get('desc', '')),
                items=cards(its), next=more)


def p_playlist(h, s, qs):
    pid = qs.get('list', '')
    if not re.match(r'^[\w-]+$', pid):
        return notfound()
    c = qs.get('c')
    base = '%splaylist?list=%s' % (P, pid)
    if c:
        _, its, cont = yt.playlist(pid, c, *hlg(s))
        for v in its:
            v['list'] = pid
        more = base + '&c=' + urllib.parse.quote(cont) if cont else None
        return frag(its, more)
    head, its, cont = yt.playlist(pid, None, *hlg(s))
    for v in its:
        v['list'] = pid
    more = base + '&c=' + urllib.parse.quote(cont) if cont else None
    first = its[0]['id'] if its else ''
    meta = ' · '.join(head.get('meta') or [])
    return page(s, head['title'] + ' — Tube', 'playlist/index.html', '', head=head, pid=pid, meta=meta, first=first,
                desc=links(head['desc']) if head.get('desc') else None, saved=pid in U()['saved'],
                save_p=json.dumps({'id': pid, 'title': head['title'], 'first': first, 'count': meta}),
                items=cards(its), next=more)


def p_watch(h, s, qs):
    vid = qs.get('v', '')
    if not re.match(r'^[\w-]{11}$', vid):
        return notfound()
    lst = qs.get('list', '')
    local = lst.startswith('local:')
    off = U()['offline'].get(vid)
    try:
        v = yt.video_page(vid, esc, lst if lst and not local else None, *hlg(s))
        if not v['title'] and off:
            raise RuntimeError('unavailable')
    except Exception:
        if not off:
            raise
        # saved on the server: play it even when YouTube is unreachable or the video was deleted
        v = {'id': vid, 'title': off.get('title', ''), 'ch': off.get('ch', ''), 'cid': off.get('cid', ''), 'views': '',
             'date': '', 'ago': '', 'likes': '', 'chthumb': '', 'subs': '', 'desc': '', 'live': False, 'chapters': [],
             'ccount': '', 'ctoken': None, 'related': [], 'rcont': None, 'queue': []}
    q = int(s['q'])
    saved = stream.saved_dir(vid)
    if not v['live'] and not saved:
        pool.submit(_safe, lambda: stream.start(vid, q), None)   # start downloading right away
    e = U()['hist'].get(vid, {})
    pos = int(qs.get('t', '0') or 0) if re.match(r'^\d+$', qs.get('t', '') or '') else e.get('pos', 0)
    if e.get('len') and pos > e['len'] - 15:
        pos = 0
    try:
        hist_add({'id': vid, 'title': v['title'], 'ch': v['ch'], 'cid': v['cid']})
    except SaveError:
        pass                # logged; the history entry stays pending and the video still plays
    # queue: YouTube playlist or a local list
    queue, qtitle = [], ''
    if local:
        key = lst[6:]
        L = U()['lists'].get(key)
        if L:
            queue = [dict(x, type='video', list=lst) for x in L['items']]
            qtitle = L['name'] or T(s, key if key in ('wl', 'likes') else 'myl')
    elif v['queue']:
        queue = [dict(x, list=lst) for x in v['queue']]
        qtitle = v.get('qtitle', '')
    nxt = None
    if queue:
        ids = [x['id'] for x in queue]
        if vid in ids and ids.index(vid) + 1 < len(ids):
            nxt = '%swatch?v=%s&list=%s' % (P, ids[ids.index(vid) + 1], urllib.parse.quote(lst))
    if not nxt:
        cand = [x for x in v['related'] if x['type'] == 'video' and not x.get('live')]
        unseen = [x for x in cand if x['id'] not in U()['hist']]
        pick = (unseen or cand or [None])[0]
        if pick:
            nxt = '%swatch?v=%s' % (P, pick['id'])
    src = (P + 'live/%s.m3u8' % vid) if v['live'] else (P + 'saved/%s/index.m3u8' % vid if saved else P + 'hls/%s/%d/index.m3u8' % (vid, q))
    poster = P + 'vi/%s/hq' % vid
    ua = h.headers.get('User-Agent', '')
    jb = stream.jobs.get((vid, q))
    src_now = bool(saved) or v['live'] or bool(re.search(r'iP(ad|hone|od)', ua)) or bool(stream.cached(vid, q)) or \
        bool(jb and (jb.planned or jb.state == 'done') and jb.state != 'error')
    # the info block: likes / watch later toggles, own lists, quality / speed / captions
    meta = vmeta({'id': vid, 'title': v['title'], 'ch': v['ch'], 'cid': v['cid']})

    def tgl(key):
        on = any(x['id'] == vid for x in U()['lists'][key]['items'])
        if key == 'likes' and acc() and v.get('liked') is not None:
            on = v['liked']
        return {'on': on, 'p': json.dumps(dict(meta, key=key))}
    try:
        info = yt._info_cache.get(vid)
    except Exception:
        info = None
    ctl = {'qs': SPEC['q'][1], 'q': q, 'sps': SPEC['sp'][1], 'sp': s['sp'], 'ap': s['ap'] == '1',
           'subs': yt.subtitle_tracks(info, s['lg']) if info else []}
    dl = None
    if not v.get('live'):
        dl = {'v': vid, 'q': q, 'on': bool(saved) or vid in U()['offline'],
              'p': urllib.parse.urlencode({'v': vid, 'title': v['title'], 'ch': v['ch'], 'cid': v['cid']}),
              'confirm': json.dumps(T(s, 'offline_del') + '?')}
    comments = '%scomments?c=%s' % (P, urllib.parse.quote(v['ctoken'])) if v['ctoken'] else None
    inpl = not queue and v.get('cid') and not v.get('live')
    if inpl:
        plpool.submit(bind(lambda: _safe(lambda: channel_playlists_index(v['cid'], *hlg(s)), None)))
    data = {'id': vid, 'title': v['title'], 'ch': v['ch'], 'cid': v['cid'], 'pos': pos, 'len': e.get('len', 0),
            'q': q, 'sp': s['sp'], 'ap': s['ap'], 'next': nxt, 'live': v['live'], 'src': src, 'poster': poster,
            't': {'err': T(s, 'err'), 'retry': T(s, 'retry'), 'prep': T(s, 'prep'), 'loading': T(s, 'loading'), 'dlsrv': T(s, 'dl_server'), 'dlto': T(s, 'dl_to'), 'jump': T(s, 'jump'), 'cc': T(s, 'captions') + ': ' + T(s, 'off')}}
    # page-specific scripts (static/player.js, inpl.js, ytpl.js) come after app.js (they use T$ and D)
    return page(s, v['title'] + ' — Tube', 'watch/index.html', '', data=data, v=v, poster=poster, src=src, src_now=src_now,
                stats=' · '.join(x for x in (v['views'], v['date'] or v['ago']) if x), ctl=ctl, chthumb=img(v['chthumb']),
                sub=sub_state(s, v['cid'], v['ch'], v['chthumb'], v.get('subscribed') if acc() else None),
                likes=tgl('likes'), wl=tgl('wl'), dl=dl, comments=comments,
                mylists=[(k, L['name']) for k, L in U()['lists'].items() if k not in ('wl', 'likes')],
                queue=cards(queue, row=True, cur=vid), qtitle=qtitle, inpl=inpl, related=cards(v['related'], row=True),
                related_next='%srelated?c=%s' % (P, urllib.parse.quote(v['rcont'])) if v.get('rcont') else None,
                pd_json=json.dumps(data, ensure_ascii=False).replace('</', '<\\/'), signed_in=acc())


def safe_filename(t):
    t = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', t or 'video').strip()[:120] or 'video'
    return t + '.mp4'


def p_download(h, s, qs, vid, q):
    """MP4 for saving on the device: remuxed from the finished HLS segments; waits (auto-refresh) while downloading."""
    if q not in (360, 480, 720, 1080):
        return notfound()
    d = stream.saved_dir(vid) or stream.cached(vid, q)
    if not d:
        j = stream.start(vid, q)
        if isinstance(j, str):
            d = j
        else:
            j.used, j.touched = True, time.time()          # keep the job alive while the page polls
            if j.state == 'error':
                return R(502, str(macros('parts/common.html').error(T(s, 'err'), j.err)).encode())
            pct = int(100 * j.segments() / j.planned) if j.planned else 0
            return page(s, T(s, 'dl_prep'), 'watch/download.html', '', vid=vid, pct=('%d%%' % pct) if pct else '',
                        vtitle=U()['hist'].get(vid, {}).get('title', ''))
    f = stream.mp4_file(d)
    title = (U()['offline'].get(vid) or U()['hist'].get(vid) or {}).get('title') or vid
    fn = safe_filename(title)
    h.send_file(f, 'video/mp4', {'Content-Disposition': "attachment; filename=\"%s.mp4\"; filename*=UTF-8''%s" % (
        vid, urllib.parse.quote(fn))})
    return None


def p_who(h, s, qs):
    manage = qs.get('m') == '1'
    users = [{'id': uid, 'on': uid == REQ.uid and getattr(REQ, 'chosen', False), 'name': uname(s, uid),
              'raw_name': db.d['users'][uid].get('name', ''), 'color': db.d['users'][uid].get('color'),
              'av': av(uid, 36 if manage else 96)} for uid in db.d['order']]
    return page(s, T(s, 'profiles' if manage else 'who'), 'profiles/who.html', '', manage=manage, users=users,
                colors=COLORS, plus={'size': 96, 'fs': 48, 'color': '#333', 'ini': '+'})


plpool = ThreadPoolExecutor(6)
_plidx = {}            # cid -> {'t', 'vids': {vid: [pid…]}}
_plc = {}              # pid -> (time, {'title', 'items'})
_pllocks = {}
PL_TTL = 6 * 3600


def get_pl(pid, hl, gl, pages=3):
    """Playlist title and videos (up to `pages` × 100), cached for 6 hours."""
    c = _plc.get(pid)
    if c and time.time() - c[0] < PL_TTL:
        return c[1]
    head, its, cont = yt.playlist(pid, None, hl, gl)
    vids = [x for x in its if x['type'] == 'video']
    n = 1
    while cont and n < pages:
        _, more, cont = yt.playlist(pid, cont, hl, gl)
        vids += [x for x in more if x['type'] == 'video']
        n += 1
    pl = {'title': head.get('title', ''), 'items': vids, 'meta': head.get('meta') or []}
    _plc[pid] = (time.time(), pl)
    if len(_plc) > 3000:
        for k in sorted(_plc, key=lambda k: _plc[k][0])[:500]:
            del _plc[k]
    return pl


def channel_playlists_index(cid, hl, gl, max_pl=100):
    c = _plidx.get(cid)
    if c and time.time() - c['t'] < PL_TTL:
        return c
    with db.lock:
        lk = _pllocks.setdefault(cid, threading.Lock())
    with lk:
        c = _plidx.get(cid)
        if c and time.time() - c['t'] < PL_TTL:
            return c
        _, pls, cont = yt.channel(cid, 'playlists', None, hl, gl)
        while cont and len(pls) < max_pl:              # the Playlists tab comes in pages of ~30
            _, more, cont = yt.channel(cid, 'playlists', cont, hl, gl)
            if not more:
                break
            pls += more
        ids = []
        for x in pls:
            if x['type'] == 'playlist' and x['id'].startswith(('PL', 'OL')) and x['id'] not in ids:
                ids.append(x['id'])
        ids = ids[:max_pl]

        def load(pid):
            try:
                return pid, get_pl(pid, hl, gl, pages=1)
            except Exception:
                return pid, None
        vids = {}
        for pid, pl in plpool.map(load, ids):
            if pl:
                for x in pl['items']:
                    vids.setdefault(x['id'], []).append(pid)
        c = {'t': time.time(), 'vids': vids}
        _plidx[cid] = c
        if len(_plidx) > 200:
            del _plidx[min(_plidx, key=lambda k: _plidx[k]['t'])]
        return c


def inpl_html(s, vid, cid):
    hl, gl = hlg(s)
    # 1) playlists saved by this profile, 2) the author's playlists
    cand = []
    for pid in list(U()['saved']):
        try:
            if any(x['id'] == vid for x in get_pl(pid, hl, gl)['items']):
                cand.append(pid)
        except Exception:
            pass
    if not cand:
        cand = channel_playlists_index(cid, hl, gl)['vids'].get(vid, [])
    if not cand:
        return ''
    # the most specific playlist: the shortest one that contains the video
    pid = min(cand, key=lambda p: len(get_pl(p, hl, gl)['items']))
    pl = get_pl(pid, hl, gl)
    ids = [x['id'] for x in pl['items']]
    return str(macros('watch/macros.html').inpl({
        'pid': pid, 'title': pl['title'], 'pos': ids.index(vid) + 1, 'n': len(ids), 'saved': pid in U()['saved'],
        'rows': cards([dict(x, list=pid) for x in pl['items']], row=True, cur=vid),
        'save_p': json.dumps({'id': pid, 'title': pl['title'], 'first': ids[0] if ids else '', 'count': ' · '.join(pl.get('meta') or [])})}))


def p_related(h, s, qs):
    its, cont = yt.related_more(qs.get('c', ''), *hlg(s))
    more = '%srelated?c=%s' % (P, urllib.parse.quote(cont)) if cont else None
    return frag(its, more, row=True)


def p_comments(h, s, qs):
    cms, cont = yt.comments(qs.get('c', ''), *hlg(s))
    out = [dict(c, thumb=img(c['thumb']), text=links(c['text']),
                rurl='%scomments?c=%s&r=1' % (P, urllib.parse.quote(c['rtok'])) if c.get('rtok') else None) for c in cms]
    more = '%scomments?c=%s%s' % (P, urllib.parse.quote(cont), '&r=1' if qs.get('r') else '') if cont else None
    return frag(html=macros('watch/macros.html').comments(out, more, bool(qs.get('r'))))


def p_feed(h, s, qs):
    if acc():
        return p_ytfeed(h, s, qs, 'FEsubscriptions')
    off = int(qs.get('o', '0') or 0)
    its, more = sub_feed(s, 60, off)
    murl = '%sfeed?o=%d' % (P, off + 60) if more else None
    if qs.get('frag'):
        return frag(its, murl)
    return page(s, T(s, 'newsubs'), 'home/feed.html', 'subs', heading=T(s, 'newsubs'), items=cards(its), next=murl)


def my_channels(s):
    """Subscribed channels of the current profile: from the YouTube account, else local."""
    if acc():
        lst = yt_subs(s)
        if lst:
            return [{'id': c['id'], 'title': c['title'], 'thumb': c.get('thumb', '')} for c in lst]
    return [{'id': cid, 'title': x.get('title', ''), 'thumb': x.get('thumb', '')}
            for cid, x in sorted(U()['subs'].items(), key=lambda kv: kv[1].get('title', '').lower())]


def strip(chans, limit=40):
    """Channels with their picture's URL, for the cd.ch_strip macro and the channel list."""
    return [dict(c, img=img(c['thumb']) or P + 'chimg/' + c['id']) for c in chans[:limit]]


def p_channels(h, s, qs):
    chans = [dict(c, sub=sub_state(s, c['id'], c['title'], c['thumb'], True)) for c in strip(my_channels(s), None)]
    return page(s, T(s, 'channels'), 'channels/list.html', 'subs', chans=chans)


def p_subs(h, s, qs):
    if acc():
        chans = yt_subs(s, force=True)
        if chans:
            return page(s, T(s, 'subs'), 'channels/subs.html', 'subs', n=len(chans), strip=strip(my_channels(s)),
                        sec=yt_section(s, 'FEsubscriptions', 'newsubs', 36), feed=None, local=None)
    subs = sorted(U()['subs'].items(), key=lambda kv: kv[1].get('title', '').lower())
    local = [{'id': cid, 'title': x.get('title'), 'img': img(x.get('thumb')) or P + 'chimg/' + cid,
              'p': json.dumps({'cid': cid, 'title': x.get('title', ''), 'thumb': x.get('thumb', '')})} for cid, x in subs]
    fv, _ = sub_feed(s, 24) if subs else ([], False)
    return page(s, T(s, 'subs'), 'channels/subs.html', 'subs', n=len(subs), strip=strip(my_channels(s)) if subs else None,
                sec=None, feed=cards(fv) if subs else None, local=local)


def list_items(key):
    return [dict(x, type='video', list='local:' + key) for x in U()['lists'][key]['items']]


def p_library(h, s, qs):
    hist = sorted(U()['hist'].values(), key=lambda e: -e.get('ts', 0))[:24]
    yt_secs = []
    if acc():
        yt_secs = [x for x in pool.map(bind(lambda a: yt_section(s, *a)), (
            ('FEhistory', 'history', 24, True), ('VLWL', 'wl', 24, True), ('VLLL', 'likes', 24, True),
            ('FEplaylist_aggregation', 'ytpl', 24, False))) if x]
    lists = [{'key': key, 'n': len(U()['lists'][key]['items']), 'items': cards(list_items(key)[::-1][:24])} for key in ('wl', 'likes')]
    mylists = [{'type': 'playlist', 'id': k, 'title': L['name'], 'count': str(len(L['items'])), 'href': P + 'list/' + k,
                'first': L['items'][0]['id'] if L['items'] else ''}
               for k, L in U()['lists'].items() if k not in ('wl', 'likes')]
    offl = [dict(x, id=k, type='video', rm={'a': 'offline', 'p': urllib.parse.urlencode({'v': k, 'on': 0})})
            for k, x in sorted(U()['offline'].items(), key=lambda kv: -kv[1].get('ts', 0))]
    sv = [dict(x, type='playlist', id=k) for k, x in U()['saved'].items()]
    cl = stream.cached_list()
    its = []
    if cl:
        known = {}
        for u in db.d['users'].values():
            for k, x in list(u.get('offline', {}).items()) + list(u.get('hist', {}).items()):
                known.setdefault(k, x)
        miss = [e for e in cl if not e['meta'].get('title') and not known.get(e['id'], {}).get('title')]
        def look(e):   # cache made before titles were stored: ask YouTube once, keep the answer next to the video
            v = _safe(lambda: yt.video_page(e['id'], esc, None, *hlg(s)), None)
            if v and v.get('title'):
                e['meta'] = {'title': v['title'], 'ch': v.get('ch', ''), 'cid': v.get('cid', '')}
                stream.set_meta(e['id'], e['meta'])
        list(pool.map(bind(look), miss[:12]))
        for e in cl:
            m, k = e['meta'], known.get(e['id'], {})
            its.append({'type': 'video', 'id': e['id'], 'title': m.get('title') or k.get('title') or e['id'],
                        'ch': m.get('ch') or k.get('ch', ''), 'cid': m.get('cid') or k.get('cid', ''),
                        'dur': fmt_dur(m['len']) if m.get('len') else k.get('dur', ''),
                        'views': '%s · %s' % (human_size(e['size']), ', '.join(q + 'p' for q in sorted(e['q'], key=int))),
                        'rm': {'a': 'cachedel', 'p': 'v=' + urllib.parse.quote(e['id'])}})
    return page(s, T(s, 'library'), 'library/index.html', 'library', yt_secs=yt_secs, hist=cards([dict(e, type='video') for e in hist]),
                lists=lists, mylists=cards(mylists), offline=cards(offl), saved=cards(sv), cached=cards(its),
                cache_size='%s — %s' % (T(s, 'nvid1' if len(cl) == 1 else 'nvid') % len(cl), human_size(sum(e['size'] for e in cl))) if cl else '')


def activity_rows(s, its):
    """Background jobs for the activity macro (parts/common.html): title, status lines, progress, the stop button."""
    known = U()['offline']
    rows = []
    for e in its:
        m = e.get('meta') or {}
        k = known.get(e['id']) or U()['hist'].get(e['id']) or {}
        r = {'id': e['id'], 'title': m.get('title') or k.get('title') or e['id'], 'jump': None, 'stop': None}
        if e['kind'] == 'mp4':
            lines, pct = [T(s, 'act_mp4') + ' · %d%%' % e['pct']], e['pct']
        elif e['state'] == 'starting':
            lines, pct = [T(s, 'act_prep') + ' · %dp' % e['q']], 0
        else:
            tot = e['total'] or m.get('len') or 0
            pct = int(e['done'] * 100 / tot) if tot else 0
            lines = ['%s · %dp · %s%s' % (T(s, 'act_dl'), e['q'], fmt_dur(e['done']), ' / %s (%d%%)' % (fmt_dur(tot), pct) if tot else '')]
            if 'jump_from' in e:
                lines.append('+ %s: %s → %s' % (T(s, 'act_jump'), fmt_dur(e['jump_from']), fmt_dur(e['jump_t'])))
                if tot:   # the jump download: an orange piece at its place
                    r['jump'] = ('%.1f' % (e['jump_from'] * 100 / tot), '%.1f' % max(0.5, (e['jump_t'] - e['jump_from']) * 100 / tot))
            lines.append(', '.join(x for x in (T(s, 'act_keep') if e['keep'] else '',
                                               T(s, 'act_watch') if e['watching'] else T(s, 'act_bg')) if x))
            r['stop'] = urllib.parse.urlencode({'v': e['id'], 'q': e['q']})
        r.update(lines=lines, pct='%.1f' % pct)
        rows.append(r)
    return rows


def human_size(n):
    return '%.1f GB' % (n / 1e9) if n >= 1e9 else '%d MB' % max(1, round(n / 1e6))


def p_list(h, s, qs, key):
    if key == 'hist':
        its = [dict(e, type='video', rm={'a': 'histrm', 'p': 'v=' + e['id']})
               for e in sorted(U()['hist'].values(), key=lambda e: -e.get('ts', 0))[:300]]
        return page(s, T(s, 'history'), 'library/list.html', 'library', key=key, items=cards(its))
    L = U()['lists'].get(key)
    if not L:
        return notfound()
    name = L['name'] or T(s, key)
    its = []
    for x in L['items'][::-1] if key in ('wl', 'likes') else L['items']:
        its.append(dict(x, type='video', list='local:' + key,
                        rm={'a': 'list', 'p': urllib.parse.urlencode({'key': key, 'id': x['id'], 'on': 0})}))
    n = len(its)
    meta = ' · '.join(x for x in (T(s, 'myl1') if key not in ('wl', 'likes') else '',
                                  T(s, 'nvid1' if n == 1 else 'nvid') % n) if x)
    return page(s, name, 'library/list.html', 'library', key=key, name=name, name_json=json.dumps(name), meta=meta,
                own=key not in ('wl', 'likes'), items=cards(its))


def p_settings(h, s, qs, msg=''):
    ref = h.headers.get('Referer', '') if h else ''
    m = re.search(r'(/tube/[^#]*)$', ref)
    back = qs.get('back') or (m.group(1) if m and '/tube/settings' not in m.group(1) else P)
    if not back.startswith(P) or '\n' in back or back.startswith(P + 'settings'):
        back = P
    a = yt.account(*hlg(s))
    sels = [(('lg', 'lang'), (('uk', 'Українська'), ('en', 'English'), ('ru', 'Русский'))),
            (('th', 'theme'), (('dark', T(s, 'dark')), ('light', T(s, 'light')))),
            (('q', 'quality'), [(x, x + 'p') for x in SPEC['q'][1]]),
            (('ap', 'autoplay'), (('1', T(s, 'on')), ('0', T(s, 'off')))),
            (('fs', 'feedshorts'), (('1', T(s, 'on')), ('0', T(s, 'off'))))]
    return page(s, T(s, 'settings'), 'settings/index.html', 'settings', data={'back': back}, back_to=back, sels=sels,
                acc=dict(a, thumb=img(a['thumb']) if a.get('thumb') else '') if a else None, amsg=qs.get('amsg', ''),
                logged_in=yt.logged_in(), has_cookies=os.path.exists(yt.cookies_path()), msg=msg,
                saved_gb='%.1f' % (stream.dir_size(stream.SAVED) / 1e9), cache_gb='%.1f' % (stream.cache_size() / 1e9))


# ================================================================ import / export
def do_import(s, text):
    found = {}
    for line in text.splitlines():
        for m in re.finditer(r'(UC[\w-]{22})', line):
            cid = m.group(1)
            title = ''
            cols = [c.strip().strip('"') for c in line.split(',')]
            if len(cols) >= 3 and cols[0] == cid:
                title = ','.join(cols[2:]).strip().strip('"')
            m2 = re.search(r'(?:title|text)="([^"]+)"', line)
            if m2:
                title = html.unescape(m2.group(1))
            found[cid] = title
        if not re.search(r'UC[\w-]{22}', line):
            m = re.search(r'(?:youtube\.com/)?(@[\w.-]+|c/[\w.-]+|user/[\w.-]+)', line.strip())
            if m:
                r = yt.resolve('https://www.youtube.com/' + m.group(1), *hlg(s))
                if r and r[0] == 'channel':
                    found[r[1]] = ''
    with db.lock:
        for cid, title in found.items():
            if cid not in U()['subs']:
                U()['subs'][cid] = {'title': title, 'thumb': '', 'ts': time.time()}
        db.save()
    pool.submit(fill_channels)
    return len(found)


def fill_channels():
    todo = [(uid, u, cid, x) for uid, u in list(db.d['users'].items()) for cid, x in list(u['subs'].items())
            if not (x.get('thumb') and x.get('title'))]
    for uid, u, cid, x in todo:
        try:
            head, _, _ = yt.channel(cid, 'videos')
            with db.lock:
                if cid in u['subs']:
                    u['subs'][cid].update({'title': x.get('title') or head['title'], 'thumb': head['thumb']})
                    db.save(uid)
        except Exception as e:
            print('fill', cid, e, file=sys.stderr)
        time.sleep(0.5)


def parse_multipart(h, body):
    ct = h.headers.get('Content-Type', '')
    m = re.search(r'boundary=("?)([^";]+)\1', ct)
    out = {}
    if not m:
        return out
    b = ('--' + m.group(2)).encode()
    for part in body.split(b):
        if b'\r\n\r\n' not in part:
            continue
        head, _, val = part.partition(b'\r\n\r\n')
        nm = re.search(rb'name="([^"]*)"', head)
        if nm:
            out[nm.group(1).decode()] = val[:-2] if val.endswith(b'\r\n') else val
    return out


def safe_back(b):
    return b if b.startswith(P) and not b.startswith(P + 'settings') and not re.search(r'[\r\n]', b) else P


def save_cookies(text):
    """Accept Netscape cookies.txt or a JSON export (list of {domain,name,value,...}); keep youtube/google cookies."""
    lines = []
    t = text.lstrip('\ufeff').strip()
    if t.startswith('[') or t.startswith('{'):
        try:
            data = json.loads(t)
            if isinstance(data, dict):
                data = data.get('cookies', [])
            for c in data:
                dom = c.get('domain', '')
                if not dom.lstrip('.').endswith(('youtube.com', 'google.com')):
                    continue
                exp = int(c.get('expirationDate') or c.get('expires') or 0)
                lines.append('\t'.join([dom, 'TRUE' if dom.startswith('.') else 'FALSE', c.get('path', '/'),
                                        'TRUE' if c.get('secure') else 'FALSE', str(max(exp, 0)), c.get('name', ''), c.get('value', '')]))
        except Exception:
            return False
    else:
        for line in t.splitlines():
            ln = line.strip('\r')
            core = ln[10:] if ln.startswith('#HttpOnly_') else ln
            if core.startswith('#') or not core.strip():
                continue
            parts = core.split('\t')
            if len(parts) >= 7 and parts[0].lstrip('.').endswith(('youtube.com', 'google.com')):
                lines.append(ln)
    if not any('youtube.com' in l for l in lines):
        return False
    tmp = yt.cookies_path() + '.tmp'
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as fh:
            fh.write('# Netscape HTTP Cookie File\n' + '\n'.join(lines) + '\n')
        os.replace(tmp, yt.cookies_path())
    finally:
        rm_quiet(tmp)
    after_cookie_change()
    return True


def rm_quiet(path):
    """Remove a temporary file if it is still there."""
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass
    except OSError as e:
        log_err('cannot remove', path, e)


def after_cookie_change():
    yt.clear_cache()
    with yt._info_cache.lock:
        yt._info_cache.d.clear()
    _subc.update(t=0, list=[], ids=set())
    _accc.pop(REQ.uid, None)


# ================================================================ media endpoints
IMG_HOSTS = ('i.ytimg.com', 'i9.ytimg.com', 'yt3.ggpht.com', 'yt3.googleusercontent.com', 'lh3.googleusercontent.com',
             'i1.ytimg.com', 'i2.ytimg.com', 'i3.ytimg.com', 'i4.ytimg.com')


def fetch_img(url):
    host = urllib.parse.urlparse(url).hostname or ''
    if host not in IMG_HOSTS:
        return None, None
    key = hashlib.sha1(url.encode()).hexdigest()
    p = os.path.join(IMG, key[:2], key)
    if os.path.exists(p):
        with open(p, 'rb') as fh:
            return fh.read(), 'image/jpeg'
    try:
        data = yt.http(url, timeout=15)
    except urllib.error.HTTPError as e:
        if e.code == 404 and '/maxresdefault' not in url:
            return None, None
        return None, None
    except Exception:
        return None, None
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = '%s.%d.tmp' % (p, threading.get_ident())     # two requests for one image do not share a temp file
    try:
        with open(tmp, 'wb') as f:
            f.write(data)
        os.replace(tmp, p)
    finally:
        rm_quiet(tmp)
    return data, 'image/jpeg'


def prune_img():
    while True:
        time.sleep(3600)
        try:
            fs = []
            for root, _, files in os.walk(IMG):
                for f in files:
                    fp = os.path.join(root, f)
                    fs.append((os.path.getatime(fp), fp))
            if len(fs) > 20000:
                for _, fp in sorted(fs)[:len(fs) - 15000]:
                    rm_quiet(fp)
        except Exception:
            log_err('prune_img:', traceback.format_exc())


def live_master(vid, q):
    info = yt.stream_info(vid)
    v, a = yt.live_hls(info, q)
    if not v:
        raise RuntimeError('no live HLS stream')
    out = ['#EXTM3U']
    codecs = (v.get('vcodec') or 'avc1.4D401F') + ',mp4a.40.2'
    res = ',RESOLUTION=%dx%d' % (v['width'], v['height']) if v.get('width') and v.get('height') else ''
    bw = int((v.get('tbr') or 2500) * 1000 + 130000)
    if a:
        out.append('#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="Audio",DEFAULT=YES,AUTOSELECT=YES,URI="%slive/%s/a.m3u8"' % (P, vid))
        out.append('#EXT-X-STREAM-INF:BANDWIDTH=%d,CODECS="%s"%s,AUDIO="aud"' % (bw, codecs, res))
    else:
        out.append('#EXT-X-STREAM-INF:BANDWIDTH=%d,CODECS="%s"%s' % (bw, codecs, res))
    out.append('%slive/%s/v.m3u8' % (P, vid))
    return '\n'.join(out) + '\n'


def live_media(vid, q, kind):
    info = yt.stream_info(vid)
    v, a = yt.live_hls(info, q)
    f = v if kind == 'v' else a
    if not f:
        raise RuntimeError('no live HLS stream')
    text = yt.http(f['url'], timeout=15).decode('utf-8', 'replace')
    out = []
    for line in text.splitlines():
        if line and not line.startswith('#'):
            u = urllib.parse.urljoin(f['url'], line)
            line = P + 'seg?u=' + base64.urlsafe_b64encode(u.encode()).decode()
        out.append(line)
    return '\n'.join(out) + '\n'


# ================================================================ HTTP
class R(Exception):
    def __init__(self, code, body=b'', ctype='text/html; charset=utf-8', headers=None):
        self.code, self.body, self.ctype, self.headers = code, body, ctype, headers or {}


def redirect(u, headers=None):
    h = {'Location': u}
    h.update(headers or {})
    return R(302, b'', headers=h)


def notfound():
    return R(404, b'not found', 'text/plain')


IMAGES = {}
for _n in ('icon.png', 'favicon.png'):
    try:
        IMAGES[_n] = open(os.path.join(HERE, _n), 'rb').read()
    except OSError:
        pass


# hls.js (Apache-2.0, vendor/) for browsers without native HLS (Firefox); sent gzip-compressed
try:
    HLSJS = gzip.compress(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'vendor', 'hls.min.js'), 'rb').read(), 9)
except OSError:
    HLSJS = None



def clean_vtt(txt):
    """YouTube's automatic captions as plain cues: they come "rolling" (each cue repeats the previous line, words carry
    their own <00:00:01.234><c>…</c> timings, 10 ms cues bridge them); a browser would show every line twice."""
    out, last = ['WEBVTT', ''], ''
    for block in re.split(r'\n\s*\n', txt.replace('\r\n', '\n')):
        lines = block.strip().split('\n')
        k = next((i for i, l in enumerate(lines) if '-->' in l), None)
        if k is None:
            continue
        m = re.match(r'([\d:.]+)\s+-->\s+([\d:.]+)', lines[k])
        if not m:
            continue
        def sec(t):
            p = [float(x) for x in t.split(':')]
            return p[0] * 3600 + p[1] * 60 + p[2] if len(p) == 3 else p[0] * 60 + p[1]
        if sec(m.group(2)) - sec(m.group(1)) < 0.05:
            continue
        text = [re.sub(r'<[^>]+>', '', l).strip() for l in lines[k + 1:]]
        text = [l for l in text if l and l != last]
        if not text:
            continue
        last = text[-1]
        out += ['%s --> %s' % (m.group(1), m.group(2))] + text + ['']
    return '\n'.join(out)

class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *a):
        pass

    def send(self, code, body, ctype='text/html; charset=utf-8', headers=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if 'Cache-Control' not in (headers or {}):
            self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def begin(self):
        REQ.uid, REQ.chosen = pick_user(self)
        yt.set_ctx(REQ.uid, False)

    def do_GET(self):
        REQ.path = self.path
        self.begin()
        u = urllib.parse.urlparse(self.path)
        path = u.path
        qs = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}
        s = REQ.s = settings(self)     # REQ.s: the language of t() in the templates
        if yt.logged_in():
            acc()
        try:
            out = self.route(path, qs, s)
        except R as r:
            out = r
        except Exception as e:
            import traceback
            traceback.print_exc()
            out = R(500, str(macros('parts/common.html').error('Error: %s' % e, home=True)).encode())
        if out is None:
            return
        if isinstance(out, R):
            self.send(out.code, out.body, out.ctype, out.headers)
        else:
            self.send(200, out)

    def route(self, path, qs, s):
        if not path.startswith(P):
            raise redirect(P)
        p = path[len(P):]
        if p == 'who':
            return p_who(self, s, qs)
        if p == 'api/use':
            uid = qs.get('u', '')
            if uid not in db.d['users']:
                raise redirect(P + 'who')
            raise redirect(P, {'Set-Cookie': 'tu=%s; Path=/tube/; Max-Age=315360000' % uid})
        if not REQ.chosen and (p == '' or p in ('subs', 'library', 'feed', 'settings', 'channels') or p.startswith(('watch', 'search', 'channel', 'playlist', 'list/', 'yt/'))) \
                and not qs.get('frag'):
            raise redirect(P + 'who')          # several profiles: ask who is watching on this device
        if p == '':
            return p_home(self, s, qs)
        if p == 'search':
            return p_search(self, s, qs)
        if p == 'watch':
            return p_watch(self, s, qs)
        if p.startswith('shorts/'):
            raise redirect(P + 'watch?v=' + p[7:])
        if p.startswith('channel/'):
            return p_channel(self, s, qs, p[8:])
        if p.startswith('@'):
            return p_channel(self, s, qs, p)
        if p == 'playlist':
            return p_playlist(self, s, qs)
        if p == 'related':
            return p_related(self, s, qs)
        if p == 'comments':
            return p_comments(self, s, qs)
        if p.startswith('yt/'):
            return p_ytfeed(self, s, qs, p[3:])
        if p == 'feed':
            return p_feed(self, s, qs)
        if p == 'channels':
            return p_channels(self, s, qs)
        if p == 'subs':
            return p_subs(self, s, qs)
        if p == 'library':
            return p_library(self, s, qs)
        if p.startswith('list/'):
            return p_list(self, s, qs, p[5:])
        if p == 'settings':
            return p_settings(self, s, qs)
        if p == 'export.csv':
            rows = ['Channel Id,Channel Url,Channel Title'] + ['%s,http://www.youtube.com/channel/%s,%s' % (
                c, c, x.get('title', '').replace(',', ' ')) for c, x in U()['subs'].items()]
            raise R(200, '\n'.join(rows).encode(), 'text/csv; charset=utf-8',
                    {'Content-Disposition': 'attachment; filename="subscriptions.csv"'})
        if p == 'hls.min.js' and HLSJS:
            if 'gzip' in (self.headers.get('Accept-Encoding') or ''):
                raise R(200, HLSJS, 'application/javascript', {'Content-Encoding': 'gzip', 'Cache-Control': 'max-age=604800'})
            raise R(200, gzip.decompress(HLSJS), 'application/javascript', {'Cache-Control': 'max-age=604800'})
        if p in IMAGES:
            raise R(200, IMAGES[p], 'image/png', {'Cache-Control': 'max-age=604800'})
        m = re.match(r'^static/([\w.-]+)$', p)
        if m and m.group(1) in STATIC:      # styles and scripts: the URL carries their hash, so they are cached for good
            b, gz, _ = STATIC[m.group(1)]
            hd = {'Cache-Control': 'public, max-age=31536000', 'Vary': 'Accept-Encoding'}
            if 'gzip' in (self.headers.get('Accept-Encoding') or ''):
                b, hd['Content-Encoding'] = gz, 'gzip'
            raise R(200, b, CTYPE.get(os.path.splitext(m.group(1))[1], 'application/octet-stream'), hd)
        m = re.match(r'^vi/([\w-]{11})/(mq|hq)$', p)
        if m:
            data, ct = fetch_img('https://i.ytimg.com/vi/%s/%sdefault.jpg' % m.groups())
            if not data:
                raise R(404, b'', 'image/jpeg')
            raise R(200, data, ct, {'Cache-Control': 'max-age=86400'})
        if p == 'img':
            data, ct = fetch_img(qs.get('u', ''))
            if not data:
                raise R(404, b'', 'image/jpeg')
            raise R(200, data, ct, {'Cache-Control': 'max-age=86400'})
        m = re.match(r'^chimg/(UC[\w-]{22})$', p)
        if m:
            x = U()['subs'].get(m.group(1), {})
            if x.get('thumb'):
                raise redirect(img(x['thumb']))
            raise R(404, b'', 'image/jpeg')
        m = re.match(r'^hls/([\w-]{11})/(\d+)/(index\.m3u8|s\d{5}\.ts)$', p)
        if m:
            return self.hls(m.group(1), int(m.group(2)), m.group(3))
        m = re.match(r'^live/([\w-]{11})(\.m3u8|/v\.m3u8|/a\.m3u8)$', p)
        if m:
            try:
                txt_ = live_master(m.group(1), int(s['q'])) if m.group(2) == '.m3u8' else \
                    live_media(m.group(1), int(s['q']), m.group(2)[1])
            except Exception as e:
                yt.forget_info(m.group(1))
                raise R(502, str(e).encode(), 'text/plain')
            raise R(200, txt_.encode(), 'application/vnd.apple.mpegurl')
        if p == 'seg':
            return self.proxy_seg(qs.get('u', ''))
        m = re.match(r'^subs/([\w-]{11})/([\w-]+)\.vtt$', p)
        if m:
            info = yt.stream_info(m.group(1))
            for t in yt.subtitle_tracks(info, m.group(2)):
                if t['l'] == m.group(2):
                    data = yt.http(t['url'])
                    if t['auto']:
                        data = clean_vtt(data.decode('utf-8', 'replace')).encode()
                    raise R(200, data, 'text/vtt; charset=utf-8', {'Cache-Control': 'max-age=3600'})
            raise notfound()
        if p == 'api/subs':
            vid = qs.get('v', '')
            tr = []
            if re.match(r'^[\w-]{11}$', vid):
                tr = _safe(lambda: [{'l': t['l'], 'name': t['name'], 'auto': t['auto']} for t in yt.subtitle_tracks(yt.stream_info(vid), s['lg'])], [])
            raise R(200, json.dumps(tr, ensure_ascii=False).encode(), 'application/json')
        m = re.match(r'^dl/([\w-]{11})/(\d+)\.mp4$', p)
        if m:
            return p_download(self, s, qs, m.group(1), int(m.group(2)))
        m = re.match(r'^saved/([\w-]{11})/(index\.m3u8|s\d{5}\.ts)$', p)
        if m:
            d = stream.saved_dir(m.group(1))
            if not d:
                raise notfound()
            fp = os.path.join(d, m.group(2))
            if m.group(2) == 'index.m3u8':
                raise R(200, open(fp, 'rb').read(), 'application/vnd.apple.mpegurl')
            if not os.path.exists(fp):
                raise notfound()
            return self.send_file(fp, 'video/mp2t')
        if p == 'api/inpl':
            vid, cid = qs.get('v', ''), qs.get('c', '')
            out = ''
            if re.match(r'^[\w-]{11}$', vid) and re.match(r'^UC[\w-]{22}$', cid):
                out = _safe(lambda: inpl_html(s, vid, cid), '')
            raise R(200, out.encode())
        if p == 'api/ytpl':
            vid = qs.get('v', '')
            res = []
            if acc() and re.match(r'^[\w-]{11}$', vid):
                res = [{'id': i, 'title': t, 'on': c} for i, t, c in _safe(lambda: yt.my_playlists(vid, *hlg(s)), []) if i]
            raise R(200, json.dumps(res, ensure_ascii=False).encode(), 'application/json')
        if p == 'api/sugg':
            raise R(200, json.dumps(yt.suggest(qs.get('q', ''), s['lg']), ensure_ascii=False).encode(), 'application/json')
        if p == 'api/ready':
            vid, q = qs.get('v', ''), int(qs.get('q', '0') or 0)
            if not re.match(r'^[\w-]{11}$', vid) or q not in (360, 480, 720, 1080):
                raise notfound()
            j = stream.start(vid, q)
            res = {'ok': True}
            if not isinstance(j, str):
                stream.wait_ready(j, 60)
                if j.state == 'error':
                    res = {'ok': False, 'err': j.err}
                elif not (j.planned or j.state == 'done' or os.path.exists(os.path.join(j.dir, 'index.m3u8'))):
                    res = {'ok': False, 'err': 'timeout'}
            raise R(200, json.dumps(res).encode(), 'application/json')
        if p == 'api/activity':
            its = stream.activity()
            raise R(200, json.dumps({'n': len(its), 'html': str(macros('parts/common.html').activity(activity_rows(s, its)))}).encode(), 'application/json')
        if p == 'api/status':
            j = stream.jobs.get((qs.get('v', ''), int(qs.get('q', '0') or 0)))
            st = {'state': j.state, 'err': j.err, 'seg': j.segments(), 'ready_t': round(j.ready_time(), 1),
                  'dur': round(j.total, 1)} if j else {'state': 'none'}
            jp = j.jump if j else None
            if jp and j.fmt:                    # a download from the seek position is running
                segs = j.fmt[4]
                st['jump_from'] = round(sum(segs[:jp.start]), 1)
                st['jump_t'] = round(sum(segs[:jp.next()]), 1)
            raise R(200, json.dumps(st).encode(), 'application/json')
        raise notfound()

    def hls(self, vid, q, name):
        if q not in (360, 480, 720, 1080):
            raise notfound()
        d = stream.cached(vid, q)
        if not d:
            j = stream.start(vid, q)
            if isinstance(j, str):
                d = j
            else:
                if name == 'index.m3u8':
                    stream.wait_ready(j)
                    if j.state == 'error':
                        raise R(502, j.err.encode(), 'text/plain')
                else:
                    j.touched, j.used = time.time(), True
                    t0 = time.time()
                    fp = j.seg_path(name)
                    if not fp:
                        j.want(name)                  # far ahead of the download: start downloading from there
                    while not fp and j.state in ('starting', 'running') and time.time() - t0 < 100:
                        time.sleep(0.25)
                        fp = j.seg_path(name)
                    if fp:
                        return self.send_file(fp, 'video/mp2t')
                j.touched = time.time()
                d = j.dir
        fp = os.path.join(d, name)
        if name == 'index.m3u8':
            try:
                t = open(fp).read()
            except OSError:
                raise R(503, b'not ready', 'text/plain')
            raise R(200, t.encode(), 'application/vnd.apple.mpegurl', {'Cache-Control': 'no-cache'})
        if not os.path.exists(fp):
            raise notfound()
        return self.send_file(fp, 'video/mp2t')

    def send_file(self, fp, ctype, extra=None):
        size = os.path.getsize(fp)
        rng = self.headers.get('Range')
        a, b = 0, size - 1
        code = 200
        m = re.match(r'bytes=(\d*)-(\d*)', rng or '')
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                a = int(m.group(1))
                b = int(m.group(2)) if m.group(2) else size - 1
            else:
                a = size - int(m.group(2))
            b = min(b, size - 1)
            code = 206
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(b - a + 1))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'max-age=86400')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        if code == 206:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (a, b, size))
        self.end_headers()
        if self.command == 'HEAD':
            return None
        with open(fp, 'rb') as f:
            f.seek(a)
            left = b - a + 1
            while left > 0:
                chunk = f.read(min(65536, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)
        return None

    def proxy_seg(self, enc_url):
        try:
            u = base64.urlsafe_b64decode(enc_url.encode()).decode()
        except Exception:
            raise notfound()
        if not (urllib.parse.urlparse(u).hostname or '').endswith(('.googlevideo.com', '.youtube.com')):
            raise notfound()
        data = yt.http(u, timeout=30)
        raise R(200, data, 'video/mp2t', {'Cache-Control': 'max-age=60'})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        p = u.path[len(P):] if u.path.startswith(P) else ''
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            n = -1
        if n < 0:
            self.close_connection = True
            return self.send(400, 'bad Content-Length', 'text/plain')
        if n > MAX_BODY:
            self.close_connection = True       # the body is not read
            return self.send(413, 'too large', 'text/plain')
        raw = self.rfile.read(n) if n else b''
        self.begin()
        s = REQ.s = settings(self)
        if yt.logged_in():
            acc()
        fn = POST.get(p)
        if not fn:
            return self.send(404, 'not found', 'text/plain')
        f = {k: v[-1] for k, v in urllib.parse.parse_qs(raw.decode('utf-8', 'replace'), keep_blank_values=True).items()}
        try:
            return fn(self, s, f, raw)
        except SaveError:
            return self.send(500, SAVE_FAILED, 'text/plain; charset=utf-8')
        except Exception as e:
            traceback.print_exc()
            return self.send(500, 'error: %s' % e, 'text/plain; charset=utf-8')


# ================================================================ POST endpoints: handler(h, s, form, raw body)
MAX_BODY = 5 << 20       # the largest upload: cookies.txt or a subscriptions file (usually well under 1 MB)
SAVE_FAILED = 'Could not save the profile data on the server (disk full or read-only?). The change is kept in memory and retried.'


def ok(h):
    return h.send(200, 'ok', 'text/plain')


def post_profile(h, s, f, raw):
    a, uid = f.get('a'), f.get('u', '')
    with db.lock:
        if a == 'add':
            nid = 'u%d' % int(time.time() * 1000)
            used = {x.get('color') for x in db.d['users'].values()}
            color = next((c for c in COLORS if c not in used), COLORS[len(db.d['users']) % len(COLORS)])
            db.d['users'][nid] = new_user(f.get('name', '').strip()[:40], color)
            db.d['order'].append(nid)
            db.save(nid)
            db.save_index()
        elif a == 'save' and uid in db.d['users']:
            db.d['users'][uid]['name'] = f.get('name', '').strip()[:40]
            if f.get('color') in COLORS:
                db.d['users'][uid]['color'] = f['color']
            db.save(uid)
        elif a == 'del' and uid in db.d['users'] and len(db.d['users']) > 1:
            gone = db.d['users'].pop(uid)
            db.d['order'].remove(uid)
            db.remove(uid)
            db.save_index()
            for vid in gone.get('offline', {}):
                if not any(vid in x.get('offline', {}) for x in db.d['users'].values()):
                    stream.remove_saved(vid)
            try:
                os.unlink(yt.cookies_path(uid))
            except OSError:
                pass
        db.save()
    return h.send(303, '', headers={'Location': P + 'who?m=1'})


def form_back(parts):
    return urllib.parse.quote(safe_back((parts.get('back') or b'').decode('utf-8', 'replace')), safe='')


def post_cookies(h, s, f, raw):
    parts = parse_multipart(h, raw)
    text = (parts.get('file') or b'').decode('utf-8', 'replace').strip() or (parts.get('text') or b'').decode('utf-8', 'replace').strip()
    msg = T(s, 'acc_saved') if save_cookies(text) else T(s, 'acc_invalid')
    return h.send(303, '', headers={'Location': P + 'settings?amsg=' + urllib.parse.quote(msg) + '&back=' + form_back(parts) + '#account'})


def post_cookies_del(h, s, f, raw):
    try:
        os.unlink(yt.cookies_path())
    except OSError:
        pass
    after_cookie_change()
    if 'multipart' in h.headers.get('Content-Type', ''):   # the "Sign out" button lives in the upload form
        back = form_back(parse_multipart(h, raw))
    else:
        back = urllib.parse.quote(safe_back(f.get('back', '')), safe='')
    return h.send(303, '', headers={'Location': P + 'settings?back=' + back + '#account'})


def post_import(h, s, f, raw):
    parts = parse_multipart(h, raw)
    text = (parts.get('file') or b'').decode('utf-8', 'replace') + '\n' + (parts.get('text') or b'').decode('utf-8', 'replace')
    cnt = do_import(s, text)
    return h.send(200, p_settings(h, s, {'back': safe_back((parts.get('back') or b'').decode('utf-8', 'replace'))},
                                  '%s: %d' % (T(s, 'imported'), cnt)))


def post_settings(h, s, f, raw, ajax=False):
    for k in SPEC:
        if k in f:
            s[k] = f[k]
    s = {k: (s[k] if (SPEC[k][1] is None or s[k] in SPEC[k][1]) else SPEC[k][0]) for k in SPEC}
    s['gl'] = s['gl'].upper() if re.match(r'^[A-Za-z]{2}$', s['gl']) else 'UA'
    if ajax:
        return h.send(200, 'ok', 'text/plain', {'Set-Cookie': cookie(s)})
    back = f.get('back', '')
    if not back.startswith(P) or '\n' in back or '\r' in back:
        back = P
    return h.send(303, '', headers={'Location': back, 'Set-Cookie': cookie(s)})


def post_pos(h, s, f, raw):
    vid = f.get('v', '')
    if re.match(r'^[\w-]{11}$', vid):
        # periodic position updates are written within a minute; pause / leaving the page writes at once (f=1)
        hist_add({'id': vid, 'title': f.get('title', ''), 'ch': f.get('ch', ''), 'cid': f.get('cid', ''),
                  'dur': f.get('dur', '')}, int(float(f.get('pos', 0) or 0)), int(float(f.get('len', 0) or 0)),
                 flush=f.get('f') == '1')
    return ok(h)


def post_prep(h, s, f, raw):     # the player, near the end with autoplay on: get the next video ready (static/player.js)
    vid = f.get('v', '')
    if re.match(r'^[\w-]{11}$', vid):
        pool.submit(_safe, lambda: stream.prep(vid, int(s['q'])), None)
    return ok(h)


def post_sub(h, s, f, raw):
    cid = f.get('cid', '')
    if re.match(r'^UC[\w-]{22}$', cid) and acc():
        try:
            yt.subscribe(cid, f.get('on') == '1')
            (_subc['ids'].add if f.get('on') == '1' else _subc['ids'].discard)(cid)
            _subc['t'] = 0
        except Exception as e:
            return h.send(502, str(e), 'text/plain')
    if re.match(r'^UC[\w-]{22}$', cid):
        with db.lock:
            if f.get('on') == '1':
                U()['subs'][cid] = {'title': f.get('title', ''), 'thumb': f.get('thumb', ''), 'ts': time.time()}
            else:
                U()['subs'].pop(cid, None)
            db.save()
    return ok(h)


def yt_list_edit(f, key, vid):
    """api/list for the YouTube account: True when the change lives only on YouTube (nothing local to update)."""
    on = f.get('on') == '1'
    if key == 'likes':
        yt.like(vid, on)
    elif key == 'wl':
        yt.playlist_edit('WL', vid, on)
    elif key.startswith('yt:'):
        yt.playlist_edit(key[3:], vid, on)
        return True
    else:
        yt.act('playlist/create', {'title': f.get('name', '').strip()[:100] or time.strftime('%Y-%m-%d'), 'videoIds': [vid]})
        return True
    return False


def post_list(h, s, f, raw):
    key, vid = f.get('key', ''), f.get('id', '')
    if acc() and re.match(r'^[\w-]{11}$', vid) and (key in ('wl', 'likes') or key.startswith('yt:') or key == '_new'):
        try:
            if yt_list_edit(f, key, vid):
                return ok(h)
        except Exception as e:
            return h.send(502, str(e), 'text/plain')
    with db.lock:
        changed = key == '_new'
        if changed:
            key = 'p%d' % int(time.time() * 1000)
            U()['lists'][key] = {'name': f.get('name', '').strip()[:100] or time.strftime('%Y-%m-%d'), 'items': []}
        if key in U()['lists'] and re.match(r'^[\w-]{11}$', vid):
            items = [x for x in U()['lists'][key]['items'] if x['id'] != vid]
            if f.get('on') == '1':
                items.append(vmeta({'id': vid, 'title': f.get('title', ''), 'ch': f.get('ch', ''),
                                    'cid': f.get('cid', ''), 'dur': f.get('dur', '')}))
            U()['lists'][key]['items'] = items
            changed = True
        if changed:
            db.save()
    return ok(h)


def post_newlist(h, s, f, raw):
    name = f.get('name', '').strip()[:100]
    if name:
        with db.lock:
            U()['lists']['p%d' % int(time.time() * 1000)] = {'name': name, 'items': []}
            db.save()
    return h.send(303, '', headers={'Location': P + 'library'})


def post_renlist(h, s, f, raw):
    k = f.get('key', '')
    with db.lock:
        if k in U()['lists'] and k not in ('wl', 'likes') and f.get('name', '').strip():
            U()['lists'][k]['name'] = f['name'].strip()[:100]
            db.save()
    return ok(h)


def post_dellist(h, s, f, raw):
    k = f.get('key', '')
    with db.lock:
        if k in U()['lists'] and k not in ('wl', 'likes'):
            del U()['lists'][k]
            db.save()
    return ok(h)


def post_savepl(h, s, f, raw):
    pid = f.get('id', '')
    if re.match(r'^[\w-]+$', pid):
        with db.lock:
            if f.get('on') == '1':
                U()['saved'][pid] = {'title': f.get('title', ''), 'first': f.get('first', ''), 'count': f.get('count', '')}
            else:
                U()['saved'].pop(pid, None)
            db.save()
    return ok(h)


def drop_offline(uid, vid, ts, why):
    """Saving on the server failed: remove the "saved" mark this request set (unless a copy exists after all)."""
    log_err('offline', uid, vid, 'not saved:', why)
    with db.lock:
        u = db.d['users'].get(uid)
        e = u and u['offline'].get(vid)
        if not e or e.get('ts') != ts or stream.saved_dir(vid):
            return
        del u['offline'][vid]
        try:
            db.save(uid)
        except SaveError:
            pass                 # logged; stays dirty


def offline_when_done(j, vid, uid, ts):
    if not stream.save_when_done(j, vid):
        drop_offline(uid, vid, ts, 'download %s %s' % (j.state, j.err))


def save_offline(vid, q, ts):
    """Copy the video into the saved folder now, or when its download finishes (in the background).
    Runs without db.lock: the copy can take long when hard links are not possible."""
    d = stream.cached(vid, q)
    j = d or stream.start(vid, q)
    if isinstance(j, str):
        try:
            stream.save_copy(vid, j)
        except Exception as e:
            drop_offline(REQ.uid, vid, ts, e)
            raise
        return
    j.keep = True                # before anything else can evict it
    j.used, j.touched = True, time.time()
    threading.Thread(target=offline_when_done, args=(j, vid, REQ.uid, ts), daemon=True).start()


def post_offline(h, s, f, raw):
    vid = f.get('v', '')
    if not re.match(r'^[\w-]{11}$', vid):
        return h.send(400, 'bad id', 'text/plain')
    on, q, ts = f.get('on') == '1', int(s['q']), time.time()
    with db.lock:
        off = U()['offline']
        if on:
            off[vid] = {'title': f.get('title', ''), 'ch': f.get('ch', ''), 'cid': f.get('cid', ''), 'q': q, 'ts': ts,
                        'dur': U()['hist'].get(vid, {}).get('dur', '')}
        else:
            off.pop(vid, None)
            if not any(vid in u.get('offline', {}) for u in db.d['users'].values()):
                stream.remove_saved(vid)     # quick (removes links); under the lock so a parallel save is not lost
        db.save()
    if on:
        save_offline(vid, q, ts)
    return ok(h)


def post_stopjob(h, s, f, raw):
    stream.stop_job(f.get('v', ''), int(f.get('q', '0') or 0))
    return ok(h)


def post_cachedel(h, s, f, raw):
    vid = f.get('v', '')
    if not re.match(r'^[\w-]{6,20}$', vid):
        return h.send_error(400)
    stream.remove_cached(vid)
    return ok(h)


def post_histrm(h, s, f, raw):
    with db.lock:
        U()['hist'].pop(f.get('v', ''), None)
        db.save()
    return ok(h)


def post_histclear(h, s, f, raw):
    with db.lock:
        U()['hist'] = {}
        db.save()
    return ok(h)


def post_clearcache(h, s, f, raw):
    stream.clear_cache()
    return h.send(303, '', headers={'Location': P + 'settings?back=' + urllib.parse.quote(safe_back(f.get('back', '')), safe='')})


POST = {'api/profile': post_profile, 'cookies': post_cookies, 'api/cookies_del': post_cookies_del, 'import': post_import,
        'api/settings': post_settings, 'api/set': lambda h, s, f, raw: post_settings(h, s, f, raw, ajax=True),
        'api/pos': post_pos, 'api/prep': post_prep, 'api/sub': post_sub, 'api/list': post_list,
        'api/newlist': post_newlist, 'api/renlist': post_renlist, 'api/dellist': post_dellist, 'api/savepl': post_savepl,
        'api/offline': post_offline, 'api/stopjob': post_stopjob, 'api/cachedel': post_cachedel,
        'api/histrm': post_histrm, 'api/histclear': post_histclear, 'api/clearcache': post_clearcache}


def flusher():
    while True:
        time.sleep(60)
        _safe(db.flush, None)


def on_term(*_):
    _safe(db.flush, None)       # docker stop: write pending playback positions
    os._exit(0)


def main():
    import signal
    signal.signal(signal.SIGTERM, on_term)
    threading.Thread(target=flusher, daemon=True).start()
    threading.Thread(target=prune_img, daemon=True).start()
    pool.submit(fill_channels)
    # warm up yt-dlp (player JS download, JS runtime start) so the first real video starts faster
    pool.submit(_safe, lambda: yt.stream_info('jNQXAC9IVRw'), None)
    srv = ThreadingHTTPServer(('0.0.0.0', PORT), H)
    srv.daemon_threads = True
    print('Tube on :%d' % PORT, flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
