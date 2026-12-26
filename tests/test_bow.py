"""Bowed string: motion regimes, pitch, passivity and gestures (T06)."""
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from vibestrings.calibration.pitch import cents, partial_frequency
from vibestrings.dsp import string_kernel
from vibestrings.exciters.bow import Bow, BowStroke, steady_friction
from vibestrings.exciters.finger import PitchCurve
from vibestrings.exciters.pluck import Pluck
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.model.definitions import load_string
from vibestrings.resonators.modal_body import violin_like_body

FOLDER = Path(__file__).resolve().parents[1] / "presets/strings"
NAMES = ("violin_g3", "violin_d4", "violin_a4", "violin_e5")
VIOLIN = [load_string(FOLDER / f"{n}.string.json") for n in NAMES]
FS = 96000
SMOOTH = Bow(roughness=0.0)
POINT = Bow(roughness=0.0, width=0.0)      # what the classical theory describes


def bowed(string, force, speed=0.25, beta=0.1, seconds=0.8, fs=FS, bow=SMOOTH):
    """Bridge force of one string on a rigid support, steady bowing after 50 ms."""
    prepared = PreparedStrings([string], fs, pluck_position=beta, bow=bow, tuning_axis=1)
    sim = StringSimulator(prepared)
    points = ((0.0, 0.0, force), (0.05, speed, force), (seconds, speed, force))
    _, x = sim.render(int(seconds * fs), [BowStroke(0, points, angle=0.0)])
    return sim, x


def harmonics(x, f, count=8, fs=FS):
    t = np.arange(len(x)) / fs
    w = np.hanning(len(x))
    return np.array([abs(np.dot(x * w, np.exp(-2j * np.pi * k * f * t)))
                     for k in range(1, count + 1)])


@pytest.mark.parametrize("name,force", [("violin_g3", 0.4), ("violin_d4", 0.35),
                                        ("violin_a4", 0.2), ("violin_e5", 0.15)])
def test_t06_helmholtz_motion(name, force):
    """One slip per period: sawtooth of height 2 Z0 v / beta at the bridge, in tune."""
    s = VIOLIN[NAMES.index(name)]
    sim, x = bowed(s, force, bow=POINT)
    x = x[int(0.5 * FS):]
    f = partial_frequency(x, FS, s.f0)
    assert -10 < cents(f, s.f0) < 3
    height = 2 * sim.p.z0[0] * 0.25 / 0.1
    assert np.ptp(x) == pytest.approx(height, rel=0.25)
    h = harmonics(x, f)
    assert 20 * np.log10(h / h[0] * np.arange(1, 9))[:4] == pytest.approx(np.zeros(4), abs=3.0)


def test_t06_force_limits():
    """Too light: several slips and a low sawtooth. Too heavy: no longer periodic."""
    s = VIOLIN[2]
    height = 2 * s.impedance * 0.25 / 0.06

    def steady(force):
        _, x = bowed(s, force, beta=0.06, bow=POINT)
        x = x[int(0.5 * FS):]
        lag = int(round(FS / partial_frequency(x, FS, s.f0, 150)))
        return np.ptp(x) / height, np.corrcoef(x[lag:], x[:-lag])[0, 1]

    light, good, heavy = steady(0.03), steady(0.5), steady(12.0)
    assert light[0] < 0.6
    assert 0.75 < good[0] < 1.05 and good[1] > 0.99
    assert heavy[1] < 0.9 or heavy[0] < 0.5


def test_t06_maximum_force_follows_schelleng():
    """The force at which the note is lost grows with bow speed and closer to the bridge."""
    s = VIOLIN[2]

    def limit(speed, beta):
        for force in np.geomspace(0.3, 8.0, 12):
            _, x = bowed(s, force, speed, beta, seconds=0.6, bow=POINT)
            x = x[int(0.35 * FS):]
            f = partial_frequency(x, FS, s.f0, 150)
            lag = int(round(FS / f))
            if np.corrcoef(x[lag:], x[:-lag])[0, 1] < 0.97 or cents(f, s.f0) < -60:
                return force
        return 8.0

    reference = limit(0.2, 0.12)
    assert limit(0.2, 0.06) > 1.4 * reference
    assert limit(0.4, 0.12) > 1.4 * reference


def test_heavier_bow_flattens_the_note():
    s = VIOLIN[2]
    pitch = [cents(partial_frequency(bowed(s, f, beta=0.13, bow=POINT)[1][int(0.4 * FS):], FS, s.f0), s.f0)
             for f in (0.1, 0.3, 0.6)]
    assert pitch[0] > pitch[1] > pitch[2] > -40


def test_steady_sliding_gives_back_the_measured_friction():
    bow = SMOOTH
    table, step = bow.friction_table()
    capacity, still, moving = bow.heat(1.0)
    assert np.all(np.diff(table) <= 1e-12)
    for v in (0.003, 0.02, 0.1, 0.3, 1.0):
        temperature = 0.0
        for _ in range(400000):
            mu = np.interp(temperature / step, np.arange(len(table)), table)
            change = (mu * v - (still + moving * np.sqrt(v)) * temperature) * 1e-5 / capacity
            temperature += change
            if abs(change) < 1e-9:
                break
        assert mu == pytest.approx(steady_friction(v), rel=0.02)


def test_friction_of_hair_groups_is_solved_and_never_drives_the_slip():
    rng = np.random.default_rng(0)
    for _ in range(5000):
        n = rng.integers(1, 10)
        pull, limit = rng.normal(0, 3, n), rng.uniform(0, 3, n)
        mobility, shared = 10 ** rng.uniform(-1, 2, n), 10 ** rng.uniform(-2, 1)
        force = np.empty(n)
        total, steps = string_kernel.solve_bow(pull, mobility, limit, shared, force, n)
        assert steps <= string_kernel.SOLVER_STEPS
        assert total == pytest.approx(force.sum(), abs=1e-9)
        slip = pull - mobility * force - shared * total
        assert np.all(np.abs(force) <= limit * (1 + 1e-12))
        assert np.all(force * slip >= -1e-9)
        sticking = np.abs(force) < limit * (1 - 1e-9)
        assert np.all(np.abs(slip[sticking]) < 1e-8 * mobility[sticking] + 1e-9)


@pytest.mark.parametrize("fs", [48000, 96000, 192000])
def test_hair_covers_its_width(fs):
    """The groups carry the whole force, are centred and spread as even pressure does."""
    prepared = PreparedStrings(VIOLIN, fs, pluck_position=0.12)
    for i, s in enumerate(VIOLIN):
        x = np.arange(prepared.share.shape[1]) - prepared.share.shape[1] // 2
        step = np.sqrt(s.tension / s.linear_density) / fs      # m per sample
        for width in (0.0, 0.004, 0.010):
            w = prepared.hair_share(i, width)
            assert w.sum() == pytest.approx(1.0)
            assert w @ x == pytest.approx(0.0, abs=1e-9)
            spread = np.sqrt(w @ x**2) * step
            assert spread == pytest.approx(width / np.sqrt(12), abs=0.5 * step)


def test_wide_hair_can_press_harder_and_bends_the_pitch_less():
    """Same heavy bowing: one contact point loses the note, 10 mm of hair keeps it."""
    s = VIOLIN[0].stopped(VIOLIN[0].f0 * 2 ** (2 / 12), by="finger")

    def play(width, force):
        _, x = bowed(s, force, beta=0.09, bow=Bow(roughness=0.0, width=width))
        x = x[int(0.5 * FS):]
        f = partial_frequency(x, FS, s.f0, 150)
        lag = int(round(FS / f))
        return cents(f, s.f0), np.corrcoef(x[lag:], x[:-lag])[0, 1]

    (point_pitch, _), (wide_pitch, _) = play(0.0, 1.05), play(0.010, 1.05)
    assert point_pitch < -15 and abs(wide_pitch) < 6
    (_, point_regular), (_, wide_regular) = play(0.0, 1.8), play(0.010, 1.8)
    assert point_regular < 0.8 and wide_regular > 0.95


@pytest.mark.parametrize("fs", [48000, 96000])
def test_t05_extreme_bowing_stays_bounded_and_dies_out(fs):
    """Hard, erratic gestures on the whole violin, then the bow leaves."""
    rng = np.random.default_rng(3)
    events = []
    for s in range(4):
        t = np.sort(rng.uniform(0.0, 0.5, 40)) + 1e-3 * np.arange(40)
        events.append(BowStroke(s, tuple(zip(t, rng.uniform(-3, 3, 40), rng.uniform(0, 15, 40)))))
        events.append(PitchCurve(s, tuple(zip(t, rng.uniform(-100, 700, 40)))))
    sim = StringSimulator(PreparedStrings(VIOLIN, fs, violin_like_body(4), 0.1))
    _, x = sim.render(int(1.6 * fs), events)
    assert np.all(np.isfinite(x))
    assert np.max(np.abs(x)) < 100
    assert np.std(x[int(1.4 * fs):]) < 0.5 * np.std(x[int(0.65 * fs):int(0.85 * fs)])


def phrase():
    return [BowStroke(1, ((0.0, 0.0, 0.3), (0.03, 0.25, 0.4), (0.15, 0.25, 0.4), (0.2, -0.25, 0.4),
                          (0.3, -0.25, 0.0))),
            PitchCurve(1, ((0.0, 200.0), (0.1, 200.0), (0.11, 400.0))),
            Pluck(0.12, 3, 0.5)]


def test_t12_bowing_does_not_depend_on_block_size():
    prepared = PreparedStrings(VIOLIN, 48000, violin_like_body(4), 0.1)
    out = [StringSimulator(prepared).render(15000, phrase(), block=b) for b in (1, 37, 4096)]
    for x in out[1:]:
        assert np.array_equal(x[0], out[0][0]) and np.array_equal(x[1], out[0][1])


def test_pitch_curve_is_in_tune_on_the_body():
    """Finger notes through the delay line: plucked, on the violin, bowing axis."""
    prepared = PreparedStrings(VIOLIN, FS, violin_like_body(4), 0.1, tuning_axis=1)
    for string, value in ((0, 200.0), (1, 500.0), (2, 900.0), (3, 400.0)):
        sim = StringSimulator(prepared)
        _, x = sim.render(int(0.8 * FS), [PitchCurve(string, ((0.0, value),)),
                                          Pluck(0.0, string, 0.05, angle=np.pi / 2)])
        target = VIOLIN[string].f0 * 2 ** (value / 1200)
        assert abs(cents(partial_frequency(x[int(0.1 * FS):], FS, target), target)) < 6


def test_strokes_and_curves_are_checked():
    with pytest.raises(ValueError):
        BowStroke(0, ((0.0, 0.1, 0.5),))
    with pytest.raises(ValueError):
        BowStroke(0, ((0.0, 0.1, 0.5), (0.1, 0.1, -0.5)))
    assert BowStroke(0, ((0, 0.2, 1), (1, 0.2, 1), (1.001, -0.2, 1), (2, -0.2, 1))).travel() \
        == pytest.approx(0.2, abs=0.005)
    sim = StringSimulator(PreparedStrings(VIOLIN[:1], 48000))
    with pytest.raises(ValueError, match="more hair"):
        sim.render(100, [BowStroke(0, ((0.0, 0.1, 0.5), (0.2, 0.1, 0.5)), width=0.02)])
    one = BowStroke(0, ((0.0, 0.1, 0.5), (0.2, 0.1, 0.5)))
    with pytest.raises(ValueError, match="overlap"):
        sim.render(100, [one, replace(one, points=((0.1, 0.1, 0.5), (0.3, 0.1, 0.5)))])
    with pytest.raises(ValueError, match="outside|too high"):
        sim.render(100, [PitchCurve(0, ((0.0, 3000.0),))])
