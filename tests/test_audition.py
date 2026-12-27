"""The note and the phrase of the Listen buttons."""
import numpy as np
import pytest

from vibestrings import audition
from vibestrings.performance.one_note import FS
from vibestrings.presets.fields import PresetError
from vibestrings.presets.library import Library


def request(tmp_path, id_, **how):
    library = Library(user=tmp_path)
    doc = library.load("instrument", id_)
    strings, body = library.parts(doc)
    return audition.Request(doc, strings, body, **how)


def pitch(sound, near):
    """Frequency of the strongest line within a semitone of `near`."""
    x = sound.mean(axis=1) if sound.ndim == 2 else sound
    x = x[int(0.3 * FS):int(1.3 * FS)] * np.hanning(FS)
    f = np.fft.rfftfreq(8 * FS, 1 / FS)
    power = np.abs(np.fft.rfft(x, 8 * FS))
    band = (f > near * 2 ** (-1 / 12)) & (f < near * 2 ** (1 / 12))
    return f[band][np.argmax(power[band])]


@pytest.mark.parametrize("id_, note, gesture", [("violin", 69, "bow"), ("classical_guitar", 57, "pluck"), ("split_coil_bass", 40, "pluck"),
                                                ("grand_piano", 60, "pluck"), ("harpsichord", 60, "pluck")])
def test_a_note_is_in_tune_and_at_one_level(tmp_path, id_, note, gesture):
    sound = audition.render(request(tmp_path, id_, what="note", note=note, gesture=gesture))
    assert np.isfinite(sound).all() and np.max(np.abs(sound)) == pytest.approx(audition.PEAK, rel=1e-6)
    target = 440 * 2 ** ((note - 69) / 12)
    assert abs(1200 * np.log2(pitch(sound, target) / target)) < 12


def test_a_note_out_of_reach_is_refused(tmp_path):
    with pytest.raises(PresetError):
        audition.render(request(tmp_path, "violin", what="note", note=30, gesture="pluck"))
