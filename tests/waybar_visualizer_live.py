"""Run only inside private-x11-run: synthetic sinks, no host audio or input."""
import argparse
import array
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import time

from PIL import Image


ROOT = Path('/tmp/work')
PROCESSES = []


def start(name, argv, env, **kwargs):
    log = (ROOT / f'{name}.log').open('w')
    process = subprocess.Popen(argv, env=env, stdout=log, stderr=log, **kwargs)
    PROCESSES.append(process)
    return process


def run(env, *argv):
    return subprocess.check_output(argv, env=env, text=True, timeout=10)


def until(check, message, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(.1)
    raise AssertionError(message)


def graph(env):
    return json.loads(run(env, 'pw-dump'))


def nodes(env):
    return {item['id']: item['info']['props'] for item in graph(env)
            if item['type'] == 'PipeWire:Interface:Node'}


def capture_target(env):
    data = graph(env)
    names = {item['id']: item['info']['props'] for item in data
             if item['type'] == 'PipeWire:Interface:Node'}
    cava = next((node for node, props in names.items() if props.get('node.name') == 'cava'), None)
    if cava is None:
        return None
    assert names[cava].get('stream.capture.sink') is True, 'CAVA must request sink monitoring'
    assert names[cava].get('node.passive') is True, 'CAVA must not keep idle devices awake'
    sources = {item['info']['output-node-id'] for item in data
               if item['type'] == 'PipeWire:Interface:Link'
               and item['info']['input-node-id'] == cava}
    assert all(names[source].get('media.class') == 'Audio/Sink' for source in sources), 'Microphone/source link detected'
    return {names[source]['node.name'] for source in sources}


def volume_position(image):
    return min(x for x in range(image.width) for y in range(30)
               if all(channel > 180 for channel in image.getpixel((x, y))))


def cpu_ticks(process):
    # Account only for this private Waybar process, not the host bar.
    return sum(map(int, Path(f'/proc/{process.pid}/stat').read_text().split()[13:15]))


def screenshot(env, name):
    path = ROOT / f'{name}.png'
    run(env, 'grim', str(path))
    return Image.open(path).convert('RGB')


def bar_groups(image, grey=False):
    # Test bar contains only CAVA and a white volume label.
    def is_bar(pixel):
        if grey:
            return all(130 <= channel <= 140 for channel in pixel)
        return pixel[1] > 110 and pixel[0] < 70 and pixel[2] < 190

    points = {}
    for x in range(volume_position(image) - 8):
        ys = [y for y in range(30) if is_bar(image.getpixel((x, y)))]
        if ys:
            points[x] = max(ys) - min(ys) + 1
    groups = []
    for x, height in points.items():
        if not groups or x > groups[-1][-1][0] + 1:
            groups.append([])
        groups[-1].append((x, height))
    return groups


def heights(image, grey=False):
    return [max(height for _, height in group) for group in bar_groups(image, grey)]


def tone(env, sink, frequency, seconds=5):
    # Generated test signal only; never record any audio samples.
    samples = array.array('h', (int(10000 * math.sin(2 * math.pi * frequency * n / 48000))
                               for n in range(48000)))
    stereo = array.array('h', (value for sample in samples for value in (sample, sample)))
    path = ROOT / f'tone-{sink}-{frequency}.raw'
    path.write_bytes(stereo.tobytes() * seconds)
    return start(f'tone-{sink}-{frequency}', [
        'pw-cat', '--playback', '--target', sink, '--raw', '--rate', '48000',
        '--channels', '2', '--format', 's16', str(path)], env)


def record_preview(env, bass):
    """Record real Waybar pixels driven by synthetic audio, never a CSS animation."""
    frequencies = (100, 350, 1000, 3000, 6000)
    samples = array.array('h')
    for n in range(48000 * 7):
        t = n / 48000
        value = int(sum(12000 * max(0, math.sin(t * (1.5 + i * .3) + i)) ** 3
                        * math.sin(2 * math.pi * frequency * t)
                        for i, frequency in enumerate(frequencies)))
        value = max(-30000, min(30000, value))
        samples.extend((value, value))
    path = ROOT / 'preview-synthetic.raw'
    path.write_bytes(samples.tobytes())
    player = start('preview-tone', ['pw-cat', '--playback', '--target', 'viz_a', '--raw',
                   '--rate', '48000', '--channels', '2', '--format', 's16', str(path)], env)
    # Include the module's padding, excluding the neighbouring volume label.
    xs = [x for x in range(volume_position(bass) - 8) for y in range(30)
          if (lambda p: p[1] > 110 and p[0] < 70 and p[2] < 190)(bass.getpixel((x, y)))]
    # Exact allocated compact module box before the 8px inter-module gap.
    # The white volume glyph has a 1px side bearing in the test font.
    right = volume_position(bass) - 9
    box = (right - 31, 0, right, 30)
    frames, durations = [], []
    time.sleep(.5)
    for index in range(36):
        begin = time.monotonic()
        frames.append(screenshot(env, f'preview-{index:02}').crop(box))
        time.sleep(max(0, .12 - (time.monotonic() - begin)))
        durations.append(round((time.monotonic() - begin) * 1000))
    (ROOT / 'preview-graph.json').write_text(json.dumps(graph(env), indent=2))
    assert len({frame.tobytes() for frame in frames}) > 5, 'Native recording did not animate'
    frames[0].save(ROOT / 'native-playing.gif', save_all=True, append_images=frames[1:],
                   duration=durations, loop=0, disposal=2)
    for name in ('silent', 'bass', 'treble'):
        Image.open(ROOT / f'{name}.png').crop(box).save(ROOT / f'native-{name}.png')
    player.wait(timeout=10)
    (ROOT / 'native-preview.json').write_text(json.dumps({
        'source': 'Actual isolated Waybar/CAVA pixels; synthetic output-monitor audio, not host audio',
        'frames': len(frames), 'duration_ms': sum(durations), 'icon_size': [box[2] - box[0], 30],
    }, indent=2) + '\n')


def main(args):
    assert str(ROOT) == os.environ.get('HOME', '').removesuffix('/home'), 'Use private-x11-run'
    env = os.environ.copy()
    env.update(WLR_BACKENDS='headless', WLR_HEADLESS_OUTPUTS='1', WLR_RENDERER='pixman',
               WLR_LIBINPUT_NO_DEVICES='1', GDK_BACKEND='wayland',
               FONTCONFIG_FILE=args.fonts, LIBGL_ALWAYS_SOFTWARE='1')
    # A genuinely separate runtime/socket tree, with no sound devices in /dev.
    assert not Path('/dev/snd').exists(), 'Host sound devices must not be accessible'
    start('pipewire', ['pipewire'], env)
    until(lambda: Path(env['XDG_RUNTIME_DIR'], 'pipewire-0').exists(), 'Private PipeWire did not start')
    start('wireplumber', ['wireplumber'], env)
    start('labwc', ['labwc', '--config-dir', str(ROOT / 'empty-labwc')], env)
    socket = until(lambda: next((path for path in Path(env['XDG_RUNTIME_DIR']).glob('wayland-*')
                                 if path.is_socket()), None), 'Private compositor did not start')
    env['WAYLAND_DISPLAY'] = socket.name
    for name, media_class in [('viz_a', 'Audio/Sink'), ('viz_b', 'Audio/Sink'), ('viz_mic', 'Audio/Source')]:
        run(env, 'pw-cli', 'create-node', 'adapter',
            '{ factory.name = support.null-audio-sink node.name = ' + name +
            ' media.class = ' + media_class + ' object.linger = true audio.position = [ FL FR ] }')
    until(lambda: len([p for p in nodes(env).values() if p.get('node.name', '').startswith('viz_')]) == 3,
          'Synthetic audio nodes missing')
    ids = {props['node.name']: str(node) for node, props in nodes(env).items() if props.get('node.name', '').startswith('viz_')}
    run(env, 'wpctl', 'set-default', ids['viz_a'])
    run(env, 'wpctl', 'set-default', ids['viz_mic'])
    bar = start('waybar', ['waybar', '--config', args.config, '--style', args.style], env)
    until(lambda: any(p.get('node.name') == 'cava' for p in nodes(env).values()), 'CAVA capture node missing')
    until(lambda: capture_target(env) == {'viz_a'}, 'CAVA did not monitor default sink A')
    time.sleep(4)
    silent = screenshot(env, 'silent')
    assert not heights(silent), 'Silent bars should be grey'
    idle_heights = heights(silent, grey=True)
    assert len(idle_heights) == 5 and max(idle_heights) <= 2, f'Expected five short idle bars: {idle_heights}'
    location = volume_position(silent)
    idle_start = cpu_ticks(bar)
    time.sleep(3)
    idle_cpu = (cpu_ticks(bar) - idle_start) / os.sysconf('SC_CLK_TCK') / 3 * 100
    player = tone(env, 'viz_a', 100)
    time.sleep(2)
    bass = screenshot(env, 'bass')
    low = heights(bass)
    assert len(low) == 5 and low[0] > max(low[1:]), f'Bass did not excite leftmost band: {low}'
    assert volume_position(bass) == location, 'Volume moved during playback'
    groups = bar_groups(bass)
    stroke_widths = [group[-1][0] - group[0][0] + 1 for group in groups]
    painted_width = groups[-1][-1][0] - groups[0][0][0] + 1
    assert all(2 <= width <= 4 for width in stroke_widths), f'Compact font missing or too wide: {stroke_widths}'
    assert painted_width <= 31, f'Compact icon exceeds target width: {painted_width}'
    # The module is a 31px min-width box followed by 8px module spacing.
    assert 38 <= location - groups[0][0][0] <= 42, 'Unexpected native module footprint'
    active_start = cpu_ticks(bar)
    time.sleep(2)
    active_cpu = (cpu_ticks(bar) - active_start) / os.sysconf('SC_CLK_TCK') / 2 * 100
    player.wait(timeout=10)
    time.sleep(4)
    player = tone(env, 'viz_a', 6000)
    time.sleep(2)
    high = heights(screenshot(env, 'treble'))
    assert len(high) == 5 and high[-1] > max(high[:-1]), f'Treble did not excite rightmost band: {high}'
    player.wait(timeout=10)
    time.sleep(4)
    after = screenshot(env, 'silent-after')
    assert not heights(after), 'Bars did not settle after playback'
    assert heights(after, grey=True) == idle_heights, 'Idle shape changed after playback'
    assert volume_position(after) == location, 'Volume moved after silence'
    run(env, 'wpctl', 'set-default', ids['viz_b'])
    until(lambda: capture_target(env) == {'viz_b'}, 'CAVA did not follow default output switch')
    player = tone(env, 'viz_b', 100)
    time.sleep(2)
    switched = heights(screenshot(env, 'switched-output'))
    assert len(switched) == 5 and switched[0] > max(switched[1:]), f'No audio response after output switch: {switched}'
    player.wait(timeout=10)
    run(env, 'pw-cli', 'destroy', ids['viz_b'])
    until(lambda: capture_target(env) == {'viz_a'}, 'CAVA did not recover when output B disappeared')
    assert bar.poll() is None, 'Waybar exited unexpectedly'
    assert idle_cpu < 10 and active_cpu < 15, f'Unexpected Waybar CPU use: idle={idle_cpu}, active={active_cpu}'
    result = {'bass_heights': low, 'treble_heights': high, 'switched_heights': switched,
              'idle_cpu_percent_one_core': round(idle_cpu, 2), 'active_cpu_percent_one_core': round(active_cpu, 2),
              'monitor_only': True, 'default_output_switch': True, 'output_disconnect_recovery': True,
              'stable_volume_position': True, 'painted_width_px': painted_width,
              'stroke_widths_px': stroke_widths, 'artifacts': str(ROOT)}
    (ROOT / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    (ROOT / 'graph.json').write_text(json.dumps(graph(env), indent=2))
    # Retain an enlarged actual-render strip for human review, not a fabricated UI.
    overview = Image.new('RGB', (540, 270), '#14161c')
    for index, name in enumerate(('silent', 'bass', 'treble')):
        image = Image.open(ROOT / f'{name}.png').convert('RGB')
        strip = image.crop((image.width - 180, 0, image.width, 30))
        overview.paste(strip.resize((540, 90), Image.Resampling.NEAREST), (0, index * 90))
    overview.save(ROOT / 'actual-render-3x.png')
    if args.preview:
        record_preview(env, bass)
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--style', required=True)
    parser.add_argument('--fonts', required=True)
    parser.add_argument('--preview', action='store_true', help='Also record native icon frames for the browser preview')
    args = parser.parse_args()
    try:
        main(args)
    finally:
        for process in reversed(PROCESSES):
            if process.poll() is None:
                process.send_signal(signal.SIGTERM)
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
