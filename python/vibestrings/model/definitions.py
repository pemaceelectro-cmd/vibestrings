"""Immutable string definitions in SI units, with JSON loading."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from pathlib import Path

from . import wound

AIR_DENSITY = 1.2        # kg/m^3
AIR_KIN_VISCOSITY = 1.5e-5  # m^2/s


@dataclass(frozen=True)
class StringDefinition:
    """Physical description of one string.

    `linear_density` and `bending_stiffness` are effective values, so wound
    strings do not have to be treated as homogeneous cylinders.
    """

    id: str
    name: str
    material: str
    length: float              # vibrating length, m
    diameter: float            # outer diameter, m (air damping)
    linear_density: float      # kg/m
    bending_stiffness: float   # EI, N m^2
    f0: float                  # target fundamental, Hz
    eta_friction: float        # frequency-independent loss factor
    eta_bending: float         # loss factor of the bending stiffness
    axial_stiffness: float = 0.0   # EA, N; 0 disables tension variation
    provenance: str = ""
    # Torsion, used by the bow only. Defaults: measured cello D string, nylon core
    # (torsional impedance 1.8 against 0.55 kg/s; Mansour et al. 2016, Serafin et al. 1999).
    torsion_speed_ratio: float = 5.2       # torsional / transverse wave speed
    torsion_impedance_ratio: float = 3.3   # at the string surface
    torsion_q: float = 45.0
    # Air damping is raised by (d + this) / d, m: seen on nylon and gut. 0 is the theory of a thin cylinder.
    air_excess: float = 0.2e-3

    def __post_init__(self):
        for key in ("length", "diameter", "linear_density", "f0", "torsion_speed_ratio",
                    "torsion_impedance_ratio", "torsion_q"):
            value = getattr(self, key)
            if not (math.isfinite(value) and value > 0):
                raise ValueError(f"{self.id}: {key} must be finite and > 0")
        for key in ("bending_stiffness", "eta_friction", "eta_bending", "axial_stiffness", "air_excess"):
            value = getattr(self, key)
            if not (math.isfinite(value) and value >= 0):
                raise ValueError(f"{self.id}: {key} must be finite and >= 0")

    # f_n = n (c / 2L) sqrt(1 + B n^2), pinned ends, B = pi^2 EI / (T L^2).
    # Tension is solved so that partial 1, including stiffness, is f0.
    @property
    def tension(self) -> float:
        ideal = self.linear_density * (2.0 * self.length * self.f0) ** 2
        tension = ideal - math.pi**2 * self.bending_stiffness / self.length**2
        if tension <= 0:
            raise ValueError(f"{self.id}: no positive tension reaches f0")
        return tension

    @property
    def inharmonicity(self) -> float:
        return math.pi**2 * self.bending_stiffness / (self.tension * self.length**2)

    @property
    def impedance(self) -> float:
        """Characteristic transverse impedance sqrt(T mu), N s/m."""
        return math.sqrt(self.tension * self.linear_density)

    def partial_number(self, freq):
        """Continuous partial index n(f), inverse of the stiff-string law."""
        import numpy as np

        b = self.inharmonicity
        x = np.asarray(freq, dtype=float) / self.f0 * math.sqrt(1.0 + b)
        if b < 1e-12:
            return x
        return np.sqrt((np.sqrt(1.0 + 4.0 * b * x * x) - 1.0) / (2.0 * b))

    def partial_frequency(self, n):
        import numpy as np

        n = np.asarray(n, dtype=float)
        b = self.inharmonicity
        return self.f0 * n * np.sqrt((1.0 + b * n * n) / (1.0 + b))

    def loss_factor(self, freq):
        """Total intrinsic loss factor eta(f) = 1/Q (bridge loss excluded)."""
        import numpy as np

        freq = np.maximum(np.asarray(freq, dtype=float), 1e-3)
        area = math.pi * self.diameter**2 / 4.0
        rho = self.linear_density / area
        m = self.diameter / 4.0 * np.sqrt(2 * np.pi * freq / AIR_KIN_VISCOSITY)
        thin = 1.0 + self.air_excess / self.diameter
        air = thin * AIR_DENSITY / rho * (2 * math.sqrt(2) * m + 1) / m**2
        stiff = self.inharmonicity * self.partial_number(freq) ** 2
        lam = stiff / (1.0 + stiff)
        return (1.0 - lam) * self.eta_friction + air + lam * self.eta_bending

    def stopped(self, f0: float, by: str = "fret", offset: float = 0.0):
        """Same string and tension, stopped so that it sounds at f0.

        The stop is placed by default exactly where the stiff string gives f0,
        so the note is in tune. `offset` (m) moves it, positive towards the
        bridge, which raises the pitch. The stop is `open.length - note.length`
        from the nut.

        by="fret":   rigid stop, same losses as the open string.
        by="finger": bare finger, eta_friction tripled (Mansour et al. 2016).
        Extra tension from pressing the string down is not included.
        """
        if by not in ("fret", "finger"):
            raise ValueError("by must be 'fret' or 'finger'")
        if not f0 >= self.f0 * (1 - 1e-9):
            raise ValueError(f"{self.id}: a stopped note cannot be below the open string")
        speed = math.sqrt(self.tension / self.linear_density)
        ratio = math.pi**2 * self.bending_stiffness / self.tension  # B L^2
        length = speed / (2 * f0)
        for _ in range(50):
            length = speed / (2 * f0) * math.sqrt(1 + ratio / length**2)
        length -= offset
        if not length > 0:
            raise ValueError(f"{self.id}: offset leaves no vibrating length")
        sounding = speed / (2 * length) * math.sqrt(1 + ratio / length**2)
        eta = self.eta_friction * (3.0 if by == "finger" else 1.0)
        return replace(self, f0=sounding, length=length, eta_friction=eta)


def load_string(path) -> StringDefinition:
    """Read schema 2, or schema 1, which has no axial stiffness.

    A schema 2 file with a `construction` block describes a wound string: its
    effective properties are computed, and must not also be given.
    """
    return string_from_json(json.loads(Path(path).read_text(encoding="utf-8")), path)


def string_from_json(data, path="string") -> StringDefinition:
    """The same from the content of the file. path is only used in messages."""
    version = data.get("schema_version")
    if version not in (1, 2) or data.get("type") != "string":
        raise ValueError(f"{path}: unsupported schema_version or type")
    p = dict(data["parameters"])
    if "construction" in p:
        c = wound.from_json(p["construction"])
        derived = {
            "diameter_m": c.outer_diameter,
            "linear_density_kg_per_m": c.linear_density,
            "bending_stiffness_n_m2": c.bending_stiffness,
            "axial_stiffness_n": c.axial_stiffness,
        }
        if derived.keys() & p.keys():
            raise ValueError(f"{path}: give a construction or effective values, not both")
        p.update(derived)
        # The bending stiffness is the least certain computed value: a measured
        # open-string B (same convention as `inharmonicity`) replaces it.
        if "inharmonicity" in p:
            b = p["inharmonicity"]
            if not (math.isfinite(b) and b >= 0):
                raise ValueError(f"{path}: inharmonicity must be finite and >= 0")
            tension = p["linear_density_kg_per_m"] * (2 * p["length_m"] * p["f0_hz"]) ** 2 / (1 + b)
            p["bending_stiffness_n_m2"] = b * tension * p["length_m"] ** 2 / math.pi**2
    elif "inharmonicity" in p:
        raise ValueError(f"{path}: inharmonicity needs a construction block")
    return StringDefinition(
        id=data["id"], name=data["name"], material=p["material"],
        length=p["length_m"], diameter=p["diameter_m"],
        linear_density=p["linear_density_kg_per_m"],
        bending_stiffness=p["bending_stiffness_n_m2"], f0=p["f0_hz"],
        eta_friction=p["eta_friction"], eta_bending=p["eta_bending"],
        axial_stiffness=p["axial_stiffness_n"] if version == 2 else 0.0,
        provenance=data.get("provenance", ""),
        **{k: p[k] for k in ("torsion_speed_ratio", "torsion_impedance_ratio", "torsion_q")
           if k in p},
        **({"air_excess": p["air_excess_m"]} if "air_excess_m" in p else {}),
    )
