#!/usr/bin/env python3
"""Tiny server-side book reader that works in any browser (down to iOS 8 Safari).

EPUB chapters are rendered on the server into plain HTML pages, so reading works
even without JavaScript. With JavaScript (ES5 only) the chapter is paginated to the
exact screen and gets an AlReader-like interface: status lines, a menu on a centre
tap with a slider over the whole book, a settings sheet, day/night themes (with a
schedule), dimming by swiping the left edge, bookmarks and quotes.

Pages are Jinja2 templates (templates/, plus the header shared with Movies, Music and Tube from /shared); the
library's pages are dark as those apps, the reading page has its own themes. Profiles ("Who is reading?", cookie "bu")
each have their own progress, bookmarks and quotes (reader-data/*.json keyed by profile) and reading settings (cookie
"rs_<profile>", per device). The books folder is chosen in Settings (reader-data/config.json).

Routes (behind nginx):
  /books/, /read/                 library page (search, Continue reading), /read/search?q= without JavaScript
  /read/settings[/browse?p=]      settings: language, the books folder (picker), profiles
  /read/who[?m=1], /read/api/use?u=, POST /read/api/profile   profiles
  /read/<id>/                     continue reading (or start)
  /read/<id>/<n>                  chapter n (0-based spine index), ?y=<fraction>, ?last=1
  /read/<id>/toc                  the book: description, contents, bookmarks and quotes
  /read/<id>/file/<name>[?dl=1]   the file itself (EPUB, PDF)
  /read/<id>/res/<path>           images and other resources inside the EPUB
  /read/_set?k=v&r=<url>          change settings without JS (cookie), then redirect back
  POST /read/_pos?b&c&y           save reading position
  POST /read/_mark?b&c&y&k  x=..  add a bookmark (k=b) or quote (k=q); returns JSON
  POST /read/_mark?b&del=<id>[&r] delete a mark
"""
import hashlib, html, io, json, logging, os, posixpath, re, threading, time, zipfile, zlib
import xml.etree.ElementTree as ET
import jinja2
from markupsafe import Markup
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, parse_qsl, quote, unquote, urlencode, urlsplit
import nh3

BOOKS = os.environ.get('BOOKS', '/books')       # the built-in books folder (./books); Settings may pick another
HOST = os.environ.get('HOST_DIR', '/host')        # the host's folders (/media, read-only) where another can be picked
CONVERTED = os.environ.get('CONVERTED', '/export/fb2')   # EPUBs made from FB2 files of a folder that cannot be written
DATA = os.environ.get('DATA', '/data')
PROGRESS = os.path.join(DATA, 'progress.json')
MARKS = os.path.join(DATA, 'marks.json')
PROFILES = os.path.join(DATA, 'profiles.json')
CONFIG = os.path.join(DATA, 'config.json')
THUMBS = os.path.join(DATA, 'thumbs')
THUMB_SIZE = (300, 450)
EXTS = ('epub', 'pdf')
E = html.escape
log = logging.getLogger('reader')


def js_json(obj):
    """JSON safe to embed inside <script>."""
    return json.dumps(obj, ensure_ascii=False).replace('</', '<\\/')

# ----------------------------------------------------------------------------- languages

LANGS = [('uk', 'УКР'), ('en', 'EN'), ('ru', 'РУС')]
# id: (Ukrainian, English, Russian)
TEXT = {
    'books': ('Книги', 'Books', 'Книги'),
    'covers': ('Обкладинки', 'Covers', 'Обложки'),
    'list': ('Список', 'List', 'Список'),
    'by_author': ('За автором', 'By author', 'По автору'),
    'by_title': ('За назвою', 'By title', 'По названию'),
    'newest': ('Нові', 'New', 'Новые'),
    'recent': ('Нещодавні', 'Recent', 'Недавние'),
    'day': ('День', 'Day', 'День'),
    'night': ('Ніч', 'Night', 'Ночь'),
    'search': ('Пошук за автором або назвою', 'Search by author or title', 'Поиск по автору или названию'),
    'continue_reading': ('Продовжити читання', 'Continue reading', 'Продолжить чтение'),
    'total': ('Усього книг: %d', 'Books: %d', 'Всего книг: %d'),
    'no_author': ('Без автора', 'Unknown author', 'Без автора'),
    'zip_all': ('Завантажити всі книги одним архівом (ZIP)', 'Download all books as one archive (ZIP)',
                'Скачать все книги одним архивом (ZIP)'),
    'read': ('Читати', 'Read', 'Читать'),
    'download': ('Завантажити', 'Download', 'Скачать'),
    'continue': ('Продовжити', 'Continue', 'Продолжить'),
    'from_start': ('З початку', 'From the start', 'С начала'),
    'toc': ('Зміст', 'Contents', 'Оглавление'),
    'bookmarks': ('Закладки', 'Bookmarks', 'Закладки'),
    'quotes': ('Цитати', 'Quotes', 'Цитаты'),
    'series': ('Серія', 'Series', 'Серия'),
    'chapters': ('розділів: %d', '%d chapters', 'глав: %d'),
    'read_pct': ('Прочитано %d%%', '%d%% read', 'Прочитано %d%%'),
    'part': ('Частина %d', 'Part %d', 'Часть %d'),
    'delete': ('Видалити', 'Delete', 'Удалить'),
    'bookmark': ('Закладка', 'Bookmark', 'Закладка'),
    'no_bm': ('Закладок немає. У книзі: дотик у центрі → значок закладки вгорі праворуч.',
              'No bookmarks yet. In a book: tap the centre → the bookmark icon at the top right.',
              'Закладок нет. В книге: тап по центру → значок закладки сверху справа.'),
    'no_q': ('Цитат немає. Виділіть текст у книзі (довге натискання) → «Зберегти цитату».',
             'No quotes yet. Select text in a book (long press) → “Save quote”.',
             'Цитат нет. Выделите текст в книге (долгое нажатие) → «Сохранить цитату».'),
    'appearance': ('Оформлення', 'Appearance', 'Оформление'),
    'done': ('Готово', 'Done', 'Готово'),
    'text': ('Текст', 'Text', 'Текст'),
    'font': ('Шрифт', 'Font', 'Шрифт'),
    'font_size': ('Розмір шрифту', 'Font size', 'Размер шрифта'),
    'line_h': ('Міжрядковий інтервал', 'Line spacing', 'Межстрочный интервал'),
    'align': ('Вирівнювання', 'Alignment', 'Выравнивание'),
    'justify': ('За шириною', 'Justified', 'По ширине'),
    'left': ('За лівим краєм', 'Left', 'По левому краю'),
    'hyph': ('Перенесення слів', 'Hyphenation', 'Переносы слов'),
    'on': ('Увімк', 'On', 'Вкл'),
    'off': ('Вимк', 'Off', 'Выкл'),
    'indent': ('Відступ першого рядка, em', 'First-line indent, em', 'Отступ первой строки, em'),
    'para': ('Між абзацами, em', 'Paragraph spacing, em', 'Между абзацами, em'),
    'page': ('Сторінка', 'Page', 'Страница'),
    'mh': ('Поля ліворуч і праворуч', 'Left and right margins', 'Поля слева и справа'),
    'mv': ('Поля зверху і знизу', 'Top and bottom margins', 'Поля сверху и снизу'),
    'cols': ('Колонки', 'Columns', 'Колонки'),
    'auto': ('Авто', 'Auto', 'Авто'),
    'one': ('Одна', 'One', 'Одна'),
    'two': ('Дві', 'Two', 'Две'),
    'status': ('Рядок стану', 'Status line', 'Строка состояния'),
    'show': ('Показувати', 'Show', 'Показывать'),
    'hide': ('Сховати', 'Hide', 'Скрыть'),
    'turn': ('Гортання', 'Page turn', 'Листание'),
    'slide': ('Зі зсувом', 'Slide', 'Со сдвигом'),
    'instant': ('Миттєво', 'Instant', 'Мгновенно'),
    'left_tap': ('Дотик ліворуч', 'Tap on the left', 'Тап по левому краю'),
    'back': ('Назад', 'Back', 'Назад'),
    'fwd_one': ('Вперед (однією рукою)', 'Forward (one-handed)', 'Вперёд (одной рукой)'),
    'notes': ('Виноски', 'Footnotes', 'Сноски'),
    'n_pop': ('За дотиком', 'On tap', 'По нажатию'),
    'n_page': ('Унизу сторінки', 'At the page bottom', 'Внизу страницы'),
    'n_link': ('Перехід до приміток', 'Link to the notes', 'Переход к примечаниям'),
    'mode': ('Режим', 'Mode', 'Режим'),
    'pages': ('Сторінки', 'Pages', 'Страницы'),
    'scroll': ('Прокручування', 'Scroll', 'Прокрутка'),
    'colors': ('Кольори', 'Colours', 'Цвета'),
    'theme_day': ('Тема вдень', 'Day theme', 'Тема днём'),
    'theme_night': ('Тема вночі', 'Night theme', 'Тема ночью'),
    'now': ('Зараз', 'Now', 'Сейчас'),
    'by_time': ('За часом', 'By time', 'По времени'),
    'night_from': ('Ніч за часом: з', 'Night by time: from', 'Ночь по времени: с'),
    'to': ('до', 'to', 'до'),
    'cbg': ('Власні кольори: тло', 'Custom colours: background', 'Свои цвета: фон'),
    'cfg': ('Власні кольори: текст', 'Custom colours: text', 'Свои цвета: текст'),
    'dim': ('Затемнення екрана (також свайп угору/вниз уздовж лівого краю)',
            'Screen dimming (also swipe up/down along the left edge)',
            'Затемнение экрана (также свайп вверх/вниз по левому краю)'),
    'own': ('Власні', 'Custom', 'Свои'),
    'lang': ('Мова', 'Language', 'Язык'),
    'next': ('Вперед', 'Next', 'Вперёд'),
    'to_books': ('До книг', 'To books', 'К книгам'),
    'error': ('Помилка', 'Error', 'Ошибка'),
    'open_fail': ('Не вдалося відкрити: %s', 'Could not open: %s', 'Не удалось открыть: %s'),
    'not_found': ('Не знайдено', 'Not found', 'Не найдено'),
    'save_quote': ('Зберегти цитату', 'Save quote', 'Сохранить цитату'),
    'cancel': ('Скасувати', 'Cancel', 'Отмена'),
    'mb': ('МБ', 'MB', 'МБ'),
    'kb': ('КБ', 'KB', 'КБ'),
    'th_day': ('День', 'Day', 'День'),
    'th_paper': ('Папір', 'Paper', 'Бумага'),
    'th_gray': ('Сіра', 'Grey', 'Серая'),
    'th_green': ('Зелена', 'Green', 'Зелёная'),
    'th_night': ('Ніч', 'Night', 'Ночь'),
    'th_blue': ('Синя', 'Blue', 'Синяя'),
    'th_black': ('Чорна', 'Black', 'Чёрная'),
    # used by the reader's JavaScript
    'end_book': ('Кінець книги', 'End of the book', 'Конец книги'),
    'bm_added': ('Закладку додано', 'Bookmark added', 'Закладка добавлена'),
    'bm_removed': ('Закладку видалено', 'Bookmark removed', 'Закладка удалена'),
    'q_saved': ('Цитату збережено', 'Quote saved', 'Цитата сохранена'),
    'save_fail': ('Не вдалося зберегти', 'Could not save', 'Не удалось сохранить'),
    'dimming': ('Затемнення', 'Dimming', 'Затемнение'),
    'open_notes': ('Відкрити в примітках', 'Open in the notes', 'Открыть в примечаниях'),
    'settings': ('Налаштування', 'Settings', 'Настройки'),
    'root_h': ('Папка з книгами', 'Books folder', 'Папка с книгами'),
    'root_change': ('Змінити папку', 'Change the folder', 'Изменить папку'),
    'root_pick': ('Вибір папки з книгами', 'Pick the books folder', 'Выбор папки с книгами'),
    'root_use': ('Використати цю папку', 'Use this folder', 'Использовать эту папку'),
    'root_help': ('Книги — файли EPUB, PDF і FB2 у цій папці та її підпапках; перша підпапка — автор. Папки сервера (/media) доступні лише для читання: EPUB із їхніх FB2 зберігаються окремо, в export/fb2.',
                  'Books are the EPUB, PDF and FB2 files in this folder and its subfolders; the first subfolder is the author. The server\'s folders (/media) are read-only: EPUBs made from their FB2 files are kept apart, in export/fb2.',
                  'Книги — файлы EPUB, PDF и FB2 в этой папке и её подпапках; первая подпапка — автор. Папки сервера (/media) доступны только для чтения: EPUB из их FB2 хранятся отдельно, в export/fb2.'),
    'builtin': ('Вбудована папка books', 'The built-in books folder', 'Встроенная папка books'),
    'empty': ('Підпапок немає', 'No subfolders', 'Подпапок нет'),
    'who': ('Хто читає?', 'Who is reading?', 'Кто читает?'),
    'manage': ('Керувати профілями', 'Manage profiles', 'Управлять профилями'),
    'profiles': ('Профілі', 'Profiles', 'Профили'),
    'add': ('Додати', 'Add', 'Добавить'),
    'name': ('Ім’я', 'Name', 'Имя'),
    'save': ('Зберегти', 'Save', 'Сохранить'),
    'found': ('Знайдено: %d', 'Found: %d', 'Найдено: %d'),
    'reading_h': ('Читання', 'Reading', 'Чтение'),
    'reading_t': ('Шрифт, кольори, поля й решта — у книзі: дотик посередині → «Оформлення». Вони свої для кожного профілю на кожному пристрої; прогрес, закладки й цитати — свої для кожного профілю.',
                  'Font, colours, margins and the rest are set in a book: tap the middle → “Appearance”. They are per profile on each device; progress, bookmarks and quotes are per profile.',
                  'Шрифт, цвета, поля и остальное — в книге: тап посередине → «Оформление». Они свои для каждого профиля на каждом устройстве; прогресс, закладки и цитаты — свои для каждого профиля.'),
}
LANG_IDX = dict((k, i) for i, (k, _) in enumerate(LANGS))


def T(s, key):
    return TEXT[key][LANG_IDX.get(s.get('lg'), 0)]


def accept_lang(handler):
    """Initial language from the browser (uk / en / ru), Ukrainian otherwise."""
    for part in (handler.headers.get('Accept-Language') or '').lower().split(','):
        code = part.strip()[:2]
        if code in LANG_IDX:
            return code
    return 'uk'


# ----------------------------------------------------------------------------- library

def norm(s):
    return s.casefold().replace('ё', 'е')


def book_id(rel):
    return hashlib.sha1(rel.encode('utf-8')).hexdigest()[:12]


def root():
    """The books folder chosen in Settings (reader-data/config.json, also read by fb2-converter), else the built-in one."""
    try:
        r = load_json(CONFIG).get('root') or BOOKS
    except DataError:                            # logged; the built-in folder meanwhile (set_root will not save over it)
        r = BOOKS
    return r if isinstance(r, str) and os.path.isdir(r) else BOOKS


def set_root(path):
    with _lock:
        c = load_json(CONFIG)
        c['root'] = path
        save_json(CONFIG, c)
    _scan_cache.clear()


def allowed_root(path):
    path = os.path.normpath(path)
    return any(path == b or path.startswith(b + '/') for b in (BOOKS, HOST)) and os.path.isdir(path)


SCAN_TTL = 10                                   # seconds a library scan is reused (find_book runs on every request)
_scan_cache = {}
_scan_lock = threading.Lock()


def scan_cached():
    """The scan of the current root, shared (do not modify the dicts); rescanned after SCAN_TTL or a root change."""
    top = root()
    with _scan_lock:
        c = dict(_scan_cache)
        if c.get('root') == top and time.time() - c.get('t', 0) < SCAN_TTL:
            return c['books']
    books = scan_dirs(top)
    with _scan_lock:
        _scan_cache.update(root=top, t=time.time(), books=books)
    return books


def scan():
    """Books of the chosen folder (copies, free to annotate)."""
    return [dict(b) for b in scan_cached()]


def scan_dirs(top):
    """Books of the chosen folder (the author is the first folder), plus EPUBs made from its FB2 files elsewhere."""
    books, seen = [], set()
    for base in ([top, CONVERTED] if top != BOOKS else [top]):
        for d, dirs, files in os.walk(base):
            dirs[:] = [x for x in dirs if not x.startswith('.')]
            for f in files:
                if f.startswith('.') or '.' not in f:
                    continue
                title, ext = f.rsplit('.', 1)
                if ext.lower() not in EXTS:
                    continue
                path = os.path.join(d, f)
                rel = os.path.relpath(path, base).replace(os.sep, '/')
                if rel in seen:
                    continue
                if base == CONVERTED and not os.path.exists(os.path.join(top, rel[:-5]) + '.fb2') and \
                        not os.path.exists(os.path.join(top, rel[:-5]) + '.fb2.zip'):
                    continue                     # made from another folder's FB2
                seen.add(rel)
                author = rel.split('/')[0] if '/' in rel else ''
                st = os.stat(path)
                books.append(dict(id=book_id(rel), rel=rel, path=path, author=author, title=title,
                                  ext=ext.lower(), size=st.st_size, mtime=int(st.st_mtime)))
    books.sort(key=lambda b: (norm(b['author']), norm(b['title'])))
    return books


def find_book(bid):
    b = next((b for b in scan_cached() if b['id'] == bid), None)
    return dict(b) if b else None


def file_url(b):
    return '/read/%s/file/%s' % (b['id'], quote(b['rel'].rsplit('/', 1)[-1]))


def size_str(n, s=None):
    s = s or {}
    return ('%.1f ' % (n / 1048576.0) + T(s, 'mb')) if n >= 1048576 else ('%d ' % (n // 1024) + T(s, 'kb'))

# ----------------------------------------------------------------------------- stored data

_lock = threading.Lock()


class DataError(Exception):
    """A data file exists but cannot be read; nothing may be saved over it."""


_backed_up = set()


def backup_bad(path):
    """Keeps a copy of an unparsable data file (<name>.bad-<timestamp>), once per version of the file."""
    try:
        st = os.stat(path)
        if (path, st.st_mtime_ns, st.st_size) in _backed_up:
            return
        with open(path, 'rb') as src, open('%s.bad-%d' % (path, int(time.time())), 'wb') as dst:
            dst.write(src.read())
        _backed_up.add((path, st.st_mtime_ns, st.st_size))
    except OSError as ex:
        log.error('cannot back up %s: %s', path, ex)


def load_json(path):
    """The file's object; {} only if the file does not exist. Raises DataError if it cannot be read or parsed."""
    try:
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    except OSError as ex:
        log.error('cannot read %s: %s', path, ex)
        raise DataError('cannot read %s' % os.path.basename(path)) from ex
    except ValueError as ex:                     # broken JSON (or not UTF-8)
        data = ex
    if not isinstance(data, dict):
        log.error('%s is not a JSON object (%s); a copy is kept as .bad-*', path, data)
        backup_bad(path)
        raise DataError('%s is damaged' % os.path.basename(path))
    return data


def save_json(path, data):
    tmp = path + '.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def progress(uid):
    """{book path: {c: chapter, y: fraction, n: chapters, t: when}} of a profile."""
    return load_json(PROGRESS).get(uid, {})


def save_progress(uid, rel, chapter, y, total):
    with _lock:
        a = load_json(PROGRESS)
        p = a.setdefault(uid, {})
        old = p.get(rel, {})
        if old.get('c') != chapter and y is None:
            y = 0.0
        p[rel] = dict(c=chapter, y=old.get('y', 0.0) if y is None else y, n=total, t=time.time())
        save_json(PROGRESS, a)


def book_marks(uid, rel):
    return load_json(MARKS).get(uid, {}).get(rel, [])


def add_mark(uid, rel, kind, c, y, text):
    m = dict(id=hashlib.sha1(('%s%s%s' % (rel, time.time(), text)).encode()).hexdigest()[:10],
             k=kind, c=c, y=round(y, 4), x=text, t=int(time.time()))
    with _lock:
        d = load_json(MARKS)
        d.setdefault(uid, {}).setdefault(rel, []).append(m)
        save_json(MARKS, d)
    return m


def del_mark(uid, rel, mid):
    with _lock:
        d = load_json(MARKS)
        u = d.setdefault(uid, {})
        u[rel] = [m for m in u.get(rel, []) if m.get('id') != mid]
        if not u[rel]:
            del u[rel]
        save_json(MARKS, d)

# ----------------------------------------------------------------------------- profiles (as in Movies and Music)

COLORS = ['#e53935', '#1e88e5', '#43a047', '#fb8c00', '#8e24aa', '#00897b', '#6d4c41', '#3949ab']


def users():
    return load_json(PROFILES).get('users') or []


def add_user(name):
    with _lock:
        us = users()
        used = set(u['color'] for u in us)
        color = next((c for c in COLORS if c not in used), COLORS[len(us) % len(COLORS)])
        uid = 'p%d' % int(time.time() * 1000)
        us.append(dict(id=uid, name=name[:40], color=color))
        save_json(PROFILES, {'users': us})
    return uid


def ren_user(uid, name):
    with _lock:
        us = users()
        for u in us:
            if u['id'] == uid:
                u['name'] = name[:40]
        save_json(PROFILES, {'users': us})


def del_user(uid):
    with _lock:
        us = [u for u in users() if u['id'] != uid]
        if not us:
            return
        save_json(PROFILES, {'users': us})
        for path in (PROGRESS, MARKS):
            d = load_json(path)
            d.pop(uid, None)
            save_json(path, d)


def ensure_users():
    """The first profile; reading made before profiles existed (one progress and marks for everybody) becomes its own."""
    if users():
        return
    uid = add_user('Читач')
    with _lock:
        p = load_json(PROGRESS)
        if p and any(isinstance(v, dict) and 'c' in v for v in p.values()):
            save_json(PROGRESS, {uid: p})
        m = load_json(MARKS)
        if m and any(isinstance(v, list) for v in m.values()):
            save_json(MARKS, {uid: m})


def avatar(u, size=30):
    return {'size': size, 'fs': int(size * 0.5), 'color': u['color'], 'ini': (u['name'] or '?')[:1].upper()}

# ----------------------------------------------------------------------------- epub parsing

_cache = {}


def local(tag):
    return tag.rsplit('}', 1)[-1]


def parse_epub(path):
    """dict(spine=[zip paths], toc=[(level, label, path, frag)], titles={path: label},
    labels=[label per spine item], cum=[cumulative size fractions, len N+1])."""
    key = (path, os.path.getmtime(path))
    if key in _cache:
        return _cache[key]
    with zipfile.ZipFile(path) as z:
        info = read_epub(z)
    _cache.clear() if len(_cache) > 50 else None
    _cache[key] = info
    return info


def read_epub(z):
    """parse_epub's work on the open archive."""
    names = set(z.namelist())
    container = ET.fromstring(z.read('META-INF/container.xml'))
    opf_path = next(e.get('full-path') for e in container.iter() if e.get('full-path'))
    opf_dir = posixpath.dirname(opf_path)
    opf = ET.fromstring(z.read(opf_path))
    manifest, mtypes, covers, meta = {}, {}, [], {}
    nav_href = ncx_href = None
    for it in opf.iter():
        if local(it.tag) == 'item':
            href = posixpath.normpath(posixpath.join(opf_dir, unquote(it.get('href', ''))))
            manifest[it.get('id')] = href
            mtypes[href] = it.get('media-type') or ''
            props = (it.get('properties') or '').split()
            if 'nav' in props:
                nav_href = href
            if 'cover-image' in props:
                covers.append(href)
            if it.get('media-type') == 'application/x-dtbncx+xml':
                ncx_href = href
    # metadata (Dublin Core + Calibre) and the cover declared in it
    for it in opf.iter():
        tag, text = local(it.tag), ' '.join((it.text or '').split())
        if tag == 'meta':
            name, content = it.get('name'), it.get('content') or ''
            if name == 'cover' and content:
                covers.insert(0, manifest.get(content) or posixpath.normpath(posixpath.join(opf_dir, content)))
            elif name in ('calibre:series', 'calibre:series_index') and content:
                meta[name.split(':')[1]] = content
        elif tag in ('title', 'creator', 'publisher', 'language', 'date') and text:
            meta.setdefault(tag, text)
        elif tag == 'description' and (it.text or '').strip():
            meta.setdefault('description', it.text)
        elif tag == 'subject' and text:
            meta.setdefault('subjects', []).append(text)
        elif tag == 'reference' and it.get('type') == 'cover' and it.get('href'):
            meta['cover_page'] = posixpath.normpath(posixpath.join(opf_dir, unquote(it.get('href').split('#')[0])))
    for href, mt in mtypes.items():
        if mt.startswith('image/') and 'cover' in href.lower().rsplit('/', 1)[-1]:
            covers.append(href)
    spine = []
    for it in opf.iter():
        if local(it.tag) == 'spine' and it.get('toc') in manifest:
            ncx_href = manifest[it.get('toc')]
        if local(it.tag) == 'itemref' and manifest.get(it.get('idref')) in names:
            spine.append(manifest[it.get('idref')])

    toc = []

    def add(level, label, src, base):
        label = ' '.join((label or '').split())
        if not label or not src:
            return
        p, _, frag = src.partition('#')
        p = posixpath.normpath(posixpath.join(base, unquote(p)))
        toc.append((level, label, p, frag))

    try:
        if ncx_href and ncx_href in names:
            ncx = ET.fromstring(z.read(ncx_href))

            def walk(node, level):
                for ch in node:
                    if local(ch.tag) == 'navPoint':
                        label = ''.join(t.text or '' for t in ch.iter() if local(t.tag) == 'text')
                        src = next((c.get('src') for c in ch.iter() if local(c.tag) == 'content'), None)
                        add(level, label, src, posixpath.dirname(ncx_href))
                        walk(ch, level + 1)
            for nm in ncx.iter():
                if local(nm.tag) == 'navMap':
                    walk(nm, 0)
        elif nav_href and nav_href in names:
            doc = z.read(nav_href).decode('utf-8', 'replace')
            for m in re.finditer(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', doc, re.S):
                add(0, re.sub(r'<[^>]+>', '', html.unescape(m.group(2))), m.group(1),
                    posixpath.dirname(nav_href))
    except Exception:
        pass

    titles = {}
    for _, label, p, _ in toc:
        titles.setdefault(p, label)
    labels, cur = [], ''
    for p in spine:
        cur = titles.get(p, cur)
        labels.append(cur)
    sizes = [max(z.getinfo(p).file_size, 1) for p in spine]
    total, acc, cum = float(sum(sizes) or 1), 0, [0.0]
    for s in sizes:
        acc += s
        cum.append(round(acc / total, 6))
    # Cover candidates: declared cover, cover page image, "cover" files; then (marked
    # with a leading '?') images from the first pages, accepted only if portrait.
    def page_images(doc):
        try:
            t = z.read(doc).decode('utf-8', 'replace')
        except KeyError:
            return []
        base = posixpath.dirname(doc)
        return [posixpath.normpath(posixpath.join(base, unquote(u)))
                for u in re.findall(r'(?:src|xlink:href|href)\s*=\s*["\']([^"\'#]+\.(?:jpe?g|png|gif))', t, re.I)]
    if meta.get('cover_page') in names:
        covers += page_images(meta['cover_page'])
    for doc in spine[:3]:
        covers += ['?' + c for c in page_images(doc)]
    seen, cands = set(), []
    for c in covers:
        if c and c.lstrip('?') in names and c.lstrip('?') not in seen:
            seen.add(c.lstrip('?'))
            cands.append(c)
    return dict(spine=spine, toc=toc, titles=titles, labels=labels, cum=cum, meta=meta, covers=cands)


def book_pct(info, c, y):
    cum = info['cum']
    if not 0 <= c < len(cum) - 1:
        return 0.0
    return cum[c] + y * (cum[c + 1] - cum[c])


_thumb_lock = threading.Lock()


def thumb_file(b):
    """Path of the cached cover thumbnail (JPEG), or None if the book has no usable cover."""
    stem = os.path.join(THUMBS, '%s-%d' % (b['id'], b['mtime']))
    if os.path.exists(stem + '.jpg'):
        return stem + '.jpg'
    if os.path.exists(stem + '.none') or b['ext'] != 'epub':
        return None
    with _thumb_lock:
        if os.path.exists(stem + '.jpg'):
            return stem + '.jpg'
        os.makedirs(THUMBS, exist_ok=True)
        for old in os.listdir(THUMBS):          # drop thumbnails of older versions of this file
            if old.startswith(b['id'] + '-'):
                os.remove(os.path.join(THUMBS, old))
        try:
            im = cover_image(b['path'])
        except (zipfile.BadZipFile, zlib.error, NotImplementedError, ET.ParseError, KeyError, StopIteration) as ex:
            log.warning('no cover for %s: broken EPUB (%s)', b['rel'], ex)
            im = None                            # a broken book: no cover until the file changes
        except Exception:                        # transient (I/O...): no marker, try again next time
            log.exception('cover of %s failed', b['rel'])
            return None
        if im is None:
            open(stem + '.none', 'w').close()
            return None
        im.save(stem + '.jpg.tmp', 'JPEG', quality=82)
        os.replace(stem + '.jpg.tmp', stem + '.jpg')
        return stem + '.jpg'


def cover_image(path):
    """The cover thumbnail (a PIL image) of an EPUB, or None if it has no usable cover. Read errors propagate;
    a candidate that is not a decodable image is just skipped."""
    from PIL import Image
    info = parse_epub(path)
    with zipfile.ZipFile(path) as z:
        for cand in info['covers']:
            guess = cand.startswith('?')
            data = z.read(cand.lstrip('?'))
            try:
                im = Image.open(io.BytesIO(data))
                im.draft('RGB', (THUMB_SIZE[0] * 2, THUMB_SIZE[1] * 2))
                w, h = im.size
                if w < 80 or h < 80 or (guess and (h < 1.2 * w or w < 200)):
                    continue
                im = im.convert('RGB')
                im.thumbnail(THUMB_SIZE, Image.LANCZOS)
                return im
            except Exception:                    # not an image PIL can read (or a decompression bomb)
                continue
    return None


def warm_thumbs():
    for b in scan():
        try:
            thumb_file(b)
        except Exception:
            log.exception('thumbnail of %s failed', b['rel'])


def cover_url(b):
    return '/read/%s/cover.jpg?v=%d' % (b['id'], b['mtime'])


def plain_paras(text):
    text = re.sub(r'(?i)<br\s*/?>|</p>|</div>', '\n', text or '')
    text = html.unescape(re.sub(r'<[^>]+>', '', text))
    return [p for p in (' '.join(x.split()) for x in text.split('\n')) if p]


class _NoteParser(HTMLParser):
    """Collects the text of every element that has an id (paragraph breaks kept),
    skipping note titles/numbers and back links. An empty <a id> takes its parent's text."""
    BLOCK = {'p', 'div', 'br', 'li', 'section', 'aside', 'blockquote', 'tr', 'dd', 'dt'}
    SKIP = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'script', 'style', 'title'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.out, self.skip = [], {}, 0   # stack: [tag, id or None, parts, skipping]

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get('class') or '').lower()
        skipping = tag in self.SKIP or 'title' in cls or (tag == 'a' and '#' in (a.get('href') or ''))
        if tag in self.BLOCK:
            self.text('\n')
        if tag in VOID.split('|'):
            return
        self.stack.append([tag, a.get('id'), [], skipping])
        if skipping:
            self.skip += 1

    def handle_startendtag(self, tag, attrs):
        a = dict(attrs)
        if tag in self.BLOCK:
            self.text('\n')
        if a.get('id') and self.stack:           # <a id="n1"/>: the note is the parent element
            self.stack[-1].append(a['id'])

    def handle_endtag(self, tag):
        if tag in VOID.split('|') or not any(e[0] == tag for e in self.stack):
            return
        while self.stack:
            e = self.stack.pop()
            if e[3]:
                self.skip -= 1
            text = ''.join(e[2])
            ids = [e[1]] + e[4:] if e[1] else e[4:]
            if e[0] == 'a' and e[1] and not text.strip() and self.stack:
                self.stack[-1].append(e[1])          # empty anchor -> parent's text
                ids = e[4:]
            for i in ids:
                self.out.setdefault(i, text)
            if self.stack:
                self.stack[-1][2].append(text)
            if e[0] == tag:
                break
        if tag in self.BLOCK:
            self.text('\n')

    def text(self, t):
        if self.stack and not self.skip:
            self.stack[-1][2].append(t)

    def handle_data(self, data):
        self.text(re.sub(r'\s+', ' ', data))     # source line breaks are not paragraphs


_notes_cache = {}


def doc_notes(path, doc):
    """{id: [paragraphs]} for a document inside the EPUB (cached)."""
    key = (path, os.path.getmtime(path), doc)
    if key not in _notes_cache:
        if len(_notes_cache) > 30:
            _notes_cache.clear()
        p = _NoteParser()
        try:
            with zipfile.ZipFile(path) as z:
                p.feed(z.read(doc).decode('utf-8', 'replace'))
            p.close()
        except Exception:
            pass
        res = {}
        for i, text in p.out.items():
            paras = [' '.join(x.split()) for x in text.split('\n')]
            paras = [x for x in paras if x]
            if paras:
                paras[0] = re.sub(r'^\[?\d{1,4}\]?[.)]?\s+|^\*+\s*', '', paras[0]) or paras[0]
                res[i] = paras
        _notes_cache[key] = res
    return _notes_cache[key]


NOTE_TEXT = re.compile(r'^\s*(?:\[?\d{1,4}\]?|\*{1,4}|\[\*+\])\s*$')


def mark_notes(body, info, chap_path, bid, book_path):
    """Marks footnote links (<a href=..#id>[1]</a>) with class="fn" data-n and returns
    (body, {n: {'l': label, 'p': [paragraphs]}})."""
    notes = {}
    prefix = '/read/%s/' % bid

    def sub(m):
        attrs, href, inner = m.group(1) + m.group(3), m.group(2), m.group(4)
        label = html.unescape(re.sub(r'<[^>]+>', '', inner))
        if not NOTE_TEXT.match(label):
            return m.group(0)
        target, _, frag = html.unescape(href).partition('#')
        if not frag:
            return m.group(0)
        if not target:
            doc = chap_path
        elif target.startswith(prefix) and target[len(prefix):].isdigit() and int(target[len(prefix):]) < len(info['spine']):
            doc = info['spine'][int(target[len(prefix):])]
        else:
            return m.group(0)
        paras = doc_notes(book_path, doc).get(unquote(frag))
        if not paras:
            return m.group(0)
        n = str(len(notes))
        text = ' '.join(paras)
        notes[n] = dict(l=label.strip().strip('[]') or '*', p=paras if len(text) <= 8000 else [text[:8000] + '…'])
        return '<a class="fn" data-n="%s"%s href="%s"%s>%s</a>' % (n, m.group(1), m.group(2), m.group(3), inner)

    body = re.sub(r'<a\b([^>]*?)\shref="([^"]*)"([^>]*)>(.*?)</a>', sub, body, flags=re.S | re.I)
    # keep "word[1]." together: a line break before the reference or the punctuation after it
    # looks bad and breaks the page-bottom layout of the notes
    body = re.sub(r'([^\s<>]*)(<a class="fn"[^>]*>.*?</a>)([^\s<>]*)',
                  r'<span class="fnw">\1\2\3</span>', body, flags=re.S)
    return body, notes


VOID = 'area|base|br|col|embed|hr|img|input|link|meta|param|source|track|wbr|image|path|rect|circle|ellipse|line|polygon|polyline|use|stop'


# What a chapter may keep (an allowlist: EPUBs are untrusted); class and style go, the reader's own CSS applies.
SAFE_TAGS = {'a', 'abbr', 'article', 'aside', 'b', 'big', 'blockquote', 'br', 'caption', 'center', 'cite', 'code', 'col',
             'colgroup', 'dd', 'del', 'dfn', 'div', 'dl', 'dt', 'em', 'figcaption', 'figure', 'footer', 'h1', 'h2', 'h3',
             'h4', 'h5', 'h6', 'header', 'hr', 'i', 'img', 'ins', 'kbd', 'li', 'mark', 'ol', 'p', 'pre', 'q', 'rb', 'rp',
             'rt', 'rtc', 'ruby', 's', 'samp', 'section', 'small', 'span', 'strike', 'strong', 'sub', 'sup', 'table',
             'tbody', 'td', 'tfoot', 'th', 'thead', 'tr', 'tt', 'u', 'ul', 'var'}
SAFE_ATTRS = {'*': {'id', 'title', 'lang', 'dir'}, 'a': {'href', 'name'}, 'img': {'src', 'alt', 'width', 'height'},
              'td': {'colspan', 'rowspan'}, 'th': {'colspan', 'rowspan'}, 'col': {'span'}, 'colgroup': {'span'},
              'ol': {'start', 'type'}, 'li': {'value'}}
SAFE_SCHEMES = {'http', 'https', 'mailto'}       # relative URLs pass too (rewritten to /read/<id>/... below)
SVG_IMAGE = re.compile(r'<svg\b[^>]*>(?:(?!</svg>).)*?<image\b[^>]*?\s(?:xlink:)?href\s*=\s*(["\'])(.*?)\1.*?</svg>',
                       re.S | re.I)


def sanitize(body):
    """Untrusted chapter HTML -> safe HTML: an SVG cover wrapper becomes <img>, other SVG and MathML go."""
    body = SVG_IMAGE.sub(lambda m: '<img src=%s%s%s alt="">' % (m.group(1), m.group(2), m.group(1)), body)
    # XHTML self-closing non-void tags (<div/>, <a id="x"/>) confuse HTML parsers
    body = re.sub(r'<(?!(?:%s)\b)([a-zA-Z][\w:-]*)(\s[^<>]*?)?/>' % VOID, r'<\1\2></\1>', body)
    return nh3.clean(body, tags=SAFE_TAGS, attributes=SAFE_ATTRS, url_schemes=SAFE_SCHEMES,
                     clean_content_tags={'script', 'style', 'svg', 'math', 'noscript', 'template', 'iframe', 'object', 'title'})


def render_chapter(z, info, chap_path, bid):
    raw = z.read(chap_path)
    m = re.search(rb'encoding=["\']([\w-]+)', raw[:200])
    try:
        text = raw.decode(m.group(1).decode() if m else 'utf-8', 'replace')
    except LookupError:                          # an unknown encoding name
        text = raw.decode('utf-8', 'replace')
    m = re.search(r'<body[^>]*>(.*)</body>', text, re.S | re.I)
    body = sanitize(m.group(1) if m else text)
    spine_idx = dict((p, i) for i, p in enumerate(info['spine']))
    base = posixpath.dirname(chap_path)

    def fix(mt):
        attr, q, url = mt.group(1), mt.group(2), html.unescape(mt.group(3))
        if re.match(r'^[a-z][a-z0-9+.-]*:', url, re.I) or url.startswith('//'):
            return mt.group(0)
        p, _, frag = url.partition('#')
        if not p:
            return mt.group(0)
        target = posixpath.normpath(posixpath.join(base, unquote(p)))
        if target in spine_idx:
            new = '/read/%s/%d' % (bid, spine_idx[target]) + ('#' + frag if frag else '')
        else:
            new = '/read/%s/res/%s' % (bid, quote(target))
        return ' %s=%s%s%s' % (attr, q, E(new), q)

    body = re.sub(r'\s((?:xlink:)?href|src)\s*=\s*(["\'])(.*?)\2', fix, body, flags=re.I | re.S)
    return mark_notes(body, info, chap_path, bid, z.filename)

# ----------------------------------------------------------------------------- settings

FONTS = [
    ('georgia', 'Georgia', 'Georgia,"Times New Roman",serif'),
    ('times', 'Times', '"Times New Roman",Times,serif'),
    ('palatino', 'Palatino', 'Palatino,"Palatino Linotype","Book Antiqua",serif'),
    ('helvetica', 'Helvetica', '"Helvetica Neue",Helvetica,Arial,sans-serif'),
    ('verdana', 'Verdana', 'Verdana,Geneva,sans-serif'),
    ('courier', 'Courier', '"Courier New",Courier,monospace'),
]
FONT_CSS = dict((k, css) for k, _, css in FONTS)

# key, label, background, text, panel, accent
THEMES = [
    ('day', 'th_day', '#ffffff', '#1a1a1a', '#f0f0f0', '#0a64c8'),
    ('paper', 'th_paper', '#f4ecd8', '#3b2f22', '#e7d9bb', '#8a5a1c'),
    ('gray', 'th_gray', '#e4e4e4', '#202020', '#d2d2d2', '#245c9e'),
    ('green', 'th_green', '#dbe6d2', '#1f2b1c', '#c8d9bc', '#2f6b2a'),
    ('night', 'th_night', '#1c1c1c', '#a8a8a8', '#2b2b2b', '#7fa8d8'),
    ('blue', 'th_blue', '#0f1824', '#93a7bd', '#1b2838', '#6fa0d8'),
    ('black', 'th_black', '#000000', '#808080', '#161616', '#6f8fb8'),
]
THEME_KEYS = [t[0] for t in THEMES] + ['custom']
CUSTOM_BG = ['#ffffff', '#f7f3ea', '#f4ecd8', '#e8e8e8', '#dbe6d2', '#d9e4ee',
             '#333333', '#1c1c1c', '#101820', '#000000']
CUSTOM_FG = ['#000000', '#1a1a1a', '#3b2f22', '#1f2b1c', '#203040', '#555555',
             '#808080', '#a8a8a8', '#c8c8c8', '#e0d6c0']

# key: (kind, default, a, b, step)  kind: num | choice | color
SPEC = {
    'fs': ('num', 20, 12, 44, 1),          # font size, px
    'lh': ('num', 1.5, 1.0, 2.4, 0.05),    # line height
    'mh': ('num', 20, 0, 100, 4),          # side margins, px
    'mv': ('num', 8, 0, 80, 4),            # top/bottom margins, px
    'ind': ('num', 1.5, 0, 4, 0.5),        # paragraph indent, em
    'ps': ('num', 0.2, 0, 1.5, 0.1),       # space between paragraphs, em
    'nf': ('num', 22, 0, 23, 1),           # night from, hour
    'nto': ('num', 7, 0, 23, 1),           # night to, hour
    'dim': ('num', 0, 0, 80, 5),           # dimming overlay, %
    'ff': ('choice', 'georgia', [k for k, _, _ in FONTS]),
    'al': ('choice', 'justify', ['justify', 'left']),
    'hy': ('choice', '1', ['1', '0']),
    'md': ('choice', 'pages', ['pages', 'scroll']),
    'co': ('choice', 'auto', ['auto', '1', '2']),
    'st': ('choice', '1', ['1', '0']),
    'an': ('choice', 'slide', ['slide', 'none']),
    'tz': ('choice', 'lr', ['lr', 'fwd']),
    'dt': ('choice', 'paper', THEME_KEYS),
    'nt': ('choice', 'night', THEME_KEYS),
    'dn': ('choice', 'day', ['day', 'night', 'auto']),
    'fn': ('choice', 'pop', ['pop', 'page', 'link']),     # footnotes: pop-up layer / page bottom / follow the link
    'lv': ('choice', 'grid', ['grid', 'list']),            # library view
    'ls': ('choice', 'author', ['author', 'title', 'added', 'read']),  # library sort
    'lg': ('choice', 'uk', [k for k, _ in LANGS]),
    'cbg': ('color', '#f7f3ea'),
    'cfg': ('color', '#1a1a1a'),
}
NUM = dict((k, [v[2], v[3], v[4]]) for k, v in SPEC.items() if v[0] == 'num')


def set_value(s, k, v):
    spec = SPEC.get(k)
    if not spec:
        return
    if spec[0] == 'num':
        try:
            x = float(v)
        except ValueError:
            return
        _, _, a, b, step = spec
        x = min(b, max(a, round(x / step) * step))
        s[k] = int(round(x)) if float(step).is_integer() else round(x, 2)
    elif spec[0] == 'choice':
        if v in spec[2]:
            s[k] = v
    elif re.match(r'^#[0-9a-fA-F]{6}$', v):
        s[k] = v.lower()


def settings(handler):
    """Reading settings of this device and profile (a cookie per profile; the one from before profiles as the start)."""
    s = dict((k, v[1]) for k, v in SPEC.items())
    s['lg'] = accept_lang(handler)
    ck = cookies(handler)
    for k, v in parse_qsl(unquote(ck.get(scookie(handler.uid), ck.get('rs', '')))):
        set_value(s, k, v)
    return s


def scookie(uid):
    return 'rs_' + uid


def settings_cookie(s, uid):
    return '%s=%s; Path=/; Max-Age=31536000' % (scookie(uid), quote(urlencode(s), safe=''))


def cookies(handler):
    out = {}
    for part in (handler.headers.get('Cookie') or '').split(';'):
        name, _, val = part.strip().partition('=')
        if name:
            out[name] = val
    return out


def dyn_css(s):
    """Settings-dependent CSS; READER_JS has the same function (dynCss) for live changes."""
    h = 'auto' if s['hy'] == '1' else 'manual'
    return ('.text{font-family:%s;font-size:%spx;line-height:%s;-webkit-hyphens:%s;hyphens:%s}'
            '.text p{text-indent:%sem;margin:0 0 %sem;text-align:%s}'
            '.wrap{padding-left:%spx;padding-right:%spx}'
            'html.t-custom body{background:%s;color:%s}html.t-custom .pnl{background-color:%s;color:%s}'
            'html.t-custom #fnl{background:%s;color:%s}#fnl{font-family:%s;font-size:%dpx}'
            % (FONT_CSS[s['ff']], s['fs'], s['lh'], h, h, s['ind'], s['ps'], s['al'],
               s['mh'], s['mh'], s['cbg'], s['cfg'], s['cbg'], s['cfg'], rgba(s['cbg'], .94), s['cfg'],
               FONT_CSS[s['ff']], max(14, round(s['fs'] * .85))))


def rgba(hexcolor, a):
    h = hexcolor.lstrip('#')
    return 'rgba(%d,%d,%d,%s)' % (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def theme_css():
    out = []
    for k, _, bg, fg, pn, ac in THEMES:
        out.append('html.t-%s body{background:%s;color:%s}html.t-%s a{color:%s}'
                   'html.t-%s .pnl{background:%s;color:%s}html.t-%s .o.on{background:%s;color:%s}'
                   'html.t-%s #pbf{background:%s}html.t-%s .pnl a{color:%s}'
                   'html.t-%s #fnl{background:%s;color:%s}'
                   % (k, bg, fg, k, ac, k, pn, fg, k, ac, bg, k, ac, k, fg, k, rgba(bg, .94), fg))
    ac = '#3d7cc9'
    out.append('html.t-custom a{color:%s}html.t-custom .pnl{background-image:linear-gradient('
               'rgba(128,128,128,.14),rgba(128,128,128,.14))}html.t-custom .o.on{background:%s;color:#fff}'
               'html.t-custom #pbf{background:%s}html.t-custom .pnl a{color:inherit}' % (ac, ac, ac))
    return ''.join(out)


THEME_CSS = theme_css()

# ----------------------------------------------------------------------------- pages (Jinja2 templates)

HERE = os.path.dirname(os.path.abspath(__file__))
SHARED = os.environ.get('SHARED', '/shared')
P = '/read/'                       # the app's own address; the library is also at /books/ (nginx)
STATIC = {}
for _d in (os.path.join(SHARED, 'static'), os.path.join(HERE, 'static')):
    for _n in ('base.css', 'lib.css', 'lib.js', 'reader.css', 'reader.js'):
        if os.path.exists(os.path.join(_d, _n)):
            with open(os.path.join(_d, _n), 'rb') as _fh:
                _b = _fh.read()
            STATIC[_n] = (_b, hashlib.sha1(_b).hexdigest()[:10])


def static(n):
    return '%sstatic/%s?v=%s' % (P, n, STATIC[n][1])


ENV = jinja2.Environment(loader=jinja2.FileSystemLoader([os.path.join(HERE, 'templates'), os.path.join(SHARED, 'templates')]),
                         autoescape=True, trim_blocks=True, lstrip_blocks=True)
REQ = threading.local()
ENV.globals.update(P=P, static=static, t=lambda k: T(REQ.s, k), langs=LANGS, file_url=lambda b: file_url(b),
                   cover_url=lambda b: cover_url(b), ph_style=lambda b: placeholder_style(b), size=lambda n: size_str(n, REQ.s))
ENV.filters['js'] = lambda o: Markup(js_json(o))


def render(tpl, title, **ctx):
    s = REQ.s
    me = next((u for u in users() if u['id'] == REQ.uid), None)
    return ENV.get_template(tpl).render(title=title, lg=s['lg'], s=s, me=avatar(me) if me else None, **ctx)


def placeholder_style(b):
    return 'background-color:hsl(%d,28%%,40%%)' % (int(b['id'][:4], 16) % 360)


def book_href(b):
    return ('/read/%s/toc' % b['id']) if b['ext'] == 'epub' else file_url(b)


def fmt_date(t):
    return time.strftime('%d.%m.%Y', time.localtime(t))


LIB_SORTS = ('author', 'title', 'added', 'read')


def library(h, q=''):
    """All books (covers or a list, sorted, grouped by author in the list), "Continue reading" on top."""
    s = REQ.s
    books = scan()
    prog = progress(REQ.uid)

    def pct_of(b):
        v = prog.get(b['rel'])
        if not v or b['ext'] != 'epub':
            return None
        try:
            return min(100, int(100 * book_pct(parse_epub(b['path']), v.get('c', 0), v.get('y', 0))))
        except Exception:
            return None
    for b in books:
        b['pct'] = pct_of(b)
        b['href'] = book_href(b)
        b['key'] = norm(b['author'] + ' ' + b['title'])
    by_rel = dict((b['rel'], b) for b in books)
    recent = [by_rel[rel] for _, rel in sorted(((v.get('t', 0), rel) for rel, v in prog.items() if rel in by_rel),
                                                reverse=True)][:8]
    key = {'title': lambda b: norm(b['title']), 'added': lambda b: -b['mtime'],
           'read': lambda b: -prog.get(b['rel'], {}).get('t', 0)}.get(s['ls'])
    if key:
        books = sorted(books, key=key)
    if q:
        nq = norm(q)
        books = [b for b in books if nq in b['key']]
    groups = []
    if s['ls'] == 'author' and s['lv'] == 'list':
        for b in books:
            if not groups or groups[-1][0] != b['author']:
                groups.append((b['author'], []))
            groups[-1][1].append(b)
    else:
        groups = [(None, books)]
    return render('library.html', T(s, 'books'), nav='lib', q=q, recent=[] if q else recent, groups=groups, total=len(books),
                  sorts=LIB_SORTS)


def book_page(h, b, info):
    s = REQ.s
    marks = book_marks(REQ.uid, b['rel'])
    prog = progress(REQ.uid).get(b['rel'], {})
    meta = info.get('meta', {})
    facts = []
    if meta.get('series'):
        idx = meta.get('series_index', '')
        try:
            idx = ('%g' % float(idx)) if idx else ''
        except ValueError:
            pass
        facts.append(T(s, 'series') + ': %s%s' % (meta['series'], (' #' + idx) if idx else ''))
    year = re.match(r'\d{4}', meta.get('date', ''))
    pub = ', '.join(x for x in (meta.get('publisher', ''), year.group(0) if year and year.group(0) > '0101' else '') if x)
    if pub:
        facts.append(pub)
    facts.append('EPUB · %s · %s' % (size_str(b['size'], s), T(s, 'chapters') % len(info['spine'])))
    if prog:
        facts.append(T(s, 'read_pct') % int(100 * book_pct(info, prog.get('c', 0), prog.get('y', 0))))
    idx = dict((p, i) for i, p in enumerate(info['spine']))
    toc = [(lvl, label, idx[p], frag) for lvl, label, p, frag in info['toc'] if p in idx]
    if not toc:
        toc = [(0, T(s, 'part') % (i + 1), i, '') for i in range(len(info['spine']))]

    def rows(kind):
        out = []
        for m in sorted((m for m in marks if m['k'] == kind), key=lambda m: (m['c'], m['y'])):
            raw = m.get('x') or ''
            out.append(dict(m, label=info['labels'][m['c']] if m['c'] < len(info['labels']) else '',
                            text=raw if kind == 'q' or len(raw) <= 140 else raw[:140] + '…',
                            pct=100 * book_pct(info, m['c'], m['y']), date=fmt_date(m.get('t', 0))))
        return out
    return render('book.html', b['title'], nav='book', b=b, facts=facts, desc=plain_paras(meta.get('description')),
                  subjects=', '.join(meta.get('subjects', [])[:8]), toc=toc, cur=prog.get('c', -1), prog=prog,
                  bms=rows('b'), qs=rows('q'), back=True, here='/read/%s/toc' % b['id'])


SVG = {
    'back': '<svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg>',
    'bm': '<svg viewBox="0 0 24 24"><path d="M6 3h12v18l-6-5-6 5z"/></svg>',
    'toc': '<svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h10"/></svg>',
    'marks': '<svg viewBox="0 0 24 24"><path d="M7 3h10v16l-5-4-5 4z"/><path d="M10 8h4"/></svg>',
    'aa': '<svg viewBox="0 0 24 24"><path d="M3 19l5-14 5 14M5 14h6M14 19l3.5-9 3.5 9M15.3 16h4.4"/></svg>',
    'moon': '<svg viewBox="0 0 24 24"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>',
    'sun': '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
}
JS_TEXT = ['end_book', 'bm_added', 'bm_removed', 'q_saved', 'save_fail', 'dimming', 'open_notes', 'part', 'day', 'night']


def chapter_page(h, b, info, n, y, last=False):
    """A chapter: the text (paged by reader.js), the status lines, the menu and the settings sheet; without JavaScript
    a plain page with links."""
    s = REQ.s
    with zipfile.ZipFile(b['path']) as z:
        body, notes = render_chapter(z, info, info['spine'][n], b['id'])
    total = len(info['spine'])
    save_progress(REQ.uid, b['rel'], n, None, total)
    label = info['labels'][n]
    data = dict(b=b['id'], c=n, n=total, y=y, last=last, s=s, cum=info['cum'], titles=info['labels'], ck=scookie(REQ.uid),
                marks=book_marks(REQ.uid, b['rel']), notes=notes, num=NUM, t=dict((k, T(s, k)) for k in JS_TEXT), fonts=FONT_CSS,
                svg=dict(sun=SVG['sun'], moon=SVG['moon']))
    night = s['dn'] == 'night'
    return ENV.get_template('read.html').render(
        title='%s — %s' % (b['title'], label or ('%d / %d' % (n + 1, total))), lg=s['lg'], s=s, b=b, n=n, total=total,
        label=label, body=Markup(body), data=data,
        theme=s['nt'] if night else s['dt'], css=theme_css_all(s), here='/read/%s/%d' % (b['id'], n), svg=SVG, fonts=FONTS,
        themes=THEMES, cbg=CUSTOM_BG, cfg=CUSTOM_FG)


def theme_css_all(s):
    return Markup(THEME_CSS), Markup(dyn_css(s))


def set_href(back, **kw):
    return '/read/_set?%s&r=%s' % (urlencode(kw), quote(back, safe=''))


ENV.globals['set_href'] = set_href


def p_settings(h, msg=''):
    s = REQ.s
    r = root()
    return render('settings.html', T(s, 'settings'), nav='settings', n_books=len(scan()), msg=msg, back=True,
                  root={'path': r, 'name': T(s, 'builtin') if r == BOOKS else os.path.basename(r), 'own': r == BOOKS,
                        'rw': os.access(r, os.W_OK)})


def p_browse(h, cur):
    """The folder picker for the books folder (as in Movies and Music): the built-in folder or one of the host's."""
    cur = os.path.normpath(cur or root())
    if not allowed_root(cur):
        cur = HOST if os.path.isdir(HOST) else BOOKS
    base = BOOKS if cur == BOOKS or cur.startswith(BOOKS + '/') else HOST
    try:
        subs = sorted((x for x in os.listdir(cur) if not x.startswith('.') and x != '@eaDir' and os.path.isdir(os.path.join(cur, x))),
                      key=norm)
    except OSError:
        subs = []
    up = os.path.dirname(cur) if cur != base else ''
    return render('browse.html', T(REQ.s, 'root_pick'), nav='settings', cur=cur, up=up, subs=[(x, os.path.join(cur, x)) for x in subs],
                  bases=[(T(REQ.s, 'builtin'), BOOKS)] + ([(HOST, HOST)] if os.path.isdir(HOST) else []), back=True)


def p_who(h, manage):
    us = [dict(u, av=avatar(u, 96), on=u['id'] == REQ.uid) for u in users()]
    return render('who.html', T(REQ.s, 'who'), nav='who', users=us, manage=manage, can_del=len(us) > 1, back=True)


def p_error(h, text):
    return render('error.html', T(REQ.s, 'error'), nav='', text=text)


# ----------------------------------------------------------------------------- http


ICONS = {
    '/read/_icon.png': ('book-icon.png', 'image/png'),          # iOS home screen
    '/read/_favicon.png': ('favicon-32.png', 'image/png'),
    '/read/_favicon.ico': ('favicon.ico', 'image/x-icon'),    # also served as /favicon.ico by nginx
}


MAX_BODY = 1 << 20                               # POST bodies (a quote is at most 3000 characters)
MAX_RES = 50 << 20                               # an EPUB member served by res/ (zip bombs)
RES_TYPES = {'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png', 'gif': 'image/gif', 'webp': 'image/webp',
             'bmp': 'image/bmp', 'svg': 'image/svg+xml', 'ttf': 'font/ttf', 'otf': 'font/otf', 'woff': 'font/woff',
             'woff2': 'font/woff2', 'css': 'text/css; charset=utf-8'}


def res_headers(name):
    """(Content-Type, extra headers) of an EPUB member: images, fonts and CSS as such, anything else (XHTML, scripts)
    only as a download, so nothing from a book runs on this origin."""
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    hd = {'Cache-Control': 'max-age=86400', 'X-Content-Type-Options': 'nosniff'}
    if ext not in RES_TYPES:
        hd['Content-Disposition'] = "attachment; filename*=UTF-8''" + quote(posixpath.basename(name))
        return 'application/octet-stream', hd
    if ext == 'svg':                             # still shows in <img>; opened directly, its scripts cannot run
        hd['Content-Security-Policy'] = "sandbox; default-src 'none'; style-src 'unsafe-inline'"
    return RES_TYPES[ext], hd


def safe_back(url, default=''):
    """A local path to redirect to, else default (not //host, /\\host or anything with control characters)."""
    if not url.startswith('/') or url[1:2] in ('/', '\\') or any(ord(ch) < 32 or ord(ch) == 127 for ch in url):
        return default
    return url


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        pass

    def send(self, code, body=b'', ctype='text/html; charset=utf-8', headers=None):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def redirect(self, url, cookies=(), code=302):
        self.send_response(code)
        for c in cookies:
            self.send_header('Set-Cookie', c)
        self.send_header('Location', url)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', '0')
        self.end_headers()

    def html(self, s, code=200):
        self.send(code, s, headers={'Cache-Control': 'no-cache'})

    def begin(self):
        """Who reads (the profile cookie "bu", else the first profile) and their settings, for this request."""
        ensure_users()
        ids = [u['id'] for u in users()]
        uid = cookies(self).get('bu', '')
        self.uid = REQ.uid = uid if uid in ids else ids[0]
        self.s = REQ.s = settings(self)

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= MAX_BODY:
            self.close_connection = True         # the body is not read
            return self.send(413 if n > MAX_BODY else 400, 'bad request body', 'text/plain', {'Connection': 'close'})
        try:
            self.begin()
            self.post(parse_qs(self.rfile.read(n).decode('utf-8', 'replace')) if n else {})
        except Exception:
            log.exception('POST %s failed', self.path)
            self.send(500, 'error', 'text/plain')

    def post(self, form):
        u = urlsplit(self.path)
        q = parse_qs(u.query)
        f = lambda k: (form.get(k) or [''])[0]
        if u.path == '/read/api/profile':
            a, name = f('a'), f('name').strip()
            if a == 'add' and name:
                add_user(name)
            elif a == 'ren' and name:
                ren_user(f('u'), name)
            elif a == 'del' and len(users()) > 1:
                del_user(f('u'))
            return self.redirect(P + 'who?m=1', code=303)
        if u.path == '/read/settings':
            s = self.s
            if f('lg'):
                set_value(s, 'lg', f('lg'))
            if f('root') and allowed_root(f('root')):
                set_root(os.path.normpath(f('root')))
            REQ.s = s
            return self.redirect(P + 'settings', [settings_cookie(s, self.uid)], code=303)
        b = find_book(q.get('b', [''])[0])
        if not b or b['ext'] != 'epub':
            return self.send(404, 'not found', 'text/plain')
        if u.path == '/read/_pos':
            try:
                c, y = int(q['c'][0]), max(0.0, min(1.0, float(q['y'][0])))
            except Exception:
                return self.send(400, 'bad request', 'text/plain')
            total = len(parse_epub(b['path'])['spine'])
            if 0 <= c < total:
                try:
                    save_progress(self.uid, b['rel'], c, y, total)
                except Exception:
                    log.exception('saving the position in %s failed', b['rel'])
                    return self.send(500, 'not saved', 'text/plain')
            return self.send(204)
        if u.path == '/read/_mark':
            if 'del' in q:
                del_mark(self.uid, b['rel'], q['del'][0])
                back = safe_back(q.get('r', [''])[0])
                return self.redirect(back, code=303) if back else self.send(204)
            try:
                c, y, k = int(q['c'][0]), max(0.0, min(1.0, float(q['y'][0]))), q['k'][0]
            except Exception:
                return self.send(400, 'bad request', 'text/plain')
            total = len(parse_epub(b['path'])['spine'])
            if k not in ('b', 'q') or not 0 <= c < total:
                return self.send(400, 'bad request', 'text/plain')
            text = ' '.join(f('x').split())[:3000 if k == 'q' else 200]
            m = add_mark(self.uid, b['rel'], k, c, y, text)
            return self.send(200, json.dumps(m, ensure_ascii=False), 'application/json; charset=utf-8')
        self.send(404, 'not found', 'text/plain')

    def do_GET(self):
        try:
            self.begin()
            self.route()
        except Exception as ex:  # never leak a traceback page to the browser
            import traceback
            traceback.print_exc()
            if not hasattr(self, 's'):            # failed before the profile was known (reader-data unreadable…)
                return self.send(500, 'error: %s' % ex, 'text/plain; charset=utf-8')
            self.html(p_error(self, T(self.s, 'open_fail') % str(ex)), 500)

    def route(self):
        u = urlsplit(self.path)
        path, q = unquote(u.path), parse_qs(u.query)
        if path in ('/books', '/books/', '/read', '/read/'):
            return self.html(library(self))
        if path == '/read/search':
            return self.html(library(self, q.get('q', [''])[0].strip()))
        if path in ICONS:
            name, ctype = ICONS[path]
            with open(os.path.join(HERE, name), 'rb') as fh:
                return self.send(200, fh.read(), ctype, {'Cache-Control': 'max-age=604800'})
        if path.startswith('/read/static/') and path[13:] in STATIC:
            n = path[13:]
            return self.send(200, STATIC[n][0], 'text/css; charset=utf-8' if n.endswith('.css') else 'application/javascript; charset=utf-8',
                             {'Cache-Control': 'max-age=31536000'})
        if path == '/read/who':
            return self.html(p_who(self, q.get('m', [''])[0] == '1'))
        if path == '/read/api/use':
            uid = q.get('u', [''])[0]
            if uid in [x['id'] for x in users()]:
                return self.redirect('/books/', ['bu=%s; Path=/; Max-Age=31536000' % uid])
            return self.redirect(P + 'who')
        if path == '/read/settings':
            return self.html(p_settings(self))
        if path == '/read/settings/browse':
            return self.html(p_browse(self, q.get('p', [''])[0]))
        if path == '/read/_set':
            back = safe_back(q.get('r', ['/books/'])[0], '/books/')
            s = self.s
            for k, v in q.items():
                set_value(s, k, v[0])
            return self.redirect(back, [settings_cookie(s, self.uid)])
        m = re.match(r'^/read/([0-9a-f]{12})/(.*)$', path)
        if not m:
            return self.html(p_error(self, T(self.s, 'not_found')), 404)
        b = find_book(m.group(1))
        if not b:
            return self.redirect('/books/')
        rest = m.group(2)
        if rest.startswith('file/'):
            ctype = {'epub': 'application/epub+zip', 'pdf': 'application/pdf'}.get(b['ext'], 'application/octet-stream')
            hd = {'Cache-Control': 'max-age=3600'}
            if 'dl' in q:
                hd['Content-Disposition'] = "attachment; filename*=UTF-8''" + quote(b['rel'].rsplit('/', 1)[-1])
            with open(b['path'], 'rb') as fh:
                return self.send(200, fh.read(), ctype, hd)
        if b['ext'] != 'epub':
            return self.redirect(file_url(b))
        info = parse_epub(b['path'])
        if rest == '':
            p = progress(self.uid).get(b['rel'])
            if p and 0 <= p.get('c', -1) < len(info['spine']):
                return self.redirect('/read/%s/%d?y=%.4f' % (b['id'], p['c'], p.get('y', 0)))
            return self.redirect('/read/%s/0' % b['id'])
        if rest == 'toc':
            return self.html(book_page(self, b, info))
        if rest == 'cover.jpg':
            f = thumb_file(b)
            if not f:
                return self.send(404, 'no cover', 'text/plain', {'Cache-Control': 'max-age=3600'})
            with open(f, 'rb') as fh:
                return self.send(200, fh.read(), 'image/jpeg', {'Cache-Control': 'max-age=2592000'})
        if rest.startswith('res/'):
            return self.res(b, posixpath.normpath(rest[4:]))
        if rest.isdigit() and int(rest) < len(info['spine']):
            try:
                y = max(0.0, min(1.0, float(q.get('y', ['0'])[0])))
            except ValueError:
                y = 0.0
            return self.html(chapter_page(self, b, info, int(rest), y, last='last' in q))
        return self.redirect('/read/%s/' % b['id'])

    def res(self, b, name):
        """A resource inside the EPUB (images of a chapter)."""
        with zipfile.ZipFile(b['path']) as z:
            try:
                zi = z.getinfo(name)
            except KeyError:
                return self.send(404, 'not found', 'text/plain')
            if zi.file_size > MAX_RES:
                return self.send(413, 'too large', 'text/plain')
            data = z.read(zi)
        ctype, hd = res_headers(name)
        return self.send(200, data, ctype, hd)


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s: %(message)s')
    os.makedirs(DATA, exist_ok=True)
    try:
        ensure_users()
    except DataError:                            # logged; requests answer with an error until the file is fixed
        pass
    threading.Thread(target=warm_thumbs, daemon=True).start()
    srv = ThreadingHTTPServer(('0.0.0.0', 8090), Handler)
    srv.daemon_threads = True
    print('reader listening on :8090', flush=True)
    srv.serve_forever()
