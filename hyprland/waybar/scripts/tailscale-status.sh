#!/bin/bash

# Tailscale Status for Waybar
# Shows connection status with device info in tooltip

status=$(tailscale status --json 2>/dev/null)

if [ -z "$status" ]; then
    echo '{"text":"TS off","tooltip":"Tailscale not running","class":"disconnected"}'
    exit 0
fi

backend_state=$(echo "$status" | jq -r '.BackendState // "NoState"')

if [ "$backend_state" != "Running" ]; then
    echo '{"text":"TS off","tooltip":"Tailscale: '"$backend_state"'","class":"disconnected"}'
    exit 0
fi

# Get self info
self_ip=$(echo "$status" | jq -r '.Self.TailscaleIPs[0] // "unknown"')
self_name=$(echo "$status" | jq -r '.Self.HostName // "unknown"')
exit_node=$(echo "$status" | jq -r 'if .ExitNodeStatus.Online then (.ExitNodeStatus.TailscaleIPs[0] // "none" | split("/")[0]) else "none" end' 2>/dev/null)

# Count online peers
online=$(echo "$status" | jq '[.Peer[] | select(.Online == true)] | length' 2>/dev/null)
total=$(echo "$status" | jq '[.Peer[]] | length' 2>/dev/null)

# Build tooltip
tooltip="Tailscale: $backend_state\\n"
tooltip+="Host: $self_name\\n"
tooltip+="IP: $self_ip\\n"
tooltip+="Peers: $online/$total online"

if [ "$exit_node" != "none" ] && [ "$exit_node" != "null" ]; then
    tooltip+="\\nExit node: $exit_node"
    exit_name=$(echo "$status" | jq -r '[.Peer[] | select(.ExitNode == true)] | .[0].HostName // "unknown"' 2>/dev/null)
    printf '{"text":"TS ↗%s","tooltip":"%s","class":"exit-node"}\n' "$exit_name" "$tooltip"
else
    printf '{"text":"TS %s on","tooltip":"%s","class":"connected"}\n' "$online" "$tooltip"
fi
