#!/bin/bash

# Antigravity CLI (agy) statusLine hook that caches quota state on disk for the
# waybar and tmux usage trackers.
#
# Usage:
#   Standalone (with "stack_with_default": true):
#     ~/.config/tmux/scripts/agy-usage-capture.sh
#   Chained in front of an existing statusLine command:
#     ~/.config/tmux/scripts/agy-usage-capture.sh --passthrough | <existing-cmd>

CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}"
CACHE="${CACHE_DIR}/agy-usage.json"

passthrough=0
[ "${1:-}" = "--passthrough" ] && passthrough=1

payload=$(cat)
[ "$passthrough" = 1 ] && printf '%s' "$payload"
[ -z "$payload" ] && exit 0

filtered=$(printf '%s' "$payload" | jq -c '
    select((.quota | type == "object") and ((.quota | length) > 0)) |
    {
        updated_at: (now | floor),
        plan_tier: (.plan_tier // null),
        quota: .quota
    }
' 2>/dev/null)

if [ -n "$filtered" ]; then
    mkdir -p "$CACHE_DIR" 2>/dev/null || exit 0
    tmp=$(mktemp "${CACHE}.XXXXXX" 2>/dev/null) || exit 0
    if printf '%s\n' "$filtered" > "$tmp" 2>/dev/null; then
        mv -f "$tmp" "$CACHE" 2>/dev/null || rm -f "$tmp"
    else
        rm -f "$tmp"
    fi
fi

exit 0
