#!/bin/bash

# Sparkline CPU/Memory for Waybar
# Uses Unicode blocks to show trend graphs

HISTFILE_CPU="/tmp/waybar-spark-cpu"
HISTFILE_MEM="/tmp/waybar-spark-mem"
HISTORY_LEN=10

BLOCKS=(▁ ▂ ▃ ▄ ▅ ▆ ▇ █)

to_block() {
    local val=$1
    local idx=$(( val * 7 / 100 ))
    [ "$idx" -gt 7 ] && idx=7
    echo -n "${BLOCKS[$idx]}"
}

# Read CPU as delta between two samples
read -r _ u1 n1 s1 i1 _ < /proc/stat
sleep 0.2
read -r _ u2 n2 s2 i2 _ < /proc/stat
cpu=$(( ((u2+n2+s2) - (u1+n1+s1)) * 100 / ((u2+n2+s2+i2) - (u1+n1+s1+i1)) ))
mem=$(free | awk '/Mem:/ {printf "%.0f", $3/$2*100}')

# Append to history
echo "$cpu" >> "$HISTFILE_CPU"
echo "$mem" >> "$HISTFILE_MEM"

# Trim history
tail -n "$HISTORY_LEN" "$HISTFILE_CPU" > "${HISTFILE_CPU}.tmp" && mv "${HISTFILE_CPU}.tmp" "$HISTFILE_CPU"
tail -n "$HISTORY_LEN" "$HISTFILE_MEM" > "${HISTFILE_MEM}.tmp" && mv "${HISTFILE_MEM}.tmp" "$HISTFILE_MEM"

# Build sparklines
cpu_spark=""
while read -r val; do
    cpu_spark+=$(to_block "$val")
done < "$HISTFILE_CPU"

mem_spark=""
while read -r val; do
    mem_spark+=$(to_block "$val")
done < "$HISTFILE_MEM"

# Pad if not enough history
while [ ${#cpu_spark} -lt $HISTORY_LEN ]; do cpu_spark="▁${cpu_spark}"; done
while [ ${#mem_spark} -lt $HISTORY_LEN ]; do mem_spark="▁${mem_spark}"; done

printf '{"text":" %s %s%%  %s %s%%","tooltip":"CPU: %s%%\\nMEM: %s%%","class":"sparkline"}\n' \
    "$cpu_spark" "$cpu" "$mem_spark" "$mem" "$cpu" "$mem"
