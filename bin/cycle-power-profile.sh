#!/usr/bin/env bash
# F8: low-power → balanced → performance → ULTRA → low-power …
# ULTRA = low-power profil + turbó ki, 10 W, EPP=power, Wi-Fi power_save (sudo ultra-power)
#         + Hyprland blur/árnyék/animációk ki + videós háttér és ocean-* scriptek szüneteltetése

PROFILE_FILE="/sys/firmware/acpi/platform_profile"
ULTRA_FLAG="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/ultra-power.active"
# csak a pontos parancssorokra illeszkedik (egy laza -f minta más folyamatokat, pl. terminált/appot is megállítana)
# A laptop mpvpaper-ét NEM fagyasztjuk le SIGSTOP-pal: egy leállított Wayland-kliens nem tud reagálni,
# ha a kijelző közben ki/be kapcsol (fedél, DPMS), és a Hyprland eldobja a háttérréteget → fekete háttér.
# Helyette IPC-n szüneteltetjük (a szünetelő mpv ~0 CPU-t eszik, de életben marad).
BG_PROCS='^([^ ]*python3 /home/Roland/\.local/bin/ocean-(beat\.py|lyrics\.py|parallax))$'
MPV_SOCK="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/mpvpaper.sock"
MPV_PAUSED_FLAG="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/ultra-power.mpv-paused"

mpv_ipc() { printf '%s\n' "$1" | timeout 2 socat -t 1 - "UNIX-CONNECT:$MPV_SOCK" 2>/dev/null; }

# ha a laptop háttérrétege valamiért elveszett (vagy a lejátszó nem fut / nem válaszol), újraindítjuk
wallpaper_check() {
    [ "$(cat "$HOME/.config/ocean-beach/wall_mode" 2>/dev/null)" = vice ] && return
    if ! timeout 3 hyprctl layers | sed -n '/^Monitor eDP-1/,/^Monitor /p' | grep -q 'namespace: mpvpaper' \
       || ! mpv_ipc '{"command":["get_property","pause"]}' | grep -q '"error":"success"'; then
        setsid -f "$HOME/.local/bin/video-wallpaper.sh" >/dev/null 2>&1
    fi
}

if [ ! -w "$PROFILE_FILE" ]; then
    notify-send -a "Energia" -u critical "Platform Profile" "Nincs írási jog a fájlhoz!"
    exit 1
fi

ultra_on() {
    echo low-power > "$PROFILE_FILE"
    sudo -n /usr/local/bin/ultra-power on || notify-send -a "Energia" -u critical "Ultra mód" "sudo ultra-power nem futott le"
    hyprctl eval 'hl.config({decoration={blur={enabled=false}, shadow={enabled=false}}, animations={enabled=false}})' >/dev/null
    pkill -STOP -f "$BG_PROCS"
    # csak akkor szüneteltetünk (és oldjuk fel később), ha épp játszott – a végén kimerevedett videóhoz nem nyúlunk
    if mpv_ipc '{"command":["get_property","pause"]}' | grep -q '"data":false'; then
        mpv_ipc '{"command":["set_property","pause",true]}' >/dev/null && touch "$MPV_PAUSED_FLAG"
    fi
    touch "$ULTRA_FLAG"
}

ultra_off() {
    sudo -n /usr/local/bin/ultra-power off
    hyprctl eval 'hl.config({decoration={blur={enabled=true}, shadow={enabled=true}}, animations={enabled=true}})' >/dev/null
    pkill -CONT -f "$BG_PROCS"
    # régi (SIGSTOP-os) változatból itt maradt lefagyott lejátszó feloldása
    pkill -CONT -x mpvpaper
    if [ -e "$MPV_PAUSED_FLAG" ]; then
        mpv_ipc '{"command":["set_property","pause",false]}' >/dev/null
        rm -f "$MPV_PAUSED_FLAG"
    fi
    wallpaper_check
    rm -f "$ULTRA_FLAG"
}

if [ -e "$ULTRA_FLAG" ]; then
    ultra_off
    NEXT="low-power"
else
    case "$(cat "$PROFILE_FILE")" in
        low-power)   NEXT="balanced" ;;
        balanced)    NEXT="performance" ;;
        performance) NEXT="ultra" ;;
        *)           NEXT="balanced" ;;
    esac
fi

if [ "$NEXT" = "ultra" ]; then
    ultra_on
    notify-send -a "Energia" -u low -t 2500 "Platform Profile" "Új profil: ULTRA akkukímélő\n(10 W, turbó ki, effektek és videós háttér ki)"
else
    echo "$NEXT" > "$PROFILE_FILE"
    notify-send -a "Energia" -u low -t 1500 "Platform Profile" "Új profil: $NEXT"
fi
