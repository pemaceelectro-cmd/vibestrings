"""A slur of a bowed instrument: what the finger, the bow and the vibrato do between two notes of one stroke.

The values were set so that slurs of the violin, measured like those of a recorded violinist, show the same course of pitch, level and
high partials around the change, and a vibrato that goes on: docs/ALGORITHMS.md, "Slurs". The other instruments of the family use the same.
Each slur has its own times and shares. C++: cpp/engine/Bowed.cpp and Sway.h.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

GLIDE, FALL = 0.022, 0.010      # s, a finger that goes to a near stop; one that falls or leaves farther away
NEAR = 2                        # semitones: the farthest near stop
GLIDE_SPREAD = 0.4              # standard deviation of the logarithm of these times
EASE_SPEED, EASE_FORCE, EASE_MOST = 0.30, 0.35, 0.6              # shares that the bow gives up while the finger moves, and the most
EASE_SPREAD = 0.5               # the same deviation, for them
EASED, BACK_AGAIN = 0.015, 0.05       # s, when the bow is lightest, and as before
FLESH, LEAVING = 0.2, 0.012     # of the impedance of the string, and s: a finger between two notes takes from the high partials
OVERLAP = 0.02                  # s that the bow stays on the string that it leaves
WRITTEN = 0.5                   # of the shares and of the flesh in a written part, where the bow already grew lighter at the end of the note before
KEPT = 0.5, 1.0                 # of the vibrato, across a slur: from, to
DELAY, RISE = 0.05, 0.25        # s, before what is missing of the vibrato comes back, and its time to do so


def mild(rng):
    return min(2.0, max(-2.0, rng.standard_normal()))


@dataclass(frozen=True)
class Slur:
    glide: float                # s
    speed: float                # shares left to the bow when it is lightest
    force: float
    flesh: float                # of the impedance of the string
    overlap: float              # s


def draw(rng, semitones):
    """One slur over this interval."""
    glide = (GLIDE if abs(semitones) <= NEAR else FALL) * math.exp(GLIDE_SPREAD * mild(rng))
    much = math.exp(EASE_SPREAD * mild(rng))
    return Slur(glide, 1 - min(EASE_MOST, EASE_SPEED * much), 1 - min(EASE_MOST, EASE_FORCE * much), FLESH * much,
                OVERLAP * math.exp(GLIDE_SPREAD * mild(rng)))


def glide(start, seconds, before, after, points=7):
    """[(time, cents)]: the pitch leaves gently and arrives gently."""
    return [(start + x * seconds, before + (after - before) * x * x * (3 - 2 * x)) for x in np.linspace(0, 1, points).tolist()]


def lighten(way, start, room, speed, force):
    """[(time, speed, force)] of the bow of a written part around the start of a slurred note that lasts `room` seconds: lightest while the finger moves."""
    eased, back = min(0.4 * EASED, 0.1 * room), min(BACK_AGAIN - 0.6 * EASED, 0.5 * room)
    light = [1 - WRITTEN * (1 - x) for x in (way.speed, way.force)]
    return [(start + eased, light[0] * speed, light[1] * force), (start + back, speed, force)]
