"""Synthetic Waybar/SNI integration; run only inside private-x11-run."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time

from dbus_next import Message, MessageType, PropertyAccess
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, dbus_property, method
from PIL import Image

ROOT = Path('/tmp/work')
PROCESSES = []
COUNTS = {'whatsapp': 2, 'slack': 0, 'teams': 0, 'dot': False}
WATCHER = 'org.kde.StatusNotifierWatcher'


class Item(ServiceInterface):
    def __init__(self, app):
        super().__init__('org.kde.StatusNotifierItem')
        self.app = app

    @dbus_property(access=PropertyAccess.READ)
    def Id(self) -> 's':
        return 'Slack_status_icon_1' if self.app == 'slack' else 'teams-for-linux_status_icon_1'

    @dbus_property(access=PropertyAccess.READ)
    def Category(self) -> 's': return 'ApplicationStatus'

    @dbus_property(access=PropertyAccess.READ)
    def Status(self) -> 's': return 'Active'

    @dbus_property(access=PropertyAccess.READ)
    def Title(self) -> 's': return 'Synthetic badge fixture'

    @dbus_property(access=PropertyAccess.READ)
    def IconName(self) -> 's': return ''

    @dbus_property(access=PropertyAccess.READ)
    def IconPixmap(self) -> 'a(iiay)':
        return [[18, 18, bytes([255, 255, 0, 0]) * (18 * 18)]]  # Solid red ARGB.

    @dbus_property(access=PropertyAccess.READ)
    def ItemIsMenu(self) -> 'b': return False

    @dbus_property(access=PropertyAccess.READ)
    def Menu(self) -> 'o': return '/Menu'

    @dbus_property(access=PropertyAccess.READ)
    def ToolTip(self) -> '(sa(iiay)ss)':
        count = COUNTS[self.app]
        if self.app == 'teams': text = f'Microsoft Teams ({count})'
        elif COUNTS['dot']: text = 'You have unread messages'
        else: text = f'You have {count} notifications' if count else 'No unread messages'
        return ['', [], '', text]


class Menu(ServiceInterface):
    def __init__(self): super().__init__('com.canonical.dbusmenu')

    @dbus_property(access=PropertyAccess.READ)
    def Version(self) -> 'u': return 3

    @dbus_property(access=PropertyAccess.READ)
    def TextDirection(self) -> 's': return 'ltr'

    @dbus_property(access=PropertyAccess.READ)
    def Status(self) -> 's': return 'normal'

    @dbus_property(access=PropertyAccess.READ)
    def IconThemePath(self) -> 'as': return []

    @method()
    def GetLayout(self, parent: 'i', depth: 'i', properties: 'as') -> 'u(ia{sv}av)':
        return [1, [0, {}, []]]


class Zap(ServiceInterface):
    def __init__(self): super().__init__('dev.sumeet.ChatAttention1')

    @method()
    def Snapshot(self) -> 's':
        # Deliberately ancient update: a current read must not expire a quiet badge.
        return json.dumps({'version': 1, 'count': COUNTS['whatsapp'], 'observed_at': 1})


def start(name, argv, env):
    log = (ROOT / f'{name}.log').open('w')
    process = subprocess.Popen(argv, env=env, stdout=log, stderr=log)
    PROCESSES.append(process)
    return process


async def until(check, label, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = check()
        if result: return result
        await asyncio.sleep(.1)
    raise AssertionError(label)


def badge():
    try: return json.loads((ROOT / 'badge.json').read_text())
    except (OSError, ValueError): return {}


def screenshot(env, name):
    path = ROOT / f'{name}.png'
    subprocess.run(['grim', str(path)], env=env, check=True, timeout=5)
    return Image.open(path).convert('RGB')


def check_hidden_protocol():
    lines = (ROOT / 'waybar.log').read_text().splitlines()
    surface = layer = None
    for index, line in enumerate(lines):
        if '"chat-tray-host"' not in line: continue
        match = re.search(r'get_layer_surface\(new id zwlr_layer_surface_v1[@#](\d+), wl_surface[@#](\d+)', line)
        if match: layer, surface = match.groups()
    assert surface is not None, 'Hidden host layer creation not observed'
    assert any(re.search(rf'zwlr_layer_surface_v1[@#]{layer}\.set_exclusive_zone\(0\)', line) for line in lines), 'Hidden host reserved space'
    matches = [(i, re.search(rf'wl_surface[@#]{surface}\.set_input_region\(wl_region[@#](\d+)\)', line)) for i, line in enumerate(lines)]
    matches = [(i, m.group(1)) for i, m in matches if m]
    assert matches, 'Hidden host input region not observed'
    end, region = matches[-1]
    creates = [i for i, line in enumerate(lines[:end]) if re.search(rf'create_region\(new id wl_region[@#]{region}\)', line)]
    assert creates, 'Input-region creation missing'
    assert not any(re.search(rf'wl_region[@#]{region}\.add\(', line) for line in lines[creates[-1]:end]), 'Hidden host accepts input'


async def main(args):
    assert os.environ.get('HOME') == '/tmp/work/home', 'Use private-x11-run'
    env = dict(os.environ, WLR_BACKENDS='headless', WLR_HEADLESS_OUTPUTS='1', WLR_RENDERER='pixman',
               WLR_LIBINPUT_NO_DEVICES='1', GDK_BACKEND='wayland', FONTCONFIG_FILE=args.fonts,
               LIBGL_ALWAYS_SOFTWARE='1')
    fake = ROOT / 'bin'; fake.mkdir()
    clients = [{'class': klass, 'pid': os.getpid()} for klass in ('com.rtosta.zapzap', 'slack', 'teams-for-linux')]
    metadata = ROOT / 'clients.json'; metadata.write_text(json.dumps(clients))
    (fake / 'hyprctl').write_text('#!' + sys.executable + '\nimport pathlib,sys\n'
        'if sys.argv[1:]==["clients","-j"]: print(pathlib.Path("/tmp/work/clients.json").read_text())\n'
        'else: raise SystemExit("unexpected compositor operation in read-only fixture")\n')
    (fake / 'hyprctl').chmod(0o700)
    env['PATH'] = str(fake) + ':' + env['PATH']
    start('labwc', ['labwc', '--config-dir', str(ROOT / 'empty-labwc')], env)
    wayland_socket = await until(lambda: next((p for p in Path(env['XDG_RUNTIME_DIR']).glob('wayland-*') if p.is_socket()), None), 'Private compositor missing')
    env['WAYLAND_DISPLAY'] = wayland_socket.name
    await asyncio.sleep(.3)
    baseline = screenshot(env, 'baseline')

    # Exercise the actual production wrapper against an unresponsive private
    # session-bus socket: even connection authentication must not keep old data.
    blackhole = socket.socket(socket.AF_UNIX)
    blackhole.bind(str(ROOT / 'blackhole-bus'))
    blackhole.listen(1)
    try:
        begin = time.monotonic()
        failed = subprocess.run([args.wrapper], env=dict(env, DBUS_SESSION_BUS_ADDRESS='unix:path=/tmp/work/blackhole-bus'),
                                capture_output=True, text=True, timeout=5, check=True)
        assert json.loads(failed.stdout)['text'] == '?'
        assert time.monotonic() - begin < 4.5, 'Connection setup escaped the hard timeout'
    finally:
        blackhole.close()

    bus = await MessageBus().connect()
    bus.export('/Slack', Item('slack')); bus.export('/Teams', Item('teams'))
    bus.export('/Menu', Menu())
    bus.export('/dev/sumeet/ChatAttention/ZapZap', Zap())
    await bus.request_name('dev.sumeet.ChatAttention.ZapZap')
    registrations = 0
    async def register():
        nonlocal registrations
        for path in ('/Slack', '/Teams'):
            for _ in range(20):
                reply = await bus.call(Message(destination=WATCHER, path='/StatusNotifierWatcher', interface=WATCHER,
                                               member='RegisterStatusNotifierItem', signature='s', body=[path]))
                if reply.message_type != MessageType.ERROR: break
                await asyncio.sleep(.1)
            else: raise AssertionError('Private SNI registration failed')
        registrations += 1
    tasks = []
    def changed(message):
        if (message.interface == 'org.freedesktop.DBus' and message.member == 'NameOwnerChanged'
                and message.body[0] == WATCHER and message.body[2]):
            tasks.append(asyncio.create_task(register()))
    bus.add_message_handler(changed)
    await bus.call(Message(destination='org.freedesktop.DBus', path='/org/freedesktop/DBus', interface='org.freedesktop.DBus',
        member='AddMatch', signature='s', body=[f"type='signal',interface='org.freedesktop.DBus',member='NameOwnerChanged',arg0='{WATCHER}'"]))

    config = json.loads(Path(args.config).read_text())
    main_bar = next(c for c in config if c.get('name') != 'chat-tray-host')
    main_bar['custom/chat-attention']['exec'] = f'{sys.executable} {args.reader} --waybar | tee /tmp/work/badge.json'
    path = ROOT / 'config.json'; path.write_text(json.dumps(config))
    bar = start('waybar', ['waybar', '--config', str(path), '--style', args.style], dict(env, WAYLAND_DEBUG='1'))
    try:
        await until(lambda: badge().get('complete') and badge().get('text') == '2', 'Initial quiet native badge missing')
        assert registrations >= 1
        first = screenshot(env, 'two')
        assert first.crop((0, 40, first.width, first.height)).tobytes() == baseline.crop((0, 40, baseline.width, baseline.height)).tobytes(), 'Hidden host painted below visible bar'
        assert not any(r > 220 and g < 35 and b < 35 for r, g, b in first.get_flattened_data()), 'Synthetic red tray icons are visible'
        check_hidden_protocol()

        COUNTS.update(whatsapp=2, slack=3, teams=1)
        await until(lambda: badge().get('text') == '6' and badge().get('complete'), 'Combined count update missing')
        screenshot(env, 'six')
        COUNTS.update(whatsapp=0, slack=0, teams=0)
        await until(lambda: badge().get('text') == '0' and badge().get('complete'), 'Explicit clear missing')
        COUNTS['dot'] = True
        await until(lambda: badge().get('text') == '•' and not badge().get('complete'), 'Dot-only activity invented a number')
        COUNTS['dot'] = False
        metadata.write_text(json.dumps([c for c in clients if c['class'] != 'slack']))
        await until(lambda: badge().get('apps', {}).get('slack', {}).get('attention') is None and badge().get('text') == '?', 'Unavailable app became zero')
        metadata.write_text(json.dumps(clients))
        await until(lambda: badge().get('complete') and badge().get('text') == '0', 'Recovered provider stayed unavailable')
        previous = registrations
        (ROOT / 'badge.json').unlink()
        bar.send_signal(signal.SIGUSR2)
        await until(lambda: registrations > previous and badge().get('complete'), 'Host/reload recovery missing')
        assert bar.poll() is None
        screenshot(env, 'after-reload')
        check_hidden_protocol()
        for task in tasks: await task
        result = {'quiet_live_snapshot': True, 'combined_counts': [2, 6, 0], 'dot_only': True,
                  'missing_app_unknown': True, 'provider_recovery': True, 'hidden_host_no_pixels': True,
                  'hidden_host_exclusive_zero': True, 'hidden_host_empty_input_region': True,
                  'host_reload_without_app_restart': True, 'unresponsive_bus_unknown': True, 'artifacts': str(ROOT)}
        (ROOT / 'result.json').write_text(json.dumps(result, indent=2))
        print(json.dumps(result), flush=True)
    finally:
        bus.disconnect()
        await bus.wait_for_disconnect()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    for arg in ('config', 'style', 'reader', 'fonts', 'wrapper'): parser.add_argument('--' + arg, required=True)
    try:
        asyncio.run(main(parser.parse_args()))
    finally:
        for process in reversed(PROCESSES):
            if process.poll() is None:
                process.terminate()
                try: process.wait(timeout=3)
                except subprocess.TimeoutExpired: process.kill(); process.wait()
