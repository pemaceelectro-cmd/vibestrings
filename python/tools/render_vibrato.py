"""The same melody on each bowed instrument with a perfectly regular vibrato, then with that of a real hand, dry.

Usage: python python/tools/render_vibrato.py OUTPUT.wav [violin|viola|cello|bass ...]
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

from bow_player import Note, assemble
from render_bowed_contrabass import PLAYER as CONTRABASS
from render_quartet import CELLO, VIOLA, VIOLIN

PLAYERS = {"violin": (VIOLIN, 0), "viola": (VIOLA, -7), "cello": (CELLO, -19), "bass": (CONTRABASS, -29)}
MELODY = ((69, 1.5, 0.9, False), (71, 0.5, 0.9, True), (74, 2.5, 1.1, False), (73, 0.5, 1.0, True),
          (71, 1.0, 1.0, False), (78, 3.0, 1.2, False), (76, 1.0, 1.0, True), (74, 4.0, 0.9, False))


def play(job):
    name, life = job
    player, shift = PLAYERS[name]
    notes = [Note(pitch + shift, beats, level, slur=slur) for pitch, beats, level, slur in MELODY]
    return replace(player, vibrato_life=life).phrase(notes, 0.6)


def main():
    if len(sys.argv) < 2 or not set(sys.argv[2:]) <= set(PLAYERS):
        sys.exit(__doc__)
    with ProcessPoolExecutor() as pool:
        parts = pool.map(play, [(name, life) for name in sys.argv[2:] or PLAYERS for life in (0.0, 1.0)])
        assemble(list(parts), sys.argv[1], same_level=True)


if __name__ == "__main__":
    main()
