"""Pickups: they read the motion of the strings and never act on it.

Magnetic pickup. The flux through the coil depends on the distance x between string and
pole, by the law that Novak et al. (DAFx 2018) fitted on three real pickups:

    flux(x) = A [ (x + L) / cbrt(r^2 + (x + L)^2) - x / cbrt(r^2 + x^2) ]

with x in metres and the flux in V s. The voltage is its derivative in time, so the pickup
answers to the velocity of the string, more when it is near: this is the source of the
distortion of a loud string. The law was measured with a motion towards the pickup only. For
a motion along the plate, the distance used is sqrt(x^2 + SIDE h^2), h from the pole axis.

Piezo pickup. A voltage proportional to the normal force of the strings on the bridge.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numba import njit

SIDE = 3.2               # from the magnified curves of Horton and Moore, read roughly
REFERENCE_DIAMETER = 1e-3    # m, string of the published measurements
NEAREST = 0.5e-3         # m, a string hitting the pole is not modelled
DRIFT = 3.0              # Hz, corner under which the position of the string is forgotten


@dataclass(frozen=True)
class Field:
    """Constants of the flux law: strength (A), length and radius of the equivalent magnet (m)."""
    strength: float
    length: float
    radius: float

    def flux(self, x):
        def part(u):
            return u / np.cbrt(self.radius**2 + u * u)
        return self.strength * (part(x + self.length) - part(x))

    def slope(self, x):
        """Derivative of the flux with distance, V per m/s. Negative."""
        def part(u):
            square = self.radius**2 + u * u
            return (self.radius**2 + u * u / 3) / (square * np.cbrt(square))
        return self.strength * (part(x + self.length) - part(x))


# Fitted by Novak et al. on a Seymour Duncan SSL-5 and an SH-2N; the second has two coils.
SINGLE_COIL_FIELD = Field(21.51e-3, 12.98e-3, 2.77e-3)
HUMBUCKER_COIL_FIELD = Field(0.5 * 40.67e-3, 9.86e-3, 1.34e-3)


@dataclass(frozen=True)
class MagneticPickup:
    name: str
    coils: tuple             # per coil: distance to the bridge (m), or one per string (None: not sensed)
    field: Field = SINGLE_COIL_FIELD
    distance: float = 3e-3   # m, string at rest to pole
    side: float = 1e-3       # m, string at rest beside the pole axis
    aperture: float = 10e-3  # m, width at half height of the window along the string
    polarity: int = 1        # -1: out of phase with the others
    # Coil, for `circuit`
    resistance: float = 6e3      # ohm
    inductance: float = 2.2      # H
    capacitance: float = 120e-12  # F
    eddy: float = 1e6            # ohm, across the inductance: losses in the metal

    def __post_init__(self):
        sizes = (self.distance, self.aperture, self.resistance, self.inductance, self.capacitance, self.eddy)
        if not self.coils or not all(x > 0 for x in sizes) or self.polarity not in (1, -1):
            raise ValueError(f"{self.name}: a pickup needs coils, positive sizes and a polarity of 1 or -1")

    def places(self, string):
        """Distances to the bridge of the coils that sense this string."""
        found = [c if np.isscalar(c) else c[string] for c in self.coils]
        return [x for x in found if x is not None]


def window(place, aperture, step, low, high):
    """(first sample, weights): mean of the velocity around `place`, for samples `step` apart.

    A raised cosine, of total width 2 `aperture`, read with linear interpolation between
    samples. Samples are kept between low and high; what is outside goes to the nearest.
    """
    u = (np.arange(400) + 0.5) / 400 * 2 - 1
    share = 0.5 * (1 + np.cos(np.pi * u))
    share /= share.sum()
    at = np.clip((place + u * aperture) / step, low, high)
    first = int(np.floor(at.min()))
    whole = np.minimum(np.floor(at).astype(int), high - 1)
    weights = np.zeros(int(whole.max()) + 2 - first)
    np.add.at(weights, whole - first, share * (1 - (at - whole)))
    np.add.at(weights, whole + 1 - first, share * (at - whole))
    return first, weights


@njit(cache=True, nogil=True)
def _slope(x, radius2, length):
    a, b = radius2 + (x + length) ** 2, radius2 + x * x
    return ((radius2 + (x + length) ** 2 / 3) / (a * np.cbrt(a))
            - (radius2 + x * x / 3) / (b * np.cbrt(b)))


@njit(cache=True, nogil=True)
def transduce(velocity, owner, law, place, fs, emf):
    """Add to emf [pickup, sample] the voltage of each row of velocity [row, axis, sample].

    law per row: strength with its sign, length, radius^2, distance, side. place [row, axis] is the
    state: displacement of the string, without its slow part.
    """
    keep, dt = 1.0 - 2.0 * np.pi * DRIFT / fs, 1.0 / fs
    for r in range(velocity.shape[0]):
        strength, length, radius2, distance, side = law[r]
        for i in range(velocity.shape[2]):
            u, w = velocity[r, 0, i], velocity[r, 1, i]
            place[r, 0] = keep * place[r, 0] + dt * u
            place[r, 1] = keep * place[r, 1] + dt * w
            x = max(NEAREST, distance + place[r, 0])
            h = side + place[r, 1]
            far = np.sqrt(x * x + SIDE * h * h)
            emf[owner[r], i] += (strength * _slope(far, radius2, length)
                                 * (x * u + SIDE * h * w) / far)
