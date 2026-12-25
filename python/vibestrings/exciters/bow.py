"""Bow: rosin friction that depends on contact temperature, and bow strokes.

The string sticks to the hair as long as the force needed stays under mu(T) N. When
it slips, the force is mu(T) N against the slip. T is the mean temperature of the
rosin at the contact, above the air:

    C dT/dt = mu N |slip| - (G0 + G1 sqrt|slip|) T

This is the "plastic" thermal model of Smith and Woodhouse (2000), reduced to one
heat balance. mu(T) is not free: it is the curve that gives back their measured
friction in steady sliding, `steady_friction`. The force can only oppose the slip and
is bounded, so there is one solution at each sample and nothing to iterate.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


def steady_friction(slip):
    """Measured friction coefficient of rosin against slip speed (m/s)."""
    v = np.abs(slip)
    return 0.4 * np.exp(-v / 0.01) + 0.45 * np.exp(-v / 0.1) + 0.35


@dataclass(frozen=True)
class Bow:
    """Hair and rosin. Thermal values are orders of magnitude, not measurements."""
    name: str = "bow"
    hair_impedance: float = 10.0     # N s/m, along the hair (Mansour et al. 2016)
    contact_radius: float = 250e-6   # m, at 1 N; the area is proportional to force
    layer: float = 1e-6              # m, rosin that heats up
    heat_capacity: float = 2.0e6     # J/(m^3 K), rosin (assumed)
    conductivity: float = 0.2        # W/(m K), rosin (assumed)
    roughness: float = 0.03          # relative variation of friction along the hair (assumed)
    grain: float = 0.2e-3            # m, length of these variations (assumed)
    seed: int = 1

    TABLE = 2048

    def heat(self, force):
        """(C, G0, G1) of the contact for a normal force in N."""
        area = math.pi * self.contact_radius**2 * force
        radius = math.sqrt(area / math.pi)
        diffusivity = self.conductivity / self.heat_capacity
        still = 4.0 * self.conductivity * radius
        # Slab moving under the contact: mean flux of a half-space, contact time 2r/v.
        moving = area * 2.0 * self.conductivity / math.sqrt(math.pi * diffusivity * 2.0 * radius)
        return self.heat_capacity * area * self.layer, still, moving

    def friction_table(self):
        """(mu on a regular temperature grid, temperature step), defined at 1 N."""
        _, still, moving = self.heat(1.0)
        v = np.r_[0.0, np.geomspace(1e-6, 30.0, 6000)]
        mu = steady_friction(v)
        temperature = np.maximum.accumulate(mu * v / (still + moving * np.sqrt(v)))
        top = np.interp(1.5, v, temperature)       # friction is flat beyond
        grid = np.linspace(0.0, top, self.TABLE)
        return np.interp(grid, temperature, mu), grid[1]

    def hair_profile(self):
        """Relative friction along the hair, one value per grain."""
        noise = np.random.default_rng(self.seed).standard_normal(4096)
        return 1.0 + self.roughness * np.clip(noise, -3.0, 3.0)


@dataclass(frozen=True)
class BowStroke:
    """One gesture on one string: straight lines between (time, speed, force) points.

    Times are in seconds from the start of the render, speeds in m/s (the sign is the
    direction), forces in N. The bow is off the string before and after the points.
    The bowing point is the contact position given to `PreparedStrings`.
    """
    string: int
    points: tuple
    angle: float = field(default=math.pi / 2)   # rad, 0 = perpendicular to the plate

    def __post_init__(self):
        p = np.asarray(self.points, dtype=float)
        if p.ndim != 2 or p.shape[1] != 3 or len(p) < 2 or not np.all(np.isfinite(p)):
            raise ValueError("a stroke needs at least two finite (time, speed, force) points")
        if np.any(np.diff(p[:, 0]) <= 0) or p[0, 0] < 0:
            raise ValueError("stroke times must be >= 0 and increasing")
        if np.any(p[:, 2] < 0):
            raise ValueError("bow force must be >= 0")

    @property
    def time(self):
        return self.points[0][0]

    @property
    def end(self):
        return self.points[-1][0]

    def travel(self):
        """Hair used, in metres: extent of the bow position during the stroke."""
        p = np.asarray(self.points, dtype=float)
        t = np.linspace(p[0, 0], p[-1, 0], 4000)
        x = np.cumsum(np.interp(t, p[:, 0], p[:, 1])) * (t[1] - t[0])
        return float(np.ptp(np.r_[0.0, x]))
