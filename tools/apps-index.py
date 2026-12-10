#!/usr/bin/env python3
"""Writes apps-data/apps.json: the apps this server offers, read from apps-data/ (put there by fetch-android-apk.sh and
fetch-desktop-app.sh). nginx serves it as /api/ping (the apps check a server address and look for updates with it)
and the files under /apps/ (the start page links to them, nginx/home/).

  {"app": "lamplit",
   "android": {"ver": "1.0.20", "file": "android/lamplit.apk", "size": 5242880},
   "desktop": {"ver": "1.0.3", "files": {"AppImage": {"file": "desktop/lamplit-1.0.3.AppImage", "size": …}, …}}}
"""
import json, os, re

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'apps-data')
# a desktop build's kind by its file name (the desktop app picks its own kind for updates: desktop/src/main.js kind())
KINDS = (('AppImage', r'\.AppImage$'), ('deb', r'\.deb$'), ('rpm', r'\.rpm$'), ('pacman', r'\.pkg\.tar\.\w+$'),
         ('exe', r'\.exe$'), ('dmg', r'\.dmg$'))


def ver(d):
    try:
        return open(os.path.join(ROOT, d, 'version')).read().strip()
    except OSError:
        return ''


out = {'app': 'lamplit'}
apk = os.path.join(ROOT, 'android', 'lamplit.apk')
if os.path.exists(apk):
    out['android'] = {'ver': ver('android'), 'file': 'android/lamplit.apk', 'size': os.path.getsize(apk)}
files = {}
try:
    names = sorted(os.listdir(os.path.join(ROOT, 'desktop')))
except OSError:
    names = []
for n in names:
    for k, rx in KINDS:
        if re.search(rx, n) and k not in files:
            files[k] = {'file': 'desktop/' + n, 'size': os.path.getsize(os.path.join(ROOT, 'desktop', n))}
if files:
    out['desktop'] = {'ver': ver('desktop'), 'files': files}
tmp = os.path.join(ROOT, 'apps.json.tmp')
with open(tmp, 'w') as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
os.replace(tmp, os.path.join(ROOT, 'apps.json'))
print(json.dumps(out))
