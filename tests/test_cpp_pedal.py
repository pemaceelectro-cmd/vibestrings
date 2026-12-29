"""The hold pedal of the plug-in: it holds the keys that are played, and no other string sounds."""
import numpy as np
import pytest

from test_cpp_engine import built, files  # noqa: F401
from test_cpp_section import scene

HOLD, KEY, END = 64, 60, 96000


@pytest.mark.parametrize("kind", ["piano", "harpsichord", "plucked"])
@pytest.mark.parametrize("pressed", [0, 12000])
def test_the_pedal_is_a_key_kept_down(built, files, tmp_path, kind, pressed):  # noqa: F811
    path = files(kind)

    def play(*messages):
        return scene(built, path, sorted([(0, "on", KEY, 90), *messages], key=lambda m: m[0]), END, tmp_path)

    kept = play()
    pedal = (pressed, "controller", HOLD, 127)
    assert np.array_equal(play(pedal), kept)                                     # nothing rings along
    assert np.array_equal(play(pedal, (24000, "off", KEY)), kept)                # the key is held
    released = play((48000, "off", KEY))
    assert not np.array_equal(released, kept)
    assert np.array_equal(play(pedal, (24000, "off", KEY), (48000, "controller", HOLD, 0)), released)      # until the pedal is up
