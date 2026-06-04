#!/bin/bash

# Kernel Mismatch Detector for Waybar
# Warns when the running kernel doesn't match the installed one

running=$(uname -r)

# Get installed version from pacman
pkg=$(pacman -Q linux-cachyos 2>/dev/null || pacman -Q linux 2>/dev/null)
installed=$(echo "$pkg" | awk '{print $2}')

if [ -z "$installed" ]; then
    echo '{"text":"","tooltip":"","class":"ok"}'
    exit 0
fi

# Normalize both to just version digits for comparison
# running: 6.19.9-1-cachyos -> 6.19.9-1
# installed: 6.19.9-1 -> 6.19.9-1
running_base=$(echo "$running" | sed 's/-cachyos$//' | sed 's/-arch[0-9]*$//')

if [ "$running_base" = "$installed" ]; then
    echo '{"text":"","tooltip":"","class":"ok"}'
else
    printf '{"text":"󰊠 reboot","tooltip":"Running: %s\\nInstalled: %s\\nKernel mismatch — reboot recommended","class":"mismatch"}\n' \
        "$running" "$installed"
fi
