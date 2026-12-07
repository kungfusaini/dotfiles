import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

import kontakt
from ni_wine import wine, desktop


class EntryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.prefix = self.root / 'wine'
        self.paths = patch.object(kontakt, 'paths', return_value=(self.root, self.prefix))
        self.paths.start()
        self.addCleanup(self.paths.stop)
        self.home = self.root / 'host-home'
        self.home.mkdir()
        home = patch.object(Path, 'home', return_value=self.home)
        home.start()
        self.addCleanup(home.stop)

    def test_setup_preserves_incomplete_prefix(self):
        self.prefix.mkdir()
        evidence = self.prefix / 'evidence'
        evidence.write_text('keep')
        with patch.object(kontakt, 'isolated_setup') as run:
            with self.assertRaisesRegex(RuntimeError, 'preserve'):
                kontakt.main(['kontakt-setup'])
            run.assert_not_called()
        self.assertEqual(evidence.read_text(), 'keep')

    def test_setup_delegates_to_isolation(self):
        with patch.object(kontakt, 'isolated_setup', return_value=0) as run:
            self.assertEqual(kontakt.main(['kontakt-setup']), 0)
            run.assert_called_once_with(self.root, self.prefix, probe=False)
        self.assertEqual((self.root / 'setup-complete').read_text(), 'ni-wine-2.7.0\n')

    def test_failed_setup_has_no_completion_marker(self):
        with patch.object(kontakt, 'isolated_setup', return_value=1):
            self.assertEqual(kontakt.main(['kontakt-setup']), 1)
        self.assertFalse((self.root / 'setup-complete').exists())

    def test_probe_does_not_reset_prefix(self):
        self.prefix.mkdir()
        with patch.object(kontakt, 'isolated_setup', return_value=0) as run:
            kontakt.main(['kontakt-setup', '--probe'])
            run.assert_called_once_with(self.root, self.prefix, probe=True)

    def test_reinstall_and_prefix_override_not_exposed(self):
        for mode in ('kontakt-setup', 'native-access', 'kontakt-bridge'):
            with self.subTest(mode=mode), self.assertRaises(RuntimeError):
                kontakt.main([mode, '--reinstall'])
            with self.subTest(mode=mode), self.assertRaises(RuntimeError):
                kontakt.main([mode, '--prefix', '/somewhere'])

    def test_native_access_cannot_trigger_desktop_setup(self):
        with patch('os.execv') as execute:
            with self.assertRaisesRegex(RuntimeError, 'refusing setup'):
                kontakt.main(['native-access'])
            execute.assert_not_called()

    def test_partial_setup_executable_is_not_completion(self):
        exe = self.prefix / 'drive_c/Program Files/Native Instruments/Native Access/Native Access.exe'
        exe.parent.mkdir(parents=True)
        exe.touch()
        with patch('os.execv') as execute:
            with self.assertRaisesRegex(RuntimeError, 'refusing setup'):
                kontakt.main(['native-access'])
            execute.assert_not_called()

    def test_native_access_fixed_prefix_and_callback(self):
        exe = self.prefix / 'drive_c/Program Files/Native Instruments/Native Access/Native Access.exe'
        exe.parent.mkdir(parents=True)
        exe.touch()
        daemon = self.prefix / 'drive_c/Program Files/Common Files/Native Instruments/NTK/NTKDaemon.exe'
        daemon.parent.mkdir(parents=True)
        daemon.touch()
        (self.root / 'setup-complete').write_text('ni-wine-2.7.0\n')
        with patch.dict(os.environ, {'KONTAKT_NI': '/ni', 'KONTAKT_WINE': '/wine'}):
            with patch('os.execv', side_effect=SystemExit) as execute:
                with self.assertRaises(SystemExit):
                    kontakt.main(['native-access', 'native-access://test'])
                execute.assert_called_once_with('/ni/bin/native-access', [
                    'native-access', '--prefix', str(self.prefix), 'native-access://test'])
                self.assertEqual(os.environ['WINE'], '/wine/bin/wine')

    def test_bridge_requires_kontakt(self):
        with patch('subprocess.run') as run:
            with self.assertRaisesRegex(RuntimeError, 'Install free Kontakt'):
                kontakt.main(['kontakt-bridge'])
            run.assert_not_called()

    def test_bridge_uses_pinned_library_and_preserves_unrelated_registry(self):
        vst = self.prefix / 'drive_c/Program Files/Common Files/VST3'
        (vst / 'Kontakt 8.vst3').mkdir(parents=True)
        bridged = self.root / 'bridge/home/.vst3/yabridge/Kontakt 8.vst3'
        bridged.mkdir(parents=True)
        unrelated = self.home / '.config/yabridgectl/config.toml'
        unrelated.parent.mkdir(parents=True)
        unrelated.write_text('plugin_dirs = ["/unrelated"]')
        legacy = self.home / '.vst3/Kontakt Trial.vst3'
        legacy.parent.mkdir(parents=True, exist_ok=True)
        legacy.symlink_to(bridged, target_is_directory=True)
        with patch.dict(os.environ, {'KONTAKT_YABRIDGECTL': '/ctl',
                                     'KONTAKT_YABRIDGE_LIB': '/pinned/lib', 'KONTAKT_WINE': '/wine'}):
            with patch('subprocess.run', return_value=Mock(returncode=0)) as run:
                self.assertEqual(kontakt.main(['kontakt-bridge']), 0)
                self.assertEqual(run.call_args_list[0].args[0], ['/ctl', 'set', '--path', '/pinned/lib'])
                self.assertEqual(run.call_args_list[1].args[0], ['/ctl', 'add', str(self.root / 'bridge/plugins')])
                self.assertEqual(run.call_args_list[2].args[0], ['/ctl', 'sync'])
                for call in run.call_args_list:
                    self.assertEqual(call.kwargs['env']['XDG_CONFIG_HOME'], str(self.root / 'bridge/config'))
                    self.assertEqual(call.kwargs['env']['HOME'], str(self.root / 'bridge/home'))
        self.assertEqual(unrelated.read_text(), 'plugin_dirs = ["/unrelated"]')
        published = self.home / '.vst3/kontakt-trial/Kontakt 8.vst3'
        self.assertEqual(published.resolve(), bridged)
        self.assertEqual(published.name, bridged.name, 'VST3 bundle basename must be preserved')
        self.assertFalse(os.path.lexists(legacy))

    def test_bridge_preserves_existing_plugin_path(self):
        vst = self.prefix / 'drive_c/Program Files/Common Files/VST3'
        (vst / 'Kontakt 8.vst3').mkdir(parents=True)
        existing = self.home / '.vst3/kontakt-trial/Kontakt 8.vst3'
        existing.mkdir(parents=True)
        with patch('subprocess.run') as run:
            with self.assertRaisesRegex(RuntimeError, 'preserved'):
                kontakt.main(['kontakt-bridge'])
            run.assert_not_called()
        self.assertTrue(existing.is_dir())

    def test_startup_failure_is_closed(self):
        r, w = os.pipe()
        try:
            os.close(w)
            with self.assertRaisesRegex(RuntimeError, 'failed'):
                kontakt.wait_byte(r)
        finally:
            os.close(r)


class UpstreamGuardTests(unittest.TestCase):
    def test_missing_isolation_markers_refuses_before_server(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(wine, '_start_xvfb') as start:
            with self.assertRaisesRegex(RuntimeError, 'private network'):
                with wine.hidden_display():
                    self.fail('yielded unsafe display')
            start.assert_not_called()

    def test_same_network_namespace_refuses(self):
        with patch.dict(os.environ, {'NI_WINE_HOST_NETNS': os.readlink('/proc/self/ns/net'),
                                     'NI_WINE_HOST_TMP': 'different'}):
            with self.assertRaisesRegex(RuntimeError, 'private network'):
                with wine.hidden_display():
                    self.fail('yielded unsafe display')

    def test_same_tmp_refuses(self):
        tmp = os.stat('/tmp')
        with patch.dict(os.environ, {'NI_WINE_HOST_NETNS': 'different',
                                     'NI_WINE_HOST_TMP': f'{tmp.st_dev}:{tmp.st_ino}'}):
            with self.assertRaisesRegex(RuntimeError, 'private network'):
                with wine.hidden_display():
                    self.fail('yielded unsafe display')

    def test_missing_xvfb_never_falls_back(self):
        with patch.dict(os.environ, {'NI_WINE_HOST_NETNS': 'different', 'NI_WINE_HOST_TMP': 'different'}):
            with patch.object(wine.shutil, 'which', return_value=None):
                with self.assertRaisesRegex(RuntimeError, 'refusing desktop fallback'):
                    with wine.hidden_display():
                        self.fail('yielded unsafe display')

    def test_failed_xvfb_never_falls_back(self):
        with patch.dict(os.environ, {'NI_WINE_HOST_NETNS': 'different', 'NI_WINE_HOST_TMP': 'different'}):
            with patch.object(wine.shutil, 'which', return_value='/fake'), patch.object(wine, '_start_xvfb', return_value=None):
                with self.assertRaisesRegex(RuntimeError, 'refusing desktop fallback'):
                    with wine.hidden_display():
                        self.fail('yielded unsafe display')

    def test_no_unrelated_guitar_rig_migrations(self):
        from ni_wine import launch
        source = Path(launch.__file__).read_text()
        self.assertNotIn('guitarrig.group_plugins(', source)
        self.assertNotIn('guitarrig.reset(', source)

    def test_desktop_registration_owned_by_home_manager(self):
        with patch.object(desktop, 'install_user_desktop_files') as install:
            self.assertTrue(desktop.ensure_url_handler(Path('/unused')))
            install.assert_not_called()


if __name__ == '__main__':
    unittest.main()
