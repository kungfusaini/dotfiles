"""Stream Editor companions keep one scope but two desktop locations."""
import ast
import copy
from contextlib import contextmanager
import fcntl
import json
import sys
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from test_picker import ROOT, load_picker
sys.path.insert(0, str(ROOT / 'lib'))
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
        for window in windows:
            window.update(pid=123, **{'class': 'kitty'})
        commands = []
        def run(command):
            commands.append(command)
            if 'closewindow' in command:
                address = command[-1].removeprefix('address:')
                windows[:] = [window for window in windows if window['address'] != address]
            snapshot = {'version': 1, 'projectId': self.project['id'], 'streamId': self.stream['id'], 'scope': 'stream', 'windows': []}
            return SimpleNamespace(returncode=0, stderr='', stdout=json.dumps(snapshot))
        with mock.patch.object(self.backend, 'process_start_time', return_value='10'), \
             mock.patch.object(self.backend, 'stream_home', return_value=self.root / 'stream'), \
             mock.patch.object(self.backend, 'live_workspace_exists', return_value=True), \
             mock.patch.object(self.backend, 'hypr_json', return_value=windows), \
             mock.patch.object(self.backend, 'active_workspace_name', return_value=self.editor), \
             mock.patch.object(self.backend, 'captured_pi_processes', return_value=[]), \
             mock.patch.object(self.backend, 'run', side_effect=run), \
             mock.patch.object(self.backend, 'write_json_atomic'):
            self.backend.close_workspace(self.project, session, self.stream)
        self.assertEqual([c['address'] for c in windows], ['0xccc', '0xddd'])
        self.assertEqual(session['openWorkspaces'], [])
        self.assertGreaterEqual(sum(command[0] == self.backend.PROJECT_SNAPSHOT for command in commands), 2)
        self.assertFalse(any(command[-1] == 'previous' for command in commands))

    def test_close_refuses_while_authoring_is_starting(self):
        directory = self.backend.RUNTIME_ROOT.parent / 'arcane-authoring'
        directory.mkdir()
        with (directory / (self.stream['id'] + '.lock')).open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with mock.patch.object(self.backend, '_close_workspace') as close:
                with self.assertRaisesRegex(RuntimeError, 'still opening or closing'):
                    self.backend.close_workspace(self.project, {'openWorkspaces': []}, self.stream)
                close.assert_not_called()

    def test_first_close_creates_and_holds_the_same_lock_before_snapshot(self):
        path = self.backend.RUNTIME_ROOT.parent / 'arcane-authoring' / (self.stream['id'] + '.lock')
        def close(*_, **kwargs):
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

    def agent(self, pid, workspace, state='idle', completed='200:1'):
        return ({'pid': pid + 1000, 'state': state, 'kittyPid': pid, 'kittyStartTime': '100',
                 'processStartTime': '50', 'completedRun': completed, 'sessionId': 'session-' + str(pid)},
                {'pid': pid, 'mapped': True, 'workspace': {'name': workspace}})

    @contextmanager
    def navigation(self, records, clients):
        namespace = self.gui('refresh_attention_stack', 'jump_next_attention', 'load_agent_activity')
        scope = self.backend.stream_scope(self.project, self.stream)
        session = {'openWorkspaces': [scope]}
        live = [{'name': self.main}, {'name': self.editor}]
        app = SimpleNamespace(registry={'projects': [self.project]}, destructive_action_pending=False,
            context_targets=lambda: [(self.project, self.stream)], expanded_project_ids=set(),
            context_key=lambda p, s=None: (p['id'], s['id'] if s else None), attention_stack=AttentionStack(),
            save_picker_state=mock.Mock(), dismiss_window=mock.Mock(), show_workspace_label=mock.Mock())
        app.load_agent_activity = lambda: namespace['load_agent_activity'](app)
        app.refresh_attention_stack = lambda activity: namespace['refresh_attention_stack'](app, activity)
        with mock.patch.object(self.backend, 'load_registry', return_value=app.registry), \
             mock.patch.object(self.backend, 'load_session', return_value=session), \
             mock.patch.object(self.backend, 'reconcile_session', side_effect=lambda _, value: value), \
             mock.patch.object(self.backend, 'active_workspace_name', return_value='Elsewhere') as active, \
             mock.patch.object(self.backend, 'load_agent_records', side_effect=lambda _: [(self.project, self.stream, record) for record in records]), \
             mock.patch.object(self.backend, 'process_start_time', return_value='100'), \
             mock.patch.object(self.backend, 'hypr_json', side_effect=lambda name: clients if name == 'clients' else live), \
             mock.patch.object(self.backend, 'run', return_value=SimpleNamespace(returncode=0)) as run, \
             mock.patch.object(self.backend, 'notify_warning'):
            yield app, lambda direction=1: namespace['jump_next_attention'](app, direction), active, run, live, session

    def test_mixed_main_editor_readiness_is_independent(self):
        for main_state, editor_state, target in [('working', 'idle', self.editor),
                ('idle', 'working', self.main), ('idle', 'idle', self.editor), ('working', 'working', None)]:
            with self.subTest(main=main_state, editor=editor_state):
                main, a = self.agent(122, self.main, main_state, '100:1')
                editor, b = self.agent(123, self.editor, editor_state, '200:1')
                with self.navigation([main, editor], [a, b]) as (app, jump, active, run, _, _session):
                    jump()
                    if target:
                        run.assert_called_once_with([self.backend.HYPRCTL, 'dispatch', 'workspace', 'name:' + target])
                    else:
                        run.assert_not_called()
                    self.assertEqual(app.agent_activity[('p', 's')], {main_state, editor_state})
                    self.assertEqual(len(app.loaded_agent_completions), 1)  # Same scope identity/notifications.

    def test_both_ready_are_distinct_stops_and_visits_do_not_consume(self):
        main, a = self.agent(122, self.main, completed='100:1')
        editor, b = self.agent(123, self.editor, completed='200:1')
        with self.navigation([main, editor], [a, b]) as (app, jump, active, run, live, session):
            for current, target, direction in [(self.main, self.editor, 1), (self.editor, self.main, 1),
                    (self.main, self.editor, -1), (self.editor, self.main, -1), (self.main, self.editor, 1)]:
                active.return_value = current
                run.reset_mock()
                jump(direction)
                run.assert_called_once_with([self.backend.HYPRCTL, 'dispatch', 'workspace', 'name:' + target])
                self.assertEqual(len(app.attention_stack.pending), 2)
            main['completedRun'] = '300:1'
            editor['updatedAt'] = '9999999999999'
            active.return_value = 'Elsewhere'
            run.reset_mock()
            jump()
            run.assert_called_once_with([self.backend.HYPRCTL, 'dispatch', 'workspace', 'name:' + self.main])
            live[:] = [{'name': self.main}]
            active.return_value = self.main
            run.reset_mock()
            jump()
            run.assert_not_called()
            jump(-1)
            run.assert_not_called()
            self.assertEqual(len(app.attention_stack.pending), 1)
            session['openWorkspaces'].clear()
            active.return_value = 'Elsewhere'
            jump()
            self.assertEqual(len(app.attention_stack.pending), 0)

    def test_multiple_agents_share_one_stop_and_block_only_their_workspace(self):
        idle, a = self.agent(122, self.main, completed='100:1')
        worker, b = self.agent(124, self.main, 'working', '150:1')
        editor, c = self.agent(123, self.editor, completed='200:1')
        with self.navigation([idle, worker, editor], [a, b, c]) as (app, jump, active, run, _, _session):
            jump()
            self.assertEqual(set(app.attention_stack.pending), {('p', 's', self.editor)})
            worker['state'] = 'idle'
            worker['completedRun'] = '300:1'
            run.reset_mock()
            jump()
            self.assertEqual(set(app.attention_stack.pending), {('p', 's', self.main), ('p', 's', self.editor)})
            run.assert_called_once_with([self.backend.HYPRCTL, 'dispatch', 'workspace', 'name:' + self.main])

    def test_unproved_locations_never_create_phantom_ready_stops(self):
        for fault in ('stale', 'moved', 'unmapped', 'ambiguous'):
            main, a = self.agent(122, self.main, 'working')
            editor, b = self.agent(123, self.editor)
            clients = [a, b]
            if fault == 'stale':
                main['kittyStartTime'] = 'stale'
            elif fault == 'moved':
                a['workspace']['name'] = 'Other'
            elif fault == 'unmapped':
                a['mapped'] = False
            else:
                clients.append(copy.deepcopy(a))
            with self.subTest(fault=fault), self.navigation([main, editor], clients) as (app, jump, _, run, _live, _session):
                jump()
                run.assert_not_called()  # Unlocated worker must not make a location falsely settled.
                main['state'] = 'idle'
                jump()
                run.assert_called_once_with([self.backend.HYPRCTL, 'dispatch', 'workspace', 'name:' + self.editor])
                self.assertEqual(set(app.attention_stack.pending), {('p', 's', self.editor)})

    def test_legacy_idle_record_remains_main_only(self):
        record = {'pid': 10, 'state': 'idle'}
        with self.navigation([record], []) as (app, jump, _, run, _live, _session):
            jump()
            run.assert_called_once_with([self.backend.HYPRCTL, 'dispatch', 'workspace', 'name:' + self.main])
            self.assertEqual(set(app.attention_stack.pending), {('p', 's', self.main)})


if __name__ == '__main__':
    unittest.main()
