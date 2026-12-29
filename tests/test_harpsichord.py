"""Strings, jacks, soundboard and tuning of the harpsichord."""
import sys
from pathlib import Path

import numpy as np
import pytest

from vibestrings.calibration.pitch import cents, partial_frequency
from vibestrings.exciters.action_noise import ActionNoise
from vibestrings.instruments.harpsichord import (
    ACTION,
    FS,
    REGISTRATIONS,
    Harpsichord,
    HarpsichordPress,
    HarpsichordSettings,
    jack_speed,
)
from vibestrings.live import rig
from vibestrings.live.keyboards import LiveNoise
from vibestrings.model import harpsichord as model
from vibestrings.resonators.harpsichord_board import HarpsichordBoard, harpsichord_body

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python/tools"))
import harpsichord_midi  # noqa: E402

LOWER = HarpsichordSettings(registration="lower 8'")


def play(key, settings=LOWER, speed=0.12, seconds=1.6, hold=3.0, noise=0.0):
    """Sound from the moment the string leaves the plectrum, and the instrument."""
    made = Harpsichord((key,), settings)
    x = made.render([HarpsichordPress(0.1, 0.1 + hold, key, speed)], seconds + 0.1, noise=noise)
    return x[int(0.1 * FS):], made


def level(x):
    return 10 * np.log10(np.mean(x**2) + 1e-30)


def test_strings_of_the_published_harpsichord():
    lengths = [model.length(k) for k in (1, 8, 20, 32, 44)]
    assert lengths == pytest.approx([1.764, 1.617, 1.178, 0.711, 0.357])
    assert [model.make_jack(k).string.material for k in (10, 11, 19, 20)] == ["red", "yellow", "yellow", "iron"]
    for choir in model.CHOIRS:
        jacks = [model.make_jack(k, choir) for k in model.KEYS]
        assert all(a.string.length > b.string.length and a.string.diameter >= b.string.diameter for a, b in zip(jacks, jacks[1:]))
        assert all(0.04 < j.pluck <= 0.5 for j in jacks)
    # Ends of the strings of the 8-foot: tensions of a harpsichord, far below those of a piano (700 N).
    assert all(25 < model.make_jack(k).string.tension < 90 for k in model.KEYS)


def test_the_upper_choir_is_plucked_nearer_the_nut():
    assert all(model.make_jack(k, model.UPPER).pluck < model.make_jack(k, model.LOWER).pluck for k in model.KEYS)


@pytest.mark.parametrize("name", list(model.TEMPERAMENTS))
def test_temperaments_leave_a_in_place_and_close_the_circle(name):
    t = np.array(model.TEMPERAMENTS[name])
    assert t[9] == 0 and model.frequency(41, temperament=name) == pytest.approx(440)
    fifths = [700 + t[(7 * k + 7) % 12] - t[7 * k % 12] for k in range(12)]
    assert sum(fifths) == pytest.approx(8400)
    # Fifths are pure, or narrowed by a share of the comma; only the meantone has a wolf.
    wide = [f for f in fifths if f > 702.2]
    assert len(wide) == (name == "meantone") and min(fifths) > 696


@pytest.mark.parametrize("key", [1, 8, 20, 32, 44, 55, 61])
@pytest.mark.parametrize("choir", ["lower 8'", "4'"])
def test_in_tune(key, choir):
    x, made = play(key, HarpsichordSettings(registration=choir))
    f0 = made.strings[0].f0
    assert f0 == pytest.approx(440 * 2 ** ((key - 41) / 12 + (choir == "4'")))
    assert abs(cents(partial_frequency(x[4800:], FS, f0), f0)) < 5


def test_the_board_has_the_published_number_of_modes():
    body = harpsichord_body(HarpsichordBoard(), [(k, 8) for k in (1, 30, 61)])
    assert np.sum(body.freq < 600) == pytest.approx(36, abs=3)
    assert np.all(body.mass > 0) and np.all(body.q_factor > 0)


def test_the_speed_of_the_jack_hardly_changes_the_note():
    """Pate et al.: 1 to 2 dB at most, no change of the brightness."""
    sounds = [play(38, speed=v, seconds=1.0)[0] for v in (0.05, 0.12, 0.30)]
    levels = [level(x) for x in sounds]
    assert max(levels) - min(levels) < 2
    f = np.fft.rfftfreq(FS, 1 / FS)
    centroid = [np.sum(f * np.abs(np.fft.rfft(x, FS))) / np.sum(np.abs(np.fft.rfft(x, FS))) for x in sounds]
    assert max(centroid) / min(centroid) < 1.1
    assert jack_speed(0) == pytest.approx(0.05) and jack_speed(127) == pytest.approx(0.30)


def test_the_string_is_lifted_as_measured():
    """1.7 to 2.4 mm on the G4 of a harpsichord (Pate et al.), with a string of 475 mm."""
    jack = model.make_jack(38)
    s = jack.string
    assert 1.7e-3 < jack.force * jack.pluck * (1 - jack.pluck) * s.length / s.tension < 2.4e-3


def test_the_note_starts_when_asked_whatever_the_speed():
    for speed in (0.05, 0.3):
        made = Harpsichord((32,), LOWER)
        x = made.render([HarpsichordPress(0.2, 1.0, 32, speed)], 0.6, noise=0)
        high = np.abs(np.diff(x, 2))                         # the snap is the first sharp event
        assert np.argmax(high > 0.2 * high.max()) / FS == pytest.approx(0.2, abs=0.004)


# Median decay of the partials of recorded notes in the first second, dB/s (French double harpsichord, VCSL).
@pytest.mark.parametrize("key, band, recorded", [(8, (400, 800), 5.6), (8, (1600, 3200), 8.8), (32, (800, 1600), 12.5), (32, (1600, 3200), 13.8),
                                                 (50, (800, 1600), 16.9), (50, (1600, 3200), 23.1)])
def test_partials_die_as_on_recorded_notes(key, band, recorded):
    x, made = play(key)
    s, w = made.strings[0], np.hanning(9600)
    f = s.partial_frequency(np.arange(1, 80))
    f = f[(f > band[0]) & (f < band[1])]
    out = []
    for t in (0.05, 0.85):
        spectrum = np.abs(np.fft.rfft(x[int(t * FS):int(t * FS) + 9600] * w, FS))
        out.append([20 * np.log10(spectrum[int(q - 0.35 * s.f0):int(q + 0.35 * s.f0)].max()) for q in f])
    assert np.median((np.array(out[0]) - out[1]) / 0.8) == pytest.approx(recorded, rel=0.5)


def test_the_damper_stops_the_note():
    x, _ = play(32, hold=0.5, seconds=1.4)
    assert level(x[int(0.9 * FS):int(1.0 * FS)]) < level(x[int(0.4 * FS):int(0.5 * FS)]) - 40


def test_the_jacks_fall_one_after_the_other():
    made = Harpsichord((32,), HarpsichordSettings(registration="full"))
    falls = made.falls(32)
    assert [i for i, *_ in falls] == made.of_key[32][::-1]       # the last one that plucked is the lowest
    assert all(0 < quill < damper < 0.05 for _, quill, damper in falls) and falls[0][1] < falls[1][1] < falls[2][1]


def test_the_quill_is_heard_when_it_comes_back_and_the_felt_stops_the_high_partials_first():
    x, made = play(32, LOWER, hold=2.0, seconds=2.6)
    end, w = 2.0, np.hanning(1200)
    late = made.falls(32)[0][1]
    snap = np.abs(np.diff(x, 2))
    before, quill = snap[int((end - 0.03) * FS):int(end * FS)].max(), snap[int((end + late) * FS):int((end + late + 0.012) * FS)].max()
    assert 1.5 < quill / before and quill < 0.2 * snap[:int(0.2 * FS)].max()      # a small sound, far under the note

    def band(t, low, high):
        spectrum = np.abs(np.fft.rfft(x[int(t * FS):int(t * FS) + 1200] * w)) ** 2
        f = np.fft.rfftfreq(1200, 1 / FS)
        return 10 * np.log10(spectrum[(f >= low) & (f < high)].sum())
    assert band(end - 0.03, 1500, 6000) - band(end + 0.1, 1500, 6000) > band(end - 0.03, 200, 700) - band(end + 0.1, 200, 700) + 5


def test_no_second_click_once_the_jacks_have_landed():
    """Recorded releases: above 600 Hz the noise only falls after its first 50 ms. The key that comes to rest is a dull sound."""
    noise = ActionNoise(FS, action=ACTION)
    f, late, first = np.fft.rfftfreq(1440, 1 / FS), [], []
    for key in range(1, 62, 6):
        x = noise.render(FS, [(0.1, 0.8, key, 1e-6)])[:, 0]
        for t, out in ((0.02, first), (0.08, late)):
            out.append(np.sum(np.abs(np.fft.rfft(x[int((0.8 + t) * FS):][:1440] * np.hanning(1440)))[f > 700] ** 2))
    assert np.mean(late) < np.mean(first)


def test_registrations():
    sounds = {name: play(32, HarpsichordSettings(registration=name), seconds=1.0) for name in REGISTRATIONS}
    assert {n: len(h.strings) for n, (_, h) in sounds.items()} == {"lower 8'": 1, "upper 8'": 1, "8' + 8'": 2, "8' + 4'": 2, "full": 3, "4'": 1, "buff": 1}
    late = {n: level(x[int(0.7 * FS):]) - level(x[:int(0.1 * FS)]) for n, (x, _) in sounds.items()}
    assert late["buff"] < late["lower 8'"] - 20                 # the leather


def test_more_choirs_are_louder_on_average():
    """The strings do not start together, so on one key they can add up or cancel; not over many keys."""
    keys = (20, 25, 30, 35, 40, 45)
    one, all_ = (np.mean([level(play(k, HarpsichordSettings(registration=r), seconds=0.6)[0]) for k in keys]) for r in ("lower 8'", "full"))
    assert 1 < all_ - one < 7


def test_a_key_can_be_repeated_quickly():
    made = Harpsichord((32,), HarpsichordSettings(registration="full"))
    presses = [HarpsichordPress(0.1 + 0.1 * k, 0.18 + 0.1 * k, 32, 0.2) for k in range(8)]
    x = made.render(presses, noise=0)
    peaks = [np.abs(x[int((0.1 + 0.1 * k) * FS):int((0.18 + 0.1 * k) * FS)]).max() for k in range(8)]
    # The plectrum meets a string that still moves: the level varies, but it neither builds up nor dies.
    assert 0.5 < min(peaks) / peaks[0] and max(peaks) / peaks[0] < 2


@pytest.mark.parametrize("key", [20, 56])
def test_a_string_answers_alike_the_first_time_and_later(key):
    """The damper has left the string before the plectrum pulls it: it does not stay on the first moments of the note."""
    made = Harpsichord((key,), LOWER)
    x = made.render([HarpsichordPress(t, t + 0.6, key) for t in (0.3, 1.8)], 2.4, noise=0)
    first, second = (x[int((t - 0.02) * FS):int((t + 0.5) * FS)] for t in (0.3, 1.8))
    assert level(second) == pytest.approx(level(first), abs=0.3)
    assert np.abs(second).max() == pytest.approx(np.abs(first).max(), rel=0.03)


def test_the_same_twice_and_in_stereo():
    made = Harpsichord((20, 60), HarpsichordSettings(registration="full"))
    presses = [HarpsichordPress(0.1, 0.4, 20), HarpsichordPress(0.2, 0.4, 60)]
    a, b = made.render(presses, 0.6, stereo=True), made.render(presses, 0.6, stereo=True)
    assert np.array_equal(a, b) and a.shape == (int(0.6 * FS), 2) and not np.array_equal(a[:, 0], a[:, 1])


def test_the_noise_of_the_jacks_comes_with_the_first_choir():
    """At every speed: its order with the next choirs never reverses (docs/PATENTS.md, VS-P08)."""
    noise = ActionNoise(FS, action=ACTION)
    for speed in (0.03, 0.12, 0.5):
        x = noise.render(FS // 2, [(0.1, 0.4, 20, speed)])
        assert np.flatnonzero(x.any(1))[0] == pytest.approx(0.1 * FS, abs=2)


def test_the_noise_of_the_jacks_is_far_below_the_note():
    made = Harpsichord((32,), LOWER)
    presses = [HarpsichordPress(0.1, 0.6, 32)]
    note, all_ = (made.render(presses, 1.2, noise=n) for n in (0, 1))
    noise = all_ - note
    assert -45 < level(noise[int(0.1 * FS):int(0.2 * FS)]) - level(note[int(0.1 * FS):int(0.2 * FS)]) < -10
    assert np.abs(noise[int(0.6 * FS):]).max() > 0
    assert len(ACTION.bottom) == len(ACTION.release) == len(ACTION.per_band) == len(ACTION.edges) - 1


def test_refusals(tmp_path):
    with pytest.raises(ValueError):
        model.make_jack(62)
    with pytest.raises(ValueError):
        model.make_jack(10, "16'")
    notes = bytes((0, 0x90, 60, 90, 96, 0x80, 60, 0, 0, 0x90, 20, 90, 96, 0x80, 20, 0, 0, 0xFF, 0x2F, 0))
    path = tmp_path / "two.mid"
    path.write_bytes(b"MThd" + (6).to_bytes(4, "big") + bytes((0, 0, 0, 1, 0, 96)) + b"MTrk" + len(notes).to_bytes(4, "big") + notes)
    with pytest.raises(ValueError, match="G#0"):
        harpsichord_midi.load(path)
    kept, = harpsichord_midi.load(path, skip_unplayable=True)
    assert kept.key == 32 and kept.start == pytest.approx(harpsichord_midi.LEAD) and kept.end - kept.start == pytest.approx(0.5)


def test_live_blows_fade_one_by_one_like_the_rendered_ones():
    noise = Harpsichord((32,)).noise
    live, out = LiveNoise(noise, 1.0), np.zeros((70000, 2))
    blows, expected, done = {300: "bottom", 9000: "return", 9100: "settle", 25000: "bottom"}, np.zeros((70000, 2)), 0
    for turn, at in enumerate((*blows, len(out))):
        while done < at:
            n = min(256, at - done)
            live.add(out[done:done + n])
            done += n
        if at in blows:
            x = noise.blow(blows[at], 32, turn + 1)
            live.blow(blows[at], 32)
            expected[at:at + len(x)] += x
    np.testing.assert_allclose(out, expected, atol=1e-12)
    assert not live.state.any()


def test_the_release_is_the_same_live_and_in_a_piece():
    """A piece only has the strings of its keys, live has them all: the board falls silent as fast."""
    fs, start, held, speed = 48000, 0.1, 0.192, jack_speed(110)
    keys = (8, 15, 20, 24, 27, 29, 31, 32, 34, 36, 39, 41, 44, 46, 48, 49, 51, 56)
    piece = Harpsichord(keys).render([HarpsichordPress(start, start + held, 32, speed)], 1.0, noise=0, stereo=True)[int(start * fs):]
    clock = rig.Clock(rig.Kit("harpsichord", fs, {"harpsichord": Harpsichord(range(1, 62))}, lowest=29, highest=89, stereo=True), 256)
    clock.voice.noise.level = 0.0
    clock.voice.note_on(60, 110)
    live = [clock.run(held)]
    clock.voice.note_off(60)
    live = np.concatenate([*live, clock.run(0.6)], 1).T
    for after in (0.05, 0.1, 0.2, 0.3, 0.5):
        a, b = (np.sqrt(np.mean(x[int((held + after) * fs):][:3840] ** 2)) for x in (live, piece))
        assert abs(20 * np.log10(a / b)) < 3, after
