#!/bin/bash

# Claude usage limits for the tmux status bar.
# Reads from the shared cached fetcher; renders catppuccin module text.
#
# Renders: <5h session %> <time left> │ <weekly overall %> · <M> <scoped %>
# where M is the first letter of the scoped model's display name (Fable -> F).

here=$(dirname "$0")
usage_json=$("$here/claude-usage-fetch.sh" 2>/dev/null)
agy_rows=$("$here/agy-usage-fetch.sh" 2>/dev/null | jq -r -f "$here/agy-usage.jq" 2>/dev/null)
[ -z "$usage_json" ] && [ -z "$agy_rows" ] && exit 0

DIM="#9399b2"

# Catppuccin mocha green/yellow/red, same thresholds as the waybar widget
color_for() {
    if [ "$1" -ge 80 ]; then
        echo "#f38ba8"
    elif [ "$1" -ge 60 ]; then
        echo "#f9e2af"
    else
        echo "#a6e3a1"
    fi
}

# Time remaining until a reset timestamp: 2h13m / 47m
fmt_remaining() {
    [ -z "$1" ] && return
    local secs=$(( $(date -d "$1" +%s 2>/dev/null || echo 0) - $(date +%s) ))
    [ "$secs" -le 0 ] && return
    local h=$(( secs / 3600 )) m=$(( (secs % 3600) / 60 ))
    if [ "$h" -gt 0 ]; then echo "${h}h${m}m"; else echo "${m}m"; fi
}

pct="" reset_at="" weekly="" scoped=""
if [ -n "$usage_json" ]; then
    # The API moved per-model weekly limits out of seven_day_{opus,sonnet} (now
    # always null) and into a limits[] array of {kind, percent, resets_at, scope}.
    # Read that when present, fall back to the legacy top-level fields otherwise.
    if echo "$usage_json" | jq -e '.limits | arrays | length > 0' >/dev/null 2>&1; then
        session=$(echo "$usage_json" | jq -r '
            [.limits[] | select(.kind == "session")][0] // {} |
            "\(.percent // "")\t\(.resets_at // "")"' 2>/dev/null)
        weekly=$(echo "$usage_json" | jq -r '
            [.limits[] | select(.kind == "weekly_all")][0].percent // empty' 2>/dev/null)
        scoped=$(echo "$usage_json" | jq -r '
            .limits[] | select(.kind == "weekly_scoped") |
            ((.scope.model.display_name // .scope.surface.display_name // "?")[0:1]) as $l |
            "\($l)\t\(.percent)"' 2>/dev/null)
    else
        session=$(echo "$usage_json" | jq -r '
            .five_hour // {} | "\(.utilization // "")\t\(.resets_at // "")"' 2>/dev/null)
        weekly=$(echo "$usage_json" | jq -r '.seven_day.utilization // empty' 2>/dev/null)
        scoped=$(echo "$usage_json" | jq -r '
            {O: .seven_day_opus, S: .seven_day_sonnet} | to_entries[] |
            select(.value != null) | "\(.key)\t\(.value.utilization)"' 2>/dev/null)
    fi

    pct=$(echo "$session" | cut -f1)
    reset_at=$(echo "$session" | cut -f2)
fi

has_claude=0
if [ -n "$pct" ] && [ "$pct" != "null" ]; then
    has_claude=1
elif [ -z "$agy_rows" ]; then
    exit 0
fi

# Separator: │ before the first secondary figure (when Claude session is shown),
# · between the rest.
first=1
sep() {
    if [ "$first" = 1 ]; then
        [ "$has_claude" = 1 ] && printf ' #[fg=%s]│ ' "$DIM"
        first=0
    else
        printf ' #[fg=%s]· ' "$DIM"
    fi
}

# $1 = label (may be empty), $2 = percentage
render_pct() {
    local i
    i=$(printf '%.0f' "$2")
    [ -n "$1" ] && printf '#[fg=%s]%s ' "$DIM" "$1"
    printf '#[fg=%s]%s%%' "$(color_for "$i")" "$i"
}

if [ "$has_claude" = 1 ]; then
    # Only set fg — bg comes from the surrounding catppuccin module section.
    pct_int=$(printf '%.0f' "$pct")
    printf '#[fg=%s]%s%%' "$(color_for "$pct_int")" "$pct_int"

    remaining=$(fmt_remaining "$reset_at")
    [ -n "$remaining" ] && printf ' #[fg=%s]%s' "$DIM" "$remaining"

    if [ -n "$weekly" ] && [ "$weekly" != "null" ]; then
        sep
        render_pct "" "$weekly"
    fi

    while IFS=$'\t' read -r label val; do
        if [ -n "$val" ] && [ "$val" != "null" ]; then
            sep
            render_pct "$label" "$val"
        fi
    done <<< "$scoped"
fi

# Gemini / Antigravity limits, tagged G for Gemini buckets and A for other
# Antigravity buckets.
if [ -n "$agy_rows" ]; then
    while IFS=$'\t' read -r agy_tag _label agy_pct _reset _win; do
        if [ -n "$agy_pct" ] && [ "$agy_pct" != "null" ]; then
            sep
            render_pct "$agy_tag" "$agy_pct"
        fi
    done <<< "$agy_rows"
fi
