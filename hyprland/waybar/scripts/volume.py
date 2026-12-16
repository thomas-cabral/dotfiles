#!/usr/bin/env python3
"""Volume cell for Waybar. With an argument, change it: up, down, mute, next."""
import json
import signal
import subprocess
import sys
import time
from html import escape

sys.dont_write_bytecode = True  # no __pycache__ in the dotfiles
import audio

ACCENT, RED = '#fab387', '#f38ba8'


def render(state):
    sink = state.sink
    if sink is None:
        return {'text': ''}
    icon, name = audio.describe(sink)
    level = audio.percent(sink)
    muted = sink['mute']
    value = 'Muted' if muted else f'{level}%'
    if muted:
        icon = audio.MUTED
    tooltip = [f"<b>{escape(name)}</b>  {level}%{' (muted)' if muted else ''}"]
    others = [other for other in state.sinks if other is not sink]
    for other in others:
        tooltip.append(f"<span alpha='60%'>{escape(audio.describe(other)[1])}  "
                       f"{audio.percent(other)}%</span>")
    tooltip += ['', 'Click: mixer · Right-click: mute']
    if others:
        tooltip.append('Middle-click: next output')
    return {
        'text': f"<span font_features='tnum=1'><span size='10500'>"
                f"<span color='{RED if muted else ACCENT}'>{icon}</span>  {value}</span>\n"
                f"<span size='8500' alpha='60%' weight='normal'>{escape(name)}</span></span>",
        'tooltip': '\n'.join(tooltip),
        'class': ['muted' if muted else 'on', f'p{min(100, level) // 2 * 2}'],
    }


def watch():
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # exit quietly with Waybar
    last = None
    while True:  # pactl subscribe ends when the sound server restarts
        events = audio.subscribe()
        while True:
            try:
                line = json.dumps(render(audio.Audio()))
            except (subprocess.SubprocessError, ValueError):
                line = last
            if line and line != last:
                print(line, flush=True)
                last = line
            event = events.stdout.readline()
            while event and not audio.EVENTS.search(event):
                event = events.stdout.readline()
            if not event:
                break
        events.wait()
        time.sleep(2)


def main():
    if len(sys.argv) == 1:
        return watch()
    state, action = audio.Audio(), sys.argv[1]
    if action == 'next':
        audio.next_output(state)
    elif state.sink and action == 'mute':
        audio.pactl('set-sink-mute', state.sink['name'], 'toggle')
    elif state.sink and action in ('up', 'down'):
        audio.change(state.sink, audio.STEP if action == 'up' else -audio.STEP)


if __name__ == '__main__':
    main()
