"""Room reverb: geometry, decay, energy balance, stereo and stability."""
import numpy as np
import pytest
from scipy.signal import butter, sosfiltfilt

from vibestrings.acoustics import reverb_kernel
from vibestrings.acoustics.microphone import Microphone, diffuse_coherence, heading, stereo_pair
from vibestrings.acoustics.paths import image_sources
from vibestrings.acoustics.room_reverb import RoomReverb, place
from vibestrings.acoustics.scene import ROOMS, Room, air_energy_attenuation
from vibestrings.dsp import band_filter

FS = 48000


def impulse_response(reverb, seconds):
    x = np.zeros((len(reverb.positions), int(seconds * reverb.fs)))
    x[0, 0] = 1.0
    return reverb.render(x)


def band(x, low, high, fs=FS):
    return sosfiltfilt(butter(3, [low, high], "bandpass", fs=fs, output="sos"), x, axis=-1)


def stage_source(room, x=0.4):
    return [[x * room.width, 0.15 * room.length, 1.2]]


def test_air_absorption_against_iso_9613():
    """20 degrees C, 50 %: 4.66 dB/km at 1 kHz and 29 dB/km at 4 kHz (ISO 9613-1 tables)."""
    db_per_km = 1000 * 10 * np.log10(np.e) * air_energy_attenuation([1000.0, 4000.0], 20.0, 50.0)
    assert db_per_km == pytest.approx([4.66, 29.0], rel=0.03)


def test_image_sources():
    positions, classes, order = image_sources((1.0, 2.0, 1.5), (5.0, 7.0, 3.0))
    assert np.sum(order == 1) == 6 and np.sum(order == 2) == 18
    first = {tuple(p) for p in positions[order == 1]}
    assert first == {(-1, 2, 1.5), (9, 2, 1.5), (1, -2, 1.5), (1, 12, 1.5), (1, 2, -1.5), (1, 2, 4.5)}
    assert len(np.unique(positions, axis=0)) == 24


@pytest.mark.parametrize("fs", [44100, 48000, 96000])
def test_band_filter_fit(fs):
    gain = np.array([-0.5, -0.6, -0.8, -1.0, -1.4, -2.2, -4.5])
    coef = band_filter.design(gain, fs, limit_loop=True)
    assert np.max(np.abs(band_filter.response_db(coef, band_filter.BANDS, fs).sum(0) - gain)) < 0.2
    grid = np.linspace(0, fs / 2, 5000)
    assert band_filter.response_db(coef, grid, fs).sum(0).max() < 0


def test_feedback_matrix_is_orthogonal():
    matrix = np.eye(16)
    for row in matrix:
        reverb_kernel.mix_lines(row)
    assert np.allclose(matrix @ matrix.T, np.eye(16), atol=1e-14)


@pytest.mark.parametrize("fs", [44100, 48000, 96000])
@pytest.mark.parametrize("name", sorted(ROOMS))
def test_loop_gain_below_one(name, fs):
    """With an orthogonal matrix, this makes the network stable."""
    room = ROOMS[name]
    reverb = place(room, stage_source(room), fs=fs)
    grid = np.linspace(0, fs / 2, 4000)
    for line in range(16):
        assert band_filter.response_db(reverb.fdn_coef[:, :, line], grid, fs).sum(0).max() < 0
    assert len(set(reverb.fdn_delay)) == 16


@pytest.mark.parametrize("name", sorted(ROOMS))
def test_measured_decay_follows_the_room(name):
    room = ROOMS[name]
    reverb = place(room, stage_source(room))
    h = impulse_response(reverb, 1.4 * reverb.rt60.max() + 0.3)[0]
    for f, expected in zip(band_filter.BANDS, reverb.rt60):
        energy = np.cumsum(band(h, f / 2 ** 0.5, f * 2 ** 0.5)[::-1] ** 2)[::-1]
        level = 10 * np.log10(energy / energy[0] + 1e-30)
        a, b = np.argmax(level < -5), np.argmax(level < -35)
        measured = -60 / np.polyfit(np.arange(a, b) / FS, level[a:b], 1)[0]
        assert measured == pytest.approx(expected, rel=0.15), f


@pytest.mark.parametrize("name", sorted(ROOMS))
def test_tail_level_follows_the_diffuse_field(name):
    """Energy after the hand-over, against 4 pi c / V per second, 350 Hz to 2.8 kHz."""
    room = ROOMS[name]
    reverb = place(room, stage_source(room))
    t60 = reverb.mid_rt60
    h = band(impulse_response(reverb, t60 + 0.3), 350, 2800)
    t = np.arange(h.shape[1]) / FS
    window = (t > reverb.mixing_time + 0.08) & (t < 0.9 * t60)
    theory = reverb.field_energy * 10 ** (-6 * t / t60) / 3 * 2450 / (FS / 2)
    error = 10 * np.log10(np.sum(h[:, window] ** 2, axis=1) / np.sum(theory[window]))
    assert np.all(np.abs(error) < 2.5)


def test_direct_sound_distance_and_arrival():
    room = ROOMS["concert_hall"]
    mic = [Microphone((9.0, 20.0, 1.5), tuple(heading(0)), 1.0)] * 2
    level, arrival = [], []
    for distance in (3.0, 6.0):
        reverb = RoomReverb(room, [[9.0, 20.0 - distance, 1.5]], mic, FS, levels=(1, 0, 0))
        h = impulse_response(reverb, 0.05)[0]
        level.append(h.sum())
        arrival.append(h @ np.arange(len(h)) / h.sum() / FS * room.sound_speed)
    assert level == pytest.approx([1 / 3, 1 / 6], rel=1e-6)
    assert arrival == pytest.approx([3.0, 6.0], abs=1e-3)
    assert reverb.reported_latency_samples() == 0


def test_patterns_and_left_right():
    front, back = np.array([0, -1.0, 0]), np.array([0, 1.0, 0])
    for pattern, rear in ((1.0, 1.0), (0.5, 0.0), (0.0, -1.0)):
        mic = Microphone((0, 0, 0), tuple(heading(0)), pattern)
        assert mic.gain(front) == pytest.approx(1) and mic.gain(back) == pytest.approx(rear)
    room = ROOMS["chamber_hall"]
    for kind in ("XY", "ORTF", "NOS", "Blumlein"):
        for x, louder in ((0.15, 0), (0.85, 1)):
            reverb = place(room, stage_source(room, x), kind=kind, levels=(1, 0, 0))
            energy = np.sum(impulse_response(reverb, 0.1) ** 2, axis=1)
            assert energy[louder] > 1.5 * energy[1 - louder], kind


@pytest.mark.parametrize("kind", ["AB", "XY", "ORTF", "Blumlein"])
def test_tail_coherence_follows_the_pair(kind):
    room = ROOMS["church"]
    reverb = place(room, stage_source(room), kind=kind, levels=(0, 0, 1))
    pair = stereo_pair((7, 15, 1.5), kind)
    h = impulse_response(reverb, 3.0)[:, int(0.25 * FS):]
    h = h * 10 ** (3 * np.arange(h.shape[1]) / FS / reverb.mid_rt60)    # undo the decay
    # The model has two frequency regions only, so keep away from the crossover (91 Hz for AB).
    for low, high in ((25, 45) if kind == "AB" else (70, 110), (2000, 6000)):
        a, b = band(h, low, high)
        measured = np.sum(a * b) / np.sqrt(np.sum(a * a) * np.sum(b * b))
        expected = np.mean([diffuse_coherence(*pair, f, room.sound_speed)
                            for f in np.linspace(low, high, 50)])
        assert measured == pytest.approx(expected, abs=0.25), (low, high)


def test_independent_of_block_size():
    room = ROOMS["small_room"]
    positions = [[1.0, 1.0, 1.2], [4.0, 1.5, 1.0]]
    x = np.random.default_rng(0).standard_normal((2, 9000))
    reverb = place(room, positions)
    reference = reverb.render(x)
    for block in (1, 37, 64, 4096):
        reverb.reset()
        out = np.zeros_like(reference)
        for i in range(0, 9000, block):
            reverb.process(x[:, i:i + block], out[:, i:i + block])
        assert np.array_equal(out, reference)


def test_sources_share_one_linear_reverb():
    """Two sources together give the sum of each alone."""
    room = ROOMS["small_room"]
    reverb = place(room, [[1.0, 1.0, 1.2], [4.0, 1.5, 1.0]])
    x = np.random.default_rng(0).standard_normal((2, 9000))
    both = reverb.render(x)
    total = np.zeros_like(both)
    for mask in ([[1], [0]], [[0], [1]]):
        reverb.reset()
        total += reverb.render(x * mask)
    assert np.allclose(both, total, atol=1e-12)


def test_silence_after_the_tail():
    reverb = place(ROOMS["small_room"], [[1.0, 1.0, 1.2]])
    x = np.random.default_rng(0).standard_normal((1, FS))
    y = reverb.render(x, tail=3.0)
    assert np.all(np.isfinite(y))
    assert np.max(np.abs(y[:, -FS // 10:])) < 1e-9 * np.max(np.abs(y))


def test_invalid_scenes_are_refused():
    with pytest.raises(ValueError):
        place(ROOMS["small_room"], [[6.0, 1.0, 1.0]])       # outside the room
    with pytest.raises(ValueError):
        Room(5, 6, 3, walls="cheese")
    with pytest.raises(ValueError):
        place(ROOMS["small_room"], [[1.0, 1.0, 1.0]]).process(np.zeros((2, 64)), np.zeros((2, 64)))
