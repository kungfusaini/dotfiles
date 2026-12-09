"""Read-only package discovery check in private X11, never the live plugin cache.

private-x11-run python3 SCRIPT DECENT_PACKAGE ARDOUR_PACKAGE
No application UI, hardware audio, account, personal session or library download.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

assert os.environ.get('HOME') == '/tmp/work/home', 'Use private-x11-run'
pkg, ardour = map(Path, sys.argv[1:])
work = Path('/tmp/work')
module = pkg/'lib/vst3/DecentSampler.vst3/Contents/x86_64-linux/DecentSampler.so'
assert module.is_file() and (pkg/'bin/decent-sampler').is_file()
assert (pkg/'share/applications/decent-sampler.desktop').is_file()
env = os.environ.copy()
env.pop('LD_LIBRARY_PATH', None)
deps = subprocess.run(['ldd', str(module)], env=env, capture_output=True, text=True, check=True)
(work/'ldd.txt').write_text(deps.stdout)
assert 'not found' not in deps.stdout, deps.stdout
vst = Path.home()/'.vst3'
vst.mkdir()
bundle = vst/'DecentSampler.vst3'
bundle.symlink_to(pkg/'lib/vst3/DecentSampler.vst3', target_is_directory=True)
# The scanner needs Ardour's own private libpbd, just as its normal launcher does.
# No Decent-specific expat/ALSA library paths are injected.
scan_env = env.copy()
scan_env['LD_LIBRARY_PATH'] = str(ardour/'lib/ardour9')
with (work/'scan.log').open('w') as log:
    subprocess.run([str(ardour/'lib/ardour9/ardour-vst3-scanner'), '-f', str(bundle)],
                   env=scan_env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=45)
cache = Path(os.environ['XDG_CACHE_HOME'])/'ardour9/vst'
found = [node.attrib for f in cache.glob('*.v3i')
         for node in ET.parse(f).getroot().iter('VST3Info')
         if node.get('uid') == 'ABCDEF019182FAEB446C647944736D70']
assert len(found) == 1 and found[0]['version'] == '1.43.2', found
result = {'package':str(pkg), 'vst3':found[0], 'dependency_resolution':'passed without LD_LIBRARY_PATH',
          'desktop_entry':'present', 'private_scan':'passed with Ardour internal libraries only',
          'playback':'not tested; prior isolated playback remains unverified'}
(work/'results.json').write_text(json.dumps(result, indent=2))
print(json.dumps(result, indent=2))
