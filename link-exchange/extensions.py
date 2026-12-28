"""The browser extensions offered for download: zipped Chrome/Firefox folders mounted into the container.

The download link builds a zip on request from the mounted folder (EXTENSIONS_CHROME / EXTENSIONS_FIREFOX,
by default /extensions/chrome and /extensions/firefox; docker-compose mounts chrome-extension/ and
firefox-extension/ there read-only), so it always matches the code in the repository.
"""
import io, json, os, zipfile

DEFAULTS = {'chrome': '/extensions/chrome', 'firefox': '/extensions/firefox'}
ENV = {'chrome': 'EXTENSIONS_CHROME', 'firefox': 'EXTENSIONS_FIREFOX'}
FILENAMES = {'chrome': 'lamplit-links-chrome.zip', 'firefox': 'lamplit-links-firefox.xpi'}
SKIP = {'__pycache__', 'node_modules'}


def directory(kind):
    return os.environ.get(ENV[kind]) or DEFAULTS[kind]


def _files(root):
    out = []
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith('.'))
        for name in sorted(files):
            if name.startswith('.') or name.endswith('.pyc'):
                continue
            full = os.path.join(base, name)
            rel = os.path.relpath(full, root).replace(os.sep, '/')
            out.append((full, rel))
    return out


def build_zip(kind):
    """Zip bytes of the extension folder (manifest.json at the archive root), or None when the folder is absent."""
    root = directory(kind)
    if not os.path.isdir(root):
        return None
    files = _files(root)
    if not any(rel == 'manifest.json' for _, rel in files):
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for full, rel in files:
            zf.write(full, rel)
    return buf.getvalue()


def info(kind):
    """What the extensions page shows: availability, version, archive size."""
    root = directory(kind)
    out = {'kind': kind, 'available': False, 'version': '', 'name': 'Lamplit Links',
           'size': 0, 'filename': FILENAMES[kind]}
    manifest = os.path.join(root, 'manifest.json')
    try:
        with open(manifest, 'r', encoding='utf-8') as fh:
            meta = json.load(fh)
    except (OSError, ValueError):
        return out
    data = build_zip(kind)
    if data is None:
        return out
    out.update(available=True, version=str(meta.get('version') or ''),
               name=str(meta.get('name') or 'Lamplit Links'), size=len(data))
    return out
