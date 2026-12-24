#!/bin/sh
# Videós háttér a laptop kijelzőjén (eDP-1), mpvpaperrel.
# Egyszer lejátssza a videót, a végén kimerevedik az autó oldalnézetén,
# majd előtűnik az "OCEAN BEACH 1985" felirat, és úgy is marad (keep-open).
# A wallpaper-ctl.sh ezen a socketen keresztül vált videót (Super+A, Super+L).
VIDEO="$HOME/Pictures/wallpapers/ocean_beach_1985.mp4"
SOCK="${XDG_RUNTIME_DIR:-/tmp}/mpvpaper.sock"
# csak a laptop (eDP-1) lejátszóját állítjuk le, a monitorét nem
for p in $(pgrep -x mpvpaper); do
    tr '\0' ' ' < /proc/$p/cmdline | grep -q " eDP-1 " && kill "$p"
done
# Vice City zenei vizualizáció (vice-viz) – ha ez a mód van beállítva (váltás: Super+Alt+V)
PIDF="${XDG_RUNTIME_DIR:-/tmp}/vice-viz.pid"
if [ -f "$PIDF" ]; then
    p=$(cat "$PIDF")
    tr '\0' ' ' < /proc/$p/cmdline 2>/dev/null | grep -q "vice-viz" && kill "$p"
fi
if [ "$(cat "$HOME/.config/ocean-beach/wall_mode" 2>/dev/null)" = vice ] && [ -e /usr/lib/libgtk4-layer-shell.so ]; then
    exec "$HOME/.local/bin/vice-viz"
fi
exec mpvpaper -o "no-audio loop-file=no keep-open=yes hwdec=auto input-ipc-server=$SOCK" eDP-1 "$VIDEO"
