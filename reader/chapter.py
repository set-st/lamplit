"""A chapter of an EPUB as safe HTML: sanitised (an allowlist; EPUBs are untrusted), links rewritten to the reader's
addresses, footnote links marked with their notes' text."""
import html, os, posixpath, re, zipfile
from html.parser import HTMLParser
from urllib.parse import quote, unquote

import nh3

E = html.escape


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
