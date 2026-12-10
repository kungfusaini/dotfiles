"""One synchronous, non-activating session-bus connection per bar refresh."""
import time


class ReadOnlyBus:
    def __init__(self):
        import dbus
        from dbus.lowlevel import MethodCallMessage
        self.message_class = MethodCallMessage
        self.dbus = dbus
        self.bus = dbus.bus.BusConnection(dbus.bus.BUS_SESSION)

    def close(self):
        self.bus.close()

    def plain(self, value):
        if isinstance(value, self.dbus.Boolean):
            return bool(value)
        if isinstance(value, str):
            return str(value)
        if isinstance(value, int):
            return int(value)
        if isinstance(value, float):
            return float(value)
        if isinstance(value, dict):
            return {self.plain(k): self.plain(v) for k, v in value.items()}
        if isinstance(value, (tuple, list, bytes)):
            return [self.plain(v) for v in value]
        raise ValueError("unsupported badge metadata type")

    def call(self, service, path, interface, member, signature='', args=(), deadline=None):
        timeout = 1 if deadline is None else min(1, deadline - time.monotonic())
        if timeout <= 0:
            return None
        try:
            message = self.message_class(service, path, interface, member)
            message.set_auto_start(False)
            message.append(*args, signature=signature)
            reply = self.bus.send_message_with_reply_and_block(message, timeout)
            return [self.plain(v) for v in reply.get_args_list()]
        except Exception:
            return None  # Never log arbitrary upstream error/content.
