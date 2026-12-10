"""Check evaluated Home Manager Waybar configuration (JSON on stdin)."""
import configparser
import json
from pathlib import Path
import sys
import unittest


CONFIG = json.load(sys.stdin)


class WaybarVisualizerTest(unittest.TestCase):
    def test_one_visualizer_immediately_before_volume(self):
        right = CONFIG['modules-right']
        self.assertEqual(right.count('cava'), 1)
        self.assertEqual(right[right.index('cava') + 1], 'pulseaudio')
        self.assertEqual(CONFIG['height'], 30)

    def test_output_only_five_frequency_bands(self):
        cava = CONFIG['cava']
        self.assertEqual((cava['method'], cava['source']), ('pipewire', 'auto'))
        self.assertEqual(cava['bars'], 5)
        self.assertIs(cava['stereo'], False)
        self.assertEqual(cava['bar_delimiter'], 0)  # Avoid rendering delimiter bytes as extra bars.
        self.assertEqual(cava['framerate'], 24)
        self.assertEqual(cava['lower_cutoff_freq'], 50)
        self.assertEqual(cava['higher_cutoff_freq'], 10000)
        self.assertFalse(any(key.startswith('on-') for key in cava))

    def test_stable_idle_and_level_shapes(self):
        cava = CONFIG['cava']
        self.assertEqual(cava['sleep_timer'], 3)
        self.assertIs(cava['hide_on_silence'], False)
        self.assertEqual(cava['format-icons'], [level + '\u2009' for level in '▁▂▃▄▅▆▇█'])
        self.assertEqual(cava['format_silent'], "<span foreground='#888888'>" + '▁\u2009' * 5 + '</span>')

    def test_immutable_explicit_base_config(self):
        path = Path(CONFIG['cava']['cava_config'])
        self.assertTrue(str(path).startswith('/nix/store/'))
        base = configparser.ConfigParser()
        base.read(path)
        self.assertEqual(base['output']['method'], 'raw')
        self.assertEqual(base['input']['active'], '0')
        self.assertEqual(set(base.sections()), {'input', 'output'})


if __name__ == '__main__':
    unittest.main()
