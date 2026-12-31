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
    # With no silence between the keys, the bow of a new stroke lands on a string that still rings: the hole is no deeper than the dip of a slur.
    assert legato > -6 and legato > sustain + (2 if gap else -1), (legato, sustain)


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


def wobble(x, note, start, end):
    """Cents, root mean square: how far the pitch of the fundamental sways between two samples."""
    f0, t = 440 * 2 ** ((note - 69) / 12), np.arange(len(x)) / 48000
    turning = x * np.exp(-2j * np.pi * f0 * t)
    window = np.hanning(2400)
    slow = np.convolve(turning, window / window.sum(), "same")[start:end]
    cents = 1200 * np.log2(1 + np.gradient(np.unwrap(np.angle(slow))) * 48000 / (2 * np.pi) / f0)
    return np.std(cents)


def test_the_hand_goes_on_vibrating_across_a_slur(built, files, tmp_path):  # noqa: F811
    at, keys = 72000, [(0, "controller", 77, 64), (0, "on", 71, 80), (72000, "on", 73, 80), (72100, "off", 71)]
    x = play(built, files("bowed"), tmp_path, LEGATO, keys, 96000)
    again = play(built, files("bowed"), tmp_path, SUSTAIN, [*keys[:2], (at - 100, "off", 71), (at, "on", 73, 80)], 96000)
    before, after, new = wobble(x, 71, at - 14400, at - 2400), wobble(x, 73, at + 2400, at + 9600), wobble(again, 73, at + 2400, at + 9600)
    assert before > 3 and after > 0.3 * before, (before, after)
    assert after > 1.5 * new, (after, new)             # a new stroke begins without vibrato


def test_no_two_slurs_are_alike(built, files, tmp_path):  # noqa: F811
    """The dip of the level at each change, on two notes that alternate."""
    each = 14400
    keys = [m for k in range(9) for m in ((k * each, "on", 71 + 2 * (k % 2), 80), (k * each + 100, "off", 73 - 2 * (k % 2)))]
    x = play(built, files("bowed"), tmp_path, LEGATO, [m for m in keys if m[0] != 100], 9 * each)
    dips = [min(level(x[k * each + j:k * each + j + 480]) for j in range(-240, 2400, 120)) - level(x[k * each - 4800:k * each - 480]) for k in range(1, 9)]
    assert -12 < np.median(dips) < -0.3 and np.std(dips) > 0.3, dips
