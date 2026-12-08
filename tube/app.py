#!/usr/bin/env python3
"""Light Tube: a YouTube client for old browsers (iOS 8 Safari and up).
Pages are rendered on the server; video is remuxed to HLS (H.264 + AAC) that old iOS plays natively."""
import base64, hashlib, html, json, os, re, sys, threading, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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


class Store:
    """Profiles on disk: tube-data/profiles.json (order) + tube-data/users/<id>.json (one file per profile).
    In memory: {'users': {id: {name, color, subs, hist, lists, saved, offline}}, 'order': [ids]}."""
    def __init__(self, data_dir):
        self.lock = threading.RLock()
        self.udir = os.path.join(data_dir, 'users')
        self.index = os.path.join(data_dir, 'profiles.json')
        self.dirty = set()
        os.makedirs(self.udir, exist_ok=True)
        old = os.path.join(data_dir, 'user.json')
        if os.path.exists(self.index):
            order = json.load(open(self.index)).get('order', [])
            users = {}
            for uid in order:
                try:
                    users[uid] = json.load(open(os.path.join(self.udir, uid + '.json')))
                except Exception as e:
                    print('profile', uid, 'unreadable:', e, file=sys.stderr)
            self.d = {'users': users, 'order': [u for u in order if u in users]}
            migrated = False
        else:
            try:
                d = json.load(open(old))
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

    @staticmethod
    def _write(path, obj):
        tmp = path + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(obj, f, ensure_ascii=False)
        os.replace(tmp, path)

    def save_index(self):
        with self.lock:
            self._write(self.index, {'order': self.d['order']})

    def save(self, uid=None):
        """Write one profile (default: the profile of the current request) right away."""
        with self.lock:
            uid = uid or getattr(REQ, 'uid', None)
            if uid is None:
                return self.save_all()
            if uid in self.d['users']:
                self._write(os.path.join(self.udir, uid + '.json'), self.d['users'][uid])
            self.dirty.discard(uid)

    def save_all(self):
        with self.lock:
            for uid in list(self.d['users']):
                self.save(uid)
            self.save_index()

    def mark(self, uid=None):
        """Changed, but can wait: written by flush() within a minute (playback positions)."""
        self.dirty.add(uid or REQ.uid)

    def flush(self):
        with self.lock:
            for uid in list(self.dirty):
                self.save(uid)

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


def avatar(s, uid, size=30):
    u = db.d['users'][uid]
    n = uname(s, uid)
    return ('<span class="pav" style="background:%s;width:%dpx;height:%dpx;line-height:%dpx;font-size:%dpx"><i>%s</i></span>' % (
        esc(u.get('color', COLORS[0])), size, size, size, int(size * .5), esc(n[:1].upper())))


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


# ================================================================ HTML pieces
ICON = {'home': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 11l9-8 9 8"/><path d="M5 10v10h5v-6h4v6h5V10"/></svg>', 'subs': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="13" rx="2"/><path d="M10 9l5 2.5-5 2.5z" fill="currentColor"/><path d="M7 21h10"/></svg>', 'library': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6h11M4 11h11M4 16h7"/><path d="M16 14l5 3-5 3z" fill="currentColor"/></svg>', 'settings': '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>'}
SVG_BACK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" width="26" height="26"><path d="M15 4l-8 8 8 8"/></svg>'
SVG_SEARCH = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>'


SVG_ACT = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 3a9 9 0 1 0 9 9" /><path d="M12 8v5l3 2"/></svg>'
SVG_SAVED = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11M7 10l5 5 5-5M5 20h14"/></svg>'
SVG_CACHED = '<svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M13 2L4 14h7l-1 8 9-12h-7z"/></svg>'


def card(s, v, row=False):
    if v['type'] == 'channel':
        return ('<a class="card ch" href="%schannel/%s"><span class="av"><img src="%s" alt=""></span>'
                '<b>%s</b><small>%s<br>%s</small></a>') % (P, esc(v['id']), esc(img(v.get('thumb'))), esc(v['title']),
                                                          esc(v.get('handle')), esc(v.get('subs')))
    if v['type'] == 'playlist':
        href = '%splaylist?list=%s' % (P, esc(v['id']))
        th = img(v.get('thumb')) or (P + 'vi/%s/mq' % v['first'] if v.get('first') else '')
        return ('<div class="card"><a class="th" href="%s"><img src="%s" alt="" loading="lazy">'
                '<span class="pl">&#8801; %s</span></a><a class="t" href="%s">%s</a><small>%s</small></div>') % (
            href, esc(th), esc(v.get('count')), href, esc(v['title']), esc(v.get('ch')))
    href = '%swatch?v=%s' % (P, esc(v['id']))
    if v.get('list'):
        href += '&amp;list=' + esc(v['list'])
    pr = progress(v['id'])
    dur = v.get('dur') or ''
    badge = '<span class="dur live">%s</span>' % T(s, 'live') if v.get('live') else \
        ('<span class="dur">%s</span>' % esc(dur) if dur else '')
    cset, sset = stream.local_sets()
    marks = ''.join(m for m in (
        '<i class="mk sv" title="%s">%s</i>' % (T(s, 'offline_on'), SVG_SAVED) if v['id'] in sset else '',
        '<i class="mk ca" title="%s">%s</i>' % (T(s, 'b_cached'), SVG_CACHED) if v['id'] in cset else ''))
    if marks:
        badge += '<span class="mks">%s</span>' % marks
    meta = ' · '.join(x for x in (v.get('views'), v.get('when')) if x)
    chl = ('<a class="c" href="%schannel/%s">%s</a>' % (P, esc(v['cid']), esc(v['ch'])) if v.get('cid') and v.get('ch')
           else ('<span class="c">%s</span>' % esc(v['ch']) if v.get('ch') else ''))
    rm = v.get('_rm', '')
    return ('<div class="card%s%s"><a class="th" href="%s"><img src="%svi/%s/mq" alt="" loading="lazy">%s%s</a>'
            '<a class="t" href="%s">%s</a><small>%s%s%s</small>%s</div>') % (
        ' row' if row else '', ' short' if v.get('short') else '', href, P, esc(v['id']), badge,
        '<i class="pg"><i style="width:%d%%"></i></i>' % pr if pr else '', href, esc(v['title']), chl,
        '<br>' if chl and meta else '', esc(meta), rm)


def grid(s, its, more=None, cls='grid'):
    if not its and not more:
        return '<p class="muted pad">%s</p>' % T(s, 'empty')
    h = ''.join(card(s, v) for v in its)
    return '<div class="%s">%s%s</div>' % (cls, h, more_btn(s, more) if more else '')


def more_btn(s, url):
    return '<a class="more" href="%s" data-u="%s">%s</a>' % (esc(url), esc(url + ('&' if '?' in url else '?') + 'frag=1'),
                                                           T(s, 'more'))


CSS = r'''
*{-webkit-box-sizing:border-box;box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;font:15px/1.35 -apple-system,"Helvetica Neue",Helvetica,Arial,sans-serif;background:#0f0f0f;color:#f1f1f1}
body.light{background:#fff;color:#0f0f0f}
a{color:inherit;text-decoration:none}
.muted,small{color:#aaa}.light .muted,.light small{color:#606060}
.pad{padding:12px}
#hd{position:-webkit-sticky;position:sticky;top:0;z-index:10;background:#0f0f0f;border-bottom:1px solid #272727;padding:6px 8px;white-space:nowrap;display:-webkit-box;display:-webkit-flex;display:flex;-webkit-box-align:center;-webkit-align-items:center;align-items:center}
.light #hd{background:#fff;border-color:#e5e5e5}
html.sa #hd{padding-top:26px}
#bk{display:block;padding:4px 8px 4px 0;-webkit-flex-shrink:0;flex-shrink:0}
#hd svg{display:inline-block;vertical-align:middle}
#sf button svg{vertical-align:baseline}
#hd .logo{display:block;font-weight:bold;font-size:18px;line-height:26px;padding:0 8px 0 2px;-webkit-flex-shrink:0;flex-shrink:0}
#hd .logo b{display:inline-block;background:#f00;color:#fff;border-radius:6px;padding:0 6px;margin-right:3px;font-size:13px;line-height:20px;vertical-align:2px}
#sf{display:block;position:relative;-webkit-box-flex:1;-webkit-flex:1 1 auto;flex:1 1 auto;min-width:0;max-width:640px;margin-right:auto}
#sf input{width:100%;font-size:15px;padding:7px 36px 7px 14px;border-radius:18px;border:1px solid #303030;background:#121212;color:inherit;-webkit-appearance:none}
.light #sf input{background:#fff;border-color:#ccc}
#sf button{position:absolute;right:4px;top:3px;background:none;border:0;color:#aaa;padding:4px 8px;font-size:13.33px}
#sg{display:none;position:absolute;left:0;right:0;top:100%;background:#212121;border-radius:8px;margin-top:4px;overflow:hidden;z-index:20}
.light #sg{background:#fff;box-shadow:0 2px 10px rgba(0,0,0,.25)}
#sg a{display:block;padding:9px 12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#nav{display:block;-webkit-flex-shrink:0;flex-shrink:0;margin-left:6px}
#nav a{display:inline-block;padding:6px 8px;font-size:13px;border-radius:16px}
.chstrip{white-space:nowrap;overflow-x:auto;-webkit-overflow-scrolling:touch;padding:0 6px 4px;font-size:0}
.chstrip a{display:inline-block;vertical-align:top;width:84px;padding:4px;text-align:center;font-size:12px;white-space:normal}
.chstrip img,.chstrip i{display:block;width:60px;height:60px;border-radius:50%;margin:0 auto 4px;background:#222}
.chstrip i{font-style:normal;font-size:34px;line-height:56px;background:#272727}.light .chstrip i{background:#eee}
.chstrip span{display:block;max-height:2.6em;overflow:hidden;line-height:1.3em}
.chl{overflow:hidden}.chl img{width:40px;height:40px;border-radius:50%;vertical-align:middle;margin-right:8px}
.chl .btn{float:right;font-size:12px;margin-top:4px}
.plbox{background:#1f1f1f;border-radius:12px;padding:2px 10px 8px;margin:10px 0}.light .plbox{background:#f2f2f2}
.plbox h3 a{color:inherit}
.plbox h3 .plsv{float:right;background:#3a3a3a;font-size:12px;padding:4px 10px;margin:2px 0 0 8px;font-weight:600}
.plbox .card.row{padding:3px 4px;font-size:13px;border-radius:8px}
.plbox .card.row .th{width:34%;padding-top:19.1%;margin-right:8px;border-radius:6px}
.plbox .card.row .t{font-size:13px;line-height:1.25em;max-height:2.5em;margin:0 0 1px}
.plbox .card.row small{font-size:11.5px;line-height:1.3;max-height:2.6em}
.plbox .card.row .dur{font-size:11px;padding:0 3px;right:3px;bottom:3px}
.plbox .cur{background:#3a3a3a!important}.light .plbox .cur{background:#ddd!important}
.card.row small,.card.row .t{overflow:hidden}
.pav{display:inline-block;border-radius:50%;color:#fff;text-align:center;font-weight:bold;vertical-align:middle}
.pav i{font-style:normal}
/* centre the letter by its real cap height: phone fonts (Samsung and others) sit higher on line-height than desktop ones;
   older browsers (the iPad) keep the line-height centring */
@supports (text-box:trim-both cap alphabetic){.pav{display:-webkit-inline-flex;display:inline-flex;-webkit-align-items:center;align-items:center;-webkit-justify-content:center;justify-content:center}
.pav i{display:block;line-height:1;text-box:trim-both cap alphabetic}}
#act{display:block;position:relative;-webkit-flex-shrink:0;flex-shrink:0;margin-left:4px;padding:5px;line-height:0;color:#3ea6ff;border-radius:50%}
#act.off{display:none}
#act svg{-webkit-animation:spin 1.6s linear infinite;animation:spin 1.6s linear infinite}
@-webkit-keyframes spin{from{-webkit-transform:rotate(0)}to{-webkit-transform:rotate(360deg)}}
@keyframes spin{from{transform:rotate(0)}to{transform:rotate(360deg)}}
#actn{position:absolute;right:0;top:0;min-width:15px;height:15px;line-height:15px;border-radius:8px;background:#1a73e8;color:#fff;font-size:10px;text-align:center;padding:0 3px}
#actp{position:fixed;top:52px;right:8px;width:380px;z-index:30;background:#212121;border-radius:12px;box-shadow:0 6px 24px rgba(0,0,0,.6);padding:10px 12px;font-size:14px;max-height:75vh;overflow-y:auto;-webkit-overflow-scrolling:touch;white-space:normal}
.light #actp{background:#fff;box-shadow:0 6px 24px rgba(0,0,0,.25)}
#actp h4{margin:0 0 6px;font-size:15px}
#actp .x{float:right;font-size:22px;line-height:18px;padding:0 4px;color:inherit}
#actp .ar{display:-webkit-box;display:-webkit-flex;display:flex;padding:8px 0;border-top:1px solid #333}.light #actp .ar{border-color:#e5e5e5}
#actp .ar img{width:96px;height:54px;object-fit:cover;border-radius:6px;margin-right:10px;background:#333;display:block}
#actp .ab{-webkit-box-flex:1;-webkit-flex:1;flex:1;min-width:0}
#actp .ab a{color:inherit;font-weight:600;display:block;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
#actp small{display:block;color:#aaa;font-size:12px;line-height:1.35}.light #actp small{color:#606060}
#actp .pb{display:block;height:4px;background:#444;border-radius:2px;margin-top:5px;overflow:hidden}
#actp .pb i{display:block;height:4px;background:#3ea6ff}
#actp .pb i.j{background:#f9a825}
#actp .st{color:#aaa;font-size:20px;padding:0 0 0 8px;line-height:20px}
@media (max-width:420px){#actp{left:6px;right:6px;width:auto}}
#who{display:block;-webkit-flex-shrink:0;flex-shrink:0;margin-left:6px;line-height:0}
.whos{text-align:center;padding:30px 10px}
.whos a.pf{display:inline-block;vertical-align:top;width:120px;margin:12px;color:inherit}
.whos a.pf b{display:block;margin-top:8px;font-weight:normal;font-size:16px}
.whos .pf.on .pav{box-shadow:0 0 0 3px #fff}.light .whos .pf.on .pav{box-shadow:0 0 0 3px #0f0f0f}
.pform{max-width:520px;margin:0 auto;text-align:left}
.pform .row{padding:10px 0;border-bottom:1px solid #272727}.light .pform .row{border-color:#e5e5e5}
.pform input[type=text]{width:55%}
#nav a.on{background:#272727}.light #nav a.on{background:#eee}
#nav a i{font-style:normal;display:inline-block;vertical-align:middle;margin-right:4px;line-height:0}
#nav a span{vertical-align:middle}
@media (max-width:760px){#nav a span{display:none}#nav a{padding:6px 7px}#nav a i{margin-right:0}}
@media (max-width:480px){#hd .logo span{display:none}#hd{padding:6px 10px 6px 6px}#nav{margin-left:4px}#nav a{padding:6px 5px}#hd .logo{padding-right:6px}#who{margin-left:8px}}
@media (max-width:360px){#hd .logo{display:none}#nav a{padding:6px 3px}}
h2{font-size:18px;margin:16px 12px 8px}
h2 a.all{float:right;font-size:14px;font-weight:normal;color:#3ea6ff}
.grid{padding:0 6px;font-size:0}
.card{display:inline-block;vertical-align:top;width:25%;padding:6px;font-size:14px;position:relative}
@media (max-width:1100px){.card{width:33.33%}}
@media (max-width:760px){.card{width:50%}}
@media (max-width:420px){.card{width:100%}}
.card .th{display:block;position:relative;padding-top:56.25%;background:#222;border-radius:10px;overflow:hidden}
.light .card .th{background:#ddd}
.card .th img{position:absolute;left:0;top:0;width:100%;height:100%;object-fit:cover}
.card.short .th{padding-top:56.25%}
.card .t{display:block;font-weight:600;margin:6px 0 2px;max-height:2.7em;overflow:hidden;line-height:1.35em}
.card small{display:block;font-size:12.5px;line-height:1.4}
.card .c:hover{text-decoration:underline}
.dur,.pl{position:absolute;right:5px;bottom:5px;background:rgba(0,0,0,.8);color:#fff;font-size:12px;padding:1px 4px;border-radius:4px;font-weight:600}
.dur.live{background:#c00}
.mks{position:absolute;left:5px;top:5px;line-height:0}
.mk{display:inline-block;width:22px;height:22px;border-radius:50%;margin-right:3px;color:#fff;text-align:center;box-shadow:0 1px 3px rgba(0,0,0,.5)}
.mk svg{margin-top:4px}
.mk.sv{background:#2e9d4f}
.mk.ca{background:#1a73e8}
.plbox .card.row .mks{left:3px;top:3px}
.plbox .card.row .mk{width:16px;height:16px;margin-right:2px}
.plbox .card.row .mk svg{width:10px;height:10px;margin-top:3px}
.pg{position:absolute;left:0;right:0;bottom:0;height:4px;background:rgba(255,255,255,.35)}
.pg i{display:block;height:4px;background:#f00}
.card.ch{text-align:center}
.card.ch .av{display:block;width:60%;max-width:140px;margin:6px auto;border-radius:50%;overflow:hidden;background:#222}
.card.ch .av img{display:block;width:100%}
.card.ch b{display:block}
.card .rm{position:absolute;top:10px;right:10px;background:rgba(0,0,0,.75);color:#fff;border:0;border-radius:50%;width:28px;height:28px;font-size:16px;line-height:28px;padding:0;text-align:center}
.hrow{white-space:nowrap;overflow-x:auto;-webkit-overflow-scrolling:touch;padding:0 6px;font-size:0}
.hrow .card{width:260px;white-space:normal}
.more{display:block;margin:8px auto 16px;width:200px;text-align:center;padding:9px;border-radius:18px;background:#272727;font-size:14px}
.light .more{background:#eee}
.btn{display:inline-block;padding:8px 14px;border-radius:18px;background:#272727;border:0;color:inherit;font-size:14px;font-family:inherit;margin:3px 4px 3px 0;vertical-align:middle;cursor:pointer}
.light .btn{background:#f0f0f0}
.light .plbox h3 .plsv{background:#e0e0e0}
.btn.red{background:#f1f1f1;color:#0f0f0f}.light .btn.red{background:#0f0f0f;color:#fff}
.btn.on{background:#3a3a3a;color:#aaa}.light .btn.on{background:#e5e5e5;color:#606060}
select.btn{-webkit-appearance:none;padding-right:14px}
.chips{padding:8px 12px;white-space:nowrap;overflow-x:auto;-webkit-overflow-scrolling:touch}
.chips a{display:inline-block;padding:6px 12px;margin:0 6px 6px 0;border-radius:8px;background:#272727;font-size:14px}
.light .chips a{background:#f0f0f0}
.chips a.on{background:#f1f1f1;color:#0f0f0f}.light .chips a.on{background:#0f0f0f;color:#fff}
/* channel */
.banner{height:0;padding-top:16%;background-size:cover;background-position:center}
.chead{padding:12px;overflow:hidden}
.chead img{float:left;width:88px;height:88px;border-radius:50%;margin-right:14px}
.chead h1{font-size:22px;margin:4px 0}
.chead .d{clear:both;padding-top:10px;white-space:pre-wrap;word-wrap:break-word}
/* watch */
#wt{overflow:hidden}
#main{float:left;width:66%;padding:12px}
#side{float:left;width:34%;padding:12px 12px 12px 0}
@media (max-width:900px),(orientation:portrait){#main,#side{float:none;width:auto;padding:0}#side{padding:0 6px}}
#pw{position:relative;background:#000;width:100%}
#pw video{display:block;width:100%;max-height:78vh;background:#000}
@media (max-width:900px),(orientation:portrait){#pw video{max-height:62vh}}
#pwait{display:none;position:absolute;left:50%;top:38%;width:300px;margin-left:-150px;text-align:center;color:#fff;padding:10px 12px;background:rgba(0,0,0,.75);border-radius:10px;font-size:14px;pointer-events:none}
#pwait b{display:block;font-size:16px;margin-bottom:2px}
#pmsg{display:none;position:absolute;left:50%;top:40%;width:260px;margin-left:-130px;text-align:center;color:#fff;padding:10px;background:rgba(0,0,0,.7);border-radius:10px}
#info{padding:0 12px}
@media (min-width:901px) and (orientation:landscape){#info{padding:0}}
#info h1{font-size:19px;margin:10px 0 4px}
.ctl{margin:8px 0}
.chrow{overflow:hidden;margin:8px 0}
.chrow img{float:left;width:40px;height:40px;border-radius:50%;margin-right:10px}
.chrow .n{display:inline-block;vertical-align:middle;margin-right:10px}
.chrow .n small{display:block}
.box{background:#272727;border-radius:12px;padding:10px 12px;margin:10px 0;word-wrap:break-word}
.light .box{background:#f2f2f2}
.box .d{white-space:pre-wrap;max-height:5.6em;overflow:hidden}
.box.open .d{max-height:none}
.box a,.cm a{color:#3ea6ff}
.chap a{display:block;padding:5px 0;color:inherit}
.chap a b{color:#3ea6ff;font-weight:normal;display:inline-block;min-width:64px}
#side .card,#info .card.row{width:100%;padding:4px 0}
.card.row{overflow:hidden}
.card.row .th{float:left;width:42%;padding-top:23.6%;margin-right:8px}
.card.row .t{margin-top:0}
#side h3,#info h3{font-size:16px;margin:12px 0 6px}
.qsel .card.row{background:none}
.qsel .cur{background:#272727;border-radius:10px}.light .qsel .cur{background:#eee}
.cm{overflow:hidden;margin:12px 0}
.cm img{float:left;width:36px;height:36px;border-radius:50%;margin-right:10px}
.cm .b{overflow:hidden}
.cm .x{white-space:pre-wrap;word-wrap:break-word;margin:2px 0}
.cm .r{margin-left:46px}
.cm .rb{color:#3ea6ff;font-size:13px}
.pin{font-size:12px;color:#aaa}
form.set{padding:4px 12px}
form.set label{display:block;margin:12px 0 4px;font-weight:600}
textarea{width:100%;height:140px;font:13px monospace;background:#121212;color:inherit;border:1px solid #333;border-radius:8px;padding:8px}
.light textarea{background:#fff;border-color:#ccc}
input[type=text]{font-size:16px;padding:7px 10px;border-radius:8px;border:1px solid #444;background:#121212;color:inherit}
.light input[type=text]{background:#fff;border-color:#ccc}
.lrow{display:block;padding:10px 12px;border-bottom:1px solid #272727}
.light .lrow{border-color:#eee}
.lrow small{float:right}
'''

JS = r'''
(function(){
var D=window.D||{};
function $(id){return document.getElementById(id)}
function xhr(m,u,data,cb){var x=new XMLHttpRequest();x.open(m,u,true);
 if(data)x.setRequestHeader('Content-Type','application/x-www-form-urlencoded');
 x.onreadystatechange=function(){if(x.readyState==4&&cb)cb(x.status,x.responseText)};x.send(data||null);return x}
function enc(o){var a=[];for(var k in o)a.push(k+'='+encodeURIComponent(o[k]));return a.join('&')}
function closest(el,cls){while(el&&el!==document){if((' '+el.className+' ').indexOf(' '+cls+' ')>=0)return el;el=el.parentNode}return null}
window.T$={xhr:xhr,enc:enc};
/* standalone (home screen) mode: keep navigation inside the app */
if(window.navigator.standalone){document.documentElement.className+=' sa';
 document.addEventListener('click',function(e){var a=e.target;while(a&&a.nodeName!='A')a=a.parentNode;
  if(a&&a.href&&!a.getAttribute('target')&&a.getAttribute('href').charAt(0)!='#'&&!a.getAttribute('data-u')&&a.className.indexOf('ts')<0&&!e.defaultPrevented){e.preventDefault();location.href=a.href}},false)}
/* load more */
document.addEventListener('click',function(e){var a=e.target;
 if(a.className=='more'&&a.getAttribute('data-u')){e.preventDefault();var u=a.getAttribute('data-u');a.innerHTML='…';
  xhr('GET',u,null,function(st,t){if(st!=200){a.innerHTML='!';return}var d=document.createElement('div');d.innerHTML=t;
   var p=a.parentNode;while(d.firstChild)p.insertBefore(d.firstChild,a);p.removeChild(a)})}
 /* toggles: subscribe, lists */
 var b=closest(e.target,'tg');if(b){e.preventDefault();var on=b.className.indexOf(' on')<0;
  var data=JSON.parse(b.getAttribute('data-p'));data.on=on?1:0;
  xhr('POST',D.P+'api/'+b.getAttribute('data-a'),enc(data),function(st){if(st==200){
   if(on){b.className+=' on'}else{b.className=b.className.replace(' on','')}
   var l=b.getAttribute(on?'data-on':'data-off');if(l)b.innerHTML=l;
   if(b.getAttribute('data-gone')&&!on){var c=closest(b,'card');if(c)c.parentNode.removeChild(c)}}})}
 var r=closest(e.target,'rm');if(r){e.preventDefault();xhr('POST',D.P+'api/'+r.getAttribute('data-a'),r.getAttribute('data-p'),function(st){
   if(st==200){var c=closest(r,'card')||closest(r,'lrow');if(c)c.parentNode.removeChild(c)}})}
},false);
/* search suggestions */
var q=$('q'),sg=$('sg'),st;
if(q&&sg){q.addEventListener('input',function(){clearTimeout(st);var v=q.value;
 if(!v){sg.style.display='none';return}
 st=setTimeout(function(){xhr('GET',D.P+'api/sugg?q='+encodeURIComponent(v),null,function(s,t){
  var a=[];try{a=JSON.parse(t)}catch(e){}var h='';
  for(var i=0;i<a.length;i++)h+='<a href="'+D.P+'search?q='+encodeURIComponent(a[i])+'">'+a[i].replace(/&/g,'&amp;').replace(/</g,'&lt;')+'</a>';
  sg.innerHTML=h;sg.style.display=h?'block':'none'})},250)},false);
 q.addEventListener('blur',function(){setTimeout(function(){sg.style.display='none'},300)},false)}
/* background activity indicator and panel */
var act=$('act'),actp=null,actT=null;
function actPoll(){clearTimeout(actT);
 if(document.hidden){actT=setTimeout(actPoll,5000);return}
 xhr('GET',D.P+'api/activity',null,function(s,t){var r=null;try{r=JSON.parse(t)}catch(e){}
  if(r){act.className=r.n?'':'off';$('actn').innerHTML=r.n||'';if(actp)actp.innerHTML=r.html}
  actT=setTimeout(actPoll,actp?2000:(r&&r.n?4000:20000))})}
if(act){act.addEventListener('click',function(e){e.preventDefault();e.stopPropagation();
  if(actp){actp.parentNode.removeChild(actp);actp=null;return}
  actp=document.createElement('div');actp.id='actp';actp.innerHTML='…';document.body.appendChild(actp);actPoll()},false);
 document.addEventListener('click',function(e){if(!actp)return;var n=e.target;
  if(n.className=='x'){e.preventDefault();actp.parentNode.removeChild(actp);actp=null;return}
  var st=closest(n,'st');if(st){e.preventDefault();if(confirm(st.getAttribute('title')+'?'))
   xhr('POST',D.P+'api/stopjob',st.getAttribute('data-p'),function(){actPoll()});return}
  while(n&&n!=actp)n=n.parentNode;if(!n){actp.parentNode.removeChild(actp);actp=null}},false);
 actT=setTimeout(actPoll,act.className=='off'?20000:4000)}
/* description expand */
document.addEventListener('click',function(e){var b=closest(e.target,'box');
 if(b&&b.className.indexOf('open')<0&&e.target.nodeName!='A'){b.className+=' open'}},false);
})();
'''

YTPL_JS = r'''
(function(){var X=window.T$.xhr;X('GET',D.P+'api/ytpl?v='+D.id,null,function(s,t){var a=[];try{a=JSON.parse(t)}catch(e){}
 var sel=document.getElementById('addl'),nw=sel&&sel.querySelector('option[value=_new]');
 for(var i=0;i<a.length;i++){var p=a[i];
  if(p.id=='WL'){var b=document.querySelector('.tg[data-p*="\\"wl\\""]');if(b&&p.on&&b.className.indexOf(' on')<0){b.className+=' on';b.innerHTML=b.getAttribute('data-on')}continue}
  if(!sel)continue;var o=document.createElement('option');o.value='yt:'+p.id;o.text=(p.on?'\u2713 ':'')+p.title;o.setAttribute('data-on',p.on?'1':'0');sel.insertBefore(o,nw)}})})();
'''

PLAYER_JS = r'''
(function(){
var D=window.D,v=document.getElementById('v'),msg=document.getElementById('pmsg');
if(!v)return;
var X=window.T$.xhr,E=window.T$.enc,want=D.pos>5?D.pos:0,applied=false,lastSave=0,errs=0,wantPlay=false,gen=0;
var IOS=/iP(ad|hone|od)/.test(navigator.userAgent);
/* Browsers without native HLS (Firefox) play through hls.js (Media Source Extensions), loaded only when needed. */
var NOHLS=!IOS&&!v.canPlayType('application/vnd.apple.mpegurl')&&!!(window.MediaSource||window.ManagedMediaSource),hls=null,hlsQ=null;
function useHls(cb){if(window.Hls)return cb();if(hlsQ){hlsQ.push(cb);return}hlsQ=[cb];
 var sc=document.createElement('script');sc.src=D.P+'hls.min.js';sc.onload=function(){var q=hlsQ;hlsQ=[];for(var i=0;i<q.length;i++)q[i]()};
 sc.onerror=function(){hlsQ=null;msg.innerHTML=D.t.err;msg.style.display='block'};document.head.appendChild(sc)}
function detach(){if(hls){try{hls.destroy()}catch(e){}hls=null}}
function attach(src,play){detach();
 if(!NOHLS||!/\.m3u8/.test(src)){v.src=src;v.load();if(play){var p=v.play();if(p&&p.catch)p.catch(function(){})}return}
 var g=gen;useHls(function(){if(g!=gen||!window.Hls||!Hls.isSupported()){if(g==gen){v.src=src;v.load()}return}
  /* the server may hold a segment request for up to 100 s while it downloads that part */
  var pol={default:{maxTimeToFirstByteMs:110000,maxLoadTimeMs:180000,timeoutRetry:{maxNumRetry:2,retryDelayMs:1000,maxRetryDelayMs:4000},
   errorRetry:{maxNumRetry:6,retryDelayMs:1000,maxRetryDelayMs:8000}}};
  var h=hls=new Hls({startPosition:want>0?want:-1,enableCEA708Captions:false,renderTextTracksNatively:true,maxBufferLength:30,
   fragLoadPolicy:pol,playlistLoadPolicy:pol,manifestLoadPolicy:pol});
  h.on(Hls.Events.ERROR,function(ev,d){if(!d.fatal||h!=hls)return;
   if(d.type==Hls.ErrorTypes.MEDIA_ERROR&&!h._rec){h._rec=1;h.recoverMediaError();return}
   onErr()});
  h.loadSource(src);h.attachMedia(v);
  if(play){var p=v.play();if(p&&p.catch)p.catch(function(){})}})}
/* Set the stream. iOS: right away (Safari waits for the playlist, and play() must run inside the tap).
   Other browsers give up on a slow playlist after ~3 s, so wait until the server says it is ready. */
function setSrc(src,t,play){want=t||0;applied=false;errs=0;v.setAttribute('data-src',src);
 if(IOS){v.src=src;v.load();if(play)v.play();return}
 if(D.live){++gen;attach(src,play);return}
 var g=++gen;detach();v.removeAttribute('src');try{v.load()}catch(e){}msg.innerHTML=D.t.prep;msg.style.display='block';wantPlay=wantPlay||play;
 X('GET',D.P+'api/ready?'+E({v:D.id,q:D.q}),null,function(s,txt){if(g!=gen)return;var j={};try{j=JSON.parse(txt)}catch(e){}
  if(!j.ok){msg.innerHTML=D.t.err+'<br><small>'+(j.err||'').replace(/</g,'&lt;')+'</small>';return}
  msg.style.display='none';attach(src,wantPlay)})}
msg.onclick=function(){wantPlay=true};
/* waiting indicator: seeking into a part the server has not downloaded yet can take a while */
var pw=document.getElementById('pwait'),wT=null,pT=null,target=0,busy=false;
function fmt(t){t=Math.floor(t);var h=Math.floor(t/3600),m=Math.floor(t/60)%60,s=t%60;return (h?h+':'+(m<10?'0':''):'')+m+':'+(s<10?'0':'')+s}
function poll(){clearTimeout(pT);if(!busy)return;
 X('GET',D.P+'api/status?'+E({v:D.id,q:D.q}),null,function(st,t){if(!busy)return;var j={};try{j=JSON.parse(t)}catch(e){}
  if(j.jump_from!=null&&target>=j.jump_from-1)
   pw.innerHTML='<b>'+(target>j.jump_t+1?D.t.jump:D.t.loading)+'</b>';
  else if(j.state=='running'&&j.dur&&target>j.ready_t+1)
   pw.innerHTML='<b>'+D.t.dlsrv+'</b>'+fmt(j.ready_t)+' / '+fmt(j.dur)+' &middot; '+D.t.dlto+' '+fmt(target)+' ('+Math.floor(100*j.ready_t/j.dur)+'%)';
  else pw.innerHTML='<b>'+D.t.loading+'</b>';
  pT=setTimeout(poll,1500)})}
function waitOn(){if(D.live)return;target=v.currentTime||target;if(busy)return;busy=true;clearTimeout(wT);
 wT=setTimeout(function(){if(busy){pw.innerHTML='<b>'+D.t.loading+'</b>';pw.style.display='block';poll()}},700)}
function waitOff(){busy=false;clearTimeout(wT);clearTimeout(pT);pw.style.display='none'}
v.addEventListener('seeking',function(){target=v.currentTime;waitOn()},false);
v.addEventListener('waiting',waitOn,false);
['playing','seeked','pause','error','ended','canplay'].forEach(function(n){v.addEventListener(n,function(){if((n=='seeked'||n=='canplay')&&(v.readyState<3||v.seeking))return;waitOff()},false)});
v.addEventListener('timeupdate',function(){if(busy&&!v.seeking&&v.readyState>=3)waitOff()},false);
function seekable(){try{var s=v.seekable;return s&&s.length?s.end(s.length-1):0}catch(e){return 0}}
function apply(){if(applied)return;var end=seekable();
 if(want<=0){if(end>0&&v.currentTime>8&&!D.live){try{v.currentTime=0}catch(e){}}applied=end>0;return}
 if(end>=want+1||v.duration&&isFinite(v.duration)&&v.duration>=want){try{v.currentTime=want;applied=true}catch(e){}}}
['loadedmetadata','durationchange','progress','playing','timeupdate','canplay'].forEach(function(n){v.addEventListener(n,apply,false)});
function save(force){var t=v.currentTime||0,now=+new Date;if(!force&&now-lastSave<10000)return;lastSave=now;
 if(t<1||D.live)return;var dur=isFinite(v.duration)?v.duration:(D.len||0);
 X('POST',D.P+'api/pos',E({v:D.id,pos:Math.floor(t),len:Math.floor(D.len||dur||0),title:D.title,ch:D.ch,cid:D.cid,dur:D.dur||'',f:force?1:0}))}
v.addEventListener('timeupdate',function(){save(false)},false);
v.addEventListener('pause',function(){save(true)},false);
window.addEventListener('pagehide',function(){save(true)},false);
v.addEventListener('playing',function(){msg.style.display='none'},false);
v.addEventListener('waiting',function(){},false);
v.addEventListener('ratechange',function(){},false);
v.addEventListener('loadedmetadata',function(){if(D.sp&&D.sp!=1){try{v.playbackRate=+D.sp}catch(e){}}},false);
function onErr(){if(++errs>2)return;
 X('GET',D.P+'api/status?'+E({v:D.id,q:D.q}),null,function(s,t){var j={};try{j=JSON.parse(t)}catch(e){}
  if(j.state=='running'||j.state=='starting'){setTimeout(function(){reload(v.currentTime||want)},2000);return}
  msg.innerHTML=D.t.err+'<br><small>'+(j.err||'').replace(/</g,'&lt;')+'</small><br><a class="btn" href="#" id="rt">'+D.t.retry+'</a>';msg.style.display='block';
  document.getElementById('rt').onclick=function(e){e.preventDefault();msg.style.display='none';errs=0;reload(want)}})}
v.addEventListener('error',function(){if(!hls)onErr()},false);
function reload(t){setSrc(v.getAttribute('data-src').replace(/[?&]r=\d+$/,''),t,true)}
/* Desktop browsers: read the stream before play, so the resume position and its frame show right away
   (hls.js does this anyway). iOS keeps preload="none": the old iPad saves traffic and play() must come from the tap. */
if(!IOS)v.preload='auto';
if(!v.getAttribute('src'))setSrc(v.getAttribute('data-src'),want,false);
else if(NOHLS){var s0=v.getAttribute('src');v.removeAttribute('src');++gen;attach(s0,false)}   /* ready already: saved, cached, live */
else if(!IOS)v.load();
/* captions list arrives once the server has the stream info */
var cw=document.getElementById('cwrap');
if(cw)X('GET',D.P+'api/subs?v='+D.id,null,function(s,t){var a=[];try{a=JSON.parse(t)}catch(e){}if(!a.length)return;
 var h='<select class="btn" id="csel"><option value="">'+D.t.cc+'</option>';
 for(var i=0;i<a.length;i++)h+='<option value="'+a[i].l+'">'+a[i].name.replace(/</g,'&lt;')+(a[i].auto?' (auto)':'')+'</option>';
 cw.innerHTML=h+'</select>';cs=document.getElementById('csel');cs.onchange=ccs});
/* quality / speed / captions */
var qs=document.getElementById('qsel');if(qs)qs.onchange=function(){D.q=qs.value;
 X('POST',D.P+'api/set',E({q:qs.value}));var src=D.P+'hls/'+D.id+'/'+qs.value+'/index.m3u8';setSrc(src,v.currentTime||want,true)};
var ss=document.getElementById('ssel');if(ss)ss.onchange=function(){try{v.playbackRate=+ss.value}catch(e){}D.sp=ss.value;X('POST',D.P+'api/set',E({sp:ss.value}))};
var cs=document.getElementById('csel');function ccs(){var tr=v.textTracks||[];
 for(var i=0;i<tr.length;i++)tr[i].mode=(tr[i].language==cs.value)?'showing':'disabled';
 if(cs.value&&!document.getElementById('tr-'+cs.value)){var t=document.createElement('track');t.kind='subtitles';t.srclang=cs.value;t.id='tr-'+cs.value;
  t.src=D.P+'subs/'+D.id+'/'+cs.value+'.vtt';t.label=cs.options[cs.selectedIndex].text;v.appendChild(t);
  setTimeout(function(){var tr=v.textTracks;for(var i=0;i<tr.length;i++)tr[i].mode=(tr[i].language==cs.value)?'showing':'disabled'},300)}}
if(cs)cs.onchange=ccs;
/* timestamps and chapters */
document.addEventListener('click',function(e){var a=e.target;while(a&&a.nodeName!='A')a=a.parentNode;
 if(a&&a.getAttribute('data-t')!==null){e.preventDefault();var t=+a.getAttribute('data-t');
  try{v.currentTime=t}catch(x){want=t;applied=false}v.play();window.scrollTo(0,0)}},false);
/* autoplay: next video in the same <video> element (iOS allows play() after the first user tap) */
var ap=document.getElementById('ap');if(ap)ap.onchange=function(){D.ap=ap.checked?'1':'0';X('POST',D.P+'api/set',E({ap:D.ap}))};
v.addEventListener('ended',function(){save(true);X('POST',D.P+'api/pos',E({v:D.id,pos:Math.floor(D.len||v.duration||0),len:Math.floor(D.len||v.duration||0),title:D.title,ch:D.ch,cid:D.cid,dur:D.dur||'',f:1}));
 if(D.ap!='1'||!D.next)return;
 X('GET',D.next,null,function(s,t){if(s!=200){location.href=D.next;return}
  var d=document.createElement('div');d.innerHTML=t.replace(/^[\s\S]*?<body[^>]*>/,'').replace(/<\/body>[\s\S]*$/,'');
  var nd=d.querySelector('#pd');if(!nd){location.href=D.next;return}
  var nD=JSON.parse(nd.textContent||nd.innerHTML);
  ['info','side'].forEach(function(id){var a=document.getElementById(id),b=d.querySelector('#'+id);if(a&&b)a.innerHTML=b.innerHTML});
  var url=D.next;for(var k in nD)D[k]=nD[k];document.title=D.title;
  try{history.replaceState(null,'',url)}catch(x){}
  v.poster=D.poster;while(v.firstChild)v.removeChild(v.firstChild);
  setSrc(D.src,D.pos>5?D.pos:0,true);window.scrollTo(0,0);if(window.loadInpl)loadInpl();
  var q2=document.getElementById('qsel'),s2=document.getElementById('ssel'),c2=document.getElementById('csel'),a2=document.getElementById('ap');
  if(q2)q2.onchange=qs.onchange,qs=q2;if(s2)s2.onchange=ss.onchange,ss=s2;if(c2&&cs)c2.onchange=cs.onchange,cs=c2;if(a2&&ap)a2.onchange=ap.onchange,ap=a2;
  })},false);
})();
'''


def page(s, title, body, active='', extra_head='', data=None, scripts=''):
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
    nact = len(stream.activity())
    nav = ''.join('<a href="%s" class="%s"><i>%s</i><span>%s</span></a>' % (
        esc(href[k]), 'on' if k == active else '', ICON[k], T(s, k))
        for k in ('home', 'subs', 'library', 'settings'))
    return ('<!DOCTYPE html><html lang="%s"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="apple-mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">'
            '<meta name="apple-mobile-web-app-title" content="Tube">'
            '<link rel="apple-touch-icon" href="%sicon.png"><link rel="icon" href="%sfavicon.png">'
            '<title>%s</title><style>%s</style>%s</head><body class="%s">'
            '<div id="hd">%s<a class="logo" href="%s"><b>&#9654;</b><span>Tube</span></a>'
            '<form id="sf" action="%ssearch" autocomplete="off"><input id="q" name="q" type="search" placeholder="%s" value="%s">'
            '<button>' + SVG_SEARCH + '</button><div id="sg"></div></form><span id="nav">%s</span>'
            '<a id="act" href="#" class="%s" title="%s">' + SVG_ACT + '<b id="actn">%s</b></a>'
            '<a id="who" href="%swho" title="%s">%s</a></div>'
            '%s<script>window.D=%s;</script><script>%s</script>%s</body></html>') % (
        s['lg'], P, P, esc(title), CSS, extra_head, 'light' if s['th'] == 'light' else 'dark',
        '' if active == 'home' else '<a id="bk" href="%s" onclick="if(history.length>1){history.back();return false}">%s</a>' % (P, SVG_BACK),
        P, P,
        T(s, 'search'), esc(data.get('sq', '') if data else ''), nav, '' if nact else 'off', T(s, 'act'), nact or '',
        P, esc(uname(s, REQ.uid)), avatar(s, REQ.uid, 30), body, json.dumps(d, ensure_ascii=False).replace('</', '<\\/'),
        JS, scripts)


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
        return frag(''.join(card(s, v) for v in its) + (more_btn(s, more) if more else ''))
    extra = ''
    if bid in ('VLWL', 'VLLL') and its:
        extra = '<div class="pad"><a class="btn red" href="%swatch?v=%s&amp;list=%s">&#9654; %s</a></div>' % (
            P, its[0]['id'], bid[2:], T(s, 'playall'))
    return page(s, T(s, YT_FEEDS[bid]), '<h2>%s</h2>%s%s' % (T(s, YT_FEEDS[bid]), extra, grid(s, its, more)),
                'subs' if bid == 'FEsubscriptions' else ('home' if bid == 'FEwhat_to_watch' else 'library'))


def yt_section(s, bid, title_key, limit=12, row=False):
    its, cont = _safe(lambda: yt.feed(bid, None, *hlg(s)), ([], None))
    if bid in ('VLWL', 'VLLL'):
        for v in its:
            v['list'] = bid[2:]
    if not its:
        return ''
    head = '<h2>%s <a class="all" href="%syt/%s">%s</a></h2>' % (T(s, title_key), P, bid, T(s, 'all'))
    if row:
        return head + '<div class="hrow">%s</div>' % ''.join(card(s, v) for v in its[:limit])
    return head + grid(s, its[:limit])


def p_home(h, s, qs):
    body = []
    hist = sorted(U()['hist'].values(), key=lambda e: -e.get('ts', 0))
    cont = [dict(e, type='video') for e in hist if e.get('len') and 20 < e.get('pos', 0) < e['len'] - 30][:12]
    if cont:
        body.append('<h2>%s</h2><div class="hrow">%s</div>' % (T(s, 'cont'), ''.join(card(s, v) for v in cont)))
    ytrec = []
    chans = my_channels(s)
    if chans:
        body.append('<h2>%s <a class="all" href="%schannels">%s</a></h2>%s' % (T(s, 'subs'), P, T(s, 'allch'), ch_strip(s, chans, 30)))
    if acc():
        ytrec, rc = _safe(lambda: yt.feed('FEwhat_to_watch', None, *hlg(s)), ([], None))
        ytrec = [x for x in ytrec if x['type'] != 'channel']
        sec = yt_section(s, 'FEsubscriptions', 'newsubs', 12)
        if sec:
            body.append(sec)
        if ytrec:
            more = '%syt/FEwhat_to_watch?c=%s' % (P, urllib.parse.quote(rc)) if rc else None
            body.append('<h2>%s</h2>%s' % (T(s, 'rec'), grid(s, ytrec, more)))
    elif U()['subs']:
        fv, _ = sub_feed(s, 12)
        body.append('<h2>%s <a class="all" href="%sfeed">%s</a></h2>%s' % (T(s, 'newsubs'), P, T(s, 'all'), grid(s, fv)))
    rec = recommended(s) if hist and not ytrec else []
    if rec:
        body.append('<h2>%s</h2>%s' % (T(s, 'rec'), grid(s, rec)))
    chips = ''.join('<a href="%ssearch?q=%s">%s</a>' % (P, urllib.parse.quote(c), esc(c)) for c in T(s, 'chips').split('|'))
    if not body:
        body.append('<p class="pad muted">%s</p>' % T(s, 'welcome'))
    return page(s, 'Tube', '<div class="chips">%s</div>' % chips + ''.join(body), 'home')


def p_search(h, s, qs):
    q = qs.get('q', '').strip()
    if not q:
        return redirect(P)
    m = re.search(r'(?:youtube\.com/(?:watch\?v=|shorts/|live/|embed/)|youtu\.be/)([\w-]{11})', q)
    if m:
        return redirect(P + 'watch?v=' + m.group(1))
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
        return frag(''.join(card(s, v) for v in its) + (more_btn(s, more) if more else ''))
    chips = []
    for t, k in (('', 'all'), ('video', 'videos'), ('channel', 'channels'), ('playlist', 'playlists')):
        chips.append('<a class="%s" href="%ssearch?%s">%s</a>' % ('on' if typ == t else '', P,
                     esc(urllib.parse.urlencode({'q': q, 'type': t, 'sort': sort})), T(s, k)))
    chips.append(' ')
    for t, k in (('', 'relevance'), ('date', 'date'), ('views', 'views')):
        chips.append('<a class="%s" href="%ssearch?%s">%s</a>' % ('on' if sort == t else '', P,
                     esc(urllib.parse.urlencode({'q': q, 'type': typ, 'sort': t})), T(s, k)))
    sg = ('<p class="pad muted">%s: <a href="%ssearch?q=%s" style="color:#3ea6ff">%s</a></p>' % (
        T(s, 'did_you_mean'), P, urllib.parse.quote(sugg), esc(sugg))) if sugg else ''
    body = '<div class="chips">%s</div>%s%s' % (''.join(chips), sg,
                                               grid(s, its, more) if its else '<p class="pad muted">%s</p>' % T(s, 'nores'))
    return page(s, q + ' — Tube', body, '', data={'sq': q})


def sub_btn(s, cid, title, thumb, state=None):
    if state is not None:
        on = bool(state)
    elif acc():
        yt_subs(s)
        on = cid in _subc['ids']
    else:
        on = cid in U()['subs']
    return '<a href="#" class="btn red tg%s" data-a="sub" data-p="%s" data-on="%s" data-off="%s">%s</a>' % (
        ' on' if on else '', esc(json.dumps({'cid': cid, 'title': title, 'thumb': thumb})),
        esc(T(s, 'subscribed')), esc(T(s, 'subscribe')), T(s, 'subscribed' if on else 'subscribe'))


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
        return frag(''.join(card(s, v) for v in its) + (more_btn(s, more) if more else ''))
    head, its, cont = yt.channel(cid, 'videos' if tab == 'about' else tab, None, *hlg(s))
    for v in its:
        if v['type'] == 'video':
            v['ch'] = v.get('ch') or ''
        if v['type'] == 'playlist' and tab == 'playlists':
            v['ch'] = ''
    if cid in U()['subs'] and head.get('thumb') and not U()['subs'][cid].get('thumb'):
        U()['subs'][cid]['thumb'] = head['thumb']
        db.save()
    more = base + '&c=' + urllib.parse.quote(cont) if cont else None
    tabs = ''.join('<a class="%s" href="%schannel/%s?tab=%s">%s</a>' % ('on' if tab == t else '', P, cid, t, T(s, t if t != 'about' else 'about'))
                   for t in ('videos', 'shorts', 'streams', 'playlists', 'about'))
    banner = '<div class="banner" style="background-image:url(%s)"></div>' % esc(img(head['banner'])) if head.get('banner') else ''
    meta = ' · '.join(x for x in (head.get('handle'), head.get('subs'), head.get('videos')) if x)
    hd = ('%s<div class="chead"><img src="%s" alt=""><h1>%s</h1><div class="muted">%s</div><div style="margin-top:6px">%s</div>%s</div>') % (
        banner, esc(img(head['thumb'])), esc(head['title']), esc(meta), sub_btn(s, cid, head['title'], head.get('thumb', '')),
        '<div class="d">%s</div>' % linkify(head.get('desc', '')) if tab == 'about' else '')
    content = '' if tab == 'about' else grid(s, its, more)
    return page(s, head['title'] + ' — Tube', hd + '<div class="chips">%s</div>' % tabs + content, '')


def linkify(t):
    out, pos = [], 0
    for m in re.finditer(r'https?://[^\s<>"]+', t):
        out.append(esc(t[pos:m.start()]))
        out.append('<a href="%s" target="_blank" rel="noreferrer" style="color:#3ea6ff">%s</a>' % (esc(m.group(0)), esc(m.group(0))))
        pos = m.end()
    out.append(esc(t[pos:]))
    return ''.join(out)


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
        return frag(''.join(card(s, v) for v in its) + (more_btn(s, more) if more else ''))
    head, its, cont = yt.playlist(pid, None, *hlg(s))
    for v in its:
        v['list'] = pid
    more = base + '&c=' + urllib.parse.quote(cont) if cont else None
    saved = pid in U()['saved']
    first = its[0]['id'] if its else ''
    sv = '<a href="#" class="btn tg%s" data-a="savepl" data-p="%s" data-on="%s" data-off="%s">%s</a>' % (
        ' on' if saved else '', esc(json.dumps({'id': pid, 'title': head['title'], 'first': first, 'count': ' · '.join(head.get('meta') or [])})),
        esc(T(s, 'savedp')), esc(T(s, 'save')), T(s, 'savedp' if saved else 'save'))
    hd = '<div class="pad"><h1 style="font-size:22px;margin:4px 0">%s</h1><div class="muted">%s</div>%s<div style="margin-top:8px">%s%s</div></div>' % (
        esc(head['title']), esc(' · '.join(head.get('meta') or [])),
        '<div class="box" style="margin:8px 0"><div class="d">%s</div></div>' % linkify(head['desc']) if head.get('desc') else '',
        '<a class="btn red" href="%swatch?v=%s&amp;list=%s">&#9654; %s</a>' % (P, first, pid, T(s, 'playall')) if first else '', sv)
    return page(s, head['title'] + ' — Tube', hd + grid(s, its, more), '')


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
    hist_add({'id': vid, 'title': v['title'], 'ch': v['ch'], 'cid': v['cid']})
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
    # info block
    likes = U()['lists']['likes']['items']
    wl = U()['lists']['wl']['items']
    meta = vmeta({'id': vid, 'title': v['title'], 'ch': v['ch'], 'cid': v['cid']})
    in_l = lambda items: any(x['id'] == vid for x in items)

    def tgl(key, label, on_label=None):
        on = in_l(U()['lists'][key]['items'])
        if key == 'likes' and acc() and v.get('liked') is not None:
            on = v['liked']
        return '<a href="#" class="btn tg%s" data-a="list" data-p="%s" data-on="%s" data-off="%s">%s</a>' % (
            ' on' if on else '', esc(json.dumps(dict(meta, key=key))), esc(on_label or label), esc(label), on_label if on and on_label else label)
    my = [(k, L) for k, L in U()['lists'].items() if k not in ('wl', 'likes')]
    addsel = '<select class="btn" id="addl" onchange="var o=this,n=\'\',op=o.options[o.selectedIndex],on=op.getAttribute(\'data-on\')==\'1\'?0:1;if(!o.value)return;if(o.value==\'_new\'){n=prompt(\'%s\');if(!n){o.value=\'\';return}}T$.xhr(\'POST\',D.P+\'api/list\',T$.enc({key:o.value,name:n,on:on,id:D.id,title:D.title,ch:D.ch,cid:D.cid,dur:D.dur||\'\'}),function(st){if(st==200&&o.value!=\'_new\'){op.setAttribute(\'data-on\',on?\'1\':\'0\');op.text=(on?\'&#10003; \':\'\')+op.text.replace(/^\\u2713 /,\'\')}o.value=\'\'})"><option value="">%s</option>%s<option value="_new">+ %s</option></select>' % (
        T(s, 'name'), T(s, 'addto'), ''.join('<option value="%s">%s</option>' % (esc(k), esc(L['name'])) for k, L in my), T(s, 'newl'))
    try:
        info = yt._info_cache.get(vid)
    except Exception:
        info = None
    qopts = ''.join('<option value="%s"%s>%sp</option>' % (x, ' selected' if int(x) == q else '', x) for x in SPEC['q'][1])
    sopts = ''.join('<option value="%s"%s>%s×</option>' % (x, ' selected' if x == s['sp'] else '', x) for x in SPEC['sp'][1])
    copts = ''
    if info:
        for t in yt.subtitle_tracks(info, s['lg']):
            copts += '<option value="%s">%s%s</option>' % (esc(t['l']), esc(t['name']), ' (auto)' if t['auto'] else '')
    ctl = ('<div class="ctl"><select class="btn" id="qsel" title="%s">%s</select> <select class="btn" id="ssel" title="%s">%s</select> '
           '%s <label class="btn"><input type="checkbox" id="ap"%s> %s</label></div>') % (
        T(s, 'quality'), qopts, T(s, 'speed'), sopts,
        '<select class="btn" id="csel"><option value="">%s: %s</option>%s</select>' % (T(s, 'captions'), T(s, 'off'), copts) if copts else
        '<span id="cwrap"></span>', ' checked' if s['ap'] == '1' else '', T(s, 'autoplay'))
    stats = ' · '.join(x for x in (v['views'], v['date'] or v['ago']) if x)
    chap = ''
    if v['chapters']:
        chap = '<div class="box chap open"><b>%s</b>%s</div>' % (T(s, 'chapters'), ''.join(
            '<a href="#" class="ts" data-t="%d"><b>%s</b>%s</a>' % (c['t'], esc(c['time']), esc(c['title'])) for c in v['chapters']))
    comments = ''
    if v['ctoken']:
        cu = '%scomments?c=%s' % (P, urllib.parse.quote(v['ctoken']))
        comments = '<h3>%s %s</h3><div id="cms"><a class="more" href="%s" data-u="%s">%s</a></div>' % (
            T(s, 'comments'), esc(v['ccount']), esc(cu), esc(cu + '&frag=1'), T(s, 'showc'))
    info_html = ('<h1>%s</h1><div class="muted">%s%s</div>%s'
                 '<div class="chrow"><a href="%schannel/%s"><img src="%s" alt=""></a><a class="n" href="%schannel/%s"><b>%s</b><small>%s</small></a>%s</div>'
                 '<div>%s%s%s</div>'
                 '<div class="box"><div class="d">%s</div></div>%s%s') % (
        esc(v['title']), esc(stats), (' · &#128077; ' + esc(v['likes'])) if v['likes'] else '', ctl,
        P, esc(v['cid']), esc(img(v['chthumb'])), P, esc(v['cid']), esc(v['ch']), esc(v['subs']),
        sub_btn(s, v['cid'], v['ch'], v['chthumb'], v.get('subscribed') if acc() else None),
        tgl('likes', '&#128077; ' + T(s, 'like')), tgl('wl', '+ ' + T(s, 'wl')), addsel + dl_buttons(s, vid, v, q, saved),
        v['desc'], chap, comments)
    side = ''
    if queue:
        rows = []
        for x in queue:
            c = card(s, x, row=True)
            if x['id'] == vid:
                c = c.replace('class="card row', 'class="card row cur', 1)
            rows.append(c)
        side += '<h3>%s: %s</h3><div class="qsel" style="max-height:420px;overflow-y:auto;-webkit-overflow-scrolling:touch">%s</div>' % (
            T(s, 'queue'), esc(qtitle), ''.join(rows))
    if not queue and v.get('cid') and not v.get('live'):
        side += '<div id="inpl"></div>'
        plpool.submit(bind(lambda: _safe(lambda: channel_playlists_index(v['cid'], *hlg(s)), None)))
    rel = v['related']
    rmore = '%srelated?c=%s' % (P, urllib.parse.quote(v['rcont'])) if v.get('rcont') else None
    side += '<h3>%s</h3>%s%s' % (T(s, 'related'), ''.join(card(s, x, row=True) for x in rel), more_btn(s, rmore) if rmore else '')
    data = {'id': vid, 'title': v['title'], 'ch': v['ch'], 'cid': v['cid'], 'pos': pos, 'len': e.get('len', 0),
            'q': q, 'sp': s['sp'], 'ap': s['ap'], 'next': nxt, 'live': v['live'], 'src': src, 'poster': poster,
            't': {'err': T(s, 'err'), 'retry': T(s, 'retry'), 'prep': T(s, 'prep'), 'loading': T(s, 'loading'), 'dlsrv': T(s, 'dl_server'), 'dlto': T(s, 'dl_to'), 'jump': T(s, 'jump'), 'cc': T(s, 'captions') + ': ' + T(s, 'off')}}
    body = ('<div id="wt"><div id="main"><div id="pw"><video id="v" controls preload="none" webkit-playsinline playsinline '
            'poster="%s" data-src="%s"%s></video><div id="pmsg"></div><div id="pwait"></div></div><div id="info">%s</div></div><div id="side">%s</div></div>'
            '<script type="application/json" id="pd">%s</script>') % (
        esc(poster), esc(src), (' src="%s"' % esc(src)) if src_now else '', info_html, side, esc(json.dumps(data, ensure_ascii=False)))
    # page-specific scripts go after the common JS (they use T$ and D)
    scripts = '<script>%s</script><script>%s</script>' % (PLAYER_JS, INPL_JS)
    if acc():
        scripts += '<script>%s</script>' % YTPL_JS
    return page(s, v['title'] + ' — Tube', body, '', data=data, scripts=scripts)


def dl_buttons(s, vid, v, q, saved):
    if v.get('live'):
        return ''
    on = bool(saved) or vid in U()['offline']
    meta = esc(urllib.parse.urlencode({'v': vid, 'title': v['title'], 'ch': v['ch'], 'cid': v['cid']}))
    on_html = ('<span class="btn on">&#10003; %s</span><a href="#" class="btn" onclick="return offl(this,0)">&#10005; %s</a>' % (
        T(s, 'offline_on'), T(s, 'offline_del')))
    off_html = '<a href="#" class="btn" onclick="return offl(this,1)">%s</a>' % T(s, 'offline')
    js = ('<script>function offl(b,on){if(!on&&!confirm(%s))return false;var w=document.getElementById("offw");'
          'T$.xhr("POST",D.P+"api/offline",w.getAttribute("data-p")+"&on="+on,function(st){if(st==200)'
          'w.innerHTML=w.getAttribute(on?"data-on":"data-off")});return false}</script>') % json.dumps(T(s, 'offline_del') + '?')
    return (' <a class="btn" href="%sdl/%s/%d.mp4">&#8595; %s</a> <span id="offw" data-p="%s" data-on="%s" data-off="%s">%s</span>%s') % (
        P, vid, q, T(s, 'download'), meta, esc(on_html), esc(off_html), on_html if on else off_html, js)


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
                return R(502, ('<p style="font:16px sans-serif;padding:20px">%s<br><small>%s</small></p>' % (T(s, 'err'), esc(j.err))).encode())
            pct = int(100 * j.segments() / j.planned) if j.planned else 0
            body = ('<div class="pad" style="text-align:center;margin-top:40px"><h2>%s… %s</h2><p class="muted">%s</p>'
                    '<p><a class="btn" href="%swatch?v=%s">%s</a></p></div><script>setTimeout(function(){location.reload()},3000)</script>') % (
                T(s, 'dl_prep'), ('%d%%' % pct) if pct else '', T(s, 'dl_wait'), P, vid, esc(U()['hist'].get(vid, {}).get('title', '')) or '&#8592;')
            return page(s, T(s, 'dl_prep'), body, '')
    f = stream.mp4_file(d)
    title = (U()['offline'].get(vid) or U()['hist'].get(vid) or {}).get('title') or vid
    fn = safe_filename(title)
    h.send_file(f, 'video/mp4', {'Content-Disposition': "attachment; filename=\"%s.mp4\"; filename*=UTF-8''%s" % (
        vid, urllib.parse.quote(fn))})
    return None


def p_who(h, s, qs):
    manage = qs.get('m') == '1'
    if not manage:
        items = ''.join('<a class="pf%s" href="%sapi/use?u=%s">%s<b>%s</b></a>' % (
            ' on' if uid == REQ.uid and getattr(REQ, 'chosen', False) else '', P, esc(uid), avatar(s, uid, 96), esc(uname(s, uid)))
            for uid in db.d['order'])
        items += '<a class="pf" href="%swho?m=1">%s<b>%s</b></a>' % (
            P, '<span class="pav" style="background:#333;width:96px;height:96px;line-height:96px;font-size:48px"><i>+</i></span>', T(s, 'add_profile'))
        body = '<div class="whos"><h1 style="font-weight:normal">%s</h1>%s<p><a class="btn" href="%swho?m=1">%s</a></p></div>' % (
            T(s, 'who'), items, P, T(s, 'manage'))
        return page(s, T(s, 'who'), body, '')
    rows = ''
    for uid in db.d['order']:
        u = db.d['users'][uid]
        colors = ''.join('<option value="%s"%s style="background:%s">&#9632; %s</option>' % (c, ' selected' if c == u.get('color') else '', c, c)
                         for c in COLORS)
        rows += ('<form class="row" method="post" action="%sapi/profile">%s <input type="hidden" name="u" value="%s">'
                 '<input type="text" name="name" value="%s" placeholder="%s" maxlength="40"> <select class="btn" name="color">%s</select> '
                 '<button class="btn" name="a" value="save">%s</button>%s</form>') % (
            P, avatar(s, uid, 36), esc(uid), esc(u.get('name', '')), esc(T(s, 'me')), colors, T(s, 'save'),
            (' <button class="btn" name="a" value="del" onclick="return confirm(\'%s?\')">&#10005;</button>' % esc(T(s, 'del_profile')))
            if len(db.d['users']) > 1 else '')
    body = ('<div class="whos"><h1 style="font-weight:normal">%s</h1><div class="pform">%s'
            '<form class="row" method="post" action="%sapi/profile"><input type="hidden" name="a" value="add">'
            '<input type="text" name="name" placeholder="%s" maxlength="40"> <button class="btn red">+ %s</button></form>'
            '<p class="muted">%s</p><p><a class="btn" href="%swho">%s</a></p></div></div>') % (
        T(s, 'profiles'), rows, P, T(s, 'name'), T(s, 'add_profile'), T(s, 'profile_help'), P, T(s, 'done'))
    return page(s, T(s, 'profiles'), body, '')


# ---- "this video is in the author's playlist": YouTube only tells that when the URL has &list=,
#      so the server indexes the channel's playlists (first 30, first ~100 videos each), kept for 6 hours.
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
    pos = ids.index(vid) + 1
    rows = []
    for x in pl['items']:
        x = dict(x, list=pid)
        h = card(s, x, row=True)
        if x['id'] == vid:
            h = h.replace('class="card row', 'class="card row cur', 1)
        rows.append(h)
    saved = pid in U()['saved']
    sv = '<a href="#" class="btn tg plsv%s" data-a="savepl" data-p="%s" data-on="%s" data-off="%s">%s</a>' % (
        ' on' if saved else '', esc(json.dumps({'id': pid, 'title': pl['title'], 'first': ids[0] if ids else '',
                                               'count': ' · '.join(pl.get('meta') or [])})),
        esc(T(s, 'savedp')), esc('+ ' + T(s, 'save')), T(s, 'savedp') if saved else '+ ' + T(s, 'save'))
    return ('<div class="plbox"><h3>%s<small class="muted" style="display:block;font-weight:normal">%s</small>'
            '<a href="%splaylist?list=%s">%s</a> <small class="muted">%d / %d</small></h3>'
            '<div class="qsel" style="max-height:340px;overflow-y:auto;-webkit-overflow-scrolling:touch">%s</div></div>') % (
        sv, T(s, 'in_playlist'), P, esc(pid), esc(pl['title']), pos, len(ids), ''.join(rows))


INPL_JS = r'''
window.loadInpl=function(){var b=document.getElementById('inpl');if(!b||!D.cid)return;
 T$.xhr('GET',D.P+'api/inpl?'+T$.enc({v:D.id,c:D.cid}),null,function(s,t){if(s!=200||!t)return;b.innerHTML=t;
  var q=b.querySelector('.qsel'),c=b.querySelector('.cur');if(q&&c)q.scrollTop=Math.max(0,c.offsetTop-q.offsetTop-60)})};
loadInpl();
'''


def p_related(h, s, qs):
    its, cont = yt.related_more(qs.get('c', ''), *hlg(s))
    more = '%srelated?c=%s' % (P, urllib.parse.quote(cont)) if cont else None
    return frag(''.join(card(s, x, row=True) for x in its) + (more_btn(s, more) if more else ''))


def p_comments(h, s, qs):
    cms, cont = yt.comments(qs.get('c', ''), *hlg(s))
    out = []
    for c in cms:
        rep = ''
        if c.get('rtok'):
            u = '%scomments?c=%s&r=1' % (P, urllib.parse.quote(c['rtok']))
            rep = '<div class="r"><a class="more rb" style="width:auto;margin:4px 0;background:none;text-align:left;padding:2px 0" href="%s" data-u="%s">&#9662; %s %s</a></div>' % (
                esc(u), esc(u + '&frag=1'), esc(c['replies']), T(s, 'replies'))
        out.append('<div class="cm%s"><img src="%s" alt="" loading="lazy"><div class="b">%s<b>%s</b> <small style="display:inline">%s</small>'
                   '<div class="x">%s</div><small>&#128077; %s</small></div>%s</div>' % (
                       ' r' if qs.get('r') else '', esc(img(c['thumb'])), '<div class="pin">&#128204;</div>' if c.get('pinned') else '',
                       esc(c['author']), esc(c['when']), linkify(c['text']), esc(c['likes']), rep))
    if cont:
        u = '%scomments?c=%s%s' % (P, urllib.parse.quote(cont), '&r=1' if qs.get('r') else '')
        out.append(more_btn(s, u))
    return frag(''.join(out))


def p_feed(h, s, qs):
    if acc():
        return p_ytfeed(h, s, qs, 'FEsubscriptions')
    off = int(qs.get('o', '0') or 0)
    its, more = sub_feed(s, 60, off)
    murl = '%sfeed?o=%d' % (P, off + 60) if more else None
    if qs.get('frag'):
        return frag(''.join(card(s, v) for v in its) + (more_btn(s, murl) if murl else ''))
    return page(s, T(s, 'newsubs'), '<h2>%s</h2>%s' % (T(s, 'newsubs'), grid(s, its, murl)), 'subs')


def my_channels(s):
    """Subscribed channels of the current profile: from the YouTube account, else local."""
    if acc():
        lst = yt_subs(s)
        if lst:
            return [{'id': c['id'], 'title': c['title'], 'thumb': c.get('thumb', '')} for c in lst]
    return [{'id': cid, 'title': x.get('title', ''), 'thumb': x.get('thumb', '')}
            for cid, x in sorted(U()['subs'].items(), key=lambda kv: kv[1].get('title', '').lower())]


def ch_strip(s, chans, limit=40):
    if not chans:
        return ''
    items = ''.join('<a href="%schannel/%s"><img src="%s" alt="" loading="lazy"><span>%s</span></a>' % (
        P, esc(c['id']), esc(img(c['thumb']) or P + 'chimg/' + c['id']), esc(c['title'])) for c in chans[:limit])
    return ('<div class="chstrip">%s<a href="%schannels" class="allc"><i>&#8250;</i><span>%s</span></a></div>') % (
        items, P, T(s, 'allch'))


def p_channels(h, s, qs):
    chans = my_channels(s)
    rows = ''.join(
        '<div class="lrow chl" data-n="%s"><a href="%schannel/%s"><img src="%s" alt="" loading="lazy"> <b>%s</b></a>%s</div>' % (
            esc(c['title'].lower()), P, esc(c['id']), esc(img(c['thumb']) or P + 'chimg/' + c['id']), esc(c['title']),
            sub_btn(s, c['id'], c['title'], c['thumb'], True))
        for c in chans)
    flt = ('<div class="pad"><input type="text" id="chf" placeholder="%s" style="width:100%%" '
           'oninput="var q=this.value.toLowerCase(),r=document.querySelectorAll(\'.chl\');for(var i=0;i<r.length;i++)'
           'r[i].style.display=r[i].getAttribute(\'data-n\').indexOf(q)<0?\'none\':\'\'"></div>') % T(s, 'filter_ch')
    body = '<h2>%s (%d) <a class="all" href="%ssettings#import">%s</a></h2>%s%s' % (
        T(s, 'channels'), len(chans), P, T(s, 'import'), flt if len(chans) > 8 else '',
        rows or '<p class="pad muted">%s</p>' % T(s, 'empty'))
    return page(s, T(s, 'channels'), body, 'subs')


def p_subs(h, s, qs):
    if acc():
        chans = yt_subs(s, force=True)
        if chans:
            body = '<h2>%s (%d) <a class="all" href="%schannels">%s</a></h2>%s' % (
                T(s, 'channels'), len(chans), P, T(s, 'allch'), ch_strip(s, my_channels(s)))
            body += yt_section(s, 'FEsubscriptions', 'newsubs', 36)
            return page(s, T(s, 'subs'), body, 'subs')
    subs = sorted(U()['subs'].items(), key=lambda kv: kv[1].get('title', '').lower())
    chans = ''.join(
        '<div class="card ch"><a href="%schannel/%s"><span class="av"><img src="%s" alt="" loading="lazy"></span><b>%s</b></a>'
        '<a href="#" class="btn tg on" style="font-size:12px;margin-top:4px" data-a="sub" data-p="%s" data-on="%s" data-off="%s">%s</a></div>' % (
            P, esc(cid), esc(img(x.get('thumb')) or P + 'chimg/' + cid), esc(x.get('title')),
            esc(json.dumps({'cid': cid, 'title': x.get('title', ''), 'thumb': x.get('thumb', '')})),
            esc(T(s, 'subscribed')), esc(T(s, 'subscribe')), T(s, 'subscribed'))
        for cid, x in subs)
    fv, _ = sub_feed(s, 24) if subs else ([], False)
    body = ''
    if subs:
        body += '<h2>%s (%d) <a class="all" href="%schannels">%s</a></h2>%s' % (
            T(s, 'channels'), len(subs), P, T(s, 'allch'), ch_strip(s, my_channels(s)))
        body += '<h2>%s <a class="all" href="%sfeed">%s</a></h2>%s' % (T(s, 'newsubs'), P, T(s, 'all'), grid(s, fv))
    body += '<h2>%s (%d) <a class="all" href="%ssettings#import">%s</a></h2><div class="grid">%s</div>' % (
        T(s, 'channels'), len(subs), P, T(s, 'import'), chans or '<p class="pad muted">%s</p>' % T(s, 'empty'))
    return page(s, T(s, 'subs'), body, 'subs')


def list_items(key):
    return [dict(x, type='video', list='local:' + key) for x in U()['lists'][key]['items']]


def p_library(h, s, qs):
    hist = sorted(U()['hist'].values(), key=lambda e: -e.get('ts', 0))[:24]
    yb = ''
    if acc():
        parts = list(pool.map(bind(lambda a: yt_section(s, *a)), (('FEhistory', 'history', 24, True), ('VLWL', 'wl', 24, True),
                                                           ('VLLL', 'likes', 24, True), ('FEplaylist_aggregation', 'ytpl', 24, False))))
        yb = ''.join(parts)
        if yb:
            yb += '<h2 style="margin-top:28px;border-top:1px solid #333;padding-top:16px">%s</h2>' % T(s, 'local')
    body = yb + '<h2>%s <a class="all" href="%slist/hist">%s</a></h2><div class="hrow">%s</div>' % (
        T(s, 'history'), P, T(s, 'all'), ''.join(card(s, dict(e, type='video')) for e in hist) or '<p class="pad muted">%s</p>' % T(s, 'empty'))
    for key in ('wl', 'likes'):
        its = list_items(key)[::-1][:24]
        body += '<h2>%s (%d) <a class="all" href="%slist/%s">%s</a></h2><div class="hrow">%s</div>' % (
            T(s, key), len(U()['lists'][key]['items']), P, key, T(s, 'all'),
            ''.join(card(s, v) for v in its) or '<p class="pad muted" style="font-size:14px">%s</p>' % T(s, 'empty'))
    my = [(k, L) for k, L in U()['lists'].items() if k not in ('wl', 'likes')]
    body += '<h2>%s</h2>' % T(s, 'myl')
    body += ''.join('<a class="lrow" href="%slist/%s">%s <small>%d</small></a>' % (P, esc(k), esc(L['name']), len(L['items'])) for k, L in my)
    body += ('<form class="set" method="post" action="%sapi/newlist"><input type="text" name="name" placeholder="%s"> '
             '<button class="btn">+ %s</button></form>') % (P, T(s, 'name'), T(s, 'newl'))
    offl = [dict(x, id=k, type='video', _rm='<a href="#" class="rm" data-a="offline" data-p="%s">&times;</a>' % esc(
        urllib.parse.urlencode({'v': k, 'on': 0}))) for k, x in sorted(U()['offline'].items(), key=lambda kv: -kv[1].get('ts', 0))]
    if offl:
        body += '<h2>%s (%d)</h2><p class="pad muted" style="padding-top:0;margin:0">%s</p>%s' % (
            T(s, 'offline_list'), len(offl), T(s, 'offline_help'), grid(s, offl))
    sv = [dict(x, type='playlist', id=k) for k, x in U()['saved'].items()]
    body += '<h2>%s</h2>%s' % (T(s, 'saved'), grid(s, sv))
    cl = stream.cached_list()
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
        its = []
        for e in cl:
            m, k = e['meta'], known.get(e['id'], {})
            its.append({'type': 'video', 'id': e['id'], 'title': m.get('title') or k.get('title') or e['id'],
                        'ch': m.get('ch') or k.get('ch', ''), 'cid': m.get('cid') or k.get('cid', ''),
                        'dur': fmt_dur(m['len']) if m.get('len') else k.get('dur', ''),
                        'views': '%s · %s' % (human_size(e['size']), ', '.join(q + 'p' for q in sorted(e['q'], key=int))),
                        '_rm': '<a href="#" class="rm" data-a="cachedel" data-p="v=%s">&times;</a>' % esc(urllib.parse.quote(e['id']))})
        body += '<h2>%s (%d, %s)</h2><p class="pad muted" style="padding-top:0;margin:0">%s</p>%s' % (
            T(s, 'cache_list'), len(cl), human_size(sum(e['size'] for e in cl)), T(s, 'cache_help'), grid(s, its))
    return page(s, T(s, 'library'), body, 'library')


def activity_html(s, its):
    known = U()['offline']
    rows = []
    for e in its:
        m = e.get('meta') or {}
        k = known.get(e['id']) or U()['hist'].get(e['id']) or {}
        title = m.get('title') or k.get('title') or e['id']
        stop = ''
        if e['kind'] == 'mp4':
            st, pct, pj = T(s, 'act_mp4') + ' · %d%%' % e['pct'], e['pct'], None
        elif e['state'] == 'starting':
            st, pct, pj = T(s, 'act_prep') + ' · %dp' % e['q'], 0, None
        else:
            tot = e['total'] or m.get('len') or 0
            pct = int(e['done'] * 100 / tot) if tot else 0
            st = '%s · %dp · %s%s' % (T(s, 'act_dl'), e['q'], fmt_dur(e['done']),
                                      ' / %s (%d%%)' % (fmt_dur(tot), pct) if tot else '')
            pj = None
            if 'jump_from' in e:
                st += '<br>+ %s: %s → %s' % (T(s, 'act_jump'), fmt_dur(e['jump_from']), fmt_dur(e['jump_t']))
                if tot:
                    pj = (e['jump_from'] * 100 / tot, max(0.5, (e['jump_t'] - e['jump_from']) * 100 / tot))
            st += '<br>' + ', '.join(x for x in (T(s, 'act_keep') if e['keep'] else '',
                                                 T(s, 'act_watch') if e['watching'] else T(s, 'act_bg')) if x)
            stop = '<a href="#" class="st" title="%s" data-p="%s">&times;</a>' % (
                T(s, 'act_stop'), esc(urllib.parse.urlencode({'v': e['id'], 'q': e['q']})))
        bar = '<i style="width:%.1f%%"></i>' % pct
        if pj:   # the jump download: an orange piece at its place
            bar = ('<span style="position:relative;display:block;height:4px"><i style="position:absolute;top:0;left:0;width:%.1f%%"></i>'
                   '<i class="j" style="position:absolute;top:0;left:%.1f%%;width:%.1f%%"></i></span>') % (pct, pj[0], pj[1])
        rows.append('<div class="ar"><a href="%swatch?v=%s"><img src="%svi/%s/mq" alt=""></a><div class="ab">'
                    '<a href="%swatch?v=%s">%s</a><small>%s</small><span class="pb">%s</span></div>%s</div>' % (
                        P, esc(e['id']), P, esc(e['id']), P, esc(e['id']), esc(title), st, bar, stop))
    return '<a href="#" class="x">&times;</a><h4>%s</h4>%s<small style="margin-top:8px">%s</small>' % (
        T(s, 'act'), ''.join(rows) or '<p class="muted">%s</p>' % T(s, 'act_none'), T(s, 'act_help'))


def human_size(n):
    return '%.1f GB' % (n / 1e9) if n >= 1e9 else '%d MB' % max(1, round(n / 1e6))


def p_list(h, s, qs, key):
    if key == 'hist':
        its = [dict(e, type='video', _rm='<a href="#" class="rm" data-a="histrm" data-p="v=%s">&times;</a>' % esc(e['id']))
               for e in sorted(U()['hist'].values(), key=lambda e: -e.get('ts', 0))[:300]]
        hd = '<h2>%s <a class="all" href="#" onclick="if(confirm(\'%s?\'))T$.xhr(\'POST\',D.P+\'api/histclear\',\'x=1\',function(){location.reload()});return false">%s</a></h2>' % (
            T(s, 'history'), T(s, 'clear'), T(s, 'clear'))
        return page(s, T(s, 'history'), hd + grid(s, its), 'library')
    L = U()['lists'].get(key)
    if not L:
        return notfound()
    name = L['name'] or T(s, key)
    its = []
    for x in L['items'][::-1] if key in ('wl', 'likes') else L['items']:
        v = dict(x, type='video', list='local:' + key)
        v['_rm'] = '<a href="#" class="rm" data-a="list" data-p="%s">&times;</a>' % esc(urllib.parse.urlencode({'key': key, 'id': x['id'], 'on': 0}))
        its.append(v)
    first = its[0]['id'] if its else ''
    tools = ''
    if key not in ('wl', 'likes'):
        tools = (' <a class="btn" href="#" onclick="var n=prompt(\'%s\',%s);if(n)T$.xhr(\'POST\',D.P+\'api/renlist\',T$.enc({key:\'%s\',name:n}),function(){location.reload()});return false">%s</a>'
                 '<a class="btn" href="#" onclick="if(confirm(\'%s?\'))T$.xhr(\'POST\',D.P+\'api/dellist\',T$.enc({key:\'%s\'}),function(){location.href=D.P+\'library\'});return false">%s</a>') % (
            T(s, 'name'), esc(json.dumps(name)), esc(key), T(s, 'rename'), T(s, 'delete'), esc(key), T(s, 'delete'))
    hd = '<div class="pad"><h1 style="font-size:22px;margin:4px 0">%s</h1><span class="muted">%d</span><div style="margin-top:8px">%s%s</div></div>' % (
        esc(name), len(its), '<a class="btn red" href="%swatch?v=%s&amp;list=local:%s">&#9654; %s</a>' % (P, first, esc(key), T(s, 'playall')) if first else '', tools)
    return page(s, name, hd + grid(s, its), 'library')


def p_settings(h, s, qs, msg=''):
    ref = h.headers.get('Referer', '') if h else ''
    m = re.search(r'(/tube/[^#]*)$', ref)
    back = qs.get('back') or (m.group(1) if m and '/tube/settings' not in m.group(1) else P)
    if not back.startswith(P) or '\n' in back or back.startswith(P + 'settings'):
        back = P
    def sel(k, opts):
        return '<select class="btn" name="%s">%s</select>' % (k, ''.join(
            '<option value="%s"%s>%s</option>' % (v, ' selected' if s[k] == v else '', esc(lbl)) for v, lbl in opts))
    sz = stream.cache_size()
    ssz = stream.dir_size(stream.SAVED)
    a = yt.account(*hlg(s))
    if not a:
        st = '<p class="muted">%s</p>' % T(s, 'acc_none')
    elif a.get('error'):
        st = '<p style="color:#f66">%s: %s</p>' % (T(s, 'acc_bad'), esc(a['error']))
    else:
        st = '<p>%s<b>%s</b> <span class="muted">%s</span></p>' % (
            '<img src="%s" style="width:32px;height:32px;border-radius:50%%;vertical-align:middle;margin-right:8px" alt="">' % esc(img(a['thumb'])) if a.get('thumb') else '',
            esc(T(s, 'acc_in') + ' ' + a['name']), esc(a.get('handle')))
    accf = ('<form class="set" id="account" method="post" action="%scookies" enctype="multipart/form-data"><input type="hidden" name="back" value="' + esc(back) + '"><label>%s</label>%s%s'
            '<p class="muted" style="margin:4px 0">%s</p><input type="file" name="file"><p><textarea name="text" placeholder="# Netscape HTTP Cookie File"></textarea></p>'
            '<button class="btn red">%s</button>%s</form>') % (
        P, T(s, 'account'), '<p style="color:#3ea6ff">%s</p>' % esc(qs.get('amsg', '')) if qs.get('amsg') else '', st, T(s, 'acc_help'),
        T(s, 'acc_replace' if yt.logged_in() else 'acc_upload'),
        (' <button class="btn" formaction="%sapi/cookies_del" onclick="return confirm(\'%s?\')">%s</button>' % (P, T(s, 'acc_remove'), T(s, 'acc_remove')))
        if os.path.exists(yt.cookies_path()) else '')
    body = ('<form class="set" method="post" action="%sapi/settings"><input type="hidden" name="back" value="' + esc(back) + '">'
            '<label>%s</label>%s<label>%s</label>%s<label>%s</label>%s<label>%s</label>%s<label>%s</label>%s'
            '<label>%s</label><input type="text" name="gl" value="%s" size="3" maxlength="2"> <small style="display:inline">UA, US, DE, PL…</small>'
            '<p><button class="btn red">%s</button></p></form>'
            '<p class="pad muted" style="padding-bottom:0">' + T(s, 'saved_mb') + ': %.1f GB</p>' % (ssz / 1e9) + '<form class="set" method="post" action="%sapi/clearcache"><input type="hidden" name="back" value="' + esc(back) + '"><label>%s</label>%.1f GB '
            '<button class="btn">%s</button></form>'
            '<form class="set" id="import" method="post" action="%simport" enctype="multipart/form-data"><input type="hidden" name="back" value="' + esc(back) + '"><label>%s</label>'
            '<p class="muted" style="margin:4px 0">%s</p>%s<input type="file" name="file"><p><textarea name="text" placeholder="https://www.youtube.com/@channel"></textarea></p>'
            '<button class="btn red">%s</button> <a class="btn" href="%sexport.csv">%s</a></form>') % (
        P, T(s, 'lang'), sel('lg', (('uk', 'Українська'), ('en', 'English'), ('ru', 'Русский'))),
        T(s, 'theme'), sel('th', (('dark', T(s, 'dark')), ('light', T(s, 'light')))),
        T(s, 'quality'), sel('q', [(x, x + 'p') for x in SPEC['q'][1]]),
        T(s, 'autoplay'), sel('ap', (('1', T(s, 'on')), ('0', T(s, 'off')))),
        T(s, 'feedshorts'), sel('fs', (('1', T(s, 'on')), ('0', T(s, 'off')))),
        T(s, 'region'), esc(s['gl']), T(s, 'save'),
        P, T(s, 'cache'), sz / 1e9, T(s, 'clear'),
        P, T(s, 'import'), T(s, 'import_help'),
        '<p style="color:#3ea6ff">%s</p>' % esc(msg) if msg else '', T(s, 'import'), P, T(s, 'export'))
    i = body.index('</form>') + 7
    body = body[:i] + accf + body[i:]
    close = '<a class="all" href="%s" style="font-size:26px;line-height:20px;color:inherit">&#10005;</a>' % esc(back)
    return page(s, T(s, 'settings'), '<h2>%s %s</h2>' % (T(s, 'settings'), close) + body, 'settings', data={'back': back})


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
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as fh:
        fh.write('# Netscape HTTP Cookie File\n' + '\n'.join(lines) + '\n')
    os.replace(tmp, yt.cookies_path())
    after_cookie_change()
    return True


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
        return open(p, 'rb').read(), 'image/jpeg'
    try:
        data = yt.http(url, timeout=15)
    except urllib.error.HTTPError as e:
        if e.code == 404 and '/maxresdefault' not in url:
            return None, None
        return None, None
    except Exception:
        return None, None
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + '.tmp', 'wb') as f:
        f.write(data)
    os.replace(p + '.tmp', p)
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
                    os.unlink(fp)
        except Exception:
            pass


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


def frag(s):
    return R(200, s.encode())


STATIC = {}
for _n in ('icon.png', 'favicon.png'):
    try:
        STATIC[_n] = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), _n), 'rb').read()
    except OSError:
        pass


# hls.js (Apache-2.0, vendor/) for browsers without native HLS (Firefox); sent gzip-compressed
try:
    import gzip
    HLSJS = gzip.compress(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'vendor', 'hls.min.js'), 'rb').read(), 9)
except OSError:
    HLSJS = None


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
        s = settings(self)
        if yt.logged_in():
            acc()
        try:
            out = self.route(path, qs, s)
        except R as r:
            out = r
        except Exception as e:
            import traceback
            traceback.print_exc()
            out = R(500, ('<p style="font:16px sans-serif;padding:20px">Error: %s<br><a href="%s">Tube</a></p>' % (esc(e), P)).encode())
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
        if p in STATIC:
            raise R(200, STATIC[p], 'image/png', {'Cache-Control': 'max-age=604800'})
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
            raise R(200, json.dumps({'n': len(its), 'html': activity_html(s, its)}).encode(), 'application/json')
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
        n = int(self.headers.get('Content-Length') or 0)
        if n > 20 << 20:
            return self.send(413, 'too large', 'text/plain')
        raw = self.rfile.read(n) if n else b''
        self.begin()
        s = settings(self)
        if yt.logged_in():
            acc()
        if p == 'api/profile':
            f = {k: v[-1] for k, v in urllib.parse.parse_qs(raw.decode('utf-8', 'replace'), keep_blank_values=True).items()}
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
            return self.send(303, '', headers={'Location': P + 'who?m=1'})
        if p == 'cookies':
            parts = parse_multipart(self, raw)
            text = (parts.get('file') or b'').decode('utf-8', 'replace').strip() or (parts.get('text') or b'').decode('utf-8', 'replace').strip()
            ok_ = save_cookies(text)
            msg = T(s, 'acc_saved') if ok_ else T(s, 'acc_invalid')
            return self.send(303, '', headers={'Location': P + 'settings?amsg=' + urllib.parse.quote(msg) + '&back=' + urllib.parse.quote(safe_back((parts.get('back') or b'').decode('utf-8', 'replace')), safe='') + '#account'})
        if p == 'api/cookies_del':
            try:
                os.unlink(yt.cookies_path())
            except OSError:
                pass
            after_cookie_change()
            if 'multipart' in self.headers.get('Content-Type', ''):   # the "Sign out" button lives in the upload form
                fb = {k: v.decode('utf-8', 'replace') for k, v in parse_multipart(self, raw).items()}
            else:
                fb = {k: v[-1] for k, v in urllib.parse.parse_qs(raw.decode('utf-8', 'replace')).items()}
            return self.send(303, '', headers={'Location': P + 'settings?back=' + urllib.parse.quote(safe_back(fb.get('back', '')), safe='') + '#account'})
        if p == 'import':
            parts = parse_multipart(self, raw)
            text = (parts.get('file') or b'').decode('utf-8', 'replace') + '\n' + (parts.get('text') or b'').decode('utf-8', 'replace')
            cnt = do_import(s, text)
            return self.send(200, p_settings(self, s, {'back': safe_back((parts.get('back') or b'').decode('utf-8', 'replace'))},
                                             '%s: %d' % (T(s, 'imported'), cnt)))
        f = {k: v[-1] for k, v in urllib.parse.parse_qs(raw.decode('utf-8', 'replace'), keep_blank_values=True).items()}
        ok = lambda: self.send(200, 'ok', 'text/plain')
        if p == 'api/settings' or p == 'api/set':
            for k in SPEC:
                if k in f:
                    s[k] = f[k]
            s = {k: (s[k] if (SPEC[k][1] is None or s[k] in SPEC[k][1]) else SPEC[k][0]) for k in SPEC}
            s['gl'] = s['gl'].upper() if re.match(r'^[A-Za-z]{2}$', s['gl']) else 'UA'
            if p == 'api/set':
                return self.send(200, 'ok', 'text/plain', {'Set-Cookie': cookie(s)})
            back = f.get('back', '')
            if not back.startswith(P) or '\n' in back or '\r' in back:
                back = P
            return self.send(303, '', headers={'Location': back, 'Set-Cookie': cookie(s)})
        if p == 'api/pos':
            vid = f.get('v', '')
            if re.match(r'^[\w-]{11}$', vid):
                # periodic position updates are written within a minute; pause / leaving the page writes at once (f=1)
                hist_add({'id': vid, 'title': f.get('title', ''), 'ch': f.get('ch', ''), 'cid': f.get('cid', ''),
                          'dur': f.get('dur', '')}, int(float(f.get('pos', 0) or 0)), int(float(f.get('len', 0) or 0)),
                         flush=f.get('f') == '1')
                e = U()['hist'][vid]
                if e.get('len') and not e.get('dur'):
                    e['dur'] = fmt_dur(e['len'])
            return ok()
        if p == 'api/prep':
            vid = f.get('v', '')
            if re.match(r'^[\w-]{11}$', vid):
                pool.submit(_safe, lambda: stream.start(vid, int(s['q'])), None)
            return ok()
        if p == 'api/sub':
            cid = f.get('cid', '')
            if re.match(r'^UC[\w-]{22}$', cid) and acc():
                try:
                    yt.subscribe(cid, f.get('on') == '1')
                    (_subc['ids'].add if f.get('on') == '1' else _subc['ids'].discard)(cid)
                    _subc['t'] = 0
                except Exception as e:
                    return self.send(502, str(e), 'text/plain')
            if re.match(r'^UC[\w-]{22}$', cid):
                with db.lock:
                    if f.get('on') == '1':
                        U()['subs'][cid] = {'title': f.get('title', ''), 'thumb': f.get('thumb', ''), 'ts': time.time()}
                    else:
                        U()['subs'].pop(cid, None)
                    db.save()
            return ok()
        if p == 'api/list':
            key, vid = f.get('key', ''), f.get('id', '')
            if acc() and re.match(r'^[\w-]{11}$', vid) and (key in ('wl', 'likes') or key.startswith('yt:') or key == '_new'):
                try:
                    on = f.get('on') == '1'
                    if key == 'likes':
                        yt.like(vid, on)
                    elif key == 'wl':
                        yt.playlist_edit('WL', vid, on)
                    elif key.startswith('yt:'):
                        yt.playlist_edit(key[3:], vid, on)
                        return ok()
                    else:
                        yt.act('playlist/create', {'title': f.get('name', '').strip()[:100] or time.strftime('%Y-%m-%d'),
                                                   'videoIds': [vid]})
                        return ok()
                except Exception as e:
                    return self.send(502, str(e), 'text/plain')
            if key == '_new':
                name = f.get('name', '').strip()[:100]
                key = 'p%d' % int(time.time() * 1000)
                with db.lock:
                    U()['lists'][key] = {'name': name or time.strftime('%Y-%m-%d'), 'items': []}
            if key in U()['lists'] and re.match(r'^[\w-]{11}$', vid):
                with db.lock:
                    items = [x for x in U()['lists'][key]['items'] if x['id'] != vid]
                    if f.get('on') == '1':
                        items.append(vmeta({'id': vid, 'title': f.get('title', ''), 'ch': f.get('ch', ''),
                                            'cid': f.get('cid', ''), 'dur': f.get('dur', '')}))
                    U()['lists'][key]['items'] = items
                    db.save()
            return ok()
        if p == 'api/newlist':
            name = f.get('name', '').strip()[:100]
            if name:
                with db.lock:
                    U()['lists']['p%d' % int(time.time() * 1000)] = {'name': name, 'items': []}
                    db.save()
            return self.send(303, '', headers={'Location': P + 'library'})
        if p == 'api/renlist':
            k = f.get('key', '')
            if k in U()['lists'] and k not in ('wl', 'likes') and f.get('name', '').strip():
                with db.lock:
                    U()['lists'][k]['name'] = f['name'].strip()[:100]
                    db.save()
            return ok()
        if p == 'api/dellist':
            k = f.get('key', '')
            if k in U()['lists'] and k not in ('wl', 'likes'):
                with db.lock:
                    del U()['lists'][k]
                    db.save()
            return ok()
        if p == 'api/savepl':
            pid = f.get('id', '')
            if re.match(r'^[\w-]+$', pid):
                with db.lock:
                    if f.get('on') == '1':
                        U()['saved'][pid] = {'title': f.get('title', ''), 'first': f.get('first', ''), 'count': f.get('count', '')}
                    else:
                        U()['saved'].pop(pid, None)
                    db.save()
            return ok()
        if p == 'api/offline':
            vid = f.get('v', '')
            if not re.match(r'^[\w-]{11}$', vid):
                return self.send(400, 'bad id', 'text/plain')
            with db.lock:
                off = U()['offline']
                if f.get('on') == '1':
                    q = int(s['q'])
                    off[vid] = {'title': f.get('title', ''), 'ch': f.get('ch', ''), 'cid': f.get('cid', ''), 'q': q, 'ts': time.time(),
                                'dur': U()['hist'].get(vid, {}).get('dur', '')}
                    d = stream.cached(vid, q)
                    if d:
                        stream.save_copy(vid, d)
                    else:
                        j = stream.start(vid, q)
                        if isinstance(j, str):
                            stream.save_copy(vid, j)
                        else:
                            j.used, j.touched = True, time.time()
                            threading.Thread(target=stream.save_when_done, args=(j, vid), daemon=True).start()
                else:
                    off.pop(vid, None)
                    if not any(vid in u.get('offline', {}) for u in db.d['users'].values()):
                        stream.remove_saved(vid)
                db.save()
            return ok()
        if p == 'api/stopjob':
            stream.stop_job(f.get('v', ''), int(f.get('q', '0') or 0))
            return ok()
        if p == 'api/cachedel':
            vid = f.get('v', '')
            if not re.match(r'^[\w-]{6,20}$', vid):
                return self.send_error(400)
            stream.remove_cached(vid)
            return ok()
        if p == 'api/histrm':
            with db.lock:
                U()['hist'].pop(f.get('v', ''), None)
                db.save()
            return ok()
        if p == 'api/histclear':
            with db.lock:
                U()['hist'] = {}
                db.save()
            return ok()
        if p == 'api/clearcache':
            stream.clear_cache()
            return self.send(303, '', headers={'Location': P + 'settings?back=' + urllib.parse.quote(safe_back(f.get('back', '')), safe='')})
        return self.send(404, 'not found', 'text/plain')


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
