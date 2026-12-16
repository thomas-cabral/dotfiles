#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["textual>=8,<9"]
# ///
"""AI models page: what just dropped, what proved itself, and rankings to switch between.

A console app over modelwatch.py's data. Hyprland starts it on workspace 4. Labs to
follow are in models.toml; your own marks and notes stay in ~/.local/state/modelwatch.
"""
import json
import subprocess
import sys
import time
from datetime import datetime
from math import log10

sys.dont_write_bytecode = True  # no __pycache__ in the dotfiles
import modelwatch
from rich.markup import escape
from rich.table import Table
from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal
from textual.message import Message
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widget import Widget
from textual.widgets import DataTable, Footer, Input, OptionList, Static, TabbedContent, TabPane
from textual.widgets.option_list import Option

DIM, WHITE, YELLOW, FAINT = '#94a3b8', '#ffffff', '#f9e2af', '#475569'
MINE = '#89dceb'
COLORS = {lane: color for lane, (_, color) in modelwatch.LANES.items()}
BOARDS = ('frontier', 'cheap', 'local')           # colours on the charts
TABS = {'frontier': 'All', 'everyday': 'Everyday', 'local': 'Local', 'mine': 'Mine'}
TITLES = {'frontier': 'Frontier', 'local': f'Local · open, {modelwatch.LOCAL_SIZE}B or less'}
MARKS = {'using': '★ using', 'tried': '✓ tried', 'no': '✗ not for me'}
SORTS = {'rank': 'rank', 'task': 'task cost', 'released': 'newest'}
LAGS = range(1, 13)
CHARTED = 40        # best models on the price chart; dots beyond that are history
APART = 10          # places between Code and Agent ranks worth pointing out
THEME = Theme(name='dotfiles', primary='#a6e3a1', secondary='#89b4fa', accent='#cba6f7',
              foreground='#cdd6f4', background='#0b1220', surface='#111827', panel='#1f2937',
              dark=True)


def price(row):
    return f"${row['price']:.2f}" if row['price'] else '–'


def billions(size):
    return f'{size:.0f}B' if size and size >= 10 else f'{size:.2g}B' if size else ''


def day(stamp):
    return f'{datetime.fromtimestamp(stamp):%b %-d}' if stamp else '–'


def lane_of(row):
    """The narrowest lane a model belongs to, for its colour."""
    return next(lane for lane in ('local', 'cheap', 'frontier') if lane in row['lanes'])


class Mine:
    """The user's marks, notes, ranking and everyday bar."""

    def __init__(self):
        data = modelwatch.load_mine()
        self.models, self.ranking, self.bar, self.lag = (
            data[name] for name in ('models', 'ranking', 'bar', 'lag'))

    def save(self):
        path = modelwatch.STATE / 'mine.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps({'ranking': self.ranking, 'bar': self.bar, 'lag': self.lag,
                                   'models': self.models}, indent=1))
        tmp.replace(path)

    def bar_for(self, rows):
        return modelwatch.everyday_bar(rows, {'bar': self.bar, 'lag': self.lag})

    def mark(self, key):
        return self.models.get(key, {}).get('mark')

    def note(self, key):
        return self.models.get(key, {}).get('note', '')

    def set(self, key, name, **change):
        entry = {**self.models.get(key, {}), 'name': name, **change}
        if entry.get('mark') or entry.get('note'):
            self.models[key] = entry
        else:
            self.models.pop(key, None)
        self.save()


class Chart(Widget):
    """A scatter chart that names every dot it has room for, and the rest on hover."""

    LEFT, BOTTOM = 7, 2

    class Picked(Message):
        def __init__(self, key):
            super().__init__()
            self.key = key

    def __init__(self, **options):
        super().__init__(**options)
        self.points, self.steps, self.xticks, self.selected, self.hover = [], [], [], None, None
        self.level = None
        self.cells = {}

    def show(self, points, steps, xticks, xrange, yrange, level=None):
        """points: most important first, as dicts of key, name, x, y, color, detail, big.

        Points under yrange sit on the bottom edge. level: (y, title) of a line across.
        """
        self.level = level
        self.points, self.steps, self.xticks = points, steps, xticks
        self.xrange, self.yrange, self.hover = xrange, yrange, None
        self.describe()
        self.refresh()

    def select(self, key):
        if key != self.selected:
            self.selected = key
            self.describe()
            self.refresh()

    def describe(self):
        active = self.hover or self.selected
        point = next((point for point in self.points if point['key'] == active), None)
        self.border_subtitle = escape(f"{point['name']} · {point['detail']}") if point else ''

    def column(self, x):
        low, high = self.xrange
        return self.LEFT + round((x - low) / (high - low or 1) * (self.size.width - self.LEFT - 1))

    def depth(self, y):
        """Distance from the top in quarter lines, the height of a braille dot."""
        low, high = self.yrange
        quarters = (self.size.height - self.BOTTOM) * 4 - 1
        return max(0, min(quarters, round((high - y) / (high - low or 1) * quarters)))

    def line(self, y):
        return self.depth(y) // 4

    def render(self):
        width, height = self.size
        if not self.points or width < 30 or height < 8:
            return Text('')
        grid = [[(' ', '')] * width for _ in range(height)]
        bottom = height - self.BOTTOM
        low, high = self.yrange

        def write(row, column, text, style):
            for offset, letter in enumerate(text):
                if 0 <= row < height and 0 <= column + offset < width:
                    grid[row][column + offset] = (letter, style)
        for tick in range(5):
            value = low + (high - low) * tick / 4
            write(self.line(value), 0, f'{value:5.0f} ', FAINT)
            write(self.line(value), self.LEFT, '┈' * (width - self.LEFT), '#1f2937')
        for x, title in self.xticks:
            write(bottom, max(self.LEFT, min(width - len(title), self.column(x) - len(title) // 2)),
                  title, FAINT)

        for steps, color in self.steps:
            for (x1, y1), (x2, y2) in zip(steps, steps[1:]):
                c1, c2, l1, l2 = self.column(x1), self.column(x2), self.line(y1), self.line(y2)
                write(l1, c1, '─' * (c2 - c1 + 1), color)
                for row in range(min(l1, l2) + 1, max(l1, l2)):
                    write(row, c2, '│', color)

        if self.level:
            write(self.line(self.level[0]), self.LEFT, '─' * (width - self.LEFT), '#4b7f78')
            write(self.line(self.level[0]), self.LEFT + 1, f' {self.level[1]} ', COLORS['everyday'])

        # Dots first, so that no name covers one; the most important dot wins a cell.
        self.cells, taken = {}, set()
        for point in self.points:
            cell = (self.line(point['y']), self.column(point['x']))
            self.cells.setdefault(cell, []).append(point)
            taken.add(cell)
        for (row, column), points in self.cells.items():
            if points[0]['big']:
                dot = '●'
            elif points[0]['y'] < low:
                dot = '▾'
            else:  # a pair of braille dots at each height in use
                heights = {self.depth(point['y']) % 4 for point in points}
                dot = chr(0x2800 + sum((0x09, 0x12, 0x24, 0xC0)[height] for height in heights))
            write(row, column, dot, f"{points[0]['color']} bold")

        active = self.hover or self.selected
        ordered = sorted(self.points, key=lambda point: point['key'] != active)
        for point in ordered:
            row, column = self.line(point['y']), self.column(point['x'])
            name, size = point['name'], len(point['name'])
            chosen = point['key'] == active
            spots = ((row, column + 2), (row, column - size - 1),
                     (row - 1, column - size // 2), (row + 1, column - size // 2),
                     (row - 1, column + 1), (row + 1, column + 1),
                     (row - 1, column - size), (row + 1, column - size))
            for r, c in spots:
                span = {(r, x) for x in range(c - 1, c + size + 1)} - {(row, column)}
                if 0 <= r < bottom and c >= self.LEFT and c + size <= width and not span & taken:
                    write(r, c, name, f'{WHITE} bold' if chosen else point['color'])
                    taken |= span
                    break
            if chosen:
                write(row, column, '◉', f'{WHITE} bold')

        text = Text(no_wrap=True, end='')
        for number, row in enumerate(grid):
            for letter, style in row:
                text.append(letter, style)
            if number < height - 1:
                text.append('\n')
        return text

    def nearest(self, event):
        offset = event.get_content_offset(self)
        if offset is None:
            return None
        near = [(abs(row - offset.y) * 2 + abs(column - offset.x), points[0]['key'])
                for (row, column), points in self.cells.items()]
        distance, key = min(near, default=(99, None))
        return key if distance <= 3 else None

    def on_mouse_move(self, event):
        key = self.nearest(event)
        if key != self.hover:
            self.hover = key
            self.describe()
            self.refresh()

    def on_leave(self):
        self.hover = None
        self.describe()
        self.refresh()

    def on_click(self, event):
        if key := self.nearest(event):
            self.post_message(self.Picked(key))


class Choose(ModalScreen):
    """Pick a ranking."""

    BINDINGS = [('escape', 'dismiss', 'Close'), ('s', 'dismiss', 'Close')]

    def __init__(self, current):
        super().__init__()
        self.current = current

    def compose(self) -> ComposeResult:
        options = OptionList(*(Option(title, id=ranking)
                               for ranking, (title, *_) in modelwatch.RANKINGS.items()), classes='dialog')
        options.border_title = 'Rank by'
        options.highlighted = list(modelwatch.RANKINGS).index(self.current)
        yield options

    def on_option_list_option_selected(self, event):
        event.stop()
        self.dismiss(event.option.id)


class Note(ModalScreen):
    """Edit the note on one model."""

    BINDINGS = [('escape', 'dismiss', 'Cancel')]

    def __init__(self, name, text):
        super().__init__()
        self.model, self.text = name, text

    def compose(self) -> ComposeResult:
        field = Input(self.text, placeholder='Enter saves, empty removes it', classes='dialog')
        field.border_title = escape(f'Note on {self.model}')
        yield field

    def on_input_changed(self, event):
        event.stop()

    def on_input_submitted(self, event):
        event.stop()
        self.dismiss(event.value.strip())


class Board(App):
    TITLE = 'AI models'
    CSS = '''
    Screen { background: $background; padding: 1 2; }
    #leaders { height: 6; margin-bottom: 1; }
    .card { width: 1fr; height: 6; background: $surface; border: round $panel; padding: 0 2; margin-right: 1; }
    #middle { height: 1fr; min-height: 14; margin-bottom: 1; }
    #updates { width: 5fr; margin-right: 1; }
    #updates OptionList { background: $surface; border: round $panel; padding: 0 1; height: 1fr; }
    #updates OptionList:focus, DataTable:focus { border: round $primary; }
    OptionList > .option-list--option-highlighted, OptionList:focus > .option-list--option-highlighted {
        background: $panel; color: $foreground; text-style: none; }
    Chart { width: 6fr; height: 1fr; background: $surface; border: round $panel;
        border-title-color: #94a3b8; border-subtitle-color: #ffffff; padding: 0 1; }
    #ranking { height: 1; }
    #tables { height: 1fr; min-height: 12; }
    DataTable { background: $surface; border: round $panel; height: 1fr; }
    #search { display: none; height: 3; border: round $primary; background: $surface; }
    #status { height: 1; color: #94a3b8; }
    Choose, Note { align: center middle; background: $background 60%; }
    .dialog { width: 60; height: auto; background: $surface; border: round $primary; padding: 0 1; }
    '''
    BINDINGS = [('s', 'ranking', 'Rank by'), ('o', 'sort', 'Sort'), ('c', 'chart', 'Switch chart'),
                ('slash', 'search', 'Search'), ('v', 'everyday', 'Everyday'),
                ('b', 'bar', 'Set bar'), ('minus', 'lag(-1)', 'Newer bar'), ('plus,equals_sign', 'lag(1)', 'Older bar'),
                ('m', 'mark', 'Mark'), ('n', 'note', 'Note'),
                ('d', 'discussion', 'Discussion'), ('r', 'refresh', 'Check now'),
                ('a', 'arena', 'Arena site'), ('escape', 'clear', 'Clear search'), ('q', 'quit', 'Quit')]

    def __init__(self):
        super().__init__()
        self.state, self.fresh, self.rows, self.places = {}, set(), {}, {}
        self.query_text, self.history, self.sort, self.error = '', False, 'rank', ''
        self.mine, self.bar, self.good = Mine(), None, []

    def compose(self) -> ComposeResult:
        with Horizontal(id='leaders'):
            for lane in TABS:
                yield Static(id=f'lead-{lane}', classes='card')
        with Horizontal(id='middle'):
            with TabbedContent(id='updates'):
                for name, title in (('drops', 'Just dropped'), ('feed', 'Proven'), ('news', 'News')):
                    with TabPane(title, id=f'tab-{name}'):
                        yield OptionList(id=name)
            yield Chart(id='chart')
        yield Static(id='ranking')
        yield Input(id='search', placeholder='Filter by model or maker, Esc to clear')
        with TabbedContent(id='tables'):
            for name, title in TABS.items():
                with TabPane(title, id=f'tab-{name}'):
                    yield DataTable(id=f'table-{name}', cursor_type='row')
        yield Static(id='status')
        yield Footer()

    def on_mount(self):
        self.register_theme(THEME)
        self.theme = 'dotfiles'
        self.query_one('#drops').focus()
        self.load()
        self.set_interval(600, self.load)

    def on_app_focus(self):
        self.load()  # coming back to the page is what marks news as read

    # --- Data

    def action_refresh(self):
        self.load(force=True)

    @work(thread=True, exclusive=True)
    def load(self, force=False):
        self.call_from_thread(self.set_status, 'Checking… the first time takes about a minute')
        visible = self.app_focus  # in the background, news must stay unread
        with modelwatch.locked_state() as state:
            before = state.get('checked', 0)
            fresh = modelwatch.check(state, force)
            stale = time.time() - state.get('checked', 0) > modelwatch.CHECK_EVERY
            unread = [event for event in state.get('events', []) if visible and not event['read']]
            for event in unread:
                event['read'] = True
        if fresh and not visible:
            modelwatch.notify(fresh)
        if fresh or unread:
            modelwatch.refresh_waybar()
        failed = stale or (force and state.get('checked', 0) == before)
        rows = {ranking: modelwatch.ranked(state, ranking) for ranking in modelwatch.RANKINGS}
        self.call_from_thread(self.show, state, rows, {modelwatch.key(event['name']) for event in unread}, failed)

    def show(self, state, rows, unread, failed):
        changed = unread or state.get('checked') != self.state.get('checked')
        self.state, self.rows = state, rows
        self.places = {ranking: {row['key']: row for row in found} for ranking, found in rows.items()}
        self.fresh |= unread
        missing = ', '.join(state.get('failed', []))
        self.error = ('Could not reach the data sources, showing the last data. ' if failed else
                      f'No fresh data from {missing}, showing the last. ' if missing else '')
        if changed:
            self.show_all()
        self.set_status()

    @property
    def ready(self):
        return 'rankings' in self.state

    def show_all(self):
        if self.ready:
            self.set_bar()
            self.show_leaders()
            self.show_updates()
            self.show_chart()
            self.show_tables()

    def set_status(self, text=None):
        if text is None:
            checked = self.state.get('checked')
            when = f'{datetime.fromtimestamp(checked):%a %-I:%M %p}' if checked else 'never'
            text = (f'{self.error}Checked {when} · Ranks: Arena · Index: Artificial Analysis via OpenRouter · '
                    'Price: per million tokens, 3 parts input to 1 output')
        self.query_one('#status', Static).update(Text(text, style=YELLOW if self.error else DIM))

    def place(self, ranking, key):
        row = self.places.get(ranking, {}).get(key)
        return row and row['rank']

    def value(self, row):
        return f"{row['value']:+.1f}" if self.mine.ranking == 'agent' else f"{row['value']:.0f}"

    def current_rows(self):
        return self.rows.get(self.mine.ranking, [])

    def set_bar(self):
        self.bar = self.mine.bar_for(self.current_rows())
        self.good = modelwatch.everyday(self.current_rows(), self.bar)

    def using(self):
        return [row for row in self.current_rows() if self.mine.mark(row['key']) == 'using']

    # --- Panels

    def show_leaders(self):
        title = modelwatch.RANKINGS[self.mine.ranking][0]
        leaders = {lane: next((row for row in self.current_rows() if lane in row['lanes']), None)
                   for lane in TITLES}
        for lane, row in leaders.items():
            lines = [f'[{COLORS[lane]} bold]{escape(TITLES[lane])}[/]']
            if row:
                facts = [f'{modelwatch.task_text(row)} a task' if row['task'] else '', billions(row['size']),
                         day(row['released']) if row['released'] else '']
                against = ''
                if lane == 'local':
                    against = (' · clears the bar' if row['value'] >= self.bar['floor'] else
                               f" · {self.bar['value'] - row['value']:.0f} under the bar")
                lines += [f"[{WHITE} bold]{escape(row['name'])}[/]",
                          f"[{DIM}]#{row['rank']} in {title} · {self.value(row)}{against}[/]",
                          f"[{DIM}]{escape(' · '.join(filter(None, facts)))}[/]"]
            self.query_one(f'#lead-{lane}', Static).update('\n'.join(lines))

        bar, good = self.bar, self.good
        lines = [f"[{COLORS['everyday']} bold]Everyday · as good as {escape(bar['name'])}[/]" if bar else '']
        if good:
            pick = good[0]
            saving = bar['task'] / pick['task'] if bar['task'] else 1
            cheaper = f' · {saving:.0f}x cheaper' if saving >= 1.5 else ''
            lines += [f"[{WHITE} bold]{escape(pick['name'])}[/]",
                      f"[{DIM}]{modelwatch.task_text(pick)} a task{cheaper} · #{pick['rank']}[/]"]
        if len(good) > 1:
            lines.append(f"[{DIM}]then {escape(good[1]['name'])}, {modelwatch.task_text(good[1])}[/]")
        self.query_one('#lead-everyday', Static).update('\n'.join(lines))
        lines = [f'[{MINE} bold]Yours[/]']
        lines += [f"[{WHITE} bold]{escape(row['name'])}[/] [{DIM}]#{row['rank']}[/]" for row in self.using()[:3]]
        if len(lines) == 1:
            lines.append(f'[{DIM}]Press m on a model you use and[/]\n[{DIM}]new ones are compared with it[/]')
        self.query_one('#lead-mine', Static).update('\n'.join(lines))
        self.query_one('#ranking', Static).update(
            f'[{DIM}]Ranked by[/] [{WHITE} bold]{title}[/] [{DIM}](s) · sorted by {SORTS[self.sort]} (o) · '
            f'[/][{YELLOW}]yellow[/][{DIM}]: Code and Agent ranks {APART}+ apart · [/]'
            f"[{COLORS['everyday']}]everyday bar[/][{DIM}]: {self.bar_text()}[/]")

    def bar_text(self):
        if not self.bar:
            return 'no data'
        if self.bar['chosen']:
            return f"{escape(self.bar['name'])}, your choice (b on it to undo)"
        months = 'month' if self.mine.lag == 1 else 'months'
        return f"{escape(self.bar['name'])}, the best {self.mine.lag} {months} ago (- + to move, b to choose)"

    def verdict(self, key):
        """Where a model ranks, and how that compares with what the user runs."""
        chosen = self.mine.ranking
        found = [(modelwatch.RANKINGS[ranking][0], self.place(ranking, key))
                 for ranking in dict.fromkeys((chosen, 'webdev', 'agent'))]
        text = Text(' · '.join(f'{title} #{rank}' for title, rank in found if rank) or 'Not ranked yet',
                    style=f'{DIM} not bold')
        if row := next((row for row in self.good if row['key'] == key), None):
            text.append(f' · everyday, {modelwatch.task_text(row)} a task',
                        style=f"{COLORS['everyday']} not bold")
        rank, yours = self.place(chosen, key), self.using()
        if rank and yours and yours[0]['key'] != key:
            ahead = rank < yours[0]['rank']
            text.append(f" · {'ahead of' if ahead else 'behind'} your {yours[0]['name']}",
                        style=f"{'#a6e3a1' if ahead else DIM} not bold")
        return text

    def option(self, key, name, stamp, lines, index):
        mark = self.mine.mark(key)
        body = Text(name, style=f"{DIM if mark == 'no' else WHITE} bold")
        if mark:
            body.append(f'  {MARKS[mark]}', style=f'{MINE} not bold')
        for line in lines:
            body.append('\n')
            body.append_text(line)
        row = Table.grid(padding=(0, 1))
        row.add_column(width=1)
        row.add_column(width=6)
        row.add_column(ratio=1)
        row.add_row(Text('●' if key in self.fresh else ' ', style=WHITE), Text(day(stamp), style=DIM), body)
        return Option(row, id=str(index))

    def fill_list(self, name, options):
        widget = self.query_one(f'#{name}', OptionList)
        position = widget.highlighted or 0
        widget.clear_options()
        widget.add_options(options)
        if options:
            widget.highlighted = min(position, len(options) - 1)

    def show_updates(self):
        sizes = {model['key']: model.get('size') for model in self.state['models']}
        options = []
        for index, drop in enumerate(self.state['drops']):
            size = sizes.get(drop['key'])
            facts = [drop['lab'], f'{price(drop)}/M' if drop['price'] else '', billions(size),
                     'open' if size or not drop['id'] else '', '' if drop['id'] else 'on Hugging Face only']
            lines = [Text(' · '.join(filter(None, facts)), style=f"{COLORS['new']} not bold"),
                     self.verdict(drop['key'])]
            if drop['stories']:
                story = drop['stories'][0]
                lines.append(Text(f"{story['points']} points: {story['title']}", style=f'{DIM} not bold'))
            options.append(self.option(drop['key'], drop['name'], drop['released'], lines, index))
        self.fill_list('drops', options)

        self.proven = [event for event in self.state['events'] if set(event['reasons']) != {'new'}]
        self.fill_list('feed', [
            self.option(modelwatch.key(event['name']), event['name'], event['released'],
                        [Text.assemble((f'{modelwatch.LANES[lane][0]}  ', f'{COLORS[lane]} not bold'),
                                       (reason, f'{DIM} not bold'))
                         for lane, reason in event['reasons'].items()]
                        + [self.verdict(modelwatch.key(event['name']))], index)
            for index, event in enumerate(self.proven)])
        self.fill_list('news', [
            self.option('', item['title'], item['time'],
                        [Text(item['source'] + (f" · {item['points']} points, {item['comments']} comments"
                                                if 'points' in item else ''), style=f'{DIM} not bold')], index)
            for index, item in enumerate(self.state['news'])])

    def action_chart(self):
        self.history = not self.history
        if self.ready:
            self.show_chart()

    def point(self, row, x):
        facts = [f"#{row['rank']}", self.value(row),
                 f'{modelwatch.task_text(row)} a task' if row['task'] else '',
                 f'{price(row)}/M' if row['price'] else '',
                 billions(row['size']), day(row['released']) if row['released'] else '',
                 MARKS.get(self.mine.mark(row['key']), '')]
        return {'key': row['key'], 'name': row['name'], 'x': x, 'y': row['value'],
                'color': MINE if self.mine.mark(row['key']) == 'using' else COLORS[lane_of(row)],
                'big': self.mine.mark(row['key']) == 'using', 'detail': ' · '.join(filter(None, facts))}

    def show_chart(self):
        chart, title = self.query_one(Chart), modelwatch.RANKINGS[self.mine.ranking][0]
        legend = ' · '.join(f'[{COLORS[lane]}]● {modelwatch.LANES[lane][0]}[/]' for lane in BOARDS)
        if self.history:
            chart.border_title = f'{title}: each new best by release date · {legend}'
            self.chart_history(chart)
        else:
            chart.border_title = f'{title} against cost per task, cheaper is left · {legend}'
            self.chart_costs(chart)

    def chart_costs(self, chart):
        costed = [row for row in self.current_rows() if row['task']]
        if not costed:
            chart.show([], [], [], (0, 1), (0, 1))
            return
        top = costed[:CHARTED]
        # The scale follows the pack; stragglers worth showing sit on the bottom edge.
        floor, ceiling = min(top[-1]['value'], self.bar['floor']), top[0]['value']
        extra = [row for row in costed if 'local' in row['lanes']][:5]
        yours = [row for row in costed if self.mine.mark(row['key'])]
        shown = list({row['key']: row for row in
                      yours + self.good[:4] + top[:5] + extra[:2] + top + extra}.values())
        xs = [log10(row['task']) for row in shown]
        low, high = min(xs) - 0.1, max(xs) + 0.2
        ticks = [(log10(tick), f'${tick:g}') for tick in (0.01, 0.03, 0.1, 0.3, 1, 3, 10, 30)
                 if low <= log10(tick) <= high]
        room = (ceiling - floor) * 0.04 or 1
        chart.show([self.point(row, log10(row['task'])) for row in shown], [], ticks, (low, high),
                   (floor - room, ceiling + room), (self.bar['floor'], 'everyday bar'))

    def chart_history(self, chart):
        now = time.time()
        start = now - 365 * 86400
        points, steps = {}, []
        for lane in BOARDS:
            path, best = [], None
            for row in sorted((row for row in self.current_rows() if row['released'] and lane in row['lanes']),
                              key=lambda row: row['released']):
                if best is not None and row['value'] <= best:
                    continue
                x = max(start, row['released'])
                if row['released'] < start:  # only the best one standing a year ago
                    path = []
                else:
                    points.setdefault(row['key'], self.point(row, x))
                best = row['value']
                path.append((x, best))
            if path:
                steps.append((path + [(now, best)], COLORS[lane]))
        values = [y for path, _ in steps for _, y in path]
        if not values:
            chart.show([], [], [], (0, 1), (0, 1))
            return
        room = (max(values) - min(values)) * 0.05 or 1
        ticks = [(start + part * 73 * 86400, f'{datetime.fromtimestamp(start + part * 73 * 86400):%b %Y}')
                 for part in range(6)]
        chart.show(sorted(points.values(), key=lambda point: -point['x']), steps, ticks,
                   (start, now + 15 * 86400), (min(values) - room, max(values) + room))

    def show_tables(self):
        columns = (('#', True), ('Model', False), ('Maker', False),
                   (modelwatch.RANKINGS[self.mine.ranking][0], True), ('vs bar', True), ('Code #', True), ('Agent #', True),
                   ('Task cost', True), ('Price/M', True), ('Size', True), ('Weights', False),
                   ('Released', False), ('Mine', False))
        order = {'rank': lambda row: row['rank'], 'task': lambda row: row['task'] or 1e9,
                 'released': lambda row: -(row['released'] or 0)}[self.sort]
        unranked = [{'key': key, 'name': entry['name'], 'maker': '', 'rank': None, 'value': None, 'price': None, 'task': None,
                     'size': None, 'open': None, 'released': None, 'lanes': ['frontier'], 'id': None}
                    for key, entry in self.mine.models.items() if not self.place(self.mine.ranking, key)]
        for name in TABS:
            table = self.query_one(f'#table-{name}', DataTable)
            before = self.row_key(table)
            table.clear(columns=True)
            for title, right in columns:
                table.add_column(Text(title, justify='right' if right else 'left', style=DIM))
            rows = self.good if name == 'everyday' else [
                row for row in sorted(self.current_rows(), key=order)
                if (row['key'] in self.mine.models if name == 'mine' else name in row['lanes'])]
            for row in rows + (unranked if name == 'mine' else []):
                if self.query_text not in f"{row['name']} {row['maker']}".lower():
                    continue
                code, agent = (self.place(ranking, row['key']) for ranking in ('webdev', 'agent'))
                apart = YELLOW if code and agent and abs(code - agent) >= APART else ''
                clears = row['rank'] and row['value'] >= self.bar['floor']
                against = f"{row['value'] - self.bar['value']:+.0f}" if row['rank'] else '–'
                mark = ' '.join(filter(None, (MARKS.get(self.mine.mark(row['key'])), self.mine.note(row['key']))))
                cells = (row['rank'] or '–', None, row['maker'],
                         self.value(row) if row['rank'] else '–', against, code or '–', agent or '–',
                         modelwatch.task_text(row), price(row), billions(row['size']) or '–',
                         'open' if row['open'] else '–', day(row['released']), mark)
                styles = {4: COLORS['everyday'] if clears else FAINT, 5: apart, 6: apart, 12: MINE}
                table.add_row(*(Text(row['name'], style=COLORS[lane_of(row)]) if cell is None else
                                Text(str(cell), justify='right' if right else 'left', style=styles.get(index, ''))
                                for index, (cell, (_, right)) in enumerate(zip(cells, columns))), key=row['key'])
            if before in table.rows:
                table.move_cursor(row=table.get_row_index(before))

    # --- What is selected

    @staticmethod
    def row_key(table):
        if not table.row_count:
            return None
        return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value

    def table(self):
        return self.query_one('#' + self.query_one('#tables').active.replace('tab-', 'table-', 1), DataTable)

    def selected(self):
        """(key, name, OpenRouter id, Hugging Face id, stories) under the cursor."""
        focus = self.focused
        if isinstance(focus, OptionList) and focus.highlighted is not None and focus.id in ('drops', 'feed'):
            entry = (self.state['drops'] if focus.id == 'drops' else self.proven)[focus.highlighted]
            key, name = modelwatch.key(entry['name']), entry['name']
        elif isinstance(focus, DataTable):
            key = self.row_key(focus)
            row = self.places[self.mine.ranking].get(key) or self.mine.models.get(key)
            if not row:
                return None
            name, entry = row['name'], row
        else:
            return None
        model = next((model for model in self.state['models'] if model['key'] == key), {})
        drop = next((drop for drop in self.state['drops'] if drop['key'] == key), {})
        return (key, name, model.get('id') or entry.get('id'),
                model.get('weights') or entry.get('weights') or drop.get('weights'), drop.get('stories') or [])

    def on_option_list_option_highlighted(self, event):
        if event.option_list.id in ('drops', 'feed') and event.option_list.has_focus and self.ready:
            if found := self.selected():
                self.query_one(Chart).select(found[0])

    def on_data_table_row_highlighted(self, event):
        if event.data_table.has_focus:
            self.query_one(Chart).select(event.row_key.value)

    def on_chart_picked(self, event):
        table = self.query_one('#table-frontier', DataTable)
        if event.key in table.rows:
            self.query_one('#tables', TabbedContent).active = 'tab-frontier'
            table.focus()
            table.move_cursor(row=table.get_row_index(event.key))

    # --- Actions

    def action_ranking(self):
        def chosen(ranking):
            if ranking in modelwatch.RANKINGS:
                self.mine.ranking = ranking
                self.mine.save()
                self.show_all()
        self.push_screen(Choose(self.mine.ranking), chosen)

    def action_sort(self):
        names = list(SORTS)
        self.sort = names[(names.index(self.sort) + 1) % len(names)]
        if self.ready:
            self.show_leaders()
            self.show_tables()

    def action_everyday(self):
        self.query_one('#tables', TabbedContent).active = 'tab-everyday'
        self.query_one('#table-everyday', DataTable).focus()

    def action_bar(self):
        """Make the selected model the bar, or go back to the lagging one."""
        if self.ready and (found := self.selected()):
            if self.mine.bar != found[0] and not self.place(self.mine.ranking, found[0]):
                self.notify(f'{found[1]} is not in this ranking yet')
                return
            self.mine.bar = None if self.mine.bar == found[0] else found[0]
            self.mine.save()
            self.show_all()

    def action_lag(self, change):
        if self.ready and self.mine.lag + change in LAGS:
            self.mine.bar, self.mine.lag = None, self.mine.lag + change
            self.mine.save()
            self.show_all()

    def action_mark(self):
        if self.ready and (found := self.selected()):
            names = [*MARKS, None]
            self.mine.set(found[0], found[1], mark=names[(names.index(self.mine.mark(found[0])) + 1) % len(names)]
                          if self.mine.mark(found[0]) else names[0])
            self.show_all()

    def action_note(self):
        if self.ready and (found := self.selected()):
            def save(text):
                if text is not None:
                    self.mine.set(found[0], found[1], note=text)
                    self.show_all()
            self.push_screen(Note(found[1], self.mine.note(found[0])), save)

    def action_search(self):
        search = self.query_one('#search', Input)
        search.display = True
        search.focus()

    def action_clear(self):
        search = self.query_one('#search', Input)
        if search.display:
            search.value = ''
            search.display = False
            self.table().focus()

    def on_input_changed(self, event):
        self.query_text = event.value.strip().lower()
        if self.ready:
            self.show_tables()

    def on_input_submitted(self):
        self.table().focus()

    def on_option_list_option_selected(self, event):
        if event.option_list.id == 'news':
            self.browse(self.state['news'][event.option_index]['url'])
        else:
            self.open_selected()

    def on_data_table_row_selected(self):
        self.open_selected()

    def open_selected(self):
        if found := self.selected():
            _, _, link, weights, _ = found
            self.browse(f'https://openrouter.ai/{link}' if link else
                        f'https://huggingface.co/{weights}' if weights else 'https://arena.ai/leaderboard')

    def action_discussion(self):
        found = self.ready and self.selected()
        if found and found[4]:
            self.browse(found[4][0]['url'])
        elif found:
            self.notify(f'No Hacker News discussion found for {found[1]}')

    def action_arena(self):
        self.browse('https://arena.ai/leaderboard')

    @staticmethod
    def browse(url):
        subprocess.Popen(['xdg-open', url], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == '__main__':
    Board().run()
