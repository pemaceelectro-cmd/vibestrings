"""Fingerboard, with or without frets, as the strings above it see it."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Fingerboard:
    """Heights in metres, above the frets if there are any. By default a low setting without frets, as players choose
    it for this sound. Not measured on one instrument."""
    action: float = 1.6e-3      # under the open string, at the middle of its length (place of the 12th fret)
    relief: float = 0.15e-3     # hollow of the board, half way between the nut and its end
    nut: float = 0.3e-3         # under the open string, at the nut
    end: float = 0.216          # m from the bridge, end of the board (24th fret of a long scale)
    hardness: float = 3.0e8     # N/m per metre of string: wood under a round-wound string, assumed
    friction: float = 0.2       # of the string that rubs across the board, assumed
    fret_height: float = 1.2e-3     # above the wood, usual
    fret_hardness: float = 1.0e7    # N/m, metal on metal, assumed

    def __post_init__(self):
        if not (self.action > 0 and self.end > 0 and min(self.relief, self.nut, self.hardness, self.friction, self.fret_height, self.fret_hardness) >= 0):
            raise ValueError("a fingerboard needs positive heights")

    def bridge_height(self, length):
        """Of the string above the line of the board, that gives this action to an open string of this length."""
        u = min(1.0, 0.5 * length / (length - self.end))
        return 2.0 * (self.action - 4.0 * self.relief * u * (1.0 - u)) - self.nut

    def frets(self, length):
        """Places of the frets that are on the board, m from the bridge."""
        out, k = [], 1
        while length * 2 ** (-k / 12) > self.end:
            out.append(length * 2 ** (-k / 12))
            k += 1
        return out
