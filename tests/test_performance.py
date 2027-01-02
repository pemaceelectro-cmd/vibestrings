"""Fingering, left hand, articulations, and the parts of the kernel that they use."""
import itertools
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python/tools"))
import render_articulations  # noqa: E402
from render_quartet import VIOLIN as FIDDLER  # noqa: E402

from vibestrings.calibration.pitch import cents, partial_frequency, period_cents  # noqa: E402
from vibestrings.exciters.bow import BowStroke  # noqa: E402
from vibestrings.exciters.finger import EndMotion, PitchCurve, Touch  # noqa: E402
from vibestrings.exciters.pluck import Pluck  # noqa: E402
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator  # noqa: E402
from vibestrings.model.definitions import load_string  # noqa: E402
from vibestrings.performance import fingering, plucked, vibrato  # noqa: E402
from vibestrings.performance.bowed import Note  # noqa: E402
from vibestrings.performance.fingering import Neck, Request, choose  # noqa: E402
from vibestrings.performance.left_hand import LeftHand, beside_open, node  # noqa: E402

FS = 96000
VIOLIN = Neck((55, 62, 69, 76), fingering.VIOLIN)
GUITAR = Neck((40, 45, 50, 55, 59, 64), fingering.GUITAR, reach=12, skip=0.0)
A4 = load_string(ROOT / "presets/strings/violin_a4.string.json")


# --- fingering --------------------------------------------------------------------------

def chord(*pitches, on=0.0, off=1.0, **kw):
    return [Request(on, off, p, k, **kw) for k, p in enumerate(pitches)]


def test_a_g_minor_chord_is_fingered_as_violinists_do():
    notes = chord(55, 62, 70, 79)
    assert not choose(notes, VIOLIN)
    assert [(n.string, n.finger) for n in notes] == [(0, 0), (1, 0), (2, 1), (3, 2)]


def test_an_open_chord_and_a_barre_on_the_guitar():
    e_major, f_major = chord(40, 47, 52, 56, 59, 64), chord(41, 48, 53, 57, 60, 65, on=2.0, off=3.0)
    assert not choose(e_major + f_major, GUITAR)
    assert [n.finger for n in e_major].count(0) == 3
    assert [n.finger for n in f_major] == [1, 3, 4, 2, 1, 1] and {n.position for n in f_major} == {1}


def test_every_choice_can_be_held_by_one_hand():
    rng = np.random.default_rng(3)
    for neck, low, high in ((VIOLIN, 55, 86), (GUITAR, 40, 74)):
        notes, t = [], 0.0
        for _ in range(120):
            t += 0.2
            notes += [Request(t, t + rng.uniform(0.1, 0.9), int(p), k)
                      for k, p in enumerate(rng.choice(np.arange(low, high), rng.integers(1, 4), replace=False))]
        refused = choose(notes, neck)
        kept = [n for n in notes if not n.refused]
        assert len(kept) + len(refused) == len(notes) and len(kept) > 0.6 * len(notes)
        for n in kept:
            assert n.string is not None and neck.tuning[n.string] <= n.pitch
            now = [m for m in kept if m.on <= n.on < (m.off if m.cut is None else m.cut)]
            last = {}
            for m in sorted(now, key=lambda m: m.on):    # a new note takes its string over
                last[m.string] = m
            held = [m for m in last.values() if m.finger]
            assert len({m.position for m in held}) <= 1
            for a, b in itertools.combinations(held, 2):
                if a.finger == b.finger:
                    assert a.pitch - neck.tuning[a.string] == b.pitch - neck.tuning[b.string]


def test_the_thumb_plays_octaves_high_on_the_cello():
    cello = Neck((36, 43, 50, 57), fingering.CELLO, reach=19, top_reach=27)
    octave = chord(60, 72)
    choose(octave, cello)
    assert [(n.string, n.finger, n.position) for n in octave] == [(2, fingering.THUMB, 10), (3, 3, 10)]
    scale = [Request(k, k + 1.0, 57 + p) for k, p in enumerate((12, 14, 16, 17, 19, 21, 23, 24, 27))]
    assert not choose(scale, cello)
    assert fingering.THUMB not in [n.finger for n in chord_low(cello)]


def chord_low(neck):
    notes = [Request(k, k + 1.0, p) for k, p in enumerate((45, 47, 48, 52, 53, 57, 59))]
    choose(notes, neck)
    return notes


def test_an_impossible_note_is_refused_and_the_others_stay():
    notes = chord(55, 57)                    # both only on the G string
    assert choose(notes, VIOLIN) == [n for n in notes if n.refused]
    assert sum(n.refused for n in notes) == 1
    with pytest.raises(ValueError, match="G3 A3 cannot be played"):
        choose(chord(55, 57), VIOLIN, refuse=False)


def test_string_position_and_finger_can_be_imposed():
    free, = chord(74)
    choose([free], VIOLIN)
    on_d, = chord(74, string=1, position=5)
    choose([on_d], VIOLIN)
    fourth, = chord(74, finger=4)
    choose([fourth], VIOLIN)
    assert free.string == 2
    assert (on_d.string, on_d.position) == (1, 5)
    assert fourth.finger == 4 and free.finger == 3


def test_the_hand_stays_for_a_scale_and_leaves_a_held_note_only_when_it_must():
    scale = [Request(k, k + 1.0, p) for k, p in enumerate((67, 69, 71, 72, 74, 76, 78, 79))]
    choose(scale, VIOLIN)
    assert len({n.position for n in scale if n.finger}) == 1
    held, far = Request(0.0, 4.0, 57, 0), Request(1.0, 2.0, 88, 1)
    choose([held, far], VIOLIN)
    assert held.cut == 1.0 and far.finger


# --- kernel -----------------------------------------------------------------------------

def level(x, f, start, stop):
    part = x[int(start * FS):int(stop * FS)]
    t = np.arange(len(part)) / FS
    return 20 * np.log10(abs(np.sum(part * np.hanning(len(part)) * np.exp(-2j * np.pi * f * t))) + 1e-12)


def rigid(strings=(A4,), position=0.2, **kw):
    return StringSimulator(PreparedStrings(strings, FS, pluck_position=position, **kw))


@pytest.mark.parametrize("partial", [2, 3, 4, 5])
def test_a_light_finger_leaves_only_the_partials_with_a_node_there(partial):
    sim = rigid(position=0.1, touch_range=0.52)
    _, force = sim.render(int(0.5 * FS), [Pluck(0.02, 0, 1.0), Touch(0.0, 0, node(A4.length, partial))])
    levels = {k: level(force, k * A4.f0, 0.2, 0.45) for k in range(1, 2 * partial)}
    assert all(levels[partial] > v + 40 for k, v in levels.items() if k != partial)


def test_a_light_finger_never_gives_energy():
    ring = [Pluck(0.0, 0, 1.0)]
    energy = []
    for touch in ([], [Touch(0.1, 0, 0.31 * A4.length, 2.0)], [Touch(0.1, 0, 0.31 * A4.length, 1e4)]):
        _, force = rigid(touch_range=0.5).render(int(0.4 * FS), ring + touch)
        assert np.all(np.isfinite(force))
        energy.append(np.sum(force[int(0.15 * FS):] ** 2))
    assert energy[1] < 1e-2 * energy[0] and energy[2] < energy[0]


def test_touch_and_bow_out_of_reach_are_refused():
    with pytest.raises(ValueError, match="touch_range"):
        rigid().render(100, [Touch(0.0, 0, 0.5 * A4.length)])
    stroke = BowStroke(0, ((0.0, 0.1, 0.2, 0.01), (0.1, 0.1, 0.2, 0.05)))
    with pytest.raises(ValueError, match="bow_range"):
        rigid().render(100, [stroke])
    with pytest.raises(ValueError, match="bow_range"):
        rigid(bow_range=(0.02, 0.05)).render(100, [stroke])
    with pytest.raises(ValueError, match="nearest"):
        rigid(bow_range=(0.05, 0.02))


def test_a_bow_placed_by_its_points_plays_like_one_at_the_contact_point():
    """Same place reached both ways: same note, same level."""
    at = 0.03
    points = ((0.0, 0.05, 0.1), (0.05, 0.25, 0.3), (0.6, 0.25, 0.3))
    _, fixed = rigid(position=at / A4.length).render(int(0.6 * FS), [BowStroke(0, points, angle=0.0)])
    moved = rigid(position=0.095 / A4.length, bow_range=(at, at))
    _, other = moved.render(int(0.6 * FS), [BowStroke(0, tuple((*p, at) for p in points), angle=0.0)])
    part = slice(int(0.3 * FS), int(0.58 * FS))
    assert abs(20 * np.log10(np.std(other[part]) / np.std(fixed[part]))) < 1.0
    for x in (fixed, other):
        off, repeats = period_cents(x[part], FS, A4.f0)
        assert abs(off) < 15 and repeats > 0.9


def test_a_bow_that_travels_makes_no_click():
    points = tuple((t, 0.15, 0.35, d) for t, d in ((0.0, 0.03), (0.3, 0.03), (0.5, 0.05), (0.8, 0.05)))
    _, x = rigid(bow_range=(0.03, 0.05), position=0.03 / A4.length).render(int(0.8 * FS), [BowStroke(0, points, angle=0.0)])
    peak = lambda a, b: np.max(np.abs(np.diff(x[int(a * FS):int(b * FS)], 2)))
    assert peak(0.3, 0.55) < 2.0 * max(peak(0.2, 0.3), peak(0.6, 0.78))


def test_a_moved_end_leaves_the_string_where_it_is_asked():
    """The mean force of a string whose end was moved by h is T h / L, before its losses act."""
    h, sim = 1e-3, rigid()
    _, force = sim.render(int(0.03 * FS), [EndMotion(0, ((0.0, 0.0, 0.0), (0.01, h, 0.0)))])
    period = FS / A4.f0
    mean = np.mean(force[int(0.012 * FS):int(0.012 * FS + 2 * period)])
    assert abs(mean) == pytest.approx(A4.tension * h / A4.length, rel=0.15)


def test_new_gestures_do_not_depend_on_the_block_size():
    events = [BowStroke(0, ((0.0, 0.1, 0.2, 0.03), (0.1, 0.3, 0.3, 0.05)), angle=0.0), Touch(0.03, 0, 0.5 * A4.length),
              EndMotion(0, ((0.02, 1e-3, 0.0), (0.022, 0.0, 0.0))), PitchCurve(0, ((0.0, 0.0), (0.05, 200.0)))]
    out = [rigid(bow_range=(0.03, 0.05), touch_range=0.55).render(int(0.12 * FS), events, block=b)[1]
           for b in (64, 777)]
    assert np.array_equal(*out)


# --- left hand and players ----------------------------------------------------------------

def test_the_left_hand_refuses_what_it_cannot_do():
    hand = LeftHand(1, fretted=True)
    hand.stop(0.0, 0, 3)
    with pytest.raises(ValueError, match="goes up"):
        hand.hammer(0.1, 0, 2)
    with pytest.raises(ValueError, match="goes down"):
        hand.pull(0.1, 0, 5)
    hand.slide(0.1, 0, 7, 0.2)
    curve, = (e for e in hand.events() if isinstance(e, PitchCurve))
    held = [c for (t, c), (u, d) in zip(curve.points, curve.points[1:]) if c == d]
    assert held == [300.0, 400.0, 500.0, 600.0]              # from fret to fret


def test_out_of_range_is_an_error_not_another_note():
    with pytest.raises(ValueError, match="out of the range"):
        FIDDLER.choose_string(Note(105, 1.0))
    assert FIDDLER.choose_string(Note(100, 1.0)) == 3


def test_nodes():
    assert node(0.6, 2) == pytest.approx(0.3)
    assert node(0.6, 4) == pytest.approx(0.15) and node(0.6, 5) == pytest.approx(0.24)
    with pytest.raises(ValueError, match="no room"):
        node(0.6, 4, nearest=0.2)


def sound(notes, beat=0.5):
    events, end = FIDDLER.bow_phrase(notes, beat, corrections=np.zeros(len(notes)))
    return FIDDLER.play(events, end + 0.2)


def moved(x, f):
    """dB, standard deviation of the level of a partial after the start of the note."""
    t = np.arange(len(x)) / 48000
    z = np.convolve(x * np.exp(-2j * np.pi * f * t), np.hanning(2400) / 1200, "same")[24000:-14400]
    return np.std(20 * np.log10(np.abs(z)))


def test_open_strings_vibrate_through_a_finger_at_the_octave():
    """The second partial of the open string rings with it, and follows it."""
    g = 440 * 2 ** ((55 - 69) / 12)
    still, alive = (moved(sound([Note(55, 5.0, vibrato=v)]), 2 * g) for v in (0.0, 1.0))
    assert alive > 2.5 and alive > 2 * still


def test_the_finger_beside_an_open_string():
    assert [beside_open((55, 62, 69, 76), s) for s in range(4)] == [(1, 5), (2, 5), (3, 5), (2, 7)]
    assert [beside_open((28, 33, 38, 43), s) for s in range(4)] == [(1, 7), (2, 7), (3, 7), (2, 5)]


def test_the_bow_starts_low_strings_more_slowly():
    even = replace(FIDDLER, attack_growth=0.0)
    assert [even.attack_on(s) for s in range(4)] == [even.attack] * 4
    slower = [FIDDLER.attack_on(s) for s in range(4)]
    assert slower == sorted(slower, reverse=True) and slower[3] == FIDDLER.attack
    assert 0.06 < slower[0] < 0.08
    limited = replace(even, least_attack=(0.12, 0.08, 0.0, 0.0))
    assert [limited.attack_on(s, 0.5) for s in range(4)] == [0.12, 0.08, 0.5 * even.attack, 0.5 * even.attack]
    assert limited.attack_on(0, 10.0) == 10 * even.attack


def test_the_bow_grips_only_for_loud_notes():
    player = replace(FIDDLER, grip=(0.8, 0.0, 3.0, 4.0))
    assert FIDDLER.grip_on(0, 127) == player.grip_on(1, 127) == player.grip_on(0, 96) == (0.0, 1.0)      # none given, none on this string, not loud
    assert player.grip_on(0, 127) == (0.8, 0.5)
    more = [player.grip_on(2, v) for v in range(96, 128)]
    assert all(a[0] < b[0] and a[1] > b[1] for a, b in zip(more, more[1:]))


def test_legato_keeps_the_string_sounding_without_a_click():
    """T11: between slurred notes on a string, the level hardly falls and nothing cracks."""
    tune = (69, 71, 73, 74, 71)
    x = sound([Note(p, 1.0, slur=k > 0, string=2, vibrato=0.0) for k, p in enumerate(tune)])
    rough = np.abs(np.diff(x, 2))
    for k in range(1, len(tune)):
        t = 0.05 + 0.5 * k
        level = [np.std(x[int((t + a) * 48000):int((t + a + 0.02) * 48000)]) for a in np.arange(-0.03, 0.05, 0.01)]
        steady = np.std(x[int((t - 0.25) * 48000):int((t - 0.05) * 48000)])
        assert min(level) > 0.35 * steady
        near = np.max(rough[int((t - 0.02) * 48000):int((t + 0.05) * 48000)])
        far = max(np.max(rough[int((t + a) * 48000):int((t + a + 0.2) * 48000)]) for a in (-0.25, 0.2))
        assert near < 2.0 * far


@pytest.mark.parametrize("pitch, string, partial", [(81, 2, 2), (81, 1, 3), (95, 2, 4)])
def test_bowed_harmonics_sound_at_their_pitch(pitch, string, partial):
    x = sound([Note(pitch, 2.0, string=string, harmonic=partial)])
    f = 440 * 2 ** ((pitch - 69) / 12)
    off, repeats = period_cents(x[int(0.5 * 48000):int(1.0 * 48000)], 48000, f)
    assert abs(off) < 25 and repeats > 0.9


@pytest.mark.parametrize("name, string, semitones", [
    ("VIOLIN", 0, 19), ("VIOLIN", 3, 24), ("VIOLA", 3, 24), ("CELLO", 3, 27), ("CONTRABASS", 3, 24)])
def test_high_notes_are_in_tune_up_to_the_end_of_the_fingerboard(name, string, semitones):
    import play_midi
    player = replace(getattr(play_midi, name), rehearsals=2)
    pitch = player.open[string] + semitones
    x = player.phrase([Note(pitch - 5, 1.0, string=string, vibrato=0.0), Note(pitch, 2.0, string=string, vibrato=0.0)], 0.4)
    off, repeats = period_cents(x[int(0.75 * 48000):int(1.2 * 48000)], 48000, 440 * 2 ** ((pitch - 69) / 12))
    assert abs(off) < 8 and repeats > 0.9


@pytest.mark.parametrize("name, pitches", [
    ("VIOLA", (57,)), ("VIOLA", (58,)), ("VIOLA", (59,)), ("VIOLA", (50, 59)), ("VIOLIN", (55, 67)), ("CELLO", (36, 48)), ("CONTRABASS", (28, 40))])
def test_the_lowest_string_plays_up_to_its_octave(name, pitches):
    """The stiffness filter of a low string leaves little room in the loop: the notes near the octave need some of their own."""
    import play_midi
    player = replace(getattr(play_midi, name), rehearsals=2)
    x = player.phrase([Note(p, 2.0, string=0) for p in pitches], 0.4)
    end = 0.8 * len(pitches)
    off, repeats = period_cents(x[int((end - 0.45) * 48000):int((end - 0.05) * 48000)], 48000, 440 * 2 ** ((pitches[-1] - 69) / 12))
    assert abs(off) < 25 and repeats > 0.6      # the vibrato, which takes the curve past the note, blurs the period


def test_techniques_play_and_stop():
    for technique in ("spiccato", "tremolo", "pizzicato", "col legno"):
        x = sound([Note(74, 1.0, technique=technique), Note(74, 1.0, technique=technique), Note(None, 1.0)])
        assert np.all(np.isfinite(x))
        assert np.std(x[int(1.3 * 48000):int(1.5 * 48000)]) < 0.2 * np.std(x[int(0.05 * 48000):int(0.5 * 48000)])
    with pytest.raises(ValueError, match="technique"):
        Note(74, 1.0, technique="scratch")


def guitarist():
    from pluck_midi import INSTRUMENTS
    p = INSTRUMENTS["guitar"]
    return plucked.Player(p.strings, GUITAR, p.force, p.from_bridge, p.profile, p.angle, p.damping)


def test_a_slur_stays_on_one_string_and_needs_a_note_before_it():
    notes = guitarist().finger_phrase([plucked.Note(0, 1, 64), plucked.Note(1, 1, 67, "hammer"),
                                       plucked.Note(2, 1, 62, "pull")])
    assert [n.string for n in notes] == [4, 4, 4]            # the high E string has no D4
    with pytest.raises(ValueError, match="note before it"):
        guitarist().finger_phrase([plucked.Note(0, 1, 64, "hammer")])


@pytest.mark.parametrize("name", ["guitar", "single-coils"])
def test_hammer_on_pull_off_bend_and_slide_are_in_tune(name):
    N = plucked.Note
    notes = [N(0, 1, 62, string=3), N(1, 1, 64, "hammer", string=3), N(2, 1, 62, "pull", string=3),
             N(3, 1, 64, "bend", string=3), N(4, 1, 65, "slide", string=3)]
    x = render_articulations.guitar((name, notes))
    for n in notes:
        t = 0.15 + 0.5 * n.start
        f = 440 * 2 ** ((n.pitch - 69) / 12)
        assert abs(cents(partial_frequency(x[int((t + 0.12) * 48000):int((t + 0.48) * 48000)], 48000, f), f)) < 10


def test_a_hammer_on_adds_brightness_that_a_mere_change_of_length_does_not():
    N = plucked.Note
    player = replace(guitarist(), tune=None)
    notes = [N(0, 1, 62, string=3), N(1, 1, 64, "hammer", string=3)]
    events, end = player.phrase(notes, 0.5)
    high = []
    for chosen in (events, [e for e in events if not isinstance(e, EndMotion)]):
        prepared = PreparedStrings(player.strings, FS, pluck_position=0.2)
        _, force = StringSimulator(prepared).render(int(end * FS), chosen)
        part = force[int(0.66 * FS):int(0.72 * FS)]
        spectrum = np.abs(np.fft.rfft(part * np.hanning(len(part)))) ** 2
        high.append(np.sum(spectrum[np.fft.rfftfreq(len(part), 1 / FS) > 1500]))
    assert high[0] > 2.0 * high[1]


# --- vibrato --------------------------------------------------------------------------------

# Spread of the rate and of the depth inside a recorded note, medians, see docs/ALGORITHMS.md.
MEASURED = {"VIOLIN": (0.042, 0.21), "VIOLA": (0.034, 0.158), "CELLO": (0.047, 0.148), "BASS": (0.051, 0.247),
            "FRETTED": (0.035, 0.148)}


@pytest.mark.parametrize("name", MEASURED)
def test_vibrato_is_as_irregular_as_measured_hands(name):
    habit = getattr(vibrato, name)
    rate, depth = [], []
    for seed in range(40):
        times = np.arange(0.0, 4.0, 0.002)
        swing, drift = vibrato.wave(times, 5.5, np.random.default_rng(seed), habit)
        assert np.max(np.abs(swing)) < 2.4 and np.max(np.abs(drift)) < 10
        up = np.flatnonzero((swing[:-1] < 0) & (swing[1:] >= 0))
        cycles = np.diff(times[up])
        rate.append(np.std(1 / cycles) / np.mean(1 / cycles))
        size = [np.ptp(swing[a:b]) for a, b in zip(up, up[1:])]
        depth.append(np.std(size) / np.mean(size))
        assert np.mean(1 / cycles) == pytest.approx(5.5, rel=0.06)
    # The recorded notes were smoothed by the measurement, these curves are not.
    assert MEASURED[name][0] < np.median(rate) < 2.0 * MEASURED[name][0]
    assert 0.9 * MEASURED[name][1] < np.median(depth) < 1.7 * MEASURED[name][1]


def test_vibrato_behind_a_fret_only_rises_and_returns_to_the_note():
    times = np.arange(0.0, 4.0, 0.002)
    cents = vibrato.curve(times, 12.0, 4.0, np.random.default_rng(3), vibrato.FRETTED, upward=True)
    assert cents.min() >= 0 and 15 < cents.max() < 60
    late = cents[times > 1.0]
    assert all(late[k:k + 180].min() < 1.0 for k in range(0, len(late) - 180, 90))       # once per swing


def test_open_strings_have_no_vibrato():
    player = plucked.Player((A4,), Neck((69,), fingering.GUITAR), (2.0,), 0.12, pushes=True)
    for pitch, finger in ((69, 0), (74, 1)):
        notes = [plucked.Note(0, 4, pitch, vibrato=12, string=0, finger=finger, position=5)]
        heights = [c for e in player.phrase(notes, 0.5)[0] if isinstance(e, PitchCurve) for _, c in e.points]
        assert (max(heights, default=0) > 100 * (pitch - 69) + 5) == (finger > 0)
        assert min(heights, default=0) >= 0


def test_a_vibrato_without_life_is_a_sine():
    times = np.arange(0.0, 2.0, 0.002)
    swing, drift = vibrato.wave(times, 5.0, np.random.default_rng(1), life=0.0)
    assert np.allclose(swing, np.sin(2 * np.pi * 5.0 * times), atol=1e-9) and not drift.any()


def test_vibrato_has_no_jump_and_two_notes_differ():
    times = np.arange(0.0, 3.0, vibrato.STEP)
    a, b = (vibrato.wave(times, 5.5, np.random.default_rng(s))[0] for s in (1, 2))
    assert np.max(np.abs(np.diff(a))) < 0.6 and np.std(a - b) > 0.5
    curve = [e for e in FIDDLER.bow_phrase([Note(71, 2.0), Note(71, 2.0)], 0.5)[0] if isinstance(e, PitchCurve)]
    again = [e for e in FIDDLER.bow_phrase([Note(71, 2.0), Note(71, 2.0)], 0.5)[0] if isinstance(e, PitchCurve)]
    assert curve == again                                    # the same seed gives the same gestures


def test_an_electric_string_follows_a_high_curve_past_its_far_pickup():
    p = render_articulations.INSTRUMENTS["single-coils"]
    s = p.strings[3].stopped(p.strings[3].f0 * 2 ** (7 / 12), by="fret")
    body = render_articulations.solid_body(p.electric.neck, [s.length])
    prepared = PreparedStrings([s], FS, body, [p.from_bridge / s.length], highest=[729.0], pickups=p.electric.pickups)
    assert np.isfinite(prepared.bend_delay(0, np.array([0.0, 729.0]))).all()
    assert np.max(np.abs(prepared.dispersion_cents[0][:12])) < 3        # the engine itself allows 30 on the highest


def test_a_pizzicato_is_not_dull():
    """With the fingertip of the guitar, the heavy strings of a cello had next to nothing above 1 kHz."""
    from vibestrings.audition import Request, render
    from vibestrings.presets.library import Library

    library = Library()
    doc = library.load("instrument", "cello")
    strings, body = library.parts(doc)

    def treble(profile):
        for row in doc["parameters"]["strings"]:
            row["pluck_with"] = profile
        x = render(Request(doc, strings, body, note=57))[:48000]
        power = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
        return 10 * np.log10(power[1000:4000].sum() / power.sum())        # 1 Hz per bin

    assert treble("pizzicato") > treble("finger") + 8


def test_a_slur_is_one_gesture():
    """The finger glides, the bow gives a little and goes on, the vibrato does not start again, and each slur has its own way."""
    tune = [Note(p, 0.6, slur=k > 0, string=2) for k, p in enumerate([71, 73] * 4)]
    events, _ = FIDDLER.bow_phrase(tune, 1.0)
    times, cents_ = np.array(next(e for e in events if isinstance(e, PitchCurve) and e.string == 2).points).T
    assert np.all(np.diff(times) > 0)
    fine = np.arange(0.05, 4.8, 0.001)
    curve = np.interp(fine, times, cents_)
    glides = []
    for k in range(1, 8):
        at, low, high = 0.05 + 0.6 * k, 200.0, 400.0
        near = curve[np.abs(fine - at) < 0.06]
        glides.append(np.sum((near > low + 40) & (near < high - 40)))
        after = curve[(fine > at + 0.04) & (fine < at + 0.2)]
        assert np.ptp(after) > 5, k                    # cents: the hand still moves
    assert min(glides) >= 1 and len(set(glides)) > 2, glides          # ms
    strokes = [e for e in events if isinstance(e, BowStroke)]
    assert len(strokes) == 1
    speed = np.abs(np.array(strokes[0].points)[:, 1])
    assert 0.3 * speed.max() < speed[2:-1].min() < 0.95 * speed.max()
