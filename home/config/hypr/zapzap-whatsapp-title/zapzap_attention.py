"""Optional count-only D-Bus snapshot for the existing ZapZap title hook.

No page contents, account identities, notifications or persistent state exported.
Qt imports and bus registration are lazy so failure cannot prevent app startup.
"""
import json
import math
import time
import weakref

SERVICE = "dev.sumeet.ChatAttention.ZapZap"
PATH = "/dev/sumeet/ChatAttention/ZapZap"
INTERFACE = "dev.sumeet.ChatAttention1"
ATTRIBUTE = "_chat_attention_observation"


def unknown():
    return {"version": 1, "count": None, "observed_at": None}


def snapshot(controller):
    """All enabled accounts must have an explicit native badge observation."""
    if controller is None or getattr(controller, "_shutting_down", False):
        return unknown()
    enabled = [r for r in controller._accounts.values() if r.user.enable]
    active = {id(r) for r in controller._active_runtimes()}
    if not enabled:
        return unknown()
    now = time.monotonic()
    total, oldest = 0, now
    for runtime in enabled:
        page = runtime.page
        observation = getattr(page, ATTRIBUTE, None)
        if id(runtime) not in active or page is None or getattr(page, "_shutting_down", False):
            return unknown()
        if not isinstance(observation, tuple) or len(observation) != 2:
            return unknown()
        count, at = observation
        if type(count) is not int or not 0 <= count <= 9999 or count != runtime.button.number_notifications:
            return unknown()
        if type(at) not in (int, float) or not math.isfinite(at) or not 0 <= at <= now:
            return unknown()
        total += count
        oldest = min(oldest, at)
    if total > 9999:
        return unknown()
    return {"version": 1, "count": total, "observed_at": oldest}


def attach(controller, runtime, page):
    """Observe existing numeric signals, without changing native handlers."""
    if getattr(page, "_chat_attention_attached", False):
        return
    setattr(page, ATTRIBUTE, None)
    ref = weakref.ref(controller)

    def invalidate(*_args):
        setattr(page, ATTRIBUTE, None)

    def count_changed(_position, count):
        current = ref()
        if (current is None or current._accounts.get(runtime.user.id) is not runtime
                or runtime.page is not page or not getattr(page, "_chat_attention_attached", False)
                or getattr(page, "_shutting_down", False)):
            return
        if type(count) is int and 0 <= count <= 9999:
            setattr(page, ATTRIBUTE, (count, time.monotonic()))
        else:
            invalidate()

    # Native count handler was connected first by _create_webview, so button
    # state is already updated when this listener runs. No titles/body scraping.
    page.update_button_signal.connect(count_changed)
    page.loadStarted.connect(invalidate)
    page.loadFinished.connect(lambda success: None if success else invalidate())
    page.page().renderProcessTerminated.connect(invalidate)
    page._chat_attention_attached = True


def ensure_publisher(controller):
    """Expose a read-only method. Never replace another service owner."""
    if getattr(controller, "_chat_attention_publisher", None) is not None:
        return
    bus, claimed = None, False
    try:
        from PyQt6.QtCore import QObject, pyqtSlot
        from PyQt6.QtDBus import QDBusConnection
        ref = weakref.ref(controller)

        class Publisher(QObject):
            @pyqtSlot(result=str)
            def Snapshot(self):
                try:
                    value = snapshot(ref())
                except Exception:
                    value = unknown()
                return json.dumps(value, allow_nan=False)

        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return
        existing = bus.interface().isServiceRegistered(SERVICE)
        if not existing.isValid() or existing.value() or not bus.registerService(SERVICE):
            return
        claimed = True
        publisher = Publisher()
        if not bus.registerObject(PATH, INTERFACE, publisher, QDBusConnection.RegisterOption.ExportAllSlots):
            bus.unregisterService(SERVICE)
            return
        controller._chat_attention_publisher = publisher
    except Exception:
        if claimed:
            bus.unregisterService(SERVICE)
        # Optional desktop integration must not break ZapZap's existing startup,
        # title, tray or account lifecycle. No private exception text is logged.
        return


def install(cls):
    if getattr(cls, "_chat_attention_hook_installed", False):
        return
    original = cls._create_webview

    def create_webview(self, runtime):
        page = original(self, runtime)
        if page is not None:
            try:
                attach(self, runtime, page)
            except Exception:
                # A future unsupported app version remains unavailable, never
                # an invented zero or an exception in the ordinary app path.
                setattr(page, ATTRIBUTE, None)
        ensure_publisher(self)
        return page

    cls._create_webview = create_webview
    cls._chat_attention_hook_installed = True
