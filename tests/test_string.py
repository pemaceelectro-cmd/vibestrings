"""Physical and numerical tests. IDs refer to section 19.1 of the specification."""
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from vibestrings.calibration.pitch import cents, decay_rate, partial_frequency
from vibestrings.dsp import fractional_delay
from vibestrings.exciters.pluck import FINGER, NAIL, PICK, Damp, Pluck
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.model import wound
from vibestrings.model.definitions import load_string
from vibestrings.resonators.modal_body import guitar_like_body, violin_like_body

PRESETS = sorted((Path(__file__).resolve().parents[1] / "presets/strings").glob("*.json"))
LOAD = {p.name.split(".")[0]: load_string(p) for p in PRESETS}
GUITAR = [LOAD[k] for k in ("wound_nylon_e2", "wound_nylon_a2", "wound_nylon_d3",
                            "nylon_g3", "nylon_b3", "nylon_e4")]


def rigid_pluck(string, fs=48000, seconds=2.0, **kw):
    """Linear reference: tension variation off unless asked for."""
    kw.setdefault("tension_variation", False)
    prepared = PreparedStrings([string], fs, **kw)
    _, force = StringSimulator(prepared).render(
        int(seconds * fs), [Pluck(0.0, 0, 1.0, angle=0.0, profile=NAIL)])
    return prepared, force


def test_t01_bridge_force_of_plucked_ideal_string():
    """Force at the bridge alternates between F(1-beta) and -F beta."""
    prepared = PreparedStrings([LOAD["steel_e4"]], 192000, pluck_position=0.25,
                               tension_variation=False)
    fs = prepared.fs
    _, force = StringSimulator(prepared).render(
        int(0.06 * fs), [Pluck(0.0, 0, 1.0, angle=0.0, profile=PICK)])
    tail = force[int(0.035 * fs):int(0.055 * fs)]
    high, low = np.percentile(tail, 95), np.percentile(tail, 5)
    assert high - low == pytest.approx(1.0, rel=0.12)       # total swing = F
    assert np.mean(tail > (high + low) / 2) == pytest.approx(0.25, abs=0.04)


@pytest.mark.parametrize("fs", [44100, 48000, 96000])
@pytest.mark.parametrize("name", sorted(LOAD))
def test_t02_pitch_every_string_and_rate(name, fs):
    string = LOAD[name]
    _, force = rigid_pluck(string, fs)
    f = partial_frequency(force[int(0.3 * fs):int(1.8 * fs)], fs, string.f0)
    assert abs(cents(f, string.f0)) < 1.0


@pytest.mark.parametrize("string", GUITAR, ids=lambda s: s.id)
def test_t02_pitch_stopped_notes(string):
    """Every semitone over 19 frets of the six guitar strings."""
    worst = 0.0
    for fret in range(20):
        note = string.stopped(string.f0 * 2 ** (fret / 12))
        _, force = rigid_pluck(note, seconds=1.4)
        f = partial_frequency(force[9600:], 48000, note.f0)
        worst = max(worst, abs(cents(f, note.f0)))
    assert worst < 1.0


def _check_partials(string, minimum, fs=48000):
    """Partials 1 to 30 measured on the sound, within 1 cent of the theory."""
    # Close to the bridge, so that no low partial is missing.
    _, force = rigid_pluck(string, fs, pluck_position=0.0137)
    checked = 0
    for n in range(1, 31):
        target = float(string.partial_frequency(n))
        decay = np.pi * target * float(string.loss_factor(target))
        if target > 9000 or decay > 25.0:   # too short to be measured this finely
            break
        length = min(1.5, max(0.2, 5.0 / decay))
        x = force[int(0.1 * fs):int((0.1 + length) * fs)]
        f = partial_frequency(x, fs, target, 25)
        assert abs(cents(f, target)) < 1.0, (string.id, string.f0, n)
        checked += 1
    assert checked >= minimum


@pytest.mark.parametrize("name", sorted(LOAD))
def test_t03_partials_follow_stiff_string_law(name):
    _check_partials(LOAD[name], 8)


@pytest.mark.parametrize("fret", [1, 5, 7, 12, 19])
@pytest.mark.parametrize("name", [n for n in sorted(LOAD) if "wire" not in n and "gut" not in n
                                  and "cello" not in n and "viol" not in n
                                  and "contrabass" not in n])
def test_t03_partials_of_fretted_notes(name, fret):
    string = LOAD[name]
    _check_partials(string.stopped(string.f0 * 2 ** (fret / 12), "fret"), 4)


@pytest.mark.parametrize("semitone", [2, 7, 12])
@pytest.mark.parametrize("name", ["cello_a3", "cello_c2", "violin_g3", "violin_d4",
                                  "violin_a4", "violin_e5", "viola_c3", "viola_g3", "viola_d4",
                                  "viola_a4", "contrabass_e1", "contrabass_a1", "contrabass_d2",
                                  "contrabass_g2"])
def test_t03_partials_of_finger_stopped_notes(name, semitone):
    string = LOAD[name]
    # Upper partials of the short violin and viola strings die too fast to be measured.
    _check_partials(string.stopped(string.f0 * 2 ** (semitone / 12), "finger"),
                    3 if "viol" in name else 5)


def test_stop_position_and_offset():
    string = LOAD["wound_steel_e2"]
    octave = string.stopped(2 * string.f0)
    assert octave.tension == pytest.approx(string.tension, rel=1e-9)
    assert string.stopped(string.f0).length == pytest.approx(string.length)
    # The stiff string needs slightly more length than the ideal half.
    assert 0 < octave.length - string.length / 2 < 2e-4
    sharp = string.stopped(2 * string.f0, offset=1e-3)
    assert cents(sharp.f0, octave.f0) == pytest.approx(1731e-3 / octave.length, rel=0.02)
    finger = string.stopped(2 * string.f0, "finger")
    assert finger.f0 == pytest.approx(octave.f0) and finger.length == octave.length
    assert finger.eta_friction == pytest.approx(3 * octave.eta_friction)
    with pytest.raises(ValueError):
        string.stopped(0.9 * string.f0)


@pytest.mark.parametrize("fs", [44100, 48000, 96000])
@pytest.mark.parametrize("name", sorted(LOAD))
def test_t03_dispersion_fit_up_to_partial_60(name, fs):
    prepared = PreparedStrings([LOAD[name]], fs)
    assert np.max(np.abs(prepared.dispersion_cents[0])) < 1.0


@pytest.mark.parametrize("name", sorted(LOAD))
def test_t04_decay_matches_loss_model(name):
    string = LOAD[name]
    _, force = rigid_pluck(string, pluck_position=0.13)
    for n in (1, 2, 4):
        f = float(string.partial_frequency(n))
        expected = np.pi * f * float(string.loss_factor(f))
        assert decay_rate(force, 48000, f, 0.25, 1.65) == pytest.approx(expected, rel=0.27)


@pytest.mark.parametrize("name", sorted(LOAD))
@pytest.mark.parametrize("fs", [44100, 48000, 96000])
def test_t05_loop_gain_is_passive(name, fs):
    prepared = PreparedStrings([LOAD[name]], fs)
    f = np.linspace(0, fs / 2, 20011)
    assert np.max(np.abs(prepared.loop_response(0, f))) <= 1.0


def test_t05_lagrange_is_passive_in_design_range():
    w = np.linspace(0, np.pi, 4001)
    for d in np.linspace(2.0, 3.0, 41):
        h = fractional_delay.lagrange(d)
        assert np.max(np.abs(fractional_delay.response(h, w))) <= 1.0 + 1e-12


def test_t05_bridge_scattering_is_passive():
    """Power-normalised bridge scattering matrix has norm <= 1."""
    body = guitar_like_body(6)
    p = PreparedStrings(GUITAR, 48000, body)
    z = np.sqrt(np.repeat(p.z0, 2))
    worst = 0.0
    for f in np.r_[np.linspace(5, 2000, 800), np.linspace(2000, 23900, 400)]:
        y = np.array([[body.admittance(f, 48000, i, j)[0] for j in range(12)]
                      for i in range(12)]) if f < 60 else _matrix(body, f)
        yn = z[:, None] * y * z
        s = np.linalg.solve(np.eye(12) + yn, yn - np.eye(12))
        worst = max(worst, np.linalg.norm(s, 2))
    assert worst <= 1.0 + 1e-9


def _matrix(body, f, fs=48000):
    cv, cq, cf = body.discretize(fs)
    zi = np.exp(-2j * np.pi * f / fs)
    y = cf * (1 + zi) / (1 - cv * zi + cq * zi * (0.5 / fs) * (1 + zi) / (1 - zi))
    return (body.ports * y[:, None]).T @ body.ports


def test_t05_long_free_decay_stays_bounded():
    sim = StringSimulator(PreparedStrings(GUITAR, 48000, guitar_like_body(6)))
    events = [Pluck(0.02 * k, k % 6, 6.0, angle=0.3 * k, profile=(FINGER, NAIL, PICK)[k % 3])
              for k in range(60)]
    y, force = sim.render(48000 * 12, events)
    assert np.all(np.isfinite(y)) and np.all(np.isfinite(force))
    blocks = np.sqrt(np.mean(y[96000:].reshape(-1, 48000) ** 2, axis=1))
    assert np.all(np.diff(blocks) < 0)
    # Residual static force left by long pulls (loop creep, docs/ALGORITHMS.md):
    # it must die away, and must not reach the radiated pressure.
    static = np.abs(force[96000:].reshape(-1, 48000).mean(axis=1))
    assert static[-1] < 0.002 * 6.0
    assert abs(np.mean(y[-48000:])) < 1e-3 * np.max(np.abs(y))


def test_t07_pluck_position_cancels_its_harmonic():
    """Run at 192 kHz: the contact point is rounded to a whole sample."""
    fs = 192000
    _, force = rigid_pluck(LOAD["steel_b3"], fs, pluck_position=0.2)
    f = LOAD["steel_b3"].partial_frequency(np.arange(1, 8))
    seg = force[28800:28800 + fs] * np.hanning(fs)
    level = [abs(np.dot(seg, np.exp(-2j * np.pi * k * np.arange(fs) / fs))) for k in f]
    assert level[4] < 0.15 * min(level[3], level[5])


def test_t08_sympathetic_string_responds_and_damping_reduces_it():
    a = LOAD["wound_nylon_e2"]
    b = LOAD["nylon_b3"]                 # close to partial 3 of E2

    def run(resistance):
        sim = StringSimulator(PreparedStrings([a, b], 48000, guitar_like_body(2)))
        events = [Damp(0.0, 1, resistance), Pluck(0.0, 0, 3.0, angle=0.0),
                  Damp(1.0, 0, 5.0)]
        y, _ = sim.render(48000 * 3, events)
        return np.sqrt(np.mean(y[72000:] ** 2)), np.max(np.abs(y))

    free, peak = run(0.0)
    damped, _ = run(5.0)
    assert free > 1e-4 * peak
    assert free > 3 * damped            # the measured body radiates little near B3


def test_t12_result_does_not_depend_on_block_size():
    out = []
    for block in (1, 37, 512, 4096):
        sim = StringSimulator(PreparedStrings(GUITAR[:2], 48000, guitar_like_body(2)))
        out.append(sim.render(6000, [Pluck(0.0, 0, 2.0), Pluck(0.03, 1, 2.0)], block)[0])
    for other in out[1:]:
        assert np.array_equal(out[0], other)


def test_coupled_guitar_strings_are_in_tune():
    for i, string in enumerate(GUITAR):
        sim = StringSimulator(PreparedStrings(GUITAR, 48000, guitar_like_body(6),
                                              tension_variation=False))
        damp = [Damp(0.0, j, 5.0) for j in range(6) if j != i]
        _, force = sim.render(96000, damp + [Pluck(0.0, i, 2.0, angle=0.0)])
        f = partial_frequency(force[14400:], 48000, string.f0)
        assert abs(cents(f, string.f0)) < 1.0, string.id


def test_contact_solver_finds_the_root():
    from vibestrings.dsp.string_kernel import SOLVER_STEPS, contact_law, solve_contact

    rng = np.random.default_rng(1)
    half_t = 0.5 / 48000
    worst = 0
    for _ in range(20000):
        k, p, h = 10 ** rng.uniform(4, 7), rng.uniform(1, 3), rng.uniform(0, 2)
        d0, free = rng.uniform(-1e-4, 3e-3), rng.uniform(-5, 5)
        mobility = 10 ** rng.uniform(-2, 2)
        f, steps = solve_contact(d0, free, mobility, half_t, k, p, h)
        u = free - mobility * f
        assert f >= 0.0
        if f > 0.0:  # law - F changes sign across the returned value
            def gap(x):
                u = free - mobility * x
                return contact_law(d0 + half_t * u, u, k, p, h) - x
            eps = 1e-9 * (1 + f)
            assert gap(max(0.0, f - eps)) >= 0.0 >= gap(f + eps)
        worst = max(worst, steps)
    assert worst <= SOLVER_STEPS


def _centroid(x, fs=48000):
    i = int(np.argmax(np.abs(np.diff(x))))
    spec = np.abs(np.fft.rfft(x[i:i + 9600] * np.hanning(9600))) ** 2
    return np.sum(np.fft.rfftfreq(9600, 1 / fs) * spec) / np.sum(spec)


@pytest.mark.parametrize("profile", [FINGER, NAIL], ids=lambda p: p.name)
def test_harder_pluck_is_brighter(profile):
    prepared = PreparedStrings([LOAD["wound_nylon_d3"]], 48000, guitar_like_body(1))
    centre = []
    for force in (0.5, 1.5, 4.5):
        y, _ = StringSimulator(prepared).render(48000, [Pluck(0.0, 0, force, profile=profile)])
        centre.append(_centroid(y))
    assert centre[1] > 1.02 * centre[0] and centre[2] > 1.02 * centre[1], centre


def _glide(name, force, fs=48000):
    """Pitch of partial 1, in cents from rest, early and late in the note."""
    string = LOAD[name]
    prepared = PreparedStrings([string], fs)
    sim = StringSimulator(prepared)
    _, x = sim.render(int(0.3 * fs), [Pluck(0.0, 0, force, angle=0.0, profile=NAIL)])
    ratio = [sim.tension_ratio(0)]
    _, y = sim.render(int(0.2 * fs))
    ratio.append(sim.tension_ratio(0))
    early = cents(partial_frequency(y, fs, string.f0, 80), string.f0)
    _, late = sim.render(int(9.5 * fs))
    tail = cents(partial_frequency(late[-int(1.5 * fs):], fs, string.f0, 80), string.f0)
    return early, 600 * np.log2(np.mean(ratio)), tail, 600 * np.log2(sim.tension_ratio(0)), sim.counters


@pytest.mark.parametrize("name", ["steel_e4", "wound_nylon_e2", "bass_e1"])
def test_tension_glide_matches_theory_and_returns_to_pitch(name):
    early, theory, tail, tail_theory, counters = _glide(name, 4.0)
    assert early > 1.0
    assert early == pytest.approx(theory, rel=0.15)
    assert tail < 0.5 * early and abs(tail - tail_theory) < 1.0
    assert counters[0] == 0 and counters[1] == 0


def test_static_stretch_matches_geometry():
    """Just after release, the mean stretch is half the static one."""
    string = LOAD["steel_e4"]
    prepared = PreparedStrings([string], 48000, pluck_position=0.25)
    sim = StringSimulator(prepared)
    force = 3.0
    sim.render(int(0.05 * 48000), [Pluck(0.0, 0, force, angle=0.0, profile=PICK)])
    length, t = string.length, string.tension
    h = force * 0.25 * 0.75 * length / t
    stretch = 0.5 * h * h * (1 / (0.25 * length) + 1 / (0.75 * length))
    expected = 0.5 * string.axial_stiffness * stretch / length / t
    got = sim.tension_ratio(0) - 1.0
    assert got == pytest.approx(expected, rel=0.15)


@pytest.mark.parametrize("name", sorted(LOAD))
def test_t05_extreme_plucks_stay_bounded(name):
    """Very hard, fast repeated plucks with tension variation on."""
    prepared = PreparedStrings([LOAD[name]], 48000)
    sim = StringSimulator(prepared)
    events = [Pluck(0.11 * k, 0, 15.0, profile=(FINGER, NAIL, PICK)[k % 3]) for k in range(9)]
    _, force = sim.render(48000 * 8, events)
    assert np.all(np.isfinite(force)) and sim.counters[0] == 0
    blocks = np.std(force[96000:].reshape(-1, 48000), axis=1)
    assert np.all(blocks[1:] < 1.02 * blocks[:-1]) and blocks[-1] < 0.9 * blocks[0]


def test_loss_filter_is_passive_on_its_own():
    """Tension variation moves the interpolator, so H alone must stay <= 1."""
    w = np.linspace(0, np.pi, 20011)
    for string in LOAD.values():
        for fs in (44100, 96000):
            taps = PreparedStrings([string], fs).loss[0]
            assert np.max(np.abs(fractional_delay.response(taps, w))) <= 1.0


@pytest.mark.parametrize("winding,measured", [(0.1016e-3, 1.97), (0.2032e-3, 3.25),
                                              (0.3556e-3, 5.75)])
def test_wound_mass_ratio_matches_published_measurement(winding, measured):
    """Total mass / core mass, Kemp 2017 tables 5 and 6 (one 0.4064 mm hex core)."""
    c = wound.WoundConstruction(core_shape="hex", core_diameter=0.4064e-3, core_density=7860.0,
                                core_modulus=207e9, windings=(wound.Winding(winding, 7860.0),))
    assert c.mass_ratio == pytest.approx(measured, rel=0.05)


# Open-string B: Barbancho et al. 2012 (table II, averages of real guitars) and, for the
# electric guitar, values attributed to Zollner 2007 in a TUM paper. Real sets differ by this much.
PUBLISHED_B = {
    "nylon_e4": (4.07e-5,), "nylon_b3": (6.64e-5,), "nylon_g3": (1.29e-4,),
    "wound_nylon_d3": (1.62e-5,), "wound_nylon_a2": (1.37e-5,), "wound_nylon_e2": (1.83e-5,),
    "steel_e4": (1.50e-5, 1.1e-5), "steel_b3": (5.02e-5, 2.9e-5),
    "wound_steel_d3": (5.30e-5, 4.5e-5), "wound_steel_a2": (9.04e-5, 6.5e-5),
    "wound_steel_e2": (1.56e-4, 1.1e-4),
}


@pytest.mark.parametrize("name", sorted(PUBLISHED_B))
def test_inharmonicity_is_close_to_published_guitars(name):
    published = PUBLISHED_B[name]
    assert min(published) / 1.3 < LOAD[name].inharmonicity < max(published) * 1.3


@pytest.mark.parametrize("length,partial", [(0.442, 10), (0.267, 6)])
def test_thick_bass_string_stretch_matches_kemp_2020(length, partial):
    """Kemp 2020 bass B string: about 100 cents at these partials, frets 12 and 21."""
    mil = 25.4e-6
    c = wound.WoundConstruction(
        core_shape="hex", core_diameter=28 * mil, core_density=7860.0, core_modulus=207e9,
        windings=(wound.Winding(22 * mil, 7860.0), wound.Winding(28 * mil, 7860.0)),
        stiffness_factor=1.45)
    tension = c.linear_density * (2 * 0.873 * 30.87) ** 2
    b = np.pi**2 * c.bending_stiffness / (tension * length**2)
    stretch = 600 * np.log2((1 + b * partial**2) / (1 + b))
    assert stretch == pytest.approx(100, rel=0.25)


def test_wound_string_is_less_stiff_than_a_solid_one_of_same_mass():
    s = LOAD["wound_steel_e2"]
    d = np.sqrt(4 * s.linear_density / (np.pi * 7860))
    solid = 207e9 * np.pi * d**4 / 64
    assert solid > 10 * s.bending_stiffness


def test_wound_limits():
    core = dict(core_shape="round", core_diameter=1e-3, core_density=7860.0, core_modulus=207e9)
    c = wound.WoundConstruction(windings=(wound.Winding(1e-9, 7860.0),), stiffness_factor=1.0, **core)
    assert c.linear_density == pytest.approx(7860 * np.pi / 4 * 1e-6, rel=1e-4)
    assert c.bending_stiffness == pytest.approx(207e9 * np.pi / 64 * 1e-12)
    flat = wound.Winding(2e-4, 7860.0, "flat").linear_density(1e-3)
    ring = 7860 * np.pi / 4 * (1.4e-3**2 - 1e-3**2)      # a ribbon fills the ring
    assert flat == pytest.approx(ring)
    with pytest.raises(ValueError):
        wound.WoundConstruction(windings=(), **core)


def test_out_of_range_string_is_reported():
    """A steel rod of 4 mm at guitar pitch is far too stiff for the filters."""
    rod = replace(LOAD["wound_steel_e2"], diameter=4e-3, linear_density=0.0986,
                  bending_stiffness=207e9 * np.pi * 4e-3**4 / 64)
    with pytest.warns(UserWarning, match="outside the validated range"):
        PreparedStrings([rod], 48000)


def test_release_time_falls_with_force_and_matches_published_range():
    z = LOAD["gut_a3"].impedance
    assert 1.2e-3 < FINGER.release_time(5.0, z) < 6.1e-3      # harp, Chadefaux 2012
    assert 0.3e-3 < NAIL.release_time(2.5, LOAD["nylon_g3"].impedance) < 0.8e-3
    for profile in (FINGER, NAIL, PICK):
        t = [profile.release_time(f, z) for f in (0.5, 2.0, 8.0)]
        assert t[0] > t[1] > t[2]


VIOLIN = [LOAD[k] for k in ("violin_g3", "violin_d4", "violin_a4", "violin_e5")]


def test_violin_strings_follow_published_stretch_and_bandwidth():
    """Jansson, table 4.9: cents of partial 10 and bandwidth (Hz) of partial 10."""
    for s, cents_10, width in zip(VIOLIN, (19, 17, 1, 4), (8.3, 13.1, 2.3, 1.5)):
        f = float(s.partial_frequency(10))
        assert 1200 * np.log2(f / (10 * s.f0)) == pytest.approx(cents_10, abs=0.5)
        assert f * float(s.loss_factor(f)) == pytest.approx(width, rel=0.25)


def test_violin_body_is_passive_and_in_a_plausible_range():
    body = violin_like_body(4)
    f = np.geomspace(100, 20000, 4000)
    for port in range(8):
        assert np.min(body.admittance(f, 48000, port, port).real) > 0
    bowing = 20 * np.log10(np.abs(body.admittance(f[(f > 200) & (f < 5000)], 48000, 3, 3)))
    assert -60 < np.min(bowing) and np.max(bowing) < -5


@pytest.mark.parametrize("string,semitones", [(0, 0), (1, 0), (2, 0), (3, 0), (0, 7), (1, 4),
                                              (2, 5), (3, 3), (3, 7)])
def test_violin_notes_on_the_body_are_stable_and_in_tune(string, semitones):
    strings = list(VIOLIN)
    s = strings[string]
    strings[string] = s = s.stopped(s.f0 * 2 ** (semitones / 12), by="finger")
    sim = StringSimulator(PreparedStrings(strings, 48000, violin_like_body(4)))
    events = [Damp(0.0, i, 3.0) for i in range(4) if i != string]
    _, force = sim.render(60000, events + [Pluck(0.0, string, 0.05, angle=1.22)])
    assert np.all(np.isfinite(force)) and sim.counters[0] == 0
    # The body really shifts the pitch a little, most near its own resonances.
    assert abs(cents(partial_frequency(force[9600:38400], 48000, s.f0), s.f0)) < 12
