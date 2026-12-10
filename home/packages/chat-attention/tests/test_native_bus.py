import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location('native_bus_fixture', Path(__file__).resolve().parents[1] / 'native_bus.py')
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)


class NativeBusTests(unittest.TestCase):
    def client(self):
        client = native.ReadOnlyBus.__new__(native.ReadOnlyBus)
        client.dbus = SimpleNamespace(Boolean=bool)
        client.message_class = Mock()
        client.bus = Mock()
        client.bus.send_message_with_reply_and_block.side_effect = lambda message, timeout_s: SimpleNamespace(
            get_args_list=lambda: [[True, 2, 'badge']])
        return client

    def test_connection_requests_never_auto_activate_and_share_deadline(self):
        client = self.client()
        with patch.object(native.time, 'monotonic', return_value=100):
            value = client.call(':1.2', '/Item', 'org.test.Interface', 'Get', 's', ('badge',), 100.25)
        client.message_class.return_value.set_auto_start.assert_called_once_with(False)
        self.assertEqual(client.bus.send_message_with_reply_and_block.call_args.args[1], .25)
        self.assertEqual(value, [[True, 2, 'badge']])
        client.close()
        client.bus.close.assert_called_once()

    def test_expired_request_never_sent(self):
        client = self.client()
        with patch.object(native.time, 'monotonic', return_value=100):
            self.assertIsNone(client.call(':1.2', '/Item', 'org.test.Interface', 'Get', deadline=99))
        client.message_class.assert_not_called()

    def test_upstream_failure_is_unavailable(self):
        client = self.client()
        client.bus.send_message_with_reply_and_block.side_effect = RuntimeError('private error')
        self.assertIsNone(client.call(':1.2', '/Item', 'org.test.Interface', 'Get'))


@unittest.skipUnless(os.environ.get('CHAT_ATTENTION_PRIVATE_BUS') == '1', 'private native binding test only')
class NativeBindingTests(unittest.TestCase):
    def test_actual_binding_and_typed_daemon_reply(self):
        client = native.ReadOnlyBus()
        try:
            values = client.call('org.freedesktop.DBus', '/org/freedesktop/DBus',
                                 'org.freedesktop.DBus', 'GetConnectionUnixProcessID', 's',
                                 (client.bus.get_unique_name(),))
            self.assertEqual(values, [os.getpid()])
            self.assertIs(type(values[0]), int)
            self.assertIsNone(client.call(':1.999999', '/Missing', 'org.test.Missing', 'Get'))
        finally:
            client.close()


if __name__ == '__main__':
    unittest.main()
