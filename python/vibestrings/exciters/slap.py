"""Slap bass: the thumb thrown at the string. The pop, a string pulled away from the board, is a hard `Pluck`.

The thumb is a free mass with a compliant side (bone under the skin), F = K d^p (1 + h dd/dt). It drives the
string down to the frets, and bounces off with it. Values are orders of magnitude, assumed.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Slap:
    time: float              # s, the thumb reaches the string
    string: int
    speed: float = 3.0       # m/s, towards the board
    place: float = 0.255     # m from the bridge: over the last frets
    mass: float = 0.030      # kg, share of the thumb and hand that takes part
    stiffness: float = 1.6e6     # N/m^p
    exponent: float = 1.5
    damping: float = 0.3     # s/m

    angle = math.pi          # straight to the board

    def __post_init__(self):
        if not min(self.speed, self.place, self.mass, self.stiffness) > 0:
            raise ValueError("a slap needs a speed, a place, a mass and a stiffness")
