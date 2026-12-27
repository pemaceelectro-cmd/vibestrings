"""Slap bass: thumb, pop, and strings that hit the frets."""
from dataclasses import replace

import numpy as np
import pytest

from vibestrings import audition
from vibestrings.electric.instruments import FRETS, TWO_COIL_BASS
from vibestrings.exciters.pluck import BASS_FINGER, Damp, Pluck
from vibestrings.exciters.slap import Slap
from vibestrings.instruments.fingerboard import FingerboardStrings
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.model.definitions import load_string
from vibestrings.performance import slap
from vibestrings.performance.fingering import CELLO, Neck
from vibestrings.performance.one_note import Plucked, over_board, render_note
from vibestrings.performance.plucked import Note, Player
from vibestrings.presets import instruments
from vibestrings.presets.library import FACTORY, Library
from vibestrings.resonators.modal_body import solid_body

FS = 96000
STRINGS = [load_string(FACTORY / "strings" / f"{k}.string.json") for k in TWO_COIL_BASS.strings]
FORCE = (5.0, 5.0, 4.5, 4.0)
FREE = replace(FRETS, hardness=0.0, fret_hardness=0.0)
BASS = Plucked(tuple(STRINGS), TWO_COIL_BASS.tuning, None, FORCE, 0.17, (BASS_FINGER,) * 4, 0.9, 6.0, by="fret", hand=CELLO,
               reach=20, top_reach=20, electric=TWO_COIL_BASS)


def play(string, semitones, event, board=FRETS, seconds=1.2, events=()):
    strings = list(STRINGS)
    if semitones:
        strings[string] = strings[string].stopped(strings[string].f0 * 2 ** (semitones / 12), by="fret")
    sim = FingerboardStrings(strings, FS, "bass", TWO_COIL_BASS.pickups, board, 0.17, full=[s.length for s in STRINGS], fretted=True)
    emf = sim.render(int(seconds * FS), [event, *events])
    return emf[0], strings[string], sim.contacts[string]


def slapped(string, level=1.0):
    return slap.attack(slap.way(string, 4), 0.0, string, FORCE[string] * level)


def spectrum(x, start, seconds):
    x = x[int(start * FS):int((start + seconds) * FS)]
    return np.fft.rfftfreq(8 * len(x), 1 / FS), np.abs(np.fft.rfft(x * np.hanning(len(x)), 8 * len(x)))


def pitch(x, near):
    f, y = spectrum(x, 0.4, 0.8)
    band = (f > near * 0.95) & (f < near * 1.05)
    return f[band][np.argmax(y[band])]


def brightness(x):
    """Level above 1200 Hz against the level below, dB."""
    f, y = spectrum(x, 0.0, 0.3)
    return 10 * np.log10(np.sum(y[(f > 1200) & (f < 8000)] ** 2) / np.sum(y[(f > 30) & (f < 1200)] ** 2))


def test_the_frets_are_where_the_notes_are():
    places = FRETS.frets(0.864)
    assert len(places) == 20 and places[11] == pytest.approx(0.432) and min(places) > FRETS.end


@pytest.mark.parametrize("string, semitones", [(0, 0), (0, 3), (1, 12), (2, 7), (3, 5), (3, 12)])
def test_a_slapped_note_is_bright_and_in_tune(string, semitones):
    x, s, contacts = play(string, semitones, slapped(string))
    finger, _, _ = play(string, semitones, Pluck(0.0, string, FORCE[string], 0.9, BASS_FINGER), FREE)
    assert contacts[1] > 100 and contacts[0] == 0
    assert brightness(x) > brightness(finger) + 10
    assert 1200 * abs(np.log2(pitch(x, s.f0) / s.f0)) < 15


@pytest.mark.parametrize("string", [0, 3])
def test_the_frets_make_the_sound_of_slap(string):
    assert brightness(play(string, 5, slapped(string), seconds=0.5)[0]) > brightness(play(string, 5, slapped(string), FREE, 0.5)[0]) + 4


def test_the_thumb_bounces_off_and_a_faster_one_hits_harder():
    soft, loud = (play(0, 3, slapped(0, level))[0] for level in (0.4, 1.0))
    start = int(0.02 * FS)               # afterwards, the frets limit the loud note
    assert np.std(loud[:start]) > 1.8 * np.std(soft[:start])
    late = loud[int(0.3 * FS):]          # a thumb that stayed would stop the string
    assert np.std(late) > 0.15 * np.std(loud[:int(0.1 * FS)])


@pytest.mark.parametrize("event", [Slap(0.0, 0, 12.0), Pluck(0.0, 0, 40.0, 0.0, slap.HOOK, slap.POP_PLACE)])
@pytest.mark.parametrize("hardness", [1e7, 1e8])
def test_violent_gestures_die_out(event, hardness):
    x, _, _ = play(0, 3, event, replace(FRETS, action=1.0e-3, fret_hardness=hardness), 2.4)
    parts = [np.std(p) for p in np.split(x, 3)]
    assert np.isfinite(x).all() and parts[0] > parts[1] > parts[2]


def test_a_hand_stops_a_slapped_string():
    x, _, _ = play(0, 3, slapped(0), events=[Damp(0.5, 0, 6.0)])
    assert np.std(x[int(1.0 * FS):]) < 0.05 * np.std(x[int(0.3 * FS):int(0.5 * FS)])


def test_fingers_on_a_fretted_bass_do_not_use_the_board():
    job = 1, (0, 3, 0, 0), 5.0, 0.2, ()
    assert not over_board(BASS)
    plain = replace(BASS, electric=replace(TWO_COIL_BASS, board=None))
    assert np.array_equal(render_note((BASS, *job)), render_note((plain, *job)))
    assert over_board(replace(BASS, technique="slap"))


def test_the_waveguide_refuses_a_slap():
    prepared = PreparedStrings(STRINGS, FS, solid_body("bass", [s.length for s in STRINGS]), [0.2] * 4, pickups=TWO_COIL_BASS.pickups)
    for event in (Slap(0.0, 0), slapped(3)):
        with pytest.raises((TypeError, ValueError)):
            StringSimulator(prepared).render(100, [event])


def test_a_phrase_slaps_pops_and_slurs():
    player = Player(tuple(STRINGS), Neck(BASS.tuning, CELLO, 20, 20, skip=0.0), FORCE, 0.17, BASS.profile, 0.9, 6.0)
    notes = [Note(0, 0.5, 33, "slap", string=1), Note(0.5, 0.5, 45, "pop", string=2), Note(1, 0.5, 47, "hammer", string=2)]
    events, _ = player.phrase(notes, 0.5, fretted=True)
    thumbs, pops = ([e for e in events if isinstance(e, kind)] for kind in (Slap, Pluck))
    assert len(thumbs) == len(pops) == 1
    assert pops[0].place == slap.POP_PLACE and pops[0].time < thumbs[0].time + 0.25


def test_the_preset_plays_and_old_presets_still_load(tmp_path):
    library = Library(user=tmp_path)
    doc = library.load("instrument", "slap_bass")
    strings, body = library.parts(doc)
    sounds = {}
    for technique in ("slap", "fingers"):
        doc["parameters"]["pluck"]["technique"] = technique
        assert ("Fingerboard" in [title for title, _ in instruments.fields(doc)]) == (technique == "slap")
        for what in ("note", "phrase"):
            sounds[technique, what] = audition.render(audition.Request(doc, strings, body, what=what))
            assert np.isfinite(sounds[technique, what]).all()
    assert not np.array_equal(sounds["slap", "note"], sounds["fingers", "note"])
    del doc["parameters"]["pluck"]["technique"], doc["parameters"]["fingerboard"]        # as written before slap
    assert np.array_equal(audition.render(audition.Request(doc, strings, body)), sounds["fingers", "note"])
