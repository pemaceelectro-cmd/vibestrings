"""Viola strings and body, and the reading of the quartet score."""
from pathlib import Path
import sys

import numpy as np
import pytest

from vibestrings.calibration.pitch import cents, partial_frequency, period_cents
from vibestrings.exciters.bow import BowStroke
from vibestrings.exciters.finger import PitchCurve
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.model.definitions import load_string
from vibestrings.resonators.modal_body import viola_like_body

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python/tools"))
VIOLA = [load_string(ROOT / f"presets/strings/viola_{n}.string.json") for n in ("c3", "g3", "d4", "a4")]
FS = 96000


def test_tensions_are_in_the_published_ranges():
    for s, low, high in zip(VIOLA, (47.6, 47.6, 47.6, 60.6), (60.7, 60.7, 60.7, 100.2)):
        assert low < s.tension < high


def test_body_is_passive():
    body, f = viola_like_body(4), np.geomspace(60, 20000, 6000)
    for port in range(8):
        assert np.min(body.admittance(f, FS, port, port).real) > 0


@pytest.mark.parametrize("string,force", [(0, 0.60), (1, 0.52), (2, 0.50), (3, 0.36)])
def test_bowed_notes_are_in_tune(string, force):
    """Within what a player corrects by ear."""
    prepared = PreparedStrings(VIOLA, FS, viola_like_body(4), 0.11, tuning_axis=1)
    x, _ = StringSimulator(prepared).render(FS, [
        BowStroke(string, ((0, 0, 0.5 * force), (0.03, 0.33, force), (1.0, 0.36, force))),
        PitchCurve(string, ((0.0, 200.0),))])
    target = VIOLA[string].f0 * 2 ** (2 / 12)
    late = x[FS // 2:]
    f = np.fft.rfftfreq(1 << 18, 1 / FS)
    spectrum = np.abs(np.fft.rfft(late * np.hanning(len(late)), 1 << 18))
    k = 1 + int(np.argmax([spectrum[np.abs(f / (n * target) - 1) < 0.02].max() for n in range(1, 7)]))
    assert abs(cents(partial_frequency(late, FS, k * target), k * target)) < 30


def test_quartet_parts_have_the_same_length():
    import render_quartet as quartet
    lengths = []
    for k, (name, player, text, _, _) in enumerate(quartet.PARTS):
        notes = quartet.read_part(text, name, k)
        lengths.append(sum(n.beats for n in notes))
        for n in notes:
            if n.pitch is not None:
                assert 0 <= n.pitch - player.open[player.choose_string(n)] <= 9
    assert max(lengths) - min(lengths) < 0.04


def test_period_cents_reads_short_notes_with_a_weak_fundamental():
    fs, target = 48000, 146.83
    t = np.arange(int(0.2 * fs)) / fs
    f = target * 2 ** (9 / 1200)
    x = sum(a * np.sin(2 * np.pi * k * f * t + k) for k, a in ((1, 0.05), (2, 0.4), (3, 1.0), (5, 0.3)))
    x += 0.05 * np.random.default_rng(1).normal(size=len(t))
    offset, periodic = period_cents(x, fs, target)
    assert abs(offset - 9) <= 1 and periodic > 0.95
