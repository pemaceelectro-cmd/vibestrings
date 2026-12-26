"""Grand piano: the first bars of a Bach prelude, or a tour of the keyboard, the nuances and the pedal.

Usage: python python/tools/render_piano.py prelude|tour OUTPUT.wav
Dry sound. The prelude is the first of the Well-Tempered Clavier (BWV 846), bars 1 to 11.
"""
from __future__ import annotations

import sys

from piano_midi import FS_OUT, KEYS, SUSTAIN, Piano, Press, finish, hammer_speed  # isort: skip
import numpy as np
import soundfile as sf

PRELUDE = (        # five notes per bar, MIDI numbers
    (60, 64, 67, 72, 76), (60, 62, 69, 74, 77), (59, 62, 67, 74, 77), (60, 64, 67, 72, 76),
    (60, 64, 69, 76, 81), (60, 62, 66, 69, 74), (59, 62, 67, 74, 79), (59, 60, 64, 67, 72),
    (57, 60, 64, 67, 72), (50, 57, 62, 66, 72), (55, 59, 62, 67, 71))
LEVEL = (62, 64, 67, 63, 72, 68, 74, 66, 62, 60, 56)      # MIDI velocity of each bar


def prelude():
    """Each half bar: two notes held by the left hand, then three played twice."""
    rng, step = np.random.default_rng(846), 60 / 66 / 4
    presses, pedals = [], [(0.0, SUSTAIN, 0)]
    for bar, (notes, level) in enumerate(zip(PRELUDE, LEVEL)):
        for half in range(2):
            start = 0.1 + (16 * bar + 8 * half) * step
            pedals += [(start + 0.10, SUSTAIN, 127), (start + 8 * step - 0.01, SUSTAIN, 0)]
            for i, k in enumerate((0, 1, 2, 3, 4, 2, 3, 4)):
                t = start + i * step + rng.normal(0, 0.004)
                accent = (5, -3, -2, 0, 5, -3, -1, 2)[i]
                end = start + 8 * step - 0.03 if k < 2 else t + 1.1 * step
                presses.append(Press(t, end, notes[k] - 20, hammer_speed(level + accent + rng.normal(0, 1.5))))
    pedals.pop()                                            # the last bar rings
    return presses, pedals, presses[-1].start + 5.0


def tour():
    """Every A and the two ends, one note from pp to ff, then a chord without and with the pedal."""
    presses, t = [], 0.1
    for key in (1, 13, 25, 37, 49, 61, 73, 85, 88):
        presses.append(Press(t, t + 1.1, key, hammer_speed(75)))
        t += 1.2
    for velocity in (20, 45, 70, 95, 120):
        presses.append(Press(t, t + 1.3, 40, hammer_speed(velocity)))
        t += 1.4
    pedals = []
    for on in (False, True):
        pedals.append((t - 0.05, SUSTAIN, 127 * on))
        presses += [Press(t, t + 0.7, k, hammer_speed(100)) for k in (16, 28, 40, 44, 47, 52)]
        t += 2.0 if not on else 6.0
    return presses, pedals, t


def main():
    presses, pedals, seconds = {"prelude": prelude, "tour": tour}[sys.argv[1]]()
    piano = Piano({p.key for p in presses}, KEYS)
    out = finish(piano.render(presses, pedals, seconds, stereo=True), 1.0)
    sf.write(sys.argv[2], 0.89 * out / np.max(np.abs(out)), FS_OUT, subtype="FLOAT")
    print(f"{len(presses)} notes, {len(piano.strings)} strings, {len(out) / FS_OUT:.1f} s")


if __name__ == "__main__":
    main()
