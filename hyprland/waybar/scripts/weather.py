#!/usr/bin/env python3
"""Weather cell for Waybar: conditions now, and the next thing worth knowing.

Data is wttr.in's JSON for the location given as argument, cached on disk so an
outage shows the last forecast, marked with its age, instead of nothing.
"""
import fcntl
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from urllib.parse import quote

CACHE = Path(os.environ.get('XDG_CACHE_HOME', Path.home() / '.cache')) / 'waybar-weather'
FRESH = 30 * 60        # seconds before fetching again
OLD = 3 * 3600         # seconds before the cell admits its data is old
EXPIRED = 24 * 3600    # seconds before it is not worth showing at all
LOOKAHEAD = timedelta(hours=12)
RAIN_NOTABLE = 30      # % chance worth announcing
FREEZING = 32

SUN, MOON, PARTLY, CLOUD, FOG, RAIN, STORM, SNOW = (
    '\U000f0599', '\U000f0594', '\U000f0595', '\U000f0590',
    '\U000f0591', '\U000f0597', '\U000f0593', '\U000f0598')
COLORS = {SUN: '#f9e2af', MOON: '#b4befe', PARTLY: '#cdd6f4', CLOUD: '#94a3b8',
          FOG: '#94a3b8', RAIN: '#89b4fa', STORM: '#cba6f7', SNOW: '#89dceb'}
STORM_CODES = {200, 386, 389}
SNOW_CODES = {179, 182, 185, 227, 230, 317, 320, 323, 326, 329, 332, 335, 338,
              350, 362, 365, 368, 371, 374, 377, 392, 395}
FOG_CODES = {143, 248, 260}


def fetch(location):
    url = f'https://wttr.in/{quote(location, safe=",")}?format=j1'
    with urllib.request.urlopen(url, timeout=15) as response:
        data = json.load(response)
    data['current_condition'][0], data['weather'][0]['hourly'][0]  # shape check
    return data


def load(location):
    """Return (forecast, age in seconds), fetching only when the cache is old."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / (quote(location, safe='') + '.json')

    def cached():
        try:
            return json.loads(path.read_text()), time.time() - path.stat().st_mtime
        except (OSError, ValueError):
            return None, None

    with open(CACHE / '.lock', 'w') as lock:  # one fetch for all monitors
        fcntl.flock(lock, fcntl.LOCK_EX)
        data, age = cached()
        if data and age < FRESH:
            return data, age
        # With nothing to fall back on (first login), give the network a moment.
        for attempt in range(1 if data else 4):
            if attempt:
                time.sleep(10)
            try:
                fresh = fetch(location)
            except Exception:  # offline, rate limited or an HTML error page
                continue
            tmp = path.with_suffix('.tmp')
            tmp.write_text(json.dumps(fresh))
            tmp.replace(path)
            return fresh, 0
    return data, age


def icon_for(code, night):
    if code in STORM_CODES:
        return STORM
    if code in SNOW_CODES:
        return SNOW
    if code in FOG_CODES:
        return FOG
    if code == 113:
        return MOON if night else SUN
    if code == 116:
        return PARTLY
    if code in (119, 122):
        return CLOUD
    return RAIN


def colored(icon):
    return f"<span color='{COLORS[icon]}'>{icon}</span>"


def clock(moment, minutes=False):
    return moment.strftime('%-I:%M %p' if minutes else '%-I %p')


class Forecast:
    def __init__(self, data, now):
        self.now = now
        self.current = data['current_condition'][0]
        self.days, self.slots = [], []
        for raw in data['weather']:
            date = datetime.strptime(raw['date'], '%Y-%m-%d')
            astro = raw['astronomy'][0]
            day = {'date': date, 'high': int(raw['maxtempF']), 'low': int(raw['mintempF']),
                   'sunrise': self.sun(date, astro['sunrise']),
                   'sunset': self.sun(date, astro['sunset'])}
            self.days.append(day)
            rain = 0
            for hour in raw['hourly']:
                start = date + timedelta(hours=int(hour['time']) // 100)
                chance = max(int(hour['chanceofrain']), int(hour.get('chanceofsnow', 0)))
                rain = max(rain, chance)
                night = not day['sunrise'] <= start < day['sunset']
                self.slots.append({
                    'start': start, 'temp': int(hour['tempF']), 'chance': chance,
                    'icon': icon_for(int(hour['weatherCode']), night),
                    'text': hour['weatherDesc'][0]['value'].strip()})
            day['rain'] = rain
            noon = self.slots[-4]
            day['icon'], day['text'] = noon['icon'], noon['text']
        self.days = [day for day in self.days if day['date'].date() >= now.date()]
        self.ahead = [slot for slot in self.slots
                      if slot['start'] + timedelta(hours=3) > now
                      and slot['start'] < now + LOOKAHEAD]

    @staticmethod
    def sun(date, text):
        try:
            return datetime.combine(date, datetime.strptime(text, '%I:%M %p').time())
        except ValueError:  # "No sunrise"
            return date + timedelta(hours=6 if 'rise' in text else 18)

    def next_up(self):
        """(text, notable?) for the most useful thing in the next 12 hours."""
        for slot in self.ahead:
            if slot['chance'] >= RAIN_NOTABLE:
                kind = {STORM: 'Storms', SNOW: 'Snow'}.get(slot['icon'], 'Rain')
                when = 'now' if slot['start'] <= self.now else clock(slot['start'])
                return f"{kind} {when} · {slot['chance']}%", True
        for slot in self.ahead:
            if slot['temp'] <= FREEZING and slot['start'] > self.now:
                return f"Freezing by {clock(slot['start'])} · {slot['temp']}°", True
        dry = 'Dry tonight' if self.now.hour >= 18 else 'Dry today'
        for day in self.days:
            for name in ('sunrise', 'sunset'):
                if day[name] > self.now:
                    return f'{dry} · {name} {clock(day[name], True)}', False
        return dry, False

    def tooltip(self, age):
        current = self.current
        lines = [f"<b>{escape(current['weatherDesc'][0]['value'].strip())}</b>  "
                 f"{current['temp_F']}°, feels like {current['FeelsLikeF']}°",
                 f"Wind {current['windspeedMiles']} mph {current['winddir16Point']} · "
                 f"Humidity {current['humidity']}% · UV {current['uvIndex']}"]
        if self.days:
            lines.append(f"Sunrise {clock(self.days[0]['sunrise'], True)} · "
                         f"Sunset {clock(self.days[0]['sunset'], True)}")
        if self.ahead:
            lines += ['', '<b>Next 12 hours</b>']
            for slot in self.ahead:
                when = 'Now' if slot['start'] <= self.now else clock(slot['start'])
                lines.append(self.row(when, slot['icon'], f"{slot['temp']}°",
                                      slot['chance'], slot['text']))
        if self.days:
            lines += ['', '<b>Outlook</b>']
            for day in self.days:
                when = 'Today' if day['date'].date() == self.now.date() else day['date'].strftime('%a')
                lines.append(self.row(when, day['icon'], f"{day['high']}°/{day['low']}°",
                                      day['rain'], day['text']))
        lines += ['', f'Updated {describe_age(age)}']
        return '\n'.join(lines)

    @staticmethod
    def row(when, icon, temps, chance, text):
        rain = f'{chance}%'
        style = "color='#89b4fa'" if chance >= RAIN_NOTABLE else "alpha='60%'"
        return (f"<span font_family='monospace'>{when:<6}{colored(icon)} {temps:>8}  "
                f"<span {style}>{rain:>4}</span></span>  {escape(text)}")


def describe_age(age):
    minutes = int(age // 60)
    if minutes < 1:
        return 'just now'
    return f'{minutes} min ago' if minutes < 60 else f'{minutes // 60}h ago'


def render(data, age, now):
    forecast = Forecast(data, now)
    current = forecast.current
    day = forecast.days[0] if forecast.days else None
    night = bool(day) and not day['sunrise'] <= now < day['sunset']
    icon = icon_for(int(current['weatherCode']), night)
    text, notable = forecast.next_up()
    style = "color='#89b4fa'" if notable else "alpha='60%'"
    if age > OLD:
        text, style = f'Forecast from {describe_age(age)}', "color='#f9e2af'"
    span = f"  <span size='9000' alpha='60%' weight='normal'>{day['high']}° / {day['low']}°</span>" if day else ''
    rain = max((slot['chance'] for slot in forecast.ahead), default=0)
    return {
        'text': f"<span size='10500'>{colored(icon)}  {current['temp_F']}°{span}</span>\n"
                f"<span size='8500' weight='normal' {style}>{escape(text)}</span>",
        'tooltip': forecast.tooltip(age),
        'class': ['rain', f'p{min(100, rain) // 2 * 2}'],
    }


def main():
    data, age = load(sys.argv[1])
    if data and age < EXPIRED:  # printing nothing hides the cell
        print(json.dumps(render(data, age, datetime.now())))


if __name__ == '__main__':
    main()
