import ast
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from xml.etree import ElementTree
from unittest import mock

from test_picker import load_picker, ROOT


def label(status):
    return "".join(ElementTree.fromstring(f"<root>{status['text']}</root>").itertext())


class AgentStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.backend = load_picker(self.root)
        self.project = {"id": "p", "name": "Alpha"}
        self.stream = {"id": "s", "name": "Surface"}
        self.registry = {"projects": [self.project]}
        self.activity = self.root / "runtime" / "pi-activity"
        self.activity.mkdir(parents=True)
        self.children = []
        self.addCleanup(self.stop_children)
        patcher = mock.patch.object(self.backend, "load_stream_registry_view", return_value={"streams": [self.stream]})
        patcher.start()
        self.addCleanup(patcher.stop)

    def stop_children(self):
        for child in self.children:
            child.terminate()
            child.wait(timeout=5)

    def agent(self, state="working", stream=True, **overrides):
        env = dict(os.environ, PROJECT_OBJECT_ID="p")
        env.pop("PROJECT_OBJECT_STREAM_ID", None)
        if stream:
            env["PROJECT_OBJECT_STREAM_ID"] = "s"
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], env=env,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.children.append(child)
        record = {"version": 1, "pid": child.pid, "projectId": "p", "streamId": "s" if stream else None,
                  "state": state, "processStartTime": self.backend.process_start_time(child.pid),
                  "sessionId": str(child.pid), "completedRun": "run"}
        record.update(overrides)
        path = self.activity / f"{child.pid}.json"
        path.write_text(json.dumps(record))
        return child, path

    def test_reader_rejects_stale_malformed_unregistered_and_unsafe_records(self):
        valid, _ = self.agent()
        self.agent("idle")
        self.agent(processStartTime="stale")
        self.agent(projectId="unknown")
        self.agent(streamId="unknown")
        self.agent(sessionId=[])
        self.agent(version=2)
        self.agent("bogus")
        dead, _ = self.agent()
        dead.terminate()
        dead.wait(timeout=5)
        _, oversized = self.agent()
        oversized.write_text(" " * 4097)
        _, linked = self.agent()
        target = self.root / "link-target"
        linked.rename(target)
        linked.symlink_to(target)
        (self.activity / "invalid.json").write_text("[]")
        (self.activity / "malformed.json").write_text("{")
        records = self.backend.load_agent_records(self.registry)
        self.assertEqual(len(records), 2)
        self.assertIn(valid.pid, [r[2]["pid"] for r in records])
        self.assertEqual({r[2]["state"] for r in records}, {"working", "idle"})
        self.assertEqual(self.backend.load_agent_records({"projects": [{**self.project, "archivedAt": "now"}]}), [])
        with mock.patch.object(self.backend, "load_stream_registry_view", return_value={"streams": [{**self.stream, "archivedAt": "now"}]}):
            self.assertEqual(self.backend.load_agent_records(self.registry), [])
        other = self.root / "activity-real"
        self.activity.rename(other)
        self.activity.symlink_to(other, target_is_directory=True)
        self.assertEqual(self.backend.load_agent_records(self.registry), [])

    def test_counter_counts_agents_not_scopes_and_excludes_closed(self):
        self.agent()
        self.agent()
        self.agent("idle")
        self.agent(stream=False)
        session = {"openWorkspaces": [self.backend.stream_scope(self.project, self.stream)]}
        with mock.patch.object(self.backend, "read_registry", return_value=(self.registry, False)), \
             mock.patch.object(self.backend, "load_session", return_value=session), \
             mock.patch.object(self.backend, "hypr_json", return_value=[{"name": "Alpha · Surface"}]), \
             mock.patch.object(self.backend, "active_workspace_name", return_value="Elsewhere") as active:
            result = self.backend.working_agents_waybar()
            self.assertEqual(label(result), "● 2  ● 0")
            self.assertEqual(result["class"], "working")
            self.assertIn("2 working (yellow) agents", result["tooltip"])
            active.return_value = "Alpha"
            self.assertEqual(label(self.backend.working_agents_waybar()), "● 3  ● 0")
            session["openWorkspaces"] = []
            active.return_value = "Elsewhere"
            self.assertEqual(label(self.backend.working_agents_waybar()), "● 0  ● 0")
            self.assertEqual(self.backend.working_agents_waybar()["class"], "idle")
            active.return_value = "Alpha · Surface"
            self.assertEqual(label(self.backend.working_agents_waybar()), "● 2  ● 0")

    def test_green_counts_individual_settled_agents_only_in_scopes_without_workers(self):
        worker, working_path = self.agent()
        self.agent("idle")
        self.agent("idle")
        self.agent("idle", stream=False)
        session = {"openWorkspaces": [self.backend.stream_scope(self.project, self.stream), self.backend.project_scope(self.project)]}
        with mock.patch.object(self.backend, "read_registry", return_value=(self.registry, False)), \
             mock.patch.object(self.backend, "load_session", return_value=session), \
             mock.patch.object(self.backend, "hypr_json", return_value=[{"name": "Alpha"}, {"name": "Alpha · Surface"}]) as workspaces, \
             mock.patch.object(self.backend, "active_workspace_name", return_value="Elsewhere") as active:
            result = self.backend.working_agents_waybar()
            self.assertEqual(label(result), "● 1  ● 1")
            spans = list(ElementTree.fromstring(f"<root>{result['text']}</root>"))
            self.assertEqual([s.attrib["foreground"] for s in spans], ["#e7bd63", "#74d3ae"])
            record = json.loads(working_path.read_text())
            record["state"] = "idle"
            working_path.write_text(json.dumps(record))
            result = self.backend.working_agents_waybar()
            self.assertEqual(label(result), "● 0  ● 4")
            self.assertEqual(result["class"], "settled")
            self.assertIn("4 settled (green) agents", result["tooltip"])
            self.assertIn("nobody working", result["tooltip"])
            # A scope removed from the compositor contributes neither color.
            workspaces.return_value = [{"name": "Alpha"}]
            self.assertEqual(label(self.backend.working_agents_waybar()), "● 0  ● 1")
            session["openWorkspaces"] = []
            self.assertEqual(label(self.backend.working_agents_waybar()), "● 0  ● 0")
            active.return_value = "Alpha · Surface"
            self.assertEqual(label(self.backend.working_agents_waybar()), "● 0  ● 3")
            worker.terminate()
            worker.wait(timeout=5)
            self.assertEqual(label(self.backend.working_agents_waybar()), "● 0  ● 2")

    def test_status_failure_is_unknown_not_zero_and_never_notifies_or_writes(self):
        with mock.patch.object(self.backend, "read_registry", side_effect=RuntimeError("unavailable")), \
             mock.patch.object(self.backend, "notify_error") as notify, \
             mock.patch.object(self.backend, "write_json_atomic") as write:
            self.assertEqual(self.backend.working_agents_waybar()["class"], "unknown")
            write.assert_not_called()
            notify.assert_not_called()

    def test_stream_registry_uncertainty_is_unknown_but_gui_keeps_healthy_rows(self):
        self.agent()
        session = {"openWorkspaces": [self.backend.stream_scope(self.project, self.stream)]}
        with mock.patch.object(self.backend, "read_registry", return_value=(self.registry, False)), \
             mock.patch.object(self.backend, "load_session", return_value=session), \
             mock.patch.object(self.backend, "hypr_json", return_value=[{"name": "Alpha · Surface"}]), \
             mock.patch.object(self.backend, "active_workspace_name", return_value="Elsewhere"):
            for view in ({"streams": [], "errors": ["unreadable registry"]},
                         {"streams": [self.stream], "errors": ["invalid sibling"]}):
                with self.subTest(view=view), mock.patch.object(self.backend, "load_stream_registry_view", return_value=view):
                    self.assertEqual(self.backend.working_agents_waybar()["class"], "unknown")
                    self.assertEqual(len(self.backend.load_agent_records(self.registry)), len(view["streams"]))
            with mock.patch.object(self.backend, "load_stream_registry_view", side_effect=OSError("unreadable")):
                self.assertEqual(self.backend.working_agents_waybar()["class"], "unknown")

    def test_unreadable_activity_directory_is_unknown_not_zero(self):
        with mock.patch.object(self.backend, "read_registry", return_value=(self.registry, False)), \
             mock.patch.object(self.backend, "load_session", return_value={"openWorkspaces": []}), \
             mock.patch.object(self.backend, "hypr_json", return_value=[]), \
             mock.patch.object(self.backend, "active_workspace_name", return_value="Elsewhere"), \
             mock.patch.object(Path, "iterdir", side_effect=PermissionError("unreadable")):
            self.assertEqual(self.backend.working_agents_waybar()["class"], "unknown")
            self.assertEqual(self.backend.load_agent_records(self.registry), [])
        self.activity.rmdir()
        with mock.patch.object(self.backend, "read_registry", return_value=(self.registry, False)), \
             mock.patch.object(self.backend, "load_session", return_value={"openWorkspaces": []}), \
             mock.patch.object(self.backend, "hypr_json", return_value=[]), \
             mock.patch.object(self.backend, "active_workspace_name", return_value="Elsewhere"):
            self.assertEqual(label(self.backend.working_agents_waybar()), "● 0  ● 0")

    def test_readonly_session_migration_does_not_write(self):
        session = {"version": 1, "hyprlandInstance": "test-instance", "openProjectIds": ["p"]}
        with mock.patch.object(self.backend, "read_json", return_value=session), \
             mock.patch.object(self.backend, "write_json_atomic") as write:
            self.assertEqual(self.backend.load_session(read_only=True)["openWorkspaces"], [{"kind": "project", "projectId": "p"}])
            write.assert_not_called()

    def test_gui_aggregates_shared_records_without_losing_completion_tokens(self):
        self.agent()
        self.agent()
        self.agent("idle")
        tree = ast.parse((ROOT / "bin" / "project-picker-gui").read_text())
        picker = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PickerApplication")
        method = copy.deepcopy(next(n for n in picker.body if isinstance(n, ast.FunctionDef) and n.name == "load_agent_activity"))
        from attention_stack import AttentionStack
        namespace = {"backend": self.backend, 'AttentionStack': AttentionStack}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])), "gui", "exec"), namespace)
        app = SimpleNamespace(registry=self.registry)
        with mock.patch.object(self.backend, 'hypr_json', return_value=[]):
            self.assertEqual(namespace[method.name](app), {("p", "s"): {"working", "idle"}})
        self.assertEqual(len(app.loaded_agent_completions[("p", "s")]), 3)

    def test_cli_emits_one_json_sample_and_does_not_create_state(self):
        hyprctl = self.root / "hyprctl"
        hyprctl.write_text(f"#!{sys.executable}\nimport json,sys\nprint(json.dumps([] if sys.argv[1] == 'workspaces' else {{'name': 'Elsewhere'}}))\n")
        hyprctl.chmod(0o700)
        env = dict(os.environ, PROJECT_OBJECT_DATA_DIR=str(self.root / "empty-data"),
                   PROJECT_OBJECT_RUNTIME_DIR=str(self.root / "empty-runtime"),
                   PROJECT_OBJECT_STATE_DIR=str(self.root / "empty-state"),
                   PROJECT_PICKER_HYPRCTL=str(hyprctl))
        result = subprocess.run([sys.executable, str(ROOT / "bin" / "project-picker-tui"), "--working-agents-waybar"],
                                env=env, capture_output=True, text=True, timeout=10, check=True)
        self.assertEqual(label(json.loads(result.stdout)), "● 0  ● 0")
        self.assertEqual(len(result.stdout.splitlines()), 1)
        self.assertFalse((self.root / "empty-data").exists())
        self.assertFalse((self.root / "empty-runtime").exists())
        self.assertFalse((self.root / "empty-state").exists())

    def test_waybar_module_is_packaged_polling_and_click_opens_picker(self):
        root = ROOT.parents[2]
        module = (root / "home" / "modules" / "waybar.nix").read_text()
        self.assertIn('"modules-right" = [ "custom/working-agents" ]', module)
        self.assertIn('/bin/project-picker-tui --working-agents-waybar', module)
        self.assertIn('on-click = "${config.programs.project-object.package}/bin/project-picker"', module)
        style = (root / "home" / "config" / "waybar" / "style.css").read_text()
        self.assertIn('#custom-working-agents.working', style)
        self.assertIn('color: #e7bd63', style)
