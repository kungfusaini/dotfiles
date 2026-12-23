import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
from unittest import mock

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / 'project-object/lib'))
import connected_records as connected
spec = importlib.util.spec_from_file_location('connected_test_bridge', ROOT / 'project-backlog.py')
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class ConnectedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = self.root / 'data'
        self.project_id, self.stream_id, self.other_id = (str(uuid.uuid4()) for _ in range(3))
        self.home = self.data / 'projects' / self.project_id
        self.home.mkdir(parents=True)
        self.streams = [{'id': self.stream_id, 'name': 'Alpha'}, {'id': self.other_id, 'name': 'Beta'}]
        for s in self.streams:
            (self.home / 'streams' / s['id']).mkdir(parents=True)
        self.project = {'id': self.project_id, 'name': 'Project', 'mainDirectory': str(self.root)}
        (self.data / 'projects.json').write_text(json.dumps({'version': 1, 'projects': [self.project]}))
        self.write_streams()
        self.config = {'scopes': [], 'projects': [{'projectId': self.project_id, 'ports': [17001, 17010]}]}
        self.source = {'projectId': self.project_id, 'streamId': self.stream_id, 'ports': [17001, 17010]}
        self.patch = mock.patch.dict(os.environ, {'PROJECT_OBJECT_DATA_DIR': str(self.data)})
        self.patch.start()
        for key in [self.project_id, self.stream_id, self.other_id]:
            store = self.store(key)
            for folder in ['tasks', 'docs/guides', 'decisions']:
                (store / folder).mkdir(parents=True, exist_ok=True)
            (store / 'config.yml').write_text('projectName: Fixture\nstatuses: [To Do, Done]\nfilesystemOnly: true\n')
            (store / 'tasks/task-1 - Work.md').write_text('---\nid: TASK-1\ntitle: Work\nstatus: To Do\n---\n')
            (store / 'docs/guides/doc-1 - Goal.md').write_text('---\nid: doc-1\ntitle: Goal\n---\n# Goal\n')

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def write_streams(self):
        (self.home / 'streams.json').write_text(json.dumps({'version': 1, 'streams': self.streams}))

    def store(self, key):
        return (self.home if key == self.project_id else self.home / 'streams' / key) / 'issues/backlog'

    def snapshot(self):
        return connected.manifest(bridge, self.config, self.source)

    def test_snapshot_reads_all_owners_nested_docs_without_creating_state(self):
        before = {str(p): p.read_bytes() for p in self.data.rglob('*') if p.is_file()}
        with mock.patch.object(bridge, 'ensure_store', side_effect=AssertionError('Must not initialize')), mock.patch.object(bridge.subprocess, 'run', side_effect=AssertionError('No subprocesses during reads')):
            result = self.snapshot()
        self.assertEqual(len(result['scopes']), 3)
        self.assertTrue(all(not s.get('error') for s in result['scopes']))
        self.assertTrue(all(s['records']['document'][0]['path'] == 'guides/doc-1 - Goal.md' for s in result['scopes']))
        self.assertEqual({str(p): p.read_bytes() for p in self.data.rglob('*') if p.is_file()}, before)
        self.assertFalse((self.home / '.backlog-ports.lock').exists())

    def test_archived_unconfigured_and_foreign_scopes_are_not_read(self):
        self.streams[1]['archivedAt'] = '2026-01-01'; self.write_streams()
        self.assertEqual(len(self.snapshot()['scopes']), 2)
        self.config['projects'] = []
        self.config['scopes'] = [{'projectId': self.project_id, 'streamId': self.stream_id, 'port': 17001}]
        self.assertEqual(len(self.snapshot()['scopes']), 1)
        with self.assertRaisesRegex(RuntimeError, 'Owner is missing'):
            connected.open_owner(bridge, self.config, self.source, str(uuid.uuid4()))

    def test_missing_store_is_explicit_partial_coverage_and_never_initialized(self):
        future = str(uuid.uuid4()); self.streams.append({'id': future, 'name': 'Future'})
        (self.home / 'streams' / future).mkdir(); self.write_streams()
        result = self.snapshot()
        self.assertEqual(len(result['scopes']), 4)
        self.assertTrue(result['scopes'][-1]['error'])
        self.assertFalse((self.home / 'streams' / future / 'issues').exists())

    def test_corrupt_registry_never_looks_like_healthy_empty_project(self):
        (self.home / 'streams.json').write_text('{')
        with self.assertRaises((bridge.RegistryError, RuntimeError)): self.snapshot()

    def test_symlink_file_directory_store_and_hardlinks_fail_owning_scope(self):
        path = self.store(self.other_id) / 'docs/escape'
        path.symlink_to(self.root, target_is_directory=True)
        self.assertTrue(next(s for s in self.snapshot()['scopes'] if s['key'] == self.other_id)['error'])
        path.unlink()
        record = self.store(self.other_id) / 'tasks/task-2 - Link.md'
        outside = self.root / 'outside.md'; outside.write_text('sensitive sentinel')
        record.symlink_to(outside)
        result = self.snapshot(); failed = next(s for s in result['scopes'] if s['key'] == self.other_id)
        self.assertTrue(failed['error']); self.assertNotIn('sensitive sentinel', json.dumps(result))
        record.unlink(); os.link(outside, record)
        self.assertTrue(next(s for s in self.snapshot()['scopes'] if s['key'] == self.other_id)['error'])

    def test_archive_during_read_cannot_publish_previously_read_scope(self):
        original = connected.store_snapshot
        def read(bridge, scope):
            value = original(bridge, scope)
            if scope.get('streamId') == self.other_id:
                self.streams[1]['archivedAt'] = '2026-01-01'; self.write_streams()
            return value
        with mock.patch.object(connected, 'store_snapshot', side_effect=read):
            with self.assertRaisesRegex(RuntimeError, 'changed during read'): self.snapshot()

    def test_record_size_limit_is_visible_not_a_partial_healthy_scope(self):
        with mock.patch.object(connected, 'LIMIT', 8):
            self.assertTrue(all(s.get('error') for s in self.snapshot()['scopes']))

    def test_port_map_is_read_only_and_corrupt_reservations_fail_closed(self):
        path = self.home / '.backlog-ports.json'
        path.write_text(json.dumps({'version': 1, 'ports': {self.project_id: 17001, self.stream_id: 17002}}))
        before = path.read_bytes()
        result = self.snapshot()
        self.assertEqual(result['scopes'][1]['port'], 17002)
        self.assertEqual(path.read_bytes(), before)
        path.write_text(json.dumps({'version': 1, 'ports': {self.stream_id: 18000}}))
        with self.assertRaisesRegex(RuntimeError, 'reservation'): self.snapshot()
        path.unlink(); path.symlink_to(self.root / 'missing')
        with self.assertRaises(OSError): self.snapshot()

    def test_mutation_validation_rechecks_active_owner_without_initialization(self):
        before = {str(p): p.read_bytes() for p in self.data.rglob('*') if p.is_file()}
        with mock.patch.object(bridge, 'ensure_store', side_effect=AssertionError('No initialization')):
            self.assertEqual(connected.validate_owner(bridge, self.config, self.source), {'writable': True})
        self.assertEqual({str(p): p.read_bytes() for p in self.data.rglob('*') if p.is_file()}, before)
        self.streams[0]['archivedAt'] = '2026-01-01'; self.write_streams()
        with self.assertRaises(RuntimeError): connected.validate_owner(bridge, self.config, self.source)
        del self.streams[0]['archivedAt']; self.write_streams()
        self.config['projects'] = []
        with self.assertRaisesRegex(RuntimeError, 'not active or opted in'):
            connected.validate_owner(bridge, self.config, self.source)

    def test_mutation_validation_refuses_missing_store_and_archived_parent(self):
        (self.store(self.stream_id) / 'config.yml').unlink()
        with self.assertRaises(OSError): connected.validate_owner(bridge, self.config, self.source)
        self.project['archivedAt'] = '2026-01-01'
        (self.data / 'projects.json').write_text(json.dumps({'version': 1, 'projects': [self.project]}))
        with self.assertRaisesRegex(RuntimeError, 'missing or archived'):
            connected.validate_owner(bridge, self.config, self.source)

    def add_project(self, enabled=True):
        project_id, stream_id = str(uuid.uuid4()), str(uuid.uuid4())
        project = {'id': project_id, 'name': 'Second project', 'mainDirectory': str(self.root)}
        home = self.data / 'projects' / project_id
        home.mkdir()
        (home / 'streams' / stream_id).mkdir(parents=True)
        (home / 'streams.json').write_text(json.dumps({'version': 1, 'streams': [{'id': stream_id, 'name': 'Alpha'}]}))
        (self.data / 'projects.json').write_text(json.dumps({'version': 1, 'projects': [self.project, project]}))
        if enabled:
            self.config['projects'].append({'projectId': project_id, 'ports': [17101, 17110]})
        for scope_home in [home, home / 'streams' / stream_id]:
            store = scope_home / 'issues/backlog'
            (store / 'tasks').mkdir(parents=True)
            (store / 'config.yml').write_text('statuses: [To Do, Done]\n')
            (store / 'tasks/task-1 - Work.md').write_text('---\nid: TASK-1\ntitle: Other work\nstatus: To Do\n---\n')
        return project_id, stream_id, home

    def test_global_snapshot_preserves_owners_and_is_side_effect_free(self):
        project_id, stream_id, _ = self.add_project()
        before = {str(p): p.read_bytes() for p in self.data.rglob('*') if p.is_file()}
        with mock.patch.object(bridge, 'ensure_store', side_effect=AssertionError('No initialization')), mock.patch.object(connected.subprocess, 'run', side_effect=AssertionError('No services')):
            result = connected.manifest(bridge, self.config, self.source, all_projects=True)
        self.assertEqual(len(result['scopes']), 5)
        owner = next(s for s in result['scopes'] if s['key'] == stream_id)
        self.assertEqual(owner['projectId'], project_id)
        self.assertEqual(owner['projectName'], 'Second project')
        self.assertEqual(len(self.snapshot()['scopes']), 3)
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.data.rglob('*') if p.is_file()})

    def test_global_disabled_owners_visible_without_reading_their_stores(self):
        project_id, stream_id, home = self.add_project(enabled=False)
        (home / 'issues/backlog/tasks/task-1 - Work.md').write_text('PRIVATE OPTED OUT SENTINEL')
        result = connected.manifest(bridge, self.config, self.source, all_projects=True)
        owners = [s for s in result['scopes'] if s['projectId'] == project_id]
        self.assertEqual(len(owners), 2)
        self.assertTrue(all(s['disabled'] and s['error'] and 'records' not in s for s in owners))
        self.assertNotIn('PRIVATE OPTED OUT SENTINEL', json.dumps(result))
        # Explicit stream opt-in works even when its parent is not opted in.
        self.config['scopes'].append({'projectId': project_id, 'streamId': stream_id, 'port': 17101})
        result = connected.manifest(bridge, self.config, self.source, all_projects=True)
        self.assertIn('records', next(s for s in result['scopes'] if s['key'] == stream_id))

    def test_global_foreign_owner_open_requires_explicit_global_mode(self):
        _, stream_id, _ = self.add_project()
        with self.assertRaisesRegex(RuntimeError, 'Owner is missing'):
            connected.open_owner(bridge, self.config, self.source, stream_id)
        with mock.patch.object(bridge, 'project_name', return_value='Fixture'), mock.patch.object(bridge, 'api_project_name', return_value='Fixture'), mock.patch.object(connected.subprocess, 'run'):
            result = connected.open_owner(bridge, self.config, self.source, stream_id, all_projects=True)
        self.assertRegex(result['origin'], ':1710[1-9]$')

    def test_global_corrupt_foreign_registry_fails_and_owner_changes_reject_snapshot(self):
        _, _, home = self.add_project()
        original = connected.store_snapshot
        def read(bridge, scope):
            value = original(bridge, scope)
            if scope['projectId'] != self.project_id:
                (home / 'streams.json').write_text(json.dumps({'version': 1, 'streams': []}))
            return value
        with mock.patch.object(connected, 'store_snapshot', side_effect=read):
            with self.assertRaisesRegex(RuntimeError, 'changed during read'):
                connected.manifest(bridge, self.config, self.source, all_projects=True)
        (home / 'streams.json').write_text('{')
        with self.assertRaises(bridge.RegistryError):
            connected.manifest(bridge, self.config, self.source, all_projects=True)

    def test_owner_open_is_explicit_guarded_and_does_not_launch_a_window(self):
        with mock.patch.object(bridge, 'project_name', return_value='Fixture'), mock.patch.object(bridge, 'api_project_name', return_value='Fixture'), mock.patch.object(connected.subprocess, 'run') as run:
            result = connected.open_owner(bridge, self.config, self.source, self.other_id)
        self.assertRegex(result['origin'], '^http://127.0.0.1:1700[1-9]$')
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0][:3], ['systemctl', '--user', 'start'])
        self.streams[1]['archivedAt'] = '2026-01-01'; self.write_streams()
        with mock.patch.object(connected.subprocess, 'run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Owner is missing'): connected.open_owner(bridge, self.config, self.source, self.other_id)
        run.assert_not_called()


if __name__ == '__main__': unittest.main()
