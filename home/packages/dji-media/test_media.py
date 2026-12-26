import asyncio
import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

import media
from media import Catalogue, execute, validate


class MediaTests(unittest.TestCase):
    def setUp(self):
        media.CANCEL.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cat = Catalogue(self.root / 'state', self.root / 'library')
        self.space = patch('media.shutil.disk_usage', return_value=types.SimpleNamespace(free=10**12))
        self.space.start()

    def tearDown(self):
        self.cat.close()
        self.space.stop()
        self.tmp.cleanup()
        media.CANCEL.clear()

    def copy(self, name='clip.mp4', content=b'original bytes'):
        return self.cat.import_stream(name, len(content), io.BytesIO(content))

    def test_import_tag_search_persists_and_keeps_original(self):
        source = self.root / 'DJI_20261226010000_0001_D.MP4'
        source.write_bytes(b'original bytes')
        result = execute(self.cat, {'action': 'import_local', 'path': str(source)})
        item = result['asset']
        self.assertEqual(item['id'], hashlib.sha256(source.read_bytes()).hexdigest())
        self.assertEqual(Path(item['path']).read_bytes(), source.read_bytes())
        self.assertEqual(source.read_bytes(), b'original bytes')
        self.cat.tag(item['id'], ['trip', 'walking'], 'By the river')
        second = Catalogue(self.cat.state, self.cat.library)
        try:
            self.assertEqual(second.search('river walking')['total'], 1)
            self.assertEqual(second.search('no-match')['total'], 0)
        finally:
            second.close()
        self.assertEqual(self.cat.state.stat().st_mode & 0o777, 0o700)
        self.assertEqual(Path(item['path']).stat().st_mode & 0o777, 0o600)

    def test_duplicate_bytes_one_asset_preserves_tags(self):
        first = self.copy()
        self.cat.tag(first['asset']['id'], ['keep'])
        second = self.copy('another.mp4')
        self.assertTrue(second['duplicate'])
        self.assertEqual(second['asset']['tags'], ['keep'])
        self.assertEqual(self.cat.search()['total'], 1)

    def test_same_name_different_bytes_never_overwrites(self):
        first = self.copy(content=b'one')
        second = self.copy(content=b'two')
        self.assertNotEqual(first['asset']['path'], second['asset']['path'])
        self.assertEqual(Path(first['asset']['path']).read_bytes(), b'one')

    def test_incomplete_overlong_budget_and_low_space(self):
        for size, content in [(10, b'short'), (2, b'too long')]:
            with self.assertRaises(ValueError):
                self.cat.import_stream('x.mp4', size, io.BytesIO(content))
        with self.assertRaises(ValueError):
            self.cat.import_stream('x.mp4', 100, io.BytesIO(b'x'), max_bytes=10)
        with patch('media.shutil.disk_usage', return_value=types.SimpleNamespace(free=media.RESERVE)):
            with self.assertRaisesRegex(RuntimeError, 'insufficient'):
                self.copy()
        self.assertEqual(self.cat.search()['total'], 0)
        self.assertEqual(list((self.cat.library / '.incoming').glob('*')), [])

    def test_corrupt_existing_duplicate_not_overwritten(self):
        first = self.copy()
        Path(first['asset']['path']).write_bytes(b'damaged')
        with self.assertRaisesRegex(RuntimeError, 'damaged'):
            self.copy()
        self.assertEqual(Path(first['asset']['path']).read_bytes(), b'damaged')

    def test_symlinks_and_devices_rejected(self):
        target = self.root / 'real.mp4'
        target.write_bytes(b'hello')
        symlink = self.root / 'symlink.mp4'
        symlink.symlink_to(target)
        with self.assertRaises(OSError):
            self.cat.import_local(symlink, 100)
        self.cat.library.symlink_to(self.root / 'unrelated', target_is_directory=True)
        with self.assertRaises((ValueError, FileExistsError)):
            self.copy()

    def test_cancellation_removes_only_own_partial(self):
        media.CANCEL.set()
        with self.assertRaisesRegex(RuntimeError, 'cancelled'):
            self.copy()
        self.assertEqual(list((self.cat.library / '.incoming').glob('*')), [])
        self.assertEqual(self.cat.search()['total'], 0)

    def test_lock_excludes_other_agents(self):
        second = Catalogue(self.cat.state, self.cat.library)
        try:
            with self.cat.lock(), self.assertRaisesRegex(RuntimeError, 'another DJI'):
                with second.lock():
                    self.fail('must not acquire lock')
        finally:
            second.close()

    def test_unicode_tag_only_search(self):
        item = self.copy('ascii.mp4')['asset']
        self.cat.tag(item['id'], ['旅行'])
        self.assertEqual(self.cat.search('旅行')['total'], 1)
        self.assertEqual(self.cat.search('different')['total'], 0)

    def test_unstable_source_never_published(self):
        source = self.root / 'changing.mp4'
        source.write_bytes(b'aaaa')
        digest = media.digest_file
        def mutate_and_digest(path):
            source.write_bytes(b'bbbb')
            return digest(path)
        with patch('media.digest_file', side_effect=mutate_and_digest):
            with self.assertRaisesRegex(RuntimeError, 'source changed'):
                self.cat.import_local(source, 100)
        self.assertEqual(self.cat.search()['total'], 0)
        self.assertEqual(list(self.cat.library.glob('*/*.mp4')), [])

    def test_bounded_unicode_summaries_and_tag_limit(self):
        for i in range(30):
            item = self.copy(content=str(i).encode())['asset']
            tags = [str(n) + '界' * 75 for n in range(100)]
            self.cat.tag(item['id'], tags, '界' * 4000)
        page = self.cat.search(limit=25)
        self.assertLess(len(json.dumps(page).encode()), 52000)
        self.assertIsNotNone(page['next_offset'])
        self.assertTrue(all(i['summary'] for i in page['items']))
        item = self.cat.asset(page['items'][0]['id'])
        self.assertEqual(len(item['tags']), 100)
        self.assertEqual(len(item['note']), 4000)
        self.assertLess(len(json.dumps(item).encode()), 262144)
        with self.assertRaisesRegex(ValueError, '100 tags'):
            self.cat.tag(item['id'], ['one-more'])
        self.assertEqual(self.cat.search('界')['total'], 30)

    def test_required_arguments_fail_before_camera_access(self):
        with patch('camera.camera_operation') as operation:
            for request in ({'action': 'camera_import'}, {'action': 'import_local'}, {'action': 'tag'}, {'action': 'get'}):
                with self.assertRaises(ValueError):
                    execute(self.cat, request)
            operation.assert_not_called()

    def test_validation(self):
        for req in [{'action': 'delete'}, {'action': 'status', 'limit': True},
                    {'action': 'camera_list', 'allow_wifi_switch': 'true'},
                    {'action': 'tag', 'tags': 'not-list'}, {'action': 'status', 'unexpected': 1},
                    {'action': 'camera_import', 'source_id': '../invalid'}]:
            with self.assertRaises(ValueError):
                validate(req)

    def test_sources_revalidated_and_stable(self):
        f = {'path': '/DCIM/clip.MP4', 'storage': 1, 'size': 10, 'date': '2026-12-26'}
        old = self.cat.remember_sources('camera', [f])[0]['source_id']
        self.assertEqual(self.cat.remember_sources('camera', [f])[0]['source_id'], old)
        self.assertNotEqual(self.cat.remember_sources('camera', [dict(f, size=11)])[0]['source_id'], old)


class CameraTests(unittest.TestCase):
    setUp = MediaTests.setUp
    tearDown = MediaTests.tearDown
    # Protocol/transport fakes: no Bluetooth discovery, Wi-Fi change, socket or real footage access.
    def camera_fakes(self, switch=False, failure=None):
        self.network = 'home' if switch else 'camera'
        self.closed = self.restored = False
        self.sent = []
        self.payload = b'camera original bytes'
        self.files = [{'name': 'DJI_test.MP4', 'path': '/DCIM/DJI_test.MP4', 'size': len(self.payload),
                       'storage': 1, 'stamp': '2026-12-26', 'type': 'video'}]
        owner = self
        class BLE:
            ssid = 'camera'
            password = 'NEVER-PRINT-THIS'
            async def connect(self, *args, **kwargs):
                if failure in ('ble', 'ble-value'):
                    raise (ValueError if failure == 'ble-value' else OSError)('NEVER-PRINT-THIS')
            async def close(self):
                owner.closed = True
        class Registry:
            def last_used(self):
                return {'address': 'PRIVATE-ADDRESS', 'ssid': 'camera', 'model_id': 25}
        class App:
            def __init__(self):
                self.state = types.SimpleNamespace(connected=False)
            def use_camera(self, *args):
                pass
            def on_message(self, *args):
                pass
            def request(self, *args, **kwargs):
                owner.sent.append(args[:2])
                return {'ok': not (failure == 'release' and len(args) > 2 and args[2] == b'leave')}
            def list_media(self):
                self.request(0x02, 0x0C, b'enter')
                self.request(0x00, 0x26)
                return {'ok': True}
            def media_snapshot(self):
                return {'files': owner.files, 'stores': {'internal': 'ok'}, 'partial': True}
        class Datalink:
            def __init__(self, **kwargs):
                owner.assertFalse(kwargs['start_live_view'])
                owner.assertNotIn('on_video', kwargs)
                self.ready, self.stopped = threading.Event(), threading.Event()
            def run(self):
                self.ready.set()
                self.stopped.wait(10)
            def stop(self):
                self.stopped.set()
        def restore(*args):
            owner.restored = True
            owner.network = 'home'
        def join(*args, **kwargs):
            owner.network = 'camera'
            return types.SimpleNamespace(returncode=0)
        def response(*args, **kwargs):
            result = io.BytesIO(owner.payload)
            result.status = 200
            result.headers = {'Content-Length': str(len(owner.payload))}
            return result
        camlink = types.ModuleType('camlink')
        camlink.ble = types.SimpleNamespace(BleLink=BLE)
        camlink.camera = types.SimpleNamespace(ENTER_MEDIA=b'enter', LEAVE_MEDIA=b'leave')
        camlink.datalink = types.SimpleNamespace(Datalink=Datalink, DATALINK_PORT=9004, DUMP_DIR=None, poke=lambda *a: None)
        camlink.media = types.SimpleNamespace(http_url=lambda *a: 'http://camera/v2')
        camlink.wifi = types.SimpleNamespace(current_network=lambda: owner.network,
            on_camera_network=lambda *a: owner.network == 'camera', restore=restore)
        return contextlib.ExitStack(), {
            'camlink': camlink, 'camlink.models': types.SimpleNamespace(NANO=25),
            'camlink.protocol': types.SimpleNamespace(CAMERA_HOST='camera'),
            'camlink.registry': types.SimpleNamespace(CameraRegistry=Registry, DEFAULT_TRANSPORT={}),
            'client': types.ModuleType('client'), 'client.app': types.SimpleNamespace(App=App),
        }, join, response

    def run_camera(self, request, switch=False, failure=None):
        import camera
        stack, modules, join, response = self.camera_fakes(switch, failure)
        with stack:
            stack.enter_context(patch.dict('sys.modules', modules))
            stack.enter_context(patch('camera.subprocess.run', side_effect=join))
            stack.enter_context(patch('camera.urllib.request.build_opener',
                                      return_value=types.SimpleNamespace(open=response)))
            return asyncio.run(camera.camera_operation(self.cat, request))

    def test_camera_list_and_import_without_video(self):
        listing = self.run_camera({'action': 'camera_list'})
        self.assertTrue(listing['partial'])
        self.assertNotIn('path', listing['items'][0])
        source = listing['items'][0]['source_id']
        imported = self.run_camera({'action': 'camera_import', 'source_id': source})
        self.assertEqual(Path(imported['asset']['path']).read_bytes(), self.payload)
        self.assertTrue(self.closed)
        self.assertTrue(set(self.sent) <= {(0x02, 0x0C), (0x00, 0x26)})

    def test_camera_rejects_stale_source(self):
        with self.assertRaisesRegex(ValueError, 'no longer matches'):
            self.run_camera({'action': 'camera_import', 'source_id': '0' * 64})
        self.assertTrue(self.closed)

    def test_no_implicit_wifi_switch(self):
        with self.assertRaisesRegex(ValueError, 'obtain approval'):
            self.run_camera({'action': 'camera_list'}, switch=True)
        self.assertFalse(self.restored)

    def test_failed_media_release_is_reported_and_wifi_still_restored(self):
        with self.assertRaisesRegex(ValueError, 'cleanup needs attention'):
            self.run_camera({'action': 'camera_list', 'allow_wifi_switch': True}, switch=True, failure='release')
        self.assertTrue(self.closed)
        self.assertTrue(self.restored)

    def test_value_errors_from_upstream_are_private(self):
        with self.assertRaises(ValueError) as caught:
            self.run_camera({'action': 'camera_list', 'allow_wifi_switch': True}, switch=True, failure='ble-value')
        self.assertNotIn('NEVER-PRINT', str(caught.exception))

    def test_approved_wifi_restored_and_private_errors_redacted(self):
        self.run_camera({'action': 'camera_list', 'allow_wifi_switch': True}, switch=True)
        self.assertTrue(self.closed)
        self.assertTrue(self.restored)
        with self.assertRaises(ValueError) as caught:
            self.run_camera({'action': 'camera_list', 'allow_wifi_switch': True}, switch=True, failure='ble')
        self.assertNotIn('NEVER-PRINT', str(caught.exception))
        self.assertTrue(self.closed)


if __name__ == '__main__':
    unittest.main()
