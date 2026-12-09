"""Invoke inside private-x11-run, with an Ardour path and built action path."""
import os
from pathlib import Path
import subprocess
import sys
import wave
import xml.etree.ElementTree as ET
import numpy as np
from test_analyze import chord, RATE

root = Path('/tmp/work')
assert str(Path.home()).startswith('/tmp/work'), 'Use private-x11-run'
ardour, package = map(Path, sys.argv[1:])
cli = ardour / 'bin/ardour9-lua'


def run(script, label):
    with (root / (label + '.log')).open('w') as log:
        result = subprocess.run([str(cli), str(script)], stdout=log, stderr=subprocess.STDOUT, timeout=90)
    print((root / (label + '.log')).read_text(), flush=True)
    assert result.returncode == 0, f'{label} failed: {result.returncode}'


init = root / 'init.lua'
init.write_text('''
AudioEngine:set_backend('None (Dummy)', '', '')
local s = assert(create_session('/tmp/work/fixture', 'fixture', 48000))
s:new_audio_track(2, 2, ARDOUR.RouteGroup(), 1, 'Selected', ARDOUR.PresentationInfo.max_order, ARDOUR.TrackMode.Normal, true)
s:new_audio_track(2, 2, ARDOUR.RouteGroup(), 1, 'Untouched', ARDOUR.PresentationInfo.max_order, ARDOUR.TrackMode.Normal, true)
s:save_state('')
s = nil
collectgarbage()
close_session()
''')
run(init, 'init')
file = root / 'fixture/fixture.ardour'
tree = ET.parse(file)
session = tree.getroot()
session.set('id-counter', '100000')
audio = root / 'fixture/interchange/fixture/audiofiles'
audio.mkdir(parents=True, exist_ok=True)
data = np.tile(chord(-17), 3)  # six seconds: start/middle/end tests
pcm = np.column_stack([data, data])
with wave.open(str(audio / 'chord.wav'), 'wb') as wav:
    wav.setnchannels(2)
    wav.setsampwidth(2)
    wav.setframerate(RATE)
    wav.writeframes((pcm * 32767).astype('<i2').tobytes())
sources = session.find('Sources')
for channel in (0, 1):
    ET.SubElement(sources, 'Source', {'name': 'chord.wav', 'type': 'audio', 'flags': '',
        'id': str(90000 + channel), 'channel': str(channel), 'gain': '1', 'natural-position': 'a0'})
idx = 0
for playlist in session.findall('./Playlists/Playlist'):
    count = 2 if playlist.get('name').startswith('Selected') else 1
    for i in range(count):
        ET.SubElement(playlist, 'Region', {
            'name': f'Fixture {idx}', 'id': str(90100 + idx), 'type': 'audio', 'channels': '2',
            'source-0': '90000', 'source-1': '90001', 'master-source-0': '90000', 'master-source-1': '90001',
            'start': 'a0', 'length': f'a{282240000 * 6}@a{282240000 * 8 * i}',
            'stretch': '1', 'shift': '1', 'whole-file': '0', 'muted': '0', 'opaque': '1',
            'layering-index': str(i), 'locked': '0', 'fade-in-active': '0', 'fade-out-active': '0',
            'envelope-active': '0', 'scale-amplitude': '0.8'})
        idx += 1
assert idx == 3
tree.write(file)
os.environ['TUNE_ACTION'] = str(package / 'share/ardour/scripts/analyse_and_tune.lua')
before = {p.relative_to(root / 'fixture'): p.read_bytes()
          for p in (root / 'fixture').rglob('*') if p.is_file() and p.suffix in ('.ardour', '.wav')}
run(Path(__file__).with_name('probe.lua'), 'action')
after = {p.relative_to(root / 'fixture'): p.read_bytes()
         for p in (root / 'fixture').rglob('*') if p.is_file() and p.suffix in ('.ardour', '.wav')}
assert after == before, 'Session/source files changed'
print('PASS: no saved session/source changes or rendered sources')
