#!/usr/bin/env python3
"""Markdown -> PDF.

    python3 tools/md2pdf.py input.md [output.pdf]

Default output: the input file with a .pdf extension.

Markdown is converted to HTML here (built-in mini converter: headings, paragraphs,
lists, tables, code blocks, `code`, **bold**, *italic*, [links](url)), then printed
to PDF by headless Chromium from the ha-vnc-panel Docker image (it already has
Chromium and Cyrillic fonts), so nothing needs to be installed on the host.
"""
import html, os, re, shutil, subprocess, sys, tempfile

IMAGE = 'ha-vnc-panel:local'

CSS = """
@page { size: A4; margin: 16mm 15mm; }
body { font-family: 'DejaVu Sans', 'Liberation Sans', sans-serif; font-size: 10.5pt;
       line-height: 1.45; color: #1d1d1f; }
h1 { font-size: 20pt; border-bottom: 2px solid #03a9f4; padding-bottom: 4px; margin: 0 0 10px; }
h2 { font-size: 15pt; color: #0277bd; margin: 22px 0 8px; border-bottom: 1px solid #ddd;
     padding-bottom: 3px; page-break-after: avoid; }
h3 { font-size: 12pt; margin: 16px 0 6px; page-break-after: avoid; }
p { margin: 6px 0; }
ul, ol { margin: 6px 0; padding-left: 22px; }
li { margin: 2px 0; }
code { font-family: 'DejaVu Sans Mono', 'Liberation Mono', monospace; font-size: 9pt;
       background: #f1f3f5; padding: 1px 4px; border-radius: 3px; }
pre { background: #f6f8fa; border: 1px solid #e1e4e8; border-radius: 5px; padding: 8px 10px;
      white-space: pre-wrap; word-break: break-word; page-break-inside: avoid; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 9.5pt;
        page-break-inside: avoid; }
th, td { border: 1px solid #d0d7de; padding: 4px 6px; text-align: left; vertical-align: top; }
th { background: #eef6fb; }
td code { white-space: nowrap; }
a { color: #0277bd; text-decoration: none; }
"""


def inline(text):
    parts = re.split(r'(`[^`]+`)', text)
    out = []
    for p in parts:
        if p.startswith('`') and p.endswith('`') and len(p) > 1:
            out.append('<code>%s</code>' % html.escape(p[1:-1]))
            continue
        p = html.escape(p, quote=False)
        p = re.sub(r'\[([^\]]+)\]\(([^)\s]+)\)', r'<a href="\2">\1</a>', p)
        p = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', p)
        p = re.sub(r'(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])', r'<i>\1</i>', p)
        out.append(p)
    return ''.join(out)


def cells(line):
    return [c.strip() for c in line.strip().strip('|').split('|')]


def convert(md):
    lines = md.splitlines()
    out, i, para = [], 0, []

    def flush():
        if para:
            out.append('<p>%s</p>' % inline(' '.join(para)))
            del para[:]

    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if s.startswith('```'):
            flush()
            i += 1
            code = []
            while i < len(lines) and not lines[i].strip().startswith('```'):
                code.append(lines[i])
                i += 1
            out.append('<pre><code>%s</code></pre>' % html.escape('\n'.join(code)))
            i += 1
            continue
        m = re.match(r'(#{1,6})\s+(.*)', s)
        if m:
            flush()
            n = len(m.group(1))
            out.append('<h%d>%s</h%d>' % (n, inline(m.group(2)), n))
            i += 1
            continue
        if s.startswith('|') and i + 1 < len(lines) and re.match(r'^\s*\|[\s:|-]+\|\s*$', lines[i + 1]):
            flush()
            head = cells(s)
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                rows.append(cells(lines[i]))
                i += 1
            t = ['<table><tr>%s</tr>' % ''.join('<th>%s</th>' % inline(c) for c in head)]
            for r in rows:
                t.append('<tr>%s</tr>' % ''.join('<td>%s</td>' % inline(c) for c in r))
            out.append(''.join(t) + '</table>')
            continue
        m = re.match(r'^(\s*)([-*]|\d+\.)\s+(.*)', line)
        if m:
            flush()
            tag = 'ol' if m.group(2)[0].isdigit() else 'ul'
            items = []
            while i < len(lines):
                m = re.match(r'^(\s*)([-*]|\d+\.)\s+(.*)', lines[i])
                if m:
                    items.append([len(m.group(1)), m.group(3)])
                elif lines[i].strip() and lines[i].startswith(' ') and items:
                    items[-1][1] += ' ' + lines[i].strip()   # continuation line
                else:
                    break
                i += 1
            out.append(render_list(items, tag))
            continue
        if not s:
            flush()
        else:
            para.append(s)
        i += 1
    flush()
    return '\n'.join(out)


def render_list(items, tag):
    """items: [indent, text]; nested by indentation."""
    html_out, stack = [], []
    for indent, text in items:
        while stack and indent < stack[-1]:
            html_out.append('</li></%s>' % tag)
            stack.pop()
        if not stack or indent > stack[-1]:
            html_out.append('<%s>' % tag)
            stack.append(indent)
        else:
            html_out.append('</li>')
        html_out.append('<li>%s' % inline(text))
    while stack:
        html_out.append('</li></%s>' % tag)
        stack.pop()
    return ''.join(html_out)


def main():
    if len(sys.argv) < 2:
        sys.exit('usage: md2pdf.py input.md [output.pdf]')
    src = os.path.abspath(sys.argv[1])
    dst = os.path.abspath(sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(src)[0] + '.pdf')
    md = open(src, encoding='utf-8').read()
    title = next((l.lstrip('# ').strip() for l in md.splitlines() if l.startswith('# ')), 'Документ')
    page = ('<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><title>%s</title>'
            '<style>%s</style></head><body>%s</body></html>') % (html.escape(title), CSS, convert(md))

    work = tempfile.mkdtemp(prefix='md2pdf-')
    os.chmod(work, 0o777)
    with open(os.path.join(work, 'doc.html'), 'w', encoding='utf-8') as fh:
        fh.write(page)
    cmd = ['docker', 'run', '--rm', '--network=none', '-u', '%d:%d' % (os.getuid(), os.getgid()),
           '-e', 'HOME=/tmp', '-v', work + ':/work', '--entrypoint', 'chromium', IMAGE,
           '--headless', '--no-sandbox', '--disable-gpu', '--no-pdf-header-footer',
           '--print-to-pdf=/work/doc.pdf', 'file:///work/doc.html']
    r = subprocess.run(cmd, capture_output=True, text=True)
    pdf = os.path.join(work, 'doc.pdf')
    if not os.path.exists(pdf):
        sys.stderr.write(r.stdout + r.stderr)
        sys.exit('PDF was not created (needs the Docker image %s: docker compose build vnc-panel)' % IMAGE)
    shutil.move(pdf, dst)
    os.remove(os.path.join(work, 'doc.html'))
    os.rmdir(work)
    print('Готово:', dst)


if __name__ == '__main__':
    main()
