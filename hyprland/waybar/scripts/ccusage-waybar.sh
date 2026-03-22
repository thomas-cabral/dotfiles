#!/bin/bash

# CC Usage Monitor for Waybar
# Displays daily and monthly usage with per-model breakdown

TIMEOUT=30

# Shorten model names for display
shorten_model() {
    local name="$1"
    case "$name" in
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

# Fetch data in parallel
daily_file=$(mktemp)
monthly_file=$(mktemp)
trap 'rm -f "$daily_file" "$monthly_file"' EXIT

today=$(date +%Y%m%d)
timeout $TIMEOUT bunx ccusage daily --since "$today" --until "$today" --json 2>/dev/null > "$daily_file" &
pid_daily=$!
timeout $TIMEOUT bunx ccusage monthly --json 2>/dev/null > "$monthly_file" &
pid_monthly=$!

wait $pid_daily $pid_monthly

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
    cur_label=$(echo "$monthly_json" | jq -r '.monthly[-1].month // ""' 2>/dev/null)
    cur_breakdowns=$(echo "$monthly_json" | jq '.monthly[-1].modelBreakdowns // []' 2>/dev/null)

    if [ "$month_count" -ge 2 ] 2>/dev/null; then
        prev_cost=$(echo "$monthly_json" | jq -r '.monthly[-2].totalCost // 0' 2>/dev/null)
        prev_label=$(echo "$monthly_json" | jq -r '.monthly[-2].month // ""' 2>/dev/null)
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

# Format month labels (2026-03 -> Mar 2026)
fmt_month() {
    local m="$1"
    [ -z "$m" ] && return
    date -d "${m}-01" "+%b %Y" 2>/dev/null || echo "$m"
}

cur_month_label=$(fmt_month "$cur_label")
prev_month_label=$(fmt_month "$prev_label")

# Color class based on daily spend
if (( $(echo "$daily_cost > 50" | bc -l 2>/dev/null || echo 0) )); then
    css_class="ccusage-high"
elif (( $(echo "$daily_cost > 20" | bc -l 2>/dev/null || echo 0) )); then
    css_class="ccusage-med"
else
    css_class="ccusage-low"
fi

# Build tooltip using actual newlines throughout
{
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

# Bar text: today / month
bar_text="\$$(fmt_cost "$daily_cost") / \$$(fmt_cost "$cur_cost")"

printf '{"text":"%s","tooltip":"%s","class":"%s","alt":"ccusage"}\n' \
    "$bar_text" "$tooltip_escaped" "$css_class"
