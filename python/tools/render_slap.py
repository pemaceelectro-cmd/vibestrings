"""Slap bass: one line with the fingers, then slapped, on the two-coil bass.

Usage: python python/tools/render_slap.py OUTPUT_DIR
line.wav: fingers, slap, and slap on low strings. gestures.wav: thumb on the low strings, then pops on the high ones, each from
soft to loud. Raw signal of the instrument, both pickups up.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import soundfile as sf
from pluck_midi import FS, FS_ELECTRIC, INSTRUMENTS
from scipy.signal import resample_poly

from vibestrings.electric.circuit import Electronics
from vibestrings.instruments.fingerboard import FingerboardStrings
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.performance.fingering import Neck
from vibestrings.performance.left_hand import highest_stops
from vibestrings.performance.plucked import Note, Player
from vibestrings.resonators.modal_body import solid_body

BASS = INSTRUMENTS["slap-bass"]
FRETS = BASS.electric.board
S, P, H = "slap", "pop", "hammer"
# An original line in E, one bar of sixteenths and its answer: (sixteenth, length, note, string, gesture, level)
BAR = [(0, 2.5, 28, 0, S, 1.0), (3, 0.7, 40, 2, P, 0.9), (4, 0.6, 28, 0, S, 0.6), (6, 0.8, 38, 2, P, 0.8), (7, 1.6, 40, 2, H, 0.8),
       (9, 0.7, 28, 0, S, 0.8), (10, 1.6, 31, 0, S, 0.9), (12, 0.8, 33, 1, S, 0.9), (13, 0.7, 45, 3, P, 1.0), (14, 0.9, 34, 1, S, 0.8), (15, 0.9, 35, 1, S, 0.9)]
ANSWER = [*BAR[:7], (12, 0.8, 47, 3, P, 1.0), (13, 0.8, 45, 3, P, 0.8), (14, 0.8, 43, 3, P, 0.9), (15, 0.9, 40, 2, P, 0.8), (16, 7.0, 28, 0, S, 1.0)]
LINE = [Note(k + 16 * bar, long, pitch, how, string=string, level=level)
        for bar, notes in enumerate((BAR, ANSWER)) for k, long, pitch, string, how, level in notes]


def play(notes, board, beat=0.145):
    """board: None for the waveguide, which knows no contact."""
    p, e, fs = BASS, BASS.electric, FS_ELECTRIC
    player = Player(p.strings, Neck(p.tuning, p.hand, p.reach, p.top_reach, skip=0.0), p.force, p.from_bridge, p.profile, p.angle, p.damping)
    events, end = player.phrase(notes, beat, fretted=True)
    strings, events, highest = highest_stops(events, p.strings, 100.0, by="fret")
    full, frames = [s.length for s in p.strings], int((end + 0.5) * fs)
    if board:
        emf = FingerboardStrings(strings, fs, e.neck, e.pickups, board, p.from_bridge, highest, full, fretted=True).render(frames, events)
    else:
        simulator = StringSimulator(PreparedStrings(strings, fs, solid_body(e.neck, full), [min(p.from_bridge / s.length, 0.45) for s in strings],
                                                    highest=highest, pickups=e.pickups))
        simulator.render(frames, events)
        emf = simulator.emf
    return resample_poly(Electronics(e.pickups, e.circuit, fs).process(emf), FS, fs)


def level(x, rms=0.12):
    x = x * rms / np.std(x)
    return x * min(1.0, 0.95 / np.max(np.abs(x)))


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    fingers = [replace(n, attack="pluck" if n.attack in (S, P) else n.attack) for n in LINE]
    thumb = [Note(6 * k, 5.5, 31 + 5 * (k // 3), S, string=k // 3, level=(0.4, 0.7, 1.0)[k % 3]) for k in range(6)]
    pops = [Note(6 * k, 5.5, 43 + 5 * (k // 3), P, string=2 + k // 3, level=(0.4, 0.7, 1.0)[k % 3]) for k in range(6)]
    jobs = [(fingers, None), (LINE, FRETS), (LINE, replace(FRETS, action=1.5e-3)), (thumb, FRETS), (pops, FRETS)]
    with ProcessPoolExecutor() as pool:
        a, b, c, d, e = pool.map(play, *zip(*jobs))
    sf.write(folder / "line.wav", np.concatenate([level(x) for x in (a, b, c)]), FS, subtype="FLOAT")
    sf.write(folder / "gestures.wav", 0.9 * np.concatenate((d, e)) / max(np.max(np.abs(d)), np.max(np.abs(e))), FS, subtype="FLOAT")
    print(*(f"{k}: {len(x) / FS:.1f} s" for k, x in zip(("fingers", "slap", "slap, low strings", "thumb", "pops"), (a, b, c, d, e))), sep="\n")


if __name__ == "__main__":
    main()
