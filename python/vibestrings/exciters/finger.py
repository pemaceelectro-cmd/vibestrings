"""Left hand: sounding length of a string over time (vibrato, slurs, slides), motion of the
finger that stops it (hammer-on, pull-off), and light touch (harmonics)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class PitchCurve:
    """Pitch of a string in cents above its prepared f0: lines between (time, cents).

    The value holds before the first and after the last point. The string length seen
    by the waves changes; the bow keeps its distance to the bridge.
    """
    string: int
    points: tuple

    def __post_init__(self):
        p = np.asarray(self.points, dtype=float)
        if p.ndim != 2 or p.shape[1] != 2 or len(p) < 1 or not np.all(np.isfinite(p)):
            raise ValueError("a pitch curve needs finite (time, cents) points")
        if np.any(np.diff(p[:, 0]) <= 0):
            raise ValueError("pitch curve times must be increasing")


@dataclass(frozen=True)
class EndMotion:
    """Displacement of the stopped end of a string, m: lines between (time, normal, sideways).

    A finger that falls pushes the string from its height down to the fret or fingerboard, and
    one that pulls off drags it sideways, then lets it go. Both are a motion of the end of the
    sounding part, imposed on the string.
    """
    string: int
    points: tuple

    def __post_init__(self):
        p = np.asarray(self.points, dtype=float)
        if p.ndim != 2 or p.shape[1] != 3 or len(p) < 2 or not np.all(np.isfinite(p)):
            raise ValueError("an end motion needs at least two finite (time, normal, sideways) points")
        if np.any(np.diff(p[:, 0]) <= 0):
            raise ValueError("end motion times must be increasing")


@dataclass(frozen=True)
class Touch:
    """A finger that rests on the string without stopping it: a resistance at one place.

    The partials that move there die, those with a node there stay. It lands and leaves with a
    4 ms time constant; Touch(t, s, 0.0, 0.0) lifts it. One finger per string.
    """
    time: float
    string: int
    place: float              # m from the bridge
    resistance: float = 1.0   # N s/m

    def __post_init__(self):
        if not (self.place >= 0 and self.resistance >= 0):
            raise ValueError("place and resistance must be >= 0")
