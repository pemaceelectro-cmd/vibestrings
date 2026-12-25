"""Folk guitar with steel strings: a short original piece, played with thumb and finger picks.

Usage: python python/tools/render_folk_guitar.py OUTPUT.wav
Dry sound. The thumb alternates two bass strings, the fingers play a tune on the high strings; an
open chord ends the piece.
"""
from __future__ import annotations

import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import soundfile as sf
from pluck_midi import FS, INSTRUMENTS, render_note

PLAYER = INSTRUMENTS["folk"]
BEAT = 60 / 92
# Frets from the low E to the high E; None is a string that is not played.
SHAPES = {
    "C": (None, 3, 2, 0, 1, 0), "G": (3, 2, 0, 0, 0, 3), "Am": (None, 0, 2, 2, 1, 0),
    "F": (None, None, 3, 2, 1, 1), "Em": (0, 2, 2, 0, 0, 0), "Dm": (None, None, 0, 2, 3, 1),
}
# Thumb: two strings, on beats 1 and 3, then 2 and 4.
BASS = {"C": (1, 2), "G": (0, 2), "Am": (1, 2), "F": (2, 3), "Em": (0, 2), "Dm": (2, 3)}
# One bar per line: chord, then (beat, string, fret or None for the shape, level) of the fingers.
PIECE = [
    ("C", [(0, 5, 0, 1.0), (1.5, 4, None, .8), (2.5, 3, None, .7), (3, 4, 3, .9), (3.5, 5, 0, .9)]),
    ("G", [(0, 5, 3, 1.0), (1.5, 4, None, .8), (2.5, 3, None, .7), (3, 4, 3, .9), (3.5, 4, 0, .8)]),
    ("Am", [(0, 4, 1, 1.0), (1.5, 3, None, .8), (2, 5, 0, .9), (2.5, 4, None, .7), (3.5, 3, None, .7)]),
    ("Em", [(0, 4, 0, 1.0), (1.5, 3, None, .8), (2.5, 4, None, .7), (3, 5, 0, .9), (3.5, 5, 3, .9)]),
    ("F", [(0, 5, 5, 1.0), (1, 5, 3, .8), (1.5, 4, None, .7), (2.5, 3, None, .7), (3, 5, 1, .9), (3.5, 4, None, .7)]),
    ("C", [(0, 5, 0, 1.0), (1.5, 4, None, .8), (2.5, 3, None, .7), (3, 4, 1, .9), (3.5, 4, 3, .9)]),
    ("Dm", [(0, 5, 1, 1.0), (1.5, 4, None, .8), (2, 5, 0, .8), (2.5, 4, 3, .8), (3.5, 4, 1, .8)]),
    ("G", [(0, 4, 0, .9), (1, 5, 3, .9), (1.5, 4, None, .7), (2.5, 3, None, .7), (3, 4, 3, .8), (3.5, 4, 0, .8)]),
]
FINAL = "C"


def score():
    """(start in beats, string, fret, level, frets held under the hand, end of the chord)."""
    out = []
    for bar, (chord, tune) in enumerate(PIECE):
        shape, at = SHAPES[chord], 4 * bar
        low, high = BASS[chord]
        notes = [(b, s, None, .85 if b % 2 else 1.0) for b, s in enumerate((low, high, low, high))]
        # The thumb leaves a string to the finger that plays it on the same beat.
        notes = [n for n in notes if (n[0], n[1]) not in {(t[0], t[1]) for t in tune}] + tune
        for beat, string, fret, level in notes:
            held = [f or 0 for f in shape]
            held[string] = fret if fret is not None else shape[string]
            out.append((at + beat, string, held[string], level, tuple(held), at + 4))
    end = 4 * len(PIECE)
    shape = SHAPES[FINAL]
    for k, s in enumerate(s for s in range(6) if shape[s] is not None):     # slow strum
        out.append((end + .07 * k, s, shape[s], .9, tuple(f or 0 for f in shape), end + 12))
    return sorted(out)


def jobs():
    rng, notes = np.random.default_rng(4), score()
    # Slightly swung quavers, a slower last bar, and a few milliseconds of freedom.
    grid = np.arange(0, 4 * len(PIECE) + 13, 0.5)
    stretch = np.where(grid >= 4 * len(PIECE) - 2, 1.12, 1.0) * np.where(grid % 1 == 0, 1.08, 0.92)
    clock = np.r_[0.0, np.cumsum(0.5 * BEAT * stretch)]
    time = [0.05 + np.interp(n[0], np.r_[grid, grid[-1] + .5], clock) + rng.normal(0, .004) for n in notes]
    work = []
    for i, (beat, string, fret, level, held, end) in enumerate(notes):
        stop = next((time[j] for j in range(i + 1, len(notes)) if notes[j][1] == string), np.inf)
        if fret:                                    # the finger leaves with the chord
            stop = min(stop, np.interp(end, grid, clock[:-1]) + .03)
        force = PLAYER.force[string] * level * rng.uniform(.93, 1.07)
        work.append((PLAYER, string, held, force, stop - time[i], ()))
    return np.array(time), work


def main():
    start, work = jobs()
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        parts = list(pool.map(render_note, work, chunksize=2))
    out = np.zeros(max(int(t * FS) + len(x) for t, x in zip(start, parts)))
    for t, x in zip(start, parts):
        out[int(t * FS):int(t * FS) + len(x)] += x
    if not np.all(np.isfinite(out)):
        raise RuntimeError("non-finite output")
    sf.write(sys.argv[1], 0.89 * out / np.max(np.abs(out)), FS, subtype="FLOAT")
    print(f"{len(work)} notes, {len(out) / FS:.1f} s")


if __name__ == "__main__":
    main()
