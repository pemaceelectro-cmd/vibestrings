"""Presets: files, validation, round trip, and the same instruments as the definitions in the code."""
import copy
import json
import sys
from dataclasses import fields, is_dataclass, replace
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python" / "tools"))

import build_presets  # noqa: E402
from play_midi import STYLES  # noqa: E402
from pluck_midi import INSTRUMENTS  # noqa: E402

from vibestrings.instruments.grand_piano import PianoSettings  # noqa: E402
from vibestrings.instruments.harpsichord import HarpsichordSettings  # noqa: E402
from vibestrings.model.definitions import load_string  # noqa: E402
from vibestrings.performance.one_note import render_note  # noqa: E402
from vibestrings.presets import bodies, library, strings  # noqa: E402
from vibestrings.presets.fields import PresetError  # noqa: E402


@pytest.fixture
def lib(tmp_path):
    return library.Library(user=tmp_path / "presets")


def alike(a, b, skip=()):
    if isinstance(a, np.ndarray):
        return np.array_equal(a, b)
    if is_dataclass(a):
        return type(a) is type(b) and all(f.name in skip or alike(getattr(a, f.name), getattr(b, f.name), skip) for f in fields(a))
    if isinstance(a, (tuple, list)):
        return len(a) == len(b) and all(alike(x, y, skip) for x, y in zip(a, b))
    return a == b


def test_every_factory_preset_loads_and_is_in_canonical_form(lib):
    assert lib.problems == []
    assert [len(lib.list(t)) for t in ("string", "body", "instrument")] == [41, 10, 14]
    for type_ in ("body", "instrument"):
        for entry in lib.list(type_):
            assert entry.path.read_text(encoding="utf-8") == library.text_of(lib.load(type_, entry.id))
    for type_ in library.FOLDERS:
        for entry in lib.list(type_):
            lib.build(lib.load(type_, entry.id))


def test_files_are_those_of_the_reference_definitions(lib):
    for doc in build_presets.documents():
        assert lib.load(doc["type"], doc["id"]) == json.loads(library.text_of(doc))


@pytest.mark.parametrize("id_", list(build_presets.SOUNDS))
def test_presets_give_the_same_instruments_as_the_code(lib, id_):
    _, tool, *_ = build_presets.SOUNDS[id_]
    made, p = lib.build(lib.load("instrument", id_)), INSTRUMENTS[tool]
    if p.electric:       # the neck is named in the code, and described in the preset
        assert made.plucked.electric.neck == build_presets.mb.SOLID[p.electric.neck]
        p = replace(p, electric=replace(p.electric, neck=made.plucked.electric.neck))
    assert alike(p, made.plucked)
    assert (made.bowed is None) == (tool not in STYLES)
    if made.bowed:
        # The tools leave the pizzicato of a bowed phrase at the values of the violin.
        assert alike(STYLES[tool], made.bowed, skip=("pluck_place", "pluck_force", "pluck_damping", "distance"))
        assert np.array_equal(np.broadcast_to(STYLES[tool].player.distance, 4), made.bowed.player.distance)


def test_the_piano_is_the_same(lib):
    assert lib.build(lib.load("instrument", "grand_piano")).piano == PianoSettings()


def test_the_harpsichord_is_the_same(lib):
    assert lib.build(lib.load("instrument", "harpsichord")).harpsichord == HarpsichordSettings()


@pytest.mark.parametrize("id_, other", [("harpsichord", "grand_piano"), ("grand_piano", "harpsichord")])
def test_a_keyboard_needs_its_own_soundboard(lib, id_, other):
    doc = lib.load("instrument", id_)
    doc["references"]["body"] = other
    with pytest.raises(PresetError, match="soundboard"):
        lib.build(doc)


def test_a_preset_sounds_exactly_like_the_code(lib):
    made = lib.build(lib.load("instrument", "classical_guitar")).plucked
    job = 2, (0, 2, 2, 1, 0, 0), 2.0, 0.2, ()
    assert np.array_equal(render_note((made, *job)), render_note((INSTRUMENTS["guitar"], *job)))


@pytest.mark.parametrize("type_, id_", [("string", "bass_e1"), ("string", "violin_g3"), ("body", "violin"),
                                        ("body", "grand_piano"), ("body", "harpsichord"), ("instrument", "harpsichord"), ("instrument", "cello"), ("instrument", "fretless_bass"), ("instrument", "slap_bass")])
def test_round_trip_keeps_everything(lib, type_, id_):
    doc = lib.load(type_, id_)
    doc.update(id="mine", name="Mine é", future={"kept": [1, 2.5, None]})
    doc["parameters"]["unknown"] = "kept too"
    path = lib.save(doc)
    again = library.Library(user=lib.user)
    assert again.load(type_, "mine") == doc
    assert again.save(again.load(type_, "mine")) == path
    assert path.read_text(encoding="utf-8") == library.text_of(doc)
    assert [p.name for p in path.parent.iterdir()] == [path.name]            # no temporary file left


def test_factory_presets_are_never_written(lib):
    with pytest.raises(PresetError, match="protected"):
        lib.save(lib.load("string", "violin_g3"))
    assert not lib.user.exists()


def test_a_failed_write_leaves_the_old_file(lib, monkeypatch):
    doc = lib.load("string", "violin_g3")
    doc["id"] = "mine"
    path = lib.save(doc)
    before = path.read_text(encoding="utf-8")
    monkeypatch.setattr(library.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("disk")))
    doc["name"] = "Other"
    with pytest.raises(OSError):
        lib.save(doc)
    assert path.read_text(encoding="utf-8") == before and len(list(path.parent.iterdir())) == 1
    assert lib.load("string", "mine")["name"] == "Violin G3"


@pytest.mark.parametrize("change, message", [
    (lambda d: d.update(schema_version=9), "newer VibeStrings"), (lambda d: d.pop("name"), "no name"),
    (lambda d: d.update(id="../up"), "small letters"), (lambda d: d.pop("parameters"), "no parameters"),
    (lambda d: d["parameters"].update(length_m="long"), "must be a number"),
    (lambda d: d["parameters"].update(length_m=-1), "outside"), (lambda d: d["parameters"].pop("length_m"), "missing"),
    (lambda d: d["parameters"].update(bending_stiffness_n_m2=0.09, f0_hz=60.0), "tension")])
def test_bad_strings_are_refused_with_a_reason(lib, change, message):
    doc = lib.load("string", "violin_g3")
    doc["id"] = "mine"
    change(doc)
    with pytest.raises(PresetError, match=message):
        lib.save(doc)


@pytest.mark.parametrize("change, message", [
    (lambda p: p["strings"][0].update(string="nothing"), "missing"), (lambda p: p["strings"].pop(), "4 strings"),
    (lambda p: p["strings"][0].update(open_note=80), "lowest to the highest"), (lambda p: p.pop("pluck"), "missing"),
    (lambda p: p["bow"].update(speed_m_per_s=0), "outside")])
def test_bad_instruments_are_refused_with_a_reason(lib, change, message):
    doc = lib.load("instrument", "violin")
    change(doc["parameters"])
    with pytest.raises(PresetError, match=message):
        lib.build(doc)


def test_an_instrument_refuses_a_body_of_another_family(lib):
    doc = lib.load("instrument", "violin")
    doc["references"]["body"] = "solid_guitar"
    with pytest.raises(PresetError, match="acoustic"):
        lib.build(doc)


def test_a_broken_file_is_reported_and_the_others_load(lib):
    folder = lib.user / "strings"
    folder.mkdir(parents=True)
    (folder / "bad.string.json").write_text("{", encoding="utf-8")
    (folder / "nan.string.json").write_text('{"schema_version": 2, "type": "string", "id": "x", "name": "x", "parameters": {"a": NaN}}')
    lib.refresh()
    assert len(lib.problems) == 2 and len(lib.list("string")) == 41


def test_a_file_loader_and_the_library_agree(lib):
    for entry in lib.list("string"):
        assert load_string(entry.path) == strings.build(lib.load("string", entry.id))


# --- bodies

@pytest.mark.parametrize("id_", ["violin", "classical_guitar", "grand_piano", "harpsichord"])
def test_computed_modes_follow_the_size_and_edited_ones_stay(lib, id_):
    doc = lib.load("body", id_)
    before = bodies.computed_modes(doc)
    key, values, _ = before[4]
    mine = (values[0] * 1.03, 77.0, *values[2:])
    bodies.edit_mode(doc, key, mine)
    if id_ == "violin":
        feet = copy.deepcopy(doc["parameters"]["feet"])
    side = "length_m"
    bodies.resize(doc, (side,), doc["parameters"][side] * 0.8)
    after = {k: (v, edited) for k, v, edited in bodies.computed_modes(doc)}
    assert after[key][1] and np.allclose(after[key][0], mine, rtol=1e-12)
    others = [(v[0], after[k][0][0]) for k, v, _ in before if k != key and k in after and k[0] != "ribs"]
    assert len(others) > 10 and all(new >= old for old, new in others) and np.mean([new / old for old, new in others]) > 1.05
    if id_ == "violin":
        assert doc["parameters"]["feet"]["along_m"] == pytest.approx(0.8 * feet["along_m"])
    lib.build(doc)
    bodies.release_mode(doc, key)
    assert not any(edited for *_, edited in bodies.computed_modes(doc))


@pytest.mark.parametrize("id_", ["violin", "classical_guitar", "grand_piano", "harpsichord"])
def test_an_edit_with_the_computed_values_changes_nothing(lib, id_):
    doc = lib.load("body", id_)
    usual = lib.build(doc)
    for key, values, _ in bodies.computed_modes(doc)[3:6]:
        bodies.edit_mode(doc, key, values)
    edited = lib.build(doc)
    for name in ("freq", "q_factor", "mass", "radiation"):
        assert np.allclose(getattr(edited, name), getattr(usual, name), rtol=1e-6, atol=1e-9)


def test_the_damping_of_an_edited_guitar_mode_is_heard_in_the_body(lib):
    doc = lib.load("body", "classical_guitar")
    usual = lib.build(doc)
    key, values, _ = bodies.computed_modes(doc)[10]
    bodies.edit_mode(doc, key, (values[0], 400.0, *values[2:]))
    changed = lib.build(doc)
    assert np.max(changed.q_factor / usual.q_factor) > 1.3 and np.all(changed.q_factor > 0)


# --- instruments given to someone else

def test_a_bundle_brings_its_strings_and_body(lib, tmp_path):
    string = lib.load("string", "violin_g3")
    string.update(id="my_g", name="My G")
    lib.save(string)
    doc = lib.load("instrument", "violin")
    doc["parameters"]["strings"][0]["string"] = "my_g"
    file = json.loads(library.text_of(lib.bundle(doc)))
    other = library.Library(user=tmp_path / "other")
    clash = other.load("string", "violin_d4")
    clash.update(id="my_g", name="Another G")
    other.save(clash)
    got = other.unpack(file)
    assert got["parameters"]["strings"][0]["string"] == "my_g_2" and "embedded" not in got
    assert [e.id for e in other.list("string") if not e.factory] == ["my_g", "my_g_2"]
    assert alike(other.build(got), lib.build(doc), skip=("id",))


# --- microphones

def test_every_microphone_preset_fits_its_ensembles(lib):
    for entry in lib.list("microphones"):
        setup = lib.build(lib.load("microphones", entry.id))
        assert setup.microphones()
        for other in ("symphonic_strings",) if entry.id.startswith("hall") else ("string_quartet", "duo", "solo_violin"):
            doc = lib.load("ensemble", other)
            doc["references"]["microphones"] = entry.id
            lib.scene(doc)


@pytest.mark.parametrize("change, message", [
    (lambda p: p["array"].update(kind="Moon"), "Array"), (lambda p: p["array"]["channels"].pop(), "channels are needed"),
    (lambda p: p["array"].pop("yaw_deg"), "missing"), (lambda p: p["spots"][0].update(delay_s=3.0), "Delay"),
    (lambda p: p["spots"][0].update(pattern="round"), "Pattern"), (lambda p: p["spots"][0].update(position_m=[0, 1]), "Height"),
    (lambda p: [c.update(on=False) for c in p["array"]["channels"] + p["spots"]], "must be on"),
    (lambda p: p.pop("spots"), "not complete")])
def test_bad_microphones_are_refused_with_a_reason(lib, change, message):
    doc = lib.load("microphones", "hall_decca_spots")
    change(doc["parameters"])
    with pytest.raises(PresetError, match=message):
        lib.build(doc)


def test_an_aligned_spot_is_heard_with_the_array(lib):
    """The nearest player reaches the desk at the same time through both."""
    from vibestrings.ensemble.layout import seats
    doc = lib.load("ensemble", "symphonic_strings")
    doc["references"]["microphones"] = "hall_decca_spots"
    scene = lib.scene(doc)
    everyone = np.array([p for places in seats(scene).values() for p in places])
    middle = np.array([*scene.conductor, 0]) + scene.microphones.position
    for mic in scene.microphones.microphones(scene.conductor)[3:]:
        distance = np.linalg.norm(everyone - mic.position, axis=1)
        near = everyone[np.argmin(distance)]
        assert distance.min() / 343 + mic.delay == pytest.approx(np.linalg.norm(near - middle) / 343, abs=2e-5)


def test_an_ensemble_written_before_the_microphone_presets(lib):
    """It described its pair itself: the same sound comes out."""
    new = lib.load("ensemble", "string_quartet")
    old = copy.deepcopy(new)
    del old["references"]
    old["parameters"]["room"] = {"space": "chamber_hall", "conductor_m": [6.15, 4.5]}
    old["parameters"]["microphones"] = {"pair": "ORTF", "distance_m": 2.8, "height_m": 1.8}
    a, b = lib.scene(old), lib.scene(new)
    assert a.room == b.room and a.microphones.microphones(a.conductor) == b.microphones.microphones(b.conductor)


def test_an_ensemble_is_given_with_its_instruments_and_microphones(lib, tmp_path):
    string, instrument, mics = lib.load("string", "violin_g3"), lib.load("instrument", "violin"), lib.load("microphones", "chamber_ortf")
    string.update(id="my_g", name="My G")
    lib.save(string)
    instrument.update(id="mine", name="Mine")
    instrument["parameters"]["strings"][0]["string"] = "my_g"
    lib.save(instrument)
    mics.update(id="near", name="Near")
    lib.save(mics)
    doc = lib.load("ensemble", "duo")
    doc["parameters"]["sections"][0]["instrument"] = "mine"
    doc["references"]["microphones"] = "near"
    other = library.Library(user=tmp_path / "other")
    clash = other.load("microphones", "hall_xy")
    clash.update(id="near", name="Another")
    other.save(clash)
    got = other.unpack(json.loads(library.text_of(lib.bundle(doc))))
    assert got["references"]["microphones"] == "near_2" and [e.id for e in other.list("instrument") if not e.factory] == ["mine"]
    assert other.scene(got).microphones == lib.scene(doc).microphones
    other.build(got)
    with pytest.raises(PresetError, match="no other preset"):
        other.unpack({**mics, "embedded": [string]})
