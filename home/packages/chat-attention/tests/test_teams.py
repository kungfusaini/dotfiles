import json
import os
from pathlib import Path
import struct
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_attention import a, event


class TeamsReaderTests(unittest.TestCase):
    def test_explicit_count_and_clear_only(self):
        for text, count in (("Microsoft Teams (7)", 7), ("Microsoft Teams (0)", 0), ("Microsoft Teams (9999)", 9999)):
            with self.subTest(text=text):
                sample = a.teams_tooltip(text, 10, (123, "start"))
                self.assertEqual(sample.count, count)
                self.assertIs(sample.attention, count > 0)
        for text in ("Microsoft Teams", "Microsoft Teams (unknown)", "Microsoft Teams (01)",
                     "Microsoft Teams (-1)", "Microsoft Teams (10000)", "Microsoft Teams (١)",
                     "Other App (2)", "Microsoft Teams (2) extra", "Microsoft Teams (2)\n"):
            self.assertIsNone(a.teams_tooltip(text, 10, None).attention)

    def probe_item(self, app_id="teams-for-linux_status_icon_1", text="Microsoft Teams (0)", matching_pid=True, copies=1, unreadable_second=False):
        queried = []
        def properties(service, path, interface, prop, deadline=None):
            queried.append(prop)
            if prop == "RegisteredStatusNotifierItems":
                return [f":1.{n}/org/chromium/StatusNotifierItem/1" for n in range(2, 2 + copies)]
            if prop == "Id":
                return app_id
            if prop == "ToolTip":
                return None if unreadable_second and service == ":1.3" else ["teams", [], "", text]
            self.fail("Unexpected property")
        with patch.object(a, "bus_property", side_effect=properties), patch.object(a, "sender_pid", return_value=os.getpid() if matching_pid else None):
            sample = a.probe_teams([{"class": "teams-for-linux", "pid": os.getpid()}], 10)
        return sample, queried

    def test_owner_checks_and_exact_native_ids(self):
        sample, _ = self.probe_item()
        self.assertEqual(sample.count, 0)
        self.assertEqual(sample.owner, a.process_identity(os.getpid()))
        sample, queried = self.probe_item(matching_pid=False)
        self.assertIsNone(sample.attention)
        self.assertEqual(queried, ["RegisteredStatusNotifierItems"])
        for app_id in ("Slack_status_icon_1", "teams-for-linux_status_icon_0", "teams-for-linux_status_icon_01",
                       "teams-for-linux_status_icon_1_extra", "teams-for-linux_status_icon_1234567890"):
            sample, queried = self.probe_item(app_id=app_id)
            self.assertIsNone(sample.attention)
            self.assertNotIn("ToolTip", queried)

    def test_unknown_duplicates_and_missing_remain_unknown(self):
        self.assertIsNone(self.probe_item(text="Microsoft Teams")[0].attention)
        self.assertIsNone(self.probe_item(copies=2)[0].attention)
        self.assertIsNone(self.probe_item(copies=2, unreadable_second=True)[0].attention)
        with patch.object(a, "bus_property", return_value=None):
            self.assertIsNone(a.probe_teams([{"class": "teams-for-linux", "pid": os.getpid()}], 10).attention)
        self.assertIsNone(a.probe_teams([], 10).attention)

    def test_event_queued_during_probe_cannot_override_native_zero(self):
        # Emit a synthetic positive event after the probe starts but BEFORE
        # its native tooltip reply. The subsequently observed native zero is
        # newer and must win, even when the queued event is processed later.
        read_fd, write_fd = os.pipe()
        monitor = SimpleNamespace(stdout=os.fdopen(read_fd, "rb", buffering=0),
            poll=lambda: None, terminate=lambda: os.close(write_fd), wait=lambda timeout=None: 0)
        sent = False
        outputs = []
        def properties(service, path, interface, prop, deadline=None):
            nonlocal sent
            if prop == "RegisteredStatusNotifierItems":
                return [":1.2/org/chromium/StatusNotifierItem/1"]
            if prop == "Id":
                return "teams-for-linux_status_icon_1"
            if prop == "ToolTip":
                if sent:
                    return None  # Next native probe fails: do not revive rejected event.
                os.write(write_fd, (json.dumps(event(3)) + "\n").encode())
                sent = True
                return ["teams", [], "", "Microsoft Teams (0)"]
            self.fail("Unexpected property")
        clients = [{"class": "teams-for-linux", "pid": os.getpid()}]
        with patch.object(a, "start_monitor", return_value=monitor), patch.object(a, "windows", return_value=clients), patch.object(a, "bus_property", side_effect=properties), patch.object(a, "sender_pid", return_value=os.getpid()), patch.object(a, "emit", side_effect=lambda samples, ttl: outputs.append(dict(samples))):
            self.assertEqual(a.watch(0.1, 60), 0)
        self.assertTrue(sent)
        self.assertTrue(any(row["teams"].count == 0 for row in outputs))
        self.assertIsNone(outputs[-1]["teams"].attention)
        self.assertFalse(any(row["teams"].count == 3 for row in outputs))

    def test_new_native_fact_invalidates_previously_accepted_event_cache(self):
        read_fd, write_fd = os.pipe()
        os.write(write_fd, b"{}\n")
        monitor = SimpleNamespace(stdout=os.fdopen(read_fd, "rb", buffering=0),
            poll=lambda: None, terminate=lambda: os.close(write_fd), wait=lambda timeout=None: 0)
        owner = a.process_identity(os.getpid())
        old = a.Sample(3, True, "synthetic event", 1, owner)
        zero = a.Sample(0, False, "synthetic native", 2, owner)
        calls = 0
        outputs = []
        def probe(*_args):
            nonlocal calls
            calls += 1
            if calls == 2:
                os.write(write_fd, b"null\n")  # Wake selector for the failing next probe.
            return {"teams": zero if calls == 2 else a.Sample()}
        clients = [{"class": "teams-for-linux", "pid": os.getpid()}]
        with patch.object(a, "start_monitor", return_value=monitor), patch.object(a, "windows", return_value=clients), patch.object(a, "probe", side_effect=probe), patch.object(a, "accept_teams", return_value=old), patch.object(a, "emit", side_effect=lambda samples, ttl: outputs.append(dict(samples))):
            self.assertEqual(a.watch(0.1, 60), 0)
        counts = [row["teams"].count for row in outputs]
        self.assertIn(3, counts)
        zero_index = counts.index(0)
        self.assertNotIn(3, counts[zero_index + 1:])
        self.assertIsNone(outputs[-1]["teams"].attention)

    def test_native_sample_survives_event_subscription_failure(self):
        # A dead optional event monitor must not erase a current native tray
        # count, including explicit zero. No live compositor/bus queried.
        process = subprocess.Popen(["true"], stdout=subprocess.PIPE)
        process.wait()
        outputs = []
        current = a.Sample(0, False, "Teams native tray tooltip", 10)
        with patch.object(a, "start_monitor", return_value=process), patch.object(a, "windows", return_value=[]), patch.object(a, "probe", return_value={"teams": current}), patch.object(a, "emit", side_effect=lambda samples, ttl: outputs.append(dict(samples))):
            self.assertEqual(a.watch(1, 60), 1)
        self.assertEqual(outputs[-1]["teams"], current)


@unittest.skipUnless(os.environ.get("CHAT_ATTENTION_TEAMS_ASAR"), "packaged Teams source test only")
class TeamsPackageTests(unittest.TestCase):
    def test_actual_packaged_native_tray_count_updates(self):
        # Read only the immutable, patched app source, never the user's app
        # data. Electron is replaced with minimal stubs: no GUI or app launch.
        path = Path(os.environ["CHAT_ATTENTION_TEAMS_ASAR"])
        with path.open("rb") as handle:
            header = struct.unpack("<4I", handle.read(16))
            tree = json.loads(handle.read(header[3]))
            entry = tree["files"]["app"]["files"]["menus"]["files"]["tray.js"]
            handle.seek(8 + header[1] + int(entry["offset"]))
            source = handle.read(entry["size"]).decode()
        script = r'''
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
let tray, handler;
const flashes = [];
class Tray {
  constructor(image) { this.image = image; tray = this; }
  setToolTip(text) { this.tooltip = text; }
  setImage(image) { this.image = image; }
  setContextMenu() {}
  on() {}
  isDestroyed() { return false; }
}
const electron = {Tray, Menu:{buildFromTemplate: items => items},
  ipcMain:{on:(name, callback) => { assert.equal(name, "tray-update"); handler=callback; }},
  nativeImage:{createFromPath: path => ({path}), createFromDataURL: data => ({data})}};
const context = {module:{exports:{}}, require:name => {
  if (name === "electron") return electron;
  if (name === "node:os") return {platform:()=>"linux"};
  throw new Error("Unexpected import");
}};
vm.runInNewContext(fs.readFileSync(0, "utf8"), context);
const window = {flashFrame: value => flashes.push(value)};
const app = new context.module.exports(window, [], "fixture-icon.png", {appTitle:"Microsoft Teams"});
assert.equal(tray.tooltip, "Microsoft Teams"); // Startup unknown, NOT (0).
app.initialize();
for (const count of [3, 0, 9999]) {
  handler({}, {icon:null, flash:false, count});
  assert.equal(tray.tooltip, `Microsoft Teams (${count})`);
  assert.equal(tray.image.path, "fixture-icon.png");
}
for (const count of [undefined, null, NaN, Infinity, true, "0", -1, 1.5, 10000]) {
  handler({}, {icon:null, flash:false, count});
  assert.equal(tray.tooltip, "Microsoft Teams");
}
assert.equal(flashes.length, 12);
assert(flashes.every(value => value === false));
console.log("PASS: native startup/positive/zero/invalid badge tooltip and original image/flash behavior");
'''
        result = subprocess.run(["node", "-e", script], input=source, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS:", result.stdout)


if __name__ == "__main__":
    unittest.main()
