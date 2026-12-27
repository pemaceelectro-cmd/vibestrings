"""One violin melody with a perfectly regular vibrato, then with that of a real hand, dry.

Usage: python python/tools/render_vibrato.py OUTPUT.wav
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

from bow_player import Note, assemble
from render_quartet import VIOLIN

MELODY = [Note(69, 1.5, 0.9), Note(71, 0.5, 0.9, slur=True), Note(74, 2.5, 1.1), Note(73, 0.5, 1.0, slur=True),
          Note(71, 1.0), Note(78, 3.0, 1.2), Note(76, 1.0, 1.0, slur=True), Note(74, 4.0, 0.9)]


def play(life):
    return replace(VIOLIN, vibrato_life=life).phrase(MELODY, 0.6)


def main():
    with ProcessPoolExecutor(2) as pool:
        assemble(list(pool.map(play, (0.0, 1.0))), sys.argv[1], same_level=True)


if __name__ == "__main__":
    main()
