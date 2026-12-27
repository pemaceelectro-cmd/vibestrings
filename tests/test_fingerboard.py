"""Strings over a fingerboard without frets."""
import numpy as np
import pytest

from vibestrings import audition
from vibestrings.electric.instruments import FRETLESS_BASS
from vibestrings.exciters.finger import PitchCurve
from vibestrings.exciters.pluck import BASS_FINGER, Damp, Pluck
from vibestrings.instruments.fingerboard import OVERSAMPLING, FingerboardStrings, GridString
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.model.definitions import load_string
from vibestrings.model.fingerboard import Fingerboard
from vibestrings.performance.fingering import CELLO, Neck
from vibestrings.performance.plucked import Note, Player
from vibestrings.presets.library import FACTORY, Library
from vibestrings.resonators.modal_body import solid_body

FS = 96000
STRINGS = [load_string(FACTORY / "strings" / f"{k}.string.json") for k in FRETLESS_BASS.strings]
FREE = Fingerboard(hardness=0.0)


def play(string, semitones, board, seconds=1.5, force=4.5, events=(), highest=0.0):
    strings = list(STRINGS)
    if semitones:
        strings[string] = strings[string].stopped(strings[string].f0 * 2 ** (semitones / 12), by="finger")
    sim = FingerboardStrings(strings, FS, "bass", FRETLESS_BASS.pickups, board, 0.17, highest, [s.length for s in STRINGS])
    emf = sim.render(int(seconds * FS), [Pluck(0.0, string, force, 0.9, BASS_FINGER), *events])
    return emf[0], strings[string], sim


def spectrum(x, start, seconds=1.0):
    x = x[int(start * FS):int((start + seconds) * FS)]
    return np.fft.rfftfreq(8 * len(x), 1 / FS), np.abs(np.fft.rfft(x * np.hanning(len(x)), 8 * len(x)))


def pitch(x, near, start=0.4):
    f, y = spectrum(x, start)
    band = (f > near * 0.95) & (f < near * 1.05)
    return f[band][np.argmax(y[band])]


def treble(x, start=0.1, seconds=0.3):
    """Level between 1200 and 5000 Hz, dB."""
    f, y = spectrum(x, start, seconds)
    return 10 * np.log10(np.sum(y[(f > 1200) & (f < 5000)] ** 2))


@pytest.mark.parametrize("string, semitones", [(0, 0), (0, 12), (1, 5), (3, 0), (3, 12), (3, 20)])
def test_partials_and_losses_of_the_grid(string, semitones):
    s = STRINGS[string]
    s = s.stopped(s.f0 * 2 ** (semitones / 12), by="finger") if semitones else s
    g = GridString(s, FS * OVERSAMPLING)
    assert np.max(np.abs(g.error)) < 12 and abs(g.error[0]) < 0.1
    assert g.loss_error < 0.5


@pytest.mark.parametrize("string, semitones", [(0, 5), (2, 7), (3, 12)])
def test_without_contact_it_sounds_like_the_waveguide(string, semitones):
    x, s, _ = play(string, semitones, FREE)
    strings = list(STRINGS)
    strings[string] = s
    prepared = PreparedStrings(strings, FS, solid_body("bass", [t.length for t in strings]), [min(0.17 / t.length, 0.45) for t in strings],
                               pickups=FRETLESS_BASS.pickups)
    wave = StringSimulator(prepared)
    wave.render(len(x), [Pluck(0.0, string, 4.5, 0.9, BASS_FINGER)])
    y = wave.emf[0]
    assert 1200 * abs(np.log2(pitch(x, s.f0) / pitch(y, s.f0))) < 5
    for start in (0.1, 0.9):
        (f, a), (_, b) = spectrum(x, start, 0.4), spectrum(y, start, 0.4)
        for low, high in ((30, 250), (250, 600), (600, 1200), (1200, 2500)):
            band = (f > low) & (f < high)
            assert abs(10 * np.log10(np.sum(a[band] ** 2) / np.sum(b[band] ** 2))) < 4


@pytest.mark.parametrize("string, semitones", [(0, 5), (1, 5), (2, 7)])
def test_the_board_adds_a_sustained_growl(string, semitones):
    free, s, _ = play(string, semitones, FREE)
    x, _, sim = play(string, semitones, Fingerboard())
    assert sim.contacts[string, 1] > 100 and sim.contacts[string, 0] == 0
    assert treble(x) > treble(free) + 5 and treble(x, 0.6) > treble(free, 0.6) + 2
    assert np.std(x) < np.std(free)                         # a contact only takes energy
    assert 1200 * abs(np.log2(pitch(x, s.f0) / pitch(free, s.f0))) < 12


def test_a_soft_note_or_high_strings_do_not_touch():
    assert play(1, 5, Fingerboard(), 0.4, force=0.3)[2].contacts[1, 1] == 0
    assert play(1, 5, Fingerboard(action=0.008), 0.4)[2].contacts[1, 1] == 0


@pytest.mark.parametrize("force, hardness", [(15.0, 3e8), (15.0, 3e9), (30.0, 3e7)])
def test_a_violent_pluck_dies_out(force, hardness):
    x, _, _ = play(0, 3, Fingerboard(action=0.8e-3, hardness=hardness), 3.0, force=force)
    parts = [np.std(p) for p in np.split(x, 3)]
    assert np.isfinite(x).all() and parts[0] > parts[1] > parts[2]


def test_a_slide_arrives_in_tune_and_a_hand_stops_the_string():
    slide = PitchCurve(3, ((0.0, 200.0), (0.4, 200.0), (0.6, 1400.0)))
    x, s, _ = play(3, 0, Fingerboard(), 2.4, events=[slide, Damp(1.9, 3, 6.0)], highest=1400.0)
    assert 1200 * abs(np.log2(pitch(x, s.f0 * 2 ** (14 / 12), 0.8) / (s.f0 * 2 ** (14 / 12)))) < 12
    assert np.std(x[int(2.3 * FS):]) < 0.05 * np.std(x[int(1.6 * FS):int(1.8 * FS)])


def test_a_string_taken_again_is_not_stopped_by_the_hand_of_the_note_before():
    player = Player(tuple(STRINGS), Neck((28, 33, 38, 43), CELLO, 20, 20, skip=0.0), (5.0, 5.0, 4.5, 4.0), 0.17, (BASS_FINGER,) * 4, 0.9, 6.0)
    events, _ = player.phrase([Note(0, 1.94, 45, string=3), Note(2, 1, 48, string=3)], 0.42, fretted=False)
    plucks = [e.time for e in events if isinstance(e, Pluck)]
    damps = [e.time for e in events if isinstance(e, Damp)]
    assert len(plucks) == 2 and len(damps) == 1 and damps[0] > plucks[1] + 0.3


def test_the_preset_plays_a_note_and_a_phrase(tmp_path):
    library = Library(user=tmp_path)
    doc = library.load("instrument", "fretless_bass")
    strings, body = library.parts(doc)
    for what in ("note", "phrase"):
        sound = audition.render(audition.Request(doc, strings, body, what=what))
        assert np.isfinite(sound).all() and np.max(np.abs(sound)) == pytest.approx(audition.PEAK, rel=1e-6)
