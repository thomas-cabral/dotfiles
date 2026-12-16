#!/usr/bin/env python3
"""AI subscription limits and spending for Waybar's group/usage.

This is the cost cell. It gathers everything, saves one slotN file per
subscription in use, then signals Waybar so custom/usage-N reads them. A
subscription appears once some of its limit is used, so adding a service only
takes a reader function listed in READERS.
"""
import fcntl
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html import escape
from pathlib import Path
from typing import NamedTuple

STATE = Path(os.environ.get('XDG_RUNTIME_DIR', '/tmp')) / 'waybar-usage'
FETCHERS = Path.home() / '.config/tmux/scripts'  # shared with the tmux widget
SLOTS = 4             # custom/usage-0 and up in the config
FRESH = 150           # seconds one monitor's run also serves the others
IN_USE = 0.5          # % of any limit that counts as using a subscription
TIGHT = 60            # % from which a single model's limit shows on the bar
DAY = 86400
WEEK = 7 * DAY
COLORS = {'low': '#a6e3a1', 'med': '#f9e2af', 'high': '#f38ba8'}


class Window(NamedTuple):
    name: str          # "5h", "week", or the model a limit applies to
    used: float        # percent
    reset: float       # epoch seconds, 0 if unknown
    length: int        # seconds
    scoped: bool = False


class Service(NamedTuple):
    name: str
    windows: list
    notes: list = []   # extra hover lines


# --- Readers: one per service, each returning a list of Service ---------------

def run(*command, timeout=40):
    return subprocess.run([str(part) for part in command], capture_output=True, text=True,
                          timeout=timeout).stdout


def fetch(script):
    return json.loads(run(FETCHERS / script))


def epoch(text):
    return datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp() if text else 0


def read_claude():
    data = fetch('claude-usage-fetch.sh')
    windows = []
    for key, name, length in (('five_hour', '5h', 5 * 3600), ('seven_day', 'week', WEEK)):
        limit = data.get(key)
        if limit and limit.get('utilization') is not None:
            windows.append(Window(name, limit['utilization'], epoch(limit.get('resets_at')), length))
    for limit in data.get('limits') or []:
        if limit.get('kind') == 'weekly_scoped':
            scope = limit.get('scope') or {}
            model = (scope.get('model') or scope.get('surface') or {}).get('display_name')
            windows.append(Window(model or 'Scoped', limit['percent'],
                                  epoch(limit.get('resets_at')), WEEK, True))
    extra, notes = data.get('extra_usage') or {}, []
    if extra.get('is_enabled') and extra.get('monthly_limit'):
        notes.append(f"Extra usage: ${(extra.get('used_credits') or 0) / 100:,.2f} "
                     f"of ${extra['monthly_limit'] / 100:,.2f}")
    return [Service('Claude', windows, notes)]


def read_codex():
    data = fetch('codex-usage-fetch.sh')
    windows = []

    def add(limit, name=None):
        if limit:
            length = limit.get('limit_window_seconds') or 0
            windows.append(Window(name or window_name(length), limit.get('used_percent') or 0,
                                  limit.get('reset_at') or 0, length, bool(name)))
    limits = data.get('rate_limit') or {}
    add(limits.get('primary_window'))
    add(limits.get('secondary_window'))
    for extra in data.get('additional_rate_limits') or []:
        add((extra.get('rate_limit') or {}).get('primary_window'), extra.get('limit_name') or 'Scoped')
    plan = data.get('plan_type')
    return [Service('Codex', windows, [f'Plan: {plan}'] if plan else [])]


def read_antigravity():
    """Gemini and the other models sold through the Antigravity CLI."""
    data = fetch('agy-usage-fetch.sh')
    groups = {'Gemini': [], 'AGY': []}
    for key, quota in (data.get('quota') or {}).items():
        if quota.get('disabled') or quota.get('remaining_fraction') is None:
            continue
        reset, used = epoch(quota.get('reset_time')), 100 * (1 - quota['remaining_fraction'])
        if reset and reset <= time.time():
            reset = used = 0  # rolled over since agy last ran
        weekly = 'week' in key
        groups['Gemini' if key.startswith('gemini') else 'AGY'].append(
            Window('week' if weekly else '5h', used, reset, WEEK if weekly else 5 * 3600))
    note = f"Read {ago(time.time() - data.get('updated_at', 0))}, when agy last ran"
    return [Service(name, windows, [note]) for name, windows in groups.items() if windows]


READERS = (read_claude, read_antigravity, read_codex)


# --- Formatting ---------------------------------------------------------------

def window_name(length):
    if length == WEEK:
        return 'week'
    return f'{length // DAY} days' if length >= DAY else f'{length // 3600}h'


def ago(seconds):
    minutes = int(seconds // 60)
    if minutes < 2:
        return 'just now'
    if minutes < 120:
        return f'{minutes} min ago'
    return f'{minutes // 60}h ago' if minutes < 2880 else f'{minutes // 1440} days ago'


def countdown(reset):
    """Time left in one unit: 6d, 31h, 95m."""
    left = reset - time.time()
    if left <= 0:
        return ''
    if left >= 2 * DAY:
        return f'{left / DAY:.0f}d'
    return f'{left / 3600:.0f}h' if left >= 2 * 3600 else f'{left // 60:.0f}m'


def until(reset):
    """Countdown within a day, then weekday and time, then the date."""
    left = reset - time.time()
    if left <= 0:
        return ''
    hours, minutes = int(left // 3600), int(left % 3600 // 60)
    if left < DAY:
        return f'{hours}h{minutes:02d}m' if hours else f'{minutes}m'
    # Resets can land a hair before the minute, so round rather than cut.
    moment = datetime.fromtimestamp(reset + 30)
    if left < WEEK:
        minute = f':{moment:%M}' if moment.minute else ''
        return f'{moment:%a %-I}{minute} {moment:%p}'
    return f'{moment:%b %-d}'


def level(percent):
    return 'high' if percent >= 80 else 'med' if percent >= 60 else 'low'


def colored(percent):
    return f"<span color='{COLORS[level(percent)]}'>{percent:.0f}%</span>"


def dim(text):
    return f"<span alpha='60%'>{escape(text)}</span>" if text else ''


def two_lines(first, second):
    return (f"<span font_features='tnum=1'><span size='10500'>{first}</span>\n"
            f"<span size='8500' weight='normal'>{second}</span></span>")


def step(percent):
    return int(min(100, max(0, percent))) // 2 * 2


def service_cell(service, tooltip):
    """Name and time to the longest limit's reset, then each limit's use.

    The shortest limit's own reset follows its percentage.
    """
    main = sorted((w for w in service.windows if not w.scoped), key=lambda w: w.length)
    if not main:
        main = service.windows[:1]
    first, last = main[0], main[-1]
    title = escape(service.name)
    if countdown(last.reset):
        title += f" <span size='8500' weight='normal'>{dim(countdown(last.reset))}</span>"
    below, classes = colored(first.used), [level(first.used), f'p{step(first.used)}']
    if first is last:  # a plan with a single limit
        below += ' ' + dim(first.name)
    else:
        if countdown(first.reset):
            below += ' ' + dim(countdown(first.reset))
        below += dim(' · ') + colored(last.used)
        classes += ['two', f'w{level(last.used)}{step(last.used)}']
    for window in service.windows:
        if window.scoped and window.used >= TIGHT:
            below += dim(' · ') + f'{dim(window.name)} {colored(window.used)}'
    return {'text': two_lines(title, below), 'tooltip': tooltip, 'class': classes}


def service_tooltip(services):
    lines = []
    for service in services:
        lines.append(f'<b>{escape(service.name)}</b>')
        for window in service.windows:
            reset = until(window.reset)
            if reset and window.reset - time.time() < DAY:
                reset += ' left'
            elif reset:
                reset = f'resets {reset}'
            lines.append(f"<tt>  {escape(window.name):<8}{window.used:>4.0f}%</tt>  {dim(reset)}")
        lines += [f'  {dim(note)}' for note in service.notes]
    return lines


def read_costs():
    """(today's cost, its models, [(month, cost, models)], newest first)."""
    today = f'{datetime.now():%Y%m%d}'

    def ask(*arguments):
        try:
            return json.loads(run('bunx', 'ccusage', *arguments, '--json'))
        except (ValueError, OSError, subprocess.TimeoutExpired):
            return {}
    with ThreadPoolExecutor() as pool:
        daily = pool.submit(ask, 'daily', '--since', today, '--until', today)
        monthly = pool.submit(ask, 'monthly')
    day = (daily.result().get('daily') or [{}])[-1]
    months = [(entry.get('period') or entry.get('month') or '', entry.get('totalCost') or 0,
               entry.get('modelBreakdowns') or [])
              for entry in reversed((monthly.result().get('monthly') or [])[-2:])]
    return day.get('totalCost') or 0, day.get('modelBreakdowns') or [], months


def month_name(period, style):
    try:
        return f'{datetime.strptime(period, "%Y-%m"):{style}}'
    except ValueError:
        return period


def cost_lines(title, cost, models):
    lines = ['', f'<b>{escape(title)}</b>  ${cost:,.2f}']
    for model in sorted(models, key=lambda m: -(m.get('cost') or 0)):
        name = (model.get('modelName') or 'unknown').removesuffix('-latest')
        lines.append(f"<tt>  ${model.get('cost') or 0:>8,.2f}</tt>  {dim(name)}")
    return lines


# --- Commands -----------------------------------------------------------------

def save(name, output):
    path = STATE / name
    if output is None:
        path.unlink(missing_ok=True)  # printing nothing hides the slot
        return
    tmp = STATE / f'.{name}.tmp'
    tmp.write_text(json.dumps(output) + '\n')
    tmp.replace(path)


def gather():
    def attempt(reader):
        try:
            return reader()
        except Exception:  # not signed in, offline, or an unexpected answer
            return []
    with ThreadPoolExecutor() as pool:
        costs = pool.submit(read_costs)
        services = [service for found in pool.map(attempt, READERS) for service in found]
    today, models, months = costs.result()

    services = [service for service in services if service.windows]
    tooltip = service_tooltip(services) + cost_lines('Today', today, models)
    for period, cost, month_models in months:
        tooltip += cost_lines(month_name(period, '%B %Y'), cost, month_models)
    tooltip = '\n'.join(tooltip).strip()

    active = [service for service in services
              if any(window.used >= IN_USE for window in service.windows)]
    for index in range(SLOTS):
        save(f'slot{index}', service_cell(active[index], tooltip) if index < len(active) else None)
    month = f'${months[0][1]:,.0f} {month_name(months[0][0], "%b")}' if months else ''
    save('cost', {'text': two_lines(f'${today:,.2f}', dim(month)), 'tooltip': tooltip})
    subprocess.run(['pkill', '-RTMIN+10', '-x', 'waybar'], check=False)


def main():
    cost = STATE / 'cost'
    STATE.mkdir(mode=0o700, exist_ok=True)
    with open(STATE / '.lock', 'w') as lock:  # one run serves every monitor
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not cost.exists() or time.time() - cost.stat().st_mtime > FRESH:
            gather()
        print(cost.read_text(), end='')


if __name__ == '__main__':
    main()
