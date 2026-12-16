#!/usr/bin/env python3
"""Exit node picker for the Waybar Tailscale cell. Running it again closes it."""
import subprocess
import sys
import threading

sys.dont_write_bytecode = True  # no __pycache__ in the dotfiles
import tailnet
from popup import GLib, Gtk, Popup, button, label, toggle

CSS = '''
.heading { color: #94a3b8; font-size: 12px; }
.note { color: #94a3b8; font-size: 12px; }
.error { color: #f38ba8; font-size: 12px; }
.panel button { padding: 8px 10px; min-width: 260px; }
.panel button.current { background: #025939; color: #ffffff; }
.panel button.offline { color: #6c7086; }
.panel button.start { color: #a6e3a1; }
.panel switch { background: #374151; border: none; border-radius: 10px; min-height: 20px; }
.panel switch:checked { background: #025939; }
.panel switch slider {
    background: #ffffff; border: none; box-shadow: none; border-radius: 10px;
    min-width: 20px; min-height: 20px;
}
'''
REFRESH_SIGNAL = '-RTMIN+11'  # matches "signal" on custom/tailscale
POLL_SECONDS = 3


class Picker(Popup):
    def __init__(self):
        super().__init__(at_cursor=True)
        self.busy, self.error, self.net = None, '', None
        self.read()
        self.build()
        GLib.timeout_add_seconds(POLL_SECONDS, self.poll)

    def read(self):
        try:
            self.net = tailnet.Tailnet()
        except (subprocess.SubprocessError, OSError, ValueError):
            self.net = None

    def poll(self):
        if not self.busy:
            before = self.net and vars(self.net)
            self.read()
            if before != (self.net and vars(self.net)):
                self.build()
        return True

    def build(self):
        for child in self.body.get_children():
            child.destroy()
        if self.net and self.net.running:
            self.build_nodes(self.net)
        else:
            self.add_text('Tailscale is off', 'heading')
            self.body.pack_start(
                button('Turning on…' if self.busy else 'Turn on',
                       lambda: self.apply('on', 'up', '--timeout=15s'), 'start'),
                False, False, 0)
        if self.error:
            self.add_text(self.error, 'error')
        self.body.show_all()

    def build_nodes(self, net):
        self.add_text('Exit node', 'heading')
        nodes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        nodes.pack_start(self.row(tailnet.DIRECT, 'Direct', 'no exit node', '',
                                  net.exit is None), False, False, 0)
        for node in net.exits:
            nodes.pack_start(
                self.row(tailnet.EXIT, node['name'], '' if node['online'] else 'offline',
                         node['ip'], node['current'], node['online']), False, False, 0)
        self.body.pack_start(nodes, False, False, 0)
        if not net.exits:
            self.add_text('No exit nodes in this tailnet', 'note')

        lan = Gtk.Box(spacing=12, margin_top=4)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        text.pack_start(label('Local network access', xalign=0), False, False, 0)
        text.pack_start(label('Reach your NAS while on an exit node', 'note', xalign=0),
                        False, False, 0)
        switch = Gtk.Switch(active=net.lan_access, valign=Gtk.Align.CENTER, can_focus=False)
        switch.connect('state-set', self.on_lan)
        lan.pack_start(text, True, True, 0)
        lan.pack_start(switch, False, False, 0)
        self.body.pack_start(lan, False, False, 0)

    def row(self, icon, name, note, target, current, online=True):
        if self.busy == target:
            note = 'switching…'
        content = Gtk.Box(spacing=10)
        content.pack_start(label(f'{icon}  {name}', xalign=0), True, True, 0)
        if note:
            content.pack_start(label(note, 'note'), False, False, 0)
        classes = (['current'] if current else []) + ([] if online else ['offline'])
        row = button(content, lambda: self.apply(target, 'set', f'--exit-node={target}'), *classes)
        # An offline exit node would cut off all traffic.
        row.set_sensitive(online and not current and self.busy is None)
        return row

    def on_lan(self, _switch, active):
        self.apply('lan', 'set', f'--exit-node-allow-lan-access={str(active).lower()}')
        return False

    def add_text(self, text, style):
        self.body.pack_start(label(text, style, xalign=0, wrap=True, max_width_chars=40),
                             False, False, 0)

    def apply(self, what, *command):
        if self.busy is not None:
            return
        self.busy, self.error = what, ''

        def work():
            error = ''
            try:
                tailnet.tailscale(*command)
            except subprocess.CalledProcessError as failure:
                error = (failure.stderr or '').strip() or 'Tailscale refused the change'
            except (subprocess.SubprocessError, OSError):
                error = 'Tailscale did not respond'
            GLib.idle_add(self.applied, error)

        threading.Thread(target=work, daemon=True).start()
        # Rebuild after this click has finished with its button.
        GLib.idle_add(self.build)

    def applied(self, error):
        self.busy, self.error = None, error
        self.read()
        self.build()
        subprocess.run(['pkill', REFRESH_SIGNAL, '-x', 'waybar'], check=False)
        return False


if __name__ == '__main__':
    toggle('exit-node', Picker, CSS)
