"""Felt hammer: a free mass that strikes one, two or three strings together.

On each string, with d the compression of the felt (never adhesive):
    F = K d^p (1 + h dd/dt),  F >= 0
    M dv/dt = -sum(F)
The hammer arrives at `speed` and is left free: rebound, and further contacts with the
waves that come back, follow from the equations. K is the stiffness felt by one string.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Hammer:
    mass: float               # kg
    stiffness: float          # K, N/m^p
    exponent: float           # p >= 1
    damping: float = 0.0      # h, s/m: makes the felt give back less than it took

    def __post_init__(self):
        if not all(math.isfinite(x) and x > 0 for x in (self.mass, self.stiffness)):
            raise ValueError("hammer mass and stiffness must be finite and > 0")
        if not (self.exponent >= 1 and self.damping >= 0):
            raise ValueError("felt exponent must be >= 1 and damping >= 0")


@dataclass(frozen=True)
class Strike:
    time: float               # s, when the felt reaches the strings
    strings: tuple            # one to three strings of the instrument
    speed: float              # m/s
    hammer: Hammer
    angle: float = 0.0        # rad, 0 = perpendicular to the plate

    def __post_init__(self):
        if not 1 <= len(self.strings) <= 3 or len(set(self.strings)) != len(self.strings):
            raise ValueError("a hammer strikes one to three different strings")
        if not (math.isfinite(self.speed) and self.speed > 0):
            raise ValueError("hammer speed must be > 0")
