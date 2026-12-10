#!/bin/sh
# Watches the books folder and converts every *.fb2 / *.fb2.zip into an EPUB placed next to it (the folder is the one
# chosen in the library's Settings, reader-data/config.json; /books by default). A folder that cannot be written (the
# server's /media, mounted read-only) gets its EPUBs in /export/fb2/<the same path>.epub instead.
# Skips files that already have an EPUB (same name, or any EPUB in a Calibre book folder),
# files still being copied (modified < 30s ago) and files that failed before.
# After each pass rebuilds /export/all-books.zip if the book set changed.
set -u
FAILED=/tmp/fb2c-failed
: > "$FAILED"
cd /tmp

root() { python3 -c 'import json,os;r=json.load(open("/reader-data/config.json")).get("root") or "/books";print(r if os.path.isdir(r) else "/books")' 2>/dev/null || echo /books; }

while true; do
  now=$(date +%s)
  ROOT=$(root); export ROOT
  find "$ROOT" -type f \( -name '*.fb2' -o -name '*.fb2.zip' \) | while IFS= read -r f; do
    base="${f%.zip}"; base="${base%.fb2}"; out="$base.epub"; dir=$(dirname "$f")
    if [ ! -w "$dir" ]; then out="/export/fb2/${base#$ROOT/}.epub"; mkdir -p "$(dirname "$out")"; fi
    [ -e "$out" ] && continue
    if [ -e "$dir/metadata.opf" ] && ls "$dir"/*.epub >/dev/null 2>&1; then continue; fi
    grep -qxF "$f" "$FAILED" && continue
    [ $((now - $(stat -c %Y "$f"))) -lt 30 ] && continue

    tmp=$(mktemp -d)
    if "${FB2C:-/usr/local/bin/fb2c}" convert --to epub "$f" "$tmp" >"$tmp.log" 2>&1 &&
       produced=$(find "$tmp" -name '*.epub' | head -n 1) && [ -n "$produced" ]; then
      mv "$produced" "$out" && echo "OK   $out"
    else
      echo "$f" >> "$FAILED"
      echo "FAIL $f"; tail -n 3 "$tmp.log"
    fi
    rm -rf "$tmp" "$tmp.log"
  done
  python3 /fb2c/build_all.py || echo "FAIL zip build"
  sleep 300
done
