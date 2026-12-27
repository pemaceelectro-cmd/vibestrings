"""Open strings under the bow, each without vibrato then with it: a finger vibrates on the string beside them. Dry.

Usage: python python/tools/render_open_strings.py OUTPUT.wav [violin|viola|cello|bass ...]
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor

from bow_player import Note, assemble
from render_vibrato import PLAYERS


def play(job):
    name, string, vibrato = job
    player = PLAYERS[name][0]
    return player.phrase([Note(player.open[string], 3.0, string=string, vibrato=vibrato)], 1.0)


def main():
    if len(sys.argv) < 2 or not set(sys.argv[2:]) <= set(PLAYERS):
        sys.exit(__doc__)
    with ProcessPoolExecutor() as pool:
        parts = pool.map(play, [(name, string, v) for name in sys.argv[2:] or PLAYERS for string in range(4) for v in (0.0, 1.0)])
        assemble(list(parts), sys.argv[1], same_level=True)


if __name__ == "__main__":
    main()
