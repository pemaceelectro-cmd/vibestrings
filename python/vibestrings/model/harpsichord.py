"""Strings, jacks and tuning of a French double-manual harpsichord, key by key (1 = FF to 61 = f''').

The gauges and metals are those reconstructed by C. Di Veroli for the harpsichord of P. Taskin of 1769
(Edinburgh), and so are the lengths of its strings at F and at the Cs. The lengths between them and at the ends of the 4-foot
are interpolated, or taken from another copy of a French harpsichord. The places of the jacks of the lower
8-foot are read in the spectrum of recorded notes; the others are assumed. See docs/ALGORITHMS.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .definitions import StringDefinition

KEYS = range(1, 62)
LOWEST = 29                  # MIDI note of key 1, F1
LOWER, UPPER, FOUR = CHOIRS = ("lower 8'", "upper 8'", "4'")

# Metals: density (kg/m^3), Young's modulus (Pa), loss factors of friction and of bending.
METALS = {"iron": (7860.0, 1.69e11, 1.5e-5, 3.3e-4),       # modulus: Pate et al.
          "yellow": (8500.0, 1.03e11, 1.0e-5, 3.0e-4),
          "red": (8800.0, 1.15e11, 1.0e-5, 3.0e-4)}
# Last key of each gauge, metal, diameter (mm).
GAUGES = {
    8: ((3, "red", 0.620), (5, "red", 0.572), (8, "red", 0.518), (10, "red", 0.463), (12, "yellow", 0.463),
        (15, "yellow", 0.410), (17, "yellow", 0.377), (19, "yellow", 0.339), (23, "iron", 0.339), (28, "iron", 0.300),
        (36, "iron", 0.269), (47, "iron", 0.244), (61, "iron", 0.214)),
    4: ((3, "red", 0.463), (6, "red", 0.410), (10, "red", 0.377), (12, "yellow", 0.377), (14, "yellow", 0.339),
        (17, "yellow", 0.300), (21, "iron", 0.300), (27, "iron", 0.269), (44, "iron", 0.244), (51, "iron", 0.214),
        (61, "iron", 0.189))}
# Key, length (mm). 8-foot: Taskin 1769 from F1 to C5. 4-foot: the same from C3 to C5. The other lengths are those of the
# Hubbard harpsichord strung by Di Veroli.
LENGTHS = {8: ((1, 8, 20, 32, 44, 49, 61), (1764, 1617, 1178, 711, 357, 277, 153)),
           4: ((1, 13, 20, 32, 44, 49, 61), (1073, 773, 605, 337, 163, 124, 74))}
# Place of the jacks, key and distance from the nut (mm).
PLUCKS = {LOWER: ((8, 20, 32, 44, 61), (155, 165, 168, 138, 72)),
          UPPER: ((8, 20, 32, 44, 61), (110, 118, 118, 92, 45)),
          FOUR: ((8, 20, 32, 44, 61), (95, 95, 88, 62, 34))}
# Force at which the string leaves the plectrum, N. It lifts the G4 of the 8-foot by 2.1 mm, as measured (Pate et al.: 1.7 to 2.4).
FORCES = {8: ((1, 20, 39, 61), (1.0, 1.0, 1.0, 0.8)), 4: ((1, 20, 39, 61), (0.8, 0.8, 0.7, 0.5))}

# Cents above equal temperament, C to B, then shifted so that A does not move.
TEMPERAMENTS = {
    "equal": (0.0,) * 12,
    "vallotti": (5.9, 0.0, 2.0, 3.9, -2.0, 7.8, -2.0, 3.9, 2.0, 0.0, 5.9, -3.9),
    "werckmeister 3": (11.7, 2.0, 3.9, 5.9, 2.0, 9.8, 0.0, 7.8, 3.9, 0.0, 7.8, 3.9),
    "meantone": (10.3, -13.7, 3.4, 20.5, -3.4, 13.7, -10.3, 6.8, -17.1, 0.0, 17.1, -6.8),
}


@dataclass(frozen=True)
class Jack:
    """One string of a key and what plucks it."""
    key: int
    choir: str
    string: StringDefinition
    pluck: float             # place of the plectrum, share of the length
    force: float             # N


def feet(choir):
    return 4 if choir == FOUR else 8


def frequency(key, choir=LOWER, a4=440.0, temperament="equal"):
    note = key + LOWEST - 1
    octave = 1 if choir == FOUR else 0
    return a4 * 2 ** ((note - 69) / 12 + octave + TEMPERAMENTS[temperament][note % 12] / 1200)


def length(key, choir=LOWER):
    keys, mm = LENGTHS[feet(choir)]
    return 1e-3 * math.exp(np.interp(key, keys, np.log(mm)))


def make_jack(key, choir=LOWER, a4=440.0, temperament="equal", cents=0.0, voicing=1.0, buff=0.0):
    """cents: detuning of this string. voicing: factor on the forces. buff: loss factor added by the leather
    of the buff stop, which touches the string at the nut."""
    if key not in KEYS or choir not in CHOIRS:
        raise ValueError("harpsichord keys go from 1 (F1) to 61 (F6), on one of its three choirs")
    f0 = frequency(key, choir, a4, temperament) * 2 ** (cents / 1200)
    metal, mm = next((metal, mm) for last, metal, mm in GAUGES[feet(choir)] if key <= last)
    density, modulus, friction, bending = METALS[metal]
    d, long = 1e-3 * mm, length(key, choir)
    area = math.pi / 4 * d**2
    string = StringDefinition(
        id=f"harpsichord_{key}_{CHOIRS.index(choir)}", name=f"Harpsichord key {key}, {choir}", material=metal, length=long,
        diameter=d, linear_density=density * area, bending_stiffness=modulus * math.pi / 64 * d**4, f0=f0,
        eta_friction=friction + buff, eta_bending=bending + buff, axial_stiffness=modulus * area, air_excess=0.0,
        provenance="gauges and lengths after Di Veroli, Taskin 1769; losses set on recorded notes")
    place = 1e-3 * float(np.interp(key, *PLUCKS[choir])) / long
    return Jack(key, choir, string, place, voicing * float(np.interp(key, *FORCES[feet(choir)])))
