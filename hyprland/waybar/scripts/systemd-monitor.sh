#!/bin/bash

# Systemd Failed Services Monitor for Waybar
# Shows count and list of failed systemd units

failed=$(systemctl --failed --no-legend --no-pager 2>/dev/null | awk '{print $2}')
count=$(echo "$failed" | grep -c '\.service$' 2>/dev/null)

if [ "$count" -gt 0 ] 2>/dev/null; then
    # Build tooltip with failed unit names
    tooltip="Failed services ($count):\\n"
    tooltip+=$(echo "$failed" | grep '\.service$' | sed 's/^/  ● /' | sed ':a;N;$!ba;s/\n/\\n/g')

    printf '{"text":"󰀦 %d","tooltip":"%s","class":"failed"}\n' "$count" "$tooltip"
else
    echo '{"text":"","tooltip":"All services healthy","class":"ok"}'
fi
