"""Double bass: string data, body, pitch and bowed motion on the body."""
from pathlib import Path
import sys

import numpy as np
import pytest

from vibestrings.calibration.pitch import cents, partial_frequency, period_cents
from vibestrings.exciters.bow import Bow, BowStroke
from vibestrings.exciters.finger import PitchCurve
from vibestrings.exciters.pluck import Damp, Pluck
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.model.definitions import load_string
from vibestrings.resonators.modal_body import contrabass_like_body

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python/tools"))
BASS = [load_string(ROOT / f"presets/strings/contrabass_{n}.string.json")
        for n in ("e1", "a1", "d2", "g2")]
FS = 96000


def test_strings_are_in_the_published_ranges():
    """Steel orchestra strings: 57 to 84 lb; impedances 1.3 to 5.3 kg/s (Guettler)."""
    for s in BASS:
        assert 57 * 4.448 < s.tension < 84 * 4.448
        assert 1.3 < s.impedance < 5.3


def test_body_is_passive_and_its_top_plate_mode_leads_the_low_range():
    body = contrabass_like_body(4)
    f = np.geomspace(30, 20000, 6000)
    for port in range(8):
        assert np.min(body.admittance(f, FS, port, port).real) > 0
    low = f[f < 200]
    assert 105 < low[np.argmax(body.admittance(low, FS, 1, 1).real)] < 120


@pytest.mark.parametrize("string,semitones", [(0, 0), (0, 5), (1, 0), (1, 5), (2, 0), (2, 4),
                                              (3, 0), (3, 7)])
def test_plucked_notes_are_in_tune(string, semitones):
    prepared = PreparedStrings(BASS, FS, contrabass_like_body(4), 0.2, tuning_axis=1)
    events = [Damp(0.0, i, 5.0) for i in range(4) if i != string]
    events += [PitchCurve(string, ((0.0, 100.0 * semitones),)),
               Pluck(0.0, string, 0.1, angle=np.pi / 2)]
    _, x = StringSimulator(prepared).render(int(1.5 * FS), events)
    target = BASS[string].f0 * 2 ** (semitones / 12)
    assert abs(cents(partial_frequency(x[int(0.2 * FS):], FS, target), target)) < 8


@pytest.mark.parametrize("string,semitones,force", [(0, 0, 3.0), (0, 3, 3.0), (1, 4, 3.6),
                                                    (2, 2, 3.2), (3, 4, 1.9)])
def test_bowed_notes_settle_and_repeat(string, semitones, force):
    prepared = PreparedStrings(BASS, FS, contrabass_like_body(4), 0.15, tuning_axis=1,
                               bow=Bow(roughness=0.0))
    stroke = BowStroke(string, ((0.0, 0.0, 0.5 * force), (0.05, 0.2, 0.85 * force),
                                (1.4, 0.22, force)))
    sim = StringSimulator(prepared)
    x, _ = sim.render(int(1.4 * FS), [stroke, PitchCurve(string, ((0.0, 100.0 * semitones),))])
    offset, periodic = period_cents(x[int(0.7 * FS):], FS, BASS[string].f0 * 2 ** (semitones / 12))
    assert abs(offset) < 25 and periodic > 0.9
    assert sim.counters[0] == 0


def test_bow_can_land_already_moving():
    from bow_player import Note
    from render_bowed_contrabass import PLAYER
    from dataclasses import replace
    note = [Note(30, 1.0)]
    first = PLAYER.bow_phrase(note, 1.0)[0][0].points[0]
    at_rest = replace(PLAYER, landing=None).bow_phrase(note, 1.0)[0][0].points[0]
    assert first[1] != 0.0 and at_rest[1] == 0.0
    assert first[2] == pytest.approx(0.4 * at_rest[2])


def test_hand_damps_the_string_that_the_bow_leaves():
    from bow_player import Note
    from render_bowed_contrabass import PLAYER
    from dataclasses import replace
    notes = [Note(30, 1.0), Note(47, 1.0), Note(48, 1.0)]
    events, _ = PLAYER.bow_phrase(notes, 0.5)
    damps = [e for e in events if isinstance(e, Damp)]
    assert [(d.string, round(d.time, 2)) for d in damps] == [(0, 0.58)]
    events, _ = replace(PLAYER, damping=0.0).bow_phrase(notes, 0.5)
    assert not any(isinstance(e, Damp) for e in events)
