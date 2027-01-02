"""Left hand on one or several strings: collects its moves, then gives them as events."""
from __future__ import annotations

import math

import numpy as np

from ..exciters.finger import EndMotion, PitchCurve, Touch
from . import vibrato

LANDING = 0.008           # s, a finger that lands or leaves
# Orders of magnitude, assumed: height of the string above the fret, and how far a finger
# drags it sideways before letting it go.
FRET_HEIGHT, PULL = 1.0e-3, 1.2e-3


class LeftHand:
    """Stops are in semitones above the open string, not always whole; times in seconds.

    fretted: a slide goes from fret to fret. Calls for one string must follow the time.
    """

    def __init__(self, strings: int, fretted: bool = False):
        self.fretted = fretted
        self.curve = {s: [] for s in range(strings)}
        self.end = {s: [] for s in range(strings)}
        self.touches = []

    def at(self, string):
        """Where the finger is, in semitones."""
        c = self.curve[string]
        return c[-1][1] / 100 if c else 0.0

    def _go(self, string, time, semitones):
        c = self.curve[string]
        if c and time <= c[-1][0]:
            raise ValueError("the moves of the left hand on a string must follow each other")
        c.append((time, 100.0 * semitones))

    def stop(self, time, string, semitones, seconds=LANDING):
        """The sounding length changes around `time`; the string keeps its vibration."""
        if self.curve[string]:
            self._go(string, max(time - seconds / 2, self.curve[string][-1][0] + 1e-4), self.at(string))
            self._go(string, time + seconds / 2, semitones)
        else:
            self._go(string, min(0.0, time), semitones)

    def slide(self, time, string, semitones, seconds):
        """The finger stays on the string and goes to another stop, reached at time + seconds."""
        start = self.at(string)
        steps = int(round(abs(semitones - start)))
        if not self.fretted or steps < 1:
            self._go(string, time, start)
            for x in np.linspace(0, 1, 9)[1:]:      # starts and arrives gently
                self._go(string, time + x * seconds, start + (semitones - start) * 0.5 * (1 - math.cos(math.pi * x)))
            return
        for k in range(1, steps + 1):
            self.stop(time + seconds * k / steps, string, start + (semitones - start) * k / steps,
                      min(0.004, 0.5 * seconds / steps))

    def bend(self, time, string, semitones, seconds):
        """The string is pushed aside behind the same fret: its pitch goes up by `semitones`."""
        start = self.at(string)
        self._go(string, time, start)
        for x in np.linspace(0, 1, 9)[1:]:
            self._go(string, time + x * seconds, start + semitones * 0.5 * (1 - math.cos(math.pi * x)))

    def _move_end(self, string, *points):
        e = self.end[string]
        if e and points[0][0] <= e[-1][0]:
            raise ValueError("the string end is still moving")
        e.extend(points)

    def hammer(self, time, string, semitones, height=FRET_HEIGHT, fall=0.002):
        """Hammer-on: the finger throws the string down on the fret, and it sounds again."""
        if semitones <= self.at(string):
            raise ValueError("a hammer-on goes up")
        self.stop(time, string, semitones, 0.002)
        self._move_end(string, (time - fall, height, 0.0), (time, 0.0, 0.0))

    def pull(self, time, string, semitones, side=PULL, drag=0.012):
        """Pull-off: the finger drags the string sideways, then leaves it to a lower stop."""
        if semitones >= self.at(string):
            raise ValueError("a pull-off goes down")
        self.stop(time, string, semitones, 0.002)
        self._move_end(string, (time - drag, 0.0, 0.0), (time - 0.0005, -0.3 * side, side),
                       (time + 0.0005, 0.0, 0.0))

    def vibrato(self, start, end, string, depth, rate, below=0.0, upward=False, habit=vibrato.FRETTED, seed=0):
        """Depth in cents each way. upward: above the note only, see `vibrato.curve`."""
        base, rng = 100 * self.at(string), np.random.default_rng((seed, len(self.curve[string]), string))
        times = np.arange(LANDING, end - start - LANDING, vibrato.STEP)
        cents = base + vibrato.curve(times, depth, rate, rng, habit, below=below, upward=upward)
        for t, c in zip(times.tolist(), cents.tolist()):
            self._go(string, start + t, c / 100)

    def harmonic(self, time, string, node, resistance=0.5):
        """A finger lies lightly at `node`, in metres from the bridge."""
        self.touches.append(Touch(time, string, node, resistance))

    def lift(self, time, string):
        self.touches.append(Touch(time, string, 0.0, 0.0))

    def events(self):
        out = [PitchCurve(s, tuple(c)) for s, c in self.curve.items() if c]
        out += [EndMotion(s, tuple(e)) for s, e in self.end.items() if e]
        return out + self.touches


def touch_range(events, strings):
    """`touch_range` that `PreparedStrings` needs for the light fingers among the events."""
    places = [e.place / strings[e.string].length for e in events if isinstance(e, Touch)]
    return min(1.0, max(places) + 0.02) if places and max(places) > 0 else 0.0


def highest_stops(events, strings, above=1200.0, by="finger"):
    """(strings, events, `highest`) so that `PreparedStrings` can follow curves that go high.

    A string whose curve passes `above` cents is prepared at the lowest pitch it plays rather than open:
    its stiffness and losses are then closer to those of the notes. above: one value or one per string.
    """
    above = np.broadcast_to(above, (len(strings),))
    strings, out, highest = list(strings), [], np.zeros(len(strings))
    for e in events:
        if isinstance(e, PitchCurve):
            cents = [c for _, c in e.points]
            if max(cents) > above[e.string]:
                s, low = e.string, max(0.0, min(cents))
                if low > 0.0:
                    strings[s] = strings[s].stopped(strings[s].f0 * 2 ** (low / 1200), by=by)
                highest[s] = max(cents) - low
                e = PitchCurve(s, tuple((t, c - low) for t, c in e.points))
        out.append(e)
    return strings, out, highest


def beside_open(tuning, string):
    """(string, stop): where a finger vibrates while an open string is bowed. tuning: MIDI notes, low to high.

    The octave on the next string rings with the second partial of the open one. The highest string has no such
    neighbour: the finger goes to its own pitch on the string below.
    """
    if string + 1 < len(tuning):
        return string + 1, 12 - (tuning[string + 1] - tuning[string])
    return string - 1, tuning[string] - tuning[string - 1]


def node(length, partial, nearest=0.0):
    """Place (m from the bridge) of a node of `partial` on a string stopped at `length`, on the
    bridge side of its middle, as far as possible but beyond `nearest`.

    A real finger is often at the mirror place, near the nut: the same partials are damped.
    """
    if partial < 2:
        raise ValueError("a harmonic is partial 2 or higher")
    for k in range(partial // 2, 0, -1):
        if math.gcd(k, partial) == 1:
            place = length * k / partial
            if place > nearest:
                return place
    raise ValueError(f"no room to touch partial {partial}: play it on a longer string")
