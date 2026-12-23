#!/usr/bin/env python3
"""Run as sumeet after deployment; touches only a fresh Portal test directory."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile

portal = Path.home() / "portal"
assert portal.is_symlink(), "Missing managed ~/portal link"
# Stat alone can see autofs without triggering a remote mount; enumerate it.
# No test file is written until the resulting SFTP mount is verified.
assert portal.is_dir(), "Portal unavailable"
os.listdir(portal)
mounts = json.loads(subprocess.run(
    ["findmnt", "--json", "--mountpoint", "/mnt/portal", "-o", "TARGET,FSTYPE,OPTIONS"],
    check=True, capture_output=True, text=True,
).stdout)["filesystems"]
remote = [mount for mount in mounts if mount["fstype"] == "fuse.sshfs"]
assert len(remote) == 1, mounts
options = set(remote[0]["options"].split(","))
assert {"nosuid", "nodev", "noexec", "allow_other", "default_permissions"} <= options
assert os.stat(portal).st_uid == os.getuid()
assert os.stat(portal).st_mode & 0o077 == 0, "Portal accessible to another local user"
secret = Path("/run/secrets/portal-laptop-ssh-key")
assert secret.stat().st_uid == 0
assert secret.stat().st_mode & 0o777 == 0o400
try:
    with secret.open("rb"):
        pass
except PermissionError:
    pass
else:
    raise AssertionError("Laptop mount key unexpectedly readable by this user")

with tempfile.TemporaryDirectory(prefix=".portal-verification-", dir=portal) as directory:
    directory = Path(directory)
    first = directory / "upload.bin"
    renamed = directory / "renamed.bin"
    payload = secrets.token_bytes(1024 * 1024)
    with first.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    assert first.read_bytes() == payload
    first.rename(renamed)
    assert not first.exists()
    assert renamed.read_bytes() == payload
    # Absolute and parent-traversing symlinks must not expose local paths.
    link = directory / "escape"
    link.symlink_to("/etc/passwd")
    try:
        link.read_bytes()
    except OSError:
        pass
    else:
        raise AssertionError("SSHFS allowed an absolute symlink to escape")
    link.unlink()
    renamed.unlink()

print("PASS: mounted SFTP read/write/fsync/rename/delete; private local permissions; root-only key; symlink containment")
