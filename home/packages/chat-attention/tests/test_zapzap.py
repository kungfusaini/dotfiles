"""Synthetic native-count/lifecycle tests; never launch or import ZapZap itself."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import runpy
import sys
import subprocess
import time
import xml.etree.ElementTree as ET
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_attention import a

HOOK = Path(os.environ.get("CHAT_ATTENTION_ZAPZAP_HOOK", Path(__file__).resolve().parents[3] / "config/hypr/zapzap-whatsapp-title"))
spec = importlib.util.spec_from_file_location("zapzap_attention", HOOK / "zapzap_attention.py")
z = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = z
spec.loader.exec_module(z)


class Signal:
    def __init__(self):
        self.callbacks = []

    def connect(self, callback):
        self.callbacks.append(callback)

    def emit(self, *args):
        for callback in self.callbacks:
            callback(*args)


class Page:
    def __init__(self):
        self.update_button_signal = Signal()
        self.loadStarted = Signal()
        self.loadFinished = Signal()
        self.renderProcessTerminated = Signal()

    def page(self):
        return self


class Controller:
    def __init__(self):
        self._accounts = {}
        self._shutting_down = False

    def _active_runtimes(self):
        return (r for r in self._accounts.values() if r.active and r.page is not None)

    def _create_webview(self, runtime):
        if runtime.page is None:
            runtime.page = Page()
            runtime.page.update_button_signal.connect(lambda _pos, n: setattr(runtime.button, "number_notifications", n))
        return runtime.page


def account(controller, ident=1, enabled=True, active=True):
    # Private account identifiers deliberately never enter the exported schema.
    runtime = SimpleNamespace(user=SimpleNamespace(id=ident, enable=enabled), active=active,
                              page=None, button=SimpleNamespace(number_notifications=0))
    controller._accounts[ident] = runtime
    page = controller._create_webview(runtime)
    z.attach(controller, runtime, page)
    return runtime, page


class PublisherTests(unittest.TestCase):
    def test_startup_unknown_not_default_zero(self):
        controller = Controller()
        account(controller)
        self.assertEqual(z.snapshot(controller), z.unknown())
        self.assertEqual(z.snapshot(Controller()), z.unknown())

    def test_native_positive_and_clear_preserve_age_on_snapshot(self):
        controller = Controller()
        _runtime, page = account(controller)
        with patch.object(z.time, "monotonic", return_value=10):
            page.update_button_signal.emit(0, 4)
        with patch.object(z.time, "monotonic", return_value=20):
            first = z.snapshot(controller)
            self.assertEqual(first, {"version": 1, "count": 4, "observed_at": 10})
            self.assertEqual(z.snapshot(controller), first)
            page.update_button_signal.emit(0, 0)
            self.assertEqual(z.snapshot(controller), {"version": 1, "count": 0, "observed_at": 20})

    def test_all_enabled_accounts_required_and_oldest_age(self):
        controller = Controller()
        _r1, p1 = account(controller, 1)
        _r2, p2 = account(controller, 2)
        _r3, _p3 = account(controller, 3, enabled=False)
        with patch.object(z.time, "monotonic", return_value=10):
            p1.update_button_signal.emit(0, 2)
        self.assertEqual(z.snapshot(controller), z.unknown())
        with patch.object(z.time, "monotonic", return_value=20):
            p2.update_button_signal.emit(1, 3)
            self.assertEqual(z.snapshot(controller), {"version": 1, "count": 5, "observed_at": 10})
        _r1.active = False
        self.assertEqual(z.snapshot(controller), z.unknown())

    def test_reload_failure_and_renderer_crash_invalidate(self):
        for signal, args in (("loadStarted", ()), ("loadFinished", (False,)), ("renderProcessTerminated", (1, 9))):
            with self.subTest(signal=signal):
                controller = Controller()
                _runtime, page = account(controller)
                page.update_button_signal.emit(0, 2)
                self.assertEqual(z.snapshot(controller)["count"], 2)
                getattr(page, signal).emit(*args)
                page.loadFinished.emit(True)
                self.assertEqual(z.snapshot(controller), z.unknown())
                page.update_button_signal.emit(0, 0)
                self.assertEqual(z.snapshot(controller)["count"], 0)

    def test_disposed_page_late_signal_cannot_supply_new_page(self):
        controller = Controller()
        runtime, old = account(controller)
        old.update_button_signal.emit(0, 3)
        runtime.page = None
        new = controller._create_webview(runtime)
        z.attach(controller, runtime, new)
        old.update_button_signal.emit(0, 8)
        self.assertEqual(z.snapshot(controller), z.unknown())
        new.update_button_signal.emit(0, 1)
        self.assertEqual(z.snapshot(controller)["count"], 1)

    def test_bad_values_and_shutdown_unknown(self):
        for count in (-1, True, "3", 10000):
            controller = Controller()
            _runtime, page = account(controller)
            page.update_button_signal.emit(0, count)
            self.assertEqual(z.snapshot(controller), z.unknown())
        controller = Controller()
        runtime, page = account(controller)
        page.update_button_signal.emit(0, 2)
        runtime.button.number_notifications = 3
        self.assertEqual(z.snapshot(controller), z.unknown())
        page.update_button_signal.emit(0, 2)
        controller._shutting_down = True
        self.assertEqual(z.snapshot(controller), z.unknown())

    def test_hook_preserves_existing_title_and_tray_behavior(self):
        class NativeController(Controller):
            pass
        titles, tray = [], []
        window = SimpleNamespace(setWindowTitle=titles.append)
        module = SimpleNamespace(BrowserController=NativeController,
            SysTrayManager=SimpleNamespace(set_number_notifications=tray.append),
            QApplication=SimpleNamespace(instance=lambda: SimpleNamespace(getWindow=lambda: window)))
        original_meta = list(sys.meta_path)
        try:
            hook = runpy.run_path(str(HOOK / "sitecustomize.py"))
        finally:
            sys.meta_path[:] = original_meta
        with patch.object(z, "ensure_publisher"):
            hook["_patch_browser_controller"](module)
            controller = NativeController()
            runtime, page = account(controller)
            created = NativeController._create_webview
            hook["_patch_browser_controller"](module)
            self.assertIs(created, NativeController._create_webview)
            for count in (3, 0):
                page.update_button_signal.emit(0, count)
                controller._update_total_notifications()
                self.assertEqual(z.snapshot(controller)["count"], count)
            self.assertEqual(tray, [3, 0])
            self.assertEqual(titles, ["WhatsApp (*)", "WhatsApp"])
            self.assertIs(controller._create_webview(runtime), page)
            self.assertEqual(len(page.update_button_signal.callbacks), 2)

    def test_no_account_names_or_page_data_in_snapshot(self):
        controller = Controller()
        runtime, page = account(controller, "PRIVATE-ACCOUNT")
        runtime.user.name = "PRIVATE-NAME"
        page.body = "PRIVATE-MESSAGE"
        page.update_button_signal.emit(0, 2)
        text = json.dumps(z.snapshot(controller))
        self.assertNotIn("PRIVATE", text)
        self.assertEqual(set(json.loads(text)), {"version", "count", "observed_at"})


class ReaderTests(unittest.TestCase):
    def test_known_clear_stale_and_invalid_snapshots(self):
        for count in (3, 0):
            value = {"version": 1, "count": count, "observed_at": 10}
            sample = a.zapzap_snapshot(value, 20, (123, "start"))
            self.assertEqual(sample.count, count)
            self.assertEqual(a.render({"whatsapp": sample}, 100)["apps"]["whatsapp"]["state"], "stale")
        for value in (None, {}, {"version": True, "count": 0, "observed_at": 10},
                      {"version": 1, "count": None, "observed_at": None},
                      {"version": 1, "count": 2, "observed_at": 21},
                      {"version": 1, "count": 2, "observed_at": float("nan")},
                      {"version": 1, "count": True, "observed_at": 10}):
            self.assertIsNone(a.zapzap_snapshot(value, 20, None).attention)

    def test_native_unknown_does_not_fall_back_to_an_old_dot(self):
        clients = [{"class": "com.rtosta.zapzap", "pid": os.getpid(), "title": "WhatsApp (*)"}]
        with patch.object(a, "probe_slack", return_value=a.Sample()), patch.object(a, "probe_zapzap", return_value=a.Sample(source="native unknown")):
            self.assertIsNone(a.probe(clients, 10)["whatsapp"].attention)

    def test_reader_refreshes_observation_but_retains_native_update_age(self):
        clients = [{"class": "com.rtosta.zapzap", "pid": os.getpid()}]
        responses = [{"data": [":1.9"]}, {"data": [json.dumps({"version": 1, "count": 2, "observed_at": 10})]}]
        with patch.object(a, "command_json", side_effect=responses) as call, patch.object(a, "sender_pid", return_value=os.getpid()), patch.object(a.time, "monotonic", return_value=100):
            sample = a.probe_zapzap(clients, 105)
            self.assertEqual(sample.at, 100)
            self.assertEqual(sample.native_update_at, 10)
            self.assertIn(":1.9", call.call_args.args[0])
            self.assertNotIn(a.ZAPZAP_SERVICE, call.call_args.args[0])
            self.assertEqual(call.call_args.args[1], 105)
            self.assertEqual(a.render({"whatsapp": sample}, 100)["apps"]["whatsapp"]["state"], "attention")
            self.assertEqual(a.render({"whatsapp": sample}, 161)["apps"]["whatsapp"]["state"], "stale")

    def test_quiet_live_count_remains_known_and_failed_read_becomes_unknown(self):
        clients = [{"class": "com.rtosta.zapzap", "pid": os.getpid()}]
        values = [{"data": [":1.9"]}, {"data": [json.dumps({"version": 1, "count": 0, "observed_at": 10})]}]
        with patch.object(a, "command_json", side_effect=values), patch.object(a, "sender_pid", return_value=os.getpid()), patch.object(a.time, "monotonic", return_value=10000):
            sample = a.probe_zapzap(clients)
            self.assertIs(sample.attention, False)
            self.assertEqual(sample.at, 10000)
            self.assertEqual(sample.native_update_at, 10)
        with patch.object(a, "command_json", side_effect=[{"data": [":1.9"]}, None]), patch.object(a, "sender_pid", return_value=os.getpid()):
            self.assertIsNone(a.probe_zapzap(clients).attention)
        self.assertIsNone(a.probe_zapzap([]))

    def test_owner_mismatch_no_app_method_call(self):
        clients = [{"class": "com.rtosta.zapzap", "pid": os.getpid()}]
        with patch.object(a, "command_json", return_value={"data": [":1.9"]}) as call, patch.object(a, "sender_pid", return_value=None):
            self.assertIsNone(a.probe_zapzap(clients).attention)
            self.assertEqual(call.call_count, 1)


@unittest.skipUnless(os.environ.get("CHAT_ATTENTION_PRIVATE_BUS") == "1", "private Qt D-Bus integration only")
class QtBusTests(unittest.TestCase):
    def test_real_qt_publisher_and_prototype_reader(self):
        from PyQt6.QtCore import QCoreApplication
        from PyQt6.QtDBus import QDBusConnection
        app = QCoreApplication.instance() or QCoreApplication([])  # No GUI/profile/device access.
        controller = Controller()
        _runtime, page = account(controller)
        bus = QDBusConnection.sessionBus()
        z.ensure_publisher(controller)
        self.assertIsNotNone(getattr(controller, "_chat_attention_publisher", None))
        clients = [{"class": "com.rtosta.zapzap", "pid": os.getpid()}]

        def worker(function):
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(function)
                until = time.monotonic() + 3
                while not future.done() and time.monotonic() < until:
                    app.processEvents()
                    time.sleep(0.001)
                return future.result(timeout=0.1)

        def read():
            return worker(lambda: a.probe_zapzap(clients, time.monotonic() + 2))

        try:
            xml = worker(lambda: subprocess.check_output(["busctl", "--user", "--auto-start=no", "--xml-interface", "introspect", z.SERVICE, z.PATH], timeout=2, text=True))
            interface = ET.fromstring(xml).find(f"interface[@name='{z.INTERFACE}']")
            self.assertIsNotNone(interface)
            self.assertEqual([m.attrib["name"] for m in interface.findall("method")], ["Snapshot"])
            self.assertEqual(interface.findall("property"), [])
            self.assertIsNone(read().attention)
            for count in (4, 0):
                page.update_button_signal.emit(0, count)
                sample = read()
                self.assertEqual(sample.count, count)
                self.assertEqual(sample.owner, a.process_identity(os.getpid()))
                self.assertEqual(a.render({"whatsapp": sample}, sample.at + 61)["apps"]["whatsapp"]["state"], "stale")
            rival = Controller()
            z.ensure_publisher(rival)
            self.assertIsNone(getattr(rival, "_chat_attention_publisher", None))
            self.assertEqual(read().count, 0)  # Existing publisher not replaced/unregistered.
            page.loadStarted.emit()
            self.assertIsNone(read().attention)
        finally:
            bus.unregisterObject(z.PATH)
            bus.unregisterService(z.SERVICE)
            controller._chat_attention_publisher = None


if __name__ == "__main__":
    unittest.main()
