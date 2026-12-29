"""Noise of a keyboard action: keys that reach the bottom, and that come back up.

Each blow makes the same wooden modes ring (keybed, case, soundboard), with a share that is
different for each key. Only levels per band and decays were measured, between and under the partials of recorded piano notes, and on a recorded harpsichord (docs/ALGORITHMS.md, "Piano" and
"Harpsichord"); frequencies and shares are drawn at random, always the same.
The noise is added to the sound: it does not shake the strings.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Action:
    """Levels: dB, 10 log of the energy of each band (sum of Pa^2 at 48 kHz) in the first 50 ms."""
    edges: tuple             # Hz
    per_band: tuple          # modes
    bottom: tuple            # the key bottom, at `bottom_speed`; a row per key of `keys`, or one for all
    release: tuple           # the key that comes back
    bottom_speed: float      # m/s
    loss: tuple              # (Hz, loss factor of the modes)
    keys: tuple = ()         # keys of the rows of `bottom`; empty: one row for all of them
    late: float = 0.012      # s, from a soft blow to the key bottom; 0: always together
    settle: tuple = ()       # a third spectrum, for "settle" in `back`; empty: none
    # What is heard once the key is let go: kind of blow, s after that moment, size. The damper lands, then the key comes back on its rest.
    back: tuple = (("return", 0.015, 0.5), ("return", 0.075, 0.9))


# Read between the partials of recorded notes and under them, then 4 dB less: the microphones of these notes are inside the piano.
# In the bass, where the partials fill the lowest bands, those of the middle are used.
PIANO = Action(
    edges=(28, 60, 120, 250, 500, 1000, 1800, 2700, 3800), per_band=(4, 6, 9, 14, 20, 26, 26, 26),
    bottom=((-24, -18, -15, -14, -13, -18, -28, -42), (-24, -18, -15, -14, -13, -18, -23, -33), (-24, -19, -16, -13, -12, -17, -23, -28),
            (-27, -19, -15, -13, -11, -18, -26, -30), (-24, -19, -14, -13, -10, -13, -18, -24), (-28, -24, -18, -14, -9, -7, -14, -20),
            (-24, -23, -16, -15, -8, -5, -11, -14)), keys=(6, 18, 36, 53, 66, 76, 85),
    release=(-41, -27, -26, -34, -36, -45, -56, -64), bottom_speed=1.2,
    loss=((28, 60, 180, 400, 750, 1500, 3800), (0.10, 0.050, 0.022, 0.015, 0.016, 0.018, 0.010)))
WINDOW, LAST = 0.05, 0.7                                          # s
FADE_FROM = 0.6                                                   # part of `LAST`: a blow fades from there. Also in cpp/engine/Keyboards.cpp
KINDS = ("bottom", "return", "settle")
SHARED = 0.6                                                      # correlation of the two microphones


class ActionNoise:
    def __init__(self, fs, seed=88, action=PIANO):
        self.fs, self.action, rng = fs, action, np.random.default_rng(seed)
        freq = np.concatenate([lo * (hi / lo) ** ((np.arange(n) + rng.uniform(0.1, 0.9, n)) / n)
                               for lo, hi, n in zip(action.edges, action.edges[1:], action.per_band)])
        rate = np.pi * freq * np.interp(freq, *action.loss) * np.exp(rng.uniform(np.log(0.35), np.log(1.8), len(freq)))
        self.freq, self.rate = freq, rate
        t = np.arange(int(LAST * fs)) / fs
        fade = 0.5 * (1 + np.cos(np.pi * np.clip((t - FADE_FROM * LAST) / ((1 - FADE_FROM) * LAST), 0, 1)))
        self.modes = fade * np.exp(-rate[:, None] * t) * np.sin(2 * np.pi * freq[:, None] * t)
        # Energy of one mode of unit size in the window, then the size that gives the level.
        energy = 48000 * (1 - np.exp(-2 * rate * WINDOW)) / (4 * rate)
        self.per_mode = np.sqrt(1 / np.repeat(action.per_band, action.per_band) / energy)

    def size(self, kind, key):
        """Size of each mode for a blow of this key."""
        level = {"bottom": self.action.bottom, "return": self.action.release, "settle": self.action.settle}[kind]
        if self.action.keys and kind == "bottom":
            level = [np.interp(key, self.action.keys, band) for band in zip(*level)]
        return np.sqrt(10 ** (np.repeat(level, self.action.per_band) / 10)) * self.per_mode

    def shares(self, kind, key, turn=0):
        """[microphone, mode] sizes of the modes set in motion by one blow. turn: number of the blow, no two are quite alike."""
        same = np.random.default_rng((key, KINDS.index(kind))).standard_normal((3, len(self.freq)))
        other = np.random.default_rng((key, KINDS.index(kind), turn)).standard_normal((3, len(self.freq)))
        one, left, right = np.sqrt(0.85) * same + np.sqrt(0.15) * other
        return (np.sqrt(SHARED) * one + np.sqrt(1 - SHARED) * np.stack([left, right])) * self.size(kind, key)

    def blow(self, kind, key, turn=0):
        """[sample, microphone] of one blow."""
        return (self.shares(kind, key, turn) @ self.modes).T

    def bottom_delay(self, speed):
        """Time from the blow to the key bottom, s: late when soft, together from mezzo forte on. Never before the blow, though a real
        key is there up to 3 ms earlier when loud (Askenfelt and Jansson): an order that reverses is claimed (docs/PATENTS.md, VS-P08)."""
        return float(np.interp(np.log(speed), np.log((0.4, 1.2)), (self.action.late, 0.0)))

    def render(self, frames, presses, level=1.0):
        """presses: (start, end, key, hammer speed). Returns [sample, microphone]."""
        out = np.zeros((frames, 2))
        for turn, (start, end, key, speed) in enumerate(presses):
            for kind, time, gain in (("bottom", start + self.bottom_delay(speed), speed / self.action.bottom_speed),
                                     *((kind, end + after, size) for kind, after, size in self.action.back)):
                i = max(0, int(round(time * self.fs)))
                if i < frames:
                    x = self.blow(kind, key, 2 * turn + (time > end + 0.03))
                    out[i:i + len(x)] += level * gain * x[:frames - i]
        return out
