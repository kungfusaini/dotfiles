import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest
from unittest.mock import patch
import uuid
import yaml

import entries
import authoring as app

PROJECT = app.PROJECT
STREAM = 'ef9427a5-7d01-4944-bf1c-3e756940b252'


def create_worker(root):
    return entries.ensure_entry(root, PROJECT, STREAM, 'An experiment')


class EntryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.root.chmod(0o700)
        (self.root / 'pages').mkdir(mode=0o700)
        self.catalog = {'format': 'arcane-private-mdx/v1', 'private': True, 'sourceSchema': 16,
                        'pages': [], 'assets': [], 'aliases': [], 'preserved': {'unknown': True}}
        entries.atomic_write(self.root / 'catalog.json', self.catalog)

    def tearDown(self):
        self.tmp.cleanup()

    def ensure(self, title='An experiment', **kwargs):
        return entries.ensure_entry(self.root, PROJECT, STREAM, title, **kwargs)

    def test_new_private_page_and_idempotency_preserve_edits(self):
        result = self.ensure()
        file = Path(result['file'])
        data = yaml.safe_load(file.read_text().split('---')[1])
        self.assertTrue(data['draft'])
        self.assertEqual(data['id'], result['id'])
        self.assertEqual(data['memberships'], [])
        self.assertIsNone(data['projectId'])
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        file.write_text(file.read_text() + 'My actual writing.\n')
        before = file.read_bytes()
        catalog_before = (self.root / 'catalog.json').read_bytes()
        reopened = self.ensure(title='Renamed stream')
        self.assertEqual(reopened['id'], result['id'])
        self.assertFalse(reopened['created'])
        self.assertEqual(file.read_bytes(), before)
        self.assertEqual((self.root / 'catalog.json').read_bytes(), catalog_before)
        self.assertEqual(json.loads(catalog_before)['preserved'], {'unknown': True})

    def test_choices_are_read_only_and_explicit_create_does_not_adopt_a_title(self):
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(entries.entry_choices(self.root, PROJECT, STREAM), {'entries': [], 'linked': None})
        self.assertEqual({p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}, before)
        self.assertFalse((self.root / '.stream-entry.lock').exists())
        first = self.ensure()
        second_stream = str(uuid.uuid4())
        second = entries.ensure_entry(self.root, PROJECT, second_stream, 'An experiment', adopt_title=False)
        self.assertNotEqual(first['id'], second['id'])
        choices = entries.entry_choices(self.root, PROJECT, STREAM)
        self.assertEqual(choices['linked'], first['id'])
        self.assertEqual(len(choices['entries']), 2)
        file = Path(first['file'])
        file.write_text(file.read_text().replace('deletedAt: null', 'deletedAt: 123'))
        with self.assertRaisesRegex(ValueError, 'deleted'):
            entries.entry_choices(self.root, PROJECT, STREAM)

    def test_concurrent_creation_produces_exactly_one_page(self):
        with ProcessPoolExecutor(max_workers=4) as workers:
            results = list(workers.map(create_worker, [str(self.root)] * 8))
        self.assertEqual(len({r['id'] for r in results}), 1)
        self.assertEqual(sum(r['created'] for r in results), 1)
        self.assertEqual(len(json.loads((self.root / 'catalog.json').read_text())['pages']), 1)

    def test_recover_after_document_committed_before_catalog(self):
        original_write = entries.atomic_write
        def interrupted(path, data):
            if path.name == 'catalog.json':
                raise RuntimeError('Interrupted before catalog publication')
            return original_write(path, data)
        with patch.object(entries, 'atomic_write', side_effect=interrupted):
            with self.assertRaises(RuntimeError):
                self.ensure()
        self.assertEqual(len(json.loads((self.root / 'catalog.json').read_text())['pages']), 0)
        result = self.ensure()
        self.assertFalse(result['created'])
        self.assertTrue(Path(result['file']).is_file())
        self.assertEqual(len(json.loads((self.root / 'catalog.json').read_text())['pages']), 1)

    def test_unique_existing_title_adopted_without_source_changes(self):
        result = self.ensure()
        before = Path(result['file']).read_bytes()
        other = entries.ensure_entry(self.root, PROJECT, str(uuid.uuid4()), 'An experiment')
        self.assertEqual(result['id'], other['id'])
        self.assertEqual(Path(result['file']).read_bytes(), before)
        self.assertFalse(other['created'])

    def test_explicit_binding_does_not_change_existing_ready_status(self):
        result = self.ensure()
        file = Path(result['file'])
        file.write_text(file.read_text().replace('draft: true', 'draft: false'))
        before = file.read_bytes()
        bound = entries.ensure_entry(self.root, PROJECT, str(uuid.uuid4()), 'Different title', bind_page=result['id'])
        self.assertEqual(bound['id'], result['id'])
        self.assertEqual(file.read_bytes(), before)
        with self.assertRaisesRegex(ValueError, 'already linked'):
            self.ensure(bind_page=str(uuid.uuid4()))

    def test_deleted_stale_selection_and_existing_link_fail_without_catalog_writes(self):
        result = self.ensure()
        choices = entries.entry_choices(self.root, PROJECT, str(uuid.uuid4()))
        self.assertEqual(choices['entries'][0]['id'], result['id'])
        file = Path(result['file'])
        file.write_text(file.read_text().replace('deletedAt: null', 'deletedAt: 123'))
        catalog = (self.root / 'catalog.json').read_bytes()
        deleted_source = file.read_bytes()
        with self.assertRaisesRegex(ValueError, 'Selected entry is deleted'):
            entries.ensure_entry(self.root, PROJECT, str(uuid.uuid4()), 'New context', bind_page=result['id'])
        with self.assertRaisesRegex(ValueError, 'Linked entry is deleted'):
            self.ensure()
        self.assertEqual((self.root / 'catalog.json').read_bytes(), catalog)
        self.assertEqual(file.read_bytes(), deleted_source)

    def test_broken_association_is_not_replaced(self):
        catalog = self.catalog | {'streamEntries': {PROJECT + '/' + STREAM: str(uuid.uuid4())}}
        entries.atomic_write(self.root / 'catalog.json', catalog)
        with self.assertRaisesRegex(ValueError, 'associations'):
            self.ensure()
        self.assertEqual(list((self.root / 'pages').iterdir()), [])

    def test_symlink_catalog_lock_and_page_are_rejected(self):
        target = self.root / 'other.json'
        target.write_text(json.dumps(self.catalog))
        (self.root / 'catalog.json').unlink()
        (self.root / 'catalog.json').symlink_to(target)
        with self.assertRaises(OSError):
            self.ensure()
        (self.root / 'catalog.json').unlink()
        entries.atomic_write(self.root / 'catalog.json', self.catalog)
        (self.root / '.stream-entry.lock').unlink()
        (self.root / '.stream-entry.lock').symlink_to(target)
        with self.assertRaises(OSError):
            self.ensure()

    def test_world_readable_root_refused(self):
        self.root.chmod(0o755)
        with self.assertRaisesRegex(ValueError, 'owner-only'):
            self.ensure()

    def test_backup_retains_exact_catalog_preimage(self):
        before = (self.root / 'catalog.json').read_bytes()
        self.ensure()
        backup = self.root / '.stream-entry-backups' / (hashlib.sha256(before).hexdigest() + '.json')
        self.assertEqual(backup.read_bytes(), before)
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)

    def test_unknown_formats_and_invalid_uuid_refused(self):
        with self.assertRaises(ValueError):
            entries.ensure_entry(self.root, PROJECT, '../bad', 'Hello')
        entries.atomic_write(self.root / 'catalog.json', self.catalog | {'format': 'other'})
        with self.assertRaisesRegex(ValueError, 'Unsupported'):
            self.ensure()


class DesktopTests(unittest.TestCase):
    def client(self, address='0x123', role='nvim'):
        return {'address': address, 'pid': 123, 'class': role, 'mapped': True,
                'workspace': {'name': 'Arcane Codex · Demo'}, 'floating': False,
                'at': [0, 0], 'size': [100, 100]}

    def test_geometry_is_exactly_nvim_top_left_pi_bottom_left_preview_right(self):
        panes = app.pane_geometry({'x': -1920, 'y': 40, 'width': 2560, 'height': 1440,
                                   'scale': 1.25, 'reserved': [0, 30, 0, 0]})
        n, p, b = panes['nvim'], panes['pi'], panes['preview']
        self.assertEqual(n[:2], (-1900, 90))
        self.assertEqual(n[0], p[0])
        self.assertEqual(n[2], p[2])
        self.assertGreater(p[1], n[1] + n[3])
        self.assertGreater(b[0], n[0] + n[2])
        self.assertEqual(b[1], n[1])
        self.assertEqual(b[3], n[3] + p[3] + 12)

    def test_pid_reuse_and_cross_workspace_windows_are_not_adopted(self):
        c = self.client()
        with patch.object(app, 'process_start', return_value='111'):
            record = app.record_window(c)
            self.assertEqual(app.same_window(record, [c], c['workspace']['name']), c)
        with patch.object(app, 'process_start', return_value='222'):
            self.assertIsNone(app.same_window(record, [c], c['workspace']['name']))
        with patch.object(app, 'process_start', return_value='111'):
            with self.assertRaisesRegex(ValueError, 'another workspace'):
                app.same_window(record, [c], 'Wrong')

    def test_duplicate_classes_refused(self):
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            app.exact_class([self.client(), self.client('0x124')], 'nvim', 'Arcane Codex · Demo')

    def test_unrelated_workspace_keeps_dolphin_with_missing_archived_or_damaged_codex(self):
        project = {'id': PROJECT, 'name': 'Arcane Codex'}
        for projects in ([], [project | {'archivedAt': 'now'}], [project]):
            with patch.object(app, 'read_registry', return_value=({'projects': projects}, False)), \
                 patch.object(app, 'read_stream_registry_view', return_value={'errors': ['damaged'], 'streams': []}):
                self.assertIsNone(app.resolve_scope(workspace='Other project · Stream'))
        with patch.object(app, 'read_registry', return_value=({'projects': [project]}, False)), \
             patch.object(app, 'read_stream_registry_view', return_value={'errors': ['damaged'], 'streams': []}):
            with self.assertRaisesRegex(ValueError, 'repair'):
                app.resolve_scope(workspace='Arcane Codex · Demo')

    def test_damaged_project_registry_opens_picker_but_refuses_explicit_scope(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(app, 'DATA', Path(directory)):
            for content in (b'{', json.dumps({'version': 1, 'projects': [{'id': 'invalid'}]}).encode(), b'\xff'):
                (Path(directory) / 'projects.json').write_bytes(content)
                with self.subTest(content=content), \
                     patch.object(app, 'query', return_value={'name': 'Other project · Stream'}), \
                     patch.object(app, 'run') as launch, \
                     patch.object(app, 'ensure_entry') as create:
                    app.open_view(argparse.Namespace(stream=None))
                    launch.assert_called_once_with(['project-picker'])
                    create.assert_not_called()
                    with self.assertRaises((app.RegistryError, UnicodeDecodeError)):
                        app.resolve_scope(stream_id=STREAM)

    def test_real_workspace_verifier_requires_unambiguous_terminal_ancestry(self):
        source = os.environ.get('PROJECT_WORKSPACE_EXEC_SOURCE',
            str(Path(__file__).resolve().parents[1] / 'project-object/bin/project-workspace-exec'))
        api = app.runpy.run_path(source)
        target = 'Arcane Codex · Demo'
        cases = [([], False),
                 ([{'pid': 123, 'workspace': {'name': 'Other'}}], False),
                 ([{'pid': 123, 'workspace': {'name': target}},
                   {'pid': 123, 'workspace': {'name': 'Other'}}], False),
                 ([{'pid': 123, 'workspace': {'name': target}}], True)]
        for clients, accepted in cases:
            for fallback in (None, target, 'Unrelated inherited workspace'):
                with self.subTest(clients=clients, fallback=fallback), \
                     patch.dict(os.environ), \
                     patch.dict(api['invoking_workspace'].__globals__, {'ancestor_pids': lambda: [123]}), \
                     patch.object(app.runpy, 'run_path', return_value=api), \
                     patch.object(app.shutil, 'which', return_value='/package/bin/project-workspace-exec'):
                    api['hypr_clients'] = lambda: clients
                    if fallback is None:
                        os.environ.pop('PROJECT_OBJECT_WORKSPACE_NAME', None)
                    else:
                        os.environ['PROJECT_OBJECT_WORKSPACE_NAME'] = fallback
                    if accepted:
                        app.verify_invoking_workspace(target)
                    else:
                        with self.assertRaisesRegex(ValueError, 'invoking terminal'):
                            app.verify_invoking_workspace(target)
                    self.assertEqual(os.environ.get('PROJECT_OBJECT_WORKSPACE_NAME'), fallback)

    def test_explicit_wrong_workspace_is_refused_before_page_creation(self):
        args = argparse.Namespace(stream=STREAM, no_focus=True, bind_page=None)
        with patch.object(app, 'resolve_scope', return_value=({}, {'id': STREAM, 'name': 'Demo'}, 'Arcane Codex · Demo')), \
             patch.object(app, 'validate_editor_role', return_value='Arcane Codex · Demo · Editor'), \
             patch.object(app, 'verify_invoking_workspace', side_effect=ValueError('wrong workspace')), \
             patch.object(app, 'ensure_entry') as create:
            with self.assertRaisesRegex(ValueError, 'wrong workspace'):
                app.open_view(args)
            create.assert_not_called()

    def test_verifier_uses_terminal_ancestry_not_explicit_fallback(self):
        with patch.object(app.shutil, 'which', return_value='/package/bin/project-workspace-exec'), \
             patch.object(app.runpy, 'run_path', return_value={'hypr_clients': lambda: [], 'invoking_workspace': lambda _: 'Other'}):
            with self.assertRaisesRegex(ValueError, 'invoking terminal'):
                app.verify_invoking_workspace('Arcane Codex · Demo')

    def test_symlinked_nix_entrypoint_resolves_to_its_python_implementation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'package/bin').mkdir(parents=True)
            wrapper = root / 'package/bin/project-workspace-exec'
            wrapper.write_bytes(b'\x00ELF-wrapper')
            wrapper.with_name('.project-workspace-exec-wrapped').write_text(
                "def hypr_clients(): return []\ndef invoking_workspace(clients): return 'Arcane Codex · Demo'\n")
            link = root / 'project-workspace-exec'
            link.symlink_to(wrapper)
            with patch.object(app.shutil, 'which', return_value=str(link)):
                app.verify_invoking_workspace('Arcane Codex · Demo')

    def test_independent_terminal_launches_use_independent_rules(self):
        rules = []
        def rule(name, spec=None):
            rules.append(name)
            return ['eval', 'ok']
        with patch.object(app, 'verify_invoking_workspace'), patch.object(app, 'rule_args', side_effect=rule), \
             patch.object(app, 'run', return_value='ok'), patch.object(app, 'query', return_value=[]), \
             patch.object(app, 'exact_class', return_value=self.client()):
            app.launch_terminal(['kitty'], 'arcane-nvim-stream-one', 'Arcane Codex · One')
            app.launch_terminal(['kitty'], 'arcane-nvim-stream-two', 'Arcane Codex · Two')
        self.assertEqual(rules[0], rules[1])
        self.assertEqual(rules[2], rules[3])
        self.assertNotEqual(rules[0], rules[2])

    def test_hotkey_terminal_launch_uses_captured_workspace_without_terminal_ancestry(self):
        target = 'Arcane Codex · Demo'
        with patch.object(app, 'verify_invoking_workspace') as verify, \
             patch.object(app, 'rule_args', return_value=['eval', 'ok']), \
             patch.object(app, 'run', return_value='ok') as commands, \
             patch.object(app, 'query', return_value=[]), \
             patch.object(app, 'exact_class', return_value=self.client()):
            app.launch_terminal(['kitty'], 'arcane-nvim-demo', target, from_hotkey=True)
            verify.assert_not_called()
            routed = next(call for call in commands.call_args_list if call.args[0][0] == 'project-workspace-exec')
            self.assertEqual(routed.kwargs['env']['PROJECT_OBJECT_WORKSPACE_NAME'], target)
            app.launch_terminal(['kitty'], 'arcane-nvim-demo', target)
            verify.assert_called_once_with(target)

    def test_unlinked_hotkey_requests_project_picker_without_content_writes_or_windows(self):
        args = argparse.Namespace(stream=None, bind_page=None)
        with patch.object(app, 'resolve_scope', return_value=({}, {'id': STREAM, 'name': 'Demo'}, 'Arcane Codex · Demo')), \
             patch.object(app, 'validate_editor_role', return_value='Arcane Codex · Demo · Editor'), \
             patch.object(app, 'query', return_value={'name': 'Arcane Codex · Demo'}), \
             patch.object(app, 'entry_choices', return_value={'linked': None}), \
             patch.object(app, 'run') as run, patch.object(app, 'private_directory') as mkdir, \
             patch.object(app, 'ensure_entry') as create:
            app.open_view(args)
            run.assert_called_once_with(['project-picker', '--entries', '--project-id', PROJECT, '--stream-id', STREAM])
            create.assert_not_called()
            mkdir.assert_not_called()

    def test_picker_handoff_refuses_an_unrelated_workspace_before_reading_or_binding(self):
        args = argparse.Namespace(stream=STREAM, from_picker=True, bind_page=STREAM)
        with patch.object(app, 'resolve_scope', return_value=({}, {'id': STREAM, 'name': 'Demo'}, 'Arcane Codex · Demo')), \
             patch.object(app, 'validate_editor_role', return_value='Arcane Codex · Demo · Editor'), \
             patch.object(app, 'verify_picker_handoff', side_effect=ValueError('not the current stream')), \
             patch.object(app, 'entry_choices') as choices:
            with self.assertRaisesRegex(ValueError, 'current stream'):
                app.open_view(args)
            choices.assert_not_called()

    def test_detached_picker_handoff_cannot_be_retargeted_by_reopened_picker_ancestor(self):
        source = os.environ.get('PROJECT_WORKSPACE_EXEC_SOURCE',
            str(Path(__file__).resolve().parents[1] / 'project-object/bin/project-workspace-exec'))
        program = '''
import os, runpy
import authoring
picker_pid = os.getppid()
authoring.detach_picker_handoff()
api = runpy.run_path(os.environ['PROBE_WORKSPACE_SOURCE'])
os.environ['PROJECT_OBJECT_WORKSPACE_NAME'] = 'Selected stream'
assert picker_pid not in api['ancestor_pids']()
assert api['invoking_workspace']([{'pid': picker_pid, 'workspace': {'name': 'Picker reopened elsewhere'}}]) == 'Selected stream'
print('detached target preserved', flush=True)
'''
        result = subprocess.run([sys.executable, '-c', program], cwd=Path(__file__).parent,
                                env={**os.environ, 'PROBE_WORKSPACE_SOURCE': source},
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('detached target preserved', result.stdout)

    def test_picker_handoff_checks_real_parent_generation_and_current_workspace(self):
        source = '/package/bin/.project-picker-gui-wrapped'
        record = {'pid': 100, 'command': source}
        with patch.object(app.shutil, 'which', return_value='/package/bin/project-picker-gui'), \
             patch.object(app.os, 'getppid', return_value=100), \
             patch.object(app, 'read_regular', side_effect=lambda _: json.dumps(record).encode()), \
             patch.object(Path, 'read_bytes', return_value=b'/python\x00' + source.encode() + b'\x00'), \
             patch.object(app, 'query', return_value={'name': 'Target'}):
            app.verify_picker_handoff('Target')
            with self.assertRaisesRegex(ValueError, 'current stream'):
                app.verify_picker_handoff('Other')
            record['pid'] = 101
            with self.assertRaisesRegex(ValueError, 'verified project picker'):
                app.verify_picker_handoff('Target')
            record['pid'] = 100
            record['command'] = '/other/generation/project-picker-gui'
            with self.assertRaisesRegex(ValueError, 'verified project picker'):
                app.verify_picker_handoff('Target')

    def test_hotkey_resolves_streams_outside_codex_and_refuses_ambiguous_workspace_names(self):
        other = {'id': str(uuid.uuid4()), 'name': 'Other'}
        stream = {'id': str(uuid.uuid4()), 'name': 'Demo'}
        with patch.object(app, 'PROJECT', PROJECT), \
             patch.object(app, 'read_registry', return_value=({'projects': [other]}, False)), \
             patch.object(app, 'read_stream_registry_view', return_value={'errors': [], 'streams': [stream]}):
            self.assertEqual(app.resolve_scope(workspace='Other · Demo'), (other, stream, 'Other · Demo'))
            self.assertEqual(app.PROJECT, other['id'])
            self.assertEqual(app.resolve_scope(workspace='Other · Demo · Editor'), (other, stream, 'Other · Demo'))
            spec = app.server_spec(stream, Path('/host'), 44101)
            self.assertEqual(spec['projectId'], other['id'])
        with patch.object(app, 'read_registry', return_value=({'projects': [other, other | {'id': str(uuid.uuid4())}]}, False)), \
             patch.object(app, 'read_stream_registry_view', return_value={'errors': [], 'streams': [stream]}):
            with self.assertRaisesRegex(ValueError, 'ambiguous'):
                app.resolve_scope(workspace='Other · Demo')

    def test_find_pi_requires_live_matching_stream_and_unique_workspace_window(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'PROJECT_OBJECT_RUNTIME_DIR': directory}):
            activity = Path(directory) / 'pi-activity'
            activity.mkdir()
            client = self.client(role='kitty')
            record = {'projectId': PROJECT, 'streamId': STREAM, 'pid': 100, 'processStartTime': '111',
                      'kittyPid': 123, 'kittyStartTime': '111'}
            file = activity / '100.json'
            with patch.object(app, 'process_start', return_value='111'):
                for changes, clients, expected in (
                    ({}, [client], client), ({'streamId': str(uuid.uuid4())}, [client], None),
                    ({'projectId': str(uuid.uuid4())}, [client], None),
                    ({'processStartTime': 'stale'}, [client], None),
                    ({}, [client | {'workspace': {'name': 'Other'}}], None),
                    ({}, [client, client | {'address': '0x456'}], None),
                ):
                    entries.atomic_write(file, record | changes)
                    self.assertEqual(app.find_pi(STREAM, 'Arcane Codex · Demo', clients), expected)

    def test_completed_close_invalidates_prelock_editor_request(self):
        source = Path(os.environ.get('PROJECT_WORKSPACE_EXEC_SOURCE',
            str(Path(__file__).resolve().parents[1] / 'project-object/bin/project-workspace-exec')))
        backend_source = source.with_name('.project-picker-tui-wrapped' if source.name.startswith('.') else 'project-picker-tui')
        api = app.runpy.run_path(str(backend_source))
        globals = api['close_workspace'].__globals__
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = root / 'arcane-authoring'
            project, stream = {'id': PROJECT, 'name': 'Arcane Codex'}, {'id': STREAM, 'name': 'Demo'}
            main, editor = 'Arcane Codex · Demo', 'Arcane Codex · Demo · Editor'
            original_lock = entries.locked
            @contextmanager
            def close_then_acquire(path, **kwargs):
                # Complete a real lifecycle lock/close wrapper after request
                # resolution but before authoring obtains its lock.
                api['close_workspace'](project, {'openWorkspaces': []}, stream)
                with original_lock(path, **kwargs):
                    yield
            closed = unittest.mock.Mock()
            with patch.dict(globals, {'RUNTIME_ROOT': root / 'project-object', 'DATA_ROOT': root / 'data',
                                     'REGISTRY_PATH': root / 'data/projects.json', '_close_workspace': closed}), \
                 patch.multiple(app, RUNTIME=runtime, STATE=root / 'state'), \
                 patch.object(app, 'resolve_scope', return_value=(project, stream, main)), \
                 patch.object(app, 'validate_editor_role', return_value=editor), \
                 patch.object(app, 'query', return_value={'name': main}), \
                 patch.object(app, 'entry_choices', return_value={'linked': STREAM}), \
                 patch.object(app, 'locked', side_effect=close_then_acquire), \
                 patch.object(app, 'ensure_entry') as bind, patch.object(app, 'desktop') as move:
                with self.assertRaisesRegex(ValueError, 'Stream closed after'):
                    app.open_view(argparse.Namespace(stream=None, no_focus=True, bind_page=None))
                closed.assert_called_once()
                bind.assert_not_called()
                move.assert_not_called()

    def test_stream_archived_before_lock_is_revalidated_without_opening_or_binding(self):
        main, editor = 'Arcane Codex · Demo', 'Arcane Codex · Demo · Editor'
        with tempfile.TemporaryDirectory() as directory:
            runtime = Path(directory) / 'runtime'
            calls = []
            def resolve(**kwargs):
                calls.append(kwargs)
                if len(calls) == 1:
                    return ({'id': PROJECT}, {'id': STREAM}, main)
                with self.assertRaises(BlockingIOError), entries.locked(runtime / (STREAM + '.lock'), nonblocking=True):
                    pass
                raise ValueError('Stream was archived')
            with patch.multiple(app, RUNTIME=runtime, STATE=Path(directory) / 'state'), \
                 patch.object(app, 'resolve_scope', side_effect=resolve), \
                 patch.object(app, 'validate_editor_role', return_value=editor), \
                 patch.object(app, 'query', return_value={'name': main}), \
                 patch.object(app, 'entry_choices', return_value={'linked': STREAM}), \
                 patch.object(app, 'ensure_entry') as bind, patch.object(app, 'desktop') as move:
                with self.assertRaisesRegex(ValueError, 'archived'):
                    app.open_view(argparse.Namespace(stream=None, no_focus=True, bind_page=None))
                bind.assert_not_called()
                move.assert_not_called()
                self.assertEqual(len(calls), 2)

    def test_shortcut_can_return_to_editor_while_startup_lock_is_busy(self):
        main, editor = 'Arcane Codex · Demo', 'Arcane Codex · Demo · Editor'
        with tempfile.TemporaryDirectory() as directory, patch.object(app, 'RUNTIME', Path(directory)), \
             patch.dict(os.environ, {'PI_CODING_AGENT': ''}), patch.object(sys, 'argv', ['arcane-authoring']), \
             patch.object(app, 'open_view', side_effect=BlockingIOError), \
             patch.object(app, 'query', return_value={'name': main}), \
             patch.object(app, 'resolve_scope', return_value=({}, {'id': STREAM}, main)), \
             patch.object(app, 'validate_editor_role', return_value=editor), \
             patch.object(app, 'desktop') as dispatch:
            entries.atomic_write(Path(directory) / (STREAM + '.windows.json'), {'editorWorkspace': editor})
            app.main()
            dispatch.assert_called_once_with('workspace', 'name:' + editor)

    def test_unowned_existing_editor_refused_before_binding_or_rearrangement(self):
        main, editor = 'Arcane Codex · Demo', 'Arcane Codex · Demo · Editor'
        client = self.client()
        client['workspace'] = {'name': editor}
        with tempfile.TemporaryDirectory() as directory, patch.multiple(app, RUNTIME=Path(directory) / 'runtime', STATE=Path(directory) / 'state'), \
             patch.object(app, 'resolve_scope', return_value=({'id': PROJECT}, {'id': STREAM}, main)), \
             patch.object(app, 'validate_editor_role', return_value=editor), \
             patch.object(app, 'query', side_effect=lambda name: [client] if name == 'clients' else {'name': main}), \
             patch.object(app, 'entry_choices', return_value={'linked': STREAM}), \
             patch.object(app, 'ensure_entry') as bind, patch.object(app, 'desktop') as move:
            with self.assertRaisesRegex(ValueError, 'unowned windows'):
                app.open_view(argparse.Namespace(stream=None, no_focus=True, bind_page=None))
            bind.assert_not_called()
            move.assert_not_called()

    def test_migration_moves_only_verified_authoring_panes_and_not_main_agent(self):
        main, editor = 'Arcane Codex · Demo', 'Arcane Codex · Demo · Editor'
        stream = {'id': STREAM, 'name': 'Demo'}
        pi = self.client(role='kitty')
        nvim = self.client('0x124', 'arcane-nvim-' + STREAM)
        preview = self.client('0x125', 'browser')
        preview['token'] = 'owned'
        clients = [pi, nvim, preview]
        def desktop(operation, argument):
            self.assertEqual(operation, 'movetoworkspacesilent')
            address = argument.split('address:')[1]
            next(c for c in clients if c['address'] == address)['workspace'] = {'name': editor}
        with patch.object(app, 'process_start', return_value='111'), \
             patch.object(app, 'query', return_value=clients), \
             patch.object(app, 'app_launch_matches', side_effect=lambda c, token: c.get('token') == token), \
             patch.object(app, 'desktop', side_effect=desktop) as move:
            state = {'pi': app.record_window(pi), 'nvim': app.record_window(nvim),
                     'preview': app.record_window(preview), 'previewLaunch': 'owned'}
            nvim['grouped'] = ['0x124']
            with self.assertRaisesRegex(ValueError, 'safely relocate'):
                app.migrate_owned_panes(state, stream, main, editor)
            move.assert_not_called()
            nvim['grouped'] = []
            app.migrate_owned_panes(state, stream, main, editor)
            self.assertEqual(move.call_count, 2)
            self.assertEqual(pi['workspace']['name'], main)
            self.assertEqual(nvim['workspace']['name'], editor)
            self.assertEqual(preview['workspace']['name'], editor)
            self.assertNotIn('pi', state)

    def test_editor_restoration_uses_only_owned_retained_sessions_and_avoids_live_duplicates(self):
        editor = 'Arcane Codex · Demo · Editor'
        window = {'class': 'arcane-pi-' + STREAM, 'workspace': {'name': editor}, 'piSessions': [{'sessionId': 'retained'}]}
        snapshot = {'windows': [window]}
        live = set()
        api = {'read_workspace_snapshot': lambda *_: snapshot, 'live_pi_session_ids': lambda *_: live,
               'session_id_exists': lambda *args: args[-1] in ('retained', 'second')}
        with patch.object(app.shutil, 'which', return_value='/package/bin/project-picker-tui'), \
             patch.object(app.runpy, 'run_path', return_value=api):
            self.assertEqual(app.restored_editor_pi({}, {'id': STREAM}, editor), ['--session', 'retained'])
            live.add('retained')
            self.assertEqual(app.restored_editor_pi({}, {'id': STREAM}, editor), [])
            live.clear()
            window['piSessions'].append({'sessionId': 'second'})
            with self.assertRaisesRegex(ValueError, 'Multiple retained'):
                app.restored_editor_pi({}, {'id': STREAM}, editor)
            window['class'] = 'kitty'
            self.assertEqual(app.restored_editor_pi({}, {'id': STREAM}, editor), [])

    def test_stable_distinct_ports_survive_reopen(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(app, 'STATE', Path(directory)):
            first = app.allocate_port(STREAM)
            self.assertEqual(app.allocate_port(STREAM), first)
            self.assertNotEqual(app.allocate_port(str(uuid.uuid4())), first)

    def test_established_editor_does_not_undo_a_manual_move_to_main(self):
        main, editor = 'Arcane Codex · Demo', 'Arcane Codex · Demo · Editor'
        pane = self.client(role='arcane-nvim-' + STREAM)
        with patch.object(app, 'process_start', return_value='111'), \
             patch.object(app, 'query', return_value=[pane]), \
             patch.object(app, 'desktop') as dispatch:
            state = {'editorWorkspace': editor, 'nvim': app.record_window(pane)}
            with self.assertRaisesRegex(ValueError, 'undo your move'):
                app.migrate_owned_panes(state, {'id': STREAM}, main, editor)
            dispatch.assert_not_called()

    def test_layout_preflights_every_pane_before_first_mutation(self):
        workspace = 'Arcane Codex · Demo'
        first, second = self.client('0x123'), self.client('0x124')
        second['grouped'] = ['0x124', '0x125']
        monitor = {'id': 1, 'width': 1920, 'height': 1080, 'scale': 1, 'x': 0, 'y': 0}
        def query(name):
            return {'clients': [first, second], 'workspaces': [{'name': workspace, 'monitorID': 1}],
                    'monitors': [monitor]}[name]
        with patch.object(app, 'process_start', return_value='111'), \
             patch.object(app, 'query', side_effect=query), patch.object(app, 'desktop') as dispatch:
            with self.assertRaisesRegex(ValueError, 'layout left unchanged'):
                app.arrange({'nvim': first, 'pi': second}, workspace)
            dispatch.assert_not_called()

    def test_companion_toggle_reuses_panes_and_leaves_main_agent_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            main, editor = 'Arcane Codex · Demo', 'Arcane Codex · Demo · Editor'
            project = {'id': PROJECT, 'name': 'Arcane Codex'}
            stream = {'id': STREAM, 'name': 'Demo'}
            main_pi = self.client(role='kitty')
            clients, active, ready = [main_pi], [main], [True]
            counter = [123]
            def launch(args, class_name, target, **kwargs):
                counter[0] += 1
                c = self.client('0x' + str(counter[0]), class_name)
                c['workspace'] = {'name': target}
                clients.append(c)
                return c
            def query(name):
                return {'clients': clients, 'activeworkspace': {'name': active[0]},
                        'activewindow': {'address': main_pi['address']}}[name]
            def desktop(operation, argument):
                if operation == 'workspace':
                    active[0] = argument.removeprefix('name:')
            def run(args, **kwargs):
                if args[:2] == ['project-picker-tui', '--restore-main']:
                    self.assertIn('--requested-at', args)
                    self.assertIn('--origin', args)
                    active[0] = main
                if args[:2] == ['project-browser', 'open']:
                    c = self.client('0x999', 'browser')
                    c['workspace'] = {'name': kwargs['env']['PROJECT_OBJECT_LAUNCH_WORKSPACE_NAME']}
                    c['token'] = kwargs['env']['PROJECT_OBJECT_LAUNCH_ID']
                    clients.append(c)
                return ''
            def find(stream_id, workspace, candidates, preferred=None):
                return next((c for c in candidates if ready[0] and c['class'] == 'arcane-pi-' + STREAM
                             and c['workspace']['name'] == workspace), None)
            args = argparse.Namespace(stream=None, no_focus=False, bind_page=None)
            with patch.multiple(app, RUNTIME=root / 'runtime', STATE=root / 'state'), \
                 patch.dict(os.environ, {'PI_CODING_AGENT': ''}), \
                 patch.object(app, 'resolve_scope', return_value=(project, stream, main)), \
                 patch.object(app, 'validate_editor_role', return_value=editor), \
                 patch.object(app, 'select_code', return_value=root), \
                 patch.object(app, 'restored_editor_pi', return_value=[]), \
                 patch.object(app, 'entry_choices', return_value={'linked': STREAM}), \
                 patch.object(app, 'ensure_entry', return_value={'id': STREAM, 'file': str(root / 'index.mdx')}), \
                 patch.object(app, 'ensure_server', return_value=44100), \
                 patch.object(app, 'find_pi', side_effect=find), \
                 patch.object(app, 'query', side_effect=query), \
                 patch.object(app, 'desktop', side_effect=desktop), \
                 patch.object(app, 'process_start', return_value='111'), \
                 patch.object(app, 'launch_terminal', side_effect=launch) as terminal, \
                 patch.object(app, 'run', side_effect=run) as commands, \
                 patch.object(app, 'app_launch_matches', side_effect=lambda c, token: c.get('token') == token), \
                 patch.object(app, 'arrange', return_value={}) as arrange:
                app.open_view(args)
                self.assertEqual(active[0], editor)
                self.assertEqual(terminal.call_count, 2)
                self.assertEqual(len(clients), 4)
                self.assertEqual(main_pi['workspace']['name'], main)
                self.assertNotIn(main_pi, arrange.call_args.args[0].values())
                agent = terminal.call_args_list[0]
                self.assertEqual(agent.args[0], ['project-terminal', '--project-id', PROJECT, '--stream-id', STREAM,
                    '--class', 'arcane-pi-' + STREAM, '--directory', str(root), '--', 'pi'])
                self.assertEqual(agent.args[2], editor)
                self.assertTrue(agent.kwargs['from_hotkey'])
                app.open_view(args)  # Editor → main, no layout or duplicate launch.
                self.assertEqual(active[0], main)
                self.assertEqual(arrange.call_count, 1)
                app.open_view(args)  # Main → same Editor panes.
                self.assertEqual(active[0], editor)
                self.assertEqual(terminal.call_count, 2)
                self.assertEqual(sum(call.args[0][:2] == ['project-browser', 'open'] for call in commands.call_args_list), 1)
                app.open_view(args)
                clients[:] = [c for c in clients if not c['class'].startswith('arcane-nvim-')]
                app.open_view(args)
                self.assertEqual(terminal.call_count, 3)  # Only the missing editor.
                self.assertEqual(len(clients), 4)
                app.open_view(args)
                ready[0] = False
                with self.assertRaisesRegex(ValueError, 'activity record'):
                    app.open_view(args)
                self.assertEqual(terminal.call_count, 3)
                # Explicit agent handoff proves source identity, then detaches
                # routing to the paired Editor without stealing workspace focus.
                ready[0], active[0] = True, main
                args.stream, args.no_focus = STREAM, True
                with patch.object(app, 'verify_invoking_workspace', return_value=main) as proof, \
                     patch.object(app, 'detach_picker_handoff') as detach:
                    app.open_view(args)
                    proof.assert_called_once_with((main, editor))
                    detach.assert_called_once_with()
                self.assertEqual(active[0], main)
                self.assertEqual(terminal.call_count, 3)
                # E04: exhaust pane presence, repair only missing panes, then
                # repeat the round trip. Surviving panes retain identity.
                args.stream, args.no_focus = None, False
                for mask in range(8):
                    with self.subTest(mask=mask):
                        active[0] = main
                        panes = [next(c for c in clients if c['class'].startswith(prefix))
                                 for prefix in ('arcane-nvim-', 'arcane-pi-', 'browser')]
                        keep = [c for bit, c in enumerate(panes) if mask & (1 << bit)]
                        clients[:] = [main_pi, *keep]
                        before = terminal.call_count
                        app.open_view(args)
                        self.assertEqual(active[0], editor)
                        self.assertEqual(len(clients), 4)
                        self.assertTrue(all(c in clients for c in keep))
                        self.assertEqual(terminal.call_count - before,
                                         int(not mask & 1) + int(not mask & 2))
                        app.open_view(args)
                        self.assertEqual(active[0], main)
                        app.open_view(args)
                        self.assertEqual(len(clients), 4)


if __name__ == '__main__':
    unittest.main()
