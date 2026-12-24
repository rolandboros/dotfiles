#!/bin/sh
# Ocean Beach 1985 – a külső 4K monitor (HDMI-A-1) háttere: ugyanaz a világ, a sugárút
# a pálmasorral és a hotelekkel. Panorámaként a laptop képe fölé illeszkedik.
# Az ocean-beat.py ezen a socketen keresztül villantja a neonokat a zenére.
OUT="${1:-HDMI-A-1}"
VIDEO="$HOME/Pictures/wallpapers/ocean_beach_monitor_still30.mp4"
# Finoman tompított színek csak a monitoron (mpv: -100..100, 0 = eredeti). Visszaállítás: SAT=0
SAT="${OCEAN_HDMI_SAT:--10}"
SOCK="${XDG_RUNTIME_DIR:-/tmp}/mpvpaper-hdmi.sock"
# csak a monitor saját lejátszóját állítjuk le (a laptopét nem)
for p in $(pgrep -x mpvpaper); do
    tr '\0' ' ' < /proc/$p/cmdline | grep -q " $OUT " && kill "$p"
done
exec mpvpaper -o "no-audio loop-file=no keep-open=yes hwdec=auto saturation=$SAT input-ipc-server=$SOCK" "$OUT" "$VIDEO"
