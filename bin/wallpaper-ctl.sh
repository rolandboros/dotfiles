#!/bin/sh
# Laptop-háttér vezérlése (mpvpaper fut a video-wallpaper.sh-ból).
#   wallpaper-ctl.sh play   – az egész videó újra (Super+A)
#   wallpaper-ctl.sh flash  – felvillannak a neonok, lámpák és az 1985 fénye (Super+L)
# A futó lejátszóba tölti be a fájlt, így nincs villanás; ha nem fut, elindítja.
# Előtte leveszi a zenére lüktető fényréteget (ocean-beat.py), hogy ne lógjon a mozgó videón.
# Vice City vizualizáció módban nincs videó, amit újra lehetne játszani
[ "$(cat "$HOME/.config/ocean-beach/wall_mode" 2>/dev/null)" = vice ] && exit 0
DIR="$HOME/Pictures/wallpapers"
SOCK="${XDG_RUNTIME_DIR:-/tmp}/mpvpaper.sock"
case "$1" in
    play)  FILE="$DIR/ocean_beach_1985.mp4" ;;
    flash) FILE="$DIR/ocean_beach_1985_flash.mp4" ;;
    *) echo "használat: $0 play|flash" >&2; exit 1 ;;
esac
if [ -S "$SOCK" ] && \
   printf '{"command":["overlay-remove",1]}\n{"command":["overlay-remove",2]}\n{"command":["overlay-remove",3]}\n{"command":["set_property","loop-file","no"]}\n{"command":["loadfile","%s","replace"]}\n{"command":["set_property","pause",false]}\n' "$FILE" \
     | socat -t 1 - "UNIX-CONNECT:$SOCK" >/dev/null 2>&1; then
    # (a keep-open a videó végén szünetre áll, ezt a szünetet oldjuk fel az új fájlnál)
    exit 0
fi
# nem fut (vagy régi, socket nélküli példány) – indítás elölről ezzel a fájllal
# csak a laptop (eDP-1) lejátszóját állítjuk le, a monitorét nem
for p in $(pgrep -x mpvpaper); do
    tr '\0' ' ' < /proc/$p/cmdline | grep -q " eDP-1 " && kill "$p"
done
exec mpvpaper -o "no-audio loop-file=no keep-open=yes hwdec=auto input-ipc-server=$SOCK" eDP-1 "$FILE"
