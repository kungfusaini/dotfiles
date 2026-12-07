"""Offline private-X11 scan/save/reopen proof for the task-owned Kontakt prefix.

Pass Nix package paths explicitly; no machine/store revisions are embedded here.
Stop this prefix's Wine processes first. No real home/session/audio devices or
host abstract X sockets are inherited. Only the dedicated Kontakt state and
retained evidence are writable; saved sign-ins/auth files are never copied.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

LUA = r'''
AudioEngine:set_backend("None (Dummy)", "", "")
local s = create_session("/tmp/work/Kontakt Probe", "Kontakt Probe", 48000)
assert(s, "session creation failed")
local p = ARDOUR.LuaAPI.new_plugin(s, "5653544E694B386B6F6E74616B742038", ARDOUR.PluginType.VST3, "")
assert(p and not p:isnil(), "Kontakt instantiation failed")
local master = s:master_out()
assert(master and not master:isnil(), "master missing")
assert(master:add_processor_by_index(p, 0, nil, true) == 0, "processor insertion failed")
s:save_state("")
p = nil
master = nil
s = nil
collectgarbage()
close_session()
local reopened = load_session("/tmp/work/Kontakt Probe", "Kontakt Probe")
assert(reopened, "session reopen failed")
local found = false
for processor in reopened:master_out():processors():iter() do
  if processor:display_name():find("Kontakt") then found = true end
end
assert(found, "Kontakt missing after reopen")
reopened:save_state("")
reopened = nil
collectgarbage()
close_session()
print("PASS Kontakt instantiated, saved, and reopened in actual Ardour Lua engine")
'''


def inside():
    root = Path(os.environ['KONTAKT_TEST_ROOT'])
    ardour = Path(os.environ['KONTAKT_TEST_ARDOUR'])
    actual = root / 'bridge/home/.vst3/yabridge/Kontakt 8.vst3'
    plugins = Path.home() / '.vst3'
    plugins.mkdir(parents=True, exist_ok=True)
    results = []
    for name in ('Kontakt Trial.vst3', 'Kontakt 8.vst3'):
        link = plugins / name
        link.symlink_to(actual, target_is_directory=True)
        with (Path('/tmp/work') / (name + '.log')).open('w') as log:
            try:
                result = subprocess.run([str(ardour / 'lib/ardour9/ardour-vst3-scanner'), '-f', str(link)],
                                        stdout=log, stderr=subprocess.STDOUT, timeout=45)
            except subprocess.TimeoutExpired:
                with Path('/tmp/work/window-titles.log').open('w') as diagnostics:
                    try:
                        subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', '.',
                                        'getwindowname', '%@'], stdout=diagnostics, stderr=subprocess.STDOUT)
                    except FileNotFoundError:
                        diagnostics.write('Optional xdotool unavailable\n')
                raise
        results.append({'bundle': name, 'exit': result.returncode})
        if name == 'Kontakt Trial.vst3':
            assert result.returncode != 0, 'negative-control bundle unexpectedly accepted'
            link.unlink()
        else:
            assert result.returncode == 0, 'valid Kontakt bundle scan failed'
    caches = list((Path.home() / '.cache/ardour9/vst').glob('*.v3i'))
    assert any(ET.parse(p).find('VST3Info').get('name') == 'Kontakt 8' for p in caches)
    if os.environ.get('KONTAKT_TEST_SAVE_REOPEN') == '1':
        script = Path('/tmp/work/save-reopen.lua')
        script.write_text(LUA)
        with Path('/tmp/work/save-reopen.log').open('w') as log:
            status = subprocess.run([str(ardour / 'bin/ardour9-lua'), str(script)],
                                    stdout=log, stderr=subprocess.STDOUT, timeout=120)
        results.append({'save_reopen_exit': status.returncode})
        Path('/tmp/work/results.json').write_text(json.dumps(results, indent=2))
        assert status.returncode == 0, 'inspect save-reopen.log'
        assert 'PASS Kontakt instantiated' in Path('/tmp/work/save-reopen.log').read_text()
    Path('/tmp/work/results.json').write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2), flush=True)


def prefix_idle(prefix):
    wanted = b'WINEPREFIX=' + os.fsencode(prefix)
    for process in Path('/proc').iterdir():
        if not process.name.isdigit() or int(process.name) == os.getpid():
            continue
        try:
            if wanted in (process / 'environ').read_bytes().split(b'\0'):
                raise RuntimeError(f'Task prefix still in use by PID {process.name}')
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            pass


def main():
    if sys.argv[1:] == ['--inside']:
        return inside()
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('ardour', 'wine', 'bwrap', 'xvfb-run', 'dbus-bin'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--save-reopen', action='store_true',
                        help='Deeper experimental probe; currently blocked by crash/hang, not a passing acceptance test')
    options = parser.parse_args()
    root = Path.home() / '.local/share/kontakt'
    prefix_idle(root / 'wine')
    cache = Path.home() / '.cache/kontakt-tests'
    cache.mkdir(mode=0o700, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='scan-', dir=cache))
    (work / 'home').mkdir(mode=0o700)
    (work / 'runtime').mkdir(mode=0o700)
    env = {
        'PATH': str(options.dbus_bin) + ':' + os.environ['PATH'],
        'NIX_PROFILES': os.environ.get('NIX_PROFILES', ''),
        'HOME': '/tmp/work/home', 'USER': os.environ.get('USER', 'user'), 'LANG': 'C.UTF-8',
        'XDG_RUNTIME_DIR': '/tmp/work/runtime', 'XDG_CONFIG_HOME': '/tmp/work/home/.config',
        'XDG_CACHE_HOME': '/tmp/work/home/.cache', 'XDG_DATA_HOME': '/tmp/work/home/.local/share',
        'XDG_STATE_HOME': '/tmp/work/home/.local/state', 'TMPDIR': '/tmp',
        'KONTAKT_TEST_ROOT': str(root), 'KONTAKT_TEST_ARDOUR': str(options.ardour),
        'KONTAKT_TEST_SAVE_REOPEN': '1' if options.save_reopen else '0',
        'WINEPREFIX': str(root / 'wine'), 'WINE': str(options.wine),
        'WINELOADER': str(options.wine), 'WINEDEBUG': '-all',
        'LD_LIBRARY_PATH': str(options.ardour / 'lib/ardour9'),
    }
    args = [str(options.bwrap), '--die-with-parent', '--new-session', '--unshare-all',
            '--ro-bind', '/', '/', '--proc', '/proc', '--dev', '/dev',
            '--tmpfs', '/tmp', '--tmpfs', '/run', '--tmpfs', str(Path.home()),
            '--bind', str(root), str(root), '--bind', str(work), '/tmp/work',
            '--ro-bind', str(Path(__file__).resolve()), '/tmp/probe.py',
            '--clearenv', '--chdir', '/tmp/work']
    for key, value in env.items():
        args.extend(['--setenv', key, value])
    print('Retained Kontakt scanner evidence:', work, flush=True)
    raise SystemExit(subprocess.run(args + [str(options.dbus_bin / 'dbus-run-session'),
        '--', str(options.xvfb_run), '--server-args=-screen 0 1600x1000x24 -nolisten tcp',
        sys.executable, '/tmp/probe.py', '--inside'], timeout=380).returncode)


if __name__ == '__main__':
    main()
