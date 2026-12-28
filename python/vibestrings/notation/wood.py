"""Col legno: the stick of the bow on the string, thrown (battuto) or drawn (tratto). One note, one computation of the instrument.

Battuto is a free mass that meets the string and bounces off, as in `performance.bowed`. Tratto is a bow stroke in which wood takes the
place of the hair: a narrow, uneven contact with little rosin. The string slips most of the time, so the pitch is faint under a breath
of friction. No measurement of this contact was found: its values are assumed. See docs/ALGORITHMS.md, "MusicXML".
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal import resample_poly

from ..exciters.bow import Bow, BowStroke
from ..exciters.finger import PitchCurve
from ..exciters.hammer import Strike
from ..exciters.pluck import Damp
from ..instruments.simulator import PreparedStrings, StringSimulator
from ..performance.bowed import FS, FS_OUT, STICK

TECHNIQUES = ("col legno", "col legno tratto")
RELEASE = 1.2                    # s, kept after the hand has stopped the string
RINGS = 3.0                      # s, longest note


@dataclass(frozen=True)
class Stick(Bow):
    """Varnished wood with a trace of rosin, drawn across the string."""
    name: str = "stick"
    width: float = 0.002
    hair_impedance: float = 40.0
    roughness: float = 0.35
    grip: float = 0.08           # share of the friction of rosin

    def friction_table(self):
        table, step = super().friction_table()
        return self.grip * table, step


def render(job):
    """Pressure at `FS_OUT`. job: (player, technique, string, stops per string, level, seconds, pitch bends)."""
    try:
        return _render(*job)
    except ValueError:                               # no room for the bends in the loop: the note is held
        if not job[-1]:
            raise
        return _render(*job[:-1], ())


def _render(player, technique, string, stops, level, length, bends):
    low = min([0.0, *(x for _, x in bends)])
    curve, now = [(0.0, -100.0 * low)], -100.0 * low
    for t, x in bends:                               # the finger strikes and leaves in 8 ms
        if t > curve[-1][0] + 0.005:
            curve += [(t - 0.004, now), (t + 0.004, 100.0 * (x - low))]
            now = 100.0 * (x - low)
    stops = tuple(x + low * (s == string) for s, x in enumerate(stops))
    highest = np.zeros(len(stops))
    highest[string] = max(c for _, c in curve)
    strings = [s.stopped(s.f0 * 2 ** (x / 12), by="finger") if x else s for s, x in zip(player.strings, stops)]
    drawn = technique == "col legno tratto"
    usual = player.distance[string] if isinstance(player.distance, tuple) else player.distance
    place = usual * player.closer(stops[string]) if drawn else player.pluck_place
    position = np.array([min(place / s.length, 0.45) for s in strings])
    if drawn:
        end, fast = length, min(0.06, 0.3 * length)
        speed, force = 1.2 * player.speed * level**0.7, 1.3 * player.weight(string, stops[string], level)
        events = [BowStroke(string, ((0.0, 0.3 * speed, 0.3 * force), (fast, speed, force), (max(fast + 0.01, end - fast), speed, force), (end + 0.03, 0.6 * speed, 0.0)))]
    else:
        end = min(length, RINGS)
        events = [Strike(0.0, (string,), player.stick_speed * level, STICK)]
    events.append(Damp(end + 0.03 * drawn, string, player.pluck_damping))
    if bends:
        events.append(PitchCurve(string, tuple(curve)))
    prepared = PreparedStrings(strings, FS, player.body, position, tuning_axis=1, bow=Stick() if drawn else Bow(), highest=highest)
    x = resample_poly(StringSimulator(prepared).render(int((end + RELEASE) * FS), events)[0], 1, FS // FS_OUT)
    n = int(0.3 * FS_OUT)
    x[-n:] *= 0.5 * (1 + np.cos(np.linspace(0, np.pi, n)))
    return x.astype(np.float32)
