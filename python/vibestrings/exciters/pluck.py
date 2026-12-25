"""Pluck gestures: a compliant finger, nail or pick pulls, then the string slips off.

Contact (pull direction only, never adhesive):
    F = K d^p (1 + h dd/dt),  F >= 0, d = compression

Slip: when F reaches the chosen force F0, the string slides over the tip. The
string itself resists with 2 Z0, so the slip speed is taken as k F0 / (2 Z0). The
distance slid is proportional to the compression, F0^(1/p). Hence
    release time = 2 Z0 w (F0 / F_REF)^(1/p) / (k F0)
A harder pluck is released faster, which makes it brighter.

The pulling speed is proportional to F0: soft and loud plucks last about as long.
"""
from __future__ import annotations

from dataclasses import dataclass


F_REF = 2.5  # N, force at which slip_length and speed are given


@dataclass(frozen=True)
class PluckProfile:
    name: str
    stiffness: float      # K, N/m^p
    exponent: float       # p >= 1
    damping: float        # h, s/m
    slip_length: float    # m, distance slid before release, at F_REF
    slip_ratio: float     # share of the pull force that drives the slip
    speed: float          # m/s, pulling speed at F_REF

    def release_time(self, force, impedance):
        slip = self.slip_length * (force / F_REF) ** (1.0 / self.exponent)
        return 2.0 * impedance * slip / (self.slip_ratio * force)


# Assumed orders of magnitude, not calibrated. Slip lengths and ratio are set so
# that release times agree with published ones (docs/ALGORITHMS.md).
FINGER = PluckProfile("finger", 6.0e5, 2.0, 1.0, 0.6e-3, 0.13, 0.08)
NAIL = PluckProfile("nail", 6.0e5, 1.5, 0.3, 0.35e-3, 0.13, 0.08)
PICK = PluckProfile("pick", 2.5e6, 1.5, 0.1, 0.10e-3, 0.13, 0.10)


@dataclass(frozen=True)
class Pluck:
    time: float           # s, start of the pull
    string: int
    force: float          # N, contact force at which the string starts to slip
    angle: float = 0.6    # rad, 0 = perpendicular to the plate
    profile: PluckProfile = FINGER

    def __post_init__(self):
        if not self.force > 0:
            raise ValueError("pluck force must be > 0")


@dataclass(frozen=True)
class Damp:
    """Finger or palm laid on the string: resistive contact, faded in."""
    time: float
    string: int
    resistance: float = 2.0   # N s/m, 0 removes the damper
