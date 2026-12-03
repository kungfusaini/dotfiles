#!/usr/bin/env python3
"""Opt-in retention for generated Arcane/Elijah release caches, never source/evidence."""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tarfile
import time

GIB = 1024 ** 3
MARKER = '.release-cache.json'
PIN = '.release-cache-pin'
ARCANE = ('public-site/node_modules', 'public-site/.next')
ELIJAH = ('source.tar', 'native-bases.oci.tar', 'cumulative.oci.tar')


class Retention:
    def __init__(self, home=None, cache=None, data=None):
        self.home = Path(home or Path.home())
        # An explicit home is an isolated fixture, never a mix of fixture HOME and live XDG.
        self.cache = Path(cache or ((self.home / '.cache') if home else os.environ.get('XDG_CACHE_HOME', self.home / '.cache')))
        self.data = Path(data or ((self.home / '.local/share') if home else os.environ.get('XDG_DATA_HOME', self.home / '.local/share')))
        self.arcane = self.cache / 'arcane-codex/public-release'
        self.elijah = self.data / 'project-object/projects/71717bd1-0e66-4fb6-8757-12042fcb2a2a/streams'

    def classify(self, root):
        root = Path(os.path.abspath(root))
        if root.resolve() != root:
            raise ValueError('Symlinked cache roots are not managed')
        if root.parent == self.arcane:
            return root, 'arcane', ARCANE
        if root.parent.name == 'cache' and root.parent.parent.parent == self.elijah:
            return root, 'elijah:' + root.parent.parent.name, ELIJAH
        raise ValueError('Outside the two approved release-cache namespaces')

    @contextlib.contextmanager
    def lock(self, root):
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield fd
        finally:
            os.close(fd)

    @staticmethod
    def save(root, record):
        target = root / MARKER
        if target.is_symlink():
            raise ValueError('Symlinked retention marker')
        temp = root / (MARKER + '.new')
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, 'w') as out:
                json.dump(record, out, sort_keys=True)
                out.write('\n')
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)

    def finish(self, root, disposable):
        """The owning workflow explicitly declares these generated items disposable."""
        root, group, allowed = self.classify(root)
        if not disposable or not set(disposable) <= set(allowed):
            raise ValueError('Only explicitly listed generated dependencies/build caches/archives are allowed')
        with self.lock(root):
            if (root / MARKER).exists() or (root / MARKER).is_symlink():
                raise ValueError('Already registered; use a new build root to preserve prior evidence')
            self.save(root, {'schema': 1, 'group': group, 'status': 'complete',
                             'completed': time.time(), 'disposable': sorted(set(disposable)),
                             'receipts': []})

    def records(self, complete_only=True):
        for pattern in (self.arcane.glob('*'), self.elijah.glob('*/cache/*')):
            for root in pattern:
                try:
                    root, group, allowed = self.classify(root)
                    marker = root / MARKER
                    if not root.is_dir() or marker.is_symlink():
                        continue
                    record = json.loads(marker.read_text())
                    if (record['schema'] != 1 or record['group'] != group or
                        record.get('status') not in ('running', 'protected', 'complete')):
                        continue
                    if record['status'] != 'complete':
                        if not complete_only:
                            yield root, group, record
                        continue
                    if (not set(record['disposable']) <= set(allowed) or
                        not isinstance(record['completed'], (int, float))):
                        continue
                    yield root, group, record
                except (OSError, ValueError, KeyError, TypeError):
                    continue

    @staticmethod
    def redundant_archive(archive, extracted):
        """No extraction: require every archived byte/link still exists in the retained tree."""
        if not extracted.is_dir() or extracted.is_symlink():
            return False
        count = 0
        with tarfile.open(archive, 'r:') as tar:
            for item in tar:
                rel = Path(item.name)
                if rel.is_absolute() or '..' in rel.parts:
                    return False
                dest = extracted / rel
                if item.issym():
                    if not dest.is_symlink() or os.readlink(dest) != item.linkname:
                        return False
                    # Do not traverse a link outside the retained copy.
                    if not dest.parent.resolve().is_relative_to(extracted):
                        return False
                elif item.isdir():
                    if not dest.is_dir() or dest.is_symlink() or not dest.resolve().is_relative_to(extracted):
                        return False
                elif item.isfile():
                    if (not dest.is_file() or dest.is_symlink() or
                        not dest.resolve().is_relative_to(extracted) or dest.stat().st_size != item.size):
                        return False
                    before = dest.stat()
                    with dest.open('rb') as local, tar.extractfile(item) as packed:
                        if hashlib.file_digest(local, 'sha256').digest() != hashlib.file_digest(packed, 'sha256').digest():
                            return False
                    after = dest.stat()
                    if (before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                        return False
                    count += 1
                else:
                    # Hardlinks/special files require separate ownership review.
                    return False
        return count > 0

    @staticmethod
    def has_mount(target):
        # Never descend into bind mounts, including mounts on the same device.
        import re
        for line in Path('/proc/self/mountinfo').read_text().splitlines():
            mount = Path(re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), line.split()[4]))
            if mount == target or mount.is_relative_to(target):
                return True
        return False

    def sweep(self, apply=False, now=None):
        now = time.time() if now is None else now
        groups = {}
        for root, group, record in self.records():
            groups.setdefault(group, []).append((root, record))
        results = []
        for group, jobs in groups.items():
            jobs.sort(key=lambda job: (job[1]['completed'], str(job[0])), reverse=True)
            for root, record in jobs[2:]:
                if (root / PIN).exists() or (root / PIN).is_symlink() or now - record['completed'] < 3600:
                    continue
                try:
                    with self.lock(root):
                        # Pins can be added between selection and acquiring this lock.
                        if (root / PIN).exists() or (root / PIN).is_symlink():
                            continue
                        # Re-read under the same lock used by builds/finish.
                        if json.loads((root / MARKER).read_text()) != record:
                            continue
                        for rel in record['disposable']:
                            target = root / rel
                            if (not target.exists() or target.is_symlink() or target.resolve() != target or
                                self.has_mount(target)):
                                continue
                            if group.startswith('elijah:'):
                                if not target.is_file():
                                    continue
                                extracted = root / ('source' if rel == 'source.tar' else 'oci-layout')
                                before = target.stat()
                                if not self.redundant_archive(target, extracted):
                                    results.append({'root': str(root), 'item': rel, 'action': 'preserve-nonduplicate'})
                                    continue
                                with target.open('rb') as src:
                                    digest = hashlib.file_digest(src, 'sha256').hexdigest()
                                after = target.stat()
                                if ((before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) !=
                                    (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
                                    continue
                                if (root / PIN).exists() or (root / PIN).is_symlink():
                                    continue
                                if apply:
                                    # Commit a private archive hash/metadata receipt before unlinking.
                                    record['receipts'].append({'item': rel, 'sha256': digest,
                                                               'bytes': before.st_size, 'mtime_ns': before.st_mtime_ns})
                                    self.save(root, record)
                                    target.unlink()
                            elif target.is_dir():
                                if apply:
                                    shutil.rmtree(target)
                            else:
                                continue
                            results.append({'root': str(root), 'item': rel, 'action': 'removed' if apply else 'would-remove'})
                except BlockingIOError:
                    continue
                except (OSError, ValueError, TypeError, KeyError, tarfile.TarError) as exc:
                    # A damaged/unreadable job is preserved, not a global build outage.
                    results.append({'root': str(root), 'action': 'preserve-error', 'error': type(exc).__name__})
        return results

    @staticmethod
    def free_space(root):
        ancestor = root
        while not ancestor.exists():
            ancestor = ancestor.parent
        return shutil.disk_usage(ancestor).free

    def run(self, root, disposable, command):
        root, group, allowed = self.classify(root)
        if not disposable or not set(disposable) <= set(allowed):
            raise ValueError('Explicit allowed disposable items required')
        if self.free_space(root) < 16 * GIB:
            raise ValueError('Less than 16 GiB free: refusing another release build; inspect retention status')
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.lock(root) as fd:
            if (root / MARKER).exists() or (root / MARKER).is_symlink():
                raise ValueError('Already registered; use a fresh per-build root')
            interrupted = []
            old_handlers = {}
            def stop(signum, _frame):
                interrupted.append(signum)
            for sig in (signal.SIGTERM, signal.SIGINT):
                old_handlers[sig] = signal.signal(sig, stop)
            try:
                self.save(root, {'schema': 1, 'group': group, 'status': 'running'})
                child = subprocess.Popen(command, pass_fds=(fd,), start_new_session=True)
                while child.poll() is None:
                    if interrupted or self.free_space(root) < 8 * GIB:
                        os.killpg(child.pid, signal.SIGTERM)
                        try:
                            child.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            os.killpg(child.pid, signal.SIGKILL)
                            child.wait()
                        # A parent can exit before a grandchild; stop the entire owned build group.
                        try:
                            os.killpg(child.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        interrupted.append(signal.SIGTERM)
                        break
                    time.sleep(1)
                code = child.wait()
                # A successful shell may have left a background server/build in its group.
                try:
                    os.killpg(child.pid, 0)
                    background = True
                except ProcessLookupError:
                    background = False
                status = 'complete' if code == 0 and not interrupted and not background else 'protected'
                self.save(root, {'schema': 1, 'group': group, 'status': status,
                                 'completed': time.time(), 'disposable': sorted(set(disposable)),
                                 'receipts': []})
                return code if code else (0 if status == 'complete' else 75)
            finally:
                for sig, handler in old_handlers.items():
                    signal.signal(sig, handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for name in ('run', 'finish'):
        cmd = sub.add_parser(name)
        cmd.add_argument('--disposable', action='append', required=True)
        cmd.add_argument('root', type=Path)
        if name == 'run':
            cmd.add_argument('command', nargs=argparse.REMAINDER)
    for name in ('pin', 'unpin'):
        cmd = sub.add_parser(name)
        cmd.add_argument('root', type=Path)
    cmd = sub.add_parser('sweep')
    cmd.add_argument('--apply', action='store_true')
    sub.add_parser('status')
    args = parser.parse_args()
    manager = Retention()
    try:
        if args.action == 'run':
            command = args.command[1:] if args.command[:1] == ['--'] else args.command
            if not command:
                parser.error('run needs a command after --')
            manager.sweep(apply=True)
            code = manager.run(args.root, args.disposable, command)
            manager.sweep(apply=True)
            return code
        if args.action == 'finish':
            manager.finish(args.root, args.disposable)
        elif args.action in ('pin', 'unpin'):
            root, _, _ = manager.classify(args.root)
            with manager.lock(root):
                if args.action == 'pin':
                    fd = os.open(root / PIN, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                    os.close(fd)
                else:
                    (root / PIN).unlink()
        elif args.action == 'sweep':
            print(json.dumps(manager.sweep(apply=args.apply), indent=2))
        else:
            print(json.dumps([{'root': str(root), 'group': group, 'status': rec['status'],
                               'pinned': (root / PIN).exists(), 'completed': rec.get('completed')}
                              for root, group, rec in manager.records(complete_only=False)], indent=2))
        return 0
    except (OSError, ValueError, tarfile.TarError) as exc:
        print(f'release-cache: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
