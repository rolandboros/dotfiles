#!/usr/bin/env bash
# Rofi script mode a combi elején: nincs saját listája, csak a begépelt,
# semmire nem illeszkedő szöveget kapja meg (combi: "first mode handles no-match").
# Web cím -> Chrome teljes képernyőn; minden más -> parancsként futtatva (mint a drun).
[ "${ROFI_RETV:-0}" = 0 ] && exit 0
input="$*"
input="${input#"${input%%[![:space:]]*}"}"; input="${input%"${input##*[![:space:]]}"}"
[ -z "$input" ] && exit 0

if [[ "$input" =~ ^(https?|file)://[^[:space:]]+$ ]] \
   || [[ "$input" =~ ^www\.[^[:space:]]+$ ]] \
   || [[ "$input" =~ ^localhost(:[0-9]+)?(/[^[:space:]]*)?$ ]] \
   || [[ "$input" =~ ^([A-Za-z0-9-]+\.)+[A-Za-z]{2,}(:[0-9]+)?(/[^[:space:]]*)?$ ]] \
   || [[ "$input" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}(:[0-9]+)?(/[^[:space:]]*)?$ ]]; then
  setsid -f /home/Roland/.local/bin/open-url-fullscreen "$input" >/dev/null 2>&1
else
  setsid -f sh -c "$input" >/dev/null 2>&1
fi
exit 0
