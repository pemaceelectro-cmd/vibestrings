"""Voice the piano soundboard: write python/vibestrings/resonators/piano_voicing.py.

Usage: python python/tools/voice_piano.py

What a microphone hears of a key at one frequency is a sum over the modes of the board, with signs drawn at random: it goes up and
down by 10 dB from key to key, much more than on a piano. Here one complex number per microphone is added to the radiation of each mode,
so that the pressure per newton at the bridge follows a smooth target at the partials of the 88 keys. The target was set
on the levels of the partials of recorded notes (Salamander, Yamaha C5), over all of them: docs/ALGORITHMS.md, "Piano".
The movement of the board, its mobility and the decay of the strings do not depend on these numbers.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from vibestrings.model.piano import KEYS, make_key
from vibestrings.resonators import modal_body as mb

FS = 48000
# Pressure at 1 m per newton, dB: over the frequency (Hz), first partial of the treble keys, and what the bass keeps above 1.8 kHz (at 5 kHz).
LEVEL = ((28, -48), (45, -38), (60, -30), (90, -26), (130, -26), (180, -29), (250, -32), (350, -32), (500, -31), (700, -32), (1000, -32.5),
         (1400, -35), (2000, -36), (2800, -36), (4000, -40), (6000, -46), (9000, -54))
TREBLE = ((1, 40, 56, 64, 72, 80, 88), (0, 0, 2, 3, 4, 4, 0))
BASS = ((1, 12, 20, 28, 36), (-22, -22, -14, -5, 0))
UNDER, WEIGHT = -20.0, 1.5       # dB two octaves under the note, and how much that counts
# dB per key: what still set the level of one key apart from the mean of its neighbours, once all the keys were played.
EVEN = (
    0.0, -5.4, -6.0, -2.7, 0.9, 1.0, -4.9, -6.0, -6.0, -0.5, 3.0, 6.0, 4.0, -2.6, -5.8, -1.6, -0.6, -2.8, -6.0, 1.8, 0.7, 4.3,
    3.5, 6.0, 2.8, 1.6, -6.0, -4.3, 0.2, 6.0, -4.0, -3.8, -1.7, 1.9, 1.2, 2.1, 2.3, -1.8, -3.6, 0.4, 6.0, -0.1, 5.7, -0.8,
    -6.0, -2.5, -1.4, 5.5, -1.7, 1.8, -3.3, -5.9, 1.2, -1.8, 5.4, -2.5, 3.9, 0.4, 1.1, 4.0, 4.0, 4.0, 5.2, 2.4, 6.5, 3.2,
    3.3, 2.3, 2.4, 1.2, 2.6, 1.0, -0.4, -0.5, -0.8, 5.2, 0.3, -3.6, -4.4, -5.0, -2.2, -3.9, -4.2, -3.4, -1.4, 0.6, -1.6, -1.8,
)
# Key, dB: what the vibration along the board and the smaller losses of the strings add to the first half second. Taken off, so that the
# balance of the keyboard stays that of the recorded notes.
LIFT = ((1, 4, 19, 25, 28, 40, 46, 58, 61, 64, 67), (0.3, 1.8, 1.9, 2.5, 1.8, 1.8, 2.8, 2.7, 1.6, 0.3, 0.0))
APART, FREE = 1.8, 0.4           # rad: phase between the two microphones, and how far the fit may leave it
KEEP, TURNS = 0.03, 40           # what holds the numbers down, turns of the fit


def target(key, f0, f):
    """dB. Under the note the board must be quiet: the blow of the hammer shakes it there."""
    octaves = np.log2(f / f0)
    level = np.interp(np.log(f), np.log([p[0] for p in LEVEL]), [p[1] for p in LEVEL])
    level += np.asarray(EVEN)[key - 1] - np.interp(key, *LIFT) + np.interp(key, *TREBLE) * np.interp(octaves, (0.2, 0.9), (1, 0))
    level += np.interp(key, *BASS) * np.clip(np.log2(f / 1800) / np.log2(5000 / 1800), 0, 1.3)
    return level + UNDER * np.interp(octaves, (-1.2, -0.4), (1, 0))


def points():
    """(row of the key, frequency, target, weight, quiet): around the partials of all the keys, then under them and above the 40th."""
    out = []
    for row, key in enumerate(KEYS):
        string = make_key(key).strings[0]
        for n in range(1, 41):
            f = string.partial_frequency(n)
            if f < 8500:
                out += [(row, f * (1 + d), n**-0.7, False) for d in (-0.0035, 0.0035)]
        high = string.partial_frequency(40) * 2 ** np.arange(0.02, 4, 0.04)            # what is left of the bass up there
        out += [(row, f, 3.0, True) for f in high[high < 8500]]
        if string.f0 > 90:
            low = string.f0 * 2 ** np.arange(-3, -0.45, 0.12)
            out += [(row, f, 0.7 * WEIGHT, True) for f in low[low > 35]]
    row, f, weight, quiet = (np.array(x) for x in zip(*out))
    f0 = np.array([make_key(k).strings[0].f0 for k in KEYS])
    wanted = target(row + 1, f0[row], f)
    plain = np.interp(np.log(f), np.log([p[0] for p in LEVEL]), [p[1] for p in LEVEL])
    weight = np.where(quiet, weight / 10 ** (plain / 20), weight / 10 ** (wanted / 20))      # errors count in dB, where it must be quiet against the notes
    return row, f, 10 ** (wanted / 20), weight, quiet


def voicing():
    """{mode: (what is added for the left microphone, for the right one)}, over the mean size of the radiation of the mode."""
    names, body = mb.unvoiced_piano_body(mb.Soundboard(), tuple(KEYS))
    row, f, wanted, weight, quiet = points()
    cv, cq, cf = body.discretize(FS)
    z, half = np.exp(-2j * np.pi * f / FS)[:, None], 0.5 / FS
    moved = cf * (1 + z) / (1 - cv * z + cq * z * half * (1 + z) / (1 - z)) * body.ports[:, ::2].T[row]      # velocity of each mode per newton
    w = 2 * np.pi * f[:, None]
    # What a mode radiates in phase and a quarter period late: two unknowns.
    a = np.concatenate([1j * w * moved, 2 * np.pi * body.freq * moved], 1) * mb.AIR_DENSITY / (2 * np.pi)
    size = np.linalg.norm(a * weight[:, None], axis=0)
    b = a * weight[:, None] / size
    real = np.concatenate([b.real, b.imag])
    solve = np.linalg.inv(real.T @ real + KEEP * np.eye(len(size))) @ real.T
    octave = np.log2(f / 30)
    centre = np.arange(0, 8.5, 0.5)
    out, own = [], []
    for sign in (1, -1):
        start = np.concatenate([body.radiation + sign * body.side[0], body.quadrature + sign * body.side[1]])
        heard, aim = a @ start, wanted.copy()
        if out:                              # as wide as recorded notes, but their sum must not vanish in mono
            beside = np.exp(1j * (np.angle(first) + APART * np.sin(9 * np.log(f))))
        for turn in range(TURNS):
            if turn in (12, 20, 28):         # a fit to sizes alone comes out too quiet where it is hard: ask for more there
                error = 20 * np.log10(wanted / np.abs(heard))
                more = [np.mean(np.r_[error[~quiet & (np.abs(octave - c) < 0.5)], 0.0]) for c in centre]
                aim *= np.where(quiet, 1, 10 ** (np.clip(np.interp(octave, centre, more), -8, 8) / 20))
            phase = heard / np.abs(heard)
            if out:
                phase = beside * np.exp(1j * np.clip(np.angle(phase / beside), -FREE, FREE))
            goal = aim * phase * weight
            x = solve @ np.r_[goal.real, goal.imag] / size
            heard = a @ x
        first = heard
        count = len(names)
        out.append((x - start)[:count] - 1j * (x - start)[count:])
        own.append(np.hypot(start[:count], start[count:]))
        error = 20 * np.log10(np.abs(heard) / wanted)[~quiet]
        print(f"partials: {np.mean(error):.1f} dB from the target, spread {np.std(error):.1f}")
    return {name: (left, right) for name, left, right in zip(names, *(x * 2 / (own[0] + own[1]) for x in out))}


def main():
    def number(z):
        return f"{z.real:.4g}, {z.imag:.4g}"

    rows = [f"    {name}: ({number(left)}, {number(right)}),\n" for name, (left, right) in voicing().items()]
    text = ('"""Made by python/tools/voice_piano.py. Added to the radiation of the modes of the piano soundboard, over its mean size."""\n\n'
            "# mode: left microphone, real and imaginary part, then the right one\nVOICING = {\n" + "".join(rows) + "}\n")
    Path(mb.__file__).with_name("piano_voicing.py").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
