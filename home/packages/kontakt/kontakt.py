"""Narrow entry points for a dedicated Kontakt prefix; never edit Ardour sessions."""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile


def paths():
    root = Path.home() / '.local/share/kontakt'
    return root, root / 'wine'


def wait_byte(fd, timeout=20):
    if not select.select([fd], [], [], timeout)[0]:
        raise RuntimeError('Isolated installer startup timed out')
    if os.read(fd, 1) != b'1':
        raise RuntimeError('Isolated installer startup failed')


def stop(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def isolated_setup(root, prefix, probe=False):
    """Private /tmp, PID and network namespaces; slirp provides outbound HTTPS.

    Only the dedicated state root is writable. No desktop, audio, host session
    buses, real home contents or abstract X11 sockets are inherited. Startup is
    gated until namespace IDs are checked and slirp explicitly reports ready.
    """
    home = Path.home()
    setup_home = root / 'setup-home'
    setup_home.mkdir(mode=0o700, exist_ok=True)
    cache = root / 'cache'
    cache.mkdir(mode=0o700, exist_ok=True)
    env = {
        'PATH': os.environ['PATH'], 'HOME': str(setup_home),
        'USER': os.environ.get('USER', 'sumeet'), 'LANG': 'C.UTF-8',
        'TMPDIR': '/tmp', 'XDG_RUNTIME_DIR': '/tmp/runtime',
        'XDG_CACHE_HOME': str(cache),
        'XDG_CONFIG_HOME': str(setup_home / '.config'),
        'XDG_DATA_HOME': str(setup_home / '.local/share'),
        'XDG_STATE_HOME': str(setup_home / '.local/state'),
        'NI_WINE_PREFIX': str(prefix),
        'WINE': os.environ['KONTAKT_WINE'] + '/bin/wine',
        'KONTAKT_XVFB': os.environ['KONTAKT_XVFB'],
        'NI_WINE_HOST_NETNS': os.readlink('/proc/self/ns/net'),
        'NI_WINE_HOST_TMP': f'{os.stat("/tmp").st_dev}:{os.stat("/tmp").st_ino}',
    }
    bwrap = os.environ['KONTAKT_BWRAP']
    slirp_cmd = os.environ['KONTAKT_SLIRP']
    ni = os.environ['KONTAKT_NI'] + '/bin/ni'
    command = [ni, '--prefix', str(prefix), 'setup', '--no-ui']
    if probe:
        command = [sys.executable, str(Path(__file__).with_name('probe.py'))]
    sandbox = slirp = None
    # Temporary control files only; prefix, logs and downloaded installers stay.
    with tempfile.TemporaryDirectory(prefix='control-', dir=root) as control:
        resolver = Path(control) / 'resolv.conf'
        resolver.write_text('nameserver 10.0.2.3\n')
        ir, iw = os.pipe()
        gr, gw = os.pipe()
        rr, rw = os.pipe()
        er, ew = os.pipe()
        fds = {ir, iw, gr, gw, rr, rw, er, ew}
        try:
            args = [bwrap, '--die-with-parent', '--new-session', '--unshare-all',
                    '--ro-bind', '/', '/', '--proc', '/proc', '--dev', '/dev',
                    '--tmpfs', '/tmp', '--tmpfs', '/run', '--tmpfs', str(home),
                    '--bind', str(root), str(root),
                    '--ro-bind', str(resolver), str(Path('/etc/resolv.conf').resolve()),
                    '--dir', '/tmp/runtime', '--chdir', str(setup_home),
                    '--info-fd', str(iw), '--block-fd', str(gr), '--clearenv']
            for key, value in env.items():
                args.extend(['--setenv', key, value])
            sandbox = subprocess.Popen(args + command, pass_fds=(iw, gr), stdin=subprocess.DEVNULL)
            for fd in (iw, gr):
                os.close(fd)
                fds.remove(fd)
            if not select.select([ir], [], [], 20)[0]:
                raise RuntimeError('Bubblewrap did not create private namespaces')
            with os.fdopen(ir) as stream:
                fds.remove(ir)
                info = json.load(stream)
            pid = info['child-pid']
            for ns in ('net', 'mnt', 'pid'):
                if os.readlink(f'/proc/{pid}/ns/{ns}') == os.readlink(f'/proc/self/ns/{ns}'):
                    raise RuntimeError(f'Bubblewrap did not isolate {ns}')
            slirp = subprocess.Popen([
                slirp_cmd, '--configure', '--disable-host-loopback',
                '--ready-fd', str(rw), '--exit-fd', str(er), str(pid), 'tap0',
            ], pass_fds=(rw, er))
            os.close(rw)
            fds.remove(rw)
            wait_byte(rr)
            os.write(gw, b'1')
            return sandbox.wait(timeout=1800)
        finally:
            stop(sandbox)
            stop(slirp)
            for fd in fds:
                os.close(fd)


def main(argv):
    if not argv or argv[0] not in ('kontakt-setup', 'native-access', 'kontakt-bridge'):
        raise RuntimeError('Unknown Kontakt command')
    mode, *args = argv
    if '--help' in args:
        print('kontakt-setup [--probe] | native-access [native-access://callback] | kontakt-bridge')
        return 0
    root, prefix = paths()
    if mode == 'kontakt-setup':
        if args not in ([], ['--probe']):
            raise RuntimeError('Only --probe is accepted; no reinstall or deletion mode')
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (root / 'setup.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not args and prefix.exists() and any(prefix.iterdir()):
                raise RuntimeError('Prefix contains files; preserve and inspect it before retrying')
            result = isolated_setup(root, prefix, probe=bool(args))
            if not args and result == 0:
                (root / 'setup-complete').write_text('ni-wine-2.7.0\n')
            return result
    if mode == 'native-access':
        if len(args) > 1 or (args and not args[0].startswith('native-access://')):
            raise RuntimeError('Only a Native Access login callback is accepted')
        exe = prefix / 'drive_c/Program Files/Native Instruments/Native Access/Native Access.exe'
        daemon = prefix / 'drive_c/Program Files/Common Files/Native Instruments/NTK/NTKDaemon.exe'
        if not (exe.is_file() and daemon.is_file() and (root / 'setup-complete').is_file()):
            raise RuntimeError('Complete kontakt-setup first; refusing setup on the live desktop')
        os.environ['NI_WINE_PREFIX'] = str(prefix)
        os.environ['WINE'] = os.environ['KONTAKT_WINE'] + '/bin/wine'
        os.execv(os.environ['KONTAKT_NI'] + '/bin/native-access',
                 ['native-access', '--prefix', str(prefix), *args])
    if args:
        raise RuntimeError('kontakt-bridge takes no arguments')
    vst = prefix / 'drive_c/Program Files/Common Files/VST3'
    if not (vst / 'Kontakt 8.vst3').exists():
        raise RuntimeError('Install free Kontakt 8 Player in Native Access first')
    bridge = root / 'bridge'
    bridge_home = bridge / 'home'
    stage = bridge / 'plugins'
    stage.mkdir(parents=True, exist_ok=True)
    source = vst / 'Kontakt 8.vst3'
    staged = stage / source.name
    bridged = bridge_home / '.vst3/yabridge/Kontakt 8.vst3'
    # VST3 bundle basename must match Contents/x86_64-linux/Kontakt 8.so.
    published = Path.home() / '.vst3/kontakt-trial/Kontakt 8.vst3'
    # Never overwrite an existing plugin or an unexpected staging entry.
    for link, target in ((staged, source), (published, bridged)):
        if os.path.lexists(link) and (not link.is_symlink() or os.readlink(link) != str(target)):
            raise RuntimeError(f'Existing plugin path preserved: {link}')
    if not os.path.lexists(staged):
        staged.symlink_to(source, target_is_directory=True)
    bridge_home.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env.update({
        'HOME': str(bridge_home), 'XDG_CONFIG_HOME': str(bridge / 'config'),
        'XDG_DATA_HOME': str(bridge / 'data'), 'WINEPREFIX': str(prefix),
        'WINE': os.environ['KONTAKT_WINE'] + '/bin/wine',
    })
    ctl = os.environ['KONTAKT_YABRIDGECTL']
    subprocess.run([ctl, 'set', '--path', os.environ['KONTAKT_YABRIDGE_LIB']], check=True, env=env)
    subprocess.run([ctl, 'add', str(stage)], check=True, env=env)
    subprocess.run([ctl, 'sync'], check=True, env=env)
    if not bridged.is_dir():
        raise RuntimeError('Kontakt bridge bundle was not created; no plugin published')
    published.parent.mkdir(parents=True, exist_ok=True)
    if not os.path.lexists(published):
        published.symlink_to(bridged, target_is_directory=True)
    # Remove only this trial's earlier, invalid renamed-bundle symlink.
    legacy = Path.home() / '.vst3/Kontakt Trial.vst3'
    if legacy.is_symlink() and os.readlink(legacy) == str(bridged):
        legacy.unlink()
    print(f'Kontakt bridge ready: {published}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print(f'kontakt: {error}', file=sys.stderr)
        sys.exit(1)
