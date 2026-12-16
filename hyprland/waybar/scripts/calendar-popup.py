#!/usr/bin/env python3
"""Calendar pop-up for the Waybar clock. Running it again closes it.

Arrows or scroll change month, the title switches to picking a month, Today
(or Home) jumps back, and Esc or a click outside closes it.
"""
import calendar
import sys
from datetime import date

sys.dont_write_bytecode = True  # no __pycache__ in the dotfiles
from popup import Gdk, Gtk, Popup, button, label, toggle

CSS = '''
.panel button { min-width: 36px; min-height: 32px; }
.panel button.title { font-size: 16px; padding: 0 10px; }
.panel button.nav { color: #94a3b8; font-size: 18px; }
.panel button.jump { color: #a6e3a1; padding: 0 12px; }
.panel button.weekend { color: #94a3b8; }
.panel button.other { color: #4b5563; }
.panel button.picked { background: #374151; }
.panel button.today { background: #025939; color: #ffffff; }
.panel button.month { min-width: 88px; min-height: 48px; }
.head { color: #94a3b8; font-size: 12px; }
.week { color: #4b5563; font-size: 11px; }
.detail { color: #94a3b8; font-size: 13px; }
'''


def distance(day, today):
    days = (day - today).days
    if days in (-1, 0, 1):
        return {-1: 'yesterday', 0: 'today', 1: 'tomorrow'}[days]
    text = f'{abs(days)} days'
    if abs(days) >= 14:
        weeks, rest = divmod(abs(days), 7)
        text += f' ({weeks}w {rest}d)' if rest else f' ({weeks} weeks)'
    return f'in {text}' if days > 0 else f'{text} ago'


class Calendar(Popup):
    def __init__(self):
        super().__init__()
        self.today = date.today()
        self.picked = self.today
        self.year, self.month = self.today.year, self.today.month
        self.picking_month = False
        self.scrolled = 0.0

        self.panel.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self.panel.connect('scroll-event', self.on_scroll)
        self.draw_calendar()

    def draw_calendar(self):
        for child in self.body.get_children():
            child.destroy()
        header = Gtk.Box(spacing=2)
        title = str(self.year) if self.picking_month else f'{calendar.month_name[self.month]} {self.year}'
        header.pack_start(button(title, self.toggle_picker, 'title'), False, False, 0)
        header.pack_end(button('›', lambda: self.turn(1), 'nav'), False, False, 0)
        header.pack_end(button('‹', lambda: self.turn(-1), 'nav'), False, False, 0)
        header.pack_end(button('Today', self.go_today, 'jump'), False, False, 0)
        self.body.pack_start(header, False, False, 0)
        grid = self.month_grid() if self.picking_month else self.day_grid()
        self.body.pack_start(grid, True, True, 0)
        picked = self.picked
        self.body.pack_start(label(
            f'{picked:%A, %B} {picked.day}, {picked.year} · {distance(picked, self.today)}',
            'detail'), False, False, 0)
        self.body.show_all()

    def day_grid(self):
        grid = Gtk.Grid(column_spacing=2, row_spacing=2, halign=Gtk.Align.CENTER)
        grid.attach(label('Wk', 'week'), 0, 0, 1, 1)
        for column, name in enumerate(('Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'), 1):
            grid.attach(label(name, 'head'), column, 0, 1, 1)
        weeks = calendar.Calendar(calendar.SUNDAY).monthdatescalendar(self.year, self.month)
        while len(weeks) < 6:  # constant height, so the arrows never move
            first = date.fromordinal(weeks[-1][-1].toordinal() + 1)
            weeks.append([date.fromordinal(first.toordinal() + i) for i in range(7)])
        for row, week in enumerate(weeks, 1):
            # ISO weeks belong to their Thursday.
            grid.attach(label(str(week[4].isocalendar().week), 'week'), 0, row, 1, 1)
            for column, day in enumerate(week, 1):
                classes = []
                if day.month != self.month:
                    classes.append('other')
                elif column in (1, 7):
                    classes.append('weekend')
                if day == self.picked:
                    classes.append('picked')
                if day == self.today:
                    classes.append('today')
                grid.attach(button(str(day.day), lambda d=day: self.pick(d), *classes),
                            column, row, 1, 1)
        return grid

    def month_grid(self):
        grid = Gtk.Grid(column_spacing=4, row_spacing=4, halign=Gtk.Align.CENTER,
                        valign=Gtk.Align.CENTER)
        for index in range(12):
            current = (self.year, index + 1) == (self.today.year, self.today.month)
            classes = ['month'] + (['today'] if current else [])
            grid.attach(button(calendar.month_abbr[index + 1],
                                    lambda m=index + 1: self.pick_month(m), *classes),
                        index % 3, index // 3, 1, 1)
        return grid

    def turn(self, step):
        if self.picking_month:
            year, month = self.year + step, self.month
        else:
            year, month = divmod(self.year * 12 + self.month - 1 + step, 12)
            month += 1
        if 1 < year < 9999:
            self.year, self.month = year, month
        self.draw_calendar()

    def toggle_picker(self):
        self.picking_month = not self.picking_month
        self.draw_calendar()

    def pick_month(self, month):
        self.month, self.picking_month = month, False
        self.draw_calendar()

    def pick(self, day):
        self.picked, self.year, self.month = day, day.year, day.month
        self.draw_calendar()

    def go_today(self):
        self.picking_month = False
        self.pick(self.today)

    def on_scroll(self, _widget, event):
        if event.direction == Gdk.ScrollDirection.SMOOTH:
            self.scrolled += event.delta_y
        else:
            self.scrolled += {Gdk.ScrollDirection.UP: -1, Gdk.ScrollDirection.DOWN: 1}.get(
                event.direction, 0)
        if abs(self.scrolled) >= 1:
            self.turn(1 if self.scrolled > 0 else -1)
            self.scrolled = 0.0
        return True

    def on_key(self, widget, event):
        actions = {
            Gdk.KEY_Left: lambda: self.turn(-1), Gdk.KEY_Page_Up: lambda: self.turn(-1),
            Gdk.KEY_Right: lambda: self.turn(1), Gdk.KEY_Page_Down: lambda: self.turn(1),
            Gdk.KEY_Home: self.go_today,
        }
        if event.keyval in actions:
            actions[event.keyval]()
            return True
        return super().on_key(widget, event)


if __name__ == '__main__':
    toggle('calendar', Calendar, CSS)
