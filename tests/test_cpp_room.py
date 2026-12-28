"""The room of the plug-in: the sound of the Python one, sample by sample."""
import numpy as np
import pytest

from test_cpp_engine import built  # noqa: F401
from vibestrings.acoustics.microphone import ARRAYS, stereo_array
from vibestrings.acoustics.room_reverb import RoomReverb
from vibestrings.acoustics.scene import ROOMS
from vibestrings.plugin import room_taps

SPACES = ("small_room", "chamber_hall", "concert_hall", "church")


def test_taps_are_those_of_python():
    assert room_taps.PATH.read_text(encoding="utf-8") == room_taps.header()


@pytest.mark.parametrize("space, kind, fs, kindly", [("small_room", "AB", 44100, "fast"), ("chamber_hall", "ORTF", 48000, "fast"), ("concert_hall", "Decca tree", 48000, "fast"),
                                                     ("church", "Mid-Side", 96000, "fast"), ("chamber_hall", "Blumlein", 48000, "checked"), ("church", "NOS", 48000, "fast"),
                                                     ("small_room", "XY", 48000, "fast")])
def test_same_room_as_python(built, tmp_path, space, kind, fs, kindly):  # noqa: F811
    room, rng = ROOMS[space], np.random.default_rng(3)
    places = [(0.3 * room.width, 0.3 * room.length, 1.0), (0.6 * room.width, 0.2 * room.length, 1.2)]
    centre = (0.5 * room.width, 0.6 * room.length, 0.5 * room.height)
    x = np.zeros((2, fs * 3 // 4))
    x[:, :fs // 5] = rng.standard_normal((2, fs // 5))
    wanted = RoomReverb(room, places, stereo_array(centre, kind), fs).render(x).T
    x.tofile(tmp_path / "in.f64")
    run = built("room", SPACES.index(space), list(ARRAYS).index(kind), fs, *centre, 2, *places[0], *places[1], tmp_path / "in.f64", tmp_path / "out.f64", kind=kindly)
    assert run.returncode == 0, run.stdout + run.stderr[-3000:]
    got = np.fromfile(tmp_path / "out.f64").reshape(-1, 2)
    assert np.max(np.abs(got - wanted)) < 1e-9 * np.max(np.abs(wanted))
