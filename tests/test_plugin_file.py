"""The file for the plug-in: it holds all that the strings need, and a damaged one is refused."""
import shutil
import struct
import subprocess
import zlib
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from vibestrings.instruments.grand_piano import Piano
from vibestrings.instruments.harpsichord import Harpsichord
from vibestrings.live import rig, server
from vibestrings.live.bank import StringBank
from vibestrings.live.boards import BoardBank
from vibestrings.live.engine import Engine
from vibestrings.live.keyboards import LiveHarpsichord, LivePiano
from vibestrings.live.strings import LiveBowed, LivePlucked
from vibestrings.plugin import container
from vibestrings.plugin.export import HOSTS, entries, export
from vibestrings.plugin.restore import load, restore
from vibestrings.presets import instruments
from vibestrings.presets.library import Library, parse

CPP = Path(__file__).resolve().parents[1] / "cpp"
KINDS = {"plucked": "classical_guitar", "electric": "two_coil_bass", "board": "fretless_bass", "bowed": "violin", "piano": "grand_piano",
         "harpsichord": "harpsichord"}


def small(kind, name=None):
    """(kit, presets) of an instrument reduced to a few stops or keys, so that it is soon ready."""
    library = Library()
    doc = library.load("instrument", name or KINDS[kind])
    parts = library.parts(doc)
    made, ready = instruments.build(doc, *parts), lambda text: None
    if kind == "piano":
        kit = rig.Kit("piano", 48000, {"piano": Piano((28, 40, 52), silent=(64, 70), settings=made.piano)}, lowest=48, highest=72, stereo=True,
                      controls=LivePiano.controls)
        return kit, (doc, *parts)
    if kind == "harpsichord":
        kit = rig.Kit("harpsichord", 48000, {"harpsichord": Harpsichord((20, 32, 44), made.harpsichord)}, lowest=48, highest=72, stereo=True,
                      controls=LiveHarpsichord.controls)
        return kit, (doc, *parts)
    p = replace(made.plucked, reach=5, top_reach=5)
    common = dict(lowest=p.tuning[0], highest=p.tuning[-1] + 5, articulations=LivePlucked.articulations, controls=LivePlucked.controls)
    if kind == "board":
        bank = BoardBank(p, 96000)
        bank.cents[2, 0], bank.cents[1, 3] = 4.0, -7.0             # the pegs and the finger, as `rig._tune` leaves them
        return rig.Kit("board", 96000, {"plucked": p, "bank": bank}, **common), (doc, *parts)
    bank = rig._plucked_bank(p, 96000 if p.electric or kind == "bowed" else 48000, map, ready)
    kit = rig.Kit("plucked", bank.fs, {"plucked": p, "bank": bank}, gain=2.5, **common)
    if kind == "bowed":
        style = replace(made.bowed, player=replace(made.bowed.player, reach=5, top_reach=5))
        bow = rig._bowed_bank(style.player, map, ready)
        bow.cents[1, 3] = -7.0
        kit = rig.Kit("bowed", 96000, {"plucked": p, "pizzicato": bank, "style": style, "bank": bow},
                      **{**common, "articulations": LiveBowed.articulations, "controls": LiveBowed.controls})
    return kit, (doc, *parts)


@pytest.fixture(scope="module", params=KINDS)
def one(request):
    return small(request.param)


@pytest.fixture(scope="module")
def guitar():
    return small("plucked")


def perform(kit):
    """Every articulation and control, some notes, the wheel: what the engine gives at 48 kHz."""
    engine, block, out = Engine(kit, 48000), np.zeros((256, 2)), []

    def go(blocks):
        for _ in range(blocks):
            engine.process(block)
            out.append(block.copy())

    middle = kit.lowest + 12 if kit.stereo else (kit.lowest + kit.highest) // 2
    notes = (kit.lowest, middle, kit.highest)
    for name in kit.articulations or ("",):
        engine.tell(("articulation", name))
        for note in notes:
            engine.tell(("on", note, 95))
            go(5)
        for note in notes:
            engine.tell(("off", note))
        go(3)
    for name in kit.controls:
        engine.tell(("control", name, 0.9))
        engine.tell(("on", middle, 80))
        go(4)
    for message in (("bend", 0.7), ("circuit", {"tone": 0.4}), ("panic",)):
        engine.tell(message)
        go(4)
    assert not engine.faults, engine.failure
    return np.concatenate(out)


def test_the_file_alone_gives_the_same_sound(one, tmp_path, monkeypatch):
    kit, presets = one
    path = tmp_path / "one.vsinst"
    size = export(path, *presets, kit=kit)
    assert path.stat().st_size == size and list(tmp_path.iterdir()) == [path]

    def computed(*a, **k):
        raise AssertionError("something was computed again")
    monkeypatch.setattr(StringBank, "__init__", computed)
    monkeypatch.setattr(BoardBank, "__init__", computed)
    again = load(path)
    assert (again.kind, again.fs, again.gain, again.lowest, again.highest) == (kit.kind, kit.fs, kit.gain, kit.lowest, kit.highest)
    wanted, got = perform(kit), perform(again)
    assert np.max(np.abs(wanted)) > 1e-4
    # The noise of the keys is added in another order, and Numba compiles the kernels once more for arrays that are read only: the last
    # bits can differ.
    np.testing.assert_allclose(got, wanted, rtol=0, atol=1e-9 * np.max(np.abs(wanted)))


def test_export_does_not_touch_the_instrument_that_plays(guitar):
    kit, presets = guitar
    engine, block = Engine(kit, 48000), np.zeros((256, 2))
    engine.tell(("on", kit.highest, 100))
    engine.process(block)
    before = {name: getattr(kit.parts["bank"].live, name).copy() for name in ("dist", "far_delay", "loss", "ap_coef", "torsion", "share")}
    used = list(kit.parts["bank"].used)
    entries(kit, *presets)
    assert any(used) and kit.parts["bank"].used == used
    for name, x in before.items():
        np.testing.assert_array_equal(getattr(kit.parts["bank"].live, name), x)


def test_what_the_file_says_of_the_instrument(guitar):
    kit, (doc, strings, body) = guitar
    e = container.unpack(container.pack(entries(kit, doc, strings, body)))
    assert e["id"] == "classical_guitar" and e["kind"] == "plucked" and e["articulations"].split("\n") == list(LivePlucked.articulations)
    preset = parse(e["preset"])
    assert {k: v for k, v in preset.items() if k != "embedded"} == doc and preset["embedded"] == [*strings.values(), body]
    assert e["strings/set/loss"].shape[:2] == (len(e["strings/first_stop"]), 6)
    for host in HOSTS:
        up, down = e[f"resample/{host}/up"], e[f"resample/{host}/down"]
        assert kit.fs * up == host * down and (f"resample/{host}/bank" in e) == (up != down)


def test_types_do_not_depend_on_the_values(guitar):
    kit, presets = guitar
    whole = replace(kit.parts["plucked"], force=(2,) * 6, damping=5, angle=1)
    e = container.unpack(container.pack(entries(replace(kit, gain=1, fs=48000, parts={**kit.parts, "plucked": whole}), *presets)))
    assert all(e[name].dtype.kind == "f" for name in ("fs", "gain", "pluck/force", "pluck/damping", "pluck/angle", "strings/fs"))


def test_types_shapes_and_equal_arrays():
    x = np.arange(24.0).reshape(2, 3, 4)
    data = container.pack({"b": x, "a": 3, "c": "é", "d": x.copy(), "e": np.zeros((0, 5)), "f": [True, False], "g": 0.5})
    e = container.unpack(data)
    np.testing.assert_array_equal(e["b"], x)
    np.testing.assert_array_equal(e["d"], x)
    assert e["a"].item() == 3 and e["a"].shape == () and e["c"] == "é" and e["e"].shape == (0, 5) and e["f"].tolist() == [1, 0] and e["g"] == 0.5
    assert len(container.pack({"b": x, "d": x})) < len(container.pack({"b": x, "d": x + 1}))
    with pytest.raises(container.FileError):
        container.pack({"a": np.nan})
    with pytest.raises(TypeError):
        container.pack({"a": np.array([None])})


def damaged(data):
    """Files that must be refused: (what is wrong, bytes)."""
    middle = len(data) // 2
    return [("cut", data[:-1]), ("empty", b""), ("header only", data[:64]), ("one bit", data[:middle] + bytes([data[middle] ^ 1]) + data[middle + 1:]),
            ("another program", b"RIFF" + data[4:]), ("newer", data[:8] + struct.pack("<I", 99) + data[12:]),
            ("number of entries", data[:12] + struct.pack("<I", 2**31) + data[16:]), ("longer", data + b"\0")]


def test_damaged_files_are_refused():
    data = container.pack({"a": np.arange(100.0), "b": "text"})
    for what, bad in damaged(data):
        with pytest.raises(container.FileError):
            container.unpack(bad)
            pytest.fail(what)


@pytest.fixture(scope="module")
def inspect(tmp_path_factory):
    """The C++ reader, compiled."""
    compiler = shutil.which("c++") or shutil.which("g++") or shutil.which("clang++")
    if not compiler:
        pytest.skip("no C++ compiler")
    out = tmp_path_factory.mktemp("cpp") / "inspect"
    subprocess.run([compiler, "-std=c++17", "-O1", "-g", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                    "-o", out, CPP / "tools" / "inspect_instrument.cpp"], check=True)
    return lambda path, *a: subprocess.run([out, path, *a], capture_output=True, text=True)


def test_cpp_reads_what_python_wrote(guitar, inspect, tmp_path):
    kit, presets = guitar
    path = tmp_path / "guitare été.vsinst"
    export(path, *presets, kit=kit)
    run = inspect(path, "--all")
    assert run.returncode == 0, run.stderr
    wanted, lines = container.read(path), run.stdout.splitlines()
    assert len(lines) == len(wanted)
    for line in lines:
        name, kind, shape, total = line.split(" ")
        x = wanted[name]
        x = np.frombuffer(x.encode("utf-8"), np.uint8) if isinstance(x, str) else x
        assert shape == ("x".join(map(str, x.shape)) or "-"), name
        assert float(total) == pytest.approx(float(np.sum(x, dtype=float)), rel=1e-9, abs=1e-9), name
    assert "notes 40 to 69" in inspect(path).stdout


def test_cpp_refuses_damaged_files(inspect, tmp_path):
    data = container.pack({"a": np.arange(100.0), "b": "text"})
    table = bytearray(data)
    struct.pack_into("<Q", table, 64 + 64 + 8, 10**12)         # a shape larger than its data, with a sum that agrees
    struct.pack_into("<I", table, 24, zlib.crc32(bytes(table[64:])))
    for k, (what, bad) in enumerate([*damaged(data), ("shape", bytes(table))]):
        path = tmp_path / f"{k}.vsinst"
        path.write_bytes(bad)
        run = inspect(path)
        assert run.returncode == 1 and run.stderr.strip(), what
    assert inspect(tmp_path / "missing.vsinst").returncode == 1


def test_server_exports_the_instrument_that_plays_without_preparing_it_again(guitar, tmp_path, monkeypatch):
    kit, presets = guitar
    sent, calls = [], []
    s = server.Server(type("Pipe", (), {"send": staticmethod(sent.append)}), sd=object())
    monkeypatch.setattr(rig, "load", lambda *a: calls.append(1) or kit)
    s.do("export", str(tmp_path / "a.vsinst"), *presets)
    assert calls == [1] and sent[-1]["error"] == "" and sent[-1]["size"] == (tmp_path / "a.vsinst").stat().st_size
    s.kit, s.made_from = kit, presets
    s.do("export", str(tmp_path / "b.vsinst"), *presets)
    assert calls == [1] and (tmp_path / "b.vsinst").read_bytes() == (tmp_path / "a.vsinst").read_bytes()
    s.do("export", str(tmp_path / "missing" / "c.vsinst"), *presets)
    assert sent[-1]["what"] == "exported" and sent[-1]["error"]


def test_restore_reads_numbers_not_objects(guitar):
    """A file never runs code: everything in it is an array or a text."""
    kit, presets = guitar
    e = container.unpack(container.pack(entries(kit, *presets)))
    assert all(isinstance(x, (str, np.ndarray)) and (isinstance(x, str) or x.dtype.kind in "fi") for x in e.values())
    assert restore(e).kind == "plucked"
