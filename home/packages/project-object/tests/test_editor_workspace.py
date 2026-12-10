"""Stream Editor companions keep one scope but two desktop locations."""
import ast
import copy
import fcntl
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from test_picker import ROOT, load_picker
from attention_stack import AttentionStack
from project_object import stream_editor_workspace_name, validate_stream_editor_workspace, RegistryError


class EditorWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.backend = load_picker(self.root)
        self.project = {'id': 'p', 'name': 'Codex', 'mainDirectory': str(self.root)}
        self.stream = {'id': 's', 'name': 'Music'}
        self.main, self.editor = self.backend.scope_workspace_names(self.project, self.stream)

    def test_editor_is_stream_specific_but_browser_stays_project_specific(self):
        self.assertEqual((self.main, self.editor), ('Codex · Music', 'Codex · Music · Editor'))
        self.assertNotEqual(self.editor, stream_editor_workspace_name('Codex', 'Painting'))
        self.assertEqual(self.backend.project_browser_workspace_name(self.project), 'Codex · Browser')

    def test_editor_only_scope_is_retained_and_marked_current(self):
        scope = self.backend.stream_scope(self.project, self.stream)
        session = {'openWorkspaces': [scope]}
        with mock.patch.object(self.backend, 'hypr_json', return_value=[{'name': self.editor}]), \
             mock.patch.object(self.backend, 'load_stream_registry_view', return_value={'streams': [self.stream], 'errors': []}), \
             mock.patch.object(self.backend, 'write_json_atomic') as write:
            self.assertEqual(self.backend.reconcile_session({'projects': [self.project]}, session), session)
            write.assert_not_called()
        self.assertEqual(self.backend.stream_picker_items(self.project, {'streams': [self.stream]}, session, self.editor), [(self.stream, 'current')])

    def test_agent_location_uses_live_unique_kitty_and_only_owned_workspaces(self):
        record = {'kittyPid': 123, 'kittyStartTime': '100'}
        client = {'pid': 123, 'mapped': True, 'workspace': {'name': self.editor}}
        with mock.patch.object(self.backend, 'process_start_time', return_value='100'):
            self.assertEqual(self.backend.agent_workspace(self.project, self.stream, record, [client]), self.editor)
            self.assertIsNone(self.backend.agent_workspace(self.project, self.stream, record, [client, client]))
            self.assertIsNone(self.backend.agent_workspace(self.project, self.stream, record, [client | {'workspace': {'name': 'Other'}}]))
            self.assertIsNone(self.backend.agent_workspace(self.project, self.stream, record | {'kittyStartTime': 'stale'}, [client]))
            browser = client | {'workspace': {'name': 'Codex · Browser'}}
            self.assertEqual(self.backend.agent_workspace(self.project, None, record, [browser]), 'Codex · Browser')
            self.assertIsNone(self.backend.agent_workspace(self.project, self.stream, record, [browser]))

    def test_snapshot_close_targets_both_locations_not_browser_or_other_stream(self):
        scope = self.backend.stream_scope(self.project, self.stream)
        session = {'openWorkspaces': [scope]}
        windows = [{'address': '0xaaa', 'workspace': {'name': self.main}},
                   {'address': '0xbbb', 'workspace': {'name': self.editor}},
                   {'address': '0xccc', 'workspace': {'name': 'Codex · Browser'}},
                   {'address': '0xddd', 'workspace': {'name': 'Codex · Painting · Editor'}}]
        commands = []
        def run(command):
            commands.append(command)
            if 'closewindow' in command:
                address = command[-1].removeprefix('address:')
                windows[:] = [window for window in windows if window['address'] != address]
            return SimpleNamespace(returncode=0, stderr='')
        with mock.patch.object(self.backend, 'live_workspace_exists', return_value=True), \
             mock.patch.object(self.backend, 'hypr_json', return_value=windows), \
             mock.patch.object(self.backend, 'active_workspace_name', return_value=self.editor), \
             mock.patch.object(self.backend, 'captured_pi_processes', return_value=[]), \
             mock.patch.object(self.backend, 'run', side_effect=run), \
             mock.patch.object(self.backend, 'write_json_atomic'):
            self.backend.close_workspace(self.project, session, self.stream)
        self.assertEqual([c['address'] for c in windows], ['0xccc', '0xddd'])
        self.assertEqual(session['openWorkspaces'], [])
        self.assertEqual(sum(command[0] == self.backend.PROJECT_SNAPSHOT for command in commands), 2)

    def test_close_refuses_while_authoring_is_starting(self):
        directory = self.backend.RUNTIME_ROOT.parent / 'arcane-authoring'
        directory.mkdir()
        with (directory / (self.stream['id'] + '.lock')).open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with mock.patch.object(self.backend, '_close_workspace') as close:
                with self.assertRaisesRegex(RuntimeError, 'still opening'):
                    self.backend.close_workspace(self.project, {'openWorkspaces': []}, self.stream)
                close.assert_not_called()

    def test_first_close_creates_and_holds_the_same_lock_before_snapshot(self):
        path = self.backend.RUNTIME_ROOT.parent / 'arcane-authoring' / (self.stream['id'] + '.lock')
        def close(*_):
            self.assertTrue(path.is_file())
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertTrue(path.read_bytes().strip().isdigit())
            with path.open('r+') as other:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with mock.patch.object(self.backend, '_close_workspace', side_effect=close) as operation:
            self.backend.close_workspace(self.project, {'openWorkspaces': []}, self.stream)
            operation.assert_called_once()

    def test_archive_holds_authoring_lock_through_registry_commit(self):
        path = self.backend.RUNTIME_ROOT.parent / 'arcane-authoring' / (self.stream['id'] + '.lock')
        def write(*_):
            with path.open('r+') as other:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stream = self.stream | {'archivedAt': None}
        with mock.patch.object(self.backend, 'close_stream') as close, \
             mock.patch.object(self.backend, 'project_home', return_value=self.root / 'home'), \
             mock.patch.object(self.backend, 'write_json_atomic', side_effect=write):
            self.backend.archive_stream(self.project, stream, {'streams': [stream]}, {'openWorkspaces': []})
            close.assert_called_once_with(self.project, stream, {'openWorkspaces': []}, authoring_locked=True)
        self.assertTrue(stream['archivedAt'])

    def test_existing_registered_role_collision_fails_before_close(self):
        other = {'id': 'other', 'name': 'Music · Editor'}
        registry = {'projects': [self.project]}
        with mock.patch('project_object.read_stream_registry_view', return_value={'streams': [self.stream, other], 'errors': []}):
            for selected in (self.stream, other):
                with self.assertRaisesRegex(RegistryError, 'another stream'):
                    validate_stream_editor_workspace(self.root, registry, self.project, selected)
            with mock.patch.object(self.backend, 'read_registry', return_value=(registry, False)), \
                 mock.patch.object(self.backend, 'close_browser_workspace') as browser, \
                 mock.patch.object(self.backend, '_close_workspace') as close:
                with self.assertRaises(RegistryError):
                    self.backend.close_stream(self.project, self.stream, {'openWorkspaces': []})
                browser.assert_not_called()
                close.assert_not_called()

    def test_main_restoration_does_not_pull_editor_sessions_onto_main(self):
        window = {'class': 'kitty', 'workspace': {'name': self.editor}, 'piSessions': [{'sessionId': 'editor-session'}]}
        with mock.patch.object(self.backend, 'read_workspace_snapshot', return_value={'windows': [window]}), \
             mock.patch.object(self.backend, 'live_pi_session_ids', return_value=set()), \
             mock.patch.object(self.backend, 'session_id_exists', return_value=True):
            self.assertEqual(self.backend.restored_pi_plan(self.project, self.stream), {'sessionIds': [], 'unsupported': 0})

    def gui(self, *names):
        path = ROOT / 'bin/project-picker-gui'
        tree = ast.parse(path.read_text())
        cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'PickerApplication')
        methods = [copy.deepcopy(node) for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in names]
        namespace = {'backend': self.backend, 'AttentionStack': AttentionStack, 'GLib': SimpleNamespace(SOURCE_CONTINUE=True)}
        exec(compile(ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[])), str(path), 'exec'), namespace)
        return namespace

    def test_ready_navigation_reaches_editor_even_from_same_stream_main(self):
        namespace = self.gui('refresh_attention_stack', 'jump_next_attention', 'load_agent_activity')
        record = {'pid': 10, 'state': 'idle', 'kittyPid': 123, 'kittyStartTime': '100',
                  'processStartTime': '50', 'completedRun': '200:1', 'sessionId': 'editor-session'}
        client = {'pid': 123, 'mapped': True, 'workspace': {'name': self.editor}}
        scope = self.backend.stream_scope(self.project, self.stream)
        app = SimpleNamespace(registry={'projects': [self.project]}, destructive_action_pending=False,
            context_targets=lambda: [(self.project, self.stream)], expanded_project_ids=set(),
            context_key=lambda p, s=None: (p['id'], s['id'] if s else None), attention_stack=AttentionStack(),
            save_picker_state=mock.Mock(), dismiss_window=mock.Mock(), show_workspace_label=mock.Mock())
        app.load_agent_activity = lambda: namespace['load_agent_activity'](app)
        app.refresh_attention_stack = lambda activity: namespace['refresh_attention_stack'](app, activity)
        with mock.patch.object(self.backend, 'load_registry', return_value=app.registry), \
             mock.patch.object(self.backend, 'load_session', return_value={'openWorkspaces': [scope]}), \
             mock.patch.object(self.backend, 'reconcile_session', side_effect=lambda _, session: session), \
             mock.patch.object(self.backend, 'active_workspace_name', return_value=self.main) as active, \
             mock.patch.object(self.backend, 'load_agent_records', return_value=[(self.project, self.stream, record)]), \
             mock.patch.object(self.backend, 'process_start_time', return_value='100'), \
             mock.patch.object(self.backend, 'hypr_json', side_effect=lambda name: [client] if name == 'clients' else [{'name': self.main}, {'name': self.editor}]), \
             mock.patch.object(self.backend, 'run', return_value=SimpleNamespace(returncode=0)) as run, \
             mock.patch.object(self.backend, 'notify_warning'):
            namespace['jump_next_attention'](app)
            run.assert_called_once_with([self.backend.HYPRCTL, 'dispatch', 'workspace', 'name:' + self.editor])
            self.assertEqual(app.loaded_agent_workspaces[('p', 's')], self.editor)
            run.reset_mock()
            active.return_value = self.editor
            namespace['jump_next_attention'](app)
            run.assert_not_called()  # No other ready workspace; don't jump to main.
            active.return_value = self.main
            record['state'] = 'working'
            namespace['jump_next_attention'](app)
            run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
