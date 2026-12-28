"""Strings, hammers and tuning of a concert grand, key by key (1 = A0 to 88 = C8).

Five keys are published (Chabassier, Chaigne and Joly, table III, after measurements on a
Steinway D): speaking length, core diameter, mass, tension, hammer mass, felt law, strike
point. The keys between them are interpolated; the ends of the keyboard, the number of
strings per key, the damping of the strings and of the felt are assumed. See
docs/ALGORITHMS.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np

from ..exciters.hammer import Hammer
from .definitions import StringDefinition

KEYS = range(1, 89)
STEEL_DENSITY, STEEL_MODULUS = 7850.0, 2.0e11
LAST_WOUND = 20              # E2; the plain strings start at F2
LAST_DAMPER = 69             # F6; higher strings always ring

# key: length (m), core (m), wrapping factor (total mass / core mass), hammer mass (kg),
# felt exponent, felt stiffness of one string (N/m^p), strike point from the agraffe (m)
MEASURED = {
    7: (1.945, 1.48e-3, 5.73, 12.00e-3, 2.4, 4.0e8, 0.25),
    16: (1.600, 0.9502e-3, 3.55, 10.20e-3, 2.27, 2.0e9, 0.20),
    33: (0.961, 1.0525e-3, 1.0, 9.00e-3, 2.4, 1.0e9, 0.115),
    53: (0.326, 0.921e-3, 1.0, 7.90e-3, 2.6, 2.8e10, 0.039),
    71: (0.124, 0.794e-3, 1.0, 6.77e-3, 3.0, 2.3e11, 0.015),
}
TREBLE_KEYS = (52, 57, 61, 70, 74, 79, 84)     # where the hammers of the treble are corrected
HIGH = (61, 67)              # A5 and D#6: between them the slow end of recorded notes grows weaker
REFERENCE = 5e-4             # m, compression at which felts are compared


@dataclass(frozen=True)
class Key:
    number: int
    strings: tuple           # one to three StringDefinition, detuned
    hammer: Hammer
    strike: float            # strike point from the bridge or agraffe, share of the length
    damped: bool


def frequency(key, a4=440.0):
    return a4 * 2 ** ((key - 49) / 12)


def string_count(key):
    return 1 if key <= 8 else 2 if key <= 13 else 3


def _length(key):
    if key <= LAST_WOUND:            # A0 at 2.01 m: assumed, usual for this size
        return math.exp(np.interp(key, (1, 7, 16, 20), np.log((2.01, 1.945, 1.600, 1.450))))
    known = np.array([33, 53, 71])
    logs = np.log([MEASURED[k][0] for k in known])
    # Beyond the measured keys, the slope of the nearest pair.
    i = 0 if key < 53 else 1
    slope = (logs[i + 1] - logs[i]) / (known[i + 1] - known[i])
    return math.exp(logs[i] + slope * (key - known[i]))


def _string(key, f0):
    length = _length(key)
    if key <= LAST_WOUND:
        core = float(np.interp(key, (1, 7, 8, 9, 13, 14, 20), np.array((1.55, 1.48, 1.45, 1.20, 1.10, 0.95, 0.95)) * 1e-3))
        tension = float(np.interp(key, (1, 8, 9, 13, 14, 20), (1700.0, 1781.0, 1250.0, 1150.0, 865.0, 865.0)))
        density = tension / (2 * length * f0) ** 2
        area = math.pi / 4 * core**2
        copper = density - STEEL_DENSITY * area
        outer = core + math.sqrt(core**2 + 4 * copper / (math.pi * 8900 * math.pi / 4)) - core
        eta, bending = 0.3e-4, 0.8e-3
        # The two lowest notes rang twice too long. Assumed: it stands for all that a heavy string loses besides its steel.
        air = float(np.interp(key, (1, 4, 8), (0.045, 0.020, 0.2e-3)))
    else:
        core = float(np.interp(key, (33, 53, 71, 88), np.array((1.0525, 0.921, 0.794, 0.72)) * 1e-3))
        area = math.pi / 4 * core**2
        density, outer = STEEL_DENSITY * area, core
        eta, bending, air = 1e-4 * float(np.interp(key, HIGH, (0.3, 0.9))), 0.45e-3, 0.2e-3
    return StringDefinition(
        id=f"piano_{key}", name=f"Piano key {key}", material="steel", length=length, diameter=outer,
        linear_density=density, bending_stiffness=STEEL_MODULUS * math.pi / 64 * core**4, f0=f0,
        eta_friction=eta, eta_bending=bending, axial_stiffness=STEEL_MODULUS * area, air_excess=air,
        provenance="interpolated from Chabassier, Chaigne and Joly, table III; losses assumed")


def _hammer(key, damping):
    """Mass interpolated; the scatter of the five published felts is smoothed by straight lines."""
    k = np.array(sorted(MEASURED))
    mass, p, stiff = (np.array([MEASURED[i][j] for i in k]) for j in (3, 4, 5))
    exponent = float(np.polyval(np.polyfit(k, p, 1), key))
    firmness = np.log(stiff * REFERENCE**p)
    force = math.exp(np.polyval(np.polyfit(k, firmness, 1), key))
    # With the published values alone the treble hammers stay too long: some notes (A#6) lose their fundamental. These corrections are
    # assumed, and set on the second and third partials of recorded notes from soft to loud: lighter hammers, with a felt that is soft
    # when it is hardly pressed and stiffens fast. From D5 up the notes are then dark when soft and bright when loud.
    light = math.exp(np.interp(key, TREBLE_KEYS, np.log((1.0, 0.80, 0.42, 0.23, 0.27, 0.22, 0.18))))
    hard = 2 ** np.interp(key, TREBLE_KEYS, (0.0, -0.7, -1.8, -1.3, 0.9, 2.9, 5.1))
    rounder = float(np.interp(key, TREBLE_KEYS, (exponent, 3.8, 4.5, 4.5, 4.0, 4.0, 3.2)))
    return Hammer(float(light * np.polyval(np.polyfit(k, mass, 1), key)), hard * force / REFERENCE**rounder, rounder, damping)


@lru_cache
def stretch():
    """Cents above equal temperament, per key; A4 is not moved. Octaves are tuned on their
    partials, as a tuner does: the 4th of a note agrees with the 2nd of the note an octave
    higher, and little by little from C5 to C7 the 2nd agrees with the 1st instead."""
    b = np.array([_string(k, frequency(k)).inharmonicity for k in KEYS])

    def sharp(n, inharmonicity):       # partial n above n times the fundamental, cents
        return 600 * np.log2((1 + inharmonicity * n * n) / (1 + inharmonicity))

    high = np.interp(np.arange(1, 77), (52, 76), (0.0, 1.0))
    octave = (1 - high) * (sharp(4, b[:-12]) - sharp(2, b[12:])) + high * sharp(2, b[:-12])
    curve = np.zeros(88)
    first, last = 36, 48                                # A3 to A4 (from zero): even steps
    curve[first:last + 1] = octave[first] * (np.arange(13) / 12 - 1)
    for k in range(last + 1, 88):
        curve[k] = curve[k - 12] + octave[k - 12]
    for k in range(first - 1, -1, -1):
        curve[k] = curve[k + 12] - octave[k]
    return curve


def make_key(number, a4=440.0, detune=0.5, felt_damping=0.10, felt=1.0):
    """detune: cents between the outer strings and the middle one, less at the top. felt: stiffness factor."""
    if number not in KEYS:
        raise ValueError("piano keys go from 1 (A0) to 88 (C8)")
    f0 = frequency(number, a4) * 2 ** (stretch()[number - 1] / 1200)
    one = _string(number, f0)
    count = string_count(number)
    # Unequal steps, different on each key but always the same: three equal steps would beat as one.
    rng = np.random.default_rng(number)
    cents = np.array({1: (0.0,), 2: (-0.5, 0.5), 3: (-0.9, 0.0, 1.0)}[count]) * detune
    cents = cents * rng.uniform(0.6, 1.4, count) * np.interp(number, HIGH, (1.0, 0.7))
    strings = tuple(replace(one, id=f"{one.id}{'abc'[i]}", f0=f0 * 2 ** (c / 1200))
                    for i, c in enumerate(cents - cents.mean()))
    hammer = _hammer(number, felt_damping)
    hammer = replace(hammer, stiffness=hammer.stiffness * felt)
    k = sorted(MEASURED)
    strike = float(np.interp(number, k, [MEASURED[i][6] / MEASURED[i][0] for i in k]))
    return Key(number, strings, hammer, strike, number <= LAST_DAMPER)
