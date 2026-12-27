"""Electric guitar and bass played with an electromagnetic sustainer: raw signal, without amplifier.

Usage: python python/tools/render_sustainer.py OUTPUT.wav
One slurred phrase on the B string, normal polarity; three open strings picked softly, whose harmonic two octaves
higher takes over with the polarity reversed; a low string picked, then held by the device; a slow line on the bass. Each part has the same peak level.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor

from pluck_midi import FS, FS_ELECTRIC, INSTRUMENTS, by_ear  # isort: skip
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from vibestrings.electric.circuit import Electronics
from vibestrings.exciters.finger import PitchCurve
from vibestrings.exciters.pluck import Damp, Pluck
from vibestrings.exciters.sustainer import Sustain, Sustainer
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.performance import vibrato
from vibestrings.resonators.modal_body import solid_body

# instrument, pickup, string, lowest fret, (time, semitones above it) of slurred notes, end,
# largest force of the device over time, polarity reversed, force of a pick before it
PHRASE = ((0.0, 0), (1.5, 3), (2.1, 5), (2.7, 7), (4.4, 8), (4.9, 7), (5.4, 5), (6.0, 3), (6.6, 5))
PARTS = (
    ("single-coils", "neck", 4, 3, PHRASE, 8.8,
     ((0, 0), (0.05, 0.03), (0.6, 0.02), (2.7, 0.01), (4.0, 0.03), (6.0, 0.015), (7.5, 0.01), (8.8, 0)), False, 0),
    *(("single-coils", "bridge", string, 0, ((0.0, 0),), 4.0,
       ((0, 0), (0.3, 0), (0.6, force), (3.6, force), (4.0, 0)), True, 0.5) for string, force in ((0, 0.08), (1, 0.15), (2, 0.15))),
    ("humbuckers", "neck", 0, 3, ((0.0, 0),), 6.0, ((0, 0), (0.7, 0), (1.5, 0.006), (2.0, 0.003), (5.0, 0.003), (6.0, 0)), False, 1.0),
    ("two-coil-bass", "both", 3, 0, ((0.0, 0), (2.0, 3), (3.0, 5), (4.0, 2)), 6.5,
     ((0, 0), (0.05, 0.06), (1.0, 0.03), (5.5, 0.03), (6.5, 0)), False, 0))


def pitch(notes, end, fret, depth=12.0):
    """Points of the pitch curve, cents: 8 ms slurs, and a vibrato that grows on long notes, above them."""
    points, rng = [], np.random.default_rng(fret)
    for (start, level), stop in zip(notes, [n[0] for n in notes[1:]] + [end + 1.0]):
        times = np.arange(start + 0.004, stop - 0.006, 0.01) if start else np.arange(0.0, stop - 0.006, 0.01)
        cents = np.full(len(times), 100.0 * level)
        if fret + level > 0:                      # nothing to push on an open string
            cents += vibrato.curve(times - start, depth, rng.normal(4.0, 0.2), rng, vibrato.FRETTED,
                                   upward=True, delay=0.5, rise=0.5)
        points += zip(times, cents)
    return tuple((float(t), float(c)) for t, c in points)


def render(part):
    name, pickup, string, fret, notes, end, force, harmonic, pick = part
    p = INSTRUMENTS[name]
    e, s = p.electric, p.strings[string]
    s = s.stopped(s.f0 * 2 ** (fret / 12), by="fret") if fret else s
    body = solid_body(e.neck, [s.length])
    prepared = PreparedStrings([s], FS_ELECTRIC, body, p.from_bridge / s.length, pickups=e.pickups, sustainer=Sustainer(),
                               tuning_cents=by_ear([s], body, 0, fs=FS_ELECTRIC))
    events = [Sustain(0.0, 0, force, harmonic), Damp(end - 0.05, 0, p.damping), PitchCurve(0, pitch(notes, end, fret))]
    if pick:
        events.append(Pluck(0.0, 0, pick, p.angle, p.profile[string]))
    simulator = StringSimulator(prepared)
    simulator.render(int((end + 0.6) * FS_ELECTRIC), events)
    circuit = e.circuit.turned(selected=e.positions[pickup])
    out = resample_poly(Electronics(e.pickups, circuit, FS_ELECTRIC).process(simulator.emf), FS, FS_ELECTRIC)
    out[-4800:] *= np.linspace(1, 0, 4800)
    return 0.8 * out / np.max(np.abs(out))


def main():
    with ProcessPoolExecutor() as pool:
        parts = list(pool.map(render, PARTS))
    sf.write(sys.argv[1], np.concatenate(parts), FS, subtype="FLOAT")
    print([round(len(x) / FS, 1) for x in parts])


if __name__ == "__main__":
    main()
