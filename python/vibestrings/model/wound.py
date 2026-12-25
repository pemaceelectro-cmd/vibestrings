"""Effective properties of wound strings from their construction.

A wound string is a tensioned core carrying helical windings. The core provides
the axial stiffness; the windings provide most of the mass and a little bending
stiffness. So mass, axial stiffness and bending stiffness follow three different
rules and cannot come from one homogeneous cylinder. Sources: docs/ALGORITHMS.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

CORE_SHAPES = ("round", "hex", "strands")
WINDING_SHAPES = ("round", "flat")


@dataclass(frozen=True)
class Winding:
    thickness: float   # m, wire diameter or ribbon thickness
    density: float     # kg/m^3
    shape: str = "round"

    def linear_density(self, inner):
        """Close-wound layer on diameter `inner`. The pitch cancels out:
        wire: (pi d^2/4) * pi (D+d) / d;  ribbon: (w t) * pi (D+t) / w."""
        turn = math.pi * (inner + self.thickness)
        section = math.pi / 4 if self.shape == "round" else 1.0
        return self.density * section * self.thickness * turn


@dataclass(frozen=True)
class WoundConstruction:
    core_shape: str          # "hex": diameter is the gauge across flats
    core_diameter: float     # m
    core_density: float      # kg/m^3 of the core material
    core_modulus: float      # Pa
    windings: tuple          # from the inside out
    fill: float = 1.0        # solid fraction of a stranded core
    cohesion: float = 1.0    # stranded core: 1 = solid bending, 0 = free strands
    stiffness_factor: float = 1.4  # total EI / core EI

    def __post_init__(self):
        if self.core_shape not in CORE_SHAPES:
            raise ValueError(f"core_shape must be one of {CORE_SHAPES}")
        if not self.windings or any(w.shape not in WINDING_SHAPES for w in self.windings):
            raise ValueError(f"windings need shapes among {WINDING_SHAPES}")
        sizes = [self.core_diameter, self.core_density, self.core_modulus]
        sizes += [x for w in self.windings for x in (w.thickness, w.density)]
        if not all(math.isfinite(x) and x > 0 for x in sizes):
            raise ValueError("wound string dimensions must be finite and > 0")
        if not (0 < self.fill <= 1 and 0 <= self.cohesion <= 1 and self.stiffness_factor >= 1):
            raise ValueError("fill, cohesion or stiffness_factor out of range")

    @property
    def core_area(self):
        if self.core_shape == "hex":
            return math.sqrt(3) / 2 * self.core_diameter**2
        return self.fill * math.pi / 4 * self.core_diameter**2

    @property
    def core_second_moment(self):
        d = self.core_diameter
        if self.core_shape == "hex":
            return 5 * math.sqrt(3) / 144 * d**4
        solid = math.pi / 64 * d**4
        return solid * (self.fill * self.cohesion if self.core_shape == "strands" else 1.0)

    @property
    def winding_seat(self):
        """Mean diameter seen by the first layer: a hex core touches at corners."""
        if self.core_shape == "hex":
            return self.core_diameter * (1 + 2 / math.sqrt(3)) / 2
        return self.core_diameter

    @property
    def outer_diameter(self):
        return self.winding_seat + 2 * sum(w.thickness for w in self.windings)

    @property
    def core_linear_density(self):
        return self.core_density * self.core_area

    @property
    def linear_density(self):
        total, inner = self.core_linear_density, self.winding_seat
        for w in self.windings:
            total += w.linear_density(inner)
            inner += 2 * w.thickness
        return total

    @property
    def mass_ratio(self):
        """Total mass over core mass."""
        return self.linear_density / self.core_linear_density

    @property
    def axial_stiffness(self):
        return self.core_modulus * self.core_area

    @property
    def bending_stiffness(self):
        return self.stiffness_factor * self.core_modulus * self.core_second_moment


def from_json(p) -> WoundConstruction:
    return WoundConstruction(
        core_shape=p["core_shape"], core_diameter=p["core_diameter_m"],
        core_density=p["core_density_kg_per_m3"], core_modulus=p["core_modulus_pa"],
        windings=tuple(Winding(w["thickness_m"], w["density_kg_per_m3"], w["shape"])
                       for w in p["windings"]),
        fill=p.get("core_fill", 1.0), cohesion=p.get("core_cohesion", 1.0),
        stiffness_factor=p.get("stiffness_factor", 1.4))
