"""Run with private-x11-run: Surge package, Ardour package, xdotool binary.

No real session or audio device is opened. Evidence stays under /tmp/work.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

assert os.environ.get('HOME') == '/tmp/work/home', 'Use private-x11-run'
surge, ardour, xdotool = map(Path, sys.argv[1:4])
work = Path('/tmp/work')
factory = surge / 'share/surge-xt/patches_factory'
categories = sorted(p.name for p in factory.iterdir() if p.is_dir())
assert {'Basses', 'Keys', 'Pads', 'Leads'}.issubset(categories)
patches = len(list((surge / 'share/surge-xt').rglob('*.fxp')))
assert patches > 100
assert (surge / 'lib/lv2/Surge XT.lv2/manifest.ttl').is_file()
env = os.environ.copy()
env['LD_LIBRARY_PATH'] = str(ardour / 'lib/ardour9')
with (work / 'scanner.log').open('w') as log:
    subprocess.run([str(ardour / 'lib/ardour9/ardour-vst3-scanner'), '-f',
                    str(surge / 'lib/vst3/Surge XT.vst3')],
                   env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=40)
caches = list((Path(os.environ['XDG_CACHE_HOME']) / 'ardour9/vst').glob('*.v3i'))
assert any(ET.parse(p).find('VST3Info').get('name') == 'Surge XT' for p in caches)
with (work / 'gui.log').open('w') as log:
    gui = subprocess.Popen([str(surge / 'bin/Surge XT')], stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            assert gui.poll() is None, (work / 'gui.log').read_text()
            window = subprocess.run([str(xdotool), 'search', '--onlyvisible', '--name', '^Surge XT'],
                                    capture_output=True, text=True)
            if window.returncode == 0:
                break
            time.sleep(.1)
        assert window.returncode == 0, 'No private Surge GUI window'
        result = {'factory_categories': categories, 'patch_count': patches,
                  'ardour_scan': 'passed', 'native_gui': 'passed'}
        (work / 'results.json').write_text(json.dumps(result, indent=2))
        print(json.dumps(result, indent=2), flush=True)
    finally:
        if gui.poll() is None:
            gui.terminate()
            try:
                gui.wait(timeout=5)
            except subprocess.TimeoutExpired:
                gui.kill()
                gui.wait()
