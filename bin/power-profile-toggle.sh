#!/bin/bash

# Jelenlegi profil lekérdezése (üres karakterek levágásával)
CURRENT=$(powerprofilesctl get 2>/dev/null | tr -d '[:space:]')

# Következő profil és a megjelenítési adatok meghatározása
case "$CURRENT" in
    power-saver)
        NEXT_PROFILE="balanced"
        TITLE="Kiegyensúlyozott mód"
        ICON="/usr/share/icons/breeze-dark/status/24/battery-100-charging.svg"
        ;;
    balanced)
        NEXT_PROFILE="performance"
        TITLE="Teljesítmény mód"
        ICON="/usr/share/icons/breeze-dark/status/24/battery-080.svg"
        ;;
    performance|*)
        NEXT_PROFILE="power-saver"
        TITLE="Energiatakarékos mód"
        ICON="/usr/share/icons/breeze-dark/status/24/battery-low.svg"
        ;;
esac

# 1. Profil tényleges beállítása a rendszerben
if ! powerprofilesctl set "$NEXT_PROFILE"; then
    notify-send -a "Energia" -u critical "Hiba" "A profilváltás sikertelen: $NEXT_PROFILE"
    exit 1
fi

# 2. Értesítés megjelenítése a felületen
notify-send \
    -a "Power Profiles" \
    -h string:x-canonical-private-synchronous:power_profile \
    -u low \
    -i "$ICON" \
    "Teljesítmény-profil" \
    "Aktív mód: $TITLE"
