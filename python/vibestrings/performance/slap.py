"""Right hand of slap bass: the thumb hits the low strings, a finger pulls the high ones away and lets them snap back."""
from __future__ import annotations

from ..exciters.pluck import Pluck, PluckProfile
from ..exciters.slap import Slap

# A finger hooked under the string: it leaves quickly. Assumed.
HOOK = PluckProfile("hook", 6.0e5, 2.0, 1.0, 0.25e-3, 0.40, 0.08)
# From the force that the same player gives to a plucked note (4 to 5 N on a bass at velocity 100). Assumed.
SPEED = 0.6              # m/s of the thumb per N
POP = 3.0                # N of the pull per N
POP_PLACE = 0.215        # m from the bridge, past the end of the neck


def way(string, strings):
    """"slap" with the thumb on the lower half of the strings, "pop" on the others."""
    return "slap" if string < strings / 2 else "pop"


def attack(kind, time, string, force):
    """Event of one note. force: N, of a plucked note with the same effort. `time` is when the thumb lands or the finger starts to pull."""
    if kind == "slap":
        return Slap(time, string, SPEED * force)
    return Pluck(time, string, POP * force, 0.0, HOOK, POP_PLACE)


def lead(kind, string, length, force):
    """Seconds between `time` and the sound."""
    if kind == "slap":
        return 0.0
    a = min(POP_PLACE, 0.45 * length)
    return HOOK.pull_time(POP * force, a * (length - a) / (length * string.tension))
