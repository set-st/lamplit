#!/bin/sh
# Downloads the newest desktop app built by GitHub Actions (.github/workflows/desktop.yml) into apps-data/desktop/,
# where the server offers it (nginx /apps/): the start page (http://<server>:8080/) and the app's own updates.
# Needs the GitHub CLI (gh) logged in to this repository.
set -e
cd "$(dirname "$0")/.."
run=$(gh run list --workflow desktop.yml --branch main --limit 20 --json databaseId,number,conclusion \
  -q '[.[] | select(.conclusion == "success")][0] // empty | "\(.databaseId) \(.number)"')
[ -n "$run" ] || { echo "no successful build of main yet" >&2; exit 1; }
id=${run% *}; num=${run#* }
case "$id$num" in *[!0-9]*|'') echo "unexpected answer from gh: $run" >&2; exit 1;; esac
tmp=$(mktemp -d)
gh run download "$id" -p 'desktop-*' -D "$tmp"   # desktop-linux, desktop-windows, desktop-macos
mkdir -p apps-data/desktop
# only the new build stays (the app finds its file by its kind: AppImage, deb, rpm, pacman, exe, dmg)
find apps-data/desktop -maxdepth 1 -type f -delete
find "$tmp" -type f -exec mv {} apps-data/desktop/ \;
echo "1.0.$num" > apps-data/desktop/version     # = the version of that build (desktop.yml)
rm -rf "$tmp"
python3 tools/apps-index.py >/dev/null
ls -la apps-data/desktop
