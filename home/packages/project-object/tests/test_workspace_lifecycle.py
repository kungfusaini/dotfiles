"""Composed regressions for doc-5's stream main/Editor lifecycle contract.

Only isolated stores, fake compositor commands and fake signal boundaries are
used here. These tests do not claim real compositor or arbitrary-app restoration.
"""
import copy
from contextlib import ExitStack
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock
import uuid

from test_picker import load_picker
import tempfile


class WorkspaceLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.b = load_picker(self.root)
        self.project = {'id': str(uuid.uuid4()), 'name': 'Project', 'mainDirectory': str(self.root)}
        self.stream = {'id': str(uuid.uuid4()), 'name': 'Work', 'mainDirectory': str(self.root)}
        self.main, self.editor = self.b.scope_workspace_names(self.project, self.stream)
        self.scope = self.b.stream_scope(self.project, self.stream)
        self.session = {'version': 2, 'hyprlandInstance': 'test-instance', 'openWorkspaces': [self.scope]}
        self.clients = [self.window('0xa', self.main), self.window('0xb', self.editor)]
        self.active = self.editor
        self.commands = []
        self.capture_counter = 0
        self.refuse = set()
        self.processes = []
        self.snapshot_hook = None
        self.close_hook = None
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(mock.patch.object(self.b, 'read_registry', return_value=({'projects': [self.project]}, False)))
        self.stack.enter_context(mock.patch.object(self.b, 'validate_stream_editor_workspace', return_value=self.editor))
        self.stack.enter_context(mock.patch.object(self.b, 'process_start_time', return_value='10'))
        self.stack.enter_context(mock.patch.object(self.b, 'hypr_json', side_effect=self.query))
        self.stack.enter_context(mock.patch.object(self.b, 'active_workspace_name', side_effect=lambda: self.active))
        self.stack.enter_context(mock.patch.object(self.b, 'live_workspace_exists', side_effect=lambda n: any(c['workspace']['name'] == n for c in self.clients)))
        self.stack.enter_context(mock.patch.object(self.b, 'run', side_effect=self.run_command))
        self.stack.enter_context(mock.patch.object(self.b, 'request_pi_quiescence', return_value=[]))
        self.stack.enter_context(mock.patch.object(self.b.os, 'pidfd_open', return_value=999))
        self.signals = self.stack.enter_context(mock.patch.object(self.b.signal, 'pidfd_send_signal'))
        self.stack.enter_context(mock.patch.object(self.b.os, 'close', wraps=self.b.os.close))
        self.b.initialize_stream_home(self.project, self.stream)

    def window(self, address, workspace, session=None):
        window = {'address': address, 'pid': 123, 'class': 'kitty', 'mapped': True, 'workspace': {'name': workspace}}
        if session:
            window['piSessions'] = [{'sessionId': session}]
        return window

    def query(self, subject):
        if subject == 'clients':
            return copy.deepcopy(self.clients)
        if subject == 'activewindow':
            return {}
        if subject == 'workspaces':
            return [{'name': n} for n in sorted({c['workspace']['name'] for c in self.clients})]
        raise AssertionError(subject)

    def run_command(self, command):
        self.commands.append(command)
        if command[0] == self.b.PROJECT_SNAPSHOT:
            if self.snapshot_hook:
                self.snapshot_hook()
            self.capture_counter += 1
            value = {'version': 1, 'capturedAt': f'2026-12-10T00:00:00.{self.capture_counter:06d}Z',
                     'projectId': self.project['id'], 'streamId': self.stream['id'],
                     'scope': 'stream', 'piProcesses': copy.deepcopy(self.processes),
                     'windows': copy.deepcopy([{**c, 'order': i} for i, c in enumerate(self.clients)
                                               if c['workspace']['name'] in (self.main, self.editor)])}
            return SimpleNamespace(returncode=0, stdout=json.dumps(value), stderr='')
        if command[1:3] == ['dispatch', 'workspace']:
            self.active = command[-1].removeprefix('name:')
        if command[1:3] == ['dispatch', 'closewindow']:
            address = command[-1].removeprefix('address:')
            if self.close_hook:
                self.close_hook(address)
            if address not in self.refuse:
                self.clients[:] = [c for c in self.clients if c['address'] != address]
        return SimpleNamespace(returncode=0, stdout='ok', stderr='')

    def close(self):
        self.b.close_workspace(self.project, self.session, self.stream)

    def test_C01_C13_whole_stream_close_never_lands_in_paired_workspace(self):
        self.clients.append(self.window('0xc', 'Other'))
        self.close()
        self.assertEqual([c['address'] for c in self.clients], ['0xc'])
        self.assertEqual(self.active, 'Other')
        self.assertNotIn(self.scope, self.session['openWorkspaces'])
        self.assertFalse(any(c[-1] == 'previous' for c in self.commands))

    def test_C02_unrelated_current_workspace_is_not_switched(self):
        self.active = 'Other'
        self.close()
        self.assertEqual(self.active, 'Other')
        self.assertFalse(any(c[1:3] == ['dispatch', 'workspace'] for c in self.commands))

    def test_C04_busy_refusal_precedes_browser_closure(self):
        def busy():
            raise RuntimeError('Pi is still working')
        self.snapshot_hook = busy
        with mock.patch.object(self.b, 'close_browser_workspace') as browser:
            with self.assertRaisesRegex(RuntimeError, 'still working'):
                self.b.close_stream(self.project, self.stream, self.session)
            browser.assert_not_called()
        self.assertEqual(len(self.clients), 2)

    def test_C06_new_process_between_captures_refuses_before_close(self):
        calls = [0]
        def arrive():
            calls[0] += 1
            if calls[0] == 2:
                self.processes.append({'pid': 456, 'startTime': '10'})
        self.snapshot_hook = arrive
        with self.assertRaisesRegex(RuntimeError, 'new Pi'):
            self.close()
        self.assertFalse(any('closewindow' in c for c in self.commands))

    def test_C06_new_window_between_captures_refuses_before_close(self):
        calls = [0]
        def arrive():
            calls[0] += 1
            if calls[0] == 2:
                self.clients.append(self.window('0xc', self.main))
        self.snapshot_hook = arrive
        with self.assertRaisesRegex(RuntimeError, 'Windows changed'):
            self.close()
        self.assertFalse(any('closewindow' in c for c in self.commands))

    def test_C09_C10_partial_retry_retains_both_conversations_and_restores_main_only(self):
        self.clients[0]['piSessions'] = [{'sessionId': 'main-chat'}]
        self.clients[1]['piSessions'] = [{'sessionId': 'editor-chat'}]
        self.refuse = {'0xb'}
        ticks = iter(range(100))
        with mock.patch.object(self.b.time, 'monotonic', side_effect=lambda: next(ticks)):
            with self.assertRaisesRegex(RuntimeError, 'remain open'):
                self.close()
        saved = self.b.read_workspace_snapshot(self.project, self.stream)
        self.assertEqual({w['piSessions'][0]['sessionId'] for w in saved['windows']}, {'main-chat', 'editor-chat'})
        self.assertIn(self.scope, self.session['openWorkspaces'])
        self.refuse.clear()
        self.close()
        saved = self.b.read_workspace_snapshot(self.project, self.stream)
        self.assertEqual({w['piSessions'][0]['sessionId'] for w in saved['windows']}, {'main-chat', 'editor-chat'})
        with mock.patch.object(self.b, 'live_pi_session_ids', return_value=set()), mock.patch.object(self.b, 'session_id_exists', return_value=True):
            plan = self.b.restored_pi_plan(self.project, self.stream)
        self.assertEqual(plan['sessionIds'], ['main-chat'])
        self.assertFalse((self.b.stream_home(self.project, self.stream) / 'snapshots/close-recovery.json').exists())

    def test_C11_moved_window_is_left_untouched_and_close_is_partial(self):
        def move(address):
            if address == '0xa':
                self.clients[1]['workspace']['name'] = 'Other'
        self.close_hook = move
        with self.assertRaisesRegex(RuntimeError, 'moved out'):
            self.close()
        self.assertEqual(self.clients[0]['address'], '0xb')
        self.assertFalse(any(c[-1] == 'address:0xb' for c in self.commands))
        self.assertIn(self.scope, self.session['openWorkspaces'])

    def test_C12_reused_address_is_not_closed(self):
        calls = [0]
        def reuse():
            calls[0] += 1
            if calls[0] == 3:
                self.clients[0]['pid'] = 999
        self.snapshot_hook = reuse
        with self.assertRaisesRegex(RuntimeError, 'Windows changed'):
            self.close()
        self.assertFalse(any('closewindow' in c for c in self.commands))

    def test_C08_unsaved_owned_editor_refuses(self):
        self.clients[1]['class'] = 'arcane-nvim-' + self.stream['id']
        with mock.patch.object(self.b.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='1')):
            with self.assertRaisesRegex(RuntimeError, 'unsaved'):
                self.close()
        self.assertFalse(any('closewindow' in c for c in self.commands))

    def test_C05_unproven_editor_agent_refuses(self):
        self.clients[1]['class'] = 'arcane-pi-' + self.stream['id']
        with self.assertRaisesRegex(RuntimeError, 'still starting'):
            self.close()
        self.assertFalse(any('closewindow' in c for c in self.commands))

    def entry_context(self):
        self.stack.enter_context(mock.patch.object(self.b, 'resolve_active_stream', return_value=({'projects': [self.project]}, self.project, {'streams': [self.stream]}, self.stream)))
        self.stack.enter_context(mock.patch.object(self.b, 'prepare_stream_worktree'))
        return self.stack.enter_context(mock.patch.object(self.b, 'launch_main_terminal'))

    def test_E06_N03_editor_only_return_restores_captured_main_chat(self):
        self.clients = [self.clients[1]]
        launch = self.entry_context()
        with mock.patch.object(self.b, 'restored_pi_plan', return_value={'sessionIds': ['main-chat'], 'unsupported': 0}):
            self.b.enter_registered_stream(self.project, self.stream, self.session, origin=self.editor)
        self.assertEqual(self.active, self.main)
        launch.assert_called_once()
        self.assertEqual(launch.call_args.args[0][-3:], ['pi', '--session', 'main-chat'])

    def test_N02_stale_closed_flag_does_not_duplicate_existing_main(self):
        launch = self.entry_context()
        self.b.enter_registered_stream(self.project, self.stream, self.session, True)
        launch.assert_not_called()

    def test_E18_changed_focus_cancels_delayed_entry(self):
        launch = self.entry_context()
        self.active = 'Other'
        with self.assertRaisesRegex(RuntimeError, 'Workspace changed'):
            self.b.enter_registered_stream(self.project, self.stream, self.session, origin=self.editor)
        launch.assert_not_called()
        self.assertEqual(self.active, 'Other')

    def test_R05_close_invalidates_prepared_entry_request(self):
        launch = self.entry_context()
        with self.b.authoring_scope_lock(self.stream):
            pass
        with self.assertRaisesRegex(RuntimeError, 'closed after'):
            self.b.enter_registered_stream(self.project, self.stream, self.session, requested_at=0)
        launch.assert_not_called()

    def test_R10_archived_scope_never_opens(self):
        launch = self.entry_context()
        with mock.patch.object(self.b, 'resolve_active_stream', side_effect=ValueError('Active stream not found')):
            with self.assertRaisesRegex(ValueError, 'not found'):
                self.b.enter_registered_stream(self.project, self.stream, self.session)
        launch.assert_not_called()

    def test_C07_malformed_snapshot_refuses_before_any_close(self):
        with mock.patch.object(self.b, 'run', return_value=SimpleNamespace(returncode=0, stdout='{}')):
            with self.assertRaisesRegex(RuntimeError, 'wrong scope'):
                self.close()
        self.assertEqual(len(self.clients), 2)

    def test_C07_checkpoint_write_failure_precedes_browser(self):
        with mock.patch.object(self.b, 'write_json_atomic', side_effect=OSError('disk full')), mock.patch.object(self.b, 'close_browser_workspace') as browser:
            with self.assertRaisesRegex(OSError, 'disk full'):
                self.b.close_stream(self.project, self.stream, self.session)
            browser.assert_not_called()
        self.assertEqual(len(self.clients), 2)

    def test_C09_retains_post_quiescence_session_switch_without_pid_change(self):
        self.clients[0]['piSessions'] = [{'sessionId': 'before-switch'}]
        calls = [0]
        def change_session():
            calls[0] += 1
            if calls[0] == 2:
                self.clients[0]['piSessions'] = [{'sessionId': 'after-switch'}]
        self.snapshot_hook = change_session
        self.close()
        saved = self.b.read_workspace_snapshot(self.project, self.stream)
        self.assertEqual(saved['windows'][0]['piSessions'][0]['sessionId'], 'after-switch')

    def test_R01_empty_persistent_main_can_be_reopened(self):
        self.clients.clear()
        self.session['openWorkspaces'].clear()
        self.active = self.main
        self.entry_context()
        with mock.patch.object(self.b, 'live_workspace_exists', return_value=True):
            self.b.enter_registered_stream(self.project, self.stream, self.session)
        self.assertIn(self.scope, self.session['openWorkspaces'])

    def test_N01_restored_terminal_gets_focus_only_if_user_stayed(self):
        for stayed in (True, False):
            with self.subTest(stayed=stayed):
                self.clients = [self.window('0xb', self.editor)]
                self.active = self.editor
                self.commands.clear()
                launch = self.entry_context()
                def launched(*_):
                    if not stayed:
                        self.active = 'Other'
                    return {'address': '0xc'}
                launch.side_effect = launched
                self.b.enter_registered_stream(self.project, self.stream, self.session)
                focused = [c for c in self.commands if c[1:3] == ['dispatch', 'focuswindow']]
                self.assertEqual(len(focused), int(stayed))
                if stayed:
                    self.assertEqual(focused[0][-1], 'address:0xc')

    def test_C18_cross_stream_updates_merge_instead_of_overwriting_cached_scopes(self):
        other = {'kind': 'stream', 'projectId': self.project['id'], 'streamId': str(uuid.uuid4())}
        stale = copy.deepcopy(self.session)
        self.b.update_session_scope(self.session, other, True)
        self.b.update_session_scope(stale, self.scope, False)
        self.assertEqual(self.b.load_session(read_only=True)['openWorkspaces'], [other])
        # A different stale open must not resurrect the scope already closed.
        third = {'kind': 'stream', 'projectId': self.project['id'], 'streamId': str(uuid.uuid4())}
        self.b.update_session_scope(self.session, third, True)
        self.assertEqual(self.b.load_session(read_only=True)['openWorkspaces'], [other, third])

    def test_R01_absent_main_conversation_survives_editor_only_close(self):
        saved = {'version': 1, 'projectId': self.project['id'], 'streamId': self.stream['id'],
                 'scope': 'stream', 'windows': [self.window('0xd', self.main, 'remembered-main')]}
        self.b.write_json_atomic(self.b.stream_home(self.project, self.stream) / 'snapshots/workspace.json', saved)
        self.clients = [self.clients[1]]
        self.close()
        saved = self.b.read_workspace_snapshot(self.project, self.stream)
        self.assertIn('remembered-main', [r['sessionId'] for w in saved['windows'] for r in w.get('piSessions', [])])

    def test_C14_browser_only_scope_close_and_archive_still_checkpoint_browser(self):
        self.clients.clear()
        self.session['openWorkspaces'].clear()
        with mock.patch.object(self.b, 'load_stream_registry_view', return_value={'streams': [self.stream], 'errors': []}), \
             mock.patch.object(self.b, 'close_browser_workspace') as browser:
            self.b.close_stream(self.project, self.stream, self.session)
            browser.assert_called_once_with(self.project)
            browser.reset_mock()
            self.b.archive_stream(self.project, self.stream, {'version': 1, 'streams': [self.stream]}, self.session)
            browser.assert_called_once_with(self.project)
            self.assertTrue(self.stream['archivedAt'])

    def test_C15_live_sibling_protects_browser_even_if_cache_is_empty(self):
        sibling = {'id': str(uuid.uuid4()), 'name': 'Sibling'}
        self.clients.append(self.window('0xc', self.b.stream_workspace_name(self.project, sibling)))
        self.session['openWorkspaces'].clear()
        with mock.patch.object(self.b, 'load_stream_registry_view', return_value={'streams': [self.stream, sibling], 'errors': []}), \
             mock.patch.object(self.b, 'close_browser_workspace') as browser:
            self.b.close_stream(self.project, self.stream, self.session)
            browser.assert_not_called()
        self.assertEqual([c['address'] for c in self.clients], ['0xc'])

    def test_R01_merge_keeps_missing_pane_but_not_superseded_live_pane_session(self):
        from project_object import merge_retained_windows
        a = self.window('0xa', self.main, 'missing-chat')
        b = self.window('0xb', self.main, 'old-live-chat')
        current = [self.window('0xb', self.main, 'new-live-chat')]
        merged = merge_retained_windows([a, b], current, self.main)
        self.assertEqual({r['sessionId'] for w in merged for r in w.get('piSessions', [])},
                         {'missing-chat', 'new-live-chat'})
        merged = merge_retained_windows(merged, current, self.main)
        self.assertEqual(len(merged), 2)

    def test_C15_sibling_arriving_during_close_preflight_protects_browser(self):
        sibling = {'id': str(uuid.uuid4()), 'name': 'Late sibling'}
        calls = [0]
        def arrive():
            calls[0] += 1
            if calls[0] == 2:
                self.clients.append(self.window('0xc', self.b.stream_workspace_name(self.project, sibling)))
                self.b.update_session_scope(self.session, self.b.stream_scope(self.project, sibling), True)
        self.snapshot_hook = arrive
        with mock.patch.object(self.b, 'load_stream_registry_view', return_value={'streams': [self.stream, sibling], 'errors': []}), \
             mock.patch.object(self.b, 'close_browser_workspace') as browser:
            self.b.close_stream(self.project, self.stream, self.session)
            browser.assert_not_called()
        self.assertEqual([c['address'] for c in self.clients], ['0xc'])

    def test_C18_project_browser_close_and_entry_share_one_operation_lock(self):
        from project_object import project_workspace_lock
        runtime = self.b.RUNTIME_ROOT.parent / 'arcane-authoring'
        with project_workspace_lock(runtime, self.project['id']):
            with self.assertRaisesRegex(RuntimeError, 'Another workspace'):
                self.b.close_browser_if_last_scope(self.project, self.session, self.scope)
            with self.assertRaisesRegex(RuntimeError, 'Another workspace'):
                self.b.enter_registered_stream(self.project, self.stream, self.session)
            # Independent projects do not contend on one global operation lock.
            with project_workspace_lock(runtime, str(uuid.uuid4())):
                pass

    def test_R10_project_root_entry_revalidates_archive_under_project_lock(self):
        with mock.patch.object(self.b, 'load_registry', return_value={'projects': [{**self.project, 'archivedAt': 'now'}]}), \
             mock.patch.object(self.b, 'launch_main_terminal') as launch:
            with self.assertRaisesRegex(RuntimeError, 'archived or changed'):
                self.b.enter_registered_project(self.project, self.session)
            launch.assert_not_called()

    def test_N01_project_root_recovers_empty_workspace_without_stale_flag_duplicates(self):
        self.clients.clear()
        self.active = 'Other'
        with mock.patch.object(self.b, 'load_registry', return_value={'projects': [self.project]}), \
             mock.patch.object(self.b, 'launch_main_terminal', return_value={'address': '0xf'}) as launch:
            self.b.enter_registered_project(self.project, self.session)
            launch.assert_called_once()
            launch.reset_mock()
            self.clients = [self.window('0xf', self.project['name'])]
            self.b.enter_registered_project(self.project, self.session, True)
            launch.assert_not_called()

    def test_C10_partial_reopen_new_remembrance_and_retry_keep_new_and_closed_chats(self):
        self.clients[0]['piSessions'] = [{'sessionId': 'closed-A'}]
        self.refuse = {'0xb'}
        ticks = iter(range(100))
        with mock.patch.object(self.b.time, 'monotonic', side_effect=lambda: next(ticks)):
            with self.assertRaisesRegex(RuntimeError, 'remain open'):
                self.close()
        # Reopen main, then deliberately switch its conversation to B.
        launch = self.entry_context()
        def launched(*_):
            pane = self.window('0xc', self.main, 'new-B')
            self.clients.append(pane)
            return pane
        launch.side_effect = launched
        with mock.patch.object(self.b, 'session_id_exists', return_value=True):
            self.b.enter_registered_stream(self.project, self.stream, self.session)
        # Same canonical write that navigation --remember produces.
        latest = self.b.capture_close_snapshot(self.project, self.stream)
        self.b.write_json_atomic(self.b.stream_home(self.project, self.stream) / 'snapshots/workspace.json', latest)
        self.clients[:] = [c for c in self.clients if c['workspace']['name'] != self.main]
        with mock.patch.object(self.b, 'session_id_exists', return_value=True):
            plan = self.b.restored_pi_plan(self.project, self.stream)
        self.assertEqual(plan['sessionIds'], ['new-B', 'closed-A'])
        # B is after the surviving Editor pane in the real compositor order;
        # A had order=0 before its earlier partial closure. B must still lead.
        self.assertGreater(latest['windows'][-1]['order'], 0)
        self.refuse.clear()
        self.close()
        saved = self.b.read_workspace_snapshot(self.project, self.stream)
        self.assertEqual({r['sessionId'] for w in saved['windows'] for r in w.get('piSessions', [])}, {'closed-A', 'new-B'})


if __name__ == '__main__':
    unittest.main()
