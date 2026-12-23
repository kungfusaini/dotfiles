import json
import os
from pathlib import Path
import unittest
from unittest import mock
import uuid

import test_project_backlog as fixtures
bridge = fixtures.bridge
import registry_migration as migration
import connected_records


class RegistryTests(unittest.TestCase):
    setUp = fixtures.ScopeTests.setUp
    tearDown = fixtures.ScopeTests.tearDown
    write_registry = fixtures.ScopeTests.write_registry

    def registry_config(self):
        return {'scopes': [], 'projects': [], 'newProjects': False, 'defaultPorts': [16600, 16610]}

    def test_stream_only_enablement_resolves_instance_and_shared_ports(self):
        self.stream['workingRecords'] = 'backlog'; self.write_registry()
        config = self.registry_config()
        self.assertIsNone(bridge.select_scope(config, self.project_id))
        selected = bridge.select_scope(config, key=self.stream_id)
        self.assertEqual(selected['portPool'], 'default')
        selected = bridge.with_port(config, selected)
        self.assertEqual(connected_records.known_ports(bridge, config, self.project)[self.stream_id], selected['port'])
        self.assertIsNone(bridge.select_scope(config, self.project_id, str(uuid.uuid4())))

    def test_stream_can_override_parent_and_inherit_when_override_removed(self):
        self.project['workingRecords'] = 'backlog'
        self.stream['workingRecords'] = 'none'; self.write_registry()
        config = self.registry_config()
        self.assertIsNone(bridge.select_scope(config))
        self.assertIsNone(bridge.select_scope(config, key=self.stream_id))
        self.assertIsNotNone(bridge.select_scope(config, self.project_id))
        del self.stream['workingRecords']; self.write_registry()
        self.assertIsNotNone(bridge.select_scope(config))
        self.stream['workingRecords'] = 'invalid'; self.write_registry()
        with self.assertRaises(bridge.RegistryError): bridge.select_scope(config)

    def test_imported_reservations_outside_pool_preserved_new_allocations_inside(self):
        self.project['workingRecords'] = 'backlog'; self.write_registry()
        config = self.registry_config()
        path = self.data / '.backlog-default-ports.json'
        path.write_text(json.dumps({'version': 1, 'ports': {self.stream_id: 22400}}))
        self.assertEqual(bridge.with_port(config, bridge.select_scope(config))['port'], 22400)
        self.assertEqual(bridge.with_port(config, bridge.select_scope(config, self.project_id))['port'], 16600)
        self.assertEqual(connected_records.known_ports(bridge, config, self.project)[self.stream_id], 22400)

    def run_migration(self, apply=False):
        legacy = self.root / 'legacy.json'; legacy.write_text(json.dumps(self.config))
        self.receipt = self.root / 'state' / 'migration.json'
        migration.migrate(bridge, ['--from-config', str(legacy), '--receipt', str(self.receipt), *(['--apply'] if apply else [])])

    def test_migration_preserves_policy_ports_original_stores_and_is_idempotent(self):
        self.config['projects'] = [{'projectId': self.project_id, 'ports': [22400, 22499]}]
        old_ports = self.home / '.backlog-ports.json'
        old_ports.write_text(json.dumps({'version': 1, 'ports': {self.project_id: 22400}}))
        sentinel = self.stream_home / 'TODO.md'; sentinel.write_text('Do not migrate my records')
        before = (self.data / 'projects.json').read_bytes()
        self.run_migration()
        self.assertFalse(self.receipt.exists())
        self.assertEqual((self.data / 'projects.json').read_bytes(), before)
        self.run_migration(True)
        config = self.registry_config()
        self.assertEqual(bridge.with_port(config, bridge.select_scope(config))['port'], 16420)
        self.assertEqual(bridge.with_port(config, bridge.select_scope(config, self.project_id))['port'], 22400)
        self.assertEqual(sentinel.read_text(), 'Do not migrate my records')
        self.assertTrue(old_ports.exists())
        receipt = json.loads(self.receipt.read_text())
        self.assertTrue(receipt['complete'])
        self.assertEqual(self.receipt.stat().st_mode & 0o777, 0o600)
        self.run_migration(True)
        self.assertEqual(json.loads(self.receipt.read_text()), receipt)

    def test_stream_only_migration_does_not_enable_parent_or_future_siblings(self):
        self.run_migration(True)
        config = self.registry_config()
        self.assertIsNone(bridge.select_scope(config, self.project_id))
        self.assertIsNone(bridge.select_scope(config, self.project_id, str(uuid.uuid4())))
        selected = bridge.select_scope(config, key=self.stream_id)
        self.assertEqual(bridge.with_port(config, selected)['port'], 16420)

    def test_migration_conflicts_fail_before_registry_writes(self):
        self.stream['workingRecords'] = 'none'; self.write_registry()
        before = (self.home / 'streams.json').read_bytes()
        with self.assertRaisesRegex(RuntimeError, 'conflicts'): self.run_migration(True)
        self.assertEqual((self.home / 'streams.json').read_bytes(), before)
        self.assertFalse((self.data / '.backlog-default-ports.json').exists())

    def test_migration_collision_fails_without_applying_policy(self):
        (self.data / '.backlog-default-ports.json').write_text(json.dumps({'version': 1, 'ports': {self.project_id: 16420}}))
        with self.assertRaisesRegex(RuntimeError, 'colliding'): self.run_migration(True)
        self.assertIsNone(bridge.select_scope(self.registry_config()))

    def test_receipt_resumes_partial_write_and_rejects_later_unrelated_changes(self):
        value = migration.plan(bridge, self.config)
        self.receipt = self.root / 'state' / 'migration.json'
        self.receipt.parent.mkdir(); self.receipt.write_text(json.dumps(value))
        change = value['changes'][0]
        (self.data / change['path']).write_text(json.dumps(change['after']))
        self.run_migration(True)
        self.assertTrue(json.loads(self.receipt.read_text())['complete'])
        self.stream['name'] = 'Concurrent rename'; self.write_registry()
        with self.assertRaisesRegex(RuntimeError, 'changed since'): self.run_migration(True)
        self.assertEqual(json.loads((self.home / 'streams.json').read_text())['streams'][0]['name'], 'Concurrent rename')

    def test_policy_command_changes_only_registered_metadata_and_keeps_reservations(self):
        config = self.registry_config()
        migration.policy(bridge, ['--project-id', self.project_id, '--records', 'backlog'])
        self.assertIsNotNone(bridge.select_scope(config))
        port = bridge.with_port(config, bridge.select_scope(config))['port']
        migration.policy(bridge, ['--project-id', self.project_id, '--stream-id', self.stream_id, '--records', 'none'])
        self.assertIsNone(bridge.select_scope(config))
        migration.policy(bridge, ['--project-id', self.project_id, '--stream-id', self.stream_id, '--records', 'inherit'])
        self.assertEqual(bridge.with_port(config, bridge.select_scope(config))['port'], port)
        migration.policy(bridge, ['--project-id', self.project_id, '--records', 'none'])
        self.assertIsNone(bridge.select_scope(config))
        self.assertFalse((self.stream_home / 'issues').exists())
        self.assertFalse((self.home / 'issues').exists())
        with self.assertRaisesRegex(RuntimeError, 'Only a stream'):
            migration.policy(bridge, ['--project-id', self.project_id, '--records', 'inherit'])
        with self.assertRaisesRegex(RuntimeError, 'missing or archived'):
            migration.policy(bridge, ['--project-id', self.project_id, '--stream-id', str(uuid.uuid4()), '--records', 'backlog'])

    def test_symlinked_inputs_do_not_redirect_migration(self):
        outside = self.root / 'outside'; outside.write_text('{}')
        (self.data / '.backlog-default-ports.json').symlink_to(outside)
        with self.assertRaises(OSError): self.run_migration(True)
        self.assertEqual(outside.read_text(), '{}')


if __name__ == '__main__':
    unittest.main()
