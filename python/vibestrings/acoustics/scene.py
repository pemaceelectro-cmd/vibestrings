"""Rectangular room: size, materials, air, and reverberation time per band.

Simplified from VibeReverb (src/acoustics/Room.h, Materials.h, AirAbsorption.h and
src/state/FactoryPresets.h; GPL v3). Only the shoebox is kept.

Coordinates in metres: x from left to right as heard by a listener facing the stage,
y from the stage wall to the back wall, z up. The origin is a corner on the floor.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..dsp.band_filter import BANDS

# Random-incidence absorption at 125, 250, 500, 1000, 2000 and 4000 Hz: typical
# published values and fitted whole surfaces, copied from VibeReverb.
MATERIALS = {
    "concrete": (0.01, 0.01, 0.02, 0.02, 0.02, 0.03),
    "brick": (0.03, 0.03, 0.03, 0.04, 0.05, 0.07),
    "plaster": (0.01, 0.02, 0.02, 0.03, 0.04, 0.05),
    "gypsum_board": (0.29, 0.10, 0.05, 0.04, 0.07, 0.09),
    "rough_stone": (0.02, 0.02, 0.03, 0.04, 0.05, 0.05),
    "marble": (0.01, 0.01, 0.01, 0.01, 0.02, 0.02),
    "wood_panelling": (0.28, 0.22, 0.17, 0.09, 0.10, 0.11),
    "wood_floor": (0.15, 0.11, 0.10, 0.07, 0.06, 0.07),
    "heavy_curtains": (0.14, 0.35, 0.55, 0.72, 0.70, 0.65),
    "acoustic_tiles": (0.70, 0.66, 0.72, 0.92, 0.88, 0.75),
    "hall_walls": (0.25, 0.19, 0.13, 0.09, 0.10, 0.11),
    "treated_walls": (0.30, 0.27, 0.15, 0.11, 0.13, 0.15),
    "wooden_pews": (0.24, 0.30, 0.33, 0.41, 0.43, 0.43),
    "furnished_floor": (0.10, 0.45, 0.62, 0.64, 0.64, 0.64),
    "seated_audience": (0.39, 0.57, 0.80, 0.94, 0.92, 0.87),
    "audience_and_stage": (0.35, 0.50, 0.70, 0.81, 0.79, 0.75),
}


def sound_speed(temperature):
    """m/s, temperature in degrees Celsius."""
    return 331.3 * np.sqrt(1 + temperature / 273.15)


def air_energy_attenuation(f, temperature, humidity):
    """Energy attenuation m in 1/m, ISO 9613-1 at 101.325 kPa. Humidity in %."""
    f2 = np.asarray(f, float) ** 2
    t = temperature + 273.15
    ratio = t / 293.15
    h = humidity * 10 ** (-6.8346 * (273.16 / t) ** 1.261 + 4.6151)
    oxygen = 24 + 4.04e4 * h * (0.02 + h) / (0.391 + h)
    nitrogen = ratio ** -0.5 * (9 + 280 * h * np.exp(-4.170 * (ratio ** (-1 / 3) - 1)))
    relaxation = (0.01275 * np.exp(-2239.1 / t) / (oxygen + f2 / oxygen)
                  + 0.1068 * np.exp(-3352.0 / t) / (nitrogen + f2 / nitrogen))
    # The amplitude coefficient is in Np/m; energy decays twice as fast.
    return 2 * f2 * (1.84e-11 * np.sqrt(ratio) + ratio ** -2.5 * relaxation)


@dataclass(frozen=True)
class Room:
    width: float            # x, m
    length: float           # y, m
    height: float           # z, m
    walls: str = "plaster"  # names in MATERIALS
    ceiling: str = "wood_panelling"
    floor: str = "seated_audience"
    scattering: float = 0.2  # share of the energy scattered at each reflection
    temperature: float = 20.0
    humidity: float = 50.0

    def __post_init__(self):
        if not all(1.0 <= d <= 150.0 for d in self.size):
            raise ValueError("room dimensions must be between 1 and 150 m")
        if not 0.0 <= self.scattering <= 1.0:
            raise ValueError("scattering must be between 0 and 1")
        for name in (self.walls, self.ceiling, self.floor):
            if name not in MATERIALS:
                raise ValueError(f"unknown material {name!r}")

    @property
    def size(self):
        return self.width, self.length, self.height

    @property
    def volume(self):
        return self.width * self.length * self.height

    @property
    def areas(self):
        """Walls, ceiling, floor, m^2."""
        floor = self.width * self.length
        return np.array([2 * (self.width + self.length) * self.height, floor, floor])

    @property
    def mean_free_path(self):
        return 4 * self.volume / self.areas.sum()

    @property
    def sound_speed(self):
        return sound_speed(self.temperature)

    def absorption(self):
        """[walls/ceiling/floor, band]; held constant above 4 kHz."""
        octaves = BANDS[:6]
        return np.array([np.interp(BANDS, octaves, MATERIALS[m])
                         for m in (self.walls, self.ceiling, self.floor)])

    def rt60(self):
        """Eyring reverberation time at each band, seconds."""
        area = self.areas.sum()
        mean = self.areas @ self.absorption() / area
        air = air_energy_attenuation(BANDS, self.temperature, self.humidity)
        t = 0.161 * self.volume / (-area * np.log(1 - mean) + 4 * air * self.volume)
        return np.clip(t, 0.1, 30.0)


# Sizes and materials of four VibeReverb factory spaces.
ROOMS = {
    "small_room": Room(5.0, 6.0, 2.6, "gypsum_board", "plaster", "furnished_floor"),
    "chamber_hall": Room(12.3, 22.9, 10.2, "gypsum_board", "plaster", "audience_and_stage"),
    "concert_hall": Room(19.1, 48.9, 17.75, "hall_walls", "plaster", "seated_audience"),
    "church": Room(14.0, 35.0, 15.0, "rough_stone", "wood_panelling", "wooden_pews"),
}
