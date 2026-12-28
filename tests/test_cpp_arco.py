"""The two bowings of the violin family in the plug-in: one slurred line, or one stroke for each note and double stops."""
import numpy as np
import pytest

from test_cpp_engine import built, files  # noqa: F401
from test_cpp_section import level, scene

LEGATO, SUSTAIN = 4, 10
STILL = (0, "controller", 77, 0)


def heard(x, *notes):
    """dB of the fundamental and the partials of each note, over the loudest."""
    power, out = np.abs(np.fft.rfft(x * np.hanning(len(x)), 1 << 18)) ** 2, []
    at = np.arange(len(power)) * 48000 / (1 << 18)
    for note in notes:
        f0 = 440 * 2 ** ((note - 69) / 12)
        out.append(10 * np.log10(sum(power[np.abs(at - k * f0) < 6].max() for k in (1, 2, 3))))
    return np.array(out) - max(out)


def play(built, path, folder, kind, messages, end):  # noqa: F811
    return scene(built, path, [(0, "articulation", kind), STILL, *messages], end, folder).mean(axis=1)


def test_two_keys_are_a_double_stop_only_in_sustain(built, files, tmp_path):  # noqa: F811
    keys = [(0, "on", 65, 90), (14400, "on", 73, 90)]
    for kind, together in ((SUSTAIN, True), (LEGATO, False)):
        late = play(built, files("bowed"), tmp_path, kind, keys, 72000)[28800:]
        low, high = heard(late, 65, 73)
        assert high > -15 and (low > -15) == together, (kind, low, high)


@pytest.mark.parametrize("gap", [0, 1400])
def test_legato_bridges_what_sustain_detaches(built, files, tmp_path, gap):  # noqa: F811
    """The hole between two notes, with the end of the first one at the start of the second or a little before."""
    at = 24000
    keys = [(0, "on", 71, 90), (at - gap, "off", 71), (at, "on", 73, 90)]

    def hole(kind):
        x = play(built, files("bowed"), tmp_path, kind, keys, 48000)
        steady = level(x[at - 9600:at - 2400])
        return min(level(x[k:k + 480]) for k in range(at - gap, at + 4800, 240)) - steady

    legato, sustain = hole(LEGATO), hole(SUSTAIN)
    assert legato > sustain + 2, (legato, sustain)


def test_nothing_stays_under_the_bow(built, files, tmp_path):  # noqa: F811
    random = np.random.default_rng(3)
    for kind in (LEGATO, SUSTAIN):
        messages, t = [], 0
        for _ in range(60):
            note, t = int(random.integers(55, 81)), t + int(random.choice([0, 200, 1500, 4000]))
            messages += [(t, "on", note, 80), (t + int(random.integers(100, 9000)), "off", note)]
        messages.sort(key=lambda m: (m[0], m[1] == "on"))
        end = messages[-1][0]
        x = play(built, files("bowed"), tmp_path, kind, messages, end + 144000)
        assert np.isfinite(x).all() and level(x[-24000:]) < level(x[:end]) - 45
