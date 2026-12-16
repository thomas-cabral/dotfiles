"""Shared base for the Waybar pop-ups (calendar-popup.py, mixer-popup.py)."""
import fcntl
import json
import os
import signal
import subprocess
import time
from pathlib import Path

import gi
gi.require_version('Gdk', '3.0')
gi.require_version('Gtk', '3.0')
gi.require_version('GtkLayerShell', '0.1')
from gi.repository import Gdk, GLib, GLibUnix, Gtk, GtkLayerShell

RUNTIME = Path(os.environ.get('XDG_RUNTIME_DIR', '/tmp'))
BOUNCE = 0.5  # seconds in which a second click does not close what the first opened
CSS = '''
window { background: transparent; }
.panel {
    background: #111827; color: #cdd6f4; border: 1px solid #45475a;
    border-radius: 14px; padding: 14px;
    font-family: "Fira Sans Semibold", sans-serif; font-size: 14px;
}
.panel button {
    background: transparent; border: none; box-shadow: none; text-shadow: none;
    color: #cdd6f4; border-radius: 8px; padding: 0;
}
.panel button:hover { background: #1f2937; }
'''


class Popup(Gtk.Window):
    """A panel under the bar. Esc or a click anywhere else closes it."""

    def __init__(self, at_cursor=False):
        super().__init__()
        # Cover the screen below the bar, so a click anywhere else reaches us.
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, 'waybar-popup')
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.EXCLUSIVE)
        for edge in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM,
                     GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
            GtkLayerShell.set_anchor(self, edge, True)
        self.set_app_paintable(True)
        self.set_visual(self.get_screen().get_rgba_visual())

        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.body.get_style_context().add_class('panel')
        self.panel = Gtk.EventBox(halign=Gtk.Align.CENTER, valign=Gtk.Align.START, margin_top=6)
        self.panel.set_visible_window(False)
        self.panel.add(self.body)
        self.panel.connect('button-press-event', lambda *_: True)
        self.add(self.panel)

        self.cursor, self.screen_width = (at_cursor and self.find_cursor()) or (None, 0)

        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect('button-press-event', lambda *_: Gtk.main_quit())
        self.connect('key-press-event', self.on_key)
        self.connect('destroy', Gtk.main_quit)

    @staticmethod
    def find_cursor():
        """(cursor x within its monitor, that monitor's width), or None."""
        def ask(what):
            return json.loads(subprocess.run(['hyprctl', '-j', what], capture_output=True,
                                             text=True, timeout=2).stdout)
        try:
            x = ask('cursorpos')['x']
            for monitor in ask('monitors'):
                if monitor['focused']:
                    turned = monitor['transform'] % 2
                    pixels = monitor['height' if turned else 'width']
                    return x - monitor['x'], round(pixels / monitor['scale'])
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
            pass
        return None

    def place(self):
        """Centre the panel on the cursor, kept on screen. Call before showing."""
        if self.cursor is None:
            return
        self.panel.show_all()
        width = self.panel.get_preferred_width()[1]
        self.panel.set_halign(Gtk.Align.START)
        self.panel.set_margin_start(
            max(10, min(self.screen_width - width - 10, self.cursor - width // 2)))

    def on_key(self, _widget, event):
        if event.keyval == Gdk.KEY_Escape:
            Gtk.main_quit()
            return True
        return False


def label(text, *classes, **props):
    widget = Gtk.Label(label=text, **props)
    for name in classes:
        widget.get_style_context().add_class(name)
    return widget


def button(content, action, *classes):
    widget = Gtk.Button(can_focus=False)
    widget.add(content if isinstance(content, Gtk.Widget) else Gtk.Label(label=content))
    widget.connect('clicked', lambda _: action())
    for name in classes:
        widget.get_style_context().add_class(name)
    return widget


def close_open(name):
    """Close whichever pop-up is open, returning whether it was this one."""
    was_open = False
    for pidfile in RUNTIME.glob('waybar-popup-*.pid'):
        try:
            pid = int(pidfile.read_text())
            # A stale file's pid may belong to something else by now.
            if b'-popup.py' in Path(f'/proc/{pid}/cmdline').read_bytes():
                os.kill(pid, signal.SIGTERM)
                was_open |= pidfile.name == f'waybar-popup-{name}.pid'
        except (OSError, ValueError):
            pass
    return was_open


def toggle(name, create, css=''):
    """Run the pop-up made by create(), or close it if it is already open."""
    pidfile = RUNTIME / f'waybar-popup-{name}.pid'
    with open(RUNTIME / 'waybar-popup.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # quick clicks must not open two
        try:
            if time.time() - pidfile.stat().st_mtime < BOUNCE:
                return
        except FileNotFoundError:
            pass
        if close_open(name):
            return
        pidfile.write_text(str(os.getpid()))
    provider = Gtk.CssProvider()
    provider.load_from_data((CSS + css).encode())
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, Gtk.main_quit)
    window = create()
    window.place()
    window.show_all()
    Gtk.main()
    try:
        if pidfile.read_text() == str(os.getpid()):  # not a successor's
            pidfile.unlink()
    except FileNotFoundError:
        pass
