#!/usr/bin/env python3
"""Repairs EPUBs (typically converted from FB2) whose footnote links point to anchors
that do not exist: notes.xhtml holds the notes as plain text "1. ... 2. ..." without ids.
The text is split by the sequential note numbers and rebuilt with one anchor per note.

usage: python3 tools/fix_epub_notes.py [--write] [--backup DIR] book.epub ...
Without --write it only reports what it would do. With --write the original file is
copied to DIR (default: ./backup) first.
"""
import html, re, sys, zipfile, os, shutil
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'reader'))
import app  # noqa: E402  (EPUB parsing from the reader)

BACKUP = 'backup'

HEAD = re.compile(r'(?:Часть [а-яё]+\s*)?Глава [IVXLC]+(?=[А-ЯЁ«])[^.…!?»]*$')

def fix(path, write):
    info = app.parse_epub(path)
    z = zipfile.ZipFile(path)
    notes_doc = 'OPS/notes.xhtml'
    groups, order = {}, []
    for doc in info['spine']:
        t = z.read(doc).decode('utf-8', 'replace')
        for frag in re.findall(r'href="notes\.xhtml#([^"]+)"', t):
            m = re.match(r'^(.*?)(\d+)$', frag)
            pre, num = m.group(1), int(m.group(2))
            if pre not in groups:
                groups[pre] = {}; order.append(pre)
            groups[pre][num] = frag
    raw = z.read(notes_doc).decode('utf-8', 'replace')
    secs = [html.unescape(re.sub(r'<[^>]+>', '', s)) for s in re.findall(r'<div class="note_content">(.*?)</div></div>', raw, re.S)]
    if len(order) == len(secs):
        pairs = list(zip(order, secs))
    elif len(order) == 1:
        pairs = [(order[0], ''.join(secs))]
    else:
        return print('SKIP', path, len(order), 'groups vs', len(secs), 'sections')
    out, total = [], 0
    for pre, text in pairs:
        nums = sorted(groups[pre]); pos = 0; spans = {}
        for k in [n for n in nums if n > 0]:
            m = re.compile(r'(?:(?<=[^\s\d])|(?<=[.!?…»)]\s)|^)%d(?:\.\s?(?=[А-ЯЁA-Z«"(\[…\d])|(?=…|[А-ЯЁA-Z«"(\[]))' % k).search(text, pos)
            if not m:
                return print('FAIL', path, pre, 'item', k, 'not found')
            spans[k] = (m.start(), m.end()); pos = m.end()
        ks = sorted(spans)
        first = spans[ks[0]][0] if ks else len(text)
        lead = text[:first].strip()
        if 0 in nums:                      # note #0: text before the first numbered item
            out.append('<div class="note_section" id="%s"><p>%s</p></div>' % (groups[pre][0], html.escape(lead)))
        elif lead:
            out.append('<h3>%s</h3>' % html.escape(lead))
        for i, k in enumerate(ks):
            end = spans[ks[i + 1]][0] if i + 1 < len(ks) else len(text)
            item = text[spans[k][1]:end].lstrip('. ').strip()
            heading = None
            hm = HEAD.search(item)
            if hm and i + 1 < len(ks):
                heading, item = item[hm.start():].strip(), item[:hm.start()].strip()
            out.append('<div class="note_section" id="%s"><p><b>%d.</b> %s</p></div>' % (groups[pre][k], k, html.escape(item)))
            if heading:
                heading = re.sub(r'(?<=[а-яё])(?=Глава )', '. ', heading)
                heading = re.sub(r'(Глава [IVXLC]+)(?=[А-ЯЁ«])', r'\1. ', heading)
                out.append('<h3>%s</h3>' % html.escape(heading))
        total += len(ks) + (1 if 0 in nums else 0)
    refs = sum(len(g) for g in groups.values())
    print('OK  ', path, 'notes', total, 'refs', refs)
    new = ('<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>Примечания</title>'
           '<link rel="stylesheet" href="bookmania.css" type="text/css" /></head><body><div class="notes">'
           '<h2>Примечания</h2>%s</div></body></html>' % ''.join(out))
    for sample in list(groups[order[0]].values())[:1] + list(groups[order[-1]].values())[-1:]:
        i = new.find('id="%s"' % sample); print('   ', sample, '→', re.sub(r'<[^>]+>', '', new[i:i + 400]).split('>',1)[-1][:160])
    if write:
        os.makedirs(BACKUP, exist_ok=True)
        bak = os.path.join(BACKUP, os.path.basename(path))
        if not os.path.exists(bak):
            shutil.copy2(path, bak)
        tmp = path + '.tmp'
        with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, 'w') as dst:
            for it in src.infolist():
                data = new.encode('utf-8') if it.filename == notes_doc else src.read(it.filename)
                dst.writestr(it, data, compress_type=zipfile.ZIP_STORED if it.filename == 'mimetype' else zipfile.ZIP_DEFLATED)
        os.replace(tmp, path)
        print('    written; backup:', bak)

if __name__ == '__main__':
    args, write = sys.argv[1:], False
    while args and args[0].startswith('--'):
        opt = args.pop(0)
        if opt == '--write':
            write = True
        elif opt == '--backup' and args:
            BACKUP = args.pop(0)
        else:
            sys.exit(__doc__)
    if not args:
        sys.exit(__doc__)
    for p in args:
        fix(p, write)
