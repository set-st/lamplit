#!/bin/sh
# Virtual screen + VNC server (only changed regions are sent) + Chromium kiosk.
GEOM=${GEOMETRY:-768x1024}
URL=${URL:?URL (Home Assistant address) is not set}
PROFILE=/data/chromium
mkdir -p "$PROFILE"
rm -f /tmp/.X1-lock /tmp/.X11-unix/X1 "$PROFILE"/Singleton*

Xvnc :1 -geometry "$GEOM" -depth 24 -rfbport 5900 -SecurityTypes None \
     -AlwaysShared -AcceptSetDesktopSize=0 -FrameRate 30 -CompareFB 1 &
export DISPLAY=:1
sleep 2
W=${GEOM%x*}; H=${GEOM#*x}
# Window manager keeps the kiosk window full-screen when the client resizes the desktop.
matchbox-window-manager -use_titlebar no -use_cursor no &
# Touch panel: invisible cursor (theme "blank" from the Dockerfile) also on the root window.
xrdb -merge /etc/X11/Xresources-blank
xsetroot -cursor_name left_ptr

while true; do
  # Suppress the "Chromium didn't shut down correctly" bar.
  P="$PROFILE/Default/Preferences"
  [ -f "$P" ] && sed -i 's/"exited_cleanly":false/"exited_cleanly":true/; s/"exit_type":"[A-Za-z]*"/"exit_type":"Normal"/' "$P"
  chromium --no-sandbox --kiosk --no-first-run --noerrdialogs --disable-infobars \
    --disable-session-crashed-bubble --disable-translate --disable-features=Translate \
    --password-store=basic --disable-gpu --user-data-dir="$PROFILE" \
    --window-position=0,0 --window-size="$W,$H" --force-device-scale-factor=1 \
    --disable-dev-shm-usage --overscroll-history-navigation=0 \
    "$URL" >/dev/null 2>&1
  sleep 2
done
