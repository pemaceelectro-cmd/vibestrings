"""The sustainer of the plug-in: the Python kernel, sample by sample, then what its player does with it."""
from types import SimpleNamespace

import numpy as np
import pytest

from test_cpp_engine import built, files  # noqa: F401
from test_cpp_section import level, scene
from vibestrings.exciters.sustainer import Sustainer
from vibestrings.instruments.simulator import PreparedStrings
from vibestrings.live.bank import LiveStrings
from vibestrings.plugin.restore import load

SUSTAINER = 24                   # number of the setting, adapters/Assignments.h


def in_python(path, string, stop, harmonic, force, samples):
    bank = load(path).parts["bank"]
    strings = LiveStrings(bank)
    strings.jump(string, stop)
    p, sim = strings.p, strings.sim
    lengths = bank.sets[bank.used[string]].strings
    step = 2 * lengths[string].length * p.pitch[string] / p.fs
    usual = Sustainer()
    # Where the lines of the file end, the device moves towards the bridge.
    place = min(usual.place, int(p.dist[string] + p.nut_gap[string]) * step - usual.spacing / 2 - usual.aperture)
    p.sustainer = Sustainer(place=place)
    one = SimpleNamespace(sustainer=p.sustainer, strings=[lengths[string]], pitch=[p.pitch[string]], dist=[p.dist[string]], nut_gap=[p.nut_gap[string]], fs=p.fs,
                          _spacing=lambda i, f: 2 * lengths[string].length * f / p.fs)
    PreparedStrings._prepare_sustainer(one)
    p.sus, p.sus_weight, p.sus_law = one.sus, one.sus_weight, one.sus_law
    p.sus[0, 0] = string
    sim.sus_state, sim.sus_seed = np.zeros((1, 3)), np.array([string + 1], np.int64)
    sim.sus_polarity[string] = -1.0 if harmonic else 1.0
    run, limit = sim._run, np.zeros((len(p.z0), 256))
    limit[string] = force
    sim._run = lambda body, bridge, side, c, emf: run(body, bridge, side, (*c[:3], limit, *c[4:]), emf)
    return np.concatenate([strings.run(256)[1][0] for _ in range(samples // 256)])


@pytest.mark.parametrize("string, stop, harmonic, force", [(0, 0, False, 0.02), (1, 3, False, 0.1), (3, 5, True, 0.1)])
def test_same_sustainer_as_python(built, files, tmp_path, string, stop, harmonic, force):  # noqa: F811
    samples = 375 * 256                                # 1 s
    wanted = in_python(files("electric"), string, stop, harmonic, force, samples)
    run = built("sustain", files("electric"), string, stop, int(harmonic), force, samples, tmp_path / "out.f64")
    assert run.returncode == 0, run.stderr
    got = np.fromfile(tmp_path / "out.f64")
    assert harmonic or np.max(np.abs(wanted[-9600:])) > 100 * np.max(np.abs(wanted[:480]))      # it did start
    assert np.max(np.abs(got - wanted)) < 1e-6 * np.max(np.abs(wanted))


def partials(x, note, count=8):
    f0, spectrum = 440 * 2 ** ((note - 69) / 12) * len(x) / 48000, np.abs(np.fft.rfft(x * np.hanning(len(x))))
    return np.array([spectrum[round(k * f0) - 4:round(k * f0) + 5].max() for k in range(1, count + 1)])


@pytest.mark.parametrize("mode", [1, 2])
def test_a_note_lasts_as_long_as_the_key(built, files, tmp_path, mode):  # noqa: F811
    """Without a pick: soon there, steady for seconds, on its fundamental or on a harmonic, then it stops."""
    for note in (30, 40, 47):
        x = scene(built, files("electric"), [(0, "set", SUSTAINER, mode), (0, "on", note, 90), (144000, "off", note)], 192000, tmp_path)[:, 0]
        held = [level(x[int(t * 48000):int(t * 48000) + 9600]) for t in (0.3, 1.0, 2.0, 2.8)]
        assert max(held) - min(held) < 12 and min(held) > -50, (note, held)
        plucked = scene(built, files("electric"), [(0, "on", note, 90)], 9600, tmp_path)[:, 0]
        assert max(held) < level(plucked) + 6
        strongest = np.argmax(partials(x[72000:144000], note))
        assert strongest < 2 if mode == 1 else strongest > 1, note
        assert level(x[-9600:]) < held[-1] - 3


def test_the_sustainer_plays_one_note_at_a_time(built, files, tmp_path):  # noqa: F811
    """A second key moves the finger under the device, and the first note comes back when it rises."""
    def pitch(x):
        spectrum = np.abs(np.fft.rfft(x * np.hanning(len(x)), 8 * len(x)))
        return np.argmax(spectrum[:8 * len(x) * 130 // 48000]) * 48000 / (8 * len(x))            # the fundamental: the second partial can be stronger

    messages = [(0, "set", SUSTAINER, 1), (0, "on", 43, 90), (72000, "on", 45, 90), (144000, "off", 45), (216000, "off", 43)]
    x = scene(built, files("electric"), messages, 216000, tmp_path)[:, 0]
    for start, note in ((48000, 43), (110000, 45), (185000, 43)):
        assert 1200 * abs(np.log2(pitch(x[start:start + 20000]) / (440 * 2 ** ((note - 69) / 12)))) < 15
