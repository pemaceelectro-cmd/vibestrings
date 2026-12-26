"""Electric guitars and basses: the raw signal of the instrument, without amplifier.

Usage: python python/tools/render_electric.py OUTPUT_DIR
guitar.wav: one phrase with each pickup of the guitar with single coils, then with humbuckers.
controls.wav: one chord with the tone control open, then half way, then closed.
bass.wav: one line on the split-coil, two-coil and fretless basses. Each part has the same peak level.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from pluck_midi import FS, FS_ELECTRIC, INSTRUMENTS, render_note  # isort: skip
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from vibestrings.electric.circuit import Electronics

# (time, string, fret, force against the usual one, end)
RIFF = [(0.0, 0, 0, 1.0, 0.9), (0.3, 1, 2, 0.8, 0.95), (0.6, 2, 2, 0.9, 1.5), (0.9, 3, 0, 1.0, 1.75), (1.2, 2, 2, 0.7, 1.8),
        (1.5, 4, 0, 0.9, 2.4), (1.8, 3, 2, 1.1, 2.4), (2.1, 3, 0, 0.8, 2.7), (2.4, 2, 2, 1.0, 4.4)]
CHORD = [(0.03 * i, i, f, 0.9, 2.8) for i, f in enumerate((0, 2, 2, 1, 0, 0))]
LINE = [(0.0, 0, 3, 1.0, 0.5), (0.55, 0, 3, 0.7, 0.75), (0.8, 1, 2, 0.9, 1.05), (1.1, 1, 5, 1.0, 1.6), (1.65, 2, 5, 1.0, 2.1),
        (2.2, 3, 4, 0.9, 2.7), (2.75, 3, 5, 1.0, 3.2), (3.3, 2, 5, 0.8, 3.7), (3.75, 1, 3, 1.0, 5.6)]


def voltages(name, notes, pool):
    """Voltages of all the pickups [pickup, sample], every note a run of the whole instrument."""
    p = INSTRUMENTS[name]
    jobs = []
    for time, string, fret, force, end in notes:
        fingers = [0] * len(p.strings)
        fingers[string] = fret
        jobs.append((p, string, tuple(fingers), p.force[string] * force, end - time, ()))
    parts = list(pool.map(render_note, jobs))
    starts = [int(n[0] * FS_ELECTRIC) for n in notes]
    out = np.zeros((len(p.electric.pickups), max(a + x.shape[1] for a, x in zip(starts, parts))))
    for a, x in zip(starts, parts):
        out[:, a:a + x.shape[1]] += x
    return out


def sound(name, emf, **controls):
    e = INSTRUMENTS[name].electric
    if "pickup" in controls:
        controls["selected"] = e.positions[controls.pop("pickup")]
    out = resample_poly(Electronics(e.pickups, e.circuit.turned(**controls), FS_ELECTRIC).process(emf), FS, FS_ELECTRIC)
    return 0.8 * out / np.max(np.abs(out))


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor() as pool:
        emf = {k: voltages(k, RIFF, pool) for k in ("single-coils", "humbuckers")}
        files = {"guitar": [sound("single-coils", emf["single-coils"], pickup=k) for k in ("bridge", "middle", "neck")]
                 + [sound("humbuckers", emf["humbuckers"], pickup=k) for k in ("bridge", "neck")]}
        chord = voltages("single-coils", CHORD, pool)
        files["controls"] = [sound("single-coils", chord, tone=t) for t in (1.0, 0.5, 0.0)]
        files["bass"] = [sound(k, voltages(k, LINE, pool)) for k in ("split-bass", "two-coil-bass", "fretless-bass")]
    for name, parts in files.items():
        sf.write(folder / f"{name}.wav", np.concatenate(parts), FS, subtype="FLOAT")
        print(name, [round(len(x) / FS, 1) for x in parts])


if __name__ == "__main__":
    main()
