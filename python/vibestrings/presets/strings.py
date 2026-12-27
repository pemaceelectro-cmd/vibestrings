"""String presets: `.string.json`, schema 1 and 2, read by `model.definitions`."""
from __future__ import annotations

import math

from ..model.definitions import string_from_json
from .fields import Field, PresetError, check_fields, get

CORES, SHAPES = ("round", "hex", "strands"), ("round", "flat")

COMMON = (
    Field(("length_m",), "Vibrating length", "mm", 0.03, 3.0, 1e3, help="Open string, from the nut to the bridge.", log=True),
    Field(("f0_hz",), "Open pitch", "Hz", 15.0, 5000.0, log=True,
          help="The tension follows from the pitch, the length and the mass."),
)
PLAIN = (
    Field(("diameter_m",), "Outer diameter", "mm", 5e-5, 0.012, 1e3, log=True, help="Used for the damping by the air."),
    Field(("linear_density_kg_per_m",), "Mass per length", "g/m", 1e-5, 0.3, 1e3, log=True),
    Field(("bending_stiffness_n_m2",), "Bending stiffness", "N mm²", 0.0, 0.1, 1e6,
          help="Moves the high partials up. 0 is a perfectly flexible string."),
    Field(("axial_stiffness_n",), "Axial stiffness", "kN", 0.0, 1e6, 1e-3, optional=True,
          help="Makes the pitch rise on a loud attack. 0 turns this off."),
)
LOSSES = (
    Field(("eta_friction",), "Friction loss", "×10⁻⁴", 0.0, 0.05, 1e4, help="The same at all frequencies: sets the sustain."),
    Field(("eta_bending",), "Bending loss", "×10⁻³", 0.0, 0.5, 1e3, help="Damps the high partials."),
    Field(("air_excess_m",), "Extra air damping", "mm", 0.0, 0.005, 1e3, optional=True,
          help="Raises the damping by the air, most on thin strings. 0.2 for nylon and gut, 0 for clean metal."),
)
TORSION = (
    Field(("torsion_speed_ratio",), "Torsion wave speed", "× transverse", 1.5, 20.0, optional=True, help="Used by the bow only."),
    Field(("torsion_impedance_ratio",), "Torsion impedance", "× transverse", 0.3, 20.0, optional=True),
    Field(("torsion_q",), "Torsion Q", "", 2.0, 500.0, optional=True),
)
CORE = (
    Field(("construction", "core_shape"), "Core shape", kind="choice", choices=CORES),
    Field(("construction", "core_diameter_m"), "Core diameter", "mm", 5e-5, 0.01, 1e3, log=True),
    Field(("construction", "core_density_kg_per_m3"), "Core density", "kg/m³", 500.0, 25000.0),
    Field(("construction", "core_modulus_pa"), "Core Young modulus", "GPa", 1e8, 5e11, 1e-9, log=True),
    Field(("construction", "stiffness_factor"), "Stiffness of the windings", "× core", 1.0, 10.0, optional=True),
    Field(("construction", "core_fill"), "Solid share of the core", "%", 0.05, 1.0, 100.0, optional=True),
    Field(("construction", "core_cohesion"), "Cohesion of the strands", "%", 0.0, 1.0, 100.0, optional=True),
    Field(("inharmonicity",), "Measured inharmonicity B", "×10⁻⁶", 0.0, 0.05, 1e6, optional=True,
          help="Replaces the computed stiffness when it is given."),
)


def windings(p):
    out = []
    for i in range(len(get(p, ("construction", "windings"), ()))):
        at = ("construction", "windings", i)
        out += [Field((*at, "shape"), f"Winding {i + 1} shape", kind="choice", choices=SHAPES),
                Field((*at, "thickness_m"), f"Winding {i + 1} thickness", "mm", 1e-5, 0.005, 1e3, log=True),
                Field((*at, "density_kg_per_m3"), f"Winding {i + 1} density", "kg/m³", 500.0, 25000.0)]
    return tuple(out)


def fields(doc):
    """[(title, fields)] of a string preset."""
    p = doc["parameters"]
    groups = [("String", COMMON)]
    if "construction" in p:
        groups += [("Core", CORE), ("Windings, from the inside out", windings(p))]
    else:
        groups.append(("Effective properties", PLAIN))
    return groups + [("Losses", LOSSES), ("Torsion (bow)", TORSION)]


def build(doc):
    """`StringDefinition` of a preset."""
    try:
        for _, group in fields(doc):
            check_fields(group, doc["parameters"])
        string = string_from_json(doc, doc.get("id", "string"))
        string.tension
    except (KeyError, TypeError, AttributeError) as error:
        raise PresetError(f"this string is not complete: {error}") from error
    except PresetError:
        raise
    except ValueError as error:
        raise PresetError(str(error)) from error
    return string


# Plain strings of one material: density, Young modulus, friction and bending loss. Values of the
# steel, nylon and gut strings of the library (nylon: mean of three strings).
SOLIDS = {"steel": (7850.0, 2.05e11, 1e-4, 1.5e-3), "nylon": (1070.0, 9.4e9, 1e-4, 0.028), "gut": (1320.0, 6.0e9, 1e-4, 0.04)}


def make_solid(doc, material):
    """Mass, stiffness and losses of a plain string of this material, from its diameter. In place."""
    p = doc["parameters"]
    if "construction" in p:
        raise PresetError("a wound string takes its properties from its core and windings")
    density, modulus, friction, bending = SOLIDS[material]
    area = math.pi / 4 * p["diameter_m"] ** 2
    p.update(material=material, linear_density_kg_per_m=density * area, axial_stiffness_n=modulus * area,
             bending_stiffness_n_m2=modulus * math.pi / 64 * p["diameter_m"] ** 4, eta_friction=friction, eta_bending=bending)
