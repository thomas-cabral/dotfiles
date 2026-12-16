#!/bin/sh
# Cover and buttons for Waybar's group/media. State comes from mediaplayer.py.
state="${XDG_RUNTIME_DIR:-/tmp}/waybar-media"
status=$(cat "$state/status" 2>/dev/null)
player=$(cat "$state/player" 2>/dev/null)

case "$1" in
    cover)
        [ -n "$status" ] && [ -f "$state/cover.png" ] && echo "$state/cover.png"
        ;;
    button) # Waybar hides a module whose exec prints nothing
        [ -n "$status" ] && printf '{"text":" ","alt":"%s"}\n' "$status"
        ;;
    play-pause|next|previous)
        [ -n "$player" ] && playerctl -p "$player" "$1"
        ;;
esac
exit 0
