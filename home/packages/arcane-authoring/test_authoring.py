import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import tempfile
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

    def test_damaged_project_registry_keeps_dolphin_but_refuses_explicit_scope(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(app, 'DATA', Path(directory)):
            for content in (b'{', json.dumps({'version': 1, 'projects': [{'id': 'invalid'}]}).encode(), b'\xff'):
                (Path(directory) / 'projects.json').write_bytes(content)
                with self.subTest(content=content), \
                     patch.object(app, 'query', return_value={'name': 'Other project · Stream'}), \
                     patch.object(app.subprocess, 'Popen') as launch, \
                     patch.object(app, 'ensure_entry') as create:
                    app.open_view(argparse.Namespace(stream=None))
                    launch.assert_called_once_with(['dolphin'], start_new_session=True)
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

    def test_stable_distinct_ports_survive_reopen(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(app, 'STATE', Path(directory)):
            first = app.allocate_port(STREAM)
            self.assertEqual(app.allocate_port(STREAM), first)
            self.assertNotEqual(app.allocate_port(str(uuid.uuid4())), first)

    def test_existing_pi_and_open_windows_are_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = 'Arcane Codex · Demo'
            stream = {'id': STREAM, 'name': 'Demo'}
            pi = self.client(role='kitty')
            clients = [pi]
            def launch(args, class_name, target, **kwargs):
                c = self.client('0x' + str(len(clients) + 123), class_name)
                clients.append(c)
                return c
            def query(name):
                return {'clients': clients, 'activeworkspace': {'name': workspace},
                        'activewindow': {'address': pi['address']}}[name]
            def run(args, **kwargs):
                if args[:2] == ['project-browser', 'open']:
                    c = self.client('0x999', 'browser')
                    c['token'] = kwargs['env']['PROJECT_OBJECT_LAUNCH_ID']
                    clients.append(c)
                return ''
            args = argparse.Namespace(stream=STREAM, no_focus=True, bind_page=None)
            with patch.multiple(app, RUNTIME=root / 'runtime', STATE=root / 'state'), \
                 patch.object(app, 'resolve_scope', return_value=({}, stream, workspace)), \
                 patch.object(app, 'select_code', return_value=root), \
                 patch.object(app, 'verify_invoking_workspace'), \
                 patch.object(app, 'ensure_entry', return_value={'id': STREAM, 'file': str(root / 'index.mdx')}), \
                 patch.object(app, 'ensure_server', return_value=44100) as server, \
                 patch.object(app, 'find_pi', return_value=pi), \
                 patch.object(app, 'query', side_effect=query), \
                 patch.object(app, 'process_start', return_value='111'), \
                 patch.object(app, 'launch_terminal', side_effect=launch) as terminal, \
                 patch.object(app, 'run', side_effect=run) as commands, \
                 patch.object(app, 'app_launch_matches', side_effect=lambda c, token: c.get('token') == token), \
                 patch.object(app, 'arrange', return_value={}) as arrange:
                app.open_view(args)
                app.open_view(args)
                self.assertEqual(terminal.call_count, 1)  # Neovim only, no new Pi.
                self.assertEqual(len(clients), 3)
                self.assertEqual(sum(call.args[0][:2] == ['project-browser', 'open'] for call in commands.call_args_list), 1)
                self.assertEqual(arrange.call_args.args[0]['pi']['address'], pi['address'])
                self.assertEqual(set(arrange.call_args.args[0]), {'nvim', 'pi', 'preview'})
                # Closing just Neovim reopens only that pane, not Pi or browser.
                clients[:] = [c for c in clients if not c['class'].startswith('arcane-nvim-')]
                args.stream = None  # Compositor hotkey reuses its captured workspace.
                app.open_view(args)
                self.assertEqual(terminal.call_count, 2)
                self.assertTrue(terminal.call_args.kwargs['from_hotkey'])
                self.assertEqual(len(clients), 3)


if __name__ == '__main__':
    unittest.main()
