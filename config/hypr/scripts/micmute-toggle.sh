#!/bin/sh
# Toggle mute on ALL microphones together, so the Fn+F4 LED (driven by the
# internal Dmic) always matches the real state. Follows the default source.
if wpctl get-volume @DEFAULT_AUDIO_SOURCE@ | grep -q MUTED; then m=0; else m=1; fi
pactl list short sources | awk '$2 !~ /\.monitor$/ {print $2}' | while read -r s; do
    pactl set-source-mute "$s" "$m"
done
