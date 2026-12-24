#!/usr/bin/env bash
# Megerősítést kér, mielőtt bezárja az aktív Hyprland ablakot (Super+C).

win=$(hyprctl activewindow -j)
addr=$(jq -r '.address // empty' <<<"$win")
[ -z "$addr" ] && exit 0

class=$(jq -r '.class' <<<"$win")
pid=$(jq -r '.pid // empty' <<<"$win")
title=$(jq -r '.title' <<<"$win")

# A program saját ikonja a .desktop fájlból (StartupWMClass vagy fájlnév alapján)
icon=""
for dir in "$HOME/.local/share/applications" /usr/share/applications \
           /var/lib/flatpak/exports/share/applications "$HOME/.local/share/flatpak/exports/share/applications"; do
    [ -d "$dir" ] || continue
    desktop=$(grep -lisx "StartupWMClass=$class" "$dir"/*.desktop 2>/dev/null | head -n1)
    [ -z "$desktop" ] && desktop=$(find "$dir" -maxdepth 1 -iname "$class.desktop" -print -quit)
    if [ -n "$desktop" ]; then
        icon=$(grep -m1 '^Icon=' "$desktop" | cut -d= -f2-)
        name=$(grep -m1 '^Name=' "$desktop" | cut -d= -f2-)
        [ -n "$icon" ] && break
    fi
done
[ -z "$icon" ] && icon="dialog-warning"
[ -z "$name" ] && name=$class

esc() { printf '%s' "$1" | sed 's/&/\&amp;/g;s/</\&lt;/g;s/>/\&gt;/g'; }
short_title=$title
[ ${#short_title} -gt 32 ] && short_title="${short_title:0:31}…"

choice=$(printf 'Mégse\nBezárás\n' | rofi -dmenu -i -no-custom \
    -theme "$HOME/.config/rofi/confirm-close.rasi" \
    -theme-str "icon-app { filename: \"$icon\"; }" \
    -mesg "<b>$(esc "$name") bezárása?</b>
<span size='small' alpha='55%'>$(esc "$short_title")</span>" \
    -selected-row 0 \
    -me-select-entry '' -me-accept-entry MousePrimary)

if [ "$choice" = "Bezárás" ]; then
    hyprctl dispatch "hl.dsp.window.close({ window = \"address:$addr\" })" >/dev/null
    # Winamp (Soranix): a bezárás után ne maradjon háttérben a lejátszó, a zene is álljon le
    if [ "$class" = "soranix" ] && [ -n "$pid" ]; then
        sleep 0.5
        kill "$pid" 2>/dev/null
        sleep 2
        pgrep -x soranix >/dev/null && pkill -x soranix
    fi
fi
