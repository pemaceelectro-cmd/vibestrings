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

    def pull_time(self, force, compliance):
        """Seconds from the first contact to the slip, on a string of this static compliance (m/N)."""
        way = force * compliance + (force / self.stiffness) ** (1.0 / self.exponent)
        return way / (self.speed * force / F_REF)


# Assumed orders of magnitude, not calibrated. Slip lengths and ratio are set so
# that release times agree with published ones (docs/ALGORITHMS.md).
FINGER = PluckProfile("finger", 6.0e5, 2.0, 1.0, 0.6e-3, 0.13, 0.08)
NAIL = PluckProfile("nail", 6.0e5, 1.5, 0.3, 0.35e-3, 0.13, 0.08)
PICK = PluckProfile("pick", 2.5e6, 1.5, 0.1, 0.10e-3, 0.13, 0.10)
# A hard pick with a sharp edge: the string leaves it sooner, and sounds brighter. Set on recorded folk guitars (docs/ALGORITHMS.md).
HARD_PICK = PluckProfile("hard pick", 2.5e6, 1.5, 0.1, 0.025e-3, 0.13, 0.10)

# Fingertip of a bass player: a heavy string at the values of FINGER would leave in 6 ms, and sound dull.
BASS_FINGER = PluckProfile("bass finger", 6.0e5, 2.0, 1.0, 0.35e-3, 0.30, 0.08)

# Pizzicato of the violin family: with FINGER their heavy strings left in 1 to 8 ms and had almost nothing above 1 kHz.
# The slip is set on recorded pizzicati of violin and cello (docs/ALGORITHMS.md).
PIZZICATO = PluckProfile("pizzicato", 6.0e5, 2.0, 1.0, 0.12e-3, 0.13, 0.08)


@dataclass(frozen=True)
class Pluck:
    time: float           # s, start of the pull
    string: int
    force: float          # N, contact force at which the string starts to slip
    angle: float = 0.6    # rad, 0 = perpendicular to the plate
    profile: PluckProfile = FINGER
    place: float | None = None   # m from the bridge; only for strings over a fingerboard (`FingerboardStrings`)

    def __post_init__(self):
        if not self.force > 0:
            raise ValueError("pluck force must be > 0")


@dataclass(frozen=True)
class Damp:
    """Something soft laid on the string, faded in over a few milliseconds.

    A finger or palm is a resistance at the contact point. A wide piano damper spares no
    partial: `absorption` is the share of the wave it takes at each round trip, lumped at
    the nut like the other losses. Damp(t, s, 0.0) lifts both.
    """
    time: float
    string: int
    resistance: float = 2.0   # N s/m, 0 removes the damper
    absorption: float = 0.0

    def __post_init__(self):
        if not (self.resistance >= 0 and 0 <= self.absorption <= 1):
            raise ValueError("resistance must be >= 0, absorption between 0 and 1")
