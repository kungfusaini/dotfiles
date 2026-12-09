"""Estimate one shared equal-temperament tuning offset, never a key change.

Input is bounded float32-LE audio snippets read by Ardour from the CURRENT
selected regions, plus a TSV of region-id / offset-in-floats / sample-count.
Analysis is local. No source files or session XML are modified.
"""
import argparse
import os
from pathlib import Path
import sys

os.environ.setdefault("NUMBA_CACHE_DIR", str(Path(os.environ.get(
    "XDG_CACHE_HOME", Path.home() / ".cache")) / "ardour-sample-tune" / "numba"))
import numpy as np
import librosa


class Uncertain(ValueError):
    pass


class NoEvidence(Uncertain):
    """A silent/unpitched snippet may be skipped, unlike conflicting tuning."""


def distance(a, b):
    return (np.asarray(a) - b + 50) % 100 - 50


def estimate(audio, rate):
    if len(audio) < rate * 0.5 or not np.isfinite(audio).all():
        raise Uncertain("Audio is too short or contains invalid samples.")
    if np.sqrt(np.mean(np.asarray(audio, dtype=float) ** 2)) < 1e-5:
        raise NoEvidence("Audio is silent or too quiet.")
    pitches, magnitudes = librosa.piptrack(
        y=audio, sr=rate, n_fft=16384, hop_length=4096,
        fmin=65, fmax=2000, threshold=0.2,
    )
    active = magnitudes > 0
    if np.count_nonzero(active) < 20:
        raise NoEvidence("Not enough sustained pitched audio.")
    threshold = np.median(magnitudes[active])
    keep = active & (magnitudes >= threshold)
    frequencies, weights = pitches[keep], magnitudes[keep]
    # Adopt librosa's semitone-residual histogram estimator, not a monophonic
    # tuner. A chord can contribute several simultaneous spectral peaks.
    cents = float(librosa.pitch_tuning(frequencies, resolution=0.01) * 100)
    residuals = (librosa.hz_to_midi(frequencies) + 0.5) % 1 * 100 - 50
    concentration = float(weights[np.abs(distance(residuals, cents)) <= 10].sum()
                          / weights.sum())
    if concentration < 0.55:
        raise Uncertain("No clear shared tuning: overlapping notes, noise, or differently tuned instruments.")
    if abs(cents) >= 45:
        raise Uncertain("Tuning lies near a half-semitone boundary; correction direction is ambiguous.")
    return cents, concentration


def analyze(raw, rows, rate):
    if not 8000 <= rate <= 192000:
        raise Uncertain("Unsupported sample rate.")
    if not rows or len(rows) > 96 or len(raw) > rate * 200:
        raise Uncertain("Selection exceeds the analysis limit.")
    groups = {}
    for region, offset, count in rows:
        if region < 1 or offset < 0 or count <= 0 or offset + count > len(raw):
            raise Uncertain("Invalid audio snippet.")
        try:
            value = estimate(raw[offset:offset + count], rate)
        except NoEvidence:
            value = None
        except Uncertain as exc:
            raise Uncertain(f"Region {region}: {exc}") from exc
        groups.setdefault(region, []).append(value)
    offsets = []
    details = []
    for region, values in groups.items():
        reliable = [v for v in values if v is not None]
        # Do not silently tune a selection based on only its easiest region.
        if len(reliable) < max(1, int(np.ceil(len(values) * 2 / 3))):
            raise Uncertain(f"Region {region}: too few reliable tuning measurements. Select a clearer passage.")
        center = float(np.median([v[0] for v in reliable]))
        if max(abs(float(distance(v[0], center))) for v in reliable) > 10:
            raise Uncertain(f"Region {region}: tuning changes between passages or channels. No single safe correction.")
        offsets.append(center)
        details.append((region, center))
    center = float(np.median(offsets))
    if max(abs(float(distance(v, center))) for v in offsets) > 10:
        raise Uncertain("Selected clips have different tuning. Analyse them separately.")
    return -center, details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--rate", type=int, required=True)
    args = parser.parse_args()
    try:
        if args.raw.stat().st_size > args.rate * 200 * 4:
            raise Uncertain("Selection exceeds the analysis limit.")
        rows = [tuple(map(int, line.split())) for line in args.manifest.read_text().splitlines()]
        correction, details = analyze(np.fromfile(args.raw, dtype="<f4"), rows, args.rate)
        print(f"OK\t{correction:.2f}")
        for region, offset in details:
            print(f"REGION\t{region}\t{offset:.2f}")
    except (OSError, ValueError) as exc:
        print("REFUSE\t" + str(exc).replace("\n", " "))
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
