#!/usr/bin/env python3
"""Feed Waybar's group/system: CPU, RAM, NVIDIA GPUs and local disks.

custom/sys-cpu runs this and reads its cell from stdout; the other cells are
files in $XDG_RUNTIME_DIR/waybar-system. Waybar starts one copy per monitor, so
whichever holds the lock does the sampling and the others relay its output.
"""
import fcntl
import json
import os
import signal
import subprocess
import time
from collections import deque
from html import escape
from pathlib import Path

STATE = Path(os.environ.get('XDG_RUNTIME_DIR', '/tmp')) / 'waybar-system'
INTERVAL = 2          # seconds between samples
BAR_SAMPLES = 3       # samples averaged into each graph bar
BARS = 12             # 12 bars * 3 samples * 2s = 72s of history
TREND_SAMPLES = 150   # RAM moves slowly: 12 bars * 150 samples * 2s = 1 hour
TREND_MIN_SPAN = 10   # smallest range (in % of RAM) the trend zooms in to
TREND_MAX_GAP = 600   # seconds a saved trend stays usable after a restart
MAX_GPUS = 2          # custom/sys-gpu0 and custom/sys-gpu1 in the config
LOAD_LEVELS = (60, 85)
DISK_LEVELS = (80, 92)
TEMP_LEVELS = (80, 90)
COLORS = {'low': '#a6e3a1', 'med': '#f9e2af', 'high': '#f38ba8'}
BLOCKS = '▁▂▃▄▅▆▇█'
GIB = 2 ** 30


def level(value, levels=LOAD_LEVELS):
    return 'high' if value >= levels[1] else 'med' if value >= levels[0] else 'low'


def note(text, value=0, levels=LOAD_LEVELS):
    """Second-line text: dim until its value is worth noticing."""
    state = level(value, levels)
    style = "alpha='60%'" if state == 'low' else f"color='{COLORS[state]}'"
    return f'<span {style}>{text}</span>'


def size(gib):
    return f'{gib / 1024:.1f}T' if gib >= 1024 else f'{gib:.0f}G'


class Graph:
    def __init__(self):
        self.bars = deque([0] * BARS, BARS)
        self.bucket = []

    def add(self, value):
        if len(self.bucket) == BAR_SAMPLES:
            self.bucket = []
        if not self.bucket:
            self.bars.append(0)
        self.bucket.append(value)
        self.bars[-1] = sum(self.bucket) / len(self.bucket)

    def __str__(self):
        return ''.join(BLOCKS[min(7, int(bar * 8 / 100))] for bar in self.bars)


class Trend:
    """Long history, zoomed to its own range and kept across Waybar reloads."""
    path = STATE / 'ram-trend'

    def __init__(self):
        self.bars, self.total, self.count = [], 0, 0
        try:
            if time.time() - self.path.stat().st_mtime < TREND_MAX_GAP:
                self.bars, self.total, self.count = json.loads(self.path.read_text())
        except (OSError, ValueError):
            pass

    def add(self, value):
        if not self.bars:
            self.bars = [value] * BARS  # start flat, not with a false climb
        elif self.count == TREND_SAMPLES:
            self.bars = self.bars[1:] + [value]
            self.total = self.count = 0
        self.total += value
        self.count += 1
        self.bars[-1] = self.total / self.count
        save(self.path.name, [self.bars, self.total, self.count])

    def __str__(self):
        low = min(self.bars)
        span = max(TREND_MIN_SPAN, max(self.bars) - low)
        return ''.join(BLOCKS[min(7, int((bar - low) / span * 8))] for bar in self.bars)


def cell(name, percent, below, tooltip, graph=None, levels=LOAD_LEVELS):
    state = level(percent, levels)
    classes = [state]
    if graph is None:
        classes.append(f'p{int(min(100, percent)) // 2 * 2}')
    else:
        graph.add(percent)
        below = (f"<span size='7500' font_family='monospace' color='{COLORS[state]}'>"
                 f'{graph}</span>  {below}')
    # Tabular digits keep the bar from shifting as numbers change.
    return {
        'text': f"<span font_features='tnum=1'><span size='10500'>{escape(name)} "
                f"<span color='{COLORS[state]}'>{percent:.0f}%</span></span>\n"
                f"<span size='8500' weight='normal'>{below}</span></span>",
        'tooltip': '\n'.join(tooltip),
        'class': classes,
    }


def cpu_times():
    with open('/proc/stat') as stat:
        times = [int(value) for value in stat.readline().split()[1:9]]
    return sum(times), times[3] + times[4]


def find_cpu_sensor():
    for hwmon in Path('/sys/class/hwmon').glob('hwmon*'):
        if (hwmon / 'name').read_text().strip() in ('k10temp', 'coretemp', 'zenpower'):
            return hwmon / 'temp1_input'
    return None


def read_gpus():
    fields = ('name,utilization.gpu,memory.used,memory.total,temperature.gpu,'
              'power.draw,power.limit,fan.speed')
    try:
        result = subprocess.run(
            ['nvidia-smi', f'--query-gpu={fields}', '--format=csv,noheader,nounits'],
            capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode:
        return []
    return [line.split(', ') for line in result.stdout.splitlines()]


def number(text):
    try:
        return float(text)
    except ValueError:  # "[N/A]" for sensors a card does not have
        return None


def short_gpu_name(name):
    for word in ('NVIDIA ', 'GeForce ', 'RTX ', 'GTX '):
        name = name.replace(word, '')
    return name.replace(' SUPER', 'S').replace(' Ti', 'Ti')


def read_disks():
    """(mount point, used %, free GiB, total GiB) for each local filesystem.

    Network shares are left out: statvfs on an unreachable one blocks.
    """
    disks, seen = [], set()
    with open('/proc/mounts') as mounts:
        for line in mounts:
            device, mount, kind = line.split()[:3]
            if (not device.startswith('/dev/') or device in seen
                    or kind in ('vfat', 'squashfs', 'iso9660') or kind.startswith('fuse')):
                continue
            mount = mount.encode().decode('unicode_escape')
            try:
                stat = os.statvfs(mount)
            except OSError:
                continue
            used = stat.f_blocks - stat.f_bfree
            if used + stat.f_bavail == 0:
                continue
            seen.add(device)
            disks.append((mount, 100 * used / (used + stat.f_bavail),
                          stat.f_bavail * stat.f_frsize / GIB,
                          stat.f_blocks * stat.f_frsize / GIB))
    return sorted(disks, key=lambda disk: -disk[1])


class Sampler:
    def __init__(self):
        self.times = cpu_times()
        self.sensor = find_cpu_sensor()
        self.graphs = {}
        self.trend = Trend()
        time.sleep(0.2)  # so the first CPU reading covers a real interval

    def graph(self, name):
        return self.graphs.setdefault(name, Graph())

    def cells(self):
        yield 'cpu', self.cpu()
        yield 'ram', self.ram()
        gpus = read_gpus()
        for index in range(MAX_GPUS):
            yield f'gpu{index}', self.gpu(index, gpus[index]) if index < len(gpus) else None
        yield 'disk', self.disk()

    def cpu(self):
        total, idle = cpu_times()
        elapsed = total - self.times[0]
        percent = 100 * (1 - (idle - self.times[1]) / elapsed) if elapsed else 0
        self.times = total, idle
        load = ' '.join(f'{value:.2f}' for value in os.getloadavg())
        below, tooltip = '', [f'<b>CPU</b>  {percent:.0f}%', f'Load: {load}']
        if self.sensor:
            temp = int(self.sensor.read_text()) / 1000
            below = note(f'{temp:.0f}°', temp, TEMP_LEVELS)
            tooltip.append(f'Temperature: {temp:.0f}°C')
        return cell('CPU', percent, below, tooltip, self.graph('cpu'))

    def ram(self):
        with open('/proc/meminfo') as meminfo:
            info = {key: int(value.split()[0]) / 2 ** 20
                    for key, value in (line.split(':') for line in meminfo)}
        total = info['MemTotal']
        used = total - info['MemAvailable']
        swap = info['SwapTotal'] - info['SwapFree']
        output = cell('RAM', 100 * used / total, note(f'{used:.0f}/{total:.0f}G'), [
            f'<b>RAM</b>  {used:.1f} / {total:.1f} GB',
            f"Available: {info['MemAvailable']:.1f} GB",
            f"Cached: {info['Cached']:.1f} GB",
            f"Swap: {swap:.1f} / {info['SwapTotal']:.1f} GB",
        ], self.trend)
        low, high = (bar * total / 100 for bar in (min(self.trend.bars), max(self.trend.bars)))
        output['tooltip'] += f'\nLast hour: {low:.1f} to {high:.1f} GB'
        return output

    def gpu(self, index, row):
        load, used, total, temp, power, limit, fan = map(number, row[1:])
        vram = 100 * used / total if used is not None and total else 0
        tooltip = [f'<b>{escape(row[0])}</b>  {load or 0:.0f}%']
        below = ''
        if total:
            below = note(f'{used / 1024:.0f}/{total / 1024:.0f}G', vram, (85, 95))
            tooltip.append(f'VRAM: {used / 1024:.1f} / {total / 1024:.1f} GB ({vram:.0f}%)')
        if temp is not None:
            tooltip.append(f'Temperature: {temp:.0f}°C')
        if power is not None:
            tooltip.append(f'Power: {power:.0f}' + (f' / {limit:.0f} W' if limit else ' W'))
        if fan is not None:
            tooltip.append(f'Fan: {fan:.0f}%')
        return cell(short_gpu_name(row[0]), load or 0, below, tooltip,
                    self.graph(f'gpu{index}'))

    def disk(self):
        disks = read_disks()
        if not disks:
            return None
        tooltip = ['<b>Disks</b>']
        for mount, percent, free, total in disks:
            tooltip.append(f'{escape(mount)}: {percent:.0f}% used, '
                           f'{size(free)} free of {size(total)}')
        # Show the main disk, unless another one is fuller and needs attention.
        shown = next((disk for disk in disks if disk[0] == '/'), disks[0])
        if disks[0][1] >= DISK_LEVELS[0]:
            shown = disks[0]
        mount, percent, free, _ = shown
        name = 'Disk' if mount == '/' else os.path.basename(mount)
        return cell(name, percent, note(f'{size(free)} free'), tooltip, levels=DISK_LEVELS)


def save(name, output):
    path = STATE / name
    if output is None:
        path.unlink(missing_ok=True)  # no file, no output: Waybar hides the cell
        return
    tmp = STATE / f'.{name}.tmp'
    tmp.write_text(json.dumps(output) + '\n')
    tmp.replace(path)


def main():
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # exit quietly with Waybar
    STATE.mkdir(mode=0o700, exist_ok=True)
    sampler = None
    with open(STATE / '.lock', 'w') as lock:
        while True:
            if sampler is None:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    sampler = Sampler()
                except BlockingIOError:
                    pass  # another monitor's copy is sampling
            if sampler:
                for name, output in sampler.cells():
                    save(name, output)
            try:
                print((STATE / 'cpu').read_text(), end='', flush=True)
            except FileNotFoundError:
                pass
            time.sleep(INTERVAL)


if __name__ == '__main__':
    main()
