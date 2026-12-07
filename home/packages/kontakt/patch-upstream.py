"""Small, exact patch against the pinned ni-wine source (fail on upstream drift)."""
from pathlib import Path


def replace(path, before, after):
    source = path.read_text()
    if source.count(before) != 1:
        raise RuntimeError(f'upstream patch mismatch: {path}: {before!r}')
    path.write_text(source.replace(before, after))


def patch(root):
    wine = root / 'src/ni_wine/wine.py'
    replace(wine,
            '    xvfb = shutil.which("Xvfb")\n',
            '    host_net = os.environ.get("NI_WINE_HOST_NETNS")\n'
            '    host_tmp = os.environ.get("NI_WINE_HOST_TMP")\n'
            '    tmp = os.stat("/tmp")\n'
            '    if (not host_net or not host_tmp\n'
            '            or host_net == os.readlink("/proc/self/ns/net")\n'
            '            or host_tmp == f"{tmp.st_dev}:{tmp.st_ino}"):\n'
            '        raise RuntimeError("Use kontakt-setup: private network and /tmp required")\n'
            '    xvfb = shutil.which("Xvfb")\n')
    replace(wine,
            '        warn("Xvfb not found: installer windows will be visible")\n'
            '        yield None\n        return\n',
            '        raise RuntimeError("Private Xvfb unavailable; refusing desktop fallback")\n')
    replace(wine,
            '        warn("Xvfb failed to start: installer windows will be visible")\n'
            '        yield None\n        return\n',
            '        raise RuntimeError("Private Xvfb failed; refusing desktop fallback")\n')
    # Home Manager owns the desktop entry and callback association. Do not let
    # the upstream helper replace them with an unwrapped Nix-store launcher.
    replace(root / 'src/ni_wine/desktop.py',
            '    install_user_desktop_files(prefix, quiet=quiet)\n',
            '    return True  # Desktop and URI handler owned by Home Manager.\n')
    # The trial is Kontakt-only; do not install/start Maschine user services.
    replace(root / 'src/ni_wine/setup_cmd.py',
            '        problem = hardware.ensure(wine, prefix, quiet=True)\n',
            '        problem = None  # No NI hardware integration in this trial.\n')
    replace(root / 'src/ni_wine/launch.py',
            '    problem = hardware.ensure(wine, prefix)\n',
            '    problem = None  # No NI hardware integration in this trial.\n')
    replace(root / 'src/ni_wine/launch.py',
            '    if not guitarrig.running(prefix):\n'
            '        for version in guitarrig.reset(prefix):\n'
            '            info(f"removed Guitar Rig {version}\'s half-made preset database, rebuilt on next start")\n'
            '    for toml in guitarrig.group_plugins():\n'
            '        info(f"put Guitar Rig in a yabridge plugin group ({toml})")\n',
            '    # Kontakt-only: never migrate or group unrelated Guitar Rig plugins.\n')
    # Use checksummed publisher release assets packaged by Nix, not an
    # unpinned runtime download from the unavailable Codeberg endpoint.
    replace(root / 'src/ni_wine/powershell.py',
            '        exe = download(f"{_WRAPPER_URL}/{name}", config.cache_dir() / name, label=name)\n',
            '        exe = Path(str(importlib.resources.files("ni_wine").joinpath("data", name)))\n')
    # An interrupted installer is evidence, not automatic deletion approval.
    replace(root / 'src/ni_wine/setup_cmd.py',
            '    _discard_incomplete_prefix(wine)\n',
            '    if prefix.exists() and any(prefix.iterdir()):\n'
            '        die("Prefix already contains files; preserve it and inspect before retrying")\n')


if __name__ == '__main__':
    patch(Path.cwd())
