#!/bin/bash

# Tailscale exit node selector via wofi

status=$(tailscale status --json 2>/dev/null)

if [ -z "$status" ]; then
    notify-send "Tailscale" "Not running"
    exit 1
fi

# Build menu with hostname|ip pairs, mark current exit node
current_exit=$(echo "$status" | jq -r '[.Peer[] | select(.ExitNode == true)] | .[0].HostName // ""')

# Build associative map of display name -> IP
declare -A node_ips

options="Direct (no exit node)"
while IFS=$'\t' read -r name ip; do
    node_ips["$name"]="$ip"
    if [ "$name" = "$current_exit" ]; then
        options+="\n✓ $name"
    else
        options+="\n  $name"
    fi
done < <(echo "$status" | jq -r '
    [.Peer[] | select(.ExitNodeOption == true)] |
    sort_by(.HostName)[] |
    "\(.HostName)\t\(.TailscaleIPs[0] | split("/")[0])"
')

choice=$(echo -e "$options" | wofi --dmenu --prompt "Exit Node" --width 400 --height 300 2>/dev/null)

[ -z "$choice" ] && exit 0

if [[ "$choice" == *"Direct"* ]]; then
    tailscale set --exit-node=
    notify-send "Tailscale" "Exit node disabled"
else
    name=$(echo "$choice" | sed 's/^[[:space:]✓]*//')
    ip="${node_ips[$name]}"
    tailscale set --exit-node="$ip"
    notify-send "Tailscale" "Exit node: $name ($ip)"
fi
