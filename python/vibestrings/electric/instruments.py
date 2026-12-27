"""Electric instruments: strings, neck and body, pickups and electronics.

Places are counted from the bridge. Names are generic. Values with a source are published
measurements (docs/ALGORITHMS.md); the others are assumed.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..model.fingerboard import Fingerboard
from .circuit import Circuit
from .pickups import HUMBUCKER_COIL_FIELD, MagneticPickup


@dataclass(frozen=True)
class ElectricInstrument:
    strings: tuple           # names of string presets, lowest first
    tuning: tuple            # MIDI notes
    neck: str                # "guitar" or "bass", see `solid_body`
    pickups: tuple
    circuit: Circuit         # with its usual switch position
    positions: dict          # switch positions by name
    fretless: bool = False
    board: Fingerboard | None = None      # that the strings can hit: always without frets, only when slapped with frets


GUITAR_STRINGS = ("wound_steel_e2", "wound_steel_a2", "wound_steel_d3", "electric_g3", "electric_b3", "electric_e4")
BASS_STRINGS = ("bass_e1", "bass_a1", "bass_d2", "bass_g2")


def single(name, place, **kw):
    return MagneticPickup(name, (place,), **kw)


def humbucker(name, place, **kw):
    """Two coils 18 mm apart, seen as one: their voltages add, hum would cancel."""
    values = dict(field=HUMBUCKER_COIL_FIELD, resistance=8e3, inductance=4.2, capacitance=100e-12, eddy=5e5)
    return MagneticPickup(name, (place - 9e-3, place + 9e-3), **{**values, **kw})


# Coil values: inductances listed in "Pickup Measuring Techniques" (2.2, 4.2, 8.0, 6.0 and 3.6 H).
# Resistances and capacitances: orders of magnitude of the same article and of sound-au.com.
SINGLE_COILS = ElectricInstrument(
    GUITAR_STRINGS, (40, 45, 50, 55, 59, 64), "guitar",
    (single("bridge", 0.041), single("middle", 0.098), single("neck", 0.162)),
    Circuit(selected=(False, False, True)),
    {"bridge": (True, False, False), "bridge+middle": (True, True, False), "middle": (False, True, False),
     "middle+neck": (False, True, True), "neck": (False, False, True)})
HUMBUCKERS = ElectricInstrument(
    GUITAR_STRINGS, (40, 45, 50, 55, 59, 64), "guitar",
    (humbucker("bridge", 0.045, resistance=14e3, inductance=8.0), humbucker("neck", 0.150)),
    Circuit(volume_pot=500e3, tone_pot=500e3, selected=(True, False)),
    {"bridge": (True, False), "both": (True, True), "neck": (False, True)})
FRETS = Fingerboard(action=2.0e-3, relief=0.25e-3, end=0.268)       # 20 frets, usual setting
# One coil per pair of strings.
SPLIT_COIL = MagneticPickup("split", ((0.149, 0.149, None, None), (None, None, 0.122, 0.122)), distance=4e-3,
                            resistance=11e3, inductance=6.0, eddy=1e6)
SPLIT_BASS = ElectricInstrument(BASS_STRINGS, (28, 33, 38, 43), "bass", (SPLIT_COIL,), Circuit(tone_capacitor=47e-9),
                                {"split": (True,)}, board=FRETS)
JAZZ_COILS = (single("bridge", 0.064, distance=4e-3, resistance=7.5e3, inductance=3.6),
              single("neck", 0.155, distance=4e-3, resistance=7.5e3, inductance=3.6))
TWO_COIL_BASS = ElectricInstrument(BASS_STRINGS, (28, 33, 38, 43), "bass", JAZZ_COILS,
                                   Circuit(tone_capacitor=47e-9, blend_pot=250e3, selected=(True, True), levels=(1.0, 1.0)),
                                   {"both": (True, True), "bridge": (True, False), "neck": (False, True)}, board=FRETS)
FRETLESS_BASS = ElectricInstrument(BASS_STRINGS, (28, 33, 38, 43), "bass", JAZZ_COILS,
                                   Circuit(tone_capacitor=47e-9, blend_pot=250e3, selected=(True, True), levels=(1.0, 0.6)),
                                   TWO_COIL_BASS.positions, fretless=True, board=Fingerboard())
ELECTRIC = {"single-coils": SINGLE_COILS, "humbuckers": HUMBUCKERS, "split-bass": SPLIT_BASS,
            "two-coil-bass": TWO_COIL_BASS, "fretless-bass": FRETLESS_BASS}
