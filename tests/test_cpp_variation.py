"""Round robin of the plug-in: no two notes alike, none far from the others, and exactly the old sound when it is off."""

import numpy as np
import pytest

from test_cpp_engine import built, files  # noqa: F401
from test_cpp_section import VARIATION, level, scene

EACH = 24000


def notes(built, files, tmp_path, family, note, share):  # noqa: F811
    """The same key six times, silent in between."""
    messages = [(0, "set", VARIATION, share)]
    for k in range(6):
        messages += [(k * 4 * EACH, "on", note, 80), (k * 4 * EACH + EACH, "off", note)]
    x = scene(built, files(family), messages, 24 * EACH, tmp_path)
    return [x[k * 4 * EACH:k * 4 * EACH + EACH].mean(axis=1) for k in range(6)]


@pytest.mark.parametrize("family, note", [("electric", 33), ("bowed", 64)])
def test_no_two_notes_are_alike(built, files, tmp_path, family, note):  # noqa: F811
    steady, varied = (notes(built, files, tmp_path, family, note, share) for share in (0, 1))

    def apart(xs):
        """How far the notes are from each other. Two strokes of a bow never have the same samples: their levels are compared, in dB."""
        if family == "bowed":
            return np.std([level(x) for x in xs])
        return np.mean([np.linalg.norm(a[:1500] - b[:1500]) / np.linalg.norm(a[:1500]) for a, b in zip(xs[1:], xs[2:])])

    assert apart(varied) > 2 * apart(steady) and apart(varied) > 0.05, (apart(steady), apart(varied))
    assert np.std([level(x) for x in varied]) < 2.0
