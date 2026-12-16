#!/usr/bin/env python3
"""Mixer pop-up for the Waybar volume cell. Running it again closes it."""
import os
import subprocess
import sys
import time

sys.dont_write_bytecode = True  # no __pycache__ in the dotfiles
import audio
from popup import GLib, Gtk, Popup, button, label, toggle

from gi.repository import Pango

CSS = '''
.heading { color: #94a3b8; font-size: 12px; }
.panel button { padding: 8px 10px; }
.panel button.icon { padding: 4px 8px; font-size: 17px; }
.panel button.muted { color: #f38ba8; }
.panel button.output.current { background: #025939; color: #ffffff; }
.panel button.more { color: #a6e3a1; }
.panel scale trough { background: #374151; border: none; min-height: 6px; border-radius: 3px; }
.panel scale highlight { background: #fab387; border: none; min-height: 6px; border-radius: 3px; }
.panel scale.app highlight { background: #89b4fa; }
.panel scale.mic highlight { background: #a6e3a1; }
.panel scale slider {
    background: #ffffff; border: none; box-shadow: none;
    min-width: 14px; min-height: 14px; margin: -5px; border-radius: 7px;
}
'''
SEND_MS = 40        # at most one volume change per this long while dragging
SETTLE = 0.4        # seconds to ignore reported levels after the user moves one


class Level(Gtk.Box):
    """Mute button, slider and percentage for one output, app or microphone."""

    def __init__(self, kind, target, icons, style):
        super().__init__(spacing=8)
        self.kind, self.target, self.icons = kind, target, icons
        self.touched, self.pending, self.updating = 0, 0, False
        self.mute = button('', self.toggle_mute, 'icon')
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.scale.set_increments(1, audio.STEP)
        self.scale.set_draw_value(False)
        self.scale.set_can_focus(False)
        self.scale.set_size_request(230, -1)
        self.scale.get_style_context().add_class(style)
        self.scale.connect('value-changed', self.on_change)
        self.value = label('', width_chars=5, xalign=1)
        self.pack_start(self.mute, False, False, 0)
        self.pack_start(self.scale, True, True, 0)
        self.pack_start(self.value, False, False, 0)

    def show_state(self, item):
        muted = item['mute']
        self.mute.get_child().set_text(self.icons[muted])
        style = self.mute.get_style_context()
        (style.add_class if muted else style.remove_class)('muted')
        if time.monotonic() - self.touched > SETTLE and not self.pending:
            self.updating = True
            self.scale.set_value(audio.percent(item))
            self.updating = False
            self.value.set_text(f'{audio.percent(item)}%')

    def toggle_mute(self):
        run(f'set-{self.kind}-mute', self.target, 'toggle')

    def on_change(self, scale):
        if self.updating:
            return
        self.touched = time.monotonic()
        self.value.set_text(f'{scale.get_value():.0f}%')
        if not self.pending:
            self.pending = GLib.timeout_add(SEND_MS, self.send)

    def send(self):
        self.pending = 0
        self.touched = time.monotonic()
        run(f'set-{self.kind}-volume', self.target, f'{self.scale.get_value():.0f}%')
        GLib.timeout_add(int(SETTLE * 1000) + 50, self.get_toplevel().refresh)
        return False


def run(*args):
    try:
        audio.pactl(*args)
    except subprocess.SubprocessError:
        pass  # the app or device went away; the next refresh drops it


def app_name(app):
    props = app['properties']
    name = props.get('application.name') or props.get('node.name') or 'Unknown app'
    title = props.get('media.name') or ''
    return name if title.lower() in ('', 'playback', 'audiostream', name.lower()) else f'{name} · {title}'


class Mixer(Popup):
    def __init__(self):
        super().__init__(at_cursor=True)
        self.shape, self.levels, self.queued = None, {}, False
        self.events = audio.subscribe()
        GLib.io_add_watch(self.events.stdout.fileno(), GLib.PRIORITY_DEFAULT,
                          GLib.IOCondition.IN | GLib.IOCondition.HUP, self.on_event)
        self.refresh()

    def on_event(self, fd, condition):
        data = os.read(fd, 65536).decode(errors='replace')
        if not data:
            return False
        if not self.queued and any(audio.EVENTS.search(line) for line in data.splitlines()):
            self.queued = True
            GLib.timeout_add(50, self.refresh)
        return True

    def refresh(self):
        self.queued = False
        try:
            state, mic = audio.Audio(), audio.Audio.microphone()
        except (subprocess.SubprocessError, ValueError):
            return False
        shape = (state.sink and state.sink['name'], [sink['name'] for sink in state.sinks],
                 [(app['index'], app_name(app)) for app in state.apps], mic and mic['name'])
        if shape != self.shape:
            # Rebuilding would drop a slider mid-drag, so wait until it is let go.
            if any(time.monotonic() - level.touched < SETTLE for level in self.levels.values()):
                GLib.timeout_add(int(SETTLE * 1000), self.refresh)
            else:
                self.shape = shape
                self.build(state, mic)
        items = {'output': state.sink, 'mic': mic, **{app['index']: app for app in state.apps}}
        for key, level in self.levels.items():
            if items.get(key):
                level.show_state(items[key])
        return False

    def heading(self, text, box=None):
        (box or self.body).pack_start(
            label(text, 'heading', xalign=0, ellipsize=Pango.EllipsizeMode.END,
                  max_width_chars=44), False, False, 0)

    def build(self, state, mic):
        for child in self.body.get_children():
            child.destroy()
        self.levels = {}
        if state.sink:
            self.heading('Volume')
            self.levels['output'] = Level('sink', state.sink['name'],
                                          (audio.VOLUME, audio.MUTED), 'main')
            self.body.pack_start(self.levels['output'], False, False, 0)
        self.heading('Output')
        outputs = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for sink in state.sinks:
            icon, name = audio.describe(sink)
            current = ['current'] if sink is state.sink else []
            outputs.pack_start(
                button(label(f'{icon}   {name}', xalign=0),
                       lambda target=sink['name']: self.switch(target), 'output', *current),
                False, False, 0)
        self.body.pack_start(outputs, False, False, 0)
        if state.apps:
            self.heading('Apps')
            apps = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            for app in state.apps:
                self.heading(app_name(app), apps)
                level = Level('sink-input', app['index'], (audio.VOLUME, audio.MUTED), 'app')
                self.levels[app['index']] = level
                apps.pack_start(level, False, False, 0)
            scroller = Gtk.ScrolledWindow(
                hscrollbar_policy=Gtk.PolicyType.NEVER, max_content_height=320,
                propagate_natural_height=True)
            scroller.add(apps)
            self.body.pack_start(scroller, False, False, 0)
        if mic:
            self.heading('Microphone')
            self.levels['mic'] = Level('source', mic['name'], (audio.MIC, audio.MIC_MUTED), 'mic')
            self.body.pack_start(self.levels['mic'], False, False, 0)
        self.body.pack_start(button('All sound settings', self.open_settings, 'more'),
                             False, False, 0)
        self.body.show_all()

    def switch(self, name):
        try:
            audio.use_output(name)
        except subprocess.SubprocessError:
            pass
        self.refresh()

    @staticmethod
    def open_settings():
        subprocess.Popen(['pavucontrol'], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        Gtk.main_quit()


if __name__ == '__main__':
    mixers = []
    toggle('mixer', lambda: mixers.append(Mixer()) or mixers[0], CSS)
    for mixer in mixers:
        mixer.events.terminate()
