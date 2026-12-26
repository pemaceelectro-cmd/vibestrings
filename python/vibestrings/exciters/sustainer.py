"""Hand-held electromagnetic sustainer: one coil hears the string, an amplifier, one coil drives it.

    v   = velocity of the string under the sensing coil, towards the device
    x   = v through a high-pass (coupling capacitor) and a low-pass (sensing coil)
    F   = low-pass (current of the driving coil) of  limit * tanh(gain * x)

The device gives energy, up to `limit`, which bounds the motion of the string. With the polarity
reversed (`harmonic`), it brakes the partials it drove and drives those that have a node between the coils.
The magnets do not pull the string at rest, and the coils do not hear each other.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Sustainer:
    """The device, held at one place for a whole render."""
    place: float = 0.162         # m, from the bridge to the middle of the device: a quarter of an open guitar string
    spacing: float = 33e-3       # m, between the coils; the sensing one is nearer the bridge
    aperture: float = 10e-3      # m, width at half height of the window of each coil
    gain: float = 25.0           # s/m: at 1 / gain, the amplifier starts to saturate
    low: float = 30.0            # Hz, corner of the high-pass
    sense: float = 6000.0        # Hz, corner of the sensing coil
    drive: float = 120.0         # Hz, corner of the driving coil, mostly inductive: it favours the fundamental
    noise: float = 1e-4          # m/s rms, noise of the amplifier seen as motion; starts a still string

    def __post_init__(self):
        sizes = (self.spacing, self.aperture, self.gain, self.low, self.sense, self.drive)
        if not all(math.isfinite(x) and x > 0 for x in sizes) or self.noise < 0:
            raise ValueError("sizes, gain and corners must be > 0, noise >= 0")
        if self.place <= self.spacing / 2 + self.aperture:
            raise ValueError("the device would sit on the bridge")

    @property
    def coils(self):
        """Distances to the bridge: sensing coil, driving coil."""
        return self.place - self.spacing / 2, self.place + self.spacing / 2

    def corners(self, fs):
        """Coefficients of the one-pole filters at the rate fs."""
        return tuple(1 - np.exp(-2 * np.pi * f / fs) for f in (self.low, self.sense, self.drive))


@dataclass(frozen=True)
class Sustain:
    """The device over one string. points: (time from `time`, largest force in N), joined by lines."""
    time: float
    string: int
    points: tuple
    harmonic: bool = False

    def __post_init__(self):
        t = [p[0] for p in self.points]
        if len(t) < 2 or t[0] != 0 or any(b <= a for a, b in zip(t, t[1:])):
            raise ValueError("points need at least two increasing times, from 0")
        if not all(math.isfinite(p[1]) and p[1] >= 0 for p in self.points):
            raise ValueError("forces must be finite and >= 0")

    @property
    def end(self):
        return self.time + self.points[-1][0]
