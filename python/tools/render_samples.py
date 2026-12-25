"""Render the listening samples (isolated physical gestures, 48 kHz / 24-bit WAV).

Usage: python python/tools/render_samples.py OUTPUT_DIR
One common gain is used inside each group, so level differences are physical.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

from vibestrings.exciters.pluck import FINGER, NAIL, PICK, Damp, Pluck  # noqa: E402
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator  # noqa: E402
from vibestrings.model.definitions import load_string  # noqa: E402
from vibestrings.resonators.modal_body import guitar_like_body  # noqa: E402

FS = 48000
STR = {p.name.split(".")[0]: load_string(p)
       for p in (ROOT / "presets/strings").glob("*.string.json")}
GUITAR = [STR[k] for k in ("wound_nylon_e2", "wound_nylon_a2", "wound_nylon_d3",
                           "nylon_g3", "nylon_b3", "nylon_e4")]


def play(strings, events, seconds, body=True, position=0.2, tension=True):
    b = guitar_like_body(len(strings)) if body else None
    sim = StringSimulator(PreparedStrings(strings, FS, b, position,
                                          tension_variation=tension))
    pressure, force = sim.render(int(seconds * FS), events)
    if body:
        return pressure
    # Raw bridge force holds the static pull; remove it for listening only.
    return sosfilt(butter(2, 20.0, "highpass", fs=FS, output="sos"), force)


def single(name, seconds=4.0, force=2.5, body=True, position=0.2, **kw):
    return play([STR[name]], [Pluck(0.05, 0, force, **kw)], seconds, body, position)


def fade_end(x):
    n = int(0.15 * FS)
    x = x.copy()
    x[-n:] *= 0.5 * (1 + np.cos(np.linspace(0, np.pi, n)))
    return x


def join(parts):
    return np.concatenate([fade_end(p) for p in parts])


def rigid_vs_body():
    """Same string and gesture: bridge force on a rigid support, then coupled body."""
    parts = [single("nylon_g3", 3.5, body=False), single("nylon_g3", 3.5)]
    return join([p / np.max(np.abs(p)) for p in parts])


def materials():
    return join([single(n, 3.5, f, profile=NAIL) for n, f in
                 (("nylon_e4", 2.0), ("steel_e4", 2.0), ("gut_a3", 4.0), ("cello_a3", 4.0))])


def position():
    return join([play([STR["steel_b3"]], [Pluck(0.05, 0, 2.5, profile=NAIL)], 2.5, True, p)
                 for p in (0.06, 0.15, 0.28, 0.49)])


def plectra():
    return join([single("nylon_g3", 2.5, profile=p) for p in (FINGER, NAIL, PICK)])


def dynamics():
    return join([single("wound_nylon_d3", 2.5, f) for f in (0.5, 1.5, 4.5)])


def sympathetic():
    """E2 is plucked then stopped: strings damped, then free to ring."""
    parts = []
    for damped in (True, False):
        ev = [Damp(0.0, i, 5.0 if damped else 0.0) for i in range(1, 6)]
        ev += [Pluck(0.05, 0, 6.0, angle=0.2), Damp(1.5, 0, 6.0)]
        parts.append(play(GUITAR, ev, 5.0))
    return join(parts)


def open_strings():
    ev = [Pluck(0.05 + 0.9 * i, i, 3.0, angle=0.5, profile=NAIL) for i in range(6)]
    return play(GUITAR, ev, 9.0)


def strum():
    shape = (0, 2, 2, 1, 0, 0)  # E major shape, stopped notes
    strings = [s.stopped(s.f0 * 2 ** (k / 12)) for s, k in zip(GUITAR, shape)]
    ev = [Pluck(0.05 + 0.028 * i, i, 3.0, angle=0.5) for i in range(6)]
    ev += [Pluck(3.0 + 0.012 * (5 - i), i, 3.5, angle=0.4, profile=PICK) for i in range(6)]
    return play(strings, ev, 8.0)


def stiffness():
    """Long steel wire C3: real stiffness, then the same wire without stiffness."""
    s = STR["steel_wire_c3"]
    soft = replace(s, bending_stiffness=0.0)
    return join([play([x], [Pluck(0.05, 0, 12.0, profile=PICK)], 5.0, True, 0.12)
                 for x in (s, soft)])


def low_strings():
    return join([single("bass_e1", 5.0, 6.0, body=False),
                 single("cello_c2", 5.0, 6.0, body=False)])


def even(parts):
    """Same peak level for each part: compares timbre, not loudness."""
    return join([p / np.max(np.abs(p)) for p in parts])


def brightness():
    """Soft, medium, loud at equal playback level."""
    return even([single("wound_nylon_d3", 2.5, f) for f in (0.5, 1.5, 4.5)])


def tension():
    """Roundwound electric E2, hard pluck: tension variation off, then on."""
    hard = [Pluck(0.05, 0, 5.0, profile=PICK)]
    return even([play([STR["wound_steel_e2"]], hard, 4.0, False, tension=t)
                 for t in (False, True)])


def wound_electric():
    """Roundwound electric guitar strings D3, A2, E2 on a rigid support."""
    return even([single(n, 3.5, 2.5, False, 0.15, profile=PICK)
                 for n in ("wound_steel_d3", "wound_steel_a2", "wound_steel_e2")])


def round_or_flat():
    """Bass E1: roundwound, then flatwound."""
    return even([single(n, 4.5, 5.0, False, 0.15, profile=NAIL)
                 for n in ("bass_e1", "bass_e1_flat")])


def fretted_notes():
    """Roundwound electric E2: open, then frets 3, 5, 7 and 12."""
    s = STR["wound_steel_e2"]
    return even([play([s.stopped(s.f0 * 2 ** (k / 12))], [Pluck(0.05, 0, 2.5, profile=PICK)],
                      2.5, False, 0.15) for k in (0, 3, 5, 7, 12)])


def finger_stopped_notes():
    """Plucked cello A3: open, then 2, 4, 5 and 7 semitones up under the finger."""
    s = STR["cello_a3"]
    notes = [s] + [s.stopped(s.f0 * 2 ** (k / 12), by="finger") for k in (2, 4, 5, 7)]
    return even([play([n], [Pluck(0.05, 0, 4.0)], 2.0, False) for n in notes])


def harmonic_or_real():
    """Thick strings: exactly harmonic partials (no stiffness), then real stretch.

    Electric E2 open, the same at fret 12, then bass E1.
    """
    e2, bass = STR["wound_steel_e2"], STR["bass_e1"]
    parts = []
    for s, force, seconds in ((e2, 2.5, 3.0), (e2.stopped(2 * e2.f0), 2.5, 2.5), (bass, 5.0, 3.5)):
        for x in (replace(s, bending_stiffness=0.0), s):
            parts.append(play([x], [Pluck(0.05, 0, force, profile=PICK)], seconds, False, 0.12))
    return even(parts)


SAMPLES = {
    "01_rigid_support_then_body": rigid_vs_body,
    "02_materials_nylon_steel_gut_cello": materials,
    "03_pluck_position_bridge_to_middle": position,
    "04_finger_nail_pick": plectra,
    "05_dynamics_soft_medium_loud": dynamics,
    "06_sympathetic_damped_then_free": sympathetic,
    "07_six_open_strings": open_strings,
    "08_strummed_chord_finger_then_pick": strum,
    "09_stiffness_on_then_off": stiffness,
    "10_bass_e1_then_cello_c2": low_strings,
    "11_soft_medium_loud_same_level": brightness,
    "12_tension_variation_off_then_on": tension,
    "13_roundwound_electric_d3_a2_e2": wound_electric,
    "14_bass_roundwound_then_flatwound": round_or_flat,
    "15_fretted_electric_e2": fretted_notes,
    "16_finger_stopped_cello_a3": finger_stopped_notes,
    "17_harmonic_then_real_partials": harmonic_or_real,
}


def write(job):
    name, out = job
    x = fade_end(SAMPLES[name]())
    if not np.all(np.isfinite(x)):
        raise RuntimeError(f"{name}: non-finite output")
    x = x * (10 ** (-3 / 20) / np.max(np.abs(x)))
    sf.write(Path(out) / f"{name}.wav", x, FS, subtype="PCM_24")
    return name, len(x) / FS, 20 * np.log10(np.sqrt(np.mean(x * x)))


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        for name, sec, rms in pool.map(write, [(n, str(out)) for n in SAMPLES]):
            print(f"{name:45s} {sec:5.1f} s  rms {rms:6.1f} dBFS")


if __name__ == "__main__":
    main()
