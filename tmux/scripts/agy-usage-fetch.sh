#!/bin/bash

# Read cached Antigravity CLI (agy) quota JSON written by agy-usage-capture.sh.
# Shared by the waybar and tmux widgets.

CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/agy-usage.json"
[ -s "$CACHE" ] && cat "$CACHE"
