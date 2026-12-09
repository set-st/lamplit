#!/bin/sh
# music-out: the system D-Bus, BlueZ and bluez-alsa for Bluetooth speakers (only when the host has an adapter), then
# the outputs service. Runs as root: Bluetooth needs it (the music folder is only read).
mkdir -p /data/bluetooth /run/dbus && chmod 700 /data/bluetooth
rm -f /run/dbus/pid
if [ -e /sys/class/bluetooth/hci0 ]; then
  dbus-daemon --system --fork
  /usr/libexec/bluetooth/bluetoothd --noplugin=sap >/dev/null 2>&1 &
  sleep 1
  bluealsa -p a2dp-source >/dev/null 2>&1 &
  sleep 0.5
fi
cd /app && exec python3 -u outputs.py
