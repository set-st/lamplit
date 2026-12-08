#!/bin/sh
# Data folder owned by uid 1000; the app runs as uid 1000 (the music folder is only read).
mkdir -p /data && chown 1000:1000 /data
find /data -xdev ! -user 1000 -exec chown 1000:1000 {} + 2>/dev/null || true
exec setpriv --reuid=1000 --regid=1000 --clear-groups env HOME=/data python3 -u /app/app.py
