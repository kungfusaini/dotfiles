import unittest
import numpy as np
from analyze import analyze, estimate, Uncertain

RATE = 48000


def chord(cents, seconds=2, midi=(45, 52, 57, 61, 64)):
    t = np.arange(int(RATE * seconds)) / RATE
    audio = np.zeros_like(t)
    for note in midi:
        frequency = 440 * 2 ** ((note - 69) / 12 + cents / 1200)
        for harmonic in range(1, 5):
            audio += np.sin(2 * np.pi * frequency * harmonic * t) / harmonic
    return (audio / np.max(np.abs(audio)) * 0.5).astype('float32')


class TuningTests(unittest.TestCase):
    def test_polyphonic_offsets(self):
        for cents in (-32, -17, 0, 12, 33):
            with self.subTest(cents=cents):
                value, confidence = estimate(chord(cents), RATE)
                self.assertAlmostEqual(value, cents, delta=2)
                self.assertGreater(confidence, 0.55)

    def test_notes_can_change_without_changing_tuning(self):
        a = chord(-17)
        b = chord(-17, midi=(43, 50, 55, 59, 62))
        correction, _ = analyze(np.r_[a, b], [(1, 0, len(a)), (2, len(a), len(b))], RATE)
        self.assertAlmostEqual(correction, 17, delta=2)

    def test_inconsistent_regions_refused(self):
        a, b = chord(-17), chord(25)
        with self.assertRaises(Uncertain):
            analyze(np.r_[a, b], [(1, 0, len(a)), (2, len(a), len(b))], RATE)

    def test_drifting_channels_or_passages_refused(self):
        a, b = chord(-17), chord(25)
        with self.assertRaises(Uncertain):
            analyze(np.r_[a, b], [(1, 0, len(a)), (1, len(a), len(b))], RATE)

    def test_silence_noise_short_and_invalid_refused(self):
        for audio in (np.zeros(RATE), np.random.default_rng(4).normal(size=RATE * 2),
                      np.zeros(100), np.full(RATE, np.nan)):
            with self.subTest(length=len(audio)):
                with self.assertRaises(Uncertain):
                    estimate(audio.astype('float32'), RATE)

    def test_half_semitone_ambiguity(self):
        with self.assertRaises(Uncertain):
            estimate(chord(49), RATE)

    def test_ambiguous_passage_cannot_be_silently_discarded(self):
        a, b = chord(-17), chord(49)
        with self.assertRaisesRegex(Uncertain, 'half-semitone'):
            analyze(np.r_[a, a, b], [(1, 0, len(a)), (1, len(a), len(a)),
                                     (1, 2 * len(a), len(b))], RATE)

    def test_silent_passage_can_be_skipped_with_enough_evidence(self):
        a = chord(-17)
        correction, _ = analyze(np.r_[a, a, np.zeros_like(a)],
            [(1, 0, len(a)), (1, len(a), len(a)), (1, 2 * len(a), len(a))], RATE)
        self.assertAlmostEqual(correction, 17, delta=2)

    def test_invalid_manifest(self):
        for rows in ([], [(1, -1, 4)], [(1, 0, 999999)]):
            with self.assertRaises(Uncertain):
                analyze(chord(-17), rows, RATE)


if __name__ == '__main__':
    unittest.main()
