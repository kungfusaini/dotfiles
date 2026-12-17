"""Isolated PipeWire/WirePlumber/Pulse routing test; synthetic devices only."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

root = Path.cwd()
assert not Path('/dev/snd').exists(), 'Run in the Nix sandbox, never against host audio'
assert os.environ['XDG_RUNTIME_DIR'].startswith(str(root)), 'Private runtime required'
processes = []


def start(name, *args, **kwargs):
    log = (root / (name + '.log')).open('w')
    p = subprocess.Popen(args, stdout=log, stderr=log, **kwargs)
    processes.append(p)
    return p


def run(*args):
    return subprocess.check_output(args, text=True, timeout=10)


def until(check, message):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(.1)
    raise AssertionError(message)


def graph():
    return json.loads(run('pw-dump'))


def linked(client, device):
    data = graph()
    nodes = {o['id']: o['info']['props'].get('node.name') for o in data
             if o['type'] == 'PipeWire:Interface:Node'}
    return any({nodes.get(o['info']['output-node-id']), nodes.get(o['info']['input-node-id'])} == {client, device}
               for o in data if o['type'] == 'PipeWire:Interface:Link')


def default(kind):
    return run('pactl', 'get-default-' + kind).strip()


try:
    start('pipewire', 'pipewire')
    until(lambda: Path(os.environ['XDG_RUNTIME_DIR'], 'pipewire-0').exists(), 'PipeWire start')
    start('wireplumber', 'wireplumber')
    start('pulse', 'pipewire-pulse')
    until(lambda: Path(os.environ['XDG_RUNTIME_DIR'], 'pulse/native').exists(), 'Pulse start')
    for name, kind in [('speaker', 'Sink'), ('jack', 'Sink'), ('headset', 'Sink'),
                       ('laptop_mic', 'Source'), ('headset_mic', 'Source')]:
        run('pw-cli', 'create-node', 'adapter', '{ factory.name = support.null-audio-sink '
            'node.name = ' + name + ' media.class = Audio/' + kind +
            ' object.linger = true audio.position = [ FL FR ] }')
    until(lambda: len(json.loads(run('pactl', '-f', 'json', 'list', 'sinks'))) == 3, 'Sinks enumerate')
    until(lambda: any(s['name'] == 'headset_mic' for s in json.loads(run('pactl', '-f', 'json', 'list', 'sources'))), 'Mics enumerate')
    spec = importlib.util.spec_from_file_location('picker', sys.argv[1])
    picker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(picker)
    picker.switch_device('speaker')
    picker.switch_device('laptop_mic', True)

    # Pulse applications are the relevant path for Chromium/Teams. Use raw
    # zero samples, never hardware or a real microphone. Keep clients alive.
    play = start('play', 'pacat', '--playback', '--raw', '--rate=48000', '--channels=2',
                 '--property=media.name=default-play', '--property=node.name=default-play', stdin=open('/dev/zero', 'rb'))
    record = start('record', 'pacat', '--record', '--raw', '--rate=48000', '--channels=2',
                   '--property=media.name=default-record', '--property=node.name=default-record')
    until(lambda: linked('default-play', 'speaker'), 'Initial playback')
    until(lambda: linked('default-record', 'laptop_mic'), 'Initial capture')

    # Prove native follow-default without our explicit migration commands.
    run('pactl', 'set-default-sink', 'headset')
    run('pactl', 'set-default-source', 'headset_mic')
    until(lambda: linked('default-play', 'headset'), 'Native playback follows default')
    until(lambda: linked('default-record', 'headset_mic'), 'Native capture follows default')

    # Simulate apps pinned to devices: central selectors must also move those.
    pinned_play = start('pinned-play', 'pacat', '--playback', '--device=headset', '--raw',
                        '--property=node.name=pinned-play', stdin=open('/dev/zero', 'rb'))
    pinned_record = start('pinned-record', 'pacat', '--record', '--device=headset_mic', '--raw',
                          '--property=node.name=pinned-record')
    until(lambda: linked('pinned-play', 'headset'), 'Pinned playback')
    until(lambda: linked('pinned-record', 'headset_mic'), 'Pinned capture')
    monitor = start('monitor', 'pacat', '--record', '--device=speaker.monitor', '--raw',
                    '--property=node.name=screen-share')
    until(lambda: linked('screen-share', 'speaker'), 'System-audio capture')
    picker.switch_device('jack')
    picker.switch_device('laptop_mic', True)
    until(lambda: linked('screen-share', 'speaker'), 'Microphone selection must preserve system-audio capture')
    for name in ['default-play', 'pinned-play']:
        until(lambda name=name: linked(name, 'jack'), name + ' moves to jack')
    for name in ['default-record', 'pinned-record']:
        until(lambda name=name: linked(name, 'laptop_mic'), name + ' moves to laptop mic')
    assert default('sink') == 'jack', 'Mic change must not change output'
    assert default('source') == 'laptop_mic'

    # Hot-remove selected devices. Running clients must fall back, not restart.
    picker.switch_device('headset')
    picker.switch_device('headset_mic', True)
    ids = {o['info']['props'].get('node.name'): o['id'] for o in graph()
           if o['type'] == 'PipeWire:Interface:Node'}
    run('pw-cli', 'destroy', str(ids['headset']))
    run('pw-cli', 'destroy', str(ids['headset_mic']))
    until(lambda: linked('default-record', 'laptop_mic'), 'Capture hot-unplug fallback')
    until(lambda: linked('default-play', default('sink')), 'Playback hot-unplug fallback')
    # Reconnect new device objects, then select them with existing clients.
    for name, kind in [('headset', 'Sink'), ('headset_mic', 'Source')]:
        run('pw-cli', 'create-node', 'adapter', '{ factory.name = support.null-audio-sink '
            'node.name = ' + name + ' media.class = Audio/' + kind +
            ' object.linger = true audio.position = [ FL FR ] }')
    until(lambda: any(s['name'] == 'headset_mic' for s in json.loads(run('pactl', '-f', 'json', 'list', 'sources'))), 'Reconnected mic')
    picker.switch_device('headset')
    picker.switch_device('headset_mic', True)
    until(lambda: linked('default-play', 'headset'), 'Playback reconnect')
    until(lambda: linked('default-record', 'headset_mic'), 'Capture reconnect')
    assert all(p.poll() is None for p in [play, record, pinned_play, pinned_record, monitor]), 'Clients must not restart'
    print('PASS: native live defaults, explicit pinned-stream moves, independent input/output, hot-unplug fallback; clients stayed alive')
finally:
    for p in reversed(processes):
        p.terminate()
    for p in reversed(processes):
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
