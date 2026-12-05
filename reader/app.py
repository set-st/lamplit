#!/usr/bin/env python3
"""Tiny server-side book reader that works in any browser (down to iOS 8 Safari).

EPUB chapters are rendered on the server into plain HTML pages, so reading works
even without JavaScript. With JavaScript (ES5 only) the chapter is paginated to the
exact screen and gets an AlReader-like interface: status lines, a menu on a centre
tap with a slider over the whole book, a settings sheet, day/night themes (with a
schedule), dimming by swiping the left edge, bookmarks and quotes.

Routes (behind nginx):
  /books/                         library page (search, Read / Download, Continue)
  /read/<id>/                     continue reading (or start)
  /read/<id>/<n>                  chapter n (0-based spine index), ?y=<fraction>, ?last=1
  /read/<id>/toc                  table of contents, bookmarks and quotes
  /read/<id>/res/<path>           images and other resources inside the EPUB
  /read/_set?k=v&r=<url>          change settings without JS (cookie), then redirect back
  POST /read/_pos?b&c&y           save reading position
  POST /read/_mark?b&c&y&k  x=..  add a bookmark (k=b) or quote (k=q); returns JSON
  POST /read/_mark?b&del=<id>[&r] delete a mark
Files themselves are served by nginx at /books/<path>.
"""
import hashlib, html, io, json, mimetypes, os, posixpath, re, threading, time, zipfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from string import Template
from urllib.parse import parse_qs, parse_qsl, quote, unquote, urlencode, urlsplit

BOOKS = os.environ.get('BOOKS', '/books')
DATA = os.environ.get('DATA', '/data')
PROGRESS = os.path.join(DATA, 'progress.json')
MARKS = os.path.join(DATA, 'marks.json')
THUMBS = os.path.join(DATA, 'thumbs')
THUMB_SIZE = (300, 450)
EXTS = ('epub', 'pdf')
E = html.escape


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
}
JS_TEXT = ['end_book', 'bm_added', 'bm_removed', 'q_saved', 'save_fail', 'dimming', 'open_notes',
           'part', 'day', 'night']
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


def scan():
    books = []
    for d, dirs, files in os.walk(BOOKS):
        dirs[:] = [x for x in dirs if not x.startswith('.')]
        for f in files:
            if f.startswith('.') or '.' not in f:
                continue
            title, ext = f.rsplit('.', 1)
            if ext.lower() not in EXTS:
                continue
            rel = os.path.relpath(os.path.join(d, f), BOOKS).replace(os.sep, '/')
            author = rel.split('/')[0] if '/' in rel else ''
            st = os.stat(os.path.join(d, f))
            books.append(dict(id=book_id(rel), rel=rel, author=author, title=title,
                              ext=ext.lower(), size=st.st_size, mtime=int(st.st_mtime)))
    books.sort(key=lambda b: (norm(b['author']), norm(b['title'])))
    return books


def find_book(bid):
    for b in scan():
        if b['id'] == bid:
            return b
    return None


def file_url(b):
    return '/books/' + quote(b['rel'])


def size_str(n, s=None):
    s = s or {}
    return ('%.1f ' % (n / 1048576.0) + T(s, 'mb')) if n >= 1048576 else ('%d ' % (n // 1024) + T(s, 'kb'))

# ----------------------------------------------------------------------------- stored data

_lock = threading.Lock()


def load_json(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_json(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.replace(tmp, path)


def save_progress(rel, chapter, y, total):
    with _lock:
        p = load_json(PROGRESS)
        old = p.get(rel, {})
        if old.get('c') != chapter and y is None:
            y = 0.0
        p[rel] = dict(c=chapter, y=old.get('y', 0.0) if y is None else y, n=total, t=time.time())
        save_json(PROGRESS, p)


def book_marks(rel):
    return load_json(MARKS).get(rel, [])


def add_mark(rel, kind, c, y, text):
    m = dict(id=hashlib.sha1(('%s%s%s' % (rel, time.time(), text)).encode()).hexdigest()[:10],
             k=kind, c=c, y=round(y, 4), x=text, t=int(time.time()))
    with _lock:
        d = load_json(MARKS)
        d.setdefault(rel, []).append(m)
        save_json(MARKS, d)
    return m


def del_mark(rel, mid):
    with _lock:
        d = load_json(MARKS)
        d[rel] = [m for m in d.get(rel, []) if m.get('id') != mid]
        if not d[rel]:
            del d[rel]
        save_json(MARKS, d)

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
    z = zipfile.ZipFile(path)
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
    info = dict(spine=spine, toc=toc, titles=titles, labels=labels, cum=cum, meta=meta, covers=cands)
    _cache.clear() if len(_cache) > 50 else None
    _cache[key] = info
    return info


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
        from PIL import Image
        os.makedirs(THUMBS, exist_ok=True)
        for old in os.listdir(THUMBS):          # drop thumbnails of older versions of this file
            if old.startswith(b['id'] + '-'):
                os.remove(os.path.join(THUMBS, old))
        path = os.path.join(BOOKS, b['rel'])
        try:
            info = parse_epub(path)
            with zipfile.ZipFile(path) as z:
                for cand in info['covers']:
                    guess = cand.startswith('?')
                    try:
                        im = Image.open(io.BytesIO(z.read(cand.lstrip('?'))))
                        im.draft('RGB', (THUMB_SIZE[0] * 2, THUMB_SIZE[1] * 2))
                        w, h = im.size
                        if w < 80 or h < 80 or (guess and (h < 1.2 * w or w < 200)):
                            continue
                        im = im.convert('RGB')
                        im.thumbnail(THUMB_SIZE, Image.LANCZOS)
                        im.save(stem + '.jpg.tmp', 'JPEG', quality=82)
                        os.replace(stem + '.jpg.tmp', stem + '.jpg')
                        return stem + '.jpg'
                    except Exception:
                        continue
        except Exception:
            pass
        open(stem + '.none', 'w').close()
        return None


def warm_thumbs():
    for b in scan():
        try:
            thumb_file(b)
        except Exception:
            pass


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
        notes[n] = dict(l=label.strip().strip('[]') or '*', p=paras if len(text) <= 1200 else [text[:1200] + '…'])
        return '<a class="fn" data-n="%s"%s href="%s"%s>%s</a>' % (n, m.group(1), m.group(2), m.group(3), inner)

    body = re.sub(r'<a\b([^>]*?)\shref="([^"]*)"([^>]*)>(.*?)</a>', sub, body, flags=re.S | re.I)
    # keep "word[1]." together: a line break before the reference or the punctuation after it
    # looks bad and breaks the page-bottom layout of the notes
    body = re.sub(r'([^\s<>]*)(<a class="fn"[^>]*>.*?</a>)([^\s<>]*)',
                  r'<span class="fnw">\1\2\3</span>', body, flags=re.S)
    return body, notes


VOID = 'area|base|br|col|embed|hr|img|input|link|meta|param|source|track|wbr|image|path|rect|circle|ellipse|line|polygon|polyline|use|stop'


def render_chapter(z, info, chap_path, bid):
    raw = z.read(chap_path)
    m = re.search(rb'encoding=["\']([\w-]+)', raw[:200])
    text = raw.decode(m.group(1).decode() if m else 'utf-8', 'replace')
    m = re.search(r'<body[^>]*>(.*)</body>', text, re.S | re.I)
    body = m.group(1) if m else text
    body = re.sub(r'<(script|style)\b.*?</\1>', '', body, flags=re.S | re.I)
    body = re.sub(r'<link\b[^>]*>', '', body, flags=re.I)
    body = re.sub(r'\son\w+\s*=\s*("[^"]*"|\'[^\']*\')', '', body, flags=re.I)
    body = re.sub(r'\s(class|style)\s*=\s*("[^"]*"|\'[^\']*\')', '', body, flags=re.I)
    # XHTML self-closing non-void tags (<div/>, <a id="x"/>) confuse HTML parsers
    body = re.sub(r'<(?!(?:%s)\b)([a-zA-Z][\w:-]*)(\s[^<>]*?)?/>' % VOID, r'<\1\2></\1>', body)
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
    s = dict((k, v[1]) for k, v in SPEC.items())
    s['lg'] = accept_lang(handler)
    for part in (handler.headers.get('Cookie') or '').split(';'):
        name, _, val = part.strip().partition('=')
        if name == 'rs':
            for k, v in parse_qsl(unquote(val)):
                set_value(s, k, v)
    return s


def settings_cookie(s):
    return 'rs=%s; Path=/; Max-Age=31536000' % quote(urlencode(s), safe='')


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

BASE_CSS = '''
html{-webkit-text-size-adjust:100%}
body{margin:0;font:17px -apple-system,"Helvetica Neue",Helvetica,Arial,sans-serif}
a{text-decoration:none}
.bar{padding:6px 8px;border-bottom:1px solid rgba(128,128,128,.25);font-size:15px;line-height:34px}
.bar a,.btn{display:inline-block;padding:0 10px;margin:2px;border-radius:6px;background:rgba(128,128,128,.14);white-space:nowrap}
.wrap{max-width:46em;margin:0 auto;padding-top:12px;padding-bottom:30px}
.text{word-wrap:break-word}
.text h1,.text h2,.text h3,.text h4,.text h5{text-align:center;line-height:1.3;margin:1.2em 0 .6em;text-indent:0}
.text h1 p,.text h2 p,.text h3 p,.text h4 p,.text h5 p{text-indent:0!important;text-align:center!important}
.text blockquote{margin:1em 0 1em 2em;font-style:italic}
.text img,.text svg{max-width:100%;height:auto}
.text svg{max-height:90vh}
.text table{max-width:100%;border-collapse:collapse}
.text td,.text th{border:1px solid rgba(128,128,128,.4);padding:3px 6px}
.text mark{background:rgba(255,190,0,.38);color:inherit}
.text a.fn{font-size:.72em;vertical-align:super;line-height:0;text-decoration:none;padding:0 .1em}
.text .fnw{white-space:nowrap}
.text a.fn.cur{background:rgba(255,190,0,.45);border-radius:3px}
.text p.cont{text-indent:0!important}
.fnbox{-webkit-box-sizing:border-box;box-sizing:border-box;font-size:.72em;line-height:1.32;text-indent:0;text-align:left;font-style:normal;font-weight:normal;border-top:1px solid rgba(128,128,128,.55);padding:.3em 0 0;margin:0;-webkit-column-break-inside:avoid;break-inside:avoid;-webkit-column-break-after:always;break-after:column;overflow:hidden;-webkit-hyphens:auto;hyphens:auto}
.fnbox .fni{margin:.1em 0 .25em;text-indent:0}.fnbox .fni b{margin-right:.35em}
.fnbr{-webkit-column-break-before:always;break-before:column;height:0;margin:0;padding:0}
#fnl{display:none;position:fixed;left:0;right:0;bottom:0;max-height:45%;overflow-y:auto;-webkit-overflow-scrolling:touch;z-index:25;padding:14px 18px 16px;box-shadow:0 -4px 14px rgba(0,0,0,.18);-webkit-box-sizing:border-box;box-sizing:border-box}
#fnl:before{content:"";display:block;width:44px;height:4px;border-radius:2px;background:rgba(128,128,128,.55);margin:-6px auto 10px}
#fnl .fnt{border-top:1px solid rgba(128,128,128,.35);margin:0;padding:0}
#fnl .fni{line-height:1.45;margin:0 0 .6em;text-align:left}
#fnl .fni b{margin-right:.4em}
#fnl .fnlink{font-size:13px;opacity:.7}
html.fnopen #fnl{display:block}
.nav{text-align:center;padding:18px 0 8px}
.nav .btn{font-size:18px;padding:10px 18px;margin:4px}
.muted{opacity:.6;font-size:14px}
.chap{font-size:14px;opacity:.6;text-align:center;margin:6px 0 14px}
html.js .nojs{display:none}
/* paginated mode */
html.paged,html.paged body{height:100%;overflow:hidden}
html.paged .scrollonly{display:none}
html.paged .wrap{max-width:none;margin:0;padding:0}
html.paged #vp{position:absolute;top:0;left:0;overflow:hidden}
html.paged #tx{-webkit-column-fill:auto;column-fill:auto}
html.paged #tx img,html.paged #tx svg{-webkit-column-break-inside:avoid;break-inside:avoid}
#hdr,#ftr,#pb{display:none}
html.paged #hdr{display:block;position:absolute;top:0;left:0;right:0;height:22px;line-height:25px;font-size:12px;opacity:.55;padding:0 14px;white-space:nowrap;overflow:hidden}
#hc{float:left;max-width:78%;overflow:hidden;text-overflow:ellipsis}
#clk{float:right}
html.paged #ftr{display:block;position:absolute;bottom:3px;left:0;right:0;height:21px;line-height:21px;font-size:12px;opacity:.55;padding:0 14px;white-space:nowrap}
#pn{float:left}#pc{float:right}
html.paged #pb{display:block;position:absolute;bottom:0;left:0;right:0;height:2px;background:rgba(128,128,128,.22)}
#pbf{height:2px;width:0}
#dim{position:fixed;top:0;left:0;right:0;bottom:0;background:#000;pointer-events:none;z-index:50;display:none}
.pnl{box-shadow:0 0 12px rgba(0,0,0,.35)}
#mtop,#mbot,#set,#qbar,#toast{display:none}
#mtop{position:fixed;top:0;left:0;right:0;z-index:20;height:50px;line-height:50px;white-space:nowrap}
#mtop .mt{position:absolute;left:110px;right:64px;top:0;overflow:hidden;text-overflow:ellipsis;text-align:center;font-weight:bold;font-size:15px}
#mtop .l{position:absolute;left:4px;top:0}#mtop .r{position:absolute;right:4px;top:0}
#mbot{position:fixed;bottom:0;left:0;right:0;z-index:20;padding:6px 6px 2px}
html.menu #mtop,html.menu #mbot{display:block}
html.sets #mbot{display:none}
html.sets #set{display:block}
.ib{display:inline-block;padding:0 12px;cursor:pointer;font-size:16px}
.ib svg,.mb svg{width:24px;height:24px;vertical-align:middle;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
#bmb.on svg{fill:currentColor}
#sll{text-align:center;font-size:13px;opacity:.75;height:18px;line-height:18px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;padding:0 8px}
.slr{display:table;width:100%;height:44px}
.slr>*{display:table-cell;vertical-align:middle}
.slr .ib{width:44px;text-align:center;padding:0;font-size:24px}
#sl{width:100%;margin:0}
.mb{white-space:nowrap;text-align:center;padding-top:2px}
.mb a{display:inline-block;width:24%;text-align:center;font-size:12px;padding:6px 0;cursor:pointer;line-height:18px}
#set{position:fixed;left:0;right:0;bottom:0;max-height:75%;overflow-y:auto;-webkit-overflow-scrolling:touch;z-index:30;padding:0 12px 16px;font-size:15px}
#set .sh{height:48px;line-height:48px;font-size:17px;border-bottom:1px solid rgba(128,128,128,.25);position:-webkit-sticky;position:sticky;top:0;z-index:2;background:inherit}
#set .sh .ib{float:right;font-size:16px}
#set h4{margin:14px 0 2px;font-size:13px;text-transform:uppercase;opacity:.55;letter-spacing:.05em}
.sr{padding:6px 0;border-bottom:1px solid rgba(128,128,128,.15)}
.sr .sl{display:block;font-size:13px;opacity:.65;margin-bottom:2px}
.o{display:inline-block;min-width:38px;height:38px;line-height:38px;padding:0 10px;margin:3px 5px 3px 0;border-radius:8px;background:rgba(128,128,128,.16);text-align:center;cursor:pointer;-webkit-box-sizing:border-box;box-sizing:border-box;vertical-align:middle}
.val{display:inline-block;min-width:56px;text-align:center;vertical-align:middle}
.sw{width:66px;height:auto;line-height:1.25;padding:7px 2px;border:2px solid rgba(128,128,128,.35);font-size:18px}
.sw small{font-size:11px;font-family:-apple-system,Helvetica,Arial,sans-serif}
.sw.on{border-color:#3d8be0;box-shadow:0 0 0 2px #3d8be0}
.cd{display:inline-block;width:32px;height:32px;border-radius:16px;margin:3px 4px 3px 0;border:2px solid rgba(128,128,128,.45);cursor:pointer;vertical-align:middle;-webkit-box-sizing:border-box;box-sizing:border-box}
.cd.on{border-color:#3d8be0;box-shadow:0 0 0 2px #3d8be0}
#dimr{width:60%;vertical-align:middle}
#qbar{position:fixed;left:50%;bottom:16px;margin-left:-150px;width:300px;z-index:40;border-radius:10px;text-align:center;padding:6px}
#qbar a{display:inline-block;padding:0 14px;height:40px;line-height:40px;cursor:pointer;font-size:16px}
#toast{position:fixed;left:50%;top:40%;width:240px;margin-left:-120px;z-index:60;text-align:center;background:rgba(0,0,0,.78);color:#fff;border-radius:10px;padding:12px 8px;font-size:15px;pointer-events:none}
'''

# Runs in <head> before the page is drawn: sets the theme (day/night by schedule)
# and the paginated mode class, so there is no flash of wrong colours/layout.
HEAD_JS = Template('''<script type="text/javascript">(function(){var S=$s,r=document.documentElement,h=new Date().getHours(),a=+S.nf,b=+S.nto,
n=S.dn==='night'||(S.dn==='auto'&&(a>b?(h>=a||h<b):(h>=a&&h<b)));
r.className=r.className.replace(/\\bt-\\w+/g,'')+' js t-'+(n?S.nt:S.dt)+($paged&&S.md==='pages'?' paged':'');
if(navigator.standalone)document.addEventListener('click',function(e){var a=e.target;while(a&&!(a.tagName&&a.tagName.toLowerCase()==='a'))a=a.parentNode;
if(!a||e.defaultPrevented||!a.getAttribute('href')||/[?&]dl=1|\\.zip$$/.test(a.href)||a.target)return;e.preventDefault();location.href=a.href;},false);})();</script>''')


def page(title, body, handler, paged=False, extra_head=''):
    s = settings(handler)
    night = s['dn'] == 'night'
    return ('<!DOCTYPE html><html lang="%s" class="t-%s"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">'
            '<meta name="apple-mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-title" content="%s">'
            '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">'
            '<link rel="apple-touch-icon" href="/read/_icon.png">'
            '<link rel="icon" type="image/png" sizes="32x32" href="/read/_favicon.png">'
            '<link rel="shortcut icon" href="/favicon.ico">'
            '<title>%s</title><style>%s%s</style><style id="dyn">%s</style>%s%s</head><body>%s</body></html>'
            % (s['lg'], s['nt'] if night else s['dt'], T(s, 'books'), E(title), BASE_CSS, THEME_CSS, dyn_css(s),
               HEAD_JS.substitute(s=js_json(s), paged='true' if paged else 'false'), extra_head, body))


def set_link(back, label, **kw):
    return '<a href="/read/_set?%s&amp;r=%s">%s</a>' % (E(urlencode(kw)), quote(back, safe=''), label)


def daynight_link(s, back):
    return set_link(back, ('&#9790; ' + T(s, 'night')) if s['dn'] != 'night' else ('&#9728; ' + T(s, 'day')),
                    dn='night' if s['dn'] != 'night' else 'day')

# ----------------------------------------------------------------------------- pages


LIB_CSS = """<style>
.lib{max-width:72em;margin:0 auto;padding:8px 12px 30px}
.tabs{font-size:14px;line-height:34px}.tabs b{padding:0 6px}
.tabs a{display:inline-block;padding:0 9px;margin:2px 1px;border-radius:6px;background:rgba(128,128,128,.12);white-space:nowrap}
.tabs a.on{background:rgba(128,128,128,.45)}
.grid,.strip{font-size:0}
.card{display:inline-block;vertical-align:top;width:46%;margin:0 2% 18px;font-size:14px}
@media (min-width:560px){.card{width:29.33%}}
@media (min-width:740px){.card{width:21%}}
@media (min-width:1000px){.card{width:16%}}
.cv{display:block;position:relative;padding-top:150%;border-radius:4px;background-size:cover;background-position:center;box-shadow:0 2px 6px rgba(0,0,0,.35);overflow:hidden}
.ph{position:absolute;left:8px;right:8px;top:14%;text-align:center;color:#fff;font-size:14px;line-height:1.3;word-wrap:break-word;-webkit-hyphens:auto;hyphens:auto;overflow:hidden;bottom:8px}
.ph small{display:block;margin-top:10px;opacity:.8;font-size:12px}
.cv.has .ph{display:none}
.pr{position:absolute;left:0;right:0;bottom:0;height:5px;background:rgba(0,0,0,.4)}
.pr i{display:block;height:5px;background:#4caf50}
.ext{position:absolute;top:6px;right:6px;font-size:10px;background:#c62828;color:#fff;padding:1px 5px;border-radius:3px}
.ti{margin-top:7px;font-size:14px;line-height:1.25;max-height:2.5em;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.au{font-size:12px;opacity:.6;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px}
.strip{white-space:nowrap;overflow-x:auto;-webkit-overflow-scrolling:touch;padding:4px 0 8px}
.strip .card{width:104px;margin:0 14px 0 0;white-space:normal}
.g h3{margin:18px 0 10px}
.row{padding:8px 0;border-bottom:1px solid rgba(128,128,128,.2);overflow:hidden}
.row .t{font-size:17px}.row .btn{margin:6px 6px 0 0;line-height:32px}
.lc{float:left;width:52px;height:78px;margin-right:12px;border-radius:3px;background-size:cover;background-position:center;box-shadow:0 1px 4px rgba(0,0,0,.3)}
</style>"""

# Loads cover thumbnails when they come near the screen (no IntersectionObserver on iOS 8)
# and filters the library by the search box.
LIB_JS = r"""<script type="text/javascript">
(function () {
  var q = document.getElementById('q'), pending = [], i, all = document.getElementsByTagName('*');
  for (i = 0; i < all.length; ++i) if (all[i].getAttribute('data-c')) pending.push(all[i]);
  function load() {
    var h = window.innerHeight + 500, w = window.innerWidth + 300, k, el, r;
    for (k = pending.length - 1; k >= 0; --k) {
      el = pending[k];
      if (el.offsetParent === null) continue;
      r = el.getBoundingClientRect();
      if (r.bottom < -300 || r.top > h || r.right < -300 || r.left > w) continue;
      pending.splice(k, 1);
      (function (el) {
        var im = new Image();
        im.onload = function () { el.style.backgroundImage = 'url(' + im.src + ')'; el.className += ' has'; };
        im.src = el.getAttribute('data-c');
      })(el);
    }
  }
  var t = null;
  function later() { if (t) clearTimeout(t); t = setTimeout(load, 80); }
  window.addEventListener('scroll', later, false);
  window.addEventListener('resize', later, false);
  var strips = document.querySelectorAll('.strip');
  for (i = 0; i < strips.length; ++i) strips[i].addEventListener('scroll', later, false);
  load();
  if (!q) return;
  var items = document.querySelectorAll('[data-s]'), groups = document.querySelectorAll('.g'), cont = document.getElementById('cont');
  function filter() {
    var v = q.value.toLowerCase().replace(/ё/g, 'е'), j, k, any;
    for (j = 0; j < items.length; ++j)
      items[j].style.display = (!v || items[j].getAttribute('data-s').indexOf(v) !== -1) ? '' : 'none';
    for (j = 0; j < groups.length; ++j) {
      var its = groups[j].querySelectorAll('[data-s]');
      for (any = false, k = 0; k < its.length; ++k) if (its[k].style.display !== 'none') { any = true; break; }
      groups[j].style.display = any ? '' : 'none';
    }
    if (cont) cont.style.display = v ? 'none' : '';
    later();
  }
  q.onkeyup = filter; q.onsearch = filter; q.oninput = filter;
})();
</script>"""


def placeholder_style(b):
    return 'background-color:hsl(%d,28%%,40%%)' % (int(b['id'][:4], 16) % 360)


def book_href(b):
    return ('/read/%s/toc' % b['id']) if b['ext'] == 'epub' else file_url(b)


def card(b, pct, show_author=True):
    bar = '<span class="pr"><i style="width:%d%%"></i></span>' % pct if pct is not None else ''
    ext = '<span class="ext">%s</span>' % b['ext'].upper() if b['ext'] != 'epub' else ''
    return ('<div class="card" data-s="%s"><a class="cv" href="%s" data-c="%s" style="%s">'
            '<span class="ph"><b>%s</b><small>%s</small></span>%s%s</a>'
            '<div class="ti">%s</div>%s</div>'
            % (E(norm(b['author'] + ' ' + b['title'])), book_href(b), cover_url(b), placeholder_style(b),
               E(b['title']), E(b['author']), bar, ext, E(b['title']),
               ('<div class="au">%s</div>' % E(b['author'])) if show_author else ''))


def list_row(b, pct, s):
    read = ('/read/%s/' % b['id']) if b['ext'] == 'epub' else file_url(b)
    return ('<div class="row" data-s="%s"><a class="lc" href="%s" data-c="%s" style="%s"></a>'
            '<span class="t">%s</span> <span class="muted">%s%s · %s%s</span><br>'
            '<a class="btn" href="%s">%s</a> <a class="btn" href="%s?dl=1">%s</a></div>'
            % (E(norm(b['author'] + ' ' + b['title'])), book_href(b), cover_url(b), placeholder_style(b),
               E(b['title']), E(b['author']) + ' · ' if b['author'] else '', b['ext'].upper(), size_str(b['size'], s),
               (' · %d%%' % pct) if pct is not None else '', read, T(s, 'read'), file_url(b), T(s, 'download')))


def library(handler):
    s = settings(handler)
    books = scan()
    prog = load_json(PROGRESS)

    def pct_of(b):
        v = prog.get(b['rel'])
        if not v or b['ext'] != 'epub':
            return None
        try:
            return min(100, int(100 * book_pct(parse_epub(os.path.join(BOOKS, b['rel'])), v.get('c', 0), v.get('y', 0))))
        except Exception:
            return None
    pcts = dict((b['id'], pct_of(b)) for b in books)

    def tab(label, on, **kw):
        return set_link('/books/', label, **kw).replace('<a ', '<a class="on" ' if on else '<a ', 1)

    out = ['<div class="bar tabs"><b>%s</b> ' % T(s, 'books'),
           tab(T(s, 'covers'), s['lv'] == 'grid', lv='grid'), tab(T(s, 'list'), s['lv'] == 'list', lv='list'),
           ' &nbsp;', tab(T(s, 'by_author'), s['ls'] == 'author', ls='author'),
           tab(T(s, 'by_title'), s['ls'] == 'title', ls='title'), tab(T(s, 'newest'), s['ls'] == 'added', ls='added'),
           tab(T(s, 'recent'), s['ls'] == 'read', ls='read'), ' &nbsp;', daynight_link(s, '/books/'), ' &nbsp;',
           ''.join(tab(label, s['lg'] == code, lg=code) for code, label in LANGS), '</div>',
           '<div class="lib">',
           '<input id="q" type="search" placeholder="' + T(s, 'search') + '" autocorrect="off" '
           'autocapitalize="off" style="width:100%;box-sizing:border-box;-webkit-box-sizing:border-box;'
           'font-size:17px;padding:9px 10px;border:1px solid #bbb;border-radius:8px;-webkit-appearance:none;margin:4px 0 8px">']

    by_rel = dict((b['rel'], b) for b in books)
    recent = [by_rel[rel] for _, rel in sorted(((v.get('t', 0), rel) for rel, v in prog.items() if rel in by_rel),
                                                reverse=True)][:8]
    if recent:
        out.append('<div id="cont"><h3 style="margin:12px 0 8px">%s</h3><div class="strip">' % T(s, 'continue_reading'))
        for b in recent:
            out.append(card(b, pcts[b['id']]).replace(' data-s="', ' data-x="', 1)
                       .replace('href="%s"' % book_href(b), 'href="/read/%s/"' % b['id'], 1))
        out.append('</div></div>')

    key = {'title': lambda b: norm(b['title']),
           'added': lambda b: -b['mtime'],
           'read': lambda b: -prog.get(b['rel'], {}).get('t', 0)}.get(s['ls'])
    if key:
        books = sorted(books, key=key)
    item = (lambda b: card(b, pcts[b['id']])) if s['lv'] == 'grid' else (lambda b: list_row(b, pcts[b['id']], s))
    out.append('<p class="muted">%s</p>' % (T(s, 'total') % len(books)))
    if s['ls'] == 'author' and s['lv'] == 'list':
        groups, last = [], None
        for b in books:
            if b['author'] != last:
                groups.append((b['author'], []))
                last = b['author']
            groups[-1][1].append(b)
        for author, items in groups:
            inner = ''.join(card(b, pcts[b['id']], False) if s['lv'] == 'grid' else item(b) for b in items)
            out.append('<div class="g"><h3>%s</h3><div class="%s">%s</div></div>'
                       % (E(author or T(s, 'no_author')), 'grid' if s['lv'] == 'grid' else 'lst', inner))
    else:
        out.append('<div class="g"><div class="%s">%s</div></div>'
                   % ('grid' if s['lv'] == 'grid' else 'lst', ''.join(item(b) for b in books)))
    out.append('<p class="muted" style="margin-top:24px"><a href="/books-all.zip">%s</a></p></div>' % T(s, 'zip_all'))
    out.append(LIB_JS)
    return page(T(s, 'books'), ''.join(out), handler, extra_head=LIB_CSS)


BOOK_CSS = """<style>
.bk{overflow:hidden;margin:10px 0 6px}
.bkc{float:left;width:150px;margin:0 18px 10px 0}
.bkc img{width:150px;border-radius:4px;box-shadow:0 3px 10px rgba(0,0,0,.35);display:block}
.bki{overflow:hidden}
.bki h2{margin:2px 0 4px;font-size:22px;line-height:1.25}
.ba{font-size:16px;opacity:.8;margin-bottom:8px}
.bf{font-size:14px;opacity:.65;margin:2px 0}
.bb{margin-top:12px}.bb .btn{line-height:38px;margin:0 6px 6px 0;font-size:16px}
.bb .big{font-weight:bold;padding:0 18px}
.bd{clear:both;font-size:16px;line-height:1.5}.bd p{margin:0 0 .6em}
@media (max-width:480px){.bkc{width:110px}.bkc img{width:110px}.bki h2{font-size:19px}}
</style>"""


def fmt_date(t):
    return time.strftime('%d.%m.%Y', time.localtime(t))


def toc_page(handler, b, info):
    s = settings(handler)
    here = '/read/%s/toc' % b['id']
    marks = book_marks(b['rel'])
    bms = sorted((m for m in marks if m['k'] == 'b'), key=lambda m: (m['c'], m['y']))
    qs = sorted((m for m in marks if m['k'] == 'q'), key=lambda m: (m['c'], m['y']))
    prog = load_json(PROGRESS).get(b['rel'], {})
    cur = prog.get('c', -1)
    meta = info.get('meta', {})
    pct = int(100 * book_pct(info, prog.get('c', 0), prog.get('y', 0))) if prog else None
    out = ['<div class="bar"><a href="/books/">&#8592; %s</a> '
           '<a href="#toc">%s</a> <a href="#marks">%s (%d)</a> <a href="#quotes">%s (%d)</a> %s</div>'
           % (T(s, 'books'), T(s, 'toc'), T(s, 'bookmarks'), len(bms), T(s, 'quotes'), len(qs), daynight_link(s, here)),
           '<div class="wrap" style="padding-left:16px;padding-right:16px">',
           '<div class="bk"><div class="bkc"><img src="%s" alt="" onerror="this.style.display=\'none\';this.nextSibling.style.display=\'block\'">'
           '<span class="cv" style="display:none;%s"><span class="ph"><b>%s</b><small>%s</small></span></span></div>'
           % (cover_url(b), placeholder_style(b), E(b['title']), E(b['author'])),
           '<div class="bki"><h2>%s</h2><div class="ba">%s</div>' % (E(b['title']), E(b['author']))]
    facts = []
    if meta.get('series'):
        idx = meta.get('series_index', '')
        try:
            idx = ('%g' % float(idx)) if idx else ''
        except ValueError:
            pass
        facts.append(T(s, 'series') + ': %s%s' % (E(meta['series']), (' #' + E(idx)) if idx else ''))
    year = re.match(r'\d{4}', meta.get('date', ''))
    pub = ', '.join(x for x in (E(meta.get('publisher', '')), year.group(0) if year and year.group(0) > '0101' else '') if x)
    if pub:
        facts.append(pub)
    facts.append('EPUB · %s · %s' % (size_str(b['size'], s), T(s, 'chapters') % len(info['spine'])))
    if pct is not None:
        facts.append(T(s, 'read_pct') % pct)
    out.append(''.join('<div class="bf">%s</div>' % f for f in facts))
    out.append('<div class="bb"><a class="btn big" href="/read/%s/">%s</a>' % (b['id'], T(s, 'continue' if prog else 'read')))
    if prog:
        out.append('<a class="btn" href="/read/%s/0">%s</a>' % (b['id'], T(s, 'from_start')))
    out.append('<a class="btn" href="%s?dl=1">%s</a></div></div></div>' % (file_url(b), T(s, 'download')))
    desc = plain_paras(meta.get('description'))
    if desc:
        out.append('<div class="bd">%s</div>' % ''.join('<p>%s</p>' % E(p) for p in desc))
    if meta.get('subjects'):
        out.append('<p class="muted">%s</p>' % E(', '.join(meta['subjects'][:8])))
    out.append('<h3 id="toc" style="margin-top:24px">%s</h3>' % T(s, 'toc'))
    idx = dict((p, i) for i, p in enumerate(info['spine']))
    entries = [(lvl, label, idx[p], frag) for lvl, label, p, frag in info['toc'] if p in idx]
    if not entries:
        entries = [(0, T(s, 'part') % (i + 1), i, '') for i in range(len(info['spine']))]
    for lvl, label, i, frag in entries:
        out.append('<div style="padding:9px 0 9px %dpx;border-bottom:1px solid rgba(128,128,128,.2)%s">'
                   '<a href="/read/%s/%d%s">%s</a></div>'
                   % (lvl * 18, ';font-weight:bold' if i == cur and not frag else '', b['id'], i,
                      ('#' + quote(frag)) if frag else '', E(label)))

    def mark_rows(items, empty, quote_style):
        if not items:
            out.append('<p class="muted">%s</p>' % empty)
        for m in items:
            label = info['labels'][m['c']] if m['c'] < len(info['labels']) else ''
            raw = m.get('x') or ''
            txt = E(raw if quote_style or len(raw) <= 140 else raw[:140] + '…')
            out.append('<div style="padding:10px 0;border-bottom:1px solid rgba(128,128,128,.2)">'
                       '<form method="post" action="/read/_mark?b=%s&amp;del=%s&amp;r=%s" style="float:right;margin:0 0 4px 10px">'
                       '<button class="btn" style="border:0;font-size:15px;line-height:30px">%s</button></form>'
                       '<a href="/read/%s/%d?y=%.4f">%s%s</a><br><span class="muted">%s · %.1f%% · %s</span></div>'
                       % (b['id'], m['id'], quote(here + '#' + ('quotes' if quote_style else 'marks'), safe=''), T(s, 'delete'),
                          b['id'], m['c'], m['y'],
                          ('<i>«%s»</i>' % txt) if quote_style else (txt or T(s, 'bookmark')),
                          '', E(label), 100 * book_pct(info, m['c'], m['y']), fmt_date(m.get('t', 0))))

    out.append('<h3 id="marks" style="margin-top:28px">%s</h3>' % T(s, 'bookmarks'))
    mark_rows(bms, T(s, 'no_bm'), False)
    out.append('<h3 id="quotes" style="margin-top:28px">%s</h3>' % T(s, 'quotes'))
    mark_rows(qs, T(s, 'no_q'), True)
    out.append('</div>')
    return page(b['title'], ''.join(out), handler, extra_head=LIB_CSS + BOOK_CSS)


SVG = {
    'back': '<svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg>',
    'bm': '<svg viewBox="0 0 24 24"><path d="M6 3h12v18l-6-5-6 5z"/></svg>',
    'toc': '<svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h10"/></svg>',
    'marks': '<svg viewBox="0 0 24 24"><path d="M7 3h10v16l-5-4-5 4z"/><path d="M10 8h4"/></svg>',
    'aa': '<svg viewBox="0 0 24 24"><path d="M3 19l5-14 5 14M5 14h6M14 19l3.5-9 3.5 9M15.3 16h4.4"/></svg>',
    'moon': '<svg viewBox="0 0 24 24"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>',
    'sun': '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
}


def settings_sheet(s):
    t = lambda key: T(s, key)
    def opt(k, v, label, style=''):
        return '<a class="o" data-k="%s" data-v="%s"%s>%s</a>' % (k, E(v), (' style="%s"' % E(style)) if style else '', label)

    def num(k):
        return ('<a class="o" data-k="%s" data-d="-1">&#8722;</a><span class="val" id="v-%s"></span>'
                '<a class="o" data-k="%s" data-d="1">+</a>' % (k, k, k))

    def row(label, inner):
        return '<div class="sr"><span class="sl">%s</span>%s</div>' % (label, inner)

    def swatches(k):
        out = []
        for key, label, bg, fg, _, _ in THEMES:
            out.append('<a class="o sw" data-k="%s" data-v="%s" style="background:%s;color:%s">Аа<br><small>%s</small></a>'
                       % (k, key, bg, fg, T(s, label)))
        out.append('<a class="o sw swc" data-k="%s" data-v="custom" style="background:%s;color:%s">Аа<br><small>%s</small></a>'
                   % (k, s['cbg'], s['cfg'], T(s, 'own')))
        return ''.join(out)

    fonts = ''.join(opt('ff', k, label, 'font-family:' + css) for k, label, css in FONTS)
    return ''.join([
        '<div class="sh"><b>%s</b><a class="ib" id="sclose">%s</a></div>' % (t('appearance'), t('done')),
        row(t('lang'), ''.join(opt('lg', code, label) for code, label in LANGS)),
        '<h4>%s</h4>' % t('text'),
        row(t('font'), fonts),
        row(t('font_size'), num('fs')),
        row(t('line_h'), num('lh')),
        row(t('align'), opt('al', 'justify', t('justify')) + opt('al', 'left', t('left'))),
        row(t('hyph'), opt('hy', '1', t('on')) + opt('hy', '0', t('off'))),
        row(t('indent'), num('ind')),
        row(t('para'), num('ps')),
        '<h4>%s</h4>' % t('page'),
        row(t('mh'), num('mh')),
        row(t('mv'), num('mv')),
        row(t('cols'), opt('co', 'auto', t('auto')) + opt('co', '1', t('one')) + opt('co', '2', t('two'))),
        row(t('status'), opt('st', '1', t('show')) + opt('st', '0', t('hide'))),
        row(t('turn'), opt('an', 'slide', t('slide')) + opt('an', 'none', t('instant'))),
        row(t('left_tap'), opt('tz', 'lr', t('back')) + opt('tz', 'fwd', t('fwd_one'))),
        row(t('notes'), opt('fn', 'pop', t('n_pop')) + opt('fn', 'page', t('n_page')) + opt('fn', 'link', t('n_link'))),
        row(t('mode'), opt('md', 'pages', t('pages')) + opt('md', 'scroll', t('scroll'))),
        '<h4>%s</h4>' % t('colors'),
        row(t('theme_day'), swatches('dt')),
        row(t('theme_night'), swatches('nt')),
        row(t('now'), opt('dn', 'day', t('day')) + opt('dn', 'night', t('night')) + opt('dn', 'auto', t('by_time'))),
        row(t('night_from'), num('nf') + ' <span style="opacity:.6">%s</span> ' % t('to') + num('nto')),
        row(t('cbg'), ''.join('<a class="cd" data-k="cbg" data-v="%s" style="background:%s"></a>' % (c, c) for c in CUSTOM_BG)),
        row(t('cfg'), ''.join('<a class="cd" data-k="cfg" data-v="%s" style="background:%s"></a>' % (c, c) for c in CUSTOM_FG)),
        row(t('dim'),
            '<input type="range" id="dimr" min="0" max="80" step="5"> <span class="val" id="v-dim"></span>'),
    ])


# Client side for the chapter page. ES5 only (iOS 8 Safari).
READER_JS = r'''
(function () {
  var D = __DATA__;
  var L = D.t, B = D.b, C = D.c, N = D.n, S = D.s, CUM = D.cum, TITLES = D.titles, MARKS = D.marks, NUM = D.num, FONTS = D.fonts, NOTES = D.notes;
  var root = document.documentElement, PAGED = S.md === 'pages';
  var vp, tx, page = 0, pages = 1, step = 1, W = 0, H = 0, top = 0, saveT = null, swipedAt = 0;
  function $(id) { return document.getElementById(id); }
  function has(el, c) { return (' ' + el.className + ' ').indexOf(' ' + c + ' ') >= 0; }
  function add(el, c) { if (!has(el, c)) el.className += ' ' + c; }
  function rm(el, c) { el.className = (' ' + el.className + ' ').replace(' ' + c + ' ', ' ').replace(/^\s+|\s+$/g, ''); }
  function xhr(url, body, cb) {
    var x = new XMLHttpRequest();
    x.open('POST', url, true);
    x.setRequestHeader('Content-Type', 'application/x-www-form-urlencoded');
    x.onreadystatechange = function () { if (x.readyState === 4 && cb) cb(x.status, x.responseText); };
    x.send(body || '');
  }
  function go(url) { location.href = url; }
  function toast(t) {
    var el = $('toast'); el.innerHTML = t; el.style.display = 'block';
    clearTimeout(toast.t); toast.t = setTimeout(function () { el.style.display = 'none'; }, 1300);
  }
  function scrollMax() { return Math.max(document.body.scrollHeight - window.innerHeight, 0); }
  function frac() {
    if (PAGED) return pages > 1 ? page / pages : 0;
    var h = scrollMax(); return h > 0 ? window.pageYOffset / h : 0;
  }
  function gpct(f) { return CUM[C] + f * (CUM[C + 1] - CUM[C]); }
  function savePos() {
    if (saveT) clearTimeout(saveT);
    saveT = setTimeout(function () { xhr('/read/_pos?b=' + B + '&c=' + C + '&y=' + frac().toFixed(4)); }, 800);
  }
  function pct(g) { return (g * 100).toFixed(1).replace('.', ',') + '%'; }

  /* ---------- settings, theme ---------- */
  function saveS() {
    var a = [], k;
    for (k in S) if (S.hasOwnProperty(k)) a.push(k + '=' + encodeURIComponent(S[k]));
    document.cookie = 'rs=' + encodeURIComponent(a.join('&')) + '; path=/; max-age=31536000';
  }
  function isNight() {
    if (S.dn === 'night') return true;
    if (S.dn !== 'auto') return false;
    var h = new Date().getHours(), a = +S.nf, b = +S.nto;
    return a > b ? (h >= a || h < b) : (h >= a && h < b);
  }
  function applyTheme() {
    var t = 't-' + (isNight() ? S.nt : S.dt);
    if (!has(root, t)) root.className = root.className.replace(/\bt-\w+/g, '').replace(/\s+/g, ' ') + ' ' + t;
  }
  function dynCss() {
    var h = S.hy === '1' ? 'auto' : 'manual';
    return '.text{font-family:' + FONTS[S.ff] + ';font-size:' + S.fs + 'px;line-height:' + S.lh +
      ';-webkit-hyphens:' + h + ';hyphens:' + h + '}' +
      '.text p{text-indent:' + S.ind + 'em;margin:0 0 ' + S.ps + 'em;text-align:' + S.al + '}' +
      '.wrap{padding-left:' + S.mh + 'px;padding-right:' + S.mh + 'px}' +
      'html.t-custom body{background:' + S.cbg + ';color:' + S.cfg + '}' +
      'html.t-custom .pnl{background-color:' + S.cbg + ';color:' + S.cfg + '}' +
      'html.t-custom #fnl{background:' + rgbaJs(S.cbg, 0.94) + ';color:' + S.cfg + '}' +
      '#fnl{font-family:' + FONTS[S.ff] + ';font-size:' + Math.max(14, Math.round(S.fs * 0.85)) + 'px}';
  }
  function rgbaJs(h, a) {
    return 'rgba(' + parseInt(h.substr(1, 2), 16) + ',' + parseInt(h.substr(3, 2), 16) + ',' + parseInt(h.substr(5, 2), 16) + ',' + a + ')';
  }
  function applyDim() { var d = $('dim'); d.style.opacity = S.dim / 100; d.style.display = +S.dim > 0 ? 'block' : 'none'; }
  function fmt(k, v) {
    if (k === 'nf' || k === 'nto') return v + ':00';
    if (k === 'lh') return (+v).toFixed(2);
    if (k === 'ind' || k === 'ps') return (+v).toFixed(1);
    if (k === 'dim') return v + '%';
    return String(v);
  }
  function updButtons() {
    var els = $('set').getElementsByTagName('a'), i, e, k, v;
    for (i = 0; i < els.length; ++i) {
      e = els[i]; k = e.getAttribute('data-k'); v = e.getAttribute('data-v');
      if (k && v !== null) { if (String(S[k]) === v) add(e, 'on'); else rm(e, 'on'); }
      if (has(e, 'swc')) { e.style.background = S.cbg; e.style.color = S.cfg; }
    }
    for (k in NUM) if ($('v-' + k)) $('v-' + k).innerHTML = fmt(k, S[k]);
    $('dimr').value = S.dim;
    $('bdn').innerHTML = isNight() ? D.svg.sun + '<br>' + L.day : D.svg.moon + '<br>' + L.night;
  }
  function changed(k) {
    saveS();
    if (k === 'md' || k === 'lg') { go('/read/' + B + '/' + C + '?y=' + frac().toFixed(4)); return; }
    var f = frac();
    $('dyn').textContent = dynCss();
    applyTheme(); applyDim(); updButtons();
    if (PAGED) layout(f);
    else window.scrollTo(0, Math.round(f * scrollMax()));
  }

  /* ---------- pagination ---------- */
  function setT(x, anim) {
    var a = anim && S.an === 'slide';
    tx.style.webkitTransition = a ? '-webkit-transform .22s ease-out' : 'none';
    tx.style.transition = a ? 'transform .22s ease-out' : 'none';
    var v = 'translate3d(' + x + 'px,0,0)';
    tx.style.webkitTransform = v; tx.style.transform = v;
  }
  function status() {
    var f = PAGED ? (page + 1) / pages : frac(), g = gpct(f);
    if (PAGED) $('pn').innerHTML = (page + 1) + ' / ' + pages + (FN ? '&hellip;' : '');
    $('pc').innerHTML = pct(g);
    $('pbf').style.width = (g * 100).toFixed(2) + '%';
    markState();
  }
  function show(anim) { setT(-page * step, anim); status(); savePos(); }
  function layout(f, anchorId) {
    W = window.innerWidth; H = window.innerHeight;
    resetText();
    var st = S.st === '1', mv = +S.mv, mh = +S.mh;
    top = (st ? 22 : 0) + mv;
    var bot = (st ? 26 : 0) + mv, cw = W - 2 * mh, ch = H - top - bot, gap = Math.max(2 * mh, 20);
    $('hdr').style.display = $('ftr').style.display = $('pb').style.display = st ? 'block' : 'none';
    vp.style.width = W + 'px'; vp.style.height = (top + ch) + 'px';
    vp.scrollLeft = vp.scrollTop = 0;   /* the browser scrolls it to a #fragment; pages are moved by transform */
    tx.style.marginLeft = mh + 'px'; tx.style.marginTop = top + 'px';
    tx.style.width = cw + 'px'; tx.style.height = ch + 'px';
    var cols = S.co === '2' ? 2 : S.co === '1' ? 1 : (W >= 900 ? 2 : 1);
    var colw = Math.floor((cw - gap * (cols - 1)) / cols);
    tx.style.webkitColumnWidth = colw + 'px'; tx.style.columnWidth = colw + 'px';
    tx.style.webkitColumnGap = gap + 'px'; tx.style.columnGap = gap + 'px';
    var media = tx.querySelectorAll('img,svg'), i;
    for (i = 0; i < media.length; ++i) media[i].style.maxHeight = (ch - 4) + 'px';
    step = cw + gap; COLS = cols; GAP = gap;
    setT(0);
    if (hasNotes && S.fn === 'page') fnStart(ch, colw + gap, colw);
    var anchor = anchorId ? document.getElementById(anchorId) : null;
    for (;;) {                       /* footnotes: lay out only up to the page that is shown */
      countPages();
      if (anchor) {
        var r = anchor.getBoundingClientRect(), base = tx.getBoundingClientRect();
        page = Math.floor((r.left - base.left + 1) / step);
      } else if (f === 'last') page = FN ? 1e9 : pages - 1;
      else page = Math.floor(f * pages + 0.0001);
      if (!FN || fnFinalCol() >= (page + 1) * cols - 1) break;
      fnStep();
    }
    countPages();
    page = Math.max(0, Math.min(pages - 1, page));
    show(false);
    if (FN) fnBackground();
  }
  /* ---------- footnotes: a layer at the bottom, shown on tap ---------- */
  function esc(t) { return String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
  var curRef = null, ORIG = '', placed = false, hasNotes = false;
  function noteBox(refs) {
    var box = document.createElement('div'), h = '', i, j, o;
    box.className = 'fnbox';
    for (i = 0; i < refs.length; ++i) {
      o = NOTES[refs[i].getAttribute('data-n')];
      if (!o) continue;
      h += '<div class="fni"><b>' + esc(o.l) + '</b>';
      for (j = 0; j < o.p.length; ++j) h += (j ? '<br>' : '') + esc(o.p[j]);
      h += '</div>';
    }
    box.innerHTML = h;
    return box;
  }
  function blockOf(n) {
    var re = /^(P|DIV|H[1-6]|LI|BLOCKQUOTE|TABLE|PRE|DL|UL|OL|SECTION|FIGURE)$/;
    while (n && n !== tx && !(n.nodeType === 1 && re.test(n.tagName))) n = n.parentNode;
    return n;
  }
  function hasBlockChild(el) {
    for (var c = el.firstChild; c; c = c.nextSibling) if (c.nodeType === 1 && /^(P|DIV|H[1-6]|TABLE|UL|OL|BLOCKQUOTE)$/.test(c.tagName)) return true;
    return false;
  }
  function firstChar(n) { var i = 0; while (i < n.data.length - 1 && /\s/.test(n.data.charAt(i))) i++; return i; }
  /* first character of the line at height y in column col (binary search over character boxes) */
  function posAt(col, y, cstep) {
    var base = tx.getBoundingClientRect(), ty = base.top + y, rg = document.createRange();
    function before(n, o) {
      rg.setStart(n, o); rg.setEnd(n, o + 1);
      var rs = rg.getClientRects(), r = rs.length ? rs[0] : rg.getBoundingClientRect();
      var c = Math.floor((r.left - base.left + 1) / cstep);
      return c < col || (c === col && r.bottom <= ty);
    }
    var w = document.createTreeWalker(tx, 4, null, false), nodes = [], n;
    while ((n = w.nextNode())) {     /* raised text (footnote marks, sup/sub) would confuse the line search */
      var pt = n.parentNode;
      if (/\S/.test(n.data) && !inBox(n) && !(pt && (pt.className === 'fn' || /^(SUP|SUB)$/.test(pt.tagName)))) nodes.push(n);
    }
    var lo = 0, hi = nodes.length, mid;
    while (lo < hi) { mid = (lo + hi) >> 1; if (before(nodes[mid], firstChar(nodes[mid]))) lo = mid + 1; else hi = mid; }
    if (lo > 0) {
      var pn = nodes[lo - 1], a = firstChar(pn), z = pn.data.length;
      while (a < z) { mid = (a + z) >> 1; if (before(pn, mid)) a = mid + 1; else z = mid; }
      if (a < pn.data.length) return [pn, a];
    }
    return lo < nodes.length ? [nodes[lo], firstChar(nodes[lo])] : null;
  }
  /* character offset of (node, off) in the chapter text, ignoring inserted note boxes, and back */
  function inBox(n) { for (var p = n.parentNode; p && p !== tx; p = p.parentNode) if (p.className === 'fnbox') return true; return false; }
  function allText() {
    var w = document.createTreeWalker(tx, 4, null, false), a = [], n;
    while ((n = w.nextNode())) if (!inBox(n)) a.push(n);
    return a;
  }
  function offsetOf(node, off) {
    var a = allText(), g = 0, i;
    for (i = 0; i < a.length; ++i) { if (a[i] === node) return g + off; g += a[i].data.length; }
    return -1;
  }
  function posOf(g) {
    var a = allText(), i;
    for (i = 0; i < a.length; ++i) { if (g < a[i].data.length) return [a[i], g]; g -= a[i].data.length; }
    return null;
  }
  /* move a text position back to the start of its word, across inline tags (but not into
     the previous block): splitting inside "word[1]," would leave a lone comma on the next page */
  function wordStart(pos) {
    if (!pos) return pos;
    var a = allText(), k = a.indexOf(pos[0]), n = pos[0], off = pos[1], blk = blockOf(n.parentNode);
    for (;;) {
      while (off > 0 && /\S/.test(n.data.charAt(off - 1))) off--;
      if (off > 0 || k <= 0) break;
      var pn = a[k - 1];
      if (blockOf(pn.parentNode) !== blk || !pn.data.length || /\s/.test(pn.data.charAt(pn.data.length - 1))) break;
      k--; n = pn; off = pn.data.length;
    }
    return [n, off];
  }
  function precedes(el, pos) { return !!(pos[0].compareDocumentPosition(el) & 2); }
  /* insert node into the text flow at a text position (splits the paragraph); returns the
     position actually used (moved back to the start of the word) as a character offset */
  function insertAtPos(pos, node) {
    if (!pos) { tx.appendChild(node); return 1e9; }   /* the text ends earlier: put it at the end */
    var c = pos[0], off = pos[1];
    while (off > 0 && /\S/.test(c.data.charAt(off - 1))) off--;      /* never split a word */
    var g = offsetOf(c, off), blk = blockOf(c.parentNode);
    if (!blk || blk === tx) return -1;
    if ((blk.tagName === 'P' || blk.tagName === 'DIV') && !hasBlockChild(blk)) {
      var pre = document.createRange();
      pre.setStart(blk, 0); pre.setEnd(c, off);
      if (pre.toString().replace(/\s+/g, '')) {
        var post = document.createRange();
        post.setStart(c, off); post.setEnd(blk, blk.childNodes.length);
        var nb = blk.cloneNode(false);
        nb.removeAttribute('id'); nb.className = (nb.className ? nb.className + ' ' : '') + 'cont';
        nb.appendChild(post.extractContents());
        blk.parentNode.insertBefore(nb, blk.nextSibling);
        blk.parentNode.insertBefore(node, nb);
        return g;
      }
    }
    blk.parentNode.insertBefore(node, blk);
    return g;
  }
  /* Footnotes at the bottom of each column: the text is cut where the notes start.
     Each insertion makes the browser lay out the whole chapter again, which is slow on old
     devices, so: one layout per step (boxes are measured outside the text, all reads come
     before the writes), only the pages up to the current one are done before showing it,
     the rest is done in the background, and the finished list of cuts is cached per
     chapter + screen + settings (replaying it costs a single layout). */
  var FN = null, fnTimer = null, COLS = 1, GAP = 0;
  function fnKey(ch, cstep) {
    var k = ['fs', 'lh', 'mh', 'mv', 'ind', 'ps', 'al', 'hy', 'ff', 'co', 'st'], v = [], i;
    for (i = 0; i < k.length; ++i) v.push(S[k[i]]);
    return 'fn3:' + B + ':' + C + ':' + W + 'x' + ch + ':' + cstep + ':' + v.join(',') + ':' + ORIG.length;
  }
  function colOf(el, base, cstep) { return Math.floor((el.getBoundingClientRect().left - base.left + 1) / cstep); }
  function fitBox(box, col, base, ch, cstep) {      /* returns the margin that puts the box on the column bottom */
    var rb = box.getBoundingClientRect(), bottom = base.top + ch;
    return Math.floor((rb.left - base.left + 1) / cstep) === col && rb.bottom < bottom - 1 ? bottom - rb.bottom - 1 : 0;
  }
  function fnStart(ch, cstep, colw) {
    var refs = tx.querySelectorAll('a.fn'), key = fnKey(ch, cstep), ops = null, maxh = Math.floor(ch * 0.5), i;
    placed = true;
    try { ops = JSON.parse(localStorage.getItem(key) || 'null'); } catch (e) {}
    if (ops) {                                     /* replay the cached cuts */
      var boxes = [], base, m = [];
      for (i = 0; i < ops.length; ++i) {
        var o = ops[i], el;
        if (o.k === 'r') { el = document.createElement('div'); el.className = 'fnbr'; }
        else {
          el = noteBox(Array.prototype.slice.call(refs, o.f, o.f + o.n));
          if (o.m) el.style.maxHeight = maxh + 'px';
          boxes.push([el, o.c]);
        }
        insertAtPos(posOf(o.g), el);
      }
      base = tx.getBoundingClientRect();
      for (i = 0; i < boxes.length; ++i) m.push(fitBox(boxes[i][0], boxes[i][1], base, ch, cstep));
      for (i = 0; i < boxes.length; ++i) if (m[i]) boxes[i][0].style.marginTop = m[i] + 'px';
      return;
    }
    var meas = document.createElement('div');
    meas.className = 'text';
    meas.style.cssText = 'position:absolute;left:-9999px;top:0;visibility:hidden;width:' + colw + 'px';
    document.body.appendChild(meas);
    FN = {refs: refs, i: 0, ops: [], key: key, ch: ch, cstep: cstep, maxh: maxh, meas: meas, guard: 0,
          pm: Math.ceil(+S.ps * +S.fs) + 6, last: null};
    if (!refs.length) fnFinish();
  }
  function fnMeasure(group) {
    FN.meas.innerHTML = '';
    var bx = noteBox(group);
    FN.meas.appendChild(bx);
    var h = bx.offsetHeight;
    return h > FN.maxh ? FN.maxh : h;
  }
  function fnFinish() {
    if (!FN) return;
    if (FN.last) {
      var mt = fitBox(FN.last[0], FN.last[1], tx.getBoundingClientRect(), FN.ch, FN.cstep);
      if (mt) FN.last[0].style.marginTop = mt + 'px';
    }
    if (FN.meas.parentNode) FN.meas.parentNode.removeChild(FN.meas);
    try { localStorage.setItem(FN.key, JSON.stringify(FN.ops)); } catch (e) {}
    FN = null;
  }
  function fnCancel() {
    if (fnTimer) { clearTimeout(fnTimer); fnTimer = null; }
    if (FN && FN.meas.parentNode) FN.meas.parentNode.removeChild(FN.meas);
    FN = null;
  }
  /* last column whose layout is final (all columns before the next unplaced reference) */
  function fnFinalCol() {
    if (!FN) return 1e9;
    return colOf(FN.refs[FN.i], tx.getBoundingClientRect(), FN.cstep) - 1;
  }
  function fnStep() {
    var F = FN, refs = F.refs, ch = F.ch, cstep = F.cstep, i = F.i;
    if (i >= refs.length || F.guard++ > 400) { fnFinish(); return; }
    /* reads (one full layout) */
    var base = tx.getBoundingClientRect(), col = colOf(refs[i], base, cstep), group = [], j;
    var lastMargin = F.last ? fitBox(F.last[0], F.last[1], base, ch, cstep) : 0;
    for (j = i; j < refs.length; ++j) { if (colOf(refs[j], base, cstep) !== col) break; group.push(refs[j]); }
    var h = fnMeasure(group), cut = ch - h - F.pm, popTop = 1e9;
    while (group.length > 1 && group[group.length - 1].getBoundingClientRect().bottom - base.top > cut) {
      popTop = group.pop().getBoundingClientRect().top - base.top;
      h = fnMeasure(group); cut = ch - h - F.pm;
    }
    var first = group[0].getBoundingClientRect(), pos, el, g;
    var moveRef = first.bottom - base.top > cut;  /* the reference itself does not fit: move it on */
    pos = wordStart(posAt(col, moveRef ? first.top - base.top + 2 : Math.min(cut, popTop + 2), cstep));
    if (!moveRef && pos) {          /* only references that stay above the cut go into this box */
      while (group.length && !precedes(group[group.length - 1], pos)) group.pop();
      if (!group.length) moveRef = true;
      else h = fnMeasure(group);
    }
    /* writes */
    if (lastMargin) F.last[0].style.marginTop = lastMargin + 'px';
    if (moveRef) {
      el = document.createElement('div'); el.className = 'fnbr';
      g = insertAtPos(pos, el);
      if (g >= 0) F.ops.push({k: 'r', g: g});
      if (g < 0 || F.guard > 300) F.i += group.length;
      F.last = null;
    } else {
      var big = h >= F.maxh;
      el = noteBox(group);
      if (big) el.style.maxHeight = F.maxh + 'px';
      g = insertAtPos(pos, el);
      if (g >= 0) { F.ops.push({k: 'b', g: g, f: i, n: group.length, c: col, m: big ? 1 : 0}); F.last = [el, col]; }
      else F.last = null;
      F.i += group.length;
    }
    if (F.i >= refs.length) fnFinish();
  }
  function fnEnsure(col) { while (FN && fnFinalCol() < col) fnStep(); }
  function countPages() { pages = Math.max(1, Math.round((tx.scrollWidth + GAP) / step)); }
  function fnBackground() {
    if (fnTimer) clearTimeout(fnTimer);
    fnTimer = setTimeout(function () {
      fnTimer = null;
      if (!FN) return;
      fnStep(); countPages(); status();
      if (FN) fnBackground();
    }, 40);
  }
  function resetText() {
    fnCancel();
    if (!placed) return;
    tx.innerHTML = ORIG;
    for (var i = 0; i < MARKS.length; ++i) if (MARKS[i].k === 'q' && MARKS[i].c === C) highlight(MARKS[i].x);
    placed = false;
  }
  function fnOpen() { return has(root, 'fnopen'); }
  function showNote(a) {
    var o = NOTES[a.getAttribute('data-n')], h = '<div class="fni"><b>' + esc(o.l) + '</b>', j;
    for (j = 0; j < o.p.length; ++j) h += (j ? '<br>' : '') + esc(o.p[j]);
    h += '</div><a class="fnlink" href="' + a.getAttribute('href') + '">' + L.open_notes + ' &#8250;</a>';
    var l = $('fnl');
    l.innerHTML = h; l.scrollTop = 0;
    if (curRef) rm(curRef, 'cur');
    curRef = a; add(a, 'cur');
    add(root, 'fnopen');
  }
  function hideNote() { rm(root, 'fnopen'); if (curRef) { rm(curRef, 'cur'); curRef = null; } }

  function next() {
    if (FN) { fnEnsure((page + 2) * COLS - 1); countPages(); }
    if (page < pages - 1) { page++; show(true); }
    else if (C + 1 < N) go('/read/' + B + '/' + (C + 1));
    else toast(L.end_book);
  }
  function prev() {
    if (page > 0) { page--; show(true); }
    else if (C > 0) go('/read/' + B + '/' + (C - 1) + '?last=1');
  }

  /* ---------- menu, slider ---------- */
  function menuOpen() { return has(root, 'menu') || has(root, 'sets'); }
  function openMenu() { add(root, 'menu'); syncSlider(); updButtons(); markState(); }
  function closeMenu() { rm(root, 'menu'); rm(root, 'sets'); }
  function locate(g) {
    var c = 0;
    while (c < N - 1 && CUM[c + 1] <= g) c++;
    var w = CUM[c + 1] - CUM[c];
    return [c, w > 0 ? Math.min(1, Math.max(0, (g - CUM[c]) / w)) : 0];
  }
  function slLabel(g) {
    var l = locate(g);
    $('sll').textContent = (TITLES[l[0]] || L.part.replace('%d', l[0] + 1)) + ' · ' + pct(g);
  }
  function syncSlider() { var g = gpct(frac()); $('sl').value = Math.round(g * 1000); slLabel(g); }
  function jump(g) {
    var l = locate(g);
    if (l[0] !== C) { go('/read/' + B + '/' + l[0] + '?y=' + l[1].toFixed(4)); return; }
    if (PAGED) {
      while (FN && fnFinalCol() < (Math.floor(l[1] * pages + 0.0001) + 1) * COLS - 1) { fnStep(); countPages(); }
      page = Math.max(0, Math.min(pages - 1, Math.floor(l[1] * pages + 0.0001))); show(false);
    }
    else { window.scrollTo(0, Math.round(l[1] * scrollMax())); }
  }

  /* ---------- bookmarks, quotes ---------- */
  function pageMarks() {
    var r = [], i, m;
    for (i = 0; i < MARKS.length; ++i) {
      m = MARKS[i];
      if (m.k !== 'b' || m.c !== C) continue;
      if (PAGED ? Math.floor(m.y * pages + 0.0001) === page : Math.abs(m.y - frac()) < 0.02) r.push(m);
    }
    return r;
  }
  function markState() { var b = $('bmb'); if (pageMarks().length) add(b, 'on'); else rm(b, 'on'); }
  function snippet() {
    var t = '', had = menuOpen();
    closeMenu();
    var x = PAGED ? +S.mh + 4 : 12, y = PAGED ? top + 6 : 12;
    var r = document.caretRangeFromPoint ? document.caretRangeFromPoint(x, y) : null;
    if (r && r.startContainer && inTx(r.startContainer)) {
      var n = r.startContainer;
      if (n.nodeType === 3) t = n.data.substring(r.startOffset);
      var w = document.createTreeWalker(tx, 4, null, false);
      w.currentNode = n;
      while (t.length < 140 && (n = w.nextNode())) t += ' ' + n.data;
    }
    if (had) openMenu();
    return t.replace(/\s+/g, ' ').replace(/^\s+/, '').substring(0, 140);
  }
  function addMark(k, text, y) {
    xhr('/read/_mark?b=' + B + '&c=' + C + '&y=' + y.toFixed(4) + '&k=' + k, 'x=' + encodeURIComponent(text),
      function (st, res) {
        if (st === 200) { MARKS.push(JSON.parse(res)); markState(); toast(k === 'b' ? L.bm_added : L.q_saved); }
        else toast(L.save_fail);
      });
  }
  function delMark(id) {
    xhr('/read/_mark?b=' + B + '&del=' + id);
    for (var i = MARKS.length - 1; i >= 0; --i) if (MARKS[i].id === id) MARKS.splice(i, 1);
  }
  function toggleBm() {
    var pm = pageMarks(), i;
    if (pm.length) { for (i = 0; i < pm.length; ++i) delMark(pm[i].id); markState(); toast(L.bm_removed); }
    else addMark('b', snippet(), frac());
  }
  function inTx(n) { while (n) { if (n === tx) return true; n = n.parentNode; } return false; }
  function selText() {
    var s = window.getSelection ? window.getSelection() : null;
    return s && s.rangeCount && !s.isCollapsed ? String(s) : '';
  }
  /* wrap the first occurrence of text (whitespace-insensitive) in <mark> */
  function highlight(text) {
    var want = text.replace(/\s+/g, '');
    if (want.length < 2) return;
    var w = document.createTreeWalker(tx, 4, null, false), nodes = [], map = [], s = '', n, i;
    while ((n = w.nextNode())) {
      nodes.push(n);
      for (i = 0; i < n.data.length; ++i) {
        if (!/\s/.test(n.data.charAt(i))) { s += n.data.charAt(i); map.push([nodes.length - 1, i]); }
      }
    }
    var at = s.indexOf(want);
    if (at < 0) return;
    var segs = {}, order = [], k, p;
    for (k = at; k < at + want.length; ++k) {
      p = map[k];
      if (!segs[p[0]]) { segs[p[0]] = [p[1], p[1]]; order.push(p[0]); }
      segs[p[0]][1] = p[1];
    }
    for (k = order.length - 1; k >= 0; --k) {
      var node = nodes[order[k]], a = segs[order[k]][0], b = segs[order[k]][1] + 1;
      if (a > 0) node = node.splitText(a);
      if (b - a < node.data.length) node.splitText(b - a);
      var mk = document.createElement('mark');
      node.parentNode.insertBefore(mk, node); mk.appendChild(node);
    }
  }
  var lastSel = '', lastSelY = 0, qT = null;
  function selY() {
    if (!PAGED) return frac();
    try {
      var r = window.getSelection().getRangeAt(0).getBoundingClientRect();
      var abs = r.left - (+S.mh - page * step);
      return Math.max(0, Math.min(pages - 1, Math.floor(abs / step))) / pages;
    } catch (e) { return frac(); }
  }
  function saveQuote() {
    var t = lastSel.replace(/^\s+|\s+$/g, '');
    if (!t) return;
    highlight(t); addMark('q', t.substring(0, 3000), lastSelY);
    if (window.getSelection) window.getSelection().removeAllRanges();
    lastSel = ''; $('qbar').style.display = 'none';
  }

  /* ---------- start ---------- */
  window.onload = function () {
    vp = $('vp'); tx = $('tx');
    if ('ontouchstart' in window) vp.style.cursor = 'pointer';
    vp.addEventListener('scroll', function () { if (PAGED && (vp.scrollLeft || vp.scrollTop)) vp.scrollLeft = vp.scrollTop = 0; }, false);   /* iOS: makes divs clickable */
    applyDim();
    ORIG = tx.innerHTML;
    for (var k in NOTES) if (NOTES.hasOwnProperty(k)) { hasNotes = true; break; }
    for (var i = 0; i < MARKS.length; ++i) if (MARKS[i].k === 'q' && MARKS[i].c === C) highlight(MARKS[i].x);

    if (PAGED) {
      layout(D.last ? 'last' : D.y, location.hash ? decodeURIComponent(location.hash.substring(1)) : null);
    } else {

      if (D.y > 0 && !location.hash) window.scrollTo(0, Math.round(D.y * scrollMax()));
      window.onscroll = function () { savePos(); };
    }

    /* touch: swipes turn pages, vertical drag on the left edge dims the screen */
    var sx = 0, sy = 0, mode = null, d0 = 0, moved = false;
    vp.addEventListener('touchstart', function (e) {
      if (e.touches.length > 1) return;
      sx = e.touches[0].clientX; sy = e.touches[0].clientY; moved = false; d0 = +S.dim;
      mode = PAGED && sx < W * 0.1 && !selText() ? 'dim' : null;
    }, false);
    vp.addEventListener('touchmove', function (e) {
      if (!PAGED || selText()) return;
      e.preventDefault();
      var t = e.touches[0];
      if (Math.abs(t.clientX - sx) > 10 || Math.abs(t.clientY - sy) > 10) moved = true;
      if (mode === 'dim' && moved) {
        var v = Math.round((d0 + (t.clientY - sy) / H * 120) / 5) * 5;
        S.dim = Math.max(0, Math.min(80, v)); applyDim(); toast(L.dimming + ' ' + S.dim + '%');
      }
    }, false);
    vp.addEventListener('touchend', function (e) {
      if (!PAGED) return;
      if (mode === 'dim') { mode = null; if (moved) { saveS(); swipedAt = +new Date(); } return; }
      if (selText()) return;
      var dx = e.changedTouches[0].clientX - sx, dy = e.changedTouches[0].clientY - sy;
      if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy)) {
        swipedAt = +new Date();
        hideNote();
        if (menuOpen()) closeMenu(); else if (dx < 0) next(); else prev();
      }
    }, false);
    vp.addEventListener('click', function (e) {
      if (+new Date() - swipedAt < 500 || selText()) return;
      var el = e.target;
      while (el && el !== tx) {
        if (el.tagName && el.tagName.toLowerCase() === 'a' && el.getAttribute('href')) {
          if (has(el, 'fn') && S.fn !== 'link' && NOTES[el.getAttribute('data-n')]) { e.preventDefault(); showNote(el); }
          return;
        }
        el = el.parentNode;
      }
      if (fnOpen()) { hideNote(); return; }
      if (menuOpen()) { closeMenu(); return; }
      if (!PAGED) { openMenu(); return; }
      var x = e.clientX;
      if (x < W * 0.3) { if (S.tz === 'fwd') next(); else prev(); }
      else if (x > W * 0.7) next();
      else openMenu();
    }, false);
    document.addEventListener('keydown', function (e) {
      var k = e.keyCode;
      if (k === 27) { hideNote(); closeMenu(); return; }
      if (!PAGED || menuOpen()) return;
      if (k === 39 || k === 34 || k === 32) { e.preventDefault(); next(); }
      else if (k === 37 || k === 33) { e.preventDefault(); prev(); }
    }, false);
    var rt = null;
    window.addEventListener('resize', function () {
      if (!PAGED) return;
      if (rt) clearTimeout(rt);
      rt = setTimeout(function () { if (window.innerWidth !== W || window.innerHeight !== H) layout(frac()); }, 250);
    }, false);

    /* menu */
    $('bmb').onclick = toggleBm;
    $('bset').onclick = function () { rm(root, 'menu'); add(root, 'sets'); updButtons(); };
    $('sclose').onclick = closeMenu;
    $('bdn').onclick = function () { S.dn = isNight() ? 'day' : 'night'; changed('dn'); };
    $('chp').onclick = function () { if (C > 0) go('/read/' + B + '/' + (C - 1)); else jump(0); };
    $('chn').onclick = function () { if (C + 1 < N) go('/read/' + B + '/' + (C + 1)); };
    var sl = $('sl'), dragging = false;
    function slMove() { slLabel(sl.value / 1000); }
    function slCommit() { jump(sl.value / 1000); }
    sl.addEventListener('touchstart', function () { dragging = true; }, false);
    sl.addEventListener('mousedown', function () { dragging = true; }, false);
    sl.addEventListener('input', slMove, false);
    sl.addEventListener('change', function () { slMove(); if (!dragging) slCommit(); }, false);
    function slEnd() { if (dragging) { dragging = false; setTimeout(slCommit, 0); } }
    sl.addEventListener('touchend', slEnd, false);
    document.addEventListener('mouseup', slEnd, false);

    /* settings sheet: elements with data-k + data-v (value) or data-d (step) */
    $('set').onclick = function (e) {
      var el = e.target;
      while (el && el !== this && !(el.getAttribute && el.getAttribute('data-k'))) el = el.parentNode;
      if (!el || el === this) return;
      var k = el.getAttribute('data-k'), v = el.getAttribute('data-v'), d = el.getAttribute('data-d');
      if (d !== null) {
        var n = NUM[k], x = +S[k] + (+d) * n[2];
        if (k === 'nf' || k === 'nto') x = (x + 24) % 24;
        x = Math.max(n[0], Math.min(n[1], Math.round(x / n[2]) * n[2]));
        S[k] = +x.toFixed(2);
      } else S[k] = v;
      if (k === 'cbg' || k === 'cfg') { if (isNight()) S.nt = 'custom'; else S.dt = 'custom'; }
      changed(k);
    };
    var dimr = $('dimr');
    function dimInput() { S.dim = +dimr.value; applyDim(); $('v-dim').innerHTML = fmt('dim', S.dim); }
    dimr.addEventListener('input', dimInput, false);
    dimr.addEventListener('change', function () { dimInput(); saveS(); }, false);

    /* quotes */
    document.addEventListener('selectionchange', function () {
      var t = selText();
      if (t.replace(/\s+/g, '').length > 1 && inTx(window.getSelection().anchorNode)) {
        clearTimeout(qT); lastSel = t; lastSelY = selY(); $('qbar').style.display = 'block';
      } else if (lastSel) {
        clearTimeout(qT); qT = setTimeout(function () { lastSel = ''; $('qbar').style.display = 'none'; }, 600);
      }
    }, false);
    var qs = $('qsave'), qc = $('qcancel');
    qs.addEventListener('touchstart', function (e) { e.preventDefault(); saveQuote(); }, false);
    qs.addEventListener('click', saveQuote, false);
    function qCancel(e) { if (e) e.preventDefault(); if (window.getSelection) window.getSelection().removeAllRanges(); lastSel = ''; $('qbar').style.display = 'none'; }
    qc.addEventListener('touchstart', qCancel, false);
    qc.addEventListener('click', qCancel, false);

    /* clock, night schedule */
    function tick() {
      var d = new Date(), m = d.getMinutes();
      $('clk').innerHTML = d.getHours() + ':' + (m < 10 ? '0' : '') + m;
      applyTheme();
    }
    tick(); setInterval(tick, 20000);
  };
})();
'''


def chapter_page(handler, b, info, n, y, last=False):
    path = os.path.join(BOOKS, b['rel'])
    total = len(info['spine'])
    with zipfile.ZipFile(path) as z:
        body, notes = render_chapter(z, info, info['spine'][n], b['id'])
    save_progress(b['rel'], n, None, total)
    s = settings(handler)
    bid = b['id']
    here = '/read/%s/%d' % (bid, n)
    label = info['labels'][n]
    nav = ['<div class="nav scrollonly">']
    if n > 0:
        nav.append('<a class="btn" href="/read/%s/%d">&#8592; %s</a>' % (bid, n - 1, T(s, 'back')))
    nav.append('<a class="btn" href="/read/%s/toc">%d / %d</a>' % (bid, n + 1, total))
    if n + 1 < total:
        nav.append('<a class="btn" href="/read/%s/%d">%s &#8594;</a>' % (bid, n + 1, T(s, 'next')))
    nav.append('</div>')
    data = dict(b=bid, c=n, n=total, y=y, last=last, s=s, cum=info['cum'], titles=info['labels'],
                marks=book_marks(b['rel']), notes=notes, num=NUM, t=dict((k, T(s, k)) for k in JS_TEXT), fonts=FONT_CSS, svg=dict(sun=SVG['sun'], moon=SVG['moon']))
    nojs = ('<div class="bar nojs"><a href="/books/">&#8592; %s</a> <a href="/read/%s/toc">%s</a> '
            '<a href="%s?dl=1">%s</a> %s %s %s</div>'
            % (T(s, 'books'), bid, T(s, 'toc'), file_url(b), T(s, 'download'), set_link(here, 'A&#8722;', fs=max(s['fs'] - 2, 12)),
               set_link(here, 'A+', fs=min(s['fs'] + 2, 44)), daynight_link(s, here)))
    menu = ''.join([
        '<div id="mtop" class="pnl"><a class="ib l" href="/books/">%s %s</a><div class="mt">%s</div>'
        '<a class="ib r" id="bmb" title="%s">%s</a></div>' % (SVG['back'], T(s, 'books'), E(b['title']), T(s, 'bookmark'), SVG['bm']),
        '<div id="mbot" class="pnl"><div id="sll"></div>'
        '<div class="slr"><a class="ib" id="chp">&#8249;</a><span><input type="range" id="sl" min="0" max="1000" value="0"></span>'
        '<a class="ib" id="chn">&#8250;</a></div>'
        '<div class="mb"><a href="/read/%s/toc">%s<br>%s</a><a href="/read/%s/toc#marks">%s<br>%s</a>'
        '<a id="bset">%s<br>%s</a><a id="bdn"></a></div></div>'
        % (bid, SVG['toc'], T(s, 'toc'), bid, SVG['marks'], T(s, 'bookmarks'), SVG['aa'], T(s, 'appearance')),
        '<div id="set" class="pnl">%s</div>' % settings_sheet(s),
        '<div id="qbar" class="pnl"><a id="qsave">&#9733; %s</a><a id="qcancel">%s</a></div>' % (T(s, 'save_quote'), T(s, 'cancel')),
        '<div id="fnl"></div><div id="toast"></div><div id="dim"></div>',
    ])
    out = [nojs,
           '<div class="wrap"><div class="chap scrollonly">%s%s</div>' % (E(b['title']), (' · ' + E(label)) if label else ''),
           '<div id="vp"><div id="tx" class="text">%s</div></div>' % body,
           '<div id="hdr"><span id="hc">%s</span><span id="clk"></span></div>' % E(label or b['title']),
           '<div id="ftr"><span id="pn"></span><span id="pc"></span></div><div id="pb"><div id="pbf"></div></div>',
           ''.join(nav), '</div>', menu,
           '<script type="text/javascript">%s</script>' % READER_JS.replace('__DATA__', js_json(data))]
    return page('%s — %s' % (b['title'], label or ('%d / %d' % (n + 1, total))), ''.join(out), handler, paged=True)


# ----------------------------------------------------------------------------- http


STATIC = {
    '/read/_icon.png': ('book-icon.png', 'image/png'),          # iOS home screen
    '/read/_favicon.png': ('favicon-32.png', 'image/png'),
    '/read/_favicon.ico': ('favicon.ico', 'image/x-icon'),    # also served as /favicon.ico by nginx
}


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

    def html(self, s):
        self.send(200, s, headers={'Cache-Control': 'no-cache'})

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        u = urlsplit(self.path)
        n = int(self.headers.get('Content-Length') or 0)
        form = parse_qs(self.rfile.read(n).decode('utf-8', 'replace')) if n else {}
        q = parse_qs(u.query)
        b = find_book(q.get('b', [''])[0])
        if not b or b['ext'] != 'epub':
            return self.send(404, 'not found', 'text/plain')
        if u.path == '/read/_pos':
            try:
                c, y = int(q['c'][0]), max(0.0, min(1.0, float(q['y'][0])))
            except Exception:
                return self.send(400, 'bad request', 'text/plain')
            total = len(parse_epub(os.path.join(BOOKS, b['rel']))['spine'])
            if 0 <= c < total:
                save_progress(b['rel'], c, y, total)
            return self.send(204)
        if u.path == '/read/_mark':
            if 'del' in q:
                del_mark(b['rel'], q['del'][0])
                back = q.get('r', [''])[0]
                return self.redirect(back, code=303) if back.startswith('/') else self.send(204)
            try:
                c, y, k = int(q['c'][0]), max(0.0, min(1.0, float(q['y'][0]))), q['k'][0]
            except Exception:
                return self.send(400, 'bad request', 'text/plain')
            total = len(parse_epub(os.path.join(BOOKS, b['rel']))['spine'])
            if k not in ('b', 'q') or not 0 <= c < total:
                return self.send(400, 'bad request', 'text/plain')
            text = ' '.join(form.get('x', [''])[0].split())[:3000 if k == 'q' else 200]
            m = add_mark(b['rel'], k, c, y, text)
            return self.send(200, json.dumps(m, ensure_ascii=False), 'application/json; charset=utf-8')
        self.send(404, 'not found', 'text/plain')

    def do_GET(self):
        try:
            self.route()
        except Exception as ex:  # never leak a traceback page to the browser
            import traceback
            traceback.print_exc()
            s = settings(self)
            self.send(500, page(T(s, 'error'), '<div class="wrap"><p>%s</p><p><a href="/books/">&#8592; %s</a></p></div>'
                                % (T(s, 'open_fail') % E(str(ex)), T(s, 'to_books')), self))

    def route(self):
        u = urlsplit(self.path)
        path, q = unquote(u.path), parse_qs(u.query)
        if path in ('/books', '/books/'):
            return self.html(library(self))
        if path in STATIC:
            name, ctype = STATIC[path]
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), 'rb') as fh:
                return self.send(200, fh.read(), ctype, {'Cache-Control': 'max-age=604800'})
        if path == '/read/_set':
            back = q.get('r', ['/books/'])[0]
            if not back.startswith('/'):
                back = '/books/'
            s = settings(self)
            for k, v in q.items():
                set_value(s, k, v[0])
            return self.redirect(back, [settings_cookie(s)])
        m = re.match(r'^/read/([0-9a-f]{12})/(.*)$', path)
        if not m:
            s = settings(self)
            return self.send(404, page(T(s, 'not_found'), '<div class="wrap"><p>%s.</p><p><a href="/books/">&#8592; %s</a></p></div>'
                                       % (T(s, 'not_found'), T(s, 'to_books')), self))
        b = find_book(m.group(1))
        if not b:
            return self.redirect('/books/')
        if b['ext'] != 'epub':
            return self.redirect(file_url(b))
        info = parse_epub(os.path.join(BOOKS, b['rel']))
        rest = m.group(2)
        if rest == '':
            p = load_json(PROGRESS).get(b['rel'])
            if p and 0 <= p.get('c', -1) < len(info['spine']):
                return self.redirect('/read/%s/%d?y=%.4f' % (b['id'], p['c'], p.get('y', 0)))
            return self.redirect('/read/%s/0' % b['id'])
        if rest == 'toc':
            return self.html(toc_page(self, b, info))
        if rest == 'cover.jpg':
            f = thumb_file(b)
            if not f:
                return self.send(404, 'no cover', 'text/plain', {'Cache-Control': 'max-age=3600'})
            with open(f, 'rb') as fh:
                return self.send(200, fh.read(), 'image/jpeg', {'Cache-Control': 'max-age=2592000'})
        if rest.startswith('res/'):
            name = posixpath.normpath(rest[4:])
            with zipfile.ZipFile(os.path.join(BOOKS, b['rel'])) as z:
                if name not in z.namelist():
                    return self.send(404, 'not found', 'text/plain')
                data = z.read(name)
            ctype = mimetypes.guess_type(name)[0] or 'application/octet-stream'
            return self.send(200, data, ctype, {'Cache-Control': 'max-age=86400'})
        if rest.isdigit() and int(rest) < len(info['spine']):
            try:
                y = max(0.0, min(1.0, float(q.get('y', ['0'])[0])))
            except ValueError:
                y = 0.0
            return self.html(chapter_page(self, b, info, int(rest), y, last='last' in q))
        return self.redirect('/read/%s/' % b['id'])


if __name__ == '__main__':
    os.makedirs(DATA, exist_ok=True)
    threading.Thread(target=warm_thumbs, daemon=True).start()
    srv = ThreadingHTTPServer(('0.0.0.0', 8090), Handler)
    srv.daemon_threads = True
    print('reader listening on :8090', flush=True)
    srv.serve_forever()
