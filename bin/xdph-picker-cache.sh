#!/bin/sh
# xdph custom picker: a hyprland-share-picker választását egy megosztás idejére megjegyzi.
# A Vesktop Waylanden egy megosztásnál 3+ portal-kérést küld (forráslista, nagy előnézet,
# Go Live), így ezekre nem ugrik fel újra a választó.
# A választás addig érvényes, amíg a Go Live stream el nem indul és véget nem ér
# (ezt a háttérfigyelő a PipeWire-ből látja), vagy amíg GIVEUP másodpercig nem indul stream.
CACHE="${XDG_RUNTIME_DIR:-/tmp}/xdph-picker-cache"
LOG="${XDG_RUNTIME_DIR:-/tmp}/xdph-picker.log"
GIVEUP=180      # ennyi idő alatt Go Live nélkül a választás elvész (pl. megszakított megosztás)
LIVE_AFTER=3    # ennyi másodpercig folyamatosan élő portal-forrás = Go Live stream (az előnézeti kérések <1 mp-esek)

log() { echo "$(date +%T.%N | cut -c1-12) $*" >> "$LOG"; }

portal_streams() {
    pw-dump 2>/dev/null | grep -c '"node.name": "xdg-desktop-portal-hyprland"'
}

watch_stream() {
    # a portal pipe-jait lezárjuk, különben az xdph a figyelő végéig várna a választóra
    for fd in $(ls /proc/self/fd); do
        [ "$fd" -gt 2 ] && eval "exec $fd>&-"
    done
    started=$(date +%s); live=0; since=0
    while [ -f "$CACHE" ]; do
        n=$(portal_streams); now=$(date +%s)
        if [ "$n" -gt 0 ]; then
            [ "$since" -eq 0 ] && since=$now
            [ "$live" -eq 0 ] && [ $((now - since)) -ge "$LIVE_AFTER" ] && { live=1; log "stream live"; }
        else
            since=0
            [ "$live" -eq 1 ] && { log "stream ended, cache cleared"; break; }
        fi
        [ "$live" -eq 0 ] && [ $((now - started)) -ge "$GIVEUP" ] && { log "no Go Live, cache cleared"; break; }
        sleep 1
    done
    rm -f "$CACHE"
}

if [ -f "$CACHE" ]; then
    cat "$CACHE"
    log "cache  $(cat "$CACHE")"
    exit 0
fi

log "picker open"
# restore token ("r" jelző) kivétele: e nélkül a Vesktop később kérdés nélkül a régi képernyőt kapná
out=$(/usr/bin/hyprland-share-picker "$@" | sed 's/^\[SELECTION\]\([a-z]*\)r\([a-z]*\)\//[SELECTION]\1\2\//')
rc=$?
log "picker done rc=$rc $(printf '%s' "$out" | grep -o '\[SELECTION\].*')"
printf '%s\n' "$out"
case "$out" in
    *"[SELECTION]"*)
        printf '%s\n' "$out" > "$CACHE"
        watch_stream </dev/null >/dev/null 2>&1 &
        ;;
esac
exit $rc
