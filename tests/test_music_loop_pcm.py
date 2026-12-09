"""Headless PCM fixtures; no speakers, desktop, DAW or personal music required."""
import array
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

HELPER = Path(os.environ.get('MUSIC_LOOP_HELPER', Path(__file__).resolve().parents[1] /
              'home/config/pi/skills/music-loop-extraction/scripts/loop_pcm.py'))


class LoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.source = self.root / 'source.wav'
        self.pcm = array.array('h', ((i * 71) % 24000 - 12000 for i in range(4000)))
        if sys.byteorder != 'little':
            self.pcm.byteswap()
        self.raw = self.pcm.tobytes()
        self.write(self.source, self.raw)
        self.before = hashlib.sha256(self.source.read_bytes()).hexdigest()

    def tearDown(self):
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), self.before)
        self.tmp.cleanup()

    def write(self, path, pcm, rate=1000, channels=2, width=2):
        with wave.open(str(path), 'wb') as f:
            f.setnchannels(channels)
            f.setsampwidth(width)
            f.setframerate(rate)
            f.writeframes(pcm)

    def read(self, path):
        with wave.open(str(path)) as f:
            return f.getnframes(), f.readframes(f.getnframes())

    def call(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(HELPER), *map(str, args)], capture_output=True, text=True)
        if ok:
            self.assertEqual(p.returncode, 0, p.stderr)
            return json.loads(p.stdout)
        self.assertNotEqual(p.returncode, 0)
        return p.stderr

    def extract(self, name='cut', fade=0):
        out = self.root / name
        meta = self.call('extract', self.source, out, '--start-frame', 500, '--end-frame', 1000,
                         '--fade-ms', fade, '--repeats', 3)
        return out, meta

    def test_exact_extract_and_repeated_preview(self):
        out, meta = self.extract()
        self.assertEqual(self.read(out / 'loop.wav'), (500, self.raw[2000:4000]))
        self.assertEqual(self.read(out / 'preview.wav'), (1500, self.raw[2000:4000] * 3))
        self.assertEqual(meta['listening_acceptance'], 'pending')
        self.assertEqual(meta['source_start_frame'], 500)

    def test_fades_explicit_and_do_not_change_duration(self):
        out, _ = self.extract(fade=3)
        frames, raw = self.read(out / 'loop.wav')
        self.assertEqual(frames, 500)
        self.assertEqual(raw[:4], b'\0'*4)
        self.assertEqual(raw[-4:], b'\0'*4)
        self.assertEqual(raw[12:-12], self.raw[2012:3988])

    def test_rotation_and_intro_preserve_accepted_cycle(self):
        cut, _ = self.extract()
        rotated = self.root / 'rotated'
        meta = self.call('rotate', cut / 'loop.wav', rotated, '--frames', 100)
        _, raw = self.read(rotated / 'loop.wav')
        unit = self.raw[2400:4000] + self.raw[2000:2400]
        self.assertEqual(raw, unit)
        self.assertTrue(meta['exact_inverse_verified'])
        intro = self.root / 'intro'
        meta = self.call('intro', self.source, intro, '--loop', rotated / 'loop.wav', '--entry-frame', 600)
        self.assertEqual(self.read(intro / 'loop.wav'), (500, unit))
        self.assertEqual(self.read(intro / 'preview.wav'), (2100, self.raw[:2400] + unit*3))
        self.assertEqual(meta['loop_start_frame'], 600)
        self.assertEqual(meta['loop_end_frame'], 1100)
        self.assertTrue(meta['exact_source_transition_verified'])

    def test_wrong_intro_context_fails_before_writing(self):
        cut, _ = self.extract()
        out = self.root / 'bad-intro'
        self.assertIn('does not exactly match', self.call('intro', self.source, out,
                      '--loop', cut/'loop.wav', '--entry-frame', 600, ok=False))
        self.assertFalse(out.exists())

    def test_existing_output_and_invalid_ranges_refused(self):
        out, _ = self.extract()
        manifest = (out/'provenance.json').read_bytes()
        self.call('rotate', out/'loop.wav', out, '--frames', 10, ok=False)
        self.assertEqual((out/'provenance.json').read_bytes(), manifest)
        for flag in [('--frames', 0), ('--frames', 500), ('--frames', -1)]:
            new = self.root / 'invalid'
            self.call('rotate', out/'loop.wav', new, *flag, ok=False)
            self.assertFalse(new.exists())
        self.call('extract', self.source, self.root/'invalid', '--start-frame', 0,
                  '--end-frame', 9999, ok=False)
        self.call('extract', self.source, self.root/'invalid', '--start-frame', 0,
                  '--end-frame', 1000, '--repeats', 17, ok=False)
        self.assertFalse((self.root/'invalid').exists())

    def test_unsupported_width_and_mismatched_rate_refused(self):
        other = self.root / 'float-sized.wav'
        self.write(other, b'\0'*800, width=4)
        self.call('extract', other, self.root/'bad', '--start-frame', 0, '--end-frame', 10, ok=False)
        other = self.root / 'different-rate.wav'
        self.write(other, self.raw[2000:4000], rate=2000)
        self.assertIn('must match', self.call('intro', self.source, self.root/'bad',
                      '--loop', other, '--entry-frame', 500, ok=False))
        self.assertFalse((self.root/'bad').exists())

    def test_mono(self):
        mono = self.root / 'mono.wav'
        self.write(mono, self.raw[:2000], channels=1)
        out = self.root / 'mono-loop'
        meta = self.call('extract', mono, out, '--start-frame', 100, '--end-frame', 200)
        self.assertEqual(self.read(out/'loop.wav'), (100, self.raw[200:400]))
        self.assertEqual(meta['channels'], 1)


if __name__ == '__main__':
    unittest.main()
