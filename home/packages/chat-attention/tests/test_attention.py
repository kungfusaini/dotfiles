import asyncio
import importlib.util
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("attention", ROOT / "attention.py")
a = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = a
spec.loader.exec_module(a)


def event(count=3):
    return {"type": "signal", "sender": ":1.10", "interface": a.INTERFACE, "member": "Update",
            "timestamp-realtime": int(time.time() * 1_000_000),
            "payload": {"type": "sa{sv}", "data": ["application://teams-for-linux.desktop",
            {"count": {"type": "x", "data": count},
             "count-visible": {"type": "b", "data": count > 0}}]}}


class ReducerTests(unittest.TestCase):
    def test_complete_sum_and_breakdown(self):
        result = a.render({app: a.Sample(n, n > 0, "synthetic", 10)
                           for app, n in zip(a.APPS, (3, 2, 1))}, 11)
        self.assertEqual(result["text"], "💬 6")
        self.assertTrue(result["complete"])
        self.assertEqual(result["apps"]["slack"]["count"], 2)
        self.assertIn("not a total of unread messages", result["tooltip"])

    def test_missing_is_not_zero(self):
        result = a.render({}, 10)
        self.assertEqual(result["text"], "💬 ?")
        self.assertEqual(result["class"], "unknown")
        self.assertFalse(result["complete"])

    def test_partial_count_is_lower_bound(self):
        result = a.render({"teams": a.Sample(3, True, "synthetic", 10)}, 11)
        self.assertEqual(result["text"], "💬 3+ ?")
        self.assertIsNone(result["apps"]["slack"]["count"])

    def test_dot_not_invented_as_one(self):
        values = {app: a.Sample(0, False, "synthetic", 10) for app in a.APPS}
        values["whatsapp"] = a.Sample(None, True, "synthetic", 10)
        self.assertEqual(a.render(values, 11)["text"], "💬 •")
        values["teams"] = a.Sample(2, True, "synthetic", 10)
        self.assertEqual(a.render(values, 11)["text"], "💬 2+")

    def test_explicit_clear_is_only_complete_zero(self):
        values = {app: a.Sample(0, False, "synthetic", 10) for app in a.APPS}
        self.assertEqual(a.render(values, 11)["text"], "💬 0")
        values.pop("slack")
        self.assertEqual(a.render(values, 11)["text"], "💬 ?")

    def test_stale_and_future_samples_are_unknown(self):
        for stamp in (1, 101):
            with self.subTest(stamp=stamp):
                result = a.render({"teams": a.Sample(4, True, "synthetic", stamp)}, 100, 60)
                self.assertEqual(result["text"], "💬 ?")
                self.assertEqual(result["apps"]["teams"]["state"], "stale")
                self.assertIsNone(result["apps"]["teams"]["count"])

    def test_boundary_expires(self):
        self.assertEqual(a.render({"teams": a.Sample(1, True, "synthetic", 10)}, 70)["text"], "💬 ?")

    def test_bad_samples_rejected(self):
        for count, attention in ((True, True), (-1, True), (10000, True), (1, False), (0, True), ("2", True)):
            with self.subTest(count=count):
                with self.assertRaises(ValueError):
                    a.Sample(count, attention)
        for stamp in (float("nan"), float("inf"), -1):
            with self.assertRaises(ValueError):
                a.Sample(0, False, at=stamp)


class ProviderTests(unittest.TestCase):
    def test_teams_count_and_explicit_zero(self):
        self.assertEqual(a.teams_event(event()), 3)
        self.assertEqual(a.teams_event(event(0)), 0)

    def test_teams_rejects_unrelated_and_malformed(self):
        variants = [None, {}, {**event(), "type": "method_call"}, {**event(), "interface": "other"}]
        for count in (True, -1, 10000, "3"):
            m = event()
            m["payload"]["data"][1]["count"]["data"] = count
            variants.append(m)
        for modify in (
            lambda m: m["payload"]["data"].__setitem__(0, "application://slack.desktop"),
            lambda m: m["payload"].__setitem__("type", "s"),
            lambda m: m["payload"]["data"][1].pop("count"),
            lambda m: m["payload"]["data"][1]["count"].__setitem__("type", "s"),
            lambda m: m["payload"]["data"][1]["count-visible"].__setitem__("data", False),
            lambda m: m["payload"]["data"][1]["count-visible"].__setitem__("data", 1),
        ):
            m = event()
            modify(m)
            variants.append(m)
        for m in variants:
            with self.subTest(message=m):
                self.assertIsNone(a.teams_event(m))

    def test_numeric_sender_must_be_owned_by_mapped_teams(self):
        owner = a.process_identity(os.getpid())
        clients = [{"class": "teams-for-linux", "pid": os.getpid()}]
        with patch.object(a, "sender_pid", return_value=os.getpid()):
            self.assertEqual(a.accept_teams(event(), clients, 10).owner, owner)
            self.assertIsNone(a.accept_teams(event(), [], 10))
            self.assertIsNone(a.accept_teams(event(), [{"class": "slack", "pid": os.getpid()}], 10))
        with patch.object(a, "sender_pid", return_value=None):
            self.assertIsNone(a.accept_teams(event(), clients, 10))

    def test_queued_event_keeps_original_age(self):
        message = event()
        message["timestamp-realtime"] = 100_000_000
        clients = [{"class": "teams-for-linux", "pid": os.getpid()}]
        with patch.object(a.time, "time", return_value=220), patch.object(a, "sender_pid", return_value=os.getpid()):
            sample = a.accept_teams(message, clients, 1000)
            self.assertEqual(sample.at, 880)
            self.assertEqual(a.render({"teams": sample}, 1000)["apps"]["teams"]["state"], "stale")
            for stamp in (None, 0, True, 221_000_000):
                message["timestamp-realtime"] = stamp
                self.assertIsNone(a.accept_teams(message, clients, 1000))

    def test_deadline_propagates_to_command_timeout(self):
        with patch.object(a.time, "monotonic", return_value=100), patch.object(a.subprocess, "run") as run:
            run.return_value.stdout = "{}"
            a.command_json(["fake-command"], 100.25)
            self.assertEqual(run.call_args.kwargs["timeout"], 0.25)
            run.reset_mock()
            self.assertIsNone(a.command_json(["fake-command"], 99))
            run.assert_not_called()

    def test_slow_probe_cannot_extend_watch_deadline(self):
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"], stdout=subprocess.PIPE)
        def slow_probe(clients, now, deadline):
            self.assertIsNotNone(deadline)
            time.sleep(max(0, deadline - time.monotonic()))
            return {}
        start = time.monotonic()
        with patch.object(a, "start_monitor", return_value=sleeper), patch.object(a, "windows", return_value=[]), patch.object(a, "probe", side_effect=slow_probe), patch("builtins.print"):
            self.assertEqual(a.watch(0.05, 60), 0)
        self.assertLess(time.monotonic() - start, 0.75)
        self.assertIsNotNone(sleeper.poll())

    def test_slack_fixed_tooltips_only(self):
        self.assertEqual(a.slack_tooltip("You have 2 notifications", 10, None).count, 2)
        self.assertEqual(a.slack_tooltip("You have 1 notification", 10, None).count, 1)
        self.assertEqual(a.slack_tooltip("No unread messages", 10, None).count, 0)
        self.assertIsNone(a.slack_tooltip("You have unread messages", 10, None).count)
        self.assertTrue(a.slack_tooltip("You have unread messages", 10, None).attention)
        secret = "unexpected private content <b>do not print</b>"
        sample = a.slack_tooltip(secret, 10, None)
        self.assertIsNone(sample.attention)
        self.assertNotIn(secret, json.dumps(a.render({"slack": sample}, 10)))

    def slack_item_probe(self, app_id, text, copies=1):
        queried = []
        def properties(service, path, interface, prop, deadline=None):
            queried.append(prop)
            if prop == "RegisteredStatusNotifierItems":
                return [f":1.{n}/StatusNotifierItem" for n in range(2, 2 + copies)]
            if prop == "Id":
                return app_id
            if prop == "ToolTip":
                return ["slack", [], "", text]
            self.fail("Unexpected property query")
        with patch.object(a, "bus_property", side_effect=properties), patch.object(a, "sender_pid", return_value=os.getpid()):
            result = a.probe_slack([{"class": "slack", "pid": os.getpid()}], 10)
        return result, queried

    def test_slack_native_ids_are_bounded_and_exact(self):
        for app_id in ("slack", "Slack", "slack-client", "Slack_status_icon_1", "Slack_status_icon_42"):
            with self.subTest(app_id=app_id):
                result, queried = self.slack_item_probe(app_id, "No unread messages")
                self.assertEqual(result.count, 0)
                self.assertIs(result.attention, False)
                self.assertIn("ToolTip", queried)
                self.assertEqual(result.owner, a.process_identity(os.getpid()))
        for app_id in (None, 1, "", "Other_status_icon_1", "Slack_status_icon_0",
                       "Slack_status_icon_01", "Slack_status_icon_-1", "Slack_status_icon_١",
                       "Slack_status_icon_1234567890", "Slack_status_icon_1_extra",
                       "prefixSlack_status_icon_1", "Slack_status_icon_1\n"):
            with self.subTest(app_id=app_id):
                result, queried = self.slack_item_probe(app_id, "No unread messages")
                self.assertIsNone(result.attention)
                self.assertNotIn("ToolTip", queried)

    def test_slack_native_id_preserves_badge_semantics(self):
        for text, count, attention in (("You have 3 notifications", 3, True),
                                       ("You have unread messages", None, True),
                                       ("No unread messages", 0, False),
                                       ("Unrecognized tooltip", None, None)):
            with self.subTest(text=text):
                result, _ = self.slack_item_probe("Slack_status_icon_1", text)
                self.assertEqual(result.count, count)
                self.assertIs(result.attention, attention)
        result, _ = self.slack_item_probe("Slack_status_icon_1", "No unread messages", copies=2)
        self.assertIsNone(result.attention)  # Ambiguous duplicate items stay unknown.

    def test_zapzap_dot_only_unmarked_not_zero(self):
        with patch.object(a, "probe_slack", return_value=a.Sample()), patch.object(a, "probe_zapzap", return_value=None):
            for title, expected in (("WhatsApp (*)", True), ("WhatsApp", None), ("Login", None)):
                c = [{"class": "com.rtosta.zapzap", "title": title, "pid": os.getpid()}]
                value = a.probe(c, 10)["whatsapp"]
                self.assertIs(value.attention, expected)
                self.assertIsNone(value.count)

    def test_no_desktop_or_bus_is_unknown(self):
        with patch.object(a, "command_json", return_value=None):
            self.assertEqual(a.windows(), [])
            self.assertEqual(a.render(a.probe([], 10), 10)["text"], "💬 ?")

    def test_probe_never_reads_unrelated_tooltips(self):
        def properties(service, path, interface, prop, deadline=None):
            self.assertEqual(prop, "RegisteredStatusNotifierItems")
            return [":1.2/StatusNotifierItem"]
        with patch.object(a, "bus_property", side_effect=properties), patch.object(a, "sender_pid", return_value=None):
            result = a.probe_slack([{"class": "slack", "pid": os.getpid()}], 10)
            self.assertIsNone(result.attention)

    def test_snapshot_omits_raw_titles(self):
        secret = "sensitive conversation title"
        clients = [{"class": "com.rtosta.zapzap", "title": secret, "pid": os.getpid()}]
        with patch.object(a, "probe_slack", return_value=a.Sample()), patch.object(a, "probe_zapzap", return_value=None):
            self.assertNotIn(secret, json.dumps(a.render(a.probe(clients, 10), 10)))

    def test_live_waybar_mode_has_one_icon_and_a_shared_deadline(self):
        values = {app: a.Sample(n, n > 0, "synthetic", 100) for app, n in zip(a.APPS, (2, 0, 1))}
        with patch.object(a.time, "monotonic", return_value=100), patch.object(a, "open_native_bus") as connection, patch.object(a, "windows", return_value=[]) as windows, patch.object(a, "probe", return_value=values) as probe, patch.object(sys, "argv", ["attention", "--waybar"]), patch("builtins.print") as output:
            self.assertEqual(a.main(), 0)
            result = json.loads(output.call_args.args[0])
            self.assertEqual(result["text"], "3")  # Waybar supplies the single icon.
            self.assertIn("WhatsApp: 2", result["tooltip"])
            self.assertTrue(result["complete"])
            windows.assert_called_once_with(102)
            self.assertEqual(probe.call_args.args[2], 102)
            connection.return_value.close.assert_called_once()
            self.assertIsNone(a._NATIVE_BUS)

    def test_waybar_bus_failure_is_unknown_without_private_error_text(self):
        with patch.object(a, "open_native_bus", side_effect=RuntimeError("PRIVATE-ERROR")):
            result = a.waybar_snapshot(60)
        self.assertEqual(result["text"], "?")
        self.assertFalse(result["complete"])
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertIsNone(a._NATIVE_BUS)

    def test_demo_is_desktop_independent(self):
        with patch.object(a, "windows", side_effect=AssertionError("desktop access")), patch.object(sys, "argv", ["attention", "--demo"]), patch("builtins.print") as output:
            self.assertEqual(a.main(), 0)
            self.assertEqual(json.loads(output.call_args.args[0])["text"], "💬 6")


@unittest.skipUnless(os.environ.get("CHAT_ATTENTION_PRIVATE_BUS") == "1", "private D-Bus integration only")
class TransportTests(unittest.TestCase):
    def test_real_bus_count_signal_and_sender_credentials(self):
        # This class runs only inside dbus-run-session in the Nix sandbox. Fake
        # app ownership is confined to this test; no host compositor is queried.
        from dbus_next import Message, Variant
        from dbus_next.aio import MessageBus

        async def run():
            bus = await MessageBus().connect()
            monitor = a.start_monitor()
            selector = selectors.DefaultSelector()
            selector.register(monitor.stdout, selectors.EVENT_READ)
            try:
                signal = Message.new_signal("/com/canonical/unity/launcherentry/1", a.INTERFACE, "Update", "sa{sv}",
                    ["application://teams-for-linux.desktop", {"count": Variant("x", 3), "count-visible": Variant("b", True)}])
                message = None
                for _ in range(30):
                    await bus.send(signal)
                    ready = selector.select(0.05)
                    if ready:
                        message = json.loads(monitor.stdout.readline())
                        break
                    await asyncio.sleep(0.02)
                self.assertIsNotNone(message, "private subscription did not receive signal")
                self.assertEqual(a.teams_event(message), 3)
                self.assertEqual(a.sender_pid(message["sender"]), os.getpid())
                sample = a.accept_teams(message, [{"class": "teams-for-linux", "pid": os.getpid()}], time.monotonic())
                self.assertEqual(sample.count, 3)
                self.assertIsNone(a.accept_teams(message, [], time.monotonic()))
            finally:
                selector.close()
                monitor.terminate()
                monitor.wait(timeout=2)
                monitor.stdout.close()
                bus.disconnect()
                await bus.wait_for_disconnect()
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
