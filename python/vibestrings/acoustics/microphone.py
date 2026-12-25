"""First-order microphones and stereo pairs.

Simplified from VibeReverb (src/spatial/MicArray.h; GPL v3): two microphones, left and
right outputs. Pattern g(theta) = p + (1 - p) cos(theta): 1 omni, 0.5 cardioid, 0 figure-8.
Rear lobes keep their negative sign. See scene.py for the coordinates.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Microphone:
    position: tuple
    axis: tuple             # unit vector
    pattern: float = 0.5

    def gain(self, direction):
        """Gain for sound coming from `direction` (unit vectors, last axis xyz)."""
        return self.pattern + (1 - self.pattern) * np.dot(direction, self.axis)

    @property
    def diffuse_energy(self):
        return self.pattern ** 2 + (1 - self.pattern) ** 2 / 3


def heading(degrees):
    """0 faces the stage, positive turns to the right."""
    a = np.radians(degrees)
    return np.array([np.sin(a), -np.cos(a), 0.0])


# spacing in m, angle between the axes in degrees, pattern
PAIRS = {
    "AB": (0.60, 0.0, 1.0),
    "XY": (0.0, 90.0, 0.5),
    "ORTF": (0.17, 110.0, 0.5),
    "NOS": (0.30, 90.0, 0.5),
    "Blumlein": (0.0, 90.0, 0.0),
}


def stereo_pair(position, kind="ORTF", yaw=0.0):
    """Left and right microphones centred on `position`."""
    spacing, angle, pattern = PAIRS[kind]
    centre, right = np.asarray(position, float), heading(yaw + 90.0)
    return tuple(Microphone(tuple(centre + side * spacing / 2 * right),
                            tuple(heading(yaw + side * angle / 2)), pattern)
                 for side in (-1, 1))


def diffuse_coherence(a, b, f, speed):
    """Coherence of two microphones in a diffuse field at frequency f (Cook et al. 1955).

    Exact for coincident microphones and for spaced omnis; the product of the two
    factors is an approximation for spaced directional ones.
    """
    together = a.pattern * b.pattern + (1 - a.pattern) * (1 - b.pattern) * np.dot(a.axis, b.axis) / 3
    distance = np.linalg.norm(np.subtract(a.position, b.position))
    return together / np.sqrt(a.diffuse_energy * b.diffuse_energy) * np.sinc(2 * f * distance / speed)
