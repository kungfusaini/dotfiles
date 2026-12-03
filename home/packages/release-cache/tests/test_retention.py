import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release_cache import Retention, MARKER, GIB


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        with patch.dict(os.environ, {'XDG_CACHE_HOME': '/must-not-use-cache', 'XDG_DATA_HOME': '/must-not-use-data'}):
            self.manager = Retention(self.home)
        self.assertTrue(self.manager.arcane.is_relative_to(self.home))
        self.assertTrue(self.manager.elijah.is_relative_to(self.home))

    def job(self, name, kind='arcane', completed=1):
        root = (self.manager.arcane / name if kind == 'arcane' else
                self.manager.elijah / kind / 'cache' / name)
        root.mkdir(parents=True)
        scratch = ('public-site/node_modules' if kind == 'arcane' else 'source.tar')
        if kind == 'arcane':
            (root / scratch).mkdir(parents=True)
            (root / scratch / 'dependency').write_text('downloadable')
            for item in ('public-site/out/index.html', 'evidence.json', 'source.py', 'private.sqlite'):
                dest = root / item
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text('preserve')
        else:
            source = root / 'source'
            source.mkdir()
            (source / 'keep.txt').write_text('original source')
            with tarfile.open(root / scratch, 'w') as out:
                out.add(source / 'keep.txt', arcname='keep.txt')
        self.manager.finish(root, [scratch])
        record = json.loads((root / MARKER).read_text())
        record['completed'] = completed
        self.manager.save(root, record)
        return root

    def test_dry_run_and_keep_two_successes(self):
        roots = [self.job(str(n), completed=n) for n in range(4)]
        plan = self.manager.sweep(now=10000)
        self.assertEqual(len(plan), 2)
        self.assertTrue(all((root / 'public-site/node_modules').exists() for root in roots))
        self.manager.sweep(apply=True, now=10000)
        for n, root in enumerate(roots):
            self.assertEqual((root / 'public-site/node_modules').exists(), n >= 2)
            for item in ('public-site/out/index.html', 'evidence.json', 'source.py', 'private.sqlite'):
                self.assertEqual((root / item).read_text(), 'preserve')

    def test_unregistered_failed_pinned_recent_and_locked_are_preserved(self):
        roots = [self.job(str(n), completed=n) for n in range(8)]
        (roots[0] / MARKER).unlink()
        record = json.loads((roots[1] / MARKER).read_text())
        record['status'] = 'protected'
        self.manager.save(roots[1], record)
        (roots[2] / '.release-cache-pin').touch()
        record = json.loads((roots[3] / MARKER).read_text())
        record['completed'] = 9999
        self.manager.save(roots[3], record)
        with self.manager.lock(roots[4]):
            self.manager.sweep(apply=True, now=10000)
        for n in (0, 1, 2, 3, 4, 7):
            self.assertTrue((roots[n] / 'public-site/node_modules').exists(), n)

    def test_separate_streams_each_keep_two(self):
        for stream in ('one', 'two'):
            roots = [self.job(str(n), stream, n) for n in range(3)]
            self.manager.sweep(apply=True, now=10000)
            self.assertFalse((roots[0] / 'source.tar').exists())
            self.assertTrue((roots[1] / 'source.tar').exists())
            self.assertTrue((roots[2] / 'source.tar').exists())
            self.assertTrue((roots[0] / 'source/keep.txt').exists())
            receipt = json.loads((roots[0] / MARKER).read_text())['receipts'][0]
            self.assertEqual(len(receipt['sha256']), 64)

    def test_changed_source_and_unique_oci_archive_are_preserved(self):
        roots = [self.job(str(n), 'one', n) for n in range(3)]
        (roots[0] / 'source/keep.txt').write_text('changed data')
        result = self.manager.sweep(apply=True, now=10000)
        self.assertEqual(result[0]['action'], 'preserve-nonduplicate')
        self.assertTrue((roots[0] / 'source.tar').exists())
        self.assertFalse(self.manager.redundant_archive(roots[0] / 'source.tar', roots[0] / 'missing'))

    def test_running_low_space_guard_protects_failure(self):
        high = type('Disk', (), {'free': 100 * GIB})()
        low = type('Disk', (), {'free': GIB})()
        root = self.manager.arcane / 'guarded'
        with patch('release_cache.shutil.disk_usage', side_effect=[high, low]):
            code = self.manager.run(root, ['public-site/.next'], [sys.executable, '-c', 'import time; time.sleep(30)'])
        self.assertNotEqual(code, 0)
        self.assertEqual(json.loads((root / MARKER).read_text())['status'], 'protected')

    def test_mounts_and_background_builds_are_preserved(self):
        roots = [self.job(str(n), completed=n) for n in range(3)]
        with patch.object(self.manager, 'has_mount', return_value=True):
            self.assertEqual(self.manager.sweep(apply=True, now=10000), [])
        self.assertTrue((roots[0] / 'public-site/node_modules').exists())

    def test_duplicate_oci_archive_only_removed_when_layout_matches(self):
        roots = [self.job(str(n), 'one', n) for n in range(3)]
        root = roots[0]
        layout = root / 'oci-layout'
        layout.mkdir()
        (layout / 'blob').write_bytes(b'image bytes')
        archive = root / 'cumulative.oci.tar'
        with tarfile.open(archive, 'w') as out:
            out.add(layout / 'blob', arcname='blob')
        record = json.loads((root / MARKER).read_text())
        record['disposable'] = ['cumulative.oci.tar']
        self.manager.save(root, record)
        self.manager.sweep(apply=True, now=10000)
        self.assertFalse(archive.exists())
        self.assertEqual((layout / 'blob').read_bytes(), b'image bytes')

    def test_pin_added_between_selection_and_lock_is_respected(self):
        roots = [self.job(str(n), completed=n) for n in range(3)]
        original = self.manager.lock
        import contextlib
        @contextlib.contextmanager
        def late_pin(root):
            (root / '.release-cache-pin').touch()
            with original(root) as fd:
                yield fd
        with patch.object(self.manager, 'lock', late_pin):
            self.assertEqual(self.manager.sweep(apply=True, now=10000), [])
        self.assertTrue((roots[0] / 'public-site/node_modules').exists())

    def test_corrupt_archive_does_not_block_independent_jobs(self):
        roots = [self.job(str(n), 'one', n) for n in range(4)]
        (roots[0] / 'source.tar').write_bytes(b'corrupt tar')
        result = self.manager.sweep(apply=True, now=10000)
        self.assertTrue(any(item['action'] == 'preserve-error' for item in result))
        self.assertTrue((roots[0] / 'source.tar').exists())
        self.assertFalse((roots[1] / 'source.tar').exists())

    def test_free_space_uses_build_filesystem_not_home(self):
        cache = self.home / 'other-filesystem'
        cache.mkdir()
        root = cache / 'not-created-yet' / 'build'
        low = type('Disk', (), {'free': GIB})()
        with patch('release_cache.shutil.disk_usage', return_value=low) as usage:
            self.assertEqual(self.manager.free_space(root), GIB)
            usage.assert_called_once_with(cache)
        # Preflight checks the nearest existing cache ancestor, not the fixture HOME.
        root = self.manager.arcane / 'new-build'
        self.manager.arcane.mkdir(parents=True)
        with patch('release_cache.shutil.disk_usage', return_value=low) as usage:
            with self.assertRaises(ValueError):
                self.manager.run(root, ['public-site/.next'], [sys.executable, '-c', 'pass'])
            usage.assert_called_once_with(self.manager.arcane)

    def test_unknown_namespace_and_disposable_paths_refused(self):
        with self.assertRaises(ValueError):
            self.manager.finish(self.home, ['source.tar'])
        root = self.job('one')
        for item in ('source', 'private.sqlite', 'public-site/out', '../elsewhere', '/tmp'):
            with self.assertRaises(ValueError):
                self.manager.finish(root, [item])

    def test_symlink_roots_marker_and_disposable_preserved(self):
        roots = [self.job(str(n), completed=n) for n in range(3)]
        target = roots[0] / 'public-site/node_modules'
        import shutil
        shutil.rmtree(target)
        outside = self.home / 'outside'
        outside.mkdir()
        (outside / 'safe').write_text('safe')
        target.symlink_to(outside)
        self.manager.sweep(apply=True, now=10000)
        self.assertEqual((outside / 'safe').read_text(), 'safe')
        alias = self.manager.arcane / 'alias'
        alias.symlink_to(roots[0], target_is_directory=True)
        with self.assertRaises(ValueError):
            self.manager.classify(alias)
        (roots[0] / MARKER).unlink()
        (roots[0] / MARKER).symlink_to(outside / 'safe')
        with self.assertRaises(ValueError):
            self.manager.finish(roots[0], ['public-site/node_modules'])

    def test_unsafe_archive_members_refused(self):
        extracted = self.home / 'source'
        extracted.mkdir()
        for name in ('../outside', '/absolute'):
            archive = self.home / 'unsafe.tar'
            with tarfile.open(archive, 'w') as out:
                entry = tarfile.TarInfo(name)
                entry.size = 1
                out.addfile(entry, io.BytesIO(b'x'))
            self.assertFalse(self.manager.redundant_archive(archive, extracted))

    def test_run_success_failure_and_low_disk(self):
        root = self.manager.arcane / 'run'
        disk = type('Disk', (), {'free': 100 * GIB})()
        with patch('release_cache.shutil.disk_usage', return_value=disk):
            self.assertEqual(self.manager.run(root, ['public-site/.next'], [sys.executable, '-c', 'pass']), 0)
            self.assertEqual(json.loads((root / MARKER).read_text())['status'], 'complete')
            failed = self.manager.arcane / 'failed'
            self.assertEqual(self.manager.run(failed, ['public-site/.next'], [sys.executable, '-c', 'raise SystemExit(3)']), 3)
            self.assertEqual(json.loads((failed / MARKER).read_text())['status'], 'protected')
        with patch('release_cache.shutil.disk_usage', return_value=type('Disk', (), {'free': GIB})()):
            with self.assertRaises(ValueError):
                self.manager.run(root, ['public-site/.next'], [sys.executable, '-c', 'pass'])

    def test_running_build_holds_lock_and_records_only_explicit_scratch(self):
        root = self.manager.arcane / 'cli'
        script = Path(__file__).resolve().parents[1] / 'release_cache.py'
        env = dict(os.environ, HOME=str(self.home), XDG_CACHE_HOME=str(self.home / '.cache'),
                   XDG_DATA_HOME=str(self.home / '.local/share'))
        # No host paths are managed by this fixture.
        import shutil
        if shutil.disk_usage(self.home).free < 16 * GIB:
            self.skipTest('Live subprocess preflight correctly requires 16 GiB free')
        command = [sys.executable, str(script), 'run', '--disposable', 'public-site/.next', str(root),
                   '--', sys.executable, '-c', 'import time; time.sleep(20)']
        proc = subprocess.Popen(command, env=env)
        try:
            deadline = time.time() + 5
            while not (root / MARKER).exists() and time.time() < deadline:
                time.sleep(.05)
            with self.assertRaises(BlockingIOError):
                with self.manager.lock(root):
                    pass
            proc.send_signal(signal.SIGTERM)
            self.assertNotEqual(proc.wait(timeout=15), 0)
            self.assertEqual(json.loads((root / MARKER).read_text())['status'], 'protected')
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


if __name__ == '__main__':
    unittest.main()
