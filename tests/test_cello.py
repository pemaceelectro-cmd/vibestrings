"""Cello: published string and body data, pitch and bowed motion on the body."""
from pathlib import Path

import numpy as np
import pytest

from vibestrings.calibration.pitch import cents, partial_frequency
from vibestrings.exciters.bow import Bow, BowStroke
from vibestrings.exciters.finger import PitchCurve
from vibestrings.exciters.pluck import Damp, Pluck
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.model.definitions import load_string
from vibestrings.resonators.modal_body import cello_like_body

FOLDER = Path(__file__).resolve().parents[1] / "presets/strings"
CELLO = [load_string(FOLDER / f"cello_{n}.string.json") for n in ("c2", "g2", "d3", "a3")]
FS = 96000


def test_strings_match_the_published_table():
    """Mansour et al. 2016, table 1: tension (N), impedance (kg/s), inharmonicity."""
    for s, tension, impedance, b in zip(CELLO, (131.5, 135.5, 135.9, 171.0),
                                        (1.46, 1.00, 0.67, 0.56), (97.8, 28.7, 37.9, 39.5)):
        assert s.tension == pytest.approx(tension, rel=0.01)
        assert s.impedance == pytest.approx(impedance, rel=0.01)
        assert s.inharmonicity == pytest.approx(b * 1e-6, rel=0.02)


def test_body_is_passive_and_matches_the_measured_conductance():
    """Main peak 0.10 to 0.13 s/kg near 165 to 175 Hz along the bow (Fleischer 2010).

    The bow is tilted differently on each string, so the strings differ around this mean.
    """
    peaks = []
    body = cello_like_body(4)
    f = np.geomspace(40, 20000, 6000)
    for port in range(8):
        assert np.min(body.admittance(f, FS, port, port).real) > 0
    f = np.geomspace(40, 400, 6000)          # below the bridge resonances
    for port in (1, 3, 5, 7):
        y = body.admittance(f, FS, port, port).real
        assert 160 < f[np.argmax(y)] < 180
        peaks.append(np.max(y))
    assert 0.10 < np.mean(peaks) < 0.13
    assert 0.07 < min(peaks) and max(peaks) < 0.17


@pytest.mark.parametrize("string,semitones", [(0, 0), (0, 5), (1, 0), (1, 4), (2, 9), (2, 7),
                                              (3, 0), (3, 7)])
def test_plucked_notes_are_in_tune(string, semitones):
    """Away from the wolf, whose coupling splits the note in two."""
    prepared = PreparedStrings(CELLO, FS, cello_like_body(4), 0.2, tuning_axis=1)
    events = [Damp(0.0, i, 5.0) for i in range(4) if i != string]
    events += [PitchCurve(string, ((0.0, 100.0 * semitones),)),
               Pluck(0.0, string, 0.1, angle=np.pi / 2)]
    _, x = StringSimulator(prepared).render(int(1.2 * FS), events)
    target = CELLO[string].f0 * 2 ** (semitones / 12)
    assert abs(cents(partial_frequency(x[int(0.2 * FS):], FS, target), target)) < 8


@pytest.mark.parametrize("string,semitones,force", [(0, 7, 1.0), (1, 2, 1.0), (2, 2, 0.8),
                                                    (3, 2, 0.6), (3, 9, 0.5)])
def test_bowed_notes_settle_and_repeat(string, semitones, force):
    prepared = PreparedStrings(CELLO, FS, cello_like_body(4), 0.10, tuning_axis=1,
                               bow=Bow(roughness=0.0))
    stroke = BowStroke(string, ((0.0, 0.0, 0.6 * force), (0.05, 0.24, force), (1.2, 0.24, force)))
    sim = StringSimulator(prepared)
    x, _ = sim.render(int(1.2 * FS), [stroke, PitchCurve(string, ((0.0, 100.0 * semitones),))])
    x = x[int(0.7 * FS):]
    target = CELLO[string].f0 * 2 ** (semitones / 12)
    f = partial_frequency(x, FS, 3 * target) / 3
    assert abs(cents(f, target)) < 20
    at = np.arange(int(0.4 * FS))
    later = np.interp(at + FS / f, np.arange(len(x)), x)
    assert np.corrcoef(x[at], later)[0, 1] > 0.97
    assert sim.counters[0] == 0
