#!/bin/sh
# Data folder owned by uid 1000; the app runs as uid 1000 with the GPU render group (VA-API) when the device is there.
mkdir -p /data && chown 1000:1000 /data
# anything under /data made by hand as root (docker exec) would be unwritable for the app
find /data -xdev ! -user 1000 -exec chown 1000:1000 {} + 2>/dev/null || true
if [ -e /dev/dri/renderD128 ]; then G="--groups=$(stat -c %g /dev/dri/renderD128)"; else G="--clear-groups"; fi
exec setpriv --reuid=1000 --regid=1000 $G env HOME=/data python3 -u /app/app.py
