#!/bin/bash

# Fetch Codex (ChatGPT) usage JSON — the same endpoint the Codex CLI uses for
# its rate-limit display — cached on disk. Shared by the waybar and tmux
# widgets so the endpoint is hit at most once per TTL.

CACHE="${XDG_RUNTIME_DIR:-/tmp}/codex-usage.json"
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

# Back off between fetch attempts (success or failure) so an outage doesn't
# get hammered on every widget tick. Serve stale data meanwhile.
if [ -f "$STAMP" ] && [ "$(file_age "$STAMP")" -lt "$TTL" ] 2>/dev/null; then
    [ -s "$CACHE" ] && cat "$CACHE"
    exit 0
fi
touch "$STAMP" 2>/dev/null

auth="$HOME/.codex/auth.json"
token=$(jq -r '.tokens.access_token // empty' "$auth" 2>/dev/null)
account=$(jq -r '.tokens.account_id // empty' "$auth" 2>/dev/null)
if [ -n "$token" ]; then
    fresh=$(curl -sf --max-time 10 "https://chatgpt.com/backend-api/wham/usage" \
        -H "Authorization: Bearer $token" \
        -H "chatgpt-account-id: $account" \
        -H "originator: codex_cli_rs" 2>/dev/null)
    if [ -n "$fresh" ] && echo "$fresh" | jq -e '.rate_limit' >/dev/null 2>&1; then
        printf '%s' "$fresh" > "$CACHE"
        printf '%s' "$fresh"
        exit 0
    fi
fi

# Fetch failed: serve stale data if we have any
[ -s "$CACHE" ] && cat "$CACHE"
