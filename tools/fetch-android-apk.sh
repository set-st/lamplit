#!/bin/sh
# Downloads the newest Android app built by GitHub Actions (.github/workflows/android.yml) into media-data/app/,
# where the Movies service offers it: Settings -> "App for Android", http://<server>:8080/movies/app.apk.
# Needs the GitHub CLI (gh) logged in to this repository.
set -e
cd "$(dirname "$0")/.."
# (not "--status success": that filter lags behind for a minute or two after a build finishes)
run=$(gh run list --workflow android.yml --limit 20 --json databaseId,number,conclusion \
  -q '[.[] | select(.conclusion == "success")][0] | "\(.databaseId) \(.number)"')
id=${run% *}; num=${run#* }
[ -n "$id" ] || { echo "no successful build yet"; exit 1; }
tmp=$(mktemp -d)
gh run download "$id" -n movies-app -D "$tmp"
mkdir -p media-data/app
mv "$tmp/movies-app.apk" media-data/app/movies-app.apk
echo "1.0.$num" > media-data/app/movies-app.version     # = versionName of that build (android.yml), shown in Settings
rmdir "$tmp"
echo "media-data/app/movies-app.apk 1.0.$num from build $id"
