#!/bin/bash

# Fetch Claude OAuth usage JSON (same endpoint Claude Code's /usage uses),
# cached on disk. Shared by the waybar and tmux widgets so the endpoint is
# hit at most once per TTL — it returns 429 when polled too often.

CACHE="${XDG_RUNTIME_DIR:-/tmp}/claude-usage.json"
STAMP="${CACHE}.stamp"
TTL=120

file_age() {
    local mtime
    mtime=$(stat -c %Y "$1" 2>/dev/null || stat -f %m "$1" 2>/dev/null) || return 1
    echo $(( $(date +%s) - mtime ))
}

# Fresh, non-empty cache: serve it
if [ -s "$CACHE" ] && [ "$(file_age "$CACHE")" -lt "$TTL" ] 2>/dev/null; then
    cat "$CACHE"
    exit 0
fi

# Back off between fetch attempts (success or failure) so a 429/outage
# doesn't get hammered on every widget tick. Serve stale data meanwhile.
if [ -f "$STAMP" ] && [ "$(file_age "$STAMP")" -lt "$TTL" ] 2>/dev/null; then
    [ -s "$CACHE" ] && cat "$CACHE"
    exit 0
fi
touch "$STAMP" 2>/dev/null

token=$(jq -r '.claudeAiOauth.accessToken // empty' "$HOME/.claude/.credentials.json" 2>/dev/null)
if [ -n "$token" ]; then
    fresh=$(curl -sf --max-time 10 "https://api.anthropic.com/api/oauth/usage" \
        -H "Authorization: Bearer $token" \
        -H "anthropic-beta: oauth-2025-04-20" 2>/dev/null)
    if [ -n "$fresh" ] && echo "$fresh" | jq -e '.five_hour' >/dev/null 2>&1; then
        printf '%s' "$fresh" > "$CACHE"
        printf '%s' "$fresh"
        exit 0
    fi
fi

# Fetch failed: serve stale data if we have any
[ -s "$CACHE" ] && cat "$CACHE"
