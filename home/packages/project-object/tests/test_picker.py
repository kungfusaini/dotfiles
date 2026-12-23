from concurrent.futures import ThreadPoolExecutor
import importlib.util
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock
import uuid

ROOT = Path(__file__).resolve().parents[1]


def load_picker(root: Path):
    environment = {
        "PROJECT_OBJECT_DATA_DIR": str(root / "data"),
        "PROJECT_OBJECT_RUNTIME_DIR": str(root / "runtime"),
        "PROJECT_OBJECT_STATE_DIR": str(root / "state"),
        "HYPRLAND_INSTANCE_SIGNATURE": "test-instance",
    }
    with mock.patch.dict(os.environ, environment):
        loader = SourceFileLoader("project_picker_test", str(ROOT / "bin" / "project-picker-tui"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        return module


class PickerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.picker = load_picker(self.root)
        self.project = {"id": str(uuid.uuid4()), "name": "Alpha", "mainDirectory": str(self.root)}
        self.session = {"version": 2, "hyprlandInstance": "test-instance", "openWorkspaces": []}

    def tearDown(self):
        self.temporary.cleanup()

    def make_git_repository(self, name="repository"):
        repository = self.root / name
        repository.mkdir()
        subprocess.run(["git", "init", "-q", str(repository)], check=True)
        (repository / "README.md").write_text("initial\n")
        subprocess.run(["git", "-C", str(repository), "add", "README.md"], check=True)
        subprocess.run([
            "git", "-C", str(repository), "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "-qm", "initial",
        ], check=True)
        return repository.resolve()

    def test_picker_items_keep_registry_order_when_runtime_state_changes(self):
        second_project = {"id": str(uuid.uuid4()), "name": "Beta", "mainDirectory": str(self.root)}
        registry = {"version": 1, "projects": [self.project, second_project]}
        self.session["openWorkspaces"] = [self.picker.project_scope(self.project)]
        projects = self.picker.project_picker_items(registry, self.session, second_project["name"])
        self.assertEqual([(item["name"], state) for item, state in projects], [
            ("Alpha", "open"),
            ("Beta", "current"),
        ])

        first_stream = {"id": str(uuid.uuid4()), "name": "First"}
        second_stream = {"id": str(uuid.uuid4()), "name": "Second"}
        stream_registry = {"version": 1, "streams": [first_stream, second_stream]}
        streams = self.picker.stream_picker_items(
            self.project,
            stream_registry,
            self.session,
            self.picker.stream_workspace_name(self.project, second_stream),
        )
        self.assertEqual([(item["name"], state) for item, state in streams], [
            ("First", "closed"),
            ("Second", "current"),
        ])

    def test_reconcile_preserves_unreadable_stream_and_healthy_sibling(self):
        good = {"id": str(uuid.uuid4()), "name": "Healthy"}
        broken = {"id": str(uuid.uuid4()), "name": "Broken", "worktree": {}}
        home = self.picker.project_home(self.project)
        home.mkdir(parents=True)
        (home / "streams.json").write_text(json.dumps({"version": 1, "streams": [good, broken]}))
        scopes = [self.picker.stream_scope(self.project, item) for item in (good, broken)]
        self.session["openWorkspaces"] = list(scopes)
        with mock.patch.object(self.picker, "hypr_json", return_value=[{"name": "Alpha · Healthy"}]), \
             mock.patch.object(self.picker, "write_json_atomic") as write:
            reconciled = self.picker.reconcile_session({"projects": [self.project]}, self.session)
        self.assertEqual(reconciled["openWorkspaces"], scopes)
        write.assert_not_called()
        self.assertEqual(self.picker.load_stream_registry_view(self.project)["streams"], [good])
        with self.assertRaises(self.picker.RegistryError):
            self.picker.load_stream_registry(self.project)

    def test_detached_head_entry_warns_without_checking_out_a_branch(self):
        repository = self.make_git_repository()
        stream = self.picker.create_stream(self.project, {"version": 1, "streams": []}, "Detached", repository=str(repository))
        self.picker.prepare_stream_worktree(self.project, stream)
        directory = stream["worktree"]["directory"]
        subprocess.run(["git", "-C", directory, "switch", "--detach", "-q"], check=True)
        with mock.patch.object(self.picker, "enter_workspace") as enter, \
             mock.patch.object(self.picker, "notify_warning") as warning:
            self.picker.enter_stream(self.project, stream, self.session, False)
        warning.assert_called_once()
        self.assertIn("detached HEAD", warning.call_args.args[0])
        enter.assert_called_once()
        self.assertEqual(subprocess.check_output(["git", "-C", directory, "branch", "--show-current"], text=True).strip(), "")

    def test_workspace_entry_never_opens_backlog(self):
        stream = {"id": str(uuid.uuid4()), "name": "Work"}
        for scope_stream in (None, stream):
            for launch_terminal in (False, True):
                with self.subTest(stream=scope_stream, launch_terminal=launch_terminal):
                    self.session["openWorkspaces"] = []
                    with mock.patch.object(self.picker, "PROJECT_BACKLOG", "/test/project-backlog"), \
                         mock.patch.object(self.picker, "active_workspace_name", return_value="before"), \
                         mock.patch.object(self.picker, "live_workspace_exists", return_value=False), \
                         mock.patch.object(self.picker, "restored_pi_plan", return_value=None), \
                         mock.patch.object(self.picker, "run", return_value=mock.Mock(returncode=0)), \
                         mock.patch.object(self.picker, "write_json_atomic"), \
                         mock.patch.object(self.picker.subprocess, "run") as launch, \
                         mock.patch.object(self.picker.subprocess, "Popen") as terminal, \
                         mock.patch.object(self.picker, "notify_warning") as warning:
                        # Both first entry and revisiting an open scope stay viewer-free.
                        for _ in range(2):
                            self.picker.enter_workspace(
                                self.project, self.session, launch_terminal, stream=scope_stream,
                            )
                    launch.assert_not_called()
                    warning.assert_not_called()
                    self.assertEqual(terminal.call_count, 2 if launch_terminal else 0)
                    self.assertEqual(self.session["openWorkspaces"], [
                        self.picker.stream_scope(self.project, stream) if scope_stream
                        else self.picker.project_scope(self.project)
                    ])

    def test_dispatch_failure_rolls_back_session(self):
        failed = mock.Mock(returncode=1)
        with mock.patch.object(self.picker, "active_workspace_name", return_value="before"), \
             mock.patch.object(self.picker, "live_workspace_exists", return_value=False), \
             mock.patch.object(self.picker, "run", return_value=failed), \
             mock.patch.object(self.picker, "write_json_atomic") as write:
            with self.assertRaisesRegex(RuntimeError, "Could not enter"):
                self.picker.enter_project(self.project, self.session, True)
        self.assertEqual(self.session["openWorkspaces"], [])
        self.assertEqual(write.call_count, 2)

    def test_terminal_launch_failure_restores_workspace_and_session(self):
        success = mock.Mock(returncode=0)
        commands = []
        def run(command):
            commands.append(command)
            return success
        with mock.patch.object(self.picker, "active_workspace_name", return_value="before"), \
             mock.patch.object(self.picker, "live_workspace_exists", return_value=False), \
             mock.patch.object(self.picker, "run", side_effect=run), \
             mock.patch.object(self.picker, "write_json_atomic"), \
             mock.patch.object(self.picker.subprocess, "Popen", side_effect=OSError("missing")):
            with self.assertRaises(OSError):
                self.picker.enter_project(self.project, self.session, True)
        self.assertEqual(self.session["openWorkspaces"], [])
        self.assertIn([self.picker.HYPRCTL, "dispatch", "workspace", "name:before"], commands)

    def test_opening_closed_stream_restores_exact_snapshotted_pi_session(self):
        import json
        stream = {"id": str(uuid.uuid4()), "name": "Focused Work"}
        self.picker.initialize_stream_home(self.project, stream)
        session_id = "restore-session-123"
        session_directory = self.picker.stream_session_directory(
            self.picker.STATE_ROOT, self.project["id"], stream["id"]
        )
        session_directory.mkdir(parents=True)
        (session_directory / f"2026-01-01T00-00-00_{session_id}.jsonl").write_text(json.dumps({
            "type": "session", "version": 3, "id": session_id, "cwd": str(self.root)
        }) + "\n")
        snapshot = {
            "version": 1,
            "projectId": self.project["id"],
            "scope": "stream",
            "streamId": stream["id"],
            "windows": [{"class": "kitty", "initialClass": "kitty", "piSessionId": session_id}],
        }
        self.picker.write_json_atomic(self.picker.stream_home(self.project, stream) / "snapshots" / "workspace.json", snapshot)
        success = mock.Mock(returncode=0)
        with mock.patch.object(self.picker, "active_workspace_name", return_value="before"), \
             mock.patch.object(self.picker, "live_workspace_exists", return_value=False), \
             mock.patch.object(self.picker, "run", return_value=success), \
             mock.patch.object(self.picker, "write_json_atomic"), \
             mock.patch.object(self.picker.subprocess, "Popen") as launch:
            self.picker.enter_stream(self.project, stream, self.session)
        command = launch.call_args.args[0]
        self.assertEqual(command[-4:], ["-e", "pi", "--session", session_id])

    def test_opening_closed_stream_restores_every_ordered_pi_session(self):
        import json
        stream = {"id": str(uuid.uuid4()), "name": "Many Agents"}
        self.picker.initialize_stream_home(self.project, stream)
        session_directory = self.picker.stream_session_directory(
            self.picker.STATE_ROOT, self.project["id"], stream["id"]
        )
        session_directory.mkdir(parents=True)
        session_ids = ["restore-session-one", "restore-session-two"]
        for index, session_id in enumerate(session_ids):
            (session_directory / f"2026-01-01T00-00-0{index}_{session_id}.jsonl").write_text(json.dumps({
                "type": "session", "version": 3, "id": session_id, "cwd": str(self.root)
            }) + "\n")
        snapshot = {
            "version": 1,
            "projectId": self.project["id"],
            "scope": "stream",
            "streamId": stream["id"],
            "windows": [
                {"order": 1, "class": "kitty", "initialClass": "kitty", "piSessions": [{"sessionId": session_ids[1]}]},
                {"order": 0, "class": "kitty", "initialClass": "kitty", "piSessions": [{"sessionId": session_ids[0]}]},
                {"order": 2, "class": "code", "initialClass": "code"},
            ],
        }
        self.picker.write_json_atomic(self.picker.stream_home(self.project, stream) / "snapshots" / "workspace.json", snapshot)
        success = mock.Mock(returncode=0)
        with mock.patch.object(self.picker, "active_workspace_name", return_value="before"), \
             mock.patch.object(self.picker, "live_workspace_exists", return_value=False), \
             mock.patch.object(self.picker, "run", return_value=success), \
             mock.patch.object(self.picker, "write_json_atomic"), \
             mock.patch.object(self.picker, "notify_warning") as warning, \
             mock.patch.object(self.picker.subprocess, "Popen") as launch:
            self.picker.enter_stream(self.project, stream, self.session)
        commands = [call.args[0] for call in launch.call_args_list]
        self.assertEqual([command[-1] for command in commands], session_ids)
        self.assertTrue(all(command[-3:-1] == ["pi", "--session"] for command in commands))
        warning.assert_called_once()
        self.assertIn("Restored 2 Pi session", warning.call_args.args[0])
        self.assertIn("1 captured item", warning.call_args.args[0])

    def test_restore_plan_skips_session_that_is_already_live(self):
        import json
        stream = {"id": str(uuid.uuid4()), "name": "Live Elsewhere"}
        self.picker.initialize_stream_home(self.project, stream)
        session_id = "already-live-session"
        session_directory = self.picker.stream_session_directory(
            self.picker.STATE_ROOT, self.project["id"], stream["id"]
        )
        session_directory.mkdir(parents=True)
        (session_directory / f"2026-01-01T00-00-00_{session_id}.jsonl").write_text(json.dumps({
            "type": "session", "version": 3, "id": session_id, "cwd": str(self.root)
        }) + "\n")
        self.picker.write_json_atomic(self.picker.stream_home(self.project, stream) / "snapshots" / "workspace.json", {
            "version": 1,
            "projectId": self.project["id"],
            "scope": "stream",
            "streamId": stream["id"],
            "windows": [{"class": "kitty", "initialClass": "kitty", "piSessions": [{"sessionId": session_id}]}],
        })
        activity = self.picker.RUNTIME_ROOT / "pi-activity"
        activity.mkdir(parents=True)
        pid = os.getpid()
        (activity / f"{pid}.json").write_text(json.dumps({
            "version": 1,
            "pid": pid,
            "processStartTime": self.picker.process_start_time(pid),
            "projectId": self.project["id"],
            "streamId": stream["id"],
            "sessionId": session_id,
        }))
        self.assertEqual(self.picker.restored_pi_plan(self.project, stream), {
            "sessionIds": [],
            "unsupported": 1,
        })

    def test_project_creation_scaffolds_one_time_init_placeholder(self):
        registry = {"version": 1, "projects": []}
        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False):
            project = self.picker.create_project(registry, "New Project", str(self.root))
        home = self.picker.project_home(project)
        agents = home / "AGENTS.md"
        self.assertIn("<!-- project-object:init-scope -->", agents.read_text())
        self.assertTrue((home / "skills").is_dir())
        self.assertEqual((home / "skills").stat().st_mode & 0o777, 0o700)

    def test_scope_context_composes_recent_worklog_fields(self):
        self.picker.initialize_project_home(self.project)
        worklog = self.picker.project_home(self.project) / "worklogs" / "events.jsonl"
        events = [
            {
                "v": 1,
                "time": "2026-10-30T12:00:00Z",
                "type": "start",
                "summary": "Starting restoration work",
                "task": "Restore every safely captured Pi session",
                "project": self.project["id"],
                "scope": "project",
            },
            {
                "v": 1,
                "time": "2026-10-30T13:00:00Z",
                "type": "finish",
                "summary": "Restoration implementation finished",
                "brief": {
                    "current": "The restoration implementation is ready.",
                    "next": "Deploy it and run a live restoration test.",
                    "attention": "action",
                },
                "result": "Implementation committed and validated",
                "next": "Deploy and run a live restoration test",
                "project": self.project["id"],
                "scope": "project",
            },
        ]
        worklog.write_text("".join(json.dumps(event) + "\n" for event in events))

        self.assertEqual(self.picker.load_scope_context(self.project), {
            "briefCurrent": "The restoration implementation is ready.",
            "briefNext": "Deploy it and run a live restoration test.",
            "briefAttention": "action",
            "latestType": "finish",
            "detail": "Restoration implementation finished\n\nImplementation committed and validated",
            "happening": "Restore every safely captured Pi session",
            "stopped": "Implementation committed and validated",
            "next": "Deploy and run a live restoration test",
            "nextSource": "worklog",
            "updatedAt": "2026-10-30T13:00:00Z",
            "hasWorklog": True,
        })

    def test_scope_context_keeps_in_progress_preview_compact_without_duplicating_it(self):
        self.picker.initialize_project_home(self.project)
        worklog = self.picker.project_home(self.project) / "worklogs" / "events.jsonl"
        worklog.write_text(json.dumps({
            "v": 1,
            "time": "2026-10-30T13:00:00Z",
            "type": "progress",
            "summary": "word " * 100,
            "brief": {"current": "x" * 161, "attention": "urgent"},
            "project": self.project["id"],
            "scope": "project",
        }) + "\n")
        context = self.picker.load_scope_context(self.project)
        self.assertIsNone(context["briefCurrent"])
        self.assertIsNone(context["briefAttention"])
        self.assertLessEqual(len(context["happening"]), self.picker.MAX_CONTEXT_TEXT_LENGTH)
        self.assertTrue(context["happening"].endswith("…"))
        self.assertEqual(context["stopped"], "Work remains in progress; no separate stopping point is recorded.")

    def test_scope_context_uses_first_unfinished_todo_when_worklog_has_no_next(self):
        self.picker.initialize_project_home(self.project)
        (self.picker.project_home(self.project) / "TODO.md").write_text(
            "# Todo\n\n## Now\n\n- [x] Already done\n- Run the live test\n\n## Next\n\n- Later task\n"
        )
        self.assertEqual(self.picker.load_scope_context(self.project)["next"], "Run the live test")
        self.assertEqual(self.picker.load_scope_context(self.project)["nextSource"], "TODO")

    def test_scope_context_rejects_cross_scope_worklog_and_unsafe_todo(self):
        self.picker.initialize_project_home(self.project)
        home = self.picker.project_home(self.project)
        (home / "worklogs" / "events.jsonl").write_text(json.dumps({
            "v": 1,
            "time": "2026-10-30T13:00:00Z",
            "type": "progress",
            "summary": "Another project's event",
            "project": str(uuid.uuid4()),
            "scope": "project",
        }) + "\n")
        todo = home / "TODO.md"
        todo.unlink()
        external = self.root / "external-todo.md"
        external.write_text("## Now\n- Must not be read\n")
        todo.symlink_to(external)

        self.assertEqual(self.picker.load_scope_context(self.project), {
            "briefCurrent": None,
            "briefNext": None,
            "briefAttention": None,
            "latestType": None,
            "detail": None,
            "happening": None,
            "stopped": None,
            "next": None,
            "nextSource": None,
            "updatedAt": None,
            "hasWorklog": False,
        })

    def test_registry_write_failure_removes_new_project_home(self):
        ui = self.picker.PickerUI.__new__(self.picker.PickerUI)
        ui.create_name = "New Project"
        ui.create_directory = str(self.root)
        ui.registry = {"version": 1, "projects": []}
        ui.message = ""
        ui.result = None
        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False), \
             mock.patch.object(self.picker, "write_json_atomic", side_effect=OSError("disk full")):
            ui.submit_create()
        self.assertEqual(ui.registry["projects"], [])
        self.assertIsNone(ui.result)
        self.assertIn("disk full", ui.message)
        projects_root = self.picker.DATA_ROOT / "projects"
        self.assertEqual(list(projects_root.iterdir()), [])

    def test_instance_change_resets_runtime_session(self):
        self.picker.ensure_directory(self.picker.RUNTIME_ROOT)
        self.picker.write_json_atomic(self.picker.SESSION_PATH, {
            "version": 1,
            "hyprlandInstance": "old-instance",
            "openProjectIds": [self.project["id"]],
        })
        self.assertEqual(self.picker.load_session()["openWorkspaces"], [])

    def test_current_instance_migrates_project_runtime_state(self):
        self.picker.ensure_directory(self.picker.RUNTIME_ROOT)
        self.picker.write_json_atomic(self.picker.SESSION_PATH, {
            "version": 1,
            "hyprlandInstance": "test-instance",
            "openProjectIds": [self.project["id"]],
        })
        self.assertEqual(self.picker.load_session()["openWorkspaces"], [
            {"kind": "project", "projectId": self.project["id"]},
        ])

    def test_create_stream_scaffolds_boundary_artifacts(self):
        self.picker.initialize_project_home(self.project)
        registry = {"version": 1, "streams": []}
        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False):
            stream = self.picker.create_stream(self.project, registry, "Focused Work", use_worktree=False)
        home = self.picker.stream_home(self.project, stream)
        self.assertEqual(self.picker.stream_workspace_name(self.project, stream), "Alpha · Focused Work")
        for name in ("AGENTS.md", "NOTES.md", "TODO.md"):
            self.assertTrue((home / name).is_file())
            self.assertEqual((home / name).stat().st_mode & 0o777, 0o600)
        self.assertFalse((home / "CONTEXT.md").exists())
        self.assertFalse((home / "STATUS.md").exists())
        instructions = (home / "AGENTS.md").read_text()
        self.assertIn("# Focused Work", instructions)
        self.assertIn("<!-- project-object:init-scope -->", instructions)
        self.assertNotIn(".creating-", instructions)
        self.assertEqual((home / "TODO.md").read_text(), "# Todo\n\n## Now\n\n## Next\n\n## Waiting\n")
        for name in ("plans", "skills", "worklogs", "snapshots"):
            self.assertTrue((home / name).is_dir())
            self.assertEqual((home / name).stat().st_mode & 0o777, 0o700)
        saved = __import__("json").loads((self.picker.project_home(self.project) / "streams.json").read_text())
        self.assertEqual(saved["streams"][0]["id"], stream["id"])

    def test_enabled_parent_templates_are_pointers_without_ambient_stream_inheritance(self):
        with mock.patch.object(self.picker, "PROJECT_BACKLOG", "/fixture/bridge"), \
             mock.patch.object(self.picker.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            self.picker.initialize_project_home(self.project)
        self.assertEqual(run.call_args.args[0], ["/fixture/bridge", "configured", "--project-id", self.project["id"]])
        home = self.picker.project_home(self.project)
        self.assertIn("project-backlog", (home / "TODO.md").read_text())
        self.assertNotIn("## Now", (home / "TODO.md").read_text())
        self.assertIn("Documents", (home / "NOTES.md").read_text())

    def test_backlog_stream_seed_failure_rolls_back_registry_and_new_home(self):
        self.picker.initialize_project_home(self.project)
        registry = {"version": 1, "streams": []}
        def run(args, *_positional, **kwargs):
            if "prepare-stream" in args: raise subprocess.CalledProcessError(1, args)
            return subprocess.CompletedProcess(args, 0, "", "")
        with mock.patch.object(self.picker, "PROJECT_BACKLOG", "/fixture/bridge"), \
             mock.patch.object(self.picker, "live_workspace_exists", return_value=False), \
             mock.patch.object(self.picker.subprocess, "run", side_effect=run), \
             mock.patch.object(self.picker, "run_record_command", side_effect=run):
            with self.assertRaises(subprocess.CalledProcessError):
                self.picker.create_stream(self.project, registry, "Broken", scope="Research only", initial_tasks=["Inspect input"], use_worktree=False)
        self.assertEqual(registry["streams"], [])
        saved_registry = self.picker.project_home(self.project)/"streams.json"
        self.assertTrue(not saved_registry.exists() or json.loads(saved_registry.read_text())["streams"] == [])
        self.assertEqual(list((self.picker.project_home(self.project)/"streams").iterdir()), [])

    def test_committed_scope_and_independent_reader_records_survive_late_failure(self):
        self.picker.initialize_project_home(self.project)
        self.picker.write_json_atomic(self.picker.REGISTRY_PATH, {"version": 1, "projects": [self.project]})
        real_write = self.picker.write_json_atomic
        def write(path, value):
            real_write(path, value)
            if path.name == 'streams.json':
                home = self.picker.stream_home(self.project, value['streams'][-1])
                (home/'independent-reader-record').write_text('must survive')
                raise RuntimeError('simulated late cancellation after publication')
        with mock.patch.object(self.picker, "PROJECT_BACKLOG", "/fixture/bridge"), \
             mock.patch.object(self.picker, "live_workspace_exists", return_value=False), \
             mock.patch.object(self.picker.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, '', '')), \
             mock.patch.object(self.picker, "run_record_command"), \
             mock.patch.object(self.picker, "write_json_atomic", side_effect=write):
            stream = self.picker.create_stream(self.project, {"version": 1, "streams": []}, "Committed", scope="Inspect only", initial_tasks=["Inspect input"], use_worktree=False)
        self.assertEqual((self.picker.stream_home(self.project, stream)/'independent-reader-record').read_text(), 'must survive')
        self.assertEqual(json.loads((self.picker.project_home(self.project)/'streams.json').read_text())['streams'][0]['id'], stream['id'])

    def test_uncertain_publication_retains_files_instead_of_deleting_possible_reader_work(self):
        self.picker.initialize_project_home(self.project)
        self.picker.write_json_atomic(self.picker.REGISTRY_PATH, {"version": 1, "projects": [self.project]})
        def write(path, value):
            path.write_text('invalid registry after publication attempt')
            raise OSError('simulated publication failure')
        with mock.patch.object(self.picker, "PROJECT_BACKLOG", "/fixture/bridge"), \
             mock.patch.object(self.picker, "live_workspace_exists", return_value=False), \
             mock.patch.object(self.picker.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, '', '')), \
             mock.patch.object(self.picker, "run_record_command"), \
             mock.patch.object(self.picker, "write_json_atomic", side_effect=write):
            with self.assertRaisesRegex(RuntimeError, 'uncertain; retained .* for recovery'):
                self.picker.create_stream(self.project, {"version": 1, "streams": []}, "Uncertain", scope="Inspect only", initial_tasks=["Inspect input"], use_worktree=False)
        homes=list((self.picker.project_home(self.project)/'streams').iterdir())
        self.assertEqual(len(homes),1);self.assertTrue((homes[0]/'AGENTS.md').exists())

    def test_backlog_policy_failure_does_not_silently_create_legacy_tasks(self):
        self.picker.initialize_project_home(self.project)
        with mock.patch.object(self.picker, "PROJECT_BACKLOG", "/fixture/bridge"), \
             mock.patch.object(self.picker, "live_workspace_exists", return_value=False), \
             mock.patch.object(self.picker.subprocess, "run", return_value=subprocess.CompletedProcess([], 2, "", "unavailable")):
            with self.assertRaisesRegex(RuntimeError, "working-record policy"):
                self.picker.create_stream(self.project, {"version": 1, "streams": []}, "Unavailable", use_worktree=False)
        self.assertFalse((self.picker.project_home(self.project)/"streams.json").exists())

    @unittest.skipUnless(os.environ.get("BACKLOG_TEST_BINARY"), "set BACKLOG_TEST_BINARY for future-stream records integration")
    def test_future_stream_inherits_project_policy_and_seeds_real_scoped_issues(self):
        import sys
        self.picker.initialize_project_home(self.project)
        self.picker.write_json_atomic(self.picker.REGISTRY_PATH, {"version": 1, "projects": [self.project]})
        settings = self.root / "backlog-settings.json"
        settings.write_text(json.dumps({"binary": os.environ["BACKLOG_TEST_BINARY"], "scopes": [], "projects": [{"projectId": self.project["id"], "ports": [16421, 16520]}]}))
        wrapper = self.root / "project-backlog"
        wrapper.write_text(f'#!{sys.executable}\nimport os,sys\nos.environ["PROJECT_BACKLOG_CONFIG"]={str(settings)!r}\nos.environ["PROJECT_OBJECT_DATA_DIR"]={str(self.picker.DATA_ROOT)!r}\nos.environ["PYTHONPATH"]={str(ROOT / "lib")!r}\nos.execv(sys.executable,[sys.executable,{str(ROOT.parent / "project-backlog/project-backlog.py")!r},*sys.argv[1:]])\n')
        wrapper.chmod(0o700)
        with mock.patch.object(self.picker, "PROJECT_BACKLOG", str(wrapper)), mock.patch.object(self.picker, "live_workspace_exists", return_value=False):
            stream = self.picker.create_stream(self.project, {"version": 1, "streams": []}, "Future", scope="Research only; no implementation", initial_tasks=["Inspect the report", "-- Leading dash remains task text"], use_worktree=False)
        home = self.picker.stream_home(self.project, stream)
        env = {**os.environ, "PROJECT_OBJECT_ID": self.project["id"], "PROJECT_OBJECT_STREAM_ID": stream["id"]}
        result = subprocess.check_output([str(wrapper), "task", "list", "--json"], env=env, text=True)
        tasks = json.loads(result)["tasks"]
        self.assertEqual({t["title"] for t in tasks}, {"Inspect the report", "-- Leading dash remains task text"})
        self.assertTrue(all(t["status"] == "To Do" for t in tasks))
        self.assertIn("project-backlog", (home / "AGENTS.md").read_text())
        self.assertNotIn("Inspect the report", (home / "TODO.md").read_text())
        self.assertFalse((home / "issues/.git").exists())
        self.assertFalse((self.picker.project_home(self.project)/".backlog-ports.json").exists(), "Seeding is headless and does not allocate viewer ports")
        subprocess.run([str(wrapper), "enabled"], env=env, check=True)
        repository = self.make_git_repository("backlog-code")
        with mock.patch.object(self.picker, "PROJECT_BACKLOG", str(wrapper)), mock.patch.object(self.picker, "live_workspace_exists", return_value=False):
            code_stream = self.picker.create_stream(self.project, {"version": 1, "streams": []}, "Future Code", scope="Inspect source before proposing edits", initial_tasks=["Inspect source"], repository=str(repository))
        self.assertFalse(Path(code_stream["worktree"]["directory"]).exists(), "Record setup must not prepare the lazy worktree")
        code_env = {**env, "PROJECT_OBJECT_STREAM_ID": code_stream["id"]}
        code_tasks = json.loads(subprocess.check_output([str(wrapper), "task", "list", "--json"], env=code_env, text=True))["tasks"]
        self.assertEqual([t["title"] for t in code_tasks], ["Inspect source"])
        self.assertEqual(len(json.loads(subprocess.check_output([str(wrapper), "task", "list", "--json"], env=env, text=True))["tasks"]), 2, "Sibling records remain isolated")

    def test_git_stream_records_worktree_immediately_and_prepares_it_lazily(self):
        repository = self.make_git_repository()
        project = {**self.project, "mainDirectory": str(repository)}
        self.picker.initialize_project_home(project)
        registry = {"version": 1, "streams": []}
        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False):
            stream = self.picker.create_stream(project, registry, "Focused Work")

        directory = Path(stream["worktree"]["directory"])
        self.assertEqual(stream["mainDirectory"], str(directory))
        self.assertFalse(directory.exists())
        branch = stream["worktree"]["branch"]
        self.assertNotEqual(subprocess.run(["git", "-C", str(repository), "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"]).returncode, 0)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _index: self.picker.prepare_stream_worktree(project, stream), range(2)))
        self.assertEqual(results, [None, None])
        self.assertTrue(directory.is_dir())
        self.assertEqual(subprocess.check_output(["git", "-C", str(directory), "branch", "--show-current"], text=True).strip(), branch)
        self.picker.prepare_stream_worktree(project, stream)

    def test_multi_repository_project_requires_choice_or_explicit_non_code_opt_out(self):
        first = self.make_git_repository("first")
        self.make_git_repository("second")
        project = {**self.project, "mainDirectory": str(self.root)}
        self.picker.initialize_project_home(project)
        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False):
            with self.assertRaisesRegex(ValueError, "multiple Git repositories"):
                self.picker.create_stream(project, {"version": 1, "streams": []}, "Ambiguous")
            selected = self.picker.create_stream(project, {"version": 1, "streams": []}, "Selected", repository=str(first))
            non_code = self.picker.create_stream(project, {"version": 1, "streams": []}, "Writing", use_worktree=False)
        self.assertEqual(selected["worktree"]["repository"], str(first))
        self.assertNotIn("worktree", non_code)
        self.assertIsNone(non_code["mainDirectory"])

    def test_missing_or_out_of_bounds_repository_requires_explicit_non_code_opt_out(self):
        deep = self.root / "one" / "two" / "three" / "four" / "repository"
        deep.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(deep)], check=True)
        project = {**self.project, "mainDirectory": str(self.root)}
        self.picker.initialize_project_home(project)
        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False):
            with self.assertRaisesRegex(ValueError, "No Git repository was detected"):
                self.picker.create_stream(project, {"version": 1, "streams": []}, "Unbound")
            non_code = self.picker.create_stream(project, {"version": 1, "streams": []}, "Writing", use_worktree=False)
        self.assertNotIn("worktree", non_code)

    def test_root_repository_with_nested_repository_is_not_treated_as_unambiguous(self):
        root_repository = self.make_git_repository("root-repository")
        nested_parent = root_repository / "components"
        nested_parent.mkdir()
        nested = nested_parent / "nested"
        nested.mkdir()
        subprocess.run(["git", "init", "-q", str(nested)], check=True)
        (nested / "README.md").write_text("nested\n")
        subprocess.run(["git", "-C", str(nested), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(nested), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "nested"], check=True)
        project = {**self.project, "mainDirectory": str(root_repository)}
        self.picker.initialize_project_home(project)
        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False):
            with self.assertRaisesRegex(ValueError, "multiple Git repositories"):
                self.picker.create_stream(project, {"version": 1, "streams": []}, "Ambiguous")

    def test_concurrent_stream_registration_serializes_registry_updates(self):
        self.picker.initialize_project_home(self.project)
        self.picker.ensure_directory(self.picker.DATA_ROOT)
        self.picker.write_json_atomic(self.picker.REGISTRY_PATH, {"version": 1, "projects": [self.project]})

        def create(name):
            registry = {"version": 1, "streams": []}
            return self.picker.create_stream(self.project, registry, name, use_worktree=False)

        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False), \
             ThreadPoolExecutor(max_workers=2) as executor:
            streams = list(executor.map(create, ["First", "Second"]))
        saved = __import__("json").loads((self.picker.project_home(self.project) / "streams.json").read_text())
        self.assertEqual({stream["name"] for stream in saved["streams"]}, {"First", "Second"})
        self.assertEqual({stream["id"] for stream in streams}, {stream["id"] for stream in saved["streams"]})

    def test_stream_creation_rejects_registered_workspace_ambiguity(self):
        colliding_project = {
            "id": str(uuid.uuid4()),
            "name": "Alpha · Focused Work",
            "mainDirectory": str(self.root),
            "archivedAt": None,
        }
        self.picker.ensure_directory(self.picker.DATA_ROOT)
        self.picker.write_json_atomic(self.picker.REGISTRY_PATH, {"version": 1, "projects": [self.project, colliding_project]})
        self.picker.initialize_project_home(self.project)
        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False):
            with self.assertRaisesRegex(ValueError, "already represented"):
                self.picker.create_stream(self.project, {"version": 1, "streams": []}, "Focused Work")

    def test_post_commit_stream_registry_failure_keeps_registered_home(self):
        import json
        self.picker.initialize_project_home(self.project)
        registry = {"version": 1, "streams": []}

        def committed_then_failed(file, value):
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps(value))
            raise self.picker.AtomicWriteCommittedError("simulated parent fsync failure")

        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False), \
             mock.patch.object(self.picker, "durable_write_json_atomic", side_effect=committed_then_failed):
            stream = self.picker.create_stream(self.project, registry, "Committed Stream", use_worktree=False)
        home = self.picker.stream_home(self.project, stream)
        self.assertTrue(home.is_dir())
        saved = json.loads((self.picker.project_home(self.project) / "streams.json").read_text())
        self.assertEqual(saved["streams"][0]["id"], stream["id"])

    def test_project_creation_rejects_registered_stream_workspace(self):
        self.picker.initialize_project_home(self.project)
        stream = {"id": str(uuid.uuid4()), "name": "Focused Work", "mainDirectory": None, "archivedAt": None}
        self.picker.write_json_atomic(self.picker.project_home(self.project) / "streams.json", {"version": 1, "streams": [stream]})
        registry = {"version": 1, "projects": [self.project]}
        self.picker.write_json_atomic(self.picker.REGISTRY_PATH, registry)
        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False):
            with self.assertRaisesRegex(ValueError, "already represented"):
                self.picker.create_project(registry, "Alpha · Focused Work", str(self.root))

    def test_reconcile_removes_stale_project_scope_without_closing_stream(self):
        stream = {"id": str(uuid.uuid4()), "name": "Focused Work", "mainDirectory": None, "archivedAt": None}
        self.picker.initialize_project_home(self.project)
        self.picker.write_json_atomic(self.picker.project_home(self.project) / "streams.json", {"version": 1, "streams": [stream]})
        project_scope = self.picker.project_scope(self.project)
        stream_scope = self.picker.stream_scope(self.project, stream)
        session = {"version": 2, "hyprlandInstance": "test-instance", "openWorkspaces": [project_scope, stream_scope]}
        registry = {"version": 1, "projects": [self.project]}
        with mock.patch.object(self.picker, "hypr_json", return_value=[{"name": "Alpha · Focused Work"}]), \
             mock.patch.object(self.picker, "write_json_atomic") as write:
            self.picker.reconcile_session(registry, session)
        self.assertEqual(session["openWorkspaces"], [stream_scope])
        write.assert_called_once()

    def test_close_project_snapshots_only_project_and_retains_stream_scope(self):
        stream = {"id": str(uuid.uuid4()), "name": "Focused Work"}
        project_scope = self.picker.project_scope(self.project)
        stream_scope = self.picker.stream_scope(self.project, stream)
        session = {"version": 2, "hyprlandInstance": "test-instance", "openWorkspaces": [project_scope, stream_scope]}
        success = mock.Mock(returncode=0, stdout=json.dumps({'version': 1, 'projectId': self.project['id'], 'scope': 'project', 'windows': []}), stderr="")
        commands = []
        def run(command):
            commands.append(command)
            return success
        with mock.patch.object(self.picker, "run", side_effect=run), \
             mock.patch.object(self.picker, "active_workspace_name", return_value="Elsewhere"), \
             mock.patch.object(self.picker, "live_workspace_exists", return_value=True), \
             mock.patch.object(self.picker, "workspace_clients", return_value=[]), \
             mock.patch.object(self.picker, "write_json_atomic"):
            self.picker.close_project(self.project, session)
        self.assertEqual(session["openWorkspaces"], [stream_scope])
        self.assertIn(
            [self.picker.PROJECT_SNAPSHOT, '--check-only', "--project-id", self.project["id"], "--project-scope"],
            commands,
        )
        self.assertFalse(any("--stream-id" in command for command in commands))

    def test_close_stream_snapshots_closes_windows_and_updates_state(self):
        stream = {"id": str(uuid.uuid4()), "name": "Focused Work"}
        scope = self.picker.stream_scope(self.project, stream)
        session = {"version": 2, "hyprlandInstance": "test-instance", "openWorkspaces": [scope]}
        snapshot = {'version': 1, 'projectId': self.project['id'], 'streamId': stream['id'], 'scope': 'stream', 'windows': []}
        success = mock.Mock(returncode=0, stdout=json.dumps(snapshot), stderr="")
        client = {"address": "0xabc", 'pid': 123, 'class': 'kitty', "workspace": {"name": "Alpha · Focused Work"}}
        browser_client = {"address": "0xdef", "workspace": {"name": "Alpha · Browser"}}
        commands = []
        windows = [client]
        def run(command):
            commands.append(command)
            if 'closewindow' in command:
                windows.clear()
            return success
        with mock.patch.object(self.picker, "run", side_effect=run), \
             mock.patch.object(self.picker, 'process_start_time', return_value='10'), \
             mock.patch.object(self.picker, "active_workspace_name", return_value="Elsewhere"), \
             mock.patch.object(self.picker, 'load_stream_registry_view', return_value={'streams': [stream], 'errors': []}), \
             mock.patch.object(self.picker, "workspace_clients", return_value=[browser_client]), \
             mock.patch.object(self.picker, 'scope_workspace_clients', side_effect=lambda *_: list(windows)), \
             mock.patch.object(self.picker, 'live_workspace_exists', side_effect=lambda name: name != self.project['name']), \
             mock.patch.object(self.picker, "write_json_atomic") as write:
            self.picker.close_stream(self.project, stream, session)
        self.assertEqual(session["openWorkspaces"], [])
        self.assertIn([self.picker.PROJECT_SNAPSHOT, '--check-only', "--project-id", self.project["id"], "--stream-id", stream["id"]], commands)
        self.assertIn([self.picker.HYPRCTL, "dispatch", "closewindow", "address:0xabc"], commands)
        checkpoint = [str(Path(self.picker.__file__).with_name("project-browser")), "checkpoint-close", "--project-id", self.project["id"]]
        self.assertIn(checkpoint, commands)
        self.assertGreater(commands.index(checkpoint), commands.index([self.picker.PROJECT_SNAPSHOT, '--check-only', "--project-id", self.project["id"], "--stream-id", stream["id"]]))
        self.assertNotIn([self.picker.HYPRCTL, "dispatch", "closewindow", "address:0xdef"], commands)
        self.assertEqual(write.call_args.args[0], self.picker.SESSION_PATH)

    def test_close_pauses_captured_pi_and_resumes_it_when_revalidation_refuses(self):
        stream = {"id": str(uuid.uuid4()), "name": "Focused Work"}
        scope = self.picker.stream_scope(self.project, stream)
        session = {"version": 2, "hyprlandInstance": "test-instance", "openWorkspaces": [scope]}
        success = mock.Mock(returncode=0, stdout=json.dumps({'version': 1, 'projectId': self.project['id'], 'streamId': stream['id'], 'scope': 'stream', 'windows': []}), stderr="")
        refused = mock.Mock(returncode=1, stdout="", stderr="Pi is still working")
        with mock.patch.object(self.picker, "live_workspace_exists", return_value=True), \
             mock.patch.object(self.picker, "run", side_effect=[success, refused]), \
             mock.patch.object(self.picker, "captured_pi_processes", return_value=[{"pid": 4242, "startTime": "123"}]), \
             mock.patch.object(self.picker, "process_start_time", return_value="123"), \
             mock.patch.object(self.picker, "request_pi_quiescence", return_value=[]), \
             mock.patch.object(self.picker.os, "pidfd_open", return_value=99) as pidfd_open, \
             mock.patch.object(self.picker.signal, "pidfd_send_signal") as send_signal, \
             mock.patch.object(self.picker.os, "close") as close_fd, \
             mock.patch.object(self.picker, "workspace_clients", return_value=[]) as clients:
            with self.assertRaisesRegex(RuntimeError, "Pi is still working"):
                self.picker.close_workspace(self.project, session, stream, authoring_locked=True)
        pidfd_open.assert_called_once_with(4242)
        self.assertEqual(send_signal.call_args_list, [
            mock.call(99, self.picker.signal.SIGSTOP),
            mock.call(99, self.picker.signal.SIGCONT),
        ])
        close_fd.assert_called_once_with(99)
        self.assertEqual(session["openWorkspaces"], [scope])

    def test_archive_registered_stream_preserves_sibling_created_after_confirmation_opens(self):
        self.picker.initialize_project_home(self.project)
        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False):
            stream = self.picker.create_stream(self.project, {"version": 1, "streams": []}, "Target", use_worktree=False)
            # The GUI retains Target while its confirmation is open. A separate
            # writer then registers a sibling before the user confirms.
            sibling = self.picker.create_stream(self.project, {"version": 1, "streams": [stream]}, "New sibling", use_worktree=False)
        load = self.picker.load_stream_registry
        with mock.patch.object(self.picker.fcntl, "flock", wraps=self.picker.fcntl.flock) as lock, \
             mock.patch.object(self.picker, "close_stream"):
            def read_locked(project):
                self.assertEqual(lock.call_args.args[1], self.picker.fcntl.LOCK_EX)
                return load(project)
            with mock.patch.object(self.picker, "load_stream_registry", side_effect=read_locked):
                self.picker.archive_registered_stream(self.project, stream, self.session)
        records = {item["id"]: item for item in load(self.project)["streams"]}
        self.assertIsNotNone(records[stream["id"]]["archivedAt"])
        self.assertIsNone(records[sibling["id"]]["archivedAt"])
        self.assertEqual(records[sibling["id"]]["name"], "New sibling")

    def test_noninteractive_archive_preserves_policy_changed_after_initial_read(self):
        self.picker.initialize_project_home(self.project)
        target = {'id': str(uuid.uuid4()), 'name': 'Target'}
        sibling = {'id': str(uuid.uuid4()), 'name': 'Sibling'}
        stale = {'version': 1, 'streams': [target, sibling]}
        path = self.picker.project_home(self.project) / 'streams.json'
        self.picker.write_json_atomic(path, stale)
        def policy_changed(*_args):
            # Policy commits after resolve_active_stream took its stale snapshot.
            with self.picker.project_stream_registry_lock(self.project):
                fresh = self.picker.canonical_read_stream_registry(self.picker.DATA_ROOT, self.project)
                fresh['streams'][1]['workingRecords'] = 'none'
                self.picker.write_json_atomic(path, fresh)
            return self.session
        with mock.patch.object(self.picker, 'resolve_active_stream', return_value=({'version':1,'projects':[self.project]}, self.project, stale, target)), \
             mock.patch.object(self.picker, 'load_session', return_value=self.session), \
             mock.patch.object(self.picker, 'reconcile_session', side_effect=policy_changed), \
             mock.patch.object(self.picker, 'close_stream'), \
             mock.patch.object(self.picker.subprocess, 'run'):
            self.picker.archive_stream_noninteractive(self.project['id'], target['id'])
        records = {s['id']: s for s in self.picker.load_stream_registry(self.project)['streams']}
        self.assertEqual(records[sibling['id']]['workingRecords'], 'none')
        self.assertIsNotNone(records[target['id']]['archivedAt'])

    def test_archive_stream_closes_workspace_before_registry_update(self):
        stream = {"id": str(uuid.uuid4()), "name": "Focused Work", "archivedAt": None, "updatedAt": "before"}
        stream_registry = {"version": 1, "streams": [stream]}
        calls = []

        def close(_project, _stream, _session, **_kwargs):
            calls.append("close")
            self.assertIsNone(stream["archivedAt"])

        def write(path, value):
            calls.append("write")
            self.assertEqual(path, self.picker.project_home(self.project) / "streams.json")
            self.assertIs(value, stream_registry)
            self.assertIsNotNone(stream["archivedAt"])

        with mock.patch.object(self.picker, "close_stream", side_effect=close), \
             mock.patch.object(self.picker, "write_json_atomic", side_effect=write):
            self.picker.archive_stream(self.project, stream, stream_registry, self.session)

        self.assertEqual(calls, ["close", "write"])
        self.assertNotEqual(stream["updatedAt"], "before")

    def test_archive_stream_retains_managed_worktree_branch_and_uncommitted_files(self):
        repository = self.make_git_repository()
        project = {**self.project, "mainDirectory": str(repository)}
        self.picker.initialize_project_home(project)
        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False):
            stream = self.picker.create_stream(project, {"version": 1, "streams": []}, "Focused Work")
        self.picker.prepare_stream_worktree(project, stream)
        directory = Path(stream["mainDirectory"])
        (directory / "uncommitted.txt").write_text("keep me\n")
        stream_registry = {"version": 1, "streams": [stream]}
        with mock.patch.object(self.picker, "close_stream"), \
             mock.patch.object(self.picker, "write_json_atomic"):
            self.picker.archive_stream(project, stream, stream_registry, self.session)
        self.assertTrue(directory.is_dir())
        self.assertEqual((directory / "uncommitted.txt").read_text(), "keep me\n")
        branch = stream["worktree"]["branch"]
        self.assertEqual(subprocess.run(["git", "-C", str(repository), "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"]).returncode, 0)
        self.assertIsNotNone(stream["archivedAt"])

    def test_archive_stream_close_failure_leaves_stream_active(self):
        stream = {"id": str(uuid.uuid4()), "name": "Focused Work", "archivedAt": None, "updatedAt": "before"}
        stream_registry = {"version": 1, "streams": [stream]}
        with mock.patch.object(self.picker, "close_stream", side_effect=RuntimeError("window refused")), \
             mock.patch.object(self.picker, "write_json_atomic") as write:
            with self.assertRaisesRegex(RuntimeError, "window refused"):
                self.picker.archive_stream(self.project, stream, stream_registry, self.session)
        self.assertIsNone(stream["archivedAt"])
        self.assertEqual(stream["updatedAt"], "before")
        write.assert_not_called()

    def test_archive_project_closes_streams_and_project_before_registry_update(self):
        stream_one = {"id": str(uuid.uuid4()), "name": "One", "archivedAt": None}
        stream_two = {"id": str(uuid.uuid4()), "name": "Two", "archivedAt": None}
        project = {**self.project, "archivedAt": None, "updatedAt": "before"}
        registry = {"version": 1, "projects": [project]}
        self.picker.write_json_atomic(self.picker.REGISTRY_PATH, registry)
        calls = []
        with mock.patch.object(self.picker, 'live_workspace_exists', return_value=False), \
             mock.patch.object(self.picker, "load_stream_registry", return_value={"version": 1, "streams": [stream_one, stream_two]}), \
             mock.patch.object(self.picker, "close_stream", side_effect=lambda _project, stream, _session, **_kwargs: calls.append(("stream", stream["id"]))), \
             mock.patch.object(self.picker, "close_project", side_effect=lambda _project, _session, **_kwargs: calls.append(("project", project["id"]))), \
             mock.patch.object(self.picker, "write_json_atomic") as write:
            self.picker.archive_project(project, registry, self.session)
        self.assertEqual(calls, [("stream", stream_one["id"]), ("stream", stream_two["id"]), ("project", project["id"])])
        self.assertIsNotNone(project["archivedAt"])
        self.assertNotEqual(project["updatedAt"], "before")
        write.assert_called_once_with(self.picker.REGISTRY_PATH, registry)

    def test_archive_project_retains_project_and_stream_homes(self):
        stream = {"id": str(uuid.uuid4()), "name": "One", "mainDirectory": None, "archivedAt": None}
        project = {**self.project, "archivedAt": None, "updatedAt": "before"}
        registry = {"version": 1, "projects": [project]}
        self.picker.write_json_atomic(self.picker.REGISTRY_PATH, registry)
        self.picker.initialize_project_home(project)
        self.picker.initialize_stream_home(project, stream)
        project_marker = self.picker.project_home(project) / "NOTES.md"
        stream_marker = self.picker.stream_home(project, stream) / "NOTES.md"
        project_marker.write_text("project retained\n")
        stream_marker.write_text("stream retained\n")
        self.picker.write_json_atomic(self.picker.project_home(project) / "streams.json", {"version": 1, "streams": [stream]})
        with mock.patch.object(self.picker, "live_workspace_exists", return_value=False):
            self.picker.archive_project(project, registry, self.session)
        saved = __import__("json").loads(self.picker.REGISTRY_PATH.read_text())
        self.assertIsNotNone(saved["projects"][0]["archivedAt"])
        self.assertEqual(project_marker.read_text(), "project retained\n")
        self.assertEqual(stream_marker.read_text(), "stream retained\n")

    def test_archive_project_close_failure_does_not_mark_registry_archived(self):
        stream = {"id": str(uuid.uuid4()), "name": "One", "archivedAt": None}
        project = {**self.project, "archivedAt": None, "updatedAt": "before"}
        registry = {"version": 1, "projects": [project]}
        self.picker.write_json_atomic(self.picker.REGISTRY_PATH, registry)
        with mock.patch.object(self.picker, 'live_workspace_exists', return_value=False), \
             mock.patch.object(self.picker, "load_stream_registry", return_value={"version": 1, "streams": [stream]}), \
             mock.patch.object(self.picker, "close_stream", side_effect=RuntimeError("window refused")), \
             mock.patch.object(self.picker, "close_project"), \
             mock.patch.object(self.picker, "write_json_atomic") as write:
            with self.assertRaisesRegex(RuntimeError, "window refused"):
                self.picker.archive_project(project, registry, self.session)
        self.assertIsNone(project["archivedAt"])
        self.assertEqual(project["updatedAt"], "before")
        write.assert_not_called()

    def test_stale_lock_is_reclaimed(self):
        self.picker.ensure_directory(self.picker.LOCK_PATH)
        (self.picker.LOCK_PATH / "pid").write_text("not-a-pid")
        self.assertTrue(self.picker.acquire_lock())
        self.picker.release_lock()


if __name__ == "__main__":
    unittest.main()
