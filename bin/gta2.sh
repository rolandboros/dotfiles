#!/bin/sh
# GTA 2 (GTAMP v11.44) indítása a saját Wine prefixéből
export WINEPREFIX="$HOME/.local/share/wineprefixes/gta2"
export WINEDEBUG=-all
cd "$WINEPREFIX/drive_c/games/GTA2" || exit 1
exec wine gta2.exe "$@"
