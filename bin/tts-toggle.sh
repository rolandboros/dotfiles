#!/usr/bin/env bash

MODEL="$HOME/.local/share/piper-voices/hu_HU-anna-medium.onnx"

# 1. Ha már beszél, leállítjuk (Toggle viselkedés)
if pgrep -x piper > /dev/null || pgrep -x piper-tts > /dev/null || pgrep -x pw-play > /dev/null; then
    pkill -x piper
    pkill -x piper-tts
    pkill -x pw-play
    notify-send -a "Felolvasó" -t 1500 "TTS" "Felolvasás leállítva."
    exit 0
fi

# 2. Szöveg kinyerése: először az egérrel kijelölt (primary), ha üres, a vágólap (clipboard)
TEXT=$(wl-paste --primary 2>/dev/null)
if [ -z "$TEXT" ]; then
    TEXT=$(wl-paste 2>/dev/null)
fi

# 3. Ellenőrzés: van-e érdemi szöveg
if [ -z "$TEXT" ]; then
    notify-send -a "Felolvasó" -t 2000 "TTS Hiba" "Nincs kijelölt vagy másolt szöveg!"
    exit 1
fi

# 3/b. Sortörések összefűzése: a Piper minden sort külön mondatként olvas fel,
#      és utána szünetet tart. Az elválasztott szavakat (pl. "háló-\nzat") egyesítjük,
#      a sima sortöréseket szóközre cseréljük, csak az üres sorral jelölt
#      bekezdéshatárok maradnak meg sortörésként.
TEXT=$(printf '%s' "$TEXT" | perl -CSD -0777 -pe '
    s/\r//g;
    s/(\p{L})-\n[ \t]*(?=\p{Ll})/$1/g;
    s/\n[ \t]*(\n[ \t]*)+/\x{1}/g;
    s/[ \t]*\n[ \t]*/ /g;
    s/\x{1}/\n/g;
')

notify-send -a "Felolvasó" -t 1500 "TTS" "Felolvasás indítása..."

# 4. Átadás a Pipernek és a PipeWire lejátszónak
echo "$TEXT" | piper \
  --model "$MODEL" \
  --output-raw 2>/dev/null | pw-play --raw --rate 22050 --channels 1 --format s16 -
