#!/usr/bin/env python3
import argparse
import logging
import sys
import signal
import gi
import json
gi.require_version('Playerctl', '2.0')
from gi.repository import Playerctl, GLib

logger = logging.getLogger(__name__)


def write_output(text, player):
    logger.info('Writing output')

    output = {'text': text,
              'class': 'custom-' + player.props.player_name,
              'alt': player.props.player_name}

    sys.stdout.write(json.dumps(output) + '\n')
    sys.stdout.flush()


def on_play(player, status, manager):
    logger.info('Received new playback status')
    on_metadata(player, player.props.metadata, manager)


def build_track_info(player):
    metadata = player.props.metadata
    if player.props.player_name == 'spotify' and \
            'mpris:trackid' in metadata.keys() and \
            ':ad:' in metadata['mpris:trackid']:
        return 'AD PLAYING'
    artist = player.get_artist() or ''
    title = player.get_title() or ''
    if artist and title:
        return '{artist} - {title}'.format(artist=artist, title=title)
    return title


def find_best_player(manager):
    paused = None
    any_match = None
    for p in manager.props.players:
        if not player_matches(p.props.player_name, selected_player_global):
            continue
        info = build_track_info(p)
        if not info:
            continue
        any_match = p
        status = p.props.status
        if status == 'Playing':
            return p
        if paused is None and status == 'Paused':
            paused = p
    return paused or any_match


def on_metadata(player, metadata, manager):
    logger.info('Received new metadata')
    best = find_best_player(manager) or player
    track_info = build_track_info(best)
    if best.props.status != 'Playing' and track_info:
        track_info = ' ' + track_info
    write_output(track_info, best)


def player_matches(player_name, selected_player):
    if selected_player is None:
        return True
    name = player_name.name if hasattr(player_name, 'name') else player_name
    return name == selected_player or name.startswith(selected_player + '.')


selected_player_global = None


def on_player_appeared(manager, player, selected_player=None):
    if player is not None and player_matches(player, selected_player):
        init_player(manager, player)
    else:
        logger.debug("New player appeared, but it's not the selected player, skipping")


def on_player_vanished(manager, player):
    logger.info('Player has vanished')
    for remaining in manager.props.players:
        if remaining is player:
            continue
        if player_matches(remaining.props.player_name, selected_player_global):
            try:
                on_metadata(remaining, remaining.props.metadata, manager)
            except Exception:
                pass
            return
    sys.stdout.write('\n')
    sys.stdout.flush()


last_track_info = {}

def poll_metadata(manager):
    for player in manager.props.players:
        if not player_matches(player.props.player_name, selected_player_global):
            continue
        key = player.props.player_name
        try:
            artist = player.get_artist() or ''
            title = player.get_title() or ''
            status = player.props.status or ''
            current = f'{artist}-{title}-{status}'
            if last_track_info.get(key) != current:
                last_track_info[key] = current
                on_metadata(player, player.props.metadata, manager)
        except Exception:
            pass
    return True

def init_player(manager, name):
    logger.debug('Initialize player: {player}'.format(player=name.name))
    player = Playerctl.Player.new_from_name(name)
    player.connect('playback-status', on_play, manager)
    player.connect('metadata', on_metadata, manager)
    manager.manage_player(player)
    on_metadata(player, player.props.metadata, manager)


def signal_handler(sig, frame):
    logger.debug('Received signal to stop, exiting')
    sys.stdout.write('\n')
    sys.stdout.flush()
    # loop.quit()
    sys.exit(0)


def parse_arguments():
    parser = argparse.ArgumentParser()

    # Increase verbosity with every occurance of -v
    parser.add_argument('-v', '--verbose', action='count', default=0)

    # Define for which player we're listening
    parser.add_argument('--player')

    return parser.parse_args()


def main():
    arguments = parse_arguments()

    # Initialize logging
    logging.basicConfig(stream=sys.stderr, level=logging.DEBUG,
                        format='%(name)s %(levelname)s %(message)s')

    # Logging is set by default to WARN and higher.
    # With every occurrence of -v it's lowered by one
    logger.setLevel(max((3 - arguments.verbose) * 10, 0))

    # Log the sent command line arguments
    logger.debug('Arguments received {}'.format(vars(arguments)))

    global selected_player_global
    selected_player_global = arguments.player

    manager = Playerctl.PlayerManager()
    loop = GLib.MainLoop()

    manager.connect('name-appeared', lambda *args: on_player_appeared(*args, arguments.player))
    manager.connect('player-vanished', on_player_vanished)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    GLib.timeout_add_seconds(2, poll_metadata, manager)

    for player in manager.props.player_names:
        if not player_matches(player, arguments.player):
            logger.debug('{player} is not the filtered player, skipping it'
                         .format(player=player.name)
                         )
            continue

        init_player(manager, player)

    loop.run()


if __name__ == '__main__':
    main()
