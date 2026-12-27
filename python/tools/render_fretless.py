"""Fretless bass: the same line without, then with the strings that hit the fingerboard.

Usage: python python/tools/render_fretless.py OUTPUT_DIR
line.wav: never touching the board, then a high, the usual and a very low setting of the strings.
force.wav: one note, from soft to loud. Raw signal of the instrument, bridge pickup up, neck pickup half way.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import partial
from pathlib import Path

import numpy as np
import soundfile as sf
from pluck_midi import FS, FS_ELECTRIC, INSTRUMENTS
from scipy.signal import resample_poly

from vibestrings.electric.circuit import Electronics
from vibestrings.instruments.fingerboard import FingerboardStrings
from vibestrings.performance.fingering import Neck
from vibestrings.performance.left_hand import highest_stops
from vibestrings.performance.plucked import Note, Player

BASS = INSTRUMENTS["fretless-bass"]
BOARD = BASS.electric.board
# (beat, beats, MIDI note, options): an original line, slow enough to hear the notes bloom
LINE = [Note(0, 1.4, 33), Note(1.5, 0.45, 40), Note(2, 1.9, 43, vibrato=14), Note(4, 1, 45), Note(5, 2, 48, "slide", move=0.12, vibrato=14),
        Note(7, 0.9, 47, "slide", move=0.09), Note(8, 1.4, 41), Note(9.5, 0.45, 45), Note(10, 1.9, 48, vibrato=14),
        Note(12, 0.45, 43), Note(12.5, 0.45, 40), Note(13, 3.0, 33, vibrato=8)]
SETTINGS = {"no contact": replace(BOARD, hardness=0.0), "high": replace(BOARD, action=2.4e-3), "usual": BOARD,
            "very low": replace(BOARD, action=1.0e-3, relief=0.1e-3)}


def play(notes, board, beat=0.42):
    p, e = BASS, BASS.electric
    player = Player(p.strings, Neck(p.tuning, p.hand, p.reach, p.top_reach, skip=0.0), p.force, p.from_bridge, p.profile, p.angle, p.damping)
    events, end = player.phrase(player.finger_phrase(notes), beat, fretted=False)
    strings, events, highest = highest_stops(events, p.strings, 100.0)
    simulator = FingerboardStrings(strings, FS_ELECTRIC, e.neck, e.pickups, board, p.from_bridge, highest, [s.length for s in p.strings])
    emf = simulator.render(int((end + 0.6) * FS_ELECTRIC), events)
    circuit = replace(e.circuit, levels=(1.0, 0.5))
    return resample_poly(Electronics(e.pickups, circuit, FS_ELECTRIC).process(emf), FS, FS_ELECTRIC)


def level(x, rms=0.12):
    x = x * rms / np.std(x)
    return x * min(1.0, 0.95 / np.max(np.abs(x)))


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    loud = [Note(0, 4, 38, level=x) for x in (0.3, 0.6, 1.0, 1.5)]
    with ProcessPoolExecutor() as pool:
        lines = list(pool.map(partial(play, LINE), SETTINGS.values()))
        notes = list(pool.map(play, [[n] for n in loud], [BOARD] * len(loud)))
    sf.write(folder / "line.wav", np.concatenate([level(x) for x in lines]), FS, subtype="FLOAT")
    sf.write(folder / "force.wav", 0.9 * np.concatenate(notes) / max(np.max(np.abs(x)) for x in notes), FS, subtype="FLOAT")
    print(*(f"{k}: {len(x) / FS:.1f} s" for k, x in zip(SETTINGS, lines)), sep="\n")


if __name__ == "__main__":
    main()
