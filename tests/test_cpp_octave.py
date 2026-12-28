"""Short bowed notes keep their pitch: a bow that slips twice per period makes the octave above."""
import numpy as np
import pytest

from test_cpp_engine import built, files  # noqa: F401
from test_cpp_section import scene
from vibestrings.live import rig

RATE, EACH = 48000, 14400
ARCO, PIZZICATO, SPICCATO = 4, 5, 6


def odd(x, note):
    """dB of the odd partials over the even ones: an octave above has only even ones."""
    f0, power = 440 * 2 ** ((note - 69) / 12), np.abs(np.fft.rfft(x * np.hanning(len(x)), 1 << 17)) ** 2
    place = np.arange(len(power)) * RATE / (1 << 17) / f0
    partials = [power[np.abs(place - h) < 0.25].sum() for h in range(1, 13)]
    return 10 * np.log10(sum(partials[0::2]) / sum(partials[1::2]))


def notes(built, path, note, velocity, kind, folder, count=4):  # noqa: F811
    messages = [(0, "articulation", kind), (0, "controller", 77, 0)]
    for k in range(count):
        messages += [(k * EACH, "on", note, velocity), (k * EACH + 9600, "off", note)]
    x = scene(built, path, messages, count * EACH, folder).mean(axis=1)
    return [odd(x[k * EACH + 960:k * EACH + 9600], note) for k in range(count)]


@pytest.mark.parametrize("kind", [SPICCATO, PIZZICATO])
def test_short_notes_do_not_jump_to_the_octave(built, files, tmp_path, kind):  # noqa: F811
    path, jumps, count = files("bowed"), [], 0
    for note in (55, 57, 59, 62, 64, 66, 69, 71, 73, 76, 78, 80):          # under the five semitones of each string
        usual = np.median(notes(built, path, note, 80, ARCO, tmp_path))
        for velocity in (40, 100):
            got = notes(built, path, note, velocity, kind, tmp_path)
            count += len(got)
            jumps += [(note, velocity) for x in got if x < min(-6, usual - 6)]
    assert len(jumps) <= 0.03 * count, jumps             # the bow is chaotic: a rare miss is left to it


def test_the_pizzicato_has_the_rate_of_the_bow():
    class Bank:
        fs = 48000

    with pytest.raises(ValueError, match="out of tune"):
        rig.Kit("bowed", 96000, {"pizzicato": Bank()})
