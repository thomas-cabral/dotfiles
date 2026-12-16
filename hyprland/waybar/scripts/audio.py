"""Read and change PulseAudio/PipeWire state through pactl."""
import json
import os
import re
import subprocess

HEADPHONES, MONITOR, SPEAKER = '\U000f02cb', '\U000f0379', '\U000f04c3'
MUTED, VOLUME, MIC, MIC_MUTED = '\U000f075f', '\U000f057e', '\U000f036c', '\U000f036d'
ENV = {**os.environ, 'LC_ALL': 'C.UTF-8'}
STEP = 5
# Our own pactl calls raise "client" events, so listen only for these.
EVENTS = re.compile(r" on (sink|sink-input|source|server|card)( |$)")


def pactl(*args):
    return subprocess.run(['pactl', *map(str, args)], capture_output=True, text=True,
                          env=ENV, timeout=5, check=True).stdout


def listing(kind):
    return json.loads(pactl('-f', 'json', 'list', kind) or '[]')


def subscribe():
    return subprocess.Popen(['pactl', 'subscribe'], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, env=ENV)


def percent(item):
    return max((int(channel['value_percent'].rstrip('% ')) for channel in item['volume'].values()),
               default=0)


def describe(sink):
    """(icon, short name) for an output."""
    name, text = sink['name'].lower(), sink['description']
    model = re.search(r'\[(.+)\]', text)  # HDMI outputs carry the monitor's name
    if 'hdmi' in name or 'displayport' in name:
        return MONITOR, model[1] if model else 'Monitor'
    if 'iec958' in name:
        return SPEAKER, 'Optical'
    short = re.sub(r' (Headphones|Speakers?|Analog Stereo|Digital Stereo.*)$', '', text)
    personal = 'headphone' in f"{name} {sink.get('active_port') or ''}".lower() or 'headset' in name
    return HEADPHONES if personal else SPEAKER, short


class Audio:
    def __init__(self):
        self.sinks = listing('sinks')
        default = pactl('get-default-sink').strip()
        self.sink = next((sink for sink in self.sinks if sink['name'] == default), None)
        self.apps = listing('sink-inputs')

    @staticmethod
    def microphone():
        mics = [source for source in listing('sources') if not source['name'].endswith('.monitor')]
        default = pactl('get-default-source').strip()
        return next((mic for mic in mics if mic['name'] == default), mics[0] if mics else None)


def change(sink, step):
    """Step an output's volume, never raising it past 100%."""
    level = percent(sink)
    if step > 0 and level + step > 100:
        if level < 100:
            pactl('set-sink-volume', sink['name'], '100%')
    else:
        pactl('set-sink-volume', sink['name'], f'{step:+d}%')


def use_output(name):
    """Make an output the default and bring everything playing along."""
    pactl('set-default-sink', name)
    for app in listing('sink-inputs'):
        try:
            pactl('move-sink-input', app['index'], name)
        except subprocess.CalledProcessError:
            pass  # stream ended, or it refuses to be moved


def next_output(audio):
    names = [sink['name'] for sink in audio.sinks]
    if len(names) > 1:
        current = names.index(audio.sink['name']) if audio.sink else -1
        use_output(names[(current + 1) % len(names)])
