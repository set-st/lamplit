#!/bin/sh
# Downloads the newest Android app built by GitHub Actions (.github/workflows/android.yml) into apps-data/android/,
# where the server offers it: the start page (http://<server>:8080/, nginx/home/), /apps/android/lamplit.apk, and
# Movies -> Settings (http://<server>:8080/movies/app.apk, for older builds of the app).
# Needs the GitHub CLI (gh) logged in to this repository.
set -e
cd "$(dirname "$0")/.."
# (not "--status success": that filter lags behind for a minute or two after a build finishes)
run=$(gh run list --workflow android.yml --branch main --limit 20 --json databaseId,number,conclusion \
  -q '[.[] | select(.conclusion == "success")][0] // empty | "\(.databaseId) \(.number)"')
[ -n "$run" ] || { echo "no successful build of main yet" >&2; exit 1; }
id=${run% *}; num=${run#* }
case "$id$num" in *[!0-9]*|'') echo "unexpected answer from gh: $run" >&2; exit 1;; esac
tmp=$(mktemp -d)
gh run download "$id" -n movies-app -D "$tmp"
mkdir -p apps-data/android
mv "$tmp/movies-app.apk" apps-data/android/lamplit.apk
echo "1.0.$num" > apps-data/android/version     # = versionName of that build (android.yml), shown in the apps' settings
rmdir "$tmp"
python3 tools/apps-index.py >/dev/null
echo "apps-data/android/lamplit.apk 1.0.$num from build $id"
