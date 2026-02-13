#!/bin/sh

class=$(playerctl -p chromium metadata --format '{{lc(status)}}' 2>/dev/null)
icon=""

if [[ $class == "playing" ]]; then
  info=$(playerctl -p chromium metadata --format '{{artist}} - {{title}}' 2>/dev/null)
  if [[ ${#info} > 40 ]]; then
    info=$(echo $info | cut -c1-40)"..."
  fi
  text=$info" "$icon
elif [[ $class == "paused" ]]; then
  text=$icon
elif [[ $class == "stopped" ]]; then
  text=""
fi

echo -e "{\"text\":\""$text"\", \"class\":\""$class"\"}"
