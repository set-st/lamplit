#!/usr/bin/env python3
"""Builds /export/all-books.zip (all books, layout Автор/Название.epub) when the
set of books changes. The library page itself is served by the book-reader service."""
import hashlib, os, sys, zipfile

BOOKS, OUT = '/books', '/export'
ZIP, STAMP = OUT + '/all-books.zip', OUT + '/.sig'
EXTS = ('epub', 'pdf')


def scan():
    books = []
    for d, dirs, files in os.walk(BOOKS):
        dirs[:] = [x for x in dirs if not x.startswith('.')]
        for f in files:
            if f.startswith('.') or f.rsplit('.', 1)[-1].lower() not in EXTS:
                continue
            p = os.path.join(d, f)
            rel = os.path.relpath(p, BOOKS)
            author = rel.split(os.sep)[0] if os.sep in rel else ''
            books.append((author, f, rel, os.path.getsize(p), os.path.getmtime(p)))
    key = lambda b: (b[0].casefold().replace('ё', 'е'), b[1].casefold().replace('ё', 'е'))
    return sorted(books, key=key)


def build_zip(books):
    tmp = ZIP + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_STORED) as z:
        for _, _, rel, _, _ in books:
            z.write(os.path.join(BOOKS, rel), rel)
    os.replace(tmp, ZIP)


def main():
    books = scan()
    sig = hashlib.sha1(repr(books).encode()).hexdigest()
    if all(os.path.exists(p) for p in (ZIP, STAMP)) and open(STAMP).read() == sig:
        return
    build_zip(books)
    with open(STAMP, 'w') as fh:
        fh.write(sig)
    print('ZIP  %d books (%.0f MB)' % (len(books), os.path.getsize(ZIP) / 1048576.0))
    sys.stdout.flush()


if __name__ == '__main__':
    main()
