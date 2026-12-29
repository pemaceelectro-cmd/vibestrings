"""Hammer contact (T07), unison strings, soundboard, dampers and tuning of the piano."""
import sys
from pathlib import Path

import numpy as np
import pytest

from vibestrings.calibration.pitch import cents, partial_frequency, unison_offsets
from vibestrings.dsp.string_kernel import SOLVER_STEPS, axial_step, solve_hammer
from vibestrings.exciters.action_noise import PIANO, ActionNoise
from vibestrings.exciters.hammer import Hammer, Strike
from vibestrings.exciters.pluck import Damp, Pluck
from vibestrings.instruments import grand_piano
from vibestrings.instruments.simulator import AxialWaves, PreparedStrings, Sideways, StringSimulator
from vibestrings.model import piano
from vibestrings.resonators.modal_body import Soundboard, piano_like_body, radiated, unvoiced_piano_body

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python/tools"))
import piano_midi  # noqa: E402

FS = 96000


def simulator(number, fs=FS, body=False, detune=0.5, **kw):
    key = piano.make_key(number, detune=detune)
    count = len(key.strings)
    kw.setdefault("tension_variation", False)
    prepared = PreparedStrings(key.strings, fs, piano_like_body([number] * count) if body else None,
                               key.strike, **kw)
    return key, StringSimulator(prepared)


def contact(number, speed, fs=FS, seconds=0.012, **change):
    """(force of the hammer, its speed) at each sample, rigid support."""
    key, sim = simulator(number, fs)
    hammer = Hammer(**{**key.hammer.__dict__, **change})
    events = [Strike(0.0, tuple(range(len(key.strings))), speed, hammer)]
    force, velocity = [], []
    for i in range(int(seconds * fs)):
        sim.render(1, events if i == 0 else ())
        force.append(sim.hammer_f[0])
        velocity.append(sim.hammer_v[0])
    assert sim.counters[0] == 0
    return np.array(force), np.array(velocity)


def last_contact(force, fs=FS):
    return 1e3 * (np.flatnonzero(force)[-1] + 1) / fs


# --- hammer --------------------------------------------------------------------

def test_published_strings_are_in_the_scale():
    """Tension from length, mass and pitch, against the published table (N)."""
    for key, tension in {7: 1781, 16: 865, 33: 774, 53: 684, 71: 587}.items():
        got = piano.make_key(key, detune=0.0).strings[0]
        assert got.length == pytest.approx(piano.MEASURED[key][0], rel=1e-6)
        assert got.tension == pytest.approx(tension, rel=0.02)


@pytest.mark.parametrize("key,low,high", [(1, 2.0, 5.5), (16, 2.5, 4.5), (40, 1.7, 2.6), (85, 0.2, 1.0)])
def test_contact_time_from_bass_to_treble(key, low, high):
    """About 4 ms in the bass, less than 1 ms at the top (Askenfelt and Jansson)."""
    assert low < last_contact(contact(key, 1.5)[0]) < high


def test_contact_is_shorter_when_played_louder():
    """C4: about 20 % around the duration at mezzo forte (Askenfelt and Jansson)."""
    soft, medium, loud = (last_contact(contact(40, v)[0]) for v in (0.5, 1.5, 4.0))
    assert 1.05 < soft / medium < 1.35 and 0.75 < loud / medium < 0.97


def test_hammer_momentum_and_energy():
    """The impulse is the change of momentum, and the felt never gives energy."""
    key = piano.make_key(40)
    force, v = contact(40, 2.0)
    impulse = np.sum(0.5 * (force + np.r_[0.0, force[:-1]])) / FS
    assert impulse == pytest.approx(key.hammer.mass * (2.0 - v[-1]), rel=1e-9)
    assert -2.0 < v[-1] < 0.0
    assert np.all(force >= 0.0)


def test_felt_damping_takes_energy():
    keep, lose = (contact(64, 2.0, damping=h)[1][-1] for h in (0.0, 0.3))
    assert abs(lose) < abs(keep) < 2.0


def test_strike_energy_goes_to_the_strings():
    """Elastic felt, rigid support, two rates: what the hammer loses is found in the waves."""
    key, sim = simulator(40)
    hammer = Hammer(key.hammer.mass, key.hammer.stiffness, key.hammer.exponent, 0.0)
    sim.render(int(0.0035 * FS), [Strike(0.0, (0, 1, 2), 2.0, hammer)])
    assert not sim.hammer_on[0]
    lost = 0.5 * hammer.mass * (2.0**2 - sim.hammer_v[0] ** 2)
    # Power through the bridge plane over one period: Z a^2 for each string.
    period = int(sim.p.period[0])
    energy = 0.0
    for _ in range(period):
        sim.render(1)
        p = sim.pos[0] - 1
        for s in range(3):
            a = sim.r1[2 * s, (p - sim.p.dist[s]) % sim.r1.shape[1]]
            energy += sim.p.z0[s] * a * a / FS
    assert energy == pytest.approx(lost, rel=0.05)


def test_solver_on_random_cases():
    rng, force = np.random.default_rng(1), np.empty(3)
    for _ in range(5000):
        p = rng.uniform(2, 3.2)
        k = 10 ** rng.uniform(0.5, 2.5) / piano.REFERENCE**p       # 3 to 300 N at 0.5 mm
        h, n = rng.uniform(0, 0.5), int(rng.integers(1, 4))
        ext, u = rng.uniform(-1e-4, 8e-4, 3), rng.uniform(-3, 3, 3)
        back, mobility = rng.uniform(-3, 3, 3), rng.uniform(0.02, 0.5, 3)
        speed, pushed, mass = rng.uniform(-5, 6), rng.uniform(0, 100), rng.uniform(3e-3, 15e-3)
        half = 0.5 / FS
        v, steps = solve_hammer(speed, pushed, ext, u, back, mobility, n, half, 1 / mass, k, p, h, force)
        assert steps <= SOLVER_STEPS
        assert np.all(force[:n] >= 0) and np.isfinite(v)
        assert v == pytest.approx(speed - half / mass * (pushed + force[:n].sum()), abs=1e-10)


def test_strings_struck_twice_and_bad_calls():
    key, sim = simulator(40, body=True)
    all_ = (0, 1, 2)
    x, _ = sim.render(FS // 2, [Strike(t, all_, 4.0, key.hammer) for t in (0.0, 0.0005, 0.1, 0.2, 0.3)])
    assert np.all(np.isfinite(x)) and sim.counters[0] == 0
    with pytest.raises(ValueError):
        sim.render(100, [Strike(0.0, all_, 1.0, key.hammer), Pluck(0.0002, 1, 1.0)])
    for bad in (lambda: Strike(0.0, (0, 0), 1.0, key.hammer), lambda: Strike(0.0, (), 1.0, key.hammer),
                lambda: Strike(0.0, (0,), 0.0, key.hammer), lambda: Hammer(0.0, 1e9, 2.5),
                lambda: Damp(0.0, 0, 0.0, 1.5), lambda: piano.make_key(89)):
        with pytest.raises(ValueError):
            bad()


def test_brighter_when_louder():
    def centroid(speed):
        key, sim = simulator(40, body=True)
        x, _ = sim.render(FS, [Strike(0.0, (0, 1, 2), speed, key.hammer)])
        power, f = np.abs(np.fft.rfft(x)) ** 2, np.fft.rfftfreq(len(x), 1 / FS)
        return np.sum(f * power) / np.sum(power)
    a, b, c = (centroid(v) for v in (0.5, 1.5, 4.0))
    assert a < b < c


# --- strings on the soundboard ---------------------------------------------------

def test_block_size_and_matrix_solution():
    """Same sound for every block size (exact), and for the two ways to solve the bridge."""
    key = piano.make_key(45)
    body = piano_like_body([45] * 3)
    out = []
    for matrix, block in ((False, 512), (False, 37), (True, 512), (True, 1)):
        sim = StringSimulator(PreparedStrings(key.strings, FS, body, key.strike, matrix=matrix))
        out.append(sim.render(6000, [Strike(0.001, (0, 1, 2), 2.0, key.hammer, 0.1)], block=block)[0])
    assert np.array_equal(out[0], out[1]) and np.array_equal(out[2], out[3])
    assert np.max(np.abs(out[0] - out[2])) < 1e-9 * np.max(np.abs(out[0]))


def test_soundboard_is_passive_with_the_wanted_mobility():
    f = np.linspace(100, 1000, 4000)
    keys = np.arange(1, 30, 4)
    body = piano_like_body(keys)
    y = np.array([body.admittance(f, FS, 2 * i, 2 * i).real for i in range(len(keys))])
    assert np.min(y) > 0
    low, high = np.mean(y[:, f < 300]), np.mean(y[:, f > 700])
    assert 4e-4 < low < 1.3e-3 and 1e-4 < high < 0.6 * low
    assert np.all(body.ports[:, 1::2] == 0)


def test_the_two_microphones_hear_the_board_differently(three_keys):
    """Same energy on both sides, little correlation, and their mean is the mono sound."""
    press = [piano_midi.Press(0.0, 1.0, 52, 1.5)]
    x = three_keys.render(press, (), 0.6, stereo=True)
    assert x.shape == (int(0.6 * three_keys.fs), 2)
    assert x.mean(axis=1) == pytest.approx(three_keys.render(press, (), 0.6), abs=1e-12)
    left, right = np.sqrt(np.mean(x**2, axis=0))
    assert 0.5 < left / right < 2 and abs(np.corrcoef(x.T)[0, 1]) < 0.85      # recorded notes: -0.8 to 0.7


def test_the_attack_has_no_thump_under_the_note(three_keys):
    """C4: little energy under the note in the first 40 ms (18 to 23 dB below the whole on recorded notes near it)."""
    fs = three_keys.fs
    x = three_keys.render([piano_midi.Press(0.0, 1.0, 40, 1.5)], (), 0.04, stereo=True)
    power, f = np.sum(np.abs(np.fft.rfft(x, fs, axis=0)) ** 2, axis=1), np.arange(fs // 2 + 1)
    assert 10 * np.log10(power[f < 0.7 * 261.6].sum() / power.sum()) < -9


@pytest.mark.parametrize("number", [4, 16, 30, 40, 52, 64, 76])
def test_struck_notes_are_in_tune(number):
    """Mean of the audible low partials, against the stretched scale (T02 on the soundboard)."""
    key = piano.make_key(number)
    count = len(key.strings)
    body = piano_like_body([number] * count)
    offsets = unison_offsets(key.strings, [range(count)], body, FS)
    sim = StringSimulator(PreparedStrings(key.strings, FS, body, key.strike, tuning_cents=offsets))
    x, _ = sim.render(int(1.5 * FS), [Strike(0.0, tuple(range(count)), 1.0, key.hammer)])
    middle = piano._string(number, piano.frequency(number) * 2 ** (piano.stretch()[number - 1] / 1200))
    wanted = [f for f in middle.partial_frequency(np.arange(1, 6)) if f < 9000]
    error = [cents(partial_frequency(x[2000:], FS, f, 25), f) for f in wanted]
    assert abs(np.mean(error)) < 2.5


def test_stretch_grows_towards_the_ends():
    curve = piano.stretch()
    assert curve[48] == 0 and curve[0] < -1 and 5 < curve[75] < 40
    assert np.all(np.diff(curve[48:]) > 0)


def test_unison_strings_give_two_decays():
    """Three strings push the bridge together, then drift apart: fast decay, then a slow one (Weinreich)."""
    key, sim = simulator(40, body=True, detune=0.5)
    x, _ = sim.render(int(6 * FS), [Strike(0.0, (0, 1, 2), 1.5, key.hammer, 0.1)])
    level = [20 * np.log10(np.sqrt(np.mean(x[int(t * FS):int((t + 0.4) * FS)] ** 2))) for t in (0.05, 0.8, 3.0, 5.0)]
    early, late = (level[0] - level[1]) / 0.75, (level[2] - level[3]) / 2.0
    assert early > 1.5 * late > 0


def test_a_silent_string_answers_through_the_soundboard():
    """T08: C4 struck, C5 free rings; with its damper down it does not."""
    low, high = piano.make_key(40), piano.make_key(52)
    strings = low.strings + high.strings[:1]
    prepared = PreparedStrings(strings, FS, piano_like_body([40] * 3 + [52]), low.strike)
    size = {}
    for damped in (False, True):
        sim = StringSimulator(prepared)
        damp = [Damp(0.0, 3, 0.0, 0.1)] if damped else []
        sim.render(int(1.5 * FS), damp + [Strike(0.05, (0, 1, 2), 3.0, low.hammer)]
                   + [Damp(0.5, s, 0.0, 0.1) for s in range(3)])
        size[damped] = np.sqrt(np.mean(sim.r1[6] ** 2))
    assert size[False] > 30 * size[True] and size[False] > 0


# --- two rates, strings at rest ---------------------------------------------------

def two_rates(number, fs=48000, fast=True, **kw):
    key = piano.make_key(number)
    count = len(key.strings)
    body = piano_like_body([number] * count)
    offsets = unison_offsets(key.strings, [range(count)], body, fs, first_fast=0 if fast else None)
    return key, PreparedStrings(key.strings, fs, body, key.strike, tuning_cents=offsets,
                                fast=count if fast else 0, **kw)


def test_strings_at_twice_the_rate_of_the_body():
    """Same note as with everything at the high rate: level and first partials, before the unisons beat."""
    out = []
    for fs, fast in ((48000, True), (96000, False)):
        key, prepared = two_rates(69, fs, fast)
        x, _ = StringSimulator(prepared).render(fs, [Strike(0.0, (0, 1, 2), 1.5, key.hammer)])
        pitch = [partial_frequency(x[fs // 50:fs * 3 // 10], fs, f, 25) for f in key.strings[1].partial_frequency(np.arange(1, 5))]
        out.append((10 * np.log10(np.mean(x**2)), np.array(pitch)))
    assert abs(out[0][0] - out[1][0]) < 0.5
    assert np.max(np.abs(cents(out[0][1], out[1][1]))) < 0.1


@pytest.mark.parametrize("matrix", [False, True])
def test_two_rates_do_not_create_energy(matrix):
    """Work given by the strings, summed over their two steps, is the work done on the body."""
    key, prepared = two_rates(76, matrix=matrix, tension_variation=False)
    sim = StringSimulator(prepared)
    sim.render(480, [Strike(0.0, (0, 1, 2), 3.0, key.hammer)])
    size, given, received = sim.r1.shape[1], 0.0, 0.0
    for _ in range(400):
        _, force = sim.render(1)
        for s in range(3):
            total, v = 0.0, []
            for p in (2 * sim.pos[0] - 2, 2 * sim.pos[0] - 1):
                a, b = sim.r1[2 * s, (p - prepared.dist[s]) % size], sim.l1[2 * s, p % size]
                given += 0.5 * prepared.z0[s] * (a * a - b * b)
                total += prepared.z0[s] * (a - b)
                v.append(a + b)
            assert v[0] == pytest.approx(v[1], abs=1e-12)         # one bridge velocity for both
            received += 0.5 * total * v[0]
    assert given == pytest.approx(received, rel=1e-9) and given > 0
    x, _ = sim.render(48000 * 4)
    assert np.max(np.abs(x[-4800:])) < 0.05 * np.max(np.abs(x[:4800])) and sim.counters[0] == 0


def test_two_rates_and_rest_do_not_depend_on_block_size():
    low, high = piano.make_key(40), piano.make_key(76)
    prepared = PreparedStrings(low.strings + high.strings, 48000, piano_like_body([40] * 3 + [76] * 3), low.strike,
                               fast=3, planar=True)
    events = ([Strike(0.0, (0, 1, 2), 2.0, low.hammer), Strike(0.01, (3, 4, 5), 2.0, high.hammer)]
              + [Damp(0.05, s, 0.0, 0.3) for s in range(6)])
    a, b = (StringSimulator(prepared).render(12000, events, block=n)[0] for n in (512, 37))
    assert np.array_equal(a, b)


def test_a_damped_string_rests_then_plays_again():
    key, prepared = two_rates(40, fast=False, planar=True)
    all_ = (0, 1, 2)
    damp = [Damp(0.1, s, 0.0, 0.1) for s in all_]
    sim = StringSimulator(prepared)
    x, _ = sim.render(48000, [Strike(0.0, all_, 2.0, key.hammer)] + damp)
    assert np.all(sim.resting == 1) and not sim.r1.any()
    # Compared with strings that are always computed: only what is 60 dB lower may change.
    sim_all = StringSimulator(prepared)
    sim_all._rest_later = lambda s: None
    y, _ = sim_all.render(48000, [Strike(0.0, all_, 2.0, key.hammer)] + damp)
    assert np.max(np.abs(x - y)) < 1e-3 * np.max(np.abs(y))
    again, always = (s.render(24000, [Strike(0.0, all_, 2.0, key.hammer)])[0] for s in (sim, sim_all))
    assert np.all(sim.resting == 0)
    assert np.max(np.abs(again - always)) < 1e-3 * np.max(np.abs(always))


def test_bad_calls_with_two_rates_and_one_axis():
    low, high = piano.make_key(40), piano.make_key(76)
    prepared = PreparedStrings(low.strings + high.strings, 48000, piano_like_body([40] * 3 + [76] * 3), low.strike,
                               fast=3, planar=True)
    for event in (Strike(0.0, (2, 3), 1.0, low.hammer), Strike(0.0, (0,), 1.0, low.hammer, 0.1)):
        with pytest.raises(ValueError):
            StringSimulator(prepared).render(10, [event])


# --- the instrument ---------------------------------------------------------------

@pytest.fixture(scope="module")
def three_keys():
    return piano_midi.Piano((28, 40), (52,))


def tail(three_keys, pedals, end=0.4):
    x = three_keys.render([piano_midi.Press(0.05, end, 40, 2.0)], pedals, 1.5)
    return np.sqrt(np.mean(x[int(1.2 * three_keys.fs):] ** 2)) / np.max(np.abs(x))


def test_dampers_and_pedals(three_keys):
    dry = tail(three_keys, ())
    assert dry < 1e-3
    assert tail(three_keys, [(0.2, piano_midi.SUSTAIN, 127)]) > 10 * dry
    assert tail(three_keys, [(0.2, piano_midi.SOSTENUTO, 127)]) > 10 * dry       # key held: kept
    assert tail(three_keys, [(0.0, piano_midi.SOSTENUTO, 127)]) < 3 * dry        # pressed after
    assert tail(three_keys, [(0.2, piano_midi.SUSTAIN, 127), (0.6, piano_midi.SUSTAIN, 0)]) < max(3 * dry, 1e-5)      # -100 dB: nothing


def test_una_corda_strikes_two_strings(three_keys):
    press = [piano_midi.Press(0.0, 1.0, 40, 1.0)]
    for value, count in ((0, 3), (127, 2)):
        events = three_keys.events(press, [(0.0, piano_midi.UNA_CORDA, value)])
        assert [len(e.strings) for e in events if isinstance(e, Strike)] == [count]


def test_midi_file_with_pedal(tmp_path):
    def number(n):
        return bytes([n >> 7 | 128, n & 127]) if n > 127 else bytes([n])
    body = (number(0) + b"\x90\x3c\x40" + number(48) + b"\xb0\x40\x7f" + number(48) + b"\x80\x3c\x00"
            + number(96) + b"\xb0\x40\x00" + b"\x00\xff\x2f\x00")
    path = tmp_path / "a.mid"
    path.write_bytes(b"MThd\x00\x00\x00\x06\x00\x00\x00\x01\x00\x60" + b"MTrk" + len(body).to_bytes(4, "big") + body)
    presses, pedals = piano_midi.load(path)
    assert [(p.key, round(p.end - p.start, 6)) for p in presses] == [(40, 0.5)]
    assert [(round(t, 3), c, v) for t, c, v in pedals] == [(0.27, 64, 127), (1.02, 64, 0)]


def test_waves_along_a_string_carry_its_stretch():
    """Slow, uniform vibration: the tension at the bridge is EA times half the mean squared slope."""
    half, cells, stiffness, speed = 400, 40, 2.0e5, 150.0
    history, state = np.zeros((1, 4 * half + 2)), [np.zeros((1, cells)), np.zeros(cells), np.zeros((1, cells)), np.zeros((1, cells))]
    out, n = [], 24 * half
    for i in range(n):
        wave = 0.5 * min(1.0, i / (8 * half)) * np.sin(np.pi * i / half)
        out.append(axial_step(0, wave, history, i % (2 * half + 1), half, cells,
                              stiffness / (2 * speed**2), 1.0, *state))
    # slope = 2 A sin(wt) cos(kx) / c, of mean square A^2 / c^2; then twice per period around it
    mean = np.mean(out[-4 * half:])
    assert mean == pytest.approx(stiffness / 2 * (0.5 / speed) ** 2, rel=0.03)
    spectrum = np.abs(np.fft.rfft(np.array(out[-8 * half:]) - mean))
    assert np.argmax(spectrum) == 8                      # four periods of the string in the window


def test_phantom_partials_grow_faster_than_the_note():
    key, fs = piano.make_key(13), 48000

    def phantom(speed, share, block=512):
        """Level of the sum of partials 9 and 10, dB, against the whole sound."""
        prepared = PreparedStrings(key.strings, fs, piano_like_body([13] * 2), key.strike, planar=True, matrix=True,
                                   axial=AxialWaves((0, 1), (share, share)) if share else None)
        sim = StringSimulator(prepared)
        x, _ = sim.render(int(1.2 * fs), [Strike(0.0, (0, 1), speed, key.hammer)], block=block)
        x = x[fs // 5:]
        s = key.strings[0]
        f = float(np.sum(s.partial_frequency(np.array([9, 10]))))
        level = np.abs(np.fft.rfft(x * np.blackman(len(x)), 4 * fs))
        near = level[int(4 * (f - 3)):int(4 * (f + 3))].max()
        return 20 * np.log10(near / level.max()), x

    soft, loud = phantom(0.6, 0.3)[0], phantom(3.0, 0.3)[0]
    assert loud > phantom(3.0, 0.0)[0] + 15
    assert loud > soft + 6
    assert np.array_equal(phantom(3.0, 0.3)[1], phantom(3.0, 0.3, block=37)[1])


def test_the_keys_make_the_measured_noise():
    noise = ActionNoise(48000)
    for row, middle in ((0, 6), (3, 53), (6, 85)):
        level = np.zeros(len(PIANO.per_band))
        for turn in range(60):
            spectrum = np.abs(np.fft.rfft(noise.blow("bottom", middle, turn)[:2400, 0], 48000)) ** 2 * 2 / 48000
            level += [spectrum[a:b].sum() / 60 for a, b in zip(PIANO.edges, PIANO.edges[1:])]
        assert 10 * np.log10(level) == pytest.approx(PIANO.bottom[row], abs=5)
    presses = [(0.1, 0.5, 30, 1.0), (0.6, 0.9, 30, 2.0)]
    x = noise.render(48000 * 2, presses)
    assert np.array_equal(x, noise.render(48000 * 2, presses))
    assert not x[:4800].any() and abs(np.corrcoef(x.T)[0, 1]) < 0.9
    assert noise.bottom_delay(0.4) > 0.01
    assert all(noise.bottom_delay(speed) >= 0 for speed in np.geomspace(0.1, 10, 50))       # the order never reverses (PATENTS.md, VS-P08)


def test_the_noise_of_the_keys_can_be_left_out(three_keys):
    press = [piano_midi.Press(0.05, 0.3, 40, 1.5)]
    with_noise, without = (three_keys.render(press, (), 0.6, noise=n) for n in (1.0, 0.0))
    late = slice(int(0.32 * piano_midi.FS), int(0.45 * piano_midi.FS))
    assert np.std(with_noise[late] - without[late]) > 0
    assert not np.any(with_noise[:2000] - without[:2000])


def test_the_board_gives_the_same_tone_from_key_to_key():
    """Pressure per newton at the first partial: within a few dB of the neighbours, where the plain board jumps by 10 dB."""
    keys = tuple(range(37, 85))
    f = np.array([piano.make_key(k).strings[0].f0 for k in keys])

    def spread(body):
        level = np.array([20 * np.log10(abs(radiated(body, x, 2 * i)[0])) for i, x in enumerate(f)])
        smooth = np.polyval(np.polyfit(np.arange(len(f)), level, 3), np.arange(len(f)))
        return np.std(level - smooth)

    assert spread(piano_like_body(keys)) < 4 < 0.7 * spread(unvoiced_piano_body(Soundboard(), keys)[1])


def test_treble_notes_fall_as_on_recorded_notes():
    """First quarter of a second, C5 and C6: 25 to 70 dB/s on the recorded notes, 12 before the bridge was made easier to move there."""
    for number in (52, 64):
        key, sim = simulator(number, body=True, detune=0.35)
        x, _ = sim.render(int(0.4 * FS), [Strike(0.0, (0, 1, 2), 1.5, key.hammer, 0.1)])
        level = [20 * np.log10(np.std(x[int(t * FS):int((t + 0.06) * FS)])) for t in (0.03, 0.26)]
        assert 15 < (level[0] - level[1]) / 0.23 < 60


@pytest.mark.parametrize("number,after_two,after_four", [(46, (-38, -18), (-46, -24)), (52, (-38, -20), (-48, -28)), (58, (-42, -22), (-52, -30))])
def test_held_notes_have_a_slow_end(number, after_two, after_four):
    """F#4, C5 and F#5, dB against the start: near -28 after 2 s and -37 after 4 s on the recorded notes, -44 and -57 without the vibration along the board
    and with the losses used before."""
    made = grand_piano.Piano({number}, ())
    x = made.render([grand_piano.Press(0.0, 9.0, number, 1.5)], seconds=4.4, noise=0)
    level = [20 * np.log10(np.std(x[int(t * made.fs):int((t + 0.25) * made.fs)])) for t in (0.0, 2.0, 4.0)]
    assert after_two[0] < level[1] - level[0] < after_two[1]
    assert after_four[0] < level[2] - level[0] < after_four[1]


def test_the_vibration_along_the_board_lasts_and_the_damper_stops_it():
    """It falls slower than what the three strings do together across the board, and only the first string of a key has it."""
    made = grand_piano.Piano({52}, ())
    assert made.prepared.string_axes.tolist() == [2, 1, 1]
    sim = StringSimulator(made.prepared)

    def waves():
        return np.abs(sim.r1[[0, 2, 4]].sum(0)).max(), np.abs(sim.r1[1]).max()

    sim.render(int(0.01 * made.fs), made.events([grand_piano.Press(0.0, 1.0, 52, 1.5)]))
    start = waves()
    sim.render(int(0.8 * made.fs))
    end = waves()
    assert end[1] / start[1] > 1.5 * end[0] / start[0] > 0
    sim.render(int(0.4 * made.fs), made.damper(0.0, 52, True))
    assert waves()[1] < 1e-2 * end[1]


def test_vibration_along_the_board_needs_a_bridge_that_only_moves_across():
    key = piano.make_key(40)
    with pytest.raises(ValueError, match="planar"):
        PreparedStrings(key.strings, 48000, piano_like_body([40] * 3), key.strike, sideways=Sideways((0,), 0.3, (1.0,)))
