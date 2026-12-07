#!/bin/sh
# Data folder owned by uid 1000; the app runs as uid 1000 with the GPU render group (VA-API) when the device is there.
mkdir -p /data && chown 1000:1000 /data
if [ -e /dev/dri/renderD128 ]; then G="--groups=$(stat -c %g /dev/dri/renderD128)"; else G="--clear-groups"; fi
exec setpriv --reuid=1000 --regid=1000 $G env HOME=/data python3 -u /app/app.py
