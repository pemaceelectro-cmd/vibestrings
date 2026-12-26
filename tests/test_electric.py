"""T16: magnetic and piezo pickups, circuit, solid neck, and no action of the pickups on the strings."""
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from vibestrings.electric.circuit import Circuit, Electronics, piezo_voltage, response
from vibestrings.electric.instruments import ELECTRIC, SPLIT_COIL, humbucker, single
from vibestrings.electric.pickups import SINGLE_COIL_FIELD, MagneticPickup, transduce
from vibestrings.exciters.pluck import PICK, Damp, Pluck
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.model.definitions import load_string
from vibestrings.resonators.modal_body import solid_body

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python/tools"))
import pluck_midi  # noqa: E402

FS = 96000
STRING = {k: load_string(ROOT / f"presets/strings/{k}.string.json")
          for e in ELECTRIC.values() for k in e.strings}


def play(pickups, names=("wound_steel_e2",), events=(Pluck(0.0, 0, 0.05, 0.0, PICK),), seconds=0.5, position=0.13,
         block=512, fs=FS, strings=None, **kw):
    strings = strings or [STRING[k] for k in names]
    sim = StringSimulator(PreparedStrings(strings, fs, None, position, pickups=pickups, **kw))
    pressure, force = sim.render(int(seconds * fs), events, block)
    return sim, pressure, force


def partials(x, string, count, fs=FS, skip=0.1):
    x = x[int(skip * fs):]
    t = np.arange(len(x)) / fs
    w = np.hanning(len(x))
    f = string.partial_frequency(np.arange(1, count + 1))
    return np.array([abs(np.dot(x * w, np.exp(-2j * np.pi * g * t))) for g in f]) / w.sum() * 2


# --- the string seen by the pickup -------------------------------------------------

def test_response_to_the_place_of_the_pickup():
    """Partial n is heard as sin(n pi x / L), times the mean over the aperture.

    Stiffness is lumped at the nut, so on the line n is f_n / f_1, a little more than n.
    """
    s = STRING["wound_steel_e2"]
    places = (0.05, 0.13 * s.length, 0.16, s.length / 4)      # one on the pick, two on its far side
    sim, *_ = play([single(str(x), x, side=0.0) for x in places],         # too soft to distort
                   events=(Pluck(0.0, 0, 0.005, 0.0, PICK),))
    level = np.array([partials(e, s, 10) for e in sim.emf])
    n = s.partial_frequency(np.arange(1, 11)) / s.f0

    def expected(x):
        window = np.sinc(n * 0.02 / s.length) / (1 - (n * 0.02 / s.length) ** 2)
        return np.abs(np.sin(n * np.pi * x / s.length)) * window
    for i in (1, 2, 3):
        a, b = expected(places[i]), expected(places[0])
        use = b > 0.1
        assert use.sum() >= 8
        assert level[i][use] / level[0][use] * b[use] == pytest.approx(a[use], abs=0.005)
    assert np.all(level[3][[3, 7]] < 0.05 * level[3].max())        # nodes at a quarter of the string


def test_pickups_do_not_act_on_the_strings():
    """No magnetic feedback: the same motion, bit for bit, with any pickup on the same grid."""
    near = single("a", 0.16)
    _, _, a = play([near])
    _, _, b = play([near, replace(near, distance=1e-3, polarity=-1), humbucker("h", 0.05)])
    assert np.array_equal(a, b)


def test_flux_law_is_the_derivative_of_the_flux():
    x = np.linspace(1e-3, 12e-3, 50)
    d = 1e-7
    slope = (SINGLE_COIL_FIELD.flux(x + d) - SINGLE_COIL_FIELD.flux(x - d)) / (2 * d)
    assert SINGLE_COIL_FIELD.slope(x) == pytest.approx(slope, rel=1e-5)
    # Whole range of flux of the published curve of this pickup: millivolt seconds.
    assert 0.2e-3 < SINGLE_COIL_FIELD.flux(3e-3) - SINGLE_COIL_FIELD.flux(8e-3) < 5e-3


def moved(axis, amplitude, side=0.0, distance=4e-3, f=100.0, fs=FS):
    t = np.arange(fs) / fs
    velocity = np.zeros((1, 2, fs))
    velocity[0, axis] = 2 * np.pi * f * amplitude * np.cos(2 * np.pi * f * t)
    c = SINGLE_COIL_FIELD
    emf = np.zeros((1, fs))
    transduce(velocity, np.zeros(1, np.int64), np.array([[c.strength, c.length, c.radius**2, distance, side]]),
              np.zeros((1, 2)), fs, emf)
    spectrum = np.abs(np.fft.rfft(emf[0, fs // 2:])) / (fs // 4)
    return spectrum[[50, 100, 150]]               # partials 1 to 3 of 100 Hz


def test_distortion_grows_with_the_motion_and_near_the_pole():
    def ratio(*a, **k):
        h = moved(0, *a, **k)
        return h[1] / h[0]
    assert ratio(0.1e-3) < ratio(0.5e-3) < ratio(2e-3)
    assert ratio(1e-3, distance=3e-3) > 1.5 * ratio(1e-3, distance=8e-3)
    assert moved(0, 1e-5)[0] == pytest.approx(2 * np.pi * 100 * 1e-5 * -SINGLE_COIL_FIELD.slope(4e-3), rel=0.01)


def test_motion_along_the_plate_is_weak_and_doubled():
    """Horton and Moore: much weaker than towards the pole, and at twice the frequency when centred."""
    across, along = moved(0, 1e-3), moved(1, 1e-3)
    assert along[1] > 20 * along[0]
    assert along[1] < 0.5 * across[0]
    assert moved(1, 1e-3, side=1e-3)[0] > 5 * along[0]          # beside the pole the string is heard


def test_two_coils_add_and_filter():
    s = STRING["wound_steel_e2"]
    two = MagneticPickup("two", (0.05, 0.068), side=0.0)
    sim, *_ = play([two, single("a", 0.05, side=0.0), single("b", 0.068, side=0.0),
                    single("c", 0.05, side=0.0, polarity=-1)])
    assert sim.emf[0] == pytest.approx(sim.emf[1] + sim.emf[2], abs=1e-15)
    assert np.array_equal(sim.emf[3], -sim.emf[1])
    assert s.length > 0.068


def test_split_coil_hears_each_string_once():
    e = ELECTRIC["split-bass"]
    prepared = PreparedStrings([STRING[k] for k in e.strings], 48000, None, 0.2, pickups=(SPLIT_COIL,))
    assert list(prepared.read_string) == [0, 1, 2, 3]


def test_a_coil_beyond_the_stop_is_silent():
    s = STRING["electric_e4"].stopped(STRING["electric_e4"].f0 * 2 ** (21 / 12))
    sim, *_ = play([single("bridge", 0.041), single("far", 0.2)], strings=[s], position=0.4, seconds=0.05)
    assert s.length < 0.2 and sim.emf[0].any() and not sim.emf[1].any()


def test_block_size_does_not_matter():
    e = ELECTRIC["single-coils"]
    events = (Pluck(0.0, 0, 2.0, 0.7, PICK), Damp(0.05, 0, 3.0))
    a, b = (play(e.pickups, events=events, seconds=0.1, block=n)[0].emf for n in (512, 37))
    assert np.array_equal(a, b)
    whole = Electronics(e.pickups, e.circuit, FS).process(a)
    unit = Electronics(e.pickups, e.circuit, FS)
    assert np.array_equal(whole, np.concatenate([unit.process(a[:, i:i + 41]) for i in range(0, a.shape[1], 41)]))


# --- circuit ----------------------------------------------------------------------

def test_resonance_of_a_loaded_single_coil():
    """2.2 H with 470 pF and 200 kohm: a peak measured at about 4.5 kHz (Pickup Measuring Techniques)."""
    p = single("a", 0.04)
    c = Circuit(volume_pot=250e3, tone_pot=1e12, amplifier=1e6)         # 250 k and 1 M in parallel: 200 k
    f = np.geomspace(500, 20000, 4000)
    g = np.abs(response((p,), c, f)[:, 0])
    assert f[np.argmax(g)] == pytest.approx(4500, rel=0.08)
    assert 2 < 20 * np.log10(g.max() / g[0]) < 15


@pytest.mark.parametrize("name", list(ELECTRIC))
def test_circuit_in_time_follows_its_response(name):
    e = ELECTRIC[name]
    for selected in e.positions.values():
        circuit = e.circuit.turned(selected=selected, volume=0.7, tone=0.4)
        for f in (200.0, 3000.0):
            t = np.arange(FS // 4) / FS
            u = np.zeros((len(e.pickups), len(t)))
            u[selected.index(True)] = np.sin(2 * np.pi * f * t)
            y = Electronics(e.pickups, circuit, FS).process(u)[-9600:]
            got = 2 * abs(np.dot(y, np.exp(-2j * np.pi * f * t[-9600:]))) / 9600
            assert got == pytest.approx(abs(response(e.pickups, circuit, f)[0, selected.index(True)]), rel=0.01)


def test_controls():
    e = ELECTRIC["single-coils"]
    f = np.array([200.0, 4000.0])

    def gain(**k):
        return np.abs(response(e.pickups, e.circuit.turned(**k), f)[:, 2])
    full = gain()
    assert gain(volume=0.0)[0] < 1e-3 * full[0]
    assert np.all(np.diff([gain(volume=v)[0] for v in (0, 0.3, 0.6, 1)]) > 0)
    dark = gain(tone=0.0)
    assert dark[1] < 0.1 * full[1] and dark[0] > 0.8 * full[0]
    assert np.abs(response(e.pickups, e.circuit, f)[:, 0]).max() < 1e-12           # not selected
    blend = ELECTRIC["two-coil-bass"]
    low = np.abs(response(blend.pickups, blend.circuit.turned(levels=(0.3, 1.0)), 100.0)[0])
    assert low[0] < 0.2 * low[1]
    for bad in (dict(volume=1.2), dict(selected=(False,) * 3), dict(levels=(1, 1, 1))):
        with pytest.raises(ValueError):
            e.circuit.turned(**bad)


def test_circuit_is_passive_and_controls_move_without_a_jump():
    e = ELECTRIC["humbuckers"]
    unit = Electronics(e.pickups, e.circuit, FS)
    assert np.max(np.abs(np.linalg.eigvals(unit.ad))) < 1
    t = np.arange(FS // 10) / FS
    u = np.array([np.sin(2 * np.pi * 110 * t), np.zeros(len(t))])
    a = unit.process(u[:, :5000])
    unit.set(e.circuit.turned(volume=0.5, tone=0.2))
    b = unit.process(u[:, 5000:])
    steps = np.abs(np.diff(np.r_[a[-10:], b]))
    assert np.max(steps) < 0.02 and np.max(np.abs(b)) < 1.5       # a sine of 1 V at 110 Hz: 0.007 per sample
    settled = Electronics(e.pickups, unit.circuit, FS).process(u)
    assert b[-1000:] == pytest.approx(settled[-1000:], abs=1e-6)


def test_piezo_blocks_the_static_force():
    y = piezo_voltage(np.ones(FS), FS)
    assert y[0] == pytest.approx(0.05, rel=0.01) and abs(y[-1]) < 1e-9
    t = np.arange(FS) / FS
    assert np.max(piezo_voltage(np.sin(2 * np.pi * 1000 * t), FS)[FS // 2:]) == pytest.approx(0.05, rel=0.01)


# --- instruments ------------------------------------------------------------------

def test_neck_takes_energy_where_it_moves():
    """Conductance as published, passive, smaller in the plane, and a dead spot on the G string of the bass."""
    f = np.linspace(30, 1000, 8000)
    for kind, scale in (("guitar", 0.648), ("bass", 0.864)):
        lengths = scale * 2.0 ** (-np.arange(0, 20) / 12)
        body = solid_body(kind, lengths)
        y = np.array([body.admittance(f, FS, 2 * i, 2 * i).real for i in range(len(lengths))])
        assert np.min(y) > 0 and 0.025 < y.max() < 0.036
        assert np.max(body.admittance(f, FS, 1, 1).real) < 0.2 * y.max()
        assert np.all(body.radiation == 0)

    def decay(semitones):
        s = STRING["bass_g2"].stopped(STRING["bass_g2"].f0 * 2 ** (semitones / 12))
        sim = StringSimulator(PreparedStrings([s], 48000, solid_body("bass", [s.length]), 0.12 / s.length,
                                              pickups=ELECTRIC["two-coil-bass"].pickups))
        sim.render(84000, [Pluck(0.0, 0, 1.0, 0.0, PICK)])
        early, late = (np.mean(sim.emf[1, a:a + 12000] ** 2) for a in (4800, 72000))
        return 10 * np.log10(early / late)
    # C#3, near the second bending of the neck (140 Hz), against notes on both sides.
    assert decay(6) > 2 * max(decay(3), decay(10))


@pytest.mark.parametrize("name", list(ELECTRIC))
def test_midi_file_on_electric_instruments(tmp_path, name):
    p = pluck_midi.INSTRUMENTS[name]
    note = p.tuning[0] + 3
    body = bytes([0, 0x90, note, 90, 48, 0x80, note, 0, 0, 0xFF, 0x2F, 0])
    path = tmp_path / "a.mid"
    path.write_bytes(b"MThd\x00\x00\x00\x06\x00\x00\x00\x01\x00\x60" + b"MTrk" + len(body).to_bytes(4, "big") + body)
    out, notes = pluck_midi.perform(path, name)
    quiet, _ = pluck_midi.perform(path, name, controls={"volume": 0.4})
    assert len(notes) == 1 and np.all(np.isfinite(out)) and 0.02 < np.max(np.abs(out)) < 5      # volts
    assert np.max(np.abs(quiet)) < 0.4 * np.max(np.abs(out))
