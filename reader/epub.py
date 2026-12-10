"""EPUB parsing (spine, contents, metadata, cover candidates; cached per file version) and cover thumbnails."""
import html, io, logging, os, posixpath, re, threading, zipfile, zlib
import xml.etree.ElementTree as ET
from urllib.parse import unquote

from storage import DATA

THUMBS = os.path.join(DATA, 'thumbs')
THUMB_SIZE = (300, 450)
log = logging.getLogger('reader')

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
    manifest, mtypes, prop_covers, nav_href, ncx_href = _manifest(opf, opf_dir)
    meta, meta_covers = _metadata(opf, opf_dir, manifest)
    covers = meta_covers + prop_covers + [href for href, mt in mtypes.items()
                                          if mt.startswith('image/') and 'cover' in href.lower().rsplit('/', 1)[-1]]
    spine, ncx_href = _spine(opf, manifest, names, ncx_href)
    toc = _toc(z, names, ncx_href, nav_href)
    titles, labels = _labels(toc, spine)
    return dict(spine=spine, toc=toc, titles=titles, labels=labels, cum=_cumulative(z, spine), meta=meta,
                covers=_cover_candidates(z, names, meta, spine, covers))


def _manifest(opf, opf_dir):
    """({id: path}, {path: media type}, [cover-image paths], nav path, NCX path) of the OPF's manifest."""
    manifest, mtypes, covers = {}, {}, []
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
    return manifest, mtypes, covers, nav_href, ncx_href


def _metadata(opf, opf_dir, manifest):
    """(metadata (Dublin Core + Calibre), [covers declared in it, the last declared first])."""
    meta, covers = {}, []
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
    return meta, covers


def _spine(opf, manifest, names, ncx_href):
    """([spine paths present in the archive], the NCX path, the spine's toc attribute winning)."""
    spine = []
    for it in opf.iter():
        if local(it.tag) == 'spine' and it.get('toc') in manifest:
            ncx_href = manifest[it.get('toc')]
        if local(it.tag) == 'itemref' and manifest.get(it.get('idref')) in names:
            spine.append(manifest[it.get('idref')])
    return spine, ncx_href


def _toc(z, names, ncx_href, nav_href):
    """[(level, label, path, frag)] from the NCX, else from the EPUB 3 nav document; [] if both are broken."""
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
            _ncx_toc(ET.fromstring(z.read(ncx_href)), posixpath.dirname(ncx_href), add)
        elif nav_href and nav_href in names:
            doc = z.read(nav_href).decode('utf-8', 'replace')
            for m in re.finditer(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', doc, re.S):
                add(0, re.sub(r'<[^>]+>', '', html.unescape(m.group(2))), m.group(1),
                    posixpath.dirname(nav_href))
    except Exception:
        pass
    return toc


def _ncx_toc(ncx, base, add):
    def walk(node, level):
        for ch in node:
            if local(ch.tag) == 'navPoint':
                label = ''.join(t.text or '' for t in ch.iter() if local(t.tag) == 'text')
                src = next((c.get('src') for c in ch.iter() if local(c.tag) == 'content'), None)
                add(level, label, src, base)
                walk(ch, level + 1)
    for nm in ncx.iter():
        if local(nm.tag) == 'navMap':
            walk(nm, 0)


def _labels(toc, spine):
    """({path: its first contents label}, [label per spine item, the previous one carried on])."""
    titles = {}
    for _, label, p, _ in toc:
        titles.setdefault(p, label)
    labels, cur = [], ''
    for p in spine:
        cur = titles.get(p, cur)
        labels.append(cur)
    return titles, labels


def _cumulative(z, spine):
    sizes = [max(z.getinfo(p).file_size, 1) for p in spine]
    total, acc, cum = float(sum(sizes) or 1), 0, [0.0]
    for s in sizes:
        acc += s
        cum.append(round(acc / total, 6))
    return cum


def _cover_candidates(z, names, meta, spine, covers):
    """Cover candidates: declared cover, cover page image, "cover" files; then (marked
    with a leading '?') images from the first pages, accepted only if portrait."""
    def page_images(doc):
        try:
            t = z.read(doc).decode('utf-8', 'replace')
        except KeyError:
            return []
        base = posixpath.dirname(doc)
        return [posixpath.normpath(posixpath.join(base, unquote(u)))
                for u in re.findall(r'(?:src|xlink:href|href)\s*=\s*["\']([^"\'#]+\.(?:jpe?g|png|gif))', t, re.I)]
    if meta.get('cover_page') in names:
        covers = covers + page_images(meta['cover_page'])
    for doc in spine[:3]:
        covers = covers + ['?' + c for c in page_images(doc)]
    seen, cands = set(), []
    for c in covers:
        if c and c.lstrip('?') in names and c.lstrip('?') not in seen:
            seen.add(c.lstrip('?'))
            cands.append(c)
    return cands


def book_pct(info, c, y):
    cum = info['cum']
    if not 0 <= c < len(cum) - 1:
        return 0.0
    return cum[c] + y * (cum[c + 1] - cum[c])

# ----------------------------------------------------------------------------- covers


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


def cover_url(b):
    return '/read/%s/cover.jpg?v=%d' % (b['id'], b['mtime'])
