#!/usr/bin/env python3
"""Watch AI model releases and surface only the few that matter.

Proven, judged once when a model first has a score, against everything before it:
  Frontier: a new best score, or close to it, or a newcomer near the top of Arena.
  Cheap:    near-frontier at a low price, clearly beating anything that cheap.
  Local:    a new best among open models small enough to run at home.
  Everyday: the cheapest model that clears the everyday bar, which trails the
            frontier by a few months. Everything above it counts as good enough.
Just dropped: new models from the labs in models.toml, before any scores.

Only what could change which model you use pops up as a notification: a new everyday
pick, a local model that clears the bar, or one that beats a model you marked as
"using". The rest lights the icon in the bar and waits on the page.

Models, prices and the Artificial Analysis index come from OpenRouter, ranks from
the Arena dataset on Hugging Face, buzz from Hacker News. This is also the Waybar
cell: it prints an icon while there is unread news, and nothing otherwise. The
full page is modelboard.py, which opens on workspace 4.
"""
import fcntl
import json
import os
import re
import subprocess
import time
import tomllib
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import escape, unescape
from pathlib import Path
from statistics import median, pstdev

# What counts as news
FRONTIER_GAP = 3        # points behind the best that still count as frontier
CHEAP_PRICE = 2.0       # $ per million tokens, blended 3 input : 1 output
CHEAP_SCORE = 0.6       # share of the best score a cheap model must reach
CHEAP_MARGIN = 2        # points it must beat everything at its price by
LOCAL_SIZE = 40         # billions of parameters; about 4-bit on a 24 GB GPU
ARENA_TOP = 3

# What the page can rank by: title, Arena dataset and category
RANKINGS = {
    'webdev': ('Code Arena', 'webdev', 'overall'),
    'agent': ('Agent tasks', 'agent', 'overall'),
    'coding': ('Coding chat', 'text', 'coding'),
    'text': ('General chat', 'text', 'overall'),
    'writing': ('Creative writing', 'text', 'creative_writing'),
    'math': ('Math', 'text', 'math'),
    'vision': ('Vision', 'vision', 'overall'),
    'index': ('Intelligence index', None, None)}  # Artificial Analysis, via OpenRouter
ALERT_RANKINGS = ('webdev', 'agent', 'text')      # newcomers at their top are news

NEWS_FEEDS = {'Simon Willison': 'https://simonwillison.net/tags/llm-release.atom',
              'AINews': 'https://www.latent.space/feed'}
NEWS_WORDS = re.compile(r'\b(GPT|Claude|Gemini|Gemma|Qwen|DeepSeek|GLM|Kimi|MiniMax|Mistral|Grok|Llama'
                        r'|open[- ]weights?|LLMs?)(?![a-z])', re.I)
NEWS_POINTS = 200
DROP_DAYS = 30
BUZZ_DAYS = 10          # how long a release's discussion keeps being looked up

LAG = 4                 # months the everyday bar trails the frontier
SLACK = 0.25            # how far under the bar still counts, in spreads of the top 40

CHECK_EVERY = 3600
UNREAD_AT_START = 14 * 86400   # first run replays history; only this much is news
KEEP_EVENTS = 60
SETTINGS = Path(__file__).resolve().parent.parent / 'models.toml'
STATE = Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state')) / 'modelwatch'
ICON = '\U000f06a9'
DAY = 86400
LANES = {'frontier': ('Frontier', '#cba6f7'), 'cheap': ('Cheap', '#a6e3a1'),
         'local': ('Local', '#fab387'), 'everyday': ('Everyday', '#94e2d5'),
         'home': ('At home', '#fab387'), 'yours': ('Beats yours', '#89dceb'),
         'new': ('New', '#89b4fa')}
LOUD = {'everyday', 'home', 'yours'}


# --- Sources ------------------------------------------------------------------

def get(url, parse=json.load):
    request = urllib.request.Request(url, headers={'User-Agent': 'modelwatch/1.0'})
    for last in (False, True):  # a slow first answer is often quick the second time
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return parse(response)
        except TimeoutError:
            if last:
                raise


def timestamp(text):
    return datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp()


def key(name):
    """Comparable name: no vendor, effort level, year or punctuation."""
    name = re.sub(r'\(.*?\)', '', name.split(': ', 1)[-1])
    return re.sub(r'20\d\d(?=\d{4}$)', '', re.sub(r'[^a-z0-9]', '', name.lower()))


def fetch_models():
    """Every text model on OpenRouter, oldest first. Score is None until rated."""
    models = []
    for entry in get('https://openrouter.ai/api/v1/models')['data']:
        outputs = (entry.get('architecture') or {}).get('output_modalities') or ['text']
        # ":free" and ":batch" are variants, "~" marks aliases.
        if ':' in entry['id'] or entry['id'].startswith('~') or 'text' not in outputs:
            continue
        if 'audio' in outputs and not float((entry.get('pricing') or {}).get('completion') or 0):  # music
            continue
        bench = (entry.get('benchmarks') or {}).get('artificial_analysis') or {}
        pricing = entry.get('pricing') or {}
        prompt, completion = (float(pricing.get(part) or 0) for part in ('prompt', 'completion'))
        maker, _, name = entry['name'].rpartition(': ')
        models.append({
            'id': entry['id'], 'key': key(name), 'name': name,
            'maker': maker or entry['id'].split('/')[0], 'score': bench.get('intelligence_index'),
            'context': entry.get('context_length') or 0,
            # Negative means "varies" and zero means a free preview: not a price.
            'price': (3 * prompt + completion) / 4 * 1e6 if prompt >= 0 and completion > 0 else None,
            'released': entry['created'], 'weights': entry.get('hugging_face_id') or None})
    if not any(model['score'] is not None for model in models):
        raise ValueError('no scored models in the answer')
    return sorted(models, key=lambda model: model['released'])


ARENA = 'lmarena-ai/leaderboard-dataset'


def fetch_arena_version():
    return get(f'https://huggingface.co/api/datasets/{ARENA}')['sha']


def fetch_ranking(ranking):
    """Arena rows, best first, each model once at its best effort level."""
    _, config, category = RANKINGS[ranking]
    rows, total = [], 1
    while len(rows) < total:
        query = urllib.parse.urlencode({
            'dataset': ARENA, 'config': config, 'split': 'latest', 'orderby': '"rank"',
            'where': f"\"category\"='{category}'", 'length': 100, 'offset': len(rows)})
        page = get(f'https://datasets-server.huggingface.co/filter?{query}')
        if not page['rows']:
            break
        total = page['num_rows_total']
        rows += [row['row'] for row in page['rows']]
    seen, ranks = set(), []
    for row in sorted(rows, key=lambda row: row['rank']):
        if key(row['model_name']) in seen:
            continue
        seen.add(key(row['model_name']))
        ranks.append({
            'key': key(row['model_name']), 'name': re.sub(r'\s*\(.*?\)', '', row['model_name']),
            'maker': row['organization'] or '',
            'open': 'proprietary' not in (row['license'] or 'proprietary').lower(),
            # Agent has a success score and a cost; the others an Elo-style rating.
            'value': row['rating'] if 'rating' in row else 100 * row['score'],
            'cost': row.get('cost_per_task_p50')})
    if not ranks:
        raise ValueError(f'no rows for {ranking}')
    return ranks


def fetch_repos(account):
    """A lab's newest language models on Hugging Face, without repackaged copies."""
    query = urllib.parse.urlencode({'author': account, 'sort': 'createdAt', 'direction': -1, 'limit': 15})
    kinds = (None, 'text-generation', 'image-text-to-text', 'any-to-any')
    return [{'weights': repo['id'], 'released': timestamp(repo['createdAt']),
             'name': repo['id'].split('/')[1].replace('-', ' ')}
            for repo in get(f'https://huggingface.co/api/models?{query}')
            if repo.get('pipeline_tag') in kinds
            and not re.search(r'[-_](FP\d+|BF16|NVFP4|GGUF|GPTQ|AWQ|MLX|Int\d|\dbit)\b', repo['id'], re.I)]


def search_hacker_news(text, since, points=0):
    query = urllib.parse.urlencode({
        'tags': 'story', 'query': text, 'restrictSearchableAttributes': 'title', 'hitsPerPage': 50,
        'typoTolerance': 'false', 'numericFilters': f'created_at_i>{int(since)},points>{points}'})
    return [{'source': 'Hacker News', 'title': hit['title'], 'points': hit['points'],
             'comments': hit.get('num_comments') or 0, 'time': hit['created_at_i'],
             'url': f"https://news.ycombinator.com/item?id={hit['objectID']}"}
            for hit in get(f'https://hn.algolia.com/api/v1/search_by_date?{query}')['hits']]


def fetch_stories():
    """Well-discussed Hacker News stories about language models."""
    words = ('GPT', 'Claude', 'Gemini', 'Qwen', 'DeepSeek', 'open-weight', 'LLM')
    found = {}
    for word in words:
        for story in search_hacker_news(word, time.time() - 14 * DAY, NEWS_POINTS):
            if NEWS_WORDS.search(story['title']):
                found[story['url']] = story
    return list(found.values())


def fetch_feed(source):
    """Entries of an RSS or Atom feed."""
    text = get(NEWS_FEEDS[source], lambda response: response.read().decode('utf-8', 'replace'))
    entries = []
    for item in re.findall(r'<(?:item|entry)\b.*?</(?:item|entry)>', text, re.S):
        title = re.search(r'<title[^>]*>(.*?)</title>', item, re.S)
        link = re.search(r'<link[^>]*href="([^"]+)"', item) or re.search(r'<link>(.*?)</link>', item, re.S)
        date = re.search(r'<(?:pubDate|published)>(.*?)<', item)
        if not (title and link and date):
            continue
        title = unescape(re.sub(r'<!\[CDATA\[|\]\]>', '', title[1])).strip()
        if source == 'AINews':  # the same feed carries podcasts
            if not title.startswith('[AINews]'):
                continue
            title = title.removeprefix('[AINews]').strip()
        when = date[1].strip()
        entries.append({'source': source, 'title': title, 'url': unescape(link[1]).strip(),
                        'time': timestamp(when) if when[0].isdigit() else parsedate_to_datetime(when).timestamp()})
    if not entries:
        raise ValueError(f'no entries from {source}')
    return entries


def model_size(weights, sizes):
    """Billions of parameters, remembered in sizes. None if unknown for now."""
    if weights not in sizes:
        # The name is the better source: quantised files miscount parameters.
        named = re.search(r'(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)B(?![A-Za-z])', weights)
        if named:
            sizes[weights] = float(named[1])
        else:
            try:
                info = get(f'https://huggingface.co/api/models/{urllib.parse.quote(weights)}')
            except (OSError, ValueError):
                return None  # ask again next time
            sizes[weights] = ((info.get('safetensors') or {}).get('total') or 0) / 1e9
    return sizes[weights] or None


# --- Judging ------------------------------------------------------------------

def is_local(model, sizes):
    size = model['weights'] and model_size(model['weights'], sizes)
    return bool(size) and size <= LOCAL_SIZE


def price_text(price):
    return f'${price:.2f}/M'


def judge(model, earlier, sizes):
    """{lane: reason} for each way this model is news."""
    reasons, score = {}, model['score']
    best = max(earlier, key=lambda other: other['score'], default=None)
    if best is None:
        return reasons
    gap = best['score'] - score
    if gap <= 0:
        reasons['frontier'] = (f"Scores {score:g}, the new best. {best['name']} had {best['score']:g}."
                               if gap else f"Scores {score:g}, level with {best['name']} at the top.")
    elif gap <= FRONTIER_GAP:
        points = 'point' if gap == 1 else 'points'
        reasons['frontier'] = f"Scores {score:g}, {gap:g} {points} behind {best['name']}."

    price = model['price']
    if price and price <= CHEAP_PRICE and score >= CHEAP_SCORE * max(best['score'], score):
        rival = max((other['score'] for other in earlier
                     if other['price'] and other['price'] <= price * 1.1), default=0)
        if score >= rival + CHEAP_MARGIN:
            reasons['cheap'] = (f'Scores {score:g} at {price_text(price)}. '
                                f'The best at that price was {rival:g}.')

    if is_local(model, sizes):
        rival = max((other['score'] for other in earlier if is_local(other, sizes)), default=0)
        if score > rival:
            reasons['local'] = (f"{sizes[model['weights']]:g}B and open, scores {score:g}. "
                                f'The best that size was {rival:g}.')
    return reasons


def update(state):
    """Fetch everything, judge what is new, and return the new events."""
    catalog = fetch_models()
    labs = settings()['labs']
    first_run, now = not state.get('judged'), time.time()
    sizes, failed = state.setdefault('sizes', {}), set()

    with ThreadPoolExecutor(6) as pool:  # fills sizes for the lookups below
        list(pool.map(lambda weights: model_size(weights, sizes),
                      {model['weights'] for model in catalog if model['weights']}))

        def attempt(source, fetch, *arguments):
            def run():
                try:
                    return fetch(*arguments)
                except Exception:  # one broken source must not stop the others
                    failed.add(source)
            return pool.submit(run)

        version = attempt('Arena', fetch_arena_version).result()
        rankings, versions = state.setdefault('rankings', {}), state.setdefault('versions', {})
        jobs = {ranking: attempt('Arena', fetch_ranking, ranking)
                for ranking, (_, config, _) in RANKINGS.items()
                if config and version and versions.get(ranking) != version}
        for ranking, job in jobs.items():
            if job.result():  # otherwise keep the last one and try again next time
                rankings[ranking], versions[ranking] = job.result(), version

        repos = {lab: attempt('Hugging Face', fetch_repos, names['huggingface'])
                 for lab, names in labs.items() if names.get('huggingface')}
        drops = find_drops(catalog, labs, {lab: job.result() or [] for lab, job in repos.items()},
                           state.get('drops', []), now)
        recent = [drop for drop in drops if drop['stories'] is None or now - drop['released'] < BUZZ_DAYS * DAY]
        talk = [attempt('Hacker News', search_hacker_news, drop['name'], drop['released'] - 3 * DAY)
                for drop in recent]
        for drop, job in zip(recent, talk):
            stories = [story for story in job.result() or [] if drop['key'] in key(story['title'])]
            if stories or drop['stories'] is None and job.result() is not None:
                drop['stories'] = sorted(stories, key=lambda story: -story['points'])[:5]

        feeds = {source: attempt(source, fetch_feed, source) for source in NEWS_FEEDS}
        feeds['Hacker News'] = attempt('Hacker News', fetch_stories)
        news = {source: job.result() for source, job in feeds.items()}
        old = state.get('news', [])
        state['news'] = sorted(
            (item for source, items in news.items()
             for item in (items if items is not None else [i for i in old if i['source'] == source])
             if now - item['time'] < DROP_DAYS * DAY), key=lambda item: -item['time'])

    events = state.setdefault('events', [])
    fresh = judge_new(state, [model for model in catalog if model['score'] is not None], first_run, now)
    fresh += arena_newcomers(state, catalog, events + fresh, now)
    fresh += announce(state, drops, now)

    for model in catalog:
        model['size'] = (model['weights'] and model_size(model['weights'], sizes)) or None
    state['models'], state['drops'] = catalog, drops
    fresh += merged(everyday_change(state, now) + home_change(state, now) + yours_change(state, now))
    state['events'] = sorted(events + fresh, key=lambda event: -event['seen'])[:KEEP_EVENTS]
    state['checked'], state['failed'] = now, sorted(failed)
    return [] if first_run else fresh


def judge_new(state, models, first_run, now):
    """Events for models that got their first score."""
    judged, fresh = set(state.setdefault('judged', [])), []
    pool = [model for model in models if model['id'] in judged]
    for model in models:
        if model['id'] in judged:
            continue
        reasons = judge(model, pool, state['sizes'])
        pool.append(model)
        judged.add(model['id'])
        if reasons:
            fresh.append({'id': model['id'], 'name': model['name'], 'reasons': reasons,
                          'released': model['released'],
                          'seen': model['released'] if first_run else now,
                          'read': first_run and now - model['released'] > UNREAD_AT_START})
    state['judged'] = sorted(judged)
    return fresh


def arena_newcomers(state, catalog, events, now):
    """Events for models new to the top of an Arena ranking."""
    known, ready, fresh = set(state.get('arena_known', [])), state.get('arena_ready'), []
    covered = {key(event['name']) for event in events if set(event['reasons']) != {'new'}}
    ids = {model['key']: model['id'] for model in catalog}
    for ranking in ALERT_RANKINGS:
        for rank, row in enumerate(state['rankings'].get(ranking, [])[:ARENA_TOP], 1):
            if row['key'] not in known | covered and ready:
                covered.add(row['key'])
                fresh.append({'id': ids.get(row['key']), 'name': row['name'], 'released': now,
                              'seen': now, 'read': False, 'reasons': {
                                  'frontier': f'New at #{rank} in {RANKINGS[ranking][0]}.'}})
            known.add(row['key'])
    state['arena_known'] = sorted(known)
    state['arena_ready'] = ready or all(ranking in state['rankings'] for ranking in ALERT_RANKINGS)
    return fresh


def find_drops(catalog, labs, repos, old, now):
    """New models from the followed labs, newest first."""
    drops, before = {}, {drop['key']: drop for drop in old}
    makers = {names['openrouter']: lab for lab, names in labs.items()}

    def add(lab, model):
        if now - model['released'] < DROP_DAYS * DAY:
            drops[model['key']] = {**model, 'lab': lab,
                                   'stories': before.get(model['key'], {}).get('stories')}  # None: not looked up
    for model in catalog:
        if lab := makers.get(model['id'].split('/')[0]):
            add(lab, {name: model[name] for name in ('id', 'key', 'name', 'price', 'released', 'weights')})
    listed = {(model['weights'] or '').lower() for model in catalog} | {model['key'] for model in catalog}
    for lab, found in repos.items():
        for repo in found:
            if repo['weights'].lower() not in listed and key(repo['name']) not in listed:
                add(lab, {**repo, 'id': None, 'key': key(repo['name']), 'price': None})
    for name, drop in before.items():  # a source that failed must not lose releases
        if name not in drops and now - drop['released'] < DROP_DAYS * DAY and drop['lab'] in labs:
            drops[name] = drop
    return sorted(drops.values(), key=lambda drop: -drop['released'])


def announce(state, drops, now):
    """Events for releases that people are talking about."""
    wanted, fresh = settings().get('hacker_news_points', 200), []
    first, announced = 'announced' not in state, set(state.get('announced', []))
    for drop in drops:
        if drop['key'] in announced or not drop['stories'] or drop['stories'][0]['points'] < wanted:
            continue
        announced.add(drop['key'])
        if not first:
            cost = f", {price_text(drop['price'])}" if drop['price'] else ''
            fresh.append({'id': drop['id'], 'name': drop['name'], 'released': drop['released'],
                          'seen': now, 'read': False, 'reasons': {
                              'new': f"Just out from {drop['lab']}{cost}. "
                                     f"{drop['stories'][0]['points']} points on Hacker News."}})
    state['announced'] = sorted(announced)
    return fresh


def everyday_change(state, now):
    """An event when a cheaper model takes over as the everyday pick."""
    mine = load_mine()
    ranking = mine['ranking']
    rows = ranked(state, ranking)
    bar = everyday_bar(rows, mine)
    good = everyday(rows, bar)
    if not good:
        return []
    pick, basis = good[0], [ranking, mine['bar'], mine['lag']]
    before = state.get('everyday') or {}
    told = before.get('told', []) if before.get('basis') == basis else []
    state['everyday'] = {'basis': basis, 'key': pick['key'], 'task': pick['task'],
                         'told': sorted({*told, pick['key']})}
    # A higher bar can make the pick dearer, and another ranking another pick: not news.
    # Prices wobble, so a model that was the pick before is not news again either.
    if before.get('basis') != basis or pick['key'] in told or pick['task'] >= before['task'] * 0.9:
        return []
    return [{'id': pick['id'], 'name': pick['name'], 'released': pick['released'] or now, 'seen': now,
             'read': False, 'reasons': {'everyday': (
                 f"The cheapest that keeps up with {bar['name']} in {RANKINGS[ranking][0]}: "
                 f"{task_text(pick)} a task, was ${before['task']:.2f}.")}}]


def newcomers(state, slot, basis, keys):
    """Keys not seen in this slot before. A new slot or basis starts silently."""
    slots = state.setdefault('seen_keys', {})
    before = slots.get(slot)
    known = before['keys'] if before and before['basis'] == basis else None
    slots[slot] = {'basis': basis, 'keys': sorted({*(known or []), *keys})}
    return [] if known is None else [name for name in keys if name not in known]


def change(row, now, lane, reason):
    return {'id': row['id'], 'name': row['name'], 'released': row['released'] or now, 'seen': now,
            'read': False, 'reasons': {lane: reason}}


def home_change(state, now):
    """Events for local models that start to clear the everyday bar."""
    mine, found = load_mine(), {}
    for ranking in dict.fromkeys((mine['ranking'], 'webdev', 'agent')):
        rows = ranked(state, ranking)
        bar = everyday_bar(rows, mine)
        good = {row['key']: row for row in rows if 'local' in row['lanes'] and row['value'] >= bar['floor']}
        for name in newcomers(state, f'home {ranking}', [mine['bar'], mine['lag']], list(good)):
            found.setdefault(name, (good[name], []))[1].append(
                f"{bar['name']} in {RANKINGS[ranking][0]}")
    return [change(row, now, 'home', f"{row['size']:.0f}B and open, and it keeps up with {' and '.join(bars)}.")
            for row, bars in found.values()]


def yours_change(state, now):
    """Events for models that are at least as good as one in use, for less."""
    mine, events = load_mine(), []
    rows = ranked(state, mine['ranking'])
    for yours in rows:
        if mine['models'].get(yours['key'], {}).get('mark') != 'using' or not yours['task']:
            continue
        better = {row['key']: row for row in rows if row['task'] and row['value'] >= yours['value']
                  and row['task'] <= yours['task'] * 0.9}
        for name in newcomers(state, f"yours {yours['key']}", mine['ranking'], list(better)):
            events.append(change(better[name], now, 'yours', (
                f"At least as good as your {yours['name']} in {RANKINGS[mine['ranking']][0]}, for "
                f"{task_text(better[name])} a task instead of {task_text(yours)}.")))
    return events


def merged(events):
    """One event per model, with all its reasons."""
    found = {}
    for event in events:
        reasons = found.setdefault(event['name'], {**event, 'reasons': {}})['reasons']
        for lane, reason in event['reasons'].items():
            reasons[lane] = f'{reasons[lane]} {reason}' if lane in reasons else reason
    return list(found.values())


def settings():
    return tomllib.loads(SETTINGS.read_text())


# --- Views for the page -------------------------------------------------------

def load_mine():
    """The user's marks, notes, ranking and everyday bar, kept out of the dotfiles."""
    try:
        data = json.loads((STATE / 'mine.json').read_text())
    except (OSError, ValueError):
        data = {}
    ranking = data.get('ranking')
    return {'ranking': ranking if ranking in RANKINGS else 'webdev', 'models': data.get('models', {}),
            'bar': data.get('bar'), 'lag': data.get('lag', LAG)}


def everyday_bar(rows, mine):
    """What is good enough: a chosen model, or the best one from some months ago."""
    if not rows:
        return None
    chosen = next((row for row in rows if row['key'] == mine['bar']), None)
    cutoff = time.time() - mine['lag'] * 365 / 12 * DAY
    old = [row for row in rows if row['released'] and row['released'] < cutoff]
    row = chosen or max(old, key=lambda row: row['value'], default=rows[-1])
    slack = SLACK * pstdev(row['value'] for row in rows[:40])
    return {'key': row['key'], 'name': row['name'], 'value': row['value'], 'task': row['task'],
            'floor': row['value'] - slack, 'chosen': bool(chosen)}


def everyday(rows, bar):
    """The models that clear the bar, cheapest first."""
    return sorted((row for row in rows if bar and row['task'] and row['value'] >= bar['floor']),
                  key=lambda row: (row['task'], -row['value']))


def task_costs(state):
    """({key: measured cost of a typical agent task}, estimator for the others)."""
    vendors = {model['key']: model['id'].split('/')[0] for model in state.get('models', [])}
    prices = {model['key']: model['price'] for model in state.get('models', [])}
    measured = {row['key']: row['cost'] for row in state.get('rankings', {}).get('agent', []) if row['cost']}
    ratios = {}
    for name, cost in measured.items():
        if prices.get(name):
            ratios.setdefault(vendors[name], []).append(cost / prices[name])
    usual = median(ratio for found in ratios.values() for ratio in found) if ratios else None

    def estimate(name):
        """From the list price, and how much models of that maker tend to use."""
        if not usual or not prices.get(name):
            return None
        return prices[name] * median(ratios.get(vendors[name], [usual]))
    return measured, estimate


def task_text(row):
    return f"{'~' if row['estimated'] else ''}${row['task']:.2f}" if row['task'] else '–'


def ranked(state, ranking):
    """Rows of a ranking joined with price, size and release date, best first."""
    catalog = {model['key']: model for model in state.get('models', [])}
    if ranking == 'index':
        rows = sorted(({**model, 'value': model['score'], 'open': bool(model['weights']), 'cost': None}
                       for model in catalog.values() if model['score'] is not None),
                      key=lambda row: (-row['value'], row['price'] or 1e9))
    else:
        blank = dict.fromkeys(('id', 'price', 'released', 'weights', 'size', 'context'))
        rows = [{**blank, **catalog.get(row['key'], {}), **row}
                for row in state.get('rankings', {}).get(ranking, [])]
    measured, estimate = task_costs(state)
    result = []
    for rank, row in enumerate(rows, 1):
        named = re.search(r'(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)b(?![A-Za-z])', row['name'], re.I)
        size = row['size'] or (float(named[1]) if named else None)
        lanes = ['frontier']
        if row['price'] and row['price'] <= CHEAP_PRICE:
            lanes.append('cheap')
        if row['open'] and size and size <= LOCAL_SIZE:
            lanes.append('local')
        task = measured.get(row['key'])
        result.append({**row, 'rank': rank, 'size': size, 'lanes': lanes,
                       'task': task or estimate(row['key']), 'estimated': not task})
    return result


# --- State, notification and the cell -----------------------------------------

class locked_state:
    """The saved state, held under a lock and written back on a clean exit."""

    def __enter__(self):
        STATE.mkdir(parents=True, exist_ok=True)
        self.lock = open(STATE / '.lock', 'w')
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        try:
            self.state = json.loads((STATE / 'state.json').read_text())
        except (OSError, ValueError):
            self.state = {}
        return self.state

    def __exit__(self, error, *_):
        if error is None:
            tmp = STATE / 'state.tmp'
            tmp.write_text(json.dumps(self.state, indent=1))
            tmp.replace(STATE / 'state.json')
        self.lock.close()


def refresh_waybar():
    subprocess.run(['pkill', '-RTMIN+12', '-x', 'waybar'], check=False)


def notify(events):
    """Pop up what could change which model the user picks."""
    for event in [event for event in events if LOUD & set(event['reasons'])][:3]:
        lanes = ' + '.join(LANES[lane][0] for lane in event['reasons'])
        try:
            subprocess.run(['notify-send', '-a', 'Model watch', f"{lanes}: {event['name']}",
                            escape(' '.join(event['reasons'].values()))], check=False, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return


def check(state, force=False):
    """Update if it is time to. Failures are retried at the next call."""
    if not force and 'rankings' in state and time.time() - state.get('checked', 0) < CHECK_EVERY:
        return []
    before = json.dumps(state)
    try:
        return update(state)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        state.clear()
        state.update(json.loads(before))  # never keep a half-finished update
        return []


def cell(state):
    unread = [event for event in state.get('events', []) if not event['read']]
    if not unread:
        return None
    lane = next(lane for lane in LANES if lane in unread[0]['reasons'])
    lines = ['<b>New models</b>']
    for event in unread:
        for name, reason in event['reasons'].items():
            title, color = LANES[name]
            lines.append(f"<span color='{color}'>{title}</span>  <b>{escape(event['name'])}</b>\n"
                         f"<span alpha='60%'>{escape(reason)}</span>")
    return {'text': f"<span color='{LANES[lane][1]}'><span size='14000'>{ICON}</span></span>",
            'tooltip': '\n'.join(lines)}


def main():
    with locked_state() as state:
        fresh = check(state)
        output = cell(state)
    if fresh:
        notify(fresh)
        refresh_waybar()  # the other monitor
    if output:
        print(json.dumps(output))


if __name__ == '__main__':
    main()
