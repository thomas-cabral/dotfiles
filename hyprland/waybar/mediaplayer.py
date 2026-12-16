#!/usr/bin/env python3
"""Feed Waybar's group/media from whichever MPRIS player is active.

Prints JSON for custom/media on stdout. The cover and buttons are separate
Waybar modules, so their state goes to $XDG_RUNTIME_DIR/waybar-media, where
scripts/media.sh reads it when we send Waybar SIGRTMIN+9.
"""
import argparse
import colorsys
import io
import json
import os
import signal
import subprocess
import threading
import urllib.request
from html import escape
from pathlib import Path
from urllib.parse import unquote, urlparse

import gi
gi.require_version('Playerctl', '2.0')
gi.require_version('Pango', '1.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import GLib, GLibUnix, Pango, PangoCairo, Playerctl
from PIL import Image, ImageDraw

STATE = Path(os.environ.get('XDG_RUNTIME_DIR', '/tmp')) / 'waybar-media'
REFRESH_SIGNAL = signal.SIGRTMIN + 9
MAX_ART_BYTES = 10 * 1024 * 1024
ART_ATTEMPTS = 3

# Long lines scroll inside a fixed window, so the rest of the bar never moves.
# TEXT_WIDTH must stay below the min-width of #custom-media in media.css.
TEXT_WIDTH = 152
TITLE_SIZE, ARTIST_SIZE = 10500, 8500
SCROLL_GAP = '   •   '
SCROLL_MS = 200
SCROLL_REST = 20  # steps to rest at the start of each pass


class Line:
    """One line of text that can be ellipsized or scrolled to TEXT_WIDTH."""
    context = PangoCairo.FontMap.get_default().create_context()

    def __init__(self, text, size, weight):
        self.text = ' '.join(text.split())
        font = Pango.FontDescription('Fira Sans Semibold')
        font.set_weight(weight)
        font.set_size(size * Pango.SCALE // 1000)
        self.layout = Pango.Layout(self.context)
        self.layout.set_font_description(font)
        self.long = not self.fits(self.text)

    def fits(self, text):
        self.layout.set_text(text, -1)
        return self.layout.get_pixel_size()[0] <= TEXT_WIDTH

    def longest(self, text, suffix=''):
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            if self.fits(text[:middle] + suffix):
                low = middle
            else:
                high = middle - 1
        return text[:low].rstrip() + suffix if suffix else text[:low]

    def at(self, step):
        """Text to show at a scroll step; step 0 is the resting position."""
        if not self.long:
            return self.text
        loop = self.text + SCROLL_GAP
        if step % len(loop) == 0 or step > len(loop):
            return self.longest(self.text, '…')
        return self.longest((loop[step:] + loop)[:len(loop)])


def clock(microseconds):
    seconds = max(0, microseconds) // 1_000_000
    hours, rest = divmod(seconds, 3600)
    if hours:
        return f'{hours}:{rest // 60:02d}:{rest % 60:02d}'
    return f'{rest // 60}:{rest % 60:02d}'


def write_state(name, data):
    """Atomically replace a state file (one feeder runs per monitor)."""
    tmp = STATE / f'.{name}.{os.getpid()}'
    tmp.write_bytes(data)
    tmp.replace(STATE / name)


def rounded_png(image):
    """PNG bytes of a 160x160 image with rounded corners."""
    mask = Image.new('L', (640, 640), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 639, 639), 120, fill=255)
    image.putalpha(mask.resize((160, 160)))
    out = io.BytesIO()
    image.save(out, 'PNG')
    return out.getvalue()


def load_cover(url):
    """Return (png bytes, hue class) for an art URL."""
    parsed = urlparse(url)
    if parsed.scheme == 'file':
        raw = Path(unquote(parsed.path)).read_bytes()
    elif parsed.scheme in ('http', 'https'):
        with urllib.request.urlopen(url, timeout=5) as response:
            raw = response.read(MAX_ART_BYTES)
    else:
        raise ValueError(f'unsupported art URL scheme: {parsed.scheme!r}')

    image = Image.open(io.BytesIO(raw)).convert('RGB')
    side = min(image.size)
    left, top = (image.width - side) // 2, (image.height - side) // 2
    image = image.crop((left, top, left + side, top + side)).resize((160, 160))

    # Most vivid pixel picks the accent; near-grey covers get the neutral one.
    pixels = image.resize((24, 24)).tobytes()
    hue, sat, val = max(
        (colorsys.rgb_to_hsv(*(c / 255 for c in pixels[i:i + 3]))
         for i in range(0, len(pixels), 3)),
        key=lambda hsv: hsv[1] * hsv[2])
    accent = f'hue{round(hue * 12) % 12}' if sat * val > 0.15 else 'neutral'

    return rounded_png(image), accent


BLANK_COVER = rounded_png(Image.new('RGB', (160, 160), '#1f2937'))


class Feeder:
    def __init__(self, only):
        self.only = only
        self.manager = Playerctl.PlayerManager()
        self.current = None      # instance name of the player on show
        self.last_line = None
        self.last_state = None
        self.art_url = None
        self.art_attempts = 0
        self.art_loading = False
        self.accent = 'neutral'
        self.lines = None        # (title, artist) as Line objects
        self.track = None
        self.output = {'text': ''}
        self.step = 0
        self.scroll_timer = 0

        self.manager.connect('name-appeared', lambda _m, name: self.add(name))
        self.manager.connect('player-vanished', lambda *_: self.update())
        for name in self.manager.props.player_names:
            self.add(name)

    def add(self, name):
        if name.name == 'playerctld' or self.only not in (None, name.name):
            return
        player = Playerctl.Player.new_from_name(name)
        for event in ('playback-status', 'metadata', 'seeked'):
            player.connect(event, lambda *_: self.update())
        self.manager.manage_player(player)
        self.update()

    def pick(self):
        """Playing beats paused; otherwise stay on the player already shown."""
        best = None
        for player in self.manager.props.players:
            status = player.props.playback_status
            if status == Playerctl.PlaybackStatus.STOPPED or not player.get_title():
                continue
            rank = (status == Playerctl.PlaybackStatus.PLAYING,
                    player.props.player_instance == self.current)
            if best is None or rank > best[0]:
                best = (rank, player)
        return best and best[1]

    def update(self):
        try:
            self.render(self.pick())
        except GLib.Error:
            pass  # player went away mid-read; the next tick settles it
        return True

    def render(self, player):
        if player is None:
            self.current = None
            self.load_art('')
            self.publish(None, '')
            self.track = self.lines = None
            self.scroll(False)
            self.output = {'text': ''}
            self.draw()
            return

        self.current = player.props.player_instance
        title = player.get_title()
        artist = player.get_artist() or player.props.player_name.capitalize()
        album = player.get_album() or ''
        playing = player.props.playback_status == Playerctl.PlaybackStatus.PLAYING
        status = 'playing' if playing else 'paused'
        self.load_art(player.print_metadata_prop('mpris:artUrl') or '')

        try:
            length = int(player.print_metadata_prop('mpris:length') or 0)
            position = player.get_position()
        except (GLib.Error, ValueError):
            length = position = 0

        classes = [status]
        tooltip = [f'<b>{escape(title)}</b>', escape(artist)]
        if album:
            tooltip.append(f'<i>{escape(album)}</i>')
        if length > 0:
            percent = min(100, max(0, position * 100 // length))
            classes += [self.accent, f'p{percent // 2 * 2}']
            tooltip.append(f'{clock(position)} / {clock(length)}')

        if (title, artist) != self.track:
            self.track = (title, artist)
            self.lines = (Line(title, TITLE_SIZE, Pango.Weight.HEAVY),
                          Line(artist, ARTIST_SIZE, Pango.Weight.NORMAL))
            self.step = -SCROLL_REST
        overflowing = any(line.long for line in self.lines)

        self.publish(status, self.current)
        self.output = {'tooltip': '\n'.join(tooltip), 'class': classes}
        self.scroll(playing and overflowing)
        self.draw()

    def scroll(self, active):
        """Run the scroll timer only while a long line is playing."""
        if active and not self.scroll_timer:
            self.scroll_timer = GLib.timeout_add(SCROLL_MS, self.advance)
        elif not active and self.scroll_timer:
            GLib.source_remove(self.scroll_timer)
            self.scroll_timer = 0

    def advance(self):
        self.step += 1
        if self.step > max(len(line.text + SCROLL_GAP) for line in self.lines if line.long):
            self.step = -SCROLL_REST
        self.draw()
        return True

    def draw(self):
        output = dict(self.output)
        if self.lines:
            title, artist = (escape(line.at(max(0, self.step))) for line in self.lines)
            output['text'] = (f"<span size='{TITLE_SIZE}'>{title}</span>\n"
                              f"<span size='{ARTIST_SIZE}' alpha='60%' weight='normal'>"
                              f"{artist}</span>")
        line = json.dumps(output)
        if line != self.last_line:
            self.last_line = line
            print(line, flush=True)

    def publish(self, status, instance):
        if (status, instance) == self.last_state:
            return
        self.last_state = (status, instance)
        write_state('status', (status or '').encode())
        write_state('player', instance.encode())
        self.refresh_waybar()

    @staticmethod
    def refresh_waybar():
        subprocess.run(['pkill', f'-{int(REFRESH_SIGNAL)}', '-x', 'waybar'], check=False)

    def load_art(self, url):
        if url != self.art_url:
            self.art_url, self.art_attempts = url, 0
            self.accent = 'neutral'
            write_state('cover.png', BLANK_COVER)  # keeps the widget's width
            self.refresh_waybar()
        elif self.art_attempts == 0 or self.art_attempts >= ART_ATTEMPTS:
            return
        if not url or self.art_loading:
            # A load for an older track is running; it retries us when done.
            self.art_attempts = 1 if url else 0
            return
        self.art_attempts += 1
        self.art_loading = True
        threading.Thread(target=self.fetch_art, args=(url,), daemon=True).start()

    def fetch_art(self, url):
        try:
            result = load_cover(url)
        except Exception:  # missing, truncated or undecodable art: go without
            result = None
        GLib.idle_add(self.art_ready, url, result)

    def art_ready(self, url, result):
        self.art_loading = False
        if url == self.art_url and result:
            png, self.accent = result
            self.art_attempts = ART_ATTEMPTS
            write_state('cover.png', png)
            self.refresh_waybar()
        self.update()
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--player', help='only follow this player, e.g. spotify')
    args = parser.parse_args()

    signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # exit quietly with Waybar
    STATE.mkdir(mode=0o700, exist_ok=True)
    feeder = Feeder(args.player)
    feeder.update()
    GLib.timeout_add_seconds(1, feeder.update)

    loop = GLib.MainLoop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sig, loop.quit)
    loop.run()


if __name__ == '__main__':
    main()
