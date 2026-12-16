#!/usr/bin/env python3
"""Tailscale cell for Waybar, and the state shared with exit-node-popup.py."""
import json
import subprocess
from html import escape

DIRECT, EXIT, OFF = '\U000f0317', '\U000f0582', '\U000f0319'
GREEN, PURPLE, RED = '#a6e3a1', '#cba6f7', '#f38ba8'


def tailscale(*args, timeout=20):
    return subprocess.run(['tailscale', *args], capture_output=True, text=True,
                          timeout=timeout, check=True).stdout


def short_name(peer):
    """The name in the admin console, which can differ from the hostname."""
    return peer.get('DNSName', '').split('.')[0] or peer.get('HostName', 'unknown')


class Tailnet:
    """Current state. Raises SubprocessError, OSError or ValueError if unreadable."""

    def __init__(self):
        status = json.loads(tailscale('status', '--json', timeout=5))
        prefs = json.loads(tailscale('debug', 'prefs', timeout=5))
        self.running = status.get('BackendState') == 'Running'
        self.state = status.get('BackendState', 'Unknown')
        self.address = ((status.get('Self') or {}).get('TailscaleIPs') or [''])[0]
        self.lan_access = bool(prefs.get('ExitNodeAllowLANAccess'))
        peers = list((status.get('Peer') or {}).values())
        self.total = len(peers)
        self.online = sum(bool(peer.get('Online')) for peer in peers)
        self.exits = sorted(
            ({'name': short_name(peer), 'ip': peer['TailscaleIPs'][0],
              'online': bool(peer.get('Online')), 'current': bool(peer.get('ExitNode'))}
             for peer in peers if peer.get('ExitNodeOption') and peer.get('TailscaleIPs')),
            key=lambda node: node['name'])
        self.exit = next((node for node in self.exits if node['current']), None)
        # Chosen but missing from the list: removed, or no longer an exit node.
        if not self.exit and (prefs.get('ExitNodeID') or prefs.get('ExitNodeIP')):
            self.exit = {'name': 'Unknown node', 'ip': '', 'online': False, 'current': True}


def cell(icon, color, title, below, tooltip, state):
    return {
        'text': f"<span font_features='tnum=1'><span size='10500'><span color='{color}'>{icon}"
                f"</span>  {escape(title)}</span>\n{below}</span>",
        'tooltip': '\n'.join(tooltip),
        'class': state,
    }


def small(text, style="alpha='60%'"):
    return f"<span size='8500' weight='normal' {style}>{escape(text)}</span>"


def render(net):
    if net is None or not net.running:
        state = net.state if net else 'not responding'
        return cell(OFF, '#6c7086', 'Off', small('Tailscale'), [f'Tailscale: {escape(state)}'], 'off')
    tooltip = ['<b>Tailscale</b>', f'This machine: {net.address}',
               f'{net.online} of {net.total} devices online']
    if net.exit is None:
        tooltip += ['Exit node: none', '', 'Click: choose an exit node']
        return cell(DIRECT, GREEN, 'Direct', small(f'{net.online} online'), tooltip, 'direct')
    tooltip += [f"Exit node: {escape(net.exit['name'])}",
                'Local network: ' + ('reachable' if net.lan_access else 'blocked'),
                '', 'Click: change exit node']
    if not net.exit['online']:
        return cell(EXIT, RED, net.exit['name'], small('exit node offline', f"color='{RED}'"),
                    tooltip, 'broken')
    return cell(EXIT, PURPLE, net.exit['name'], small('exit node'), tooltip, 'exit')


def main():
    try:
        net = Tailnet()
    except (subprocess.SubprocessError, OSError, ValueError):
        net = None
    print(json.dumps(render(net)))


if __name__ == '__main__':
    main()
