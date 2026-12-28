"""Divisi: which notes of a part each player takes. Nobody is added: the players of the section share the notes.

The whole score is known. Where the part has several notes at once it is cut into as many lines, from the highest to the
lowest, and the players take them in turn by rank: with two lines, the first player of each desk has the upper one.
"""
from __future__ import annotations

import numpy as np

OVERLAP = 0.25                   # share of the shorter note: less than that is a slur, not two lines


def passages(notes):
    """Notes in groups that no silence or change of note crosses, each as a list of lines, high to low."""
    out, now = [], []
    for n in sorted(notes, key=lambda n: (n.on, -n.pitch)):
        if now and not any(_together(m, n) for m in now):
            out.append(_lines(now))
            now = []
        now.append(n)
    return out + [_lines(now)] if now else out


def _together(a, b):
    shared = min(a.off, b.off) - max(a.on, b.on)
    return shared > OVERLAP * min(a.off - a.on, b.off - b.on)


def _lines(notes):
    lines = []
    for n in notes:
        free = [line for line in lines if not _together(line[-1], n)]
        if free:
            min(free, key=lambda line: abs(line[-1].pitch - n.pitch)).append(n)
        else:
            lines.append([n])
    return sorted(lines, key=lambda line: -np.mean([n.pitch for n in line]))


def share(notes, players):
    """[notes of each player]. With more lines than players, some play two strings at once."""
    out = [[] for _ in range(players)]
    for lines in passages(notes):
        for turn in range(max(players, len(lines))):
            out[turn % players] += lines[turn % len(lines)]
    return [sorted(mine, key=lambda n: (n.on, n.pitch)) for mine in out]
