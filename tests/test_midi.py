"""MIDI players: reading, choice of strings, and short renders."""
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python/tools"))
import midi_score  # noqa: E402
import play_midi  # noqa: E402
import pluck_midi  # noqa: E402

from vibestrings.performance import fingering  # noqa: E402
from vibestrings.performance.fingering import Neck  # noqa: E402
from vibestrings.calibration.pitch import cents, partial_frequency, period_cents  # noqa: E402
from vibestrings.performance.score import Sound  # noqa: E402

VIOLIN = Neck((55, 62, 69, 76), fingering.VIOLIN)


def number(x):
    out = [x & 127]
    while x := x >> 7:
        out.insert(0, x & 127 | 128)
    return bytes(out)


def write(path, tracks, quarter=0.5, division=480):
    """tracks: lists of (tick, message bytes)."""
    tempo = [(0, b"\xff\x51\x03" + int(quarter * 1e6).to_bytes(3, "big"))]
    data = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks) + 1, division)
    for events in [tempo, *tracks]:
        body, now = b"", 0
        for tick, message in sorted(events, key=lambda e: e[0]):
            body += number(tick - now) + message
            now = tick
        body += b"\x00\xff\x2f\x00"
        data += b"MTrk" + struct.pack(">I", len(body)) + body
    path.write_bytes(data)
    return path


def note(on, off, pitch, velocity=100, channel=0):
    return [(on, bytes([0x90 | channel, pitch, velocity])), (off, bytes([0x80 | channel, pitch, 0]))]


def test_reads_notes_tempo_velocity_and_bends(tmp_path):
    bend = [(240, bytes([0xE0, 0, 96])), (300, bytes([0xE0, 0, 64]))]
    drums = note(0, 480, 40, channel=9)
    path = write(tmp_path / "a.mid", [note(0, 480, 60, 80) + bend, drums, note(480, 960, 67)])
    groups, seconds, division, bar = midi_score.load(path)
    a, b = groups[0][0], groups[1][0]
    assert (a.pitch, a.on, a.off, a.velocity, a.voice) == (60, 0, 480, 80, 0)
    assert (b.pitch, b.voice) == (67, 1)
    assert a.bends == [(240, 1.0), (300, 0.0)]
    assert (division, bar) == (480, 1920)
    assert seconds(960) == pytest.approx(1.0)


def test_running_status_and_silent_note_on(tmp_path):
    events = [(0, bytes([0x90, 60, 90])), (100, bytes([62, 90])), (200, bytes([60, 0])),
              (300, bytes([62, 0]))]
    groups, *_ = midi_score.load(write(tmp_path / "a.mid", [events]))
    assert [(n.pitch, n.on, n.off) for g in groups for n in g] == [(60, 0, 200), (62, 100, 300)]


def test_selects_bars_voices_and_transposes(tmp_path):
    path = write(tmp_path / "a.mid", [note(0, 4000, 60) + note(1920, 2400, 62), note(0, 480, 48)])
    groups, *_ = midi_score.load(path, transpose=2, bars=1, voices=[1])
    assert [(n.pitch, n.off) for g in groups for n in g] == [(62, 1920)]


def chord(*pitches, on=0, off=480):
    return [midi_score.Sound(on, off, p, k) for k, p in enumerate(sorted(pitches))]


def test_chords_take_one_string_per_note():
    groups = [chord(55, 62, 70, 79), chord(57, 67, 72, on=480, off=960)]
    midi_score.choose_strings(groups, VIOLIN)
    assert [n.string for n in groups[0]] == [0, 1, 2, 3]
    assert [n.string for n in groups[1]] == [0, 1, 2]


def test_a_held_note_keeps_its_string():
    held = chord(67, on=0, off=1920)
    moving = [[midi_score.Sound(480 * k, 480 * k + 480, p, 1)] for k, p in enumerate((71, 72, 74), 1)]
    midi_score.choose_strings([held, *moving], VIOLIN)
    assert held[0].string not in [g[0].string for g in moving]


def test_an_impossible_chord_names_its_bar():
    with pytest.raises(ValueError, match="G3 A3 in bar 2"):
        midi_score.choose_strings([chord(55, 57, on=1920, off=2400)], VIOLIN, bar=1920)


def test_a_pluck_is_stopped_by_the_next_one_on_its_string(tmp_path):
    path = write(tmp_path / "a.mid", [note(0, 960, 40) + note(480, 960, 41)])
    groups, seconds, _, bar = midi_score.load(path)
    midi_score.choose_strings(groups, Neck(pluck_midi.INSTRUMENTS["guitar"].tuning, fingering.GUITAR), bar=bar)
    starts, jobs = pluck_midi.plan(groups, seconds, pluck_midi.INSTRUMENTS["guitar"])
    assert jobs[0][4] == pytest.approx(starts[1])
    _, ringing = pluck_midi.plan(groups, seconds, pluck_midi.INSTRUMENTS["guitar"], let_ring=True)
    assert ringing[1][4] == np.inf


def test_a_finger_vibrates_beside_a_long_open_string():
    def note(on, pitch, string, start, end):
        return Sound(on, on + 1, pitch, 0, 80, string=string, start=start, end=end)
    player = play_midi.VIOLIN
    notes = [note(0, 55, 0, 0.0, 1.0), note(1, 55, 0, 2.0, 3.0),
             note(1, 64, 1, 2.0, 3.0), note(2, 55, 0, 4.0, 4.2)]
    assert [x[:3] for x in play_midi.beside(player, notes, 1)] == [(0.08, 1.0, 5)]      # not in a double stop, nor on a short note
    assert not play_midi.beside(player, notes, 2)


def heard(x, start, length, pitch):
    part = x[int((start + 0.35 * length) * 48000):int((start + 0.9 * length) * 48000)]
    return period_cents(part, 48000, 440 * 2 ** ((pitch - 69) / 12))


@pytest.mark.parametrize("instrument, lowest", [("violin", 55), ("viola", 48), ("cello", 36),
                                                ("bass", 28)])
def test_bowed_phrase_is_in_tune(tmp_path, instrument, lowest):
    tune = [lowest + k for k in (2, 9, 12, 16, 21)]
    path = write(tmp_path / "a.mid", [[e for k, p in enumerate(tune)
                                       for e in note(480 * k, 480 * k + 480, p)]], quarter=0.6)
    x, _, _ = play_midi.perform(path, instrument)
    assert np.all(np.isfinite(x))
    for k, p in enumerate(tune):
        off, repeats = heard(x, 0.05 + 0.6 * k, 0.6, p)
        assert abs(off) < 15 and repeats > 0.45


@pytest.mark.parametrize("instrument", list(pluck_midi.INSTRUMENTS))
def test_plucked_phrase_is_in_tune_and_stops(tmp_path, instrument):
    p = pluck_midi.INSTRUMENTS[instrument]
    tune = [p.tuning[0] + 2, p.tuning[1] + 4, p.tuning[-1] + 1]
    path = write(tmp_path / "a.mid", [[e for k, q in enumerate(tune)
                                       for e in note(480 * k, 480 * k + 480, q)]], quarter=0.6)
    x, _ = pluck_midi.perform(path, instrument)
    assert np.all(np.isfinite(x))
    for k, q in enumerate(tune):
        # The body may pull higher partials (F#2 on the guitar): listen to the fundamental.
        f0 = 440 * 2 ** ((q - 69) / 12)
        part = x[int((0.6 * k + 0.1) * 48000):int((0.6 * k + 0.55) * 48000)]
        assert abs(cents(partial_frequency(part, 48000, f0), f0)) < 12
    assert np.std(x[int(2.2 * 48000):int(2.4 * 48000)]) < 0.2 * np.std(x[int(1.25 * 48000):int(1.7 * 48000)])


def test_the_finger_beside_an_open_string_leaves_in_time_for_the_next_note():
    """D5 on the A string after a long open E5: it used to glide from the vibrato of the finger down to its pitch."""
    from vibestrings.exciters.finger import PitchCurve
    from vibestrings.performance.bowing import Bowed, gestures, schedule
    groups = [[Bowed(0, 960, 76, 0, string=3)], [Bowed(960, 1200, 74, 0, string=2)], [Bowed(1200, 1920, 72, 0, string=2)]]
    seconds = lambda tick: 0.2 + tick / 800
    schedule(groups, seconds, 480, play_midi.STYLES["violin"])
    notes = [g[0] for g in groups]
    curve = next(e for e in gestures(play_midi.STYLES["violin"], notes, np.zeros(3)) if isinstance(e, PitchCurve) and e.string == 2)
    times, cents_ = np.array(curve.points).T
    assert np.all(np.diff(times) > 0)
    assert abs(np.interp(1.0, times, cents_) - 700) < 60               # it vibrates at the pitch of the open string
    # Its own vibrato, which goes on in the slur, moves it by less than 30 cents; the glide came from 200 above.
    assert np.allclose(np.interp(np.linspace(1.41, 1.68, 9), times, cents_), 500, atol=30)
