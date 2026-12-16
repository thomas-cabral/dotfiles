#!/bin/bash

# CC Usage Monitor for Waybar
# Displays daily and monthly usage with per-model breakdown

TIMEOUT=30

cell_dir="${XDG_RUNTIME_DIR:-/tmp}/waybar-usage"
if [ "$1" = cell ]; then
    cat "$cell_dir/$2" 2>/dev/null # printing nothing hides the module
    exit 0
fi

# Shorten model names for display
shorten_model() {
    local name="$1"
    case "$name" in
        claude-opus-4-8*)       echo "Opus 4.8" ;;
        claude-opus-4-7*)       echo "Opus 4.7" ;;
        claude-opus-4-6*)       echo "Opus 4.6" ;;
        claude-opus-4-5*)       echo "Opus 4.5" ;;
        claude-sonnet-4-6*)     echo "Sonnet 4.6" ;;
        claude-sonnet-4-5*)     echo "Sonnet 4.5" ;;
        claude-haiku-4-5*)      echo "Haiku 4.5" ;;
        *)                      echo "$name" ;;
    esac
}

# Format a dollar amount with commas
fmt_cost() {
    printf "%'.2f" "$1"
}

# Numeric comparison helper (bc is not installed everywhere)
num_ge() {
    awk -v a="$1" -v b="$2" 'BEGIN { exit !(a >= b) }'
}

# Build a breakdown section from JSON model array
# Args: $1=json array of modelBreakdowns
build_breakdown() {
    local json="$1"
    local count
    count=$(echo "$json" | jq 'length' 2>/dev/null)
    [ -z "$count" ] || [ "$count" = "0" ] && return

    # Sort by cost descending, skip $0 models
    echo "$json" | jq -r '
        sort_by(-.cost)[] | select(.cost > 0) |
        "\(.modelName)\t\(.cost)"
    ' 2>/dev/null | while IFS=$'\t' read -r model cost; do
        short=$(shorten_model "$model")
        formatted=$(fmt_cost "$cost")
        printf '  %-14s $%s\n' "$short" "$formatted"
    done
}

# Fetch subscription limits via the shared cached fetcher (also used by the
# tmux widget) — the endpoint 429s if each widget polls it independently.
fetch_limits() {
    "$HOME/.config/tmux/scripts/claude-usage-fetch.sh" 2>/dev/null
}

# Gemini / Antigravity limits, normalized to: tag \t label \t percent \t reset_epoch \t sort_key
fetch_agy() {
    "$HOME/.config/tmux/scripts/agy-usage-fetch.sh" 2>/dev/null \
        | jq -r -f "$HOME/.config/tmux/scripts/agy-usage.jq" 2>/dev/null
}

# Fetch data in parallel
daily_file=$(mktemp)
monthly_file=$(mktemp)
usage_file=$(mktemp)
agy_file=$(mktemp)
trap 'rm -f "$daily_file" "$monthly_file" "$usage_file" "$agy_file" "${daily_file}.tooltip"' EXIT

today=$(date +%Y%m%d)
timeout $TIMEOUT bunx ccusage daily --since "$today" --until "$today" --json 2>/dev/null > "$daily_file" &
pid_daily=$!
timeout $TIMEOUT bunx ccusage monthly --json 2>/dev/null > "$monthly_file" &
pid_monthly=$!
fetch_limits > "$usage_file" &
pid_usage=$!
fetch_agy > "$agy_file" &
pid_agy=$!

wait $pid_daily $pid_monthly $pid_usage $pid_agy
agy_rows=$(cat "$agy_file")

# Parse daily
daily_json=$(cat "$daily_file")
if [ -n "$daily_json" ]; then
    daily_cost=$(echo "$daily_json" | jq -r '.daily[0].totalCost // 0' 2>/dev/null)
    daily_breakdowns=$(echo "$daily_json" | jq '.daily[0].modelBreakdowns // []' 2>/dev/null)
else
    daily_cost="0"
    daily_breakdowns="[]"
fi

# Parse monthly (current month = last entry, previous month = second to last)
monthly_json=$(cat "$monthly_file")
if [ -n "$monthly_json" ]; then
    month_count=$(echo "$monthly_json" | jq '.monthly | length' 2>/dev/null)

    cur_cost=$(echo "$monthly_json" | jq -r '.monthly[-1].totalCost // 0' 2>/dev/null)
    cur_label=$(echo "$monthly_json" | jq -r '.monthly[-1] | .period // .month // ""' 2>/dev/null)
    cur_breakdowns=$(echo "$monthly_json" | jq '.monthly[-1].modelBreakdowns // []' 2>/dev/null)

    if [ "$month_count" -ge 2 ] 2>/dev/null; then
        prev_cost=$(echo "$monthly_json" | jq -r '.monthly[-2].totalCost // 0' 2>/dev/null)
        prev_label=$(echo "$monthly_json" | jq -r '.monthly[-2] | .period // .month // ""' 2>/dev/null)
        prev_breakdowns=$(echo "$monthly_json" | jq '.monthly[-2].modelBreakdowns // []' 2>/dev/null)
    else
        prev_cost="0"
        prev_label=""
        prev_breakdowns="[]"
    fi
else
    cur_cost="0"
    cur_label=""
    cur_breakdowns="[]"
    prev_cost="0"
    prev_label=""
    prev_breakdowns="[]"
fi

# Parse subscription limits (empty vars = endpoint unavailable, fail soft)
five_pct="" five_reset="" weekly_pct="" weekly_reset=""
scoped_limits="" extra_used="" extra_limit="" extra_pct=""
usage_json=$(cat "$usage_file")
if [ -n "$usage_json" ] && echo "$usage_json" | jq -e '.five_hour' >/dev/null 2>&1; then
    five_pct=$(echo "$usage_json" | jq -r '.five_hour.utilization // empty')
    five_reset=$(echo "$usage_json" | jq -r '.five_hour.resets_at // empty')
    weekly_pct=$(echo "$usage_json" | jq -r '.seven_day.utilization // empty')
    weekly_reset=$(echo "$usage_json" | jq -r '.seven_day.resets_at // empty')
    # Per-model weekly limits moved out of seven_day_{opus,sonnet} (now always
    # null) and into limits[] entries of kind "weekly_scoped", one per model.
    # Read those when present, fall back to the legacy fields otherwise.
    if echo "$usage_json" | jq -e '.limits | arrays | length > 0' >/dev/null 2>&1; then
        scoped_limits=$(echo "$usage_json" | jq -r '
            .limits[] | select(.kind == "weekly_scoped") |
            "\(.scope.model.display_name // .scope.surface.display_name // "Scoped")\t\(.percent)"')
    else
        scoped_limits=$(echo "$usage_json" | jq -r '
            {Sonnet: .seven_day_sonnet, Opus: .seven_day_opus} | to_entries[] |
            select(.value != null) | "\(.key)\t\(.value.utilization)"')
    fi
    extra_used=$(echo "$usage_json" | jq -r '.extra_usage | select(.is_enabled == true) | .used_credits // empty')
    extra_limit=$(echo "$usage_json" | jq -r '.extra_usage | select(.is_enabled == true) | .monthly_limit // empty')
    extra_pct=$(echo "$usage_json" | jq -r '.extra_usage | select(.is_enabled == true) | .utilization // empty')
fi

# Format reset timestamps: 5h window -> local HH:MM, weekly -> local day + HH:MM
fmt_reset_time() {
    [ -z "$1" ] && return
    date -d "$1" "+%H:%M" 2>/dev/null
}
fmt_reset_day() {
    [ -z "$1" ] && return
    date -d "$1" "+%a %H:%M" 2>/dev/null
}

# Time remaining until a reset timestamp: 3d21h / 2h13m / 47m
fmt_remaining() {
    [ -z "$1" ] && return
    local secs=$(( $(date -d "$1" +%s 2>/dev/null || echo 0) - $(date +%s) ))
    [ "$secs" -le 0 ] && return
    local d=$(( secs / 86400 )) h=$(( (secs % 86400) / 3600 )) m=$(( (secs % 3600) / 60 ))
    if [ "$d" -gt 0 ]; then
        echo "${d}d${h}h"
    elif [ "$h" -gt 0 ]; then
        echo "${h}h${m}m"
    else
        echo "${m}m"
    fi
}

# Format month labels (2026-03 -> Mar 2026)
fmt_month() {
    local m="$1"
    [ -z "$m" ] && return
    date -d "${m}-01" "+%b %Y" 2>/dev/null || echo "$m"
}

cur_month_label=$(fmt_month "$cur_label")
prev_month_label=$(fmt_month "$prev_label")

# Color class based on 5h session limit utilization
if [ -n "$five_pct" ] && num_ge "$five_pct" 80; then
    css_class="ccusage-high"
elif [ -n "$five_pct" ] && num_ge "$five_pct" 60; then
    css_class="ccusage-med"
else
    css_class="ccusage-low"
fi

# Build tooltip using actual newlines throughout
{
    if [ -n "$five_pct" ] || [ -n "$agy_rows" ]; then
        echo "━━━ Limits ━━━"
        if [ -n "$five_pct" ]; then
            five_when="$(fmt_reset_time "$five_reset")"
            five_left="$(fmt_remaining "$five_reset")"
            [ -n "$five_left" ] && five_when="$five_when · ${five_left} left"
            weekly_when="$(fmt_reset_day "$weekly_reset")"
            weekly_left="$(fmt_remaining "$weekly_reset")"
            [ -n "$weekly_left" ] && weekly_when="$weekly_when · ${weekly_left} left"
            printf '  %-14s %3.0f%%  (resets %s)\n' "5h session" "$five_pct" "$five_when"
            [ -n "$weekly_pct" ] && printf '  %-14s %3.0f%%  (resets %s)\n' "Weekly" "$weekly_pct" "$weekly_when"
            if [ -n "$scoped_limits" ]; then
                while IFS=$'\t' read -r scoped_label scoped_val; do
                    [ -n "$scoped_val" ] && [ "$scoped_val" != "null" ] &&
                        printf '  %-14s %3.0f%%\n' "Weekly $scoped_label" "$scoped_val"
                done <<< "$scoped_limits"
            fi
        fi
        if [ -n "$agy_rows" ]; then
            now_epoch=$(date +%s)
            while IFS=$'\t' read -r _agy_tag agy_label agy_pct agy_reset _win; do
                [ -z "$agy_pct" ] || [ "$agy_pct" = "null" ] && continue
                if [ -n "$agy_reset" ] && [ "$agy_reset" -gt 0 ] 2>/dev/null; then
                    if [ $(( agy_reset - now_epoch )) -le 86400 ]; then
                        agy_when="$(date -d "@$agy_reset" "+%H:%M" 2>/dev/null)"
                    else
                        agy_when="$(date -d "@$agy_reset" "+%a %H:%M" 2>/dev/null)"
                    fi
                    agy_left="$(fmt_remaining "@$agy_reset")"
                    [ -n "$agy_left" ] && agy_when="$agy_when · ${agy_left} left"
                    printf '  %-14s %3.0f%%  (resets %s)\n' "$agy_label" "$agy_pct" "$agy_when"
                else
                    printf '  %-14s %3.0f%%\n' "$agy_label" "$agy_pct"
                fi
            done <<< "$agy_rows"
        fi
        if [ -n "$extra_used" ] && [ -n "$extra_limit" ]; then
            printf '  %-14s $%s / $%s (%.0f%%)\n' "Extra usage" \
                "$(fmt_cost "$(awk -v v="$extra_used" 'BEGIN { printf "%f", v / 100 }')")" \
                "$(fmt_cost "$(awk -v v="$extra_limit" 'BEGIN { printf "%f", v / 100 }')")" \
                "$extra_pct"
        fi
        echo ""
    fi
    echo "━━━ Today (\$$(fmt_cost "$daily_cost")) ━━━"
    build_breakdown "$daily_breakdowns"
    echo ""
    echo "━━━ $cur_month_label (\$$(fmt_cost "$cur_cost")) ━━━"
    build_breakdown "$cur_breakdowns"
    if [ -n "$prev_label" ] && [ "$prev_cost" != "0" ]; then
        echo ""
        echo "━━━ $prev_month_label (\$$(fmt_cost "$prev_cost")) ━━━"
        build_breakdown "$prev_breakdowns"
    fi
} > "${daily_file}.tooltip"

# Escape for JSON: backslashes, quotes, tabs, then newlines
tooltip_escaped=$(sed 's/\\/\\\\/g; s/"/\\"/g; s/\t/\\t/g' "${daily_file}.tooltip" | sed ':a;N;$!ba;s/\n/\\n/g')

# One bar cell per provider, shown by custom/usage-* via `cell <name>`. This run
# is the only fetch: it saves the other cells, then signals Waybar to read them.
level_color() {
    if num_ge "$1" 80; then echo "#f38ba8"
    elif num_ge "$1" 60; then echo "#f9e2af"
    else echo "#a6e3a1"; fi
}
level_class() {
    if num_ge "$1" 80; then echo "high"
    elif num_ge "$1" 60; then echo "med"
    else echo "low"; fi
}
two_lines() {
    printf "<span size='10500'>%s</span>\\\\n<span size='8500' weight='normal'>%s</span>" "$1" "$2"
}
dim() { printf "<span alpha='60%%'>%s</span>" "$1"; }

# Args: label, percent. Dim until the limit is worth noticing.
fmt_weekly() {
    local text
    text="$1 $(printf '%.0f%%' "$2")"
    if num_ge "$2" 60; then
        printf "<span color='%s'>%s</span>" "$(level_color "$2")" "$text"
    else
        dim "$text"
    fi
}

# Args: file, name, session %, time left, weekly markup
write_cell() {
    local pct sub step
    pct=$(printf '%.0f' "$3")
    step=$(( pct > 100 ? 100 : pct / 2 * 2 ))
    sub="$5"
    [ -n "$4" ] && sub="$(dim "$4")${5:+$(dim ' · ')$5}"
    printf '{"text":"%s","tooltip":"%s","class":["%s","p%s"]}\n' \
        "$(two_lines "$2 <span color='$(level_color "$pct")'>${pct}%</span>" "$sub")" \
        "$tooltip_escaped" "$(level_class "$pct")" "$step" > "$cell_dir/.$1.$$"
    mv -f "$cell_dir/.$1.$$" "$cell_dir/$1"
}

mkdir -p "$cell_dir"
if [ -n "$five_pct" ]; then
    weekly_text=""
    [ -n "$weekly_pct" ] && weekly_text="$(fmt_weekly week "$weekly_pct")"
    if [ -n "$scoped_limits" ]; then
        while IFS=$'\t' read -r scoped_label scoped_val; do
            [ -z "$scoped_val" ] || [ "$scoped_val" = "null" ] && continue
            weekly_text="${weekly_text:+$weekly_text$(dim ' · ')}$(fmt_weekly "${scoped_label:0:1}" "$scoped_val")"
        done <<< "$scoped_limits"
    fi
    write_cell claude Claude "$five_pct" "$(fmt_remaining "$five_reset")" "$weekly_text"
else
    rm -f "$cell_dir/claude"
fi

# Gemini (tag G) and the other Antigravity models (tag A). Each cell shows the
# fullest short window and the fullest weekly one; AGY hides while unused.
agy_cell() {
    local tag="$1" file="$2" name="$3" short="" reset="" weekly=""
    local row_tag pct row_reset win
    while IFS=$'\t' read -r row_tag _ pct row_reset win; do
        [ "$row_tag" = "$tag" ] && [ -n "$pct" ] && [ "$pct" != "null" ] || continue
        if [ "${win:-0}" -ge 604800 ] 2>/dev/null; then
            { [ -z "$weekly" ] || num_ge "$pct" "$weekly"; } && weekly="$pct"
        elif [ -z "$short" ] || num_ge "$pct" "$short"; then
            short="$pct" reset="$row_reset"
        fi
    done <<< "$agy_rows"
    if [ -z "$short$weekly" ] ||
        { [ "$tag" = A ] && ! num_ge "${short:-0}" 0.5 && ! num_ge "${weekly:-0}" 0.5; }; then
        rm -f "$cell_dir/$file"
        return
    fi
    local left="" weekly_text=""
    [ "${reset:-0}" -gt 0 ] 2>/dev/null && left="$(fmt_remaining "@$reset")"
    [ -n "$weekly" ] && weekly_text="$(fmt_weekly week "$weekly")"
    write_cell "$file" "$name" "${short:-0}" "$left" "$weekly_text"
}
agy_cell G gemini Gemini
agy_cell A agy AGY
pkill -RTMIN+10 -x waybar

printf '{"text":"%s","tooltip":"%s","class":"%s"}\n' \
    "$(two_lines "\$$(fmt_cost "$daily_cost")" "$(dim "\$$(printf "%'.0f" "$cur_cost") ${cur_month_label%% *}")")" \
    "$tooltip_escaped" "$css_class"
