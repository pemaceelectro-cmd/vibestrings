"""Ensembles: seats, divisi, differences between musicians, and short renders."""
import copy
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python/tools"))
import quartet_midi  # noqa: E402
import render_ensemble  # noqa: E402

from vibestrings.calibration.pitch import period_cents  # noqa: E402
from vibestrings.ensemble import divisi, layout, listen, musician, render  # noqa: E402
from vibestrings.performance.score import Sound, load  # noqa: E402
from vibestrings.presets.fields import PresetError  # noqa: E402
from vibestrings.presets.library import Library  # noqa: E402


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    return Library(user=tmp_path_factory.mktemp("presets"))


@pytest.fixture(scope="module")
def orchestra(library):
    return library.build(library.load("ensemble", "symphonic_strings"))


def seconds(tick):
    return tick / 960


def notes(*rows):
    return [Sound(on, off, pitch, 0, 80) for on, off, pitch in rows]


# Presets

def test_the_orchestra_of_the_specification(orchestra):
    assert [s.players for s in orchestra.sections] == [16, 10, 10, 6, 4]


def broken(doc, path, value):
    doc = copy.deepcopy(doc)
    at = doc["parameters"]
    for key in path[:-1]:
        at = at[key]
    at[path[-1]] = value
    return doc


@pytest.mark.parametrize("path, value, message", [
    (("sections", 0, "players"), 0, "Players"),
    (("sections", 0, "players"), 80, "at most 100"),
    (("sections", 0, "instrument"), "grand_piano", "only bowed"),
    (("sections", 1, "id"), "violin_1", "same id"),
    (("sections", 4, "doubles", "section"), "horn", "to double"),
    (("sections", 0, "musicians"), [{"player": 17}], "not in the section"),
    (("sections", 0, "musicians"), [{"player": 1}, {"player": 1}], "twice"),
    (("sections", 0, "musicians"), [{"player": 1, "profile": "tired"}], "Profile"),
    (("sections", 0, "seats", "row_m"), 5.0, "does not fit"),
    (("sections",), [], "at least one"),
    (("room", "conductor_m"), [9.5, 47.0], "microphones"),
    (("room", "size_m"), [19.0, 7.0, 10.0], "does not fit|do not fit"),
    (("room", "size_m"), [19.0, 0.5, 10.0], "Length"),
    (("room", "walls"), "cheese", "Walls"),
    (("humanization", "amount"), 3.0, "Differences")])
def test_a_wrong_ensemble_is_refused(library, path, value, message):
    with pytest.raises(PresetError, match=message):
        library.build(broken(library.load("ensemble", "symphonic_strings"), path, value))


def test_an_ensemble_needs_its_instruments(library):
    with pytest.raises(PresetError, match="missing"):
        library.build(broken(library.load("ensemble", "duo"), ("sections", 0, "instrument"), "viol"))


# Seats

def test_seats_are_apart_and_on_their_side(library):
    for entry in library.list("ensemble"):
        ensemble = library.build(library.load("ensemble", entry.id))
        places = layout.seats(ensemble)
        everyone = np.array([p for seats in places.values() for p in seats])
        apart = np.linalg.norm(everyone[:, None] - everyone[None], axis=-1) + 10 * np.eye(len(everyone))
        assert len(everyone) == ensemble.players and apart.min() > 0.6
        if "cello" in places:
            assert np.mean([p[0] for p in places["violin_1"]]) < ensemble.conductor[0] < np.mean([p[0] for p in places["cello"]])


def test_the_first_desk_is_the_nearest(orchestra):
    first = np.array(layout.seats(orchestra)["violin_1"])[:, :2]
    distance = np.linalg.norm(first - orchestra.conductor, axis=1)
    assert np.all(np.diff(distance[::2]) > -1e-9) and distance[0] < 2.6
    assert first[0, 1] > first[1, 1]                      # the first player sits on the side of the hall


def test_a_seat_can_be_imposed(library):
    doc = broken(library.load("ensemble", "duo"), ("sections", 0, "musicians"), [{"player": 1, "seat_m": [2.0, 3.0, 1.5]}])
    assert layout.seats(library.build(doc))["violin_1"] == [(2.0, 3.0, 1.5)]


# Divisi

def test_a_line_is_played_by_all_and_a_chord_is_shared():
    line, low, high = notes((0, 480, 60), (480, 960, 64), (480, 960, 67))
    shares = divisi.share([line, low, high], 4)
    assert [[n.pitch for n in mine] for mine in shares] == [[60, 67], [60, 64], [60, 67], [60, 64]]


def test_a_slur_that_overlaps_is_one_line():
    assert [len(p) for p in divisi.passages(notes((0, 500, 60), (480, 960, 62)))] == [1, 1]


def test_a_held_note_and_a_moving_voice_are_two_lines():
    held = notes((0, 1920, 72), (0, 480, 60), (480, 960, 62), (960, 1440, 64))
    assert [[n.pitch for n in mine] for mine in divisi.share(held, 2)] == [[72], [60, 62, 64]]


def test_more_lines_than_players_are_all_played():
    shares = divisi.share(notes((0, 480, 60), (0, 480, 67), (0, 480, 76)), 2)
    assert sorted(n.pitch for mine in shares for n in mine) == [60, 67, 76]


def test_the_basses_double_the_cellos_within_their_range(orchestra):
    music = render.doubled(orchestra.sections, {"cello": notes((0, 480, 48), (480, 960, 36))})
    assert [n.pitch for n in music["bass"]] == [36, 36] and set(music) == {"cello", "bass"}
    own = render.doubled(orchestra.sections, {"cello": notes((0, 480, 48)), "bass": notes((0, 480, 31))})
    assert [n.pitch for n in own["bass"]] == [31]


# Musicians

def players(ensemble, section=0):
    s = ensemble.sections[section]
    return [musician.make(s.style, ensemble, s, rank, 1) for rank in range(s.players)]


def test_attacks_are_as_spread_as_in_measured_quartets(orchestra):
    """Wing et al. 2014: the attacks of a player against those of the first violin vary by 24 to 28 ms."""
    onsets = np.arange(200) * 0.6
    loose = np.array([musician.offsets(t, onsets) for _, t in players(replace(orchestra, synchronization=0.0))[1:]])
    apart = np.std(loose[:, None] - loose[None], axis=(1, 2))
    assert 0.018 < np.median(np.std((loose[1:] - loose[0]), axis=1)) < 0.030 and np.all(apart < 0.035)
    together = np.array([musician.offsets(t, onsets) for _, t in players(replace(orchestra, synchronization=1.0))])
    assert not together.any()


def test_attacks_keep_their_order_in_fast_notes(orchestra):
    onsets = np.arange(400) * 0.05
    for _, traits in players(replace(orchestra, amount=2.0, synchronization=0.0)):
        assert np.diff(onsets + musician.offsets(traits, onsets)).min() >= 0.6 * 0.05 - 1e-12


def test_a_musician_does_not_depend_on_the_others(orchestra):
    first = orchestra.sections[0]
    fewer = replace(orchestra, sections=(replace(first, players=3),))
    (a, one), (b, two) = players(orchestra)[2], players(fewer)[2]
    assert one == two and np.array_equal(a.player.body.freq, b.player.body.freq)
    assert len({t.seed for k in range(5) for _, t in players(orchestra, k)}) == 46


def test_wander_has_unit_spread_and_a_memory():
    x = musician.wander(np.random.default_rng(0), np.arange(20000) * 0.5, 4.0)
    assert np.std(x) == pytest.approx(0.96, abs=0.06)
    assert np.corrcoef(x[1:], x[:-1])[0, 1] == pytest.approx(np.exp(-0.5 / 4.0), abs=0.03)


# Sound

@pytest.fixture(scope="module")
def trio(orchestra):
    first = replace(orchestra.sections[0], players=3)
    return replace(orchestra, sections=(first,))


TUNE = notes((0, 960, 71), (960, 1920, 74))


def played(ensemble, folder, workers=2):
    done = render.perform(ensemble, {"violin_1": TUNE}, seconds, 480, 1920, folder, workers)
    return np.array(done.stems), done


def test_everyone_plays_in_tune_and_differently(trio, tmp_path):
    x, done = played(trio, tmp_path)
    assert done.who == [("violin_1", k) for k in range(3)] and len(done.scores) == 1
    off = np.array([[period_cents(y[int((t + 0.4) * 48000):int((t + 0.95) * 48000)], 48000, 440 * 2 ** ((p - 69) / 12))[0]
                     for t, p in ((render.LEAD, 71), (render.LEAD + 1, 74))] for y in x])
    assert np.abs(off).max() < 25 and np.ptp(off, axis=0).min() > 0.5
    assert np.abs(np.corrcoef(x)[np.triu_indices(3, 1)]).max() < 0.9
    (tmp_path / "again").mkdir()
    again, _ = played(trio, tmp_path / "again", workers=1)
    assert np.array_equal(x, again)                       # the same seed, whatever the number of processes


def test_without_differences_they_play_alike(trio, tmp_path):
    same = replace(trio, amount=0.0, sections=(replace(trio.sections[0], players=2, musicians=()),))
    x, _ = played(same, tmp_path)
    # Only the small random gestures of any player are left.
    assert np.std(x[0]) == pytest.approx(np.std(x[1]), rel=0.3)
    one, two = (musician.make(same.sections[0].style, same, same.sections[0], k, 1)[0].player for k in range(2))
    assert np.array_equal(one.body.freq, two.body.freq) and one.force == two.force


def test_the_mix_puts_them_on_their_side(orchestra):
    count = 4800
    stems = np.zeros((2, count), dtype=np.float32)
    stems[:, 100] = 1.0
    left = render.Performance(stems[:1], [("violin_1", 0)], [0], [], 1)
    right = render.Performance(stems[:1], [("bass", 0)], [0], [], 1)
    for done, side in ((left, 0), (right, 1)):
        out = render.mix(orchestra, done, tail=0.0)[:, :2200]
        assert np.sum(out[side] ** 2) > 1.3 * np.sum(out[1 - side] ** 2)


def test_nothing_to_play_or_an_unknown_section(trio, tmp_path):
    with pytest.raises(ValueError, match="no note"):
        render.perform(trio, {}, seconds, 480, 1920, tmp_path)
    with pytest.raises(ValueError, match="no section horn"):
        render.perform(trio, {"horn": TUNE}, seconds, 480, 1920, tmp_path)


# The tool

def test_tracks_go_to_sections(orchestra, tmp_path):
    path = tmp_path / "a.mid"
    path.write_bytes(quartet_midi.midi(17, 18))
    groups, *_ = load(path, together=False)
    given = render_ensemble.assign(orchestra.sections, groups)
    assert list(given) == ["violin_1", "violin_2", "viola", "cello"] and given["violin_1"][0].pitch == 74
    chosen = render_ensemble.assign(orchestra.sections, groups, render_ensemble.parts(["viola=1,4"]))
    assert {n.voice for n in chosen["viola"]} == {0, 3}
    with pytest.raises(ValueError, match="no note in track 9"):
        render_ensemble.assign(orchestra.sections, groups, {"viola": [9]})
    with pytest.raises(ValueError, match="cannot read"):
        render_ensemble.parts(["viola"])


def test_two_sections_in_unison_keep_their_notes(tmp_path):
    from test_midi import note, write
    path = write(tmp_path / "a.mid", [note(0, 480, 60), note(0, 480, 60)])
    assert len(load(path)[0][0]) == 1 and len(load(path, together=False)[0][0]) == 2


# Listening in the editors

def heard_by(library, microphones, **kw):
    doc = library.load("ensemble", "duo")
    parts = {}
    for id_ in ("violin", "cello"):
        instrument = library.load("instrument", id_)
        parts[id_] = instrument, *library.parts(instrument)
    return listen.EnsembleRequest(doc, library.load("microphones", microphones), parts, "note", **kw)


def test_only_what_changed_is_computed_again(library, tmp_path, monkeypatch):
    calls, perform = [], render.perform
    monkeypatch.setattr(render, "perform", lambda *a, **k: calls.append(1) or perform(*a, **k))
    listener = listen.Listener(tmp_path)
    near = listener.render(heard_by(library, "chamber_ortf"))
    far = heard_by(library, "hall_blumlein")
    far.ensemble["parameters"]["room"]["ceiling"] = "concrete"
    far.ensemble["parameters"]["sections"][0]["level_db"] = -3.0
    assert near.shape[1] == 2 and not np.allclose(listener.render(far)[:20000], near[:20000])
    alone = [listener.render(heard_by(library, "chamber_ortf", section=s)) for s in ("violin_1", "cello")]
    assert len(calls) == 1 and np.allclose(sum(alone), near, atol=1e-3 * np.abs(near).max())
    changed = heard_by(library, "chamber_ortf")
    changed.ensemble["parameters"]["humanization"]["seed"] = 2
    listener.render(changed)
    assert len(calls) == 2


def test_every_section_has_a_note_it_can_play(library):
    for id_ in ("string_quartet", "symphonic_strings"):
        sections = library.build(library.load("ensemble", id_)).sections
        for what in ("note", "phrase"):
            for s, sounds in zip(sections, listen.music(sections, what).values()):
                low, high = render._range(s.style.player)
                assert all(low <= n.pitch <= high for n in sounds), s.name
