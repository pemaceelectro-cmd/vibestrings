"""What the plug-in plays when a key of the harpsichord is let go."""
from pathlib import Path

import numpy as np

from test_cpp_engine import built  # noqa: F401
from test_cpp_section import level, scene
from vibestrings.plugin.container import read, write

FILE = Path(__file__).resolve().parents[1] / "instruments/harpsichord.vsinst"
OFF, KEY = 72000, 82             # the noise of the key bottom is over


def release(built, path, folder):  # noqa: F811
    """Levels every 20 ms, from the moment the key is let go."""
    x = scene(built, path, [(0, "on", KEY, 90), (OFF, "off", KEY)], OFF + 9600, folder)[OFF:]
    x = np.diff(x, 2, axis=0, append=x[-2:])           # the high frequencies, those of a click
    return [level(x[k:k + 960]) for k in range(0, 9600, 960)]


def test_the_sound_fades_without_a_second_click(built, tmp_path):  # noqa: F811
    now = release(built, FILE, tmp_path)
    assert max(now[4:]) < now[2] and now[-1] < now[0] - 15


def test_the_noise_of_a_short_note_fades_and_is_not_cut(built, tmp_path):  # noqa: F811
    x = np.diff(scene(built, FILE, [(0, "on", KEY, 90), (9600, "off", KEY)], 52800, tmp_path), 2, axis=0)
    levels = [level(x[k:k + 960]) for k in range(14400, 51840, 960)]       # until the last blow is over, and a little after
    assert max(a - b for a, b in zip(levels, levels[1:]) if a > -110) < 25 and levels[28] < levels[0] - 35


def test_a_file_exported_before_keeps_its_two_blows(built, tmp_path):  # noqa: F811
    entries = {**read(FILE), "noise/level": 20.0}          # far over the strings
    write(tmp_path / "now.vsinst", entries)
    write(tmp_path / "old.vsinst", {name: x for name, x in entries.items() if name != "noise/back" and not name.startswith("noise/settle")})
    now, before = (release(built, tmp_path / f"{name}.vsinst", tmp_path) for name in ("now", "old"))
    assert now[4] < now[3] and before[4] > before[3] + 2       # the second one, louder and with all its high modes
