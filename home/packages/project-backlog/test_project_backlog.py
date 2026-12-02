import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import socket
import tempfile
import time
import unittest
from unittest import mock
import uuid
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "project-object" / "lib"))
spec = importlib.util.spec_from_file_location("project_backlog", ROOT / "project-backlog.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = self.root / "data"
        self.project_id, self.stream_id = str(uuid.uuid4()), str(uuid.uuid4())
        self.scope = {"projectId": self.project_id, "streamId": self.stream_id, "port": 16420}
        self.config = {"binary": os.environ.get("BACKLOG_TEST_BINARY", "/test/backlog"), "scopes": [self.scope]}
        self.home = self.data / "projects" / self.project_id
        self.stream_home = self.home / "streams" / self.stream_id
        self.stream_home.mkdir(parents=True)
        self.project = {"id": self.project_id, "name": "Alpha", "mainDirectory": str(self.root)}
        self.stream = {"id": self.stream_id, "name": "Work"}
        self.write_registry()
        self.patch = mock.patch.dict(os.environ, {"PROJECT_OBJECT_DATA_DIR": str(self.data), "PROJECT_OBJECT_ID": self.project_id, "PROJECT_OBJECT_STREAM_ID": self.stream_id})
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def write_registry(self):
        (self.data / "projects.json").write_text(json.dumps({"version": 1, "projects": [self.project]}))
        (self.home / "streams.json").write_text(json.dumps({"version": 1, "streams": [self.stream]}))

    def test_attached_scope_selects_only_exact_pair(self):
        self.assertEqual(bridge.select_scope(self.config), self.scope)
        with mock.patch.dict(os.environ, {"PROJECT_OBJECT_STREAM_ID": str(uuid.uuid4())}):
            self.assertIsNone(bridge.select_scope(self.config))
        # An explicit project-only open must not inherit the caller's stream.
        self.assertIsNone(bridge.select_scope(self.config, self.project_id))

    def test_ambiguous_configuration_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError, "Ambiguous"):
            bridge.select_scope({"scopes": [self.scope, self.scope]})

    def test_canonical_private_home_not_checkout(self):
        home, name = bridge.resolve(self.scope)
        self.assertEqual(home, self.stream_home)
        self.assertEqual(name, "Alpha · Work")
        self.assertNotEqual(home, Path(self.project["mainDirectory"]))

    def project_policy(self):
        self.config["projects"] = [{"projectId": self.project_id, "ports": [16421, 16430]}]
        self.config["scopes"] = []
        return bridge.select_scope(self.config)

    def test_project_policy_covers_parent_and_future_stream_but_not_other_projects(self):
        selected = self.project_policy()
        self.assertEqual(selected["streamId"], self.stream_id)
        self.assertEqual(bridge.select_scope(self.config, self.project_id)["streamId"], None)
        future = str(uuid.uuid4())
        self.assertEqual(bridge.select_scope(self.config, self.project_id, future)["streamId"], future)
        with self.assertRaisesRegex(RuntimeError, "missing or archived"):
            bridge.resolve(bridge.select_scope(self.config, self.project_id, future))
        self.assertIsNone(bridge.select_scope(self.config, str(uuid.uuid4())))
        self.assertEqual(bridge.select_scope(self.config, key=self.stream_id), selected)
        self.assertEqual(bridge.select_scope(self.config, key=self.project_id)["streamId"], None)
        self.assertFalse((self.home / ".backlog-ports.json").exists())
        self.assertFalse((self.stream_home / "issues").exists())
        self.config["scopes"] = [self.scope]
        self.assertEqual(bridge.select_scope(self.config), self.scope, "Explicit legacy scope retains its port and unit")

    def test_registry_pm_policy_is_inherited_without_migrating_other_projects(self):
        self.config.update(scopes=[], projects=[], newProjects=False, defaultPorts=[16600, 16610])
        self.assertIsNone(bridge.select_scope(self.config), 'Unmarked existing projects remain opted out')
        self.project['workingRecords'] = 'backlog'; self.write_registry()
        parent = bridge.select_scope(self.config, self.project_id)
        child = bridge.select_scope(self.config)
        self.assertEqual(parent['portPool'], 'default')
        self.assertEqual(child['streamId'], self.stream_id)
        self.assertEqual(bridge.select_scope(self.config, key=self.stream_id), child)
        self.assertEqual(bridge.unit(child), f'project-backlog@{self.stream_id}.service')
        self.assertFalse((self.data / '.backlog-default-ports.json').exists())
        self.assertFalse((self.stream_home / 'issues').exists())
        self.assertIsNone(bridge.select_scope(self.config, str(uuid.uuid4())), 'Unknown projects are not auto-enabled by the creation default')

    def test_shared_default_ports_are_lazy_stable_and_unique_across_projects(self):
        self.config.update(scopes=[], projects=[], defaultPorts=[16600, 16610])
        self.project['workingRecords'] = 'backlog'; self.write_registry()
        other_id = str(uuid.uuid4())
        other = {'id': other_id, 'name': 'Beta', 'mainDirectory': str(self.root), 'workingRecords':'backlog'}
        (self.data / 'projects' / other_id).mkdir()
        (self.data / 'projects.json').write_text(json.dumps({'version':1,'projects':[self.project, other]}))
        scopes = [bridge.select_scope(self.config, self.project_id), bridge.select_scope(self.config), bridge.select_scope(self.config, other_id)]
        with ThreadPoolExecutor(max_workers=6) as pool:
            allocated = list(pool.map(lambda s: bridge.with_port(self.config,s), scopes * 3))
        self.assertEqual(len({s['port'] for s in allocated}),3)
        for scope in scopes:
            self.assertEqual(len({s['port'] for s in allocated if bridge.scope_key(s) == bridge.scope_key(scope)}),1)
        self.assertEqual((self.data / '.backlog-default-ports.json').stat().st_mode & 0o777, 0o600)
        self.assertFalse((self.home / '.backlog-ports.json').exists())
        self.assertFalse((self.stream_home / 'issues').exists())
        self.config['scopes'] = [self.scope | {'port':16600}]
        with self.assertRaisesRegex(RuntimeError, 'overlaps'):
            bridge.with_port(self.config, scopes[0])

    def test_service_instance_keys_reject_cross_project_and_root_stream_collisions(self):
        self.project_policy()
        other_id = str(uuid.uuid4()); other = {"id": other_id, "name": "Beta", "mainDirectory": str(self.root)}
        other_home = self.data / "projects" / other_id
        (other_home / "streams" / self.stream_id).mkdir(parents=True)
        (other_home / "streams.json").write_text(json.dumps({"version": 1, "streams": [{"id": self.stream_id, "name": "Collision"}]}))
        (self.data / "projects.json").write_text(json.dumps({"version": 1, "projects": [self.project, other]}))
        self.config["projects"].append({"projectId": other_id, "ports": [16521, 16530]})
        self.config["scopes"] = [self.scope]
        with self.assertRaisesRegex(RuntimeError, "Ambiguous Backlog instance"):
            bridge.select_scope(self.config, key=self.stream_id)
        self.stream["id"] = self.project_id
        self.write_registry()
        with self.assertRaisesRegex(RuntimeError, "Ambiguous Backlog instance"):
            bridge.select_scope(self.config, key=self.project_id)

    def test_dynamic_ports_are_stable_serialized_and_distinct(self):
        selected = self.project_policy()
        parent = bridge.select_scope(self.config, self.project_id)
        with ThreadPoolExecutor(max_workers=8) as pool:
            allocated = list(pool.map(lambda s: bridge.with_port(self.config, s), [selected, parent] * 4))
        self.assertEqual(len({s["port"] for s in allocated}), 2)
        port = bridge.with_port(self.config, selected)["port"]
        self.assertTrue(all(s["port"] == port for s in allocated if s["streamId"]))
        self.assertEqual(bridge.unit(selected), f"project-backlog@{self.stream_id}.service")
        self.assertEqual(bridge.unit(parent, viewer=True), f"project-backlog-viewer@{self.project_id}.service")
        self.assertEqual((self.home / ".backlog-ports.json").stat().st_mode & 0o777, 0o600)
        self.assertFalse((self.stream_home / "issues").exists(), "Allocation alone does not create records")

    def test_port_map_rejects_links_corruption_duplicates_and_exhaustion(self):
        selected = self.project_policy(); path = self.home / ".backlog-ports.json"
        outside = self.root / "outside.json"; outside.write_text('{}')
        path.symlink_to(outside)
        with self.assertRaisesRegex(RuntimeError, "Unsafe"):
            bridge.with_port(self.config, selected)
        self.assertEqual(outside.read_text(), '{}'); path.unlink()
        for value in [[], {"version": 1, "ports": {self.project_id: 0}}, {"version": 1, "ports": {self.project_id: 16421, self.stream_id: 16421}}]:
            path.write_text(json.dumps(value))
            with self.assertRaises(RuntimeError): bridge.with_port(self.config, selected)
        selected["ports"] = [16421, 16421]
        path.write_text(json.dumps({"version": 1, "ports": {self.project_id: 16421}}))
        with self.assertRaisesRegex(RuntimeError, "exhausted"): bridge.with_port(self.config, selected)

    def test_project_readiness_and_configuration_probes_never_create_state(self):
        self.project_policy()
        with mock.patch.object(bridge, "settings", return_value=self.config):
            for command, status in [("configured", 0), ("enabled", None)]:
                with mock.patch.object(sys, "argv", ["project-backlog", command]):
                    if status is None:
                        with self.assertRaisesRegex(RuntimeError, "not been initialized"): bridge.main()
                    else:
                        with self.assertRaises(SystemExit) as result: bridge.main()
                        self.assertEqual(result.exception.code, status)
        self.assertFalse((self.home / ".backlog-ports.json").exists())
        self.assertFalse((self.home / ".backlog-ports.lock").exists())
        self.assertFalse((self.stream_home / "issues").exists())
        self.stream["archivedAt"] = "2026-01-01T00:00:00Z"; self.write_registry()
        self.assertIsNone(bridge.select_scope(self.config, key=self.stream_id))
        with self.assertRaisesRegex(RuntimeError, "missing or archived"): bridge.resolve(bridge.select_scope(self.config))

    def test_archived_scope_is_rejected(self):
        self.stream["archivedAt"] = "2026-01-01T00:00:00Z"
        self.write_registry()
        with self.assertRaisesRegex(RuntimeError, "missing or archived"):
            bridge.resolve(self.scope)

    def test_symlinked_store_cannot_redirect_initialization(self):
        outside = self.root / "outside"
        outside.mkdir()
        (self.stream_home / "issues").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(bridge.RegistryError), mock.patch.object(bridge.subprocess, "run") as run:
            bridge.ensure_store(self.config, self.scope)
        run.assert_not_called()
        self.assertEqual(list(outside.iterdir()), [])

    def test_initialize_only_once_without_git_or_agent_instructions(self):
        def init(args, **kw):
            self.assertIn("--no-git", args)
            self.assertIn("none", args)
            path = Path(kw["env"]["BACKLOG_CWD"]) / "backlog"
            path.mkdir()
            (path / "config.yml").write_text("filesystemOnly: true\n")
        with mock.patch.object(bridge.subprocess, "run", side_effect=init) as run:
            store, _ = bridge.ensure_store(self.config, self.scope)
            bridge.ensure_store(self.config, self.scope)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(store.stat().st_mode & 0o777, 0o700)
        self.assertFalse((store / ".git").exists())
        self.assertFalse((self.stream_home / "AGENTS.md").exists())

    def test_matching_viewer_is_retained_without_focus_or_launch(self):
        name = "Alpha · Work"
        display_name = " A name with surrounding spaces "
        window = {"mapped": True, "workspace": {"name": name}, "title": display_name + " - Task Management", "class": "vivaldi-127.0.0.1__poagent123-profile"}
        with mock.patch.object(bridge, "clients", return_value=[window]), mock.patch.object(bridge, "ensure_store", return_value=(self.stream_home / "issues", name)), mock.patch.object(bridge, "project_name", return_value=display_name), mock.patch.object(bridge, "api_project_name", return_value=display_name), mock.patch.object(bridge.subprocess, "run") as run:
            bridge.show(self.config, self.scope)
        self.assertEqual(run.call_count, 1)
        self.assertIn("systemctl", run.call_args.args[0])
        window["workspace"]["name"] = "Other"
        with mock.patch.object(bridge, "clients", return_value=[window]):
            self.assertFalse(bridge.viewer_exists(name, name + " — Issues"))

    def test_new_viewer_uses_verified_launcher_and_exact_workspace(self):
        with mock.patch.object(bridge, "viewer_exists", side_effect=[False, True]), mock.patch.object(bridge, "ensure_store", return_value=(self.stream_home / "issues", "Alpha · Work")), mock.patch.object(bridge, "project_name", return_value="Changed display name"), mock.patch.object(bridge, "api_project_name", return_value="Changed display name") as ready, mock.patch.object(bridge.subprocess, "run") as run:
            bridge.show(self.config, self.scope)
        launch = run.call_args_list[1]
        self.assertEqual(launch.args[0], ["project-workspace-exec", "project-browser", "open", "http://127.0.0.1:16420/connected"])
        self.assertEqual(launch.kwargs["env"]["PROJECT_OBJECT_WORKSPACE_NAME"], "Alpha · Work")
        ready.assert_called_once_with(self.scope)

    def test_edited_display_name_reloads_only_server_and_retains_existing_viewer(self):
        with mock.patch.object(bridge, "ensure_store", return_value=(self.stream_home / "issues", "Alpha · Work")), mock.patch.object(bridge, "project_name", return_value="New title"), mock.patch.object(bridge, "api_project_name", side_effect=["Old title", "New title"]), mock.patch.object(bridge, "viewer_exists", side_effect=[False, True]), mock.patch.object(bridge.subprocess, "run") as run:
            bridge.show(self.config, self.scope)
        self.assertEqual([call.args[0][2] for call in run.call_args_list], ["start", "restart"])
        self.assertTrue(all(call.args[0][0] == "systemctl" for call in run.call_args_list))

    def test_enabled_probe_is_read_only_and_distinguishes_opt_out_from_failure(self):
        config_path = self.root / "settings.json"
        config_path.write_text(json.dumps(self.config))
        todo = self.stream_home / "TODO.md"
        todo.write_text("Legacy work stays untouched.\n")
        env = {**os.environ, "PROJECT_BACKLOG_CONFIG": str(config_path), "PYTHONPATH": str(ROOT.parent / "project-object" / "lib"), "PYTHONDONTWRITEBYTECODE": "1"}
        command = [sys.executable, str(ROOT / "project-backlog.py"), "enabled", "--project-id", self.project_id]
        missing_store = subprocess.run([*command, "--stream-id", self.stream_id], env=env, capture_output=True, text=True)
        self.assertEqual(missing_store.returncode, 2)
        self.assertFalse((self.stream_home / "issues").exists())
        store_config = self.stream_home / "issues" / "backlog" / "config.yml"
        store_config.parent.mkdir(parents=True)
        store_config.write_text("projectName: Fixture\nfilesystemOnly: true\n")
        before = {p: p.read_bytes() for p in self.stream_home.rglob("*") if p.is_file()}
        enabled = subprocess.run([*command, "--stream-id", self.stream_id], env=env, capture_output=True, text=True)
        self.assertEqual(enabled.returncode, 0, enabled.stderr)
        self.assertEqual(enabled.stdout, "")
        # Explicit project-only context cannot accidentally inherit a stream.
        opted_out = subprocess.run(command, env=env, capture_output=True, text=True)
        self.assertEqual(opted_out.returncode, 1)
        self.stream["archivedAt"] = "2026-01-01T00:00:00Z"
        self.write_registry()
        broken = subprocess.run([*command, "--stream-id", self.stream_id], env=env, capture_output=True, text=True)
        self.assertEqual(broken.returncode, 2)
        config_path.write_text("{")
        malformed = subprocess.run([*command, "--stream-id", self.stream_id], env=env, capture_output=True, text=True)
        self.assertEqual(malformed.returncode, 2)
        self.assertEqual({p: p.read_bytes() for p in self.stream_home.rglob("*") if p.is_file()}, before)
        self.assertEqual(todo.read_text(), "Legacy work stays untouched.\n")

    def test_other_scope_open_is_a_noop(self):
        with mock.patch.object(bridge, "settings", return_value=self.config), mock.patch.object(sys, "argv", ["project-backlog", "open", "--if-enabled", "--project-id", str(uuid.uuid4())]), mock.patch.object(bridge.subprocess, "run") as run:
            bridge.main()
        run.assert_not_called()

    def test_initializer_rejects_registered_foreign_and_unsafe_staging_before_mutation(self):
        self.project_policy()
        future=str(uuid.uuid4());staging=self.home/'streams'/f'.{future}.creating-123-456';staging.mkdir()
        def args(stream=future, path=staging, project=None, tasks='[]'):
            return ['--project-id',project or self.project_id,'--stream-id',stream,'--name','Future','--staging',str(path),'--tasks-json',tasks]
        with mock.patch.object(bridge.subprocess,'run') as run:
            for argv in [args(stream=self.stream_id),args(project=str(uuid.uuid4())),args(path=self.root),args(tasks='["bad\\nline"]')]:
                with self.assertRaises((RuntimeError,ValueError)):bridge.prepare_stream(self.config,argv)
            staging.rmdir();staging.symlink_to(self.root,target_is_directory=True)
            with self.assertRaisesRegex(RuntimeError,'Unsafe'):bridge.prepare_stream(self.config,args())
        run.assert_not_called()
        self.assertFalse((self.stream_home/'issues').exists())

    @unittest.skipUnless(os.environ.get("BACKLOG_TEST_BINARY"), "set BACKLOG_TEST_BINARY for unpublished initialization")
    def test_real_initializer_seeds_only_unpublished_staging_and_ordinary_access_rejects_it(self):
        self.project_policy()
        future=str(uuid.uuid4());staging=self.home/'streams'/f'.{future}.creating-123-456';staging.mkdir()
        before=(self.home/'streams.json').read_bytes()
        bridge.prepare_stream(self.config,['--project-id',self.project_id,'--stream-id',future,'--name','Future','--staging',str(staging),'--tasks-json','["Inspect report"]'])
        result=subprocess.check_output([self.config['binary'],'task','list','--json'],env=bridge.environment(staging/'issues'),text=True)
        self.assertEqual([t['title'] for t in json.loads(result)['tasks']],['Inspect report'])
        self.assertEqual((self.home/'streams.json').read_bytes(),before)
        self.assertIsNone(bridge.select_scope(self.config,key=future))
        with self.assertRaisesRegex(RuntimeError,'missing or archived'):bridge.resolve(bridge.select_scope(self.config,self.project_id,future))
        self.assertFalse((self.home/'streams'/future).exists())
        self.assertFalse((self.home/'.backlog-ports.json').exists())

    @unittest.skipUnless(os.environ.get("BACKLOG_TEST_BINARY"), "set BACKLOG_TEST_BINARY for real server fixture")
    def test_real_server_and_editable_name_readiness(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.scope["port"] = sock.getsockname()[1]
        config_path = self.root / "settings.json"
        config_path.write_text(json.dumps(self.config))
        env = {**os.environ, "PROJECT_BACKLOG_CONFIG": str(config_path), "PYTHONPATH": str(ROOT.parent / "project-object" / "lib")}
        with (self.root / "server.log").open("w") as log:
            server = subprocess.Popen([sys.executable, str(ROOT / "project-backlog.py"), "serve", "--scope", self.stream_id], env=env, stdout=log, stderr=log)
            try:
                deadline = time.monotonic() + 10
                while bridge.api_project_name(self.scope) != "Alpha · Work — Issues":
                    if server.poll() is not None or time.monotonic() > deadline:
                        self.fail((self.root / "server.log").read_text())
                    time.sleep(0.05)
                store = self.stream_home / "issues"
                subprocess.run([self.config["binary"], "config", "set", "projectName", " Changed after server start "], env=bridge.environment(store), check=True, capture_output=True)
                server.terminate()
                server.wait(timeout=5)
                server = subprocess.Popen([sys.executable, str(ROOT / "project-backlog.py"), "serve", "--scope", self.stream_id], env=env, stdout=log, stderr=log)
                deadline = time.monotonic() + 5
                while bridge.api_project_name(self.scope) != bridge.project_name(self.config, store):
                    if time.monotonic() > deadline:
                        self.fail("Server did not expose the edited display name")
                    time.sleep(0.05)
            finally:
                server.terminate()
                server.wait(timeout=5)

    @unittest.skipUnless(os.environ.get("BACKLOG_TEST_BINARY"), "set BACKLOG_TEST_BINARY for real CLI fixture")
    def test_real_cli_records_are_shared_from_unrelated_checkouts(self):
        original_umask = os.umask(0o077)
        try:
            store, _ = bridge.ensure_store(self.config, self.scope)
            a, b = self.root / "checkout-a", self.root / "checkout-b"
            a.mkdir(); b.mkdir()
            env = bridge.environment(store)
            subprocess.run([self.config["binary"], "task", "create", "Shared record", "--plain"], cwd=a, env=env, check=True, capture_output=True)
            read = subprocess.run([self.config["binary"], "task", "list", "--json"], cwd=b, env=env, check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(read.stdout)["tasks"][0]["title"], "Shared record")
            subprocess.run([self.config["binary"], "config", "set", "projectName", " Renamed in Settings "], cwd=a, env=env, check=True, capture_output=True)
            self.assertEqual(bridge.project_name(self.config, store), " Renamed in Settings ")
            window = {"mapped": True, "workspace": {"name": "Alpha · Work"}, "title": " Renamed in Settings  - Task Management", "class": "vivaldi-127.0.0.1__poagent123-profile"}
            with mock.patch.object(bridge, "clients", return_value=[window]):
                self.assertTrue(bridge.viewer_exists("Alpha · Work", bridge.project_name(self.config, store)))
            self.assertEqual(list(a.iterdir()), [])
            self.assertEqual(list(b.iterdir()), [])
            self.assertFalse((self.stream_home / "TODO.md").exists())
        finally:
            os.umask(original_umask)


if __name__ == "__main__":
    unittest.main()
