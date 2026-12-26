"""Electromagnetic sustainer: a still string starts, amplitude is bounded, polarity chooses the partials."""
import sys
from pathlib import Path

import numpy as np
import pytest

from vibestrings.electric.instruments import ELECTRIC
from vibestrings.electric.pickups import MagneticPickup
from vibestrings.exciters.pluck import PICK, Pluck
from vibestrings.exciters.sustainer import Sustain, Sustainer
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.model.definitions import load_string

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python/tools"))
import pluck_midi  # noqa: E402

FS = 96000
STRING = {k: load_string(ROOT / f"presets/strings/{k}.string.json") for k in ELECTRIC["single-coils"].strings}
FAR = MagneticPickup("far", (0.05,), distance=8e-3, side=0.0)      # nearly linear


def prepare(name="electric_b3", fret=0, **device):
    s = STRING[name]
    s = s.stopped(s.f0 * 2 ** (fret / 12)) if fret else s
    return s, PreparedStrings([s], FS, None, 0.12 / s.length, pickups=(FAR,), sustainer=Sustainer(**device))


def partials(x, s, count, seconds=1.0):
    x = x[-int(seconds * FS):]
    level = np.abs(np.fft.rfft(x * np.blackman(len(x)), 2 * FS)) / len(x)
    return np.array([level[int(2 * f * 0.99):int(2 * f * 1.02) + 1].max() for f in s.partial_frequency(np.arange(1, count + 1))])


def level(x):
    return float(np.sqrt(np.mean(x**2)))


def test_a_still_string_starts_then_settles():
    s, prepared = prepare()
    sim = StringSimulator(prepared)
    sim.render(4 * FS, [Sustain(0.0, 0, ((0.0, 0.01), (4.0, 0.01)))])
    x = sim.emf[0]
    steps = [level(x[int(a * FS):int((a + 0.1) * FS)]) for a in (0.02, 0.5, 3.0, 3.8)]
    assert steps[1] > 20 * steps[0]
    assert steps[3] == pytest.approx(steps[2], rel=0.15)
    p = partials(x, s, 6)
    assert p[0] > 3 * p[1:].max()                           # normal polarity: the fundamental


def test_nothing_happens_without_the_device():
    _, prepared = prepare()
    sim = StringSimulator(prepared)
    sim.render(2000)
    assert not sim.emf.any()
    # Prepared but not used: the pluck is the same, bit for bit, as with another strength of the device.
    a, b = (StringSimulator(prepare(gain=g)[1]).render(4000, [Pluck(0.0, 0, 1.0, 0.0, PICK)])[1] for g in (25.0, 50.0))
    assert np.array_equal(a, b)


def test_the_force_sets_the_level_and_lifting_it_lets_the_string_die():
    def play(force):
        sim = StringSimulator(prepare()[1])
        sim.render(int(3.5 * FS), [Sustain(0.0, 0, ((0.0, force), (2.5, force), (2.6, 0.0)))])
        return level(sim.emf[0][int(2.3 * FS):int(2.5 * FS)]), level(sim.emf[0][int(3.3 * FS):])
    (soft, _), (loud, after) = play(0.005), play(0.015)
    assert loud > 1.8 * soft and after < 0.7 * loud


def test_reversed_polarity_brakes_the_fundamental_and_drives_a_harmonic():
    """Held at a quarter of the string, the device has a node of partial 4 between its coils."""
    s, prepared = prepare("wound_steel_d3")
    events = [Pluck(0.0, 0, 0.5, 0.0, PICK), Sustain(0.2, 0, ((0.0, 0.0), (0.2, 0.15), (3.8, 0.15)), True)]
    sim, free = StringSimulator(prepared), StringSimulator(prepared)
    sim.render(4 * FS, events)
    free.render(4 * FS, events[:1])
    driven, alone = (partials(x.emf[0], s, 8) for x in (sim, free))
    assert np.argmax(driven) == 3 and driven[3] > 10 * driven[0]
    assert driven[0] < 0.5 * alone[0]


def test_same_result_whatever_the_blocks():
    _, prepared = prepare()
    event = Sustain(0.0, 0, ((0.0, 0.0), (0.05, 0.02), (0.2, 0.01)))
    a, b = StringSimulator(prepared), StringSimulator(prepared)
    a.render(FS // 5, [event])
    b.render(FS // 5, [event], block=37)
    assert a.emf.any() and np.array_equal(a.emf, b.emf)


def test_work_of_the_device_goes_to_the_string():
    """The wave injected at the driving coil carries the force: F dt for the momentum of a still string."""
    _, prepared = prepare(noise=0.0)
    sim = StringSimulator(prepared)
    sim.sus_polarity[0] = 1.0
    sim.sus_state[0, 2] = 1.0                    # N in the driving coil, amplifier silent
    sim.render(1)
    keep = 1 - prepared.sus_law[0, 4]
    lines = sum(x[0].sum() for x in (sim.r1, sim.l1, sim.n2, sim.n3))
    assert prepared.sus_weight[0].sum(axis=1) == pytest.approx(1.0)
    assert lines == pytest.approx(2 * keep / (2 * prepared.z0[0]), rel=1e-9)


def test_bad_calls():
    with pytest.raises(ValueError):
        Sustainer(place=0.02)
    with pytest.raises(ValueError):
        Sustain(0.0, 0, ((0.0, 1.0),))
    with pytest.raises(ValueError):
        Sustain(0.0, 0, ((0.0, 1.0), (1.0, -1.0)))
    _, prepared = prepare("electric_e4", fret=22)           # shorter than the place of the device
    with pytest.raises(ValueError):
        StringSimulator(prepared).render(10, [Sustain(0.0, 0, ((0.0, 0.01), (1.0, 0.01)))])
    _, prepared = prepare()
    with pytest.raises(ValueError):
        StringSimulator(prepared).render(10, [Sustain(t, 0, ((0.0, 0.01), (1.0, 0.01))) for t in (0.0, 0.5)])


def test_midi_file_with_the_sustainer(tmp_path):
    body = bytes([0, 0x90, 62, 90, 0x81, 0x40, 0x80, 62, 0, 0, 0xFF, 0x2F, 0])
    path = tmp_path / "a.mid"
    path.write_bytes(b"MThd\x00\x00\x00\x06\x00\x00\x00\x01\x00\x60" + b"MTrk" + len(body).to_bytes(4, "big") + body)
    out, _ = pluck_midi.perform(path, "single-coils", sustainer=Sustainer())
    early, late = level(out[:4800]), level(out[38000:43000])
    assert np.all(np.isfinite(out)) and late > 3 * early
