#!/bin/sh
# Keep yt-dlp fresh (YouTube changes often), then run the app as an unprivileged user.
if [ "${TUBE_AUTOUPDATE:-1}" = 1 ]; then
  timeout 120 pip install -q -U --no-cache-dir --root-user-action=ignore "yt-dlp[default]" 2>&1 | tail -2
fi
mkdir -p /data/cache /data/.cache && chown -R 1000:1000 /data 2>/dev/null
exec setpriv --reuid=1000 --regid=1000 --clear-groups env HOME=/data python3 -u /app/app.py
