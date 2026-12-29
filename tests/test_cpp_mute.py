"""The mute of the plug-in: the bridge of a bowed instrument with a mass on it, as in the scores rendered offline."""
import numpy as np
import pytest

from test_cpp_engine import built, files  # noqa: F401
from test_cpp_section import level, scene
from vibestrings.live.engine import Engine
from vibestrings.plugin import container
from vibestrings.plugin.restore import load

MUTE, PLAYERS, SUSTAIN, PIZZICATO = 26, 21, 10, 5
STILL = [(0, "controller", 77, 0)]


def bands(x):
    """dB under and over 1500 Hz."""
    power, f = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2, np.fft.rfftfreq(len(x), 1 / 48000)
    return np.array([10 * np.log10(power[(f >= a) & (f < b)].sum()) for a, b in ((100, 1500), (1500, 8000))])


@pytest.mark.parametrize("name, kind", [("pizzicato", PIZZICATO), ("arco sustain", SUSTAIN)])
def test_same_sound_as_python(built, files, tmp_path, name, kind):  # noqa: F811
    """The start of a note: a bow is chaotic later on."""
    path, note, n = files("bowed"), 64, 4096 if kind == SUSTAIN else 24576
    engine, out = Engine(load(path, muted=True), 48000), np.zeros((n, 2))
    for message in (("control", "vibrato", 0.0), ("articulation", name), ("on", note, 90)):
        engine.tell(message)
    for at in range(0, n, 256):
        engine.process(out[at:at + 256])
    got = scene(built, path, [*STILL, (0, "set", MUTE, 1), (0, "articulation", kind), (0, "on", note, 90)], n, tmp_path)
    assert np.max(np.abs(got - out)) < 1e-3 * np.max(np.abs(out))


@pytest.mark.parametrize("players", [1, 3])
def test_darker_and_softer(built, files, tmp_path, players):  # noqa: F811
    def play(mute):
        messages = [*STILL, (0, "set", PLAYERS, players), (0, "set", MUTE, mute), (0, "articulation", SUSTAIN), (0, "on", 69, 90)]
        return bands(scene(built, files("bowed"), messages, 72000, tmp_path)[24000:].sum(1))

    low, high = play(1) - play(0)
    assert low < -3 and high < low - 3


def test_put_on_and_taken_off_between_two_notes(built, files, tmp_path):  # noqa: F811
    messages = [*STILL, (0, "articulation", SUSTAIN)]
    for k, mute in enumerate((0, 1, 0)):
        messages += [(48000 * k, "set", MUTE, mute), (48000 * k + 4800, "on", 69, 90), (48000 * k + 28800, "off", 69)]
    x = scene(built, files("bowed"), messages, 144000, tmp_path)
    open_, muted, again = (level(x[48000 * k + 14400:48000 * k + 28800]) for k in range(3))
    assert muted < open_ - 4 and abs(again - open_) < 2


def test_a_file_from_before_the_mute_plays_without_it(built, files, tmp_path):  # noqa: F811
    path = tmp_path / "old.vsinst"
    old = {name: x for name, x in container.read(files("bowed")).items() if not name.startswith("muted/")}
    path.write_bytes(container.pack(old))
    notes = [*STILL, (0, "on", 69, 90)]
    np.testing.assert_array_equal(scene(built, path, [(0, "set", MUTE, 1), *notes], 24000, tmp_path), scene(built, files("bowed"), notes, 24000, tmp_path))
