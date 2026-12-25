"""Left hand: the sounding pitch of one string over time (vibrato, slurs, slides)."""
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
