"""One plucked or driven note on a whole instrument: the free strings ring in sympathy."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal import resample_poly

from ..electric.instruments import ElectricInstrument
from ..exciters.finger import PitchCurve
from ..exciters.pluck import Damp, Pluck
from ..exciters.sustainer import Sustain, Sustainer
from ..instruments.fingerboard import FingerboardStrings
from ..instruments.simulator import PreparedStrings, StringSimulator
from ..resonators.modal_body import ModalBody, solid_body
from . import fingering, slap
from .fingering import Hand

FS, FS_ELECTRIC = 48000, 96000
TECHNIQUES = ("fingers", "slap")


@dataclass(frozen=True)
class Plucked:
    strings: tuple
    tuning: tuple            # MIDI notes of the open strings
    body: ModalBody
    force: tuple             # N, per string, at velocity 100
    from_bridge: float       # m, plucking point
    profile: tuple           # per string
    angle: float             # rad, 0 = perpendicular to the plate
    damping: float           # N s/m, hand that stops a string
    by: str = "finger"       # what stops the string: "fret" or "finger"
    hand: Hand = fingering.VIOLIN
    reach: int = 12          # semitones above the open string
    top_reach: int = 19      # the same on the highest string
    spread: float = 0.018    # s, between the notes of a chord, low strings first
    ring: float = 5.0        # s, longest note
    electric: ElectricInstrument | None = None       # then `body` is not used
    sustainer: Sustainer | None = None               # drives the notes instead of a pluck
    harmonic: bool = False   # polarity of the sustainer reversed
    technique: str = "fingers"       # one of TECHNIQUES; "slap" needs an electric instrument with a fingerboard


DRIVE = 0.006                # N, largest force of the sustainer per newton of the pick, assumed


def swell(force, seconds):
    """The device pressed on the note, then held more lightly, then lifted: points of a `Sustain`."""
    seconds = max(seconds, 0.12)
    points = ((0.0, 0.0), (0.03, 2.5 * force), (0.5, 2.5 * force), (0.9, force))
    return (*(p for p in points if p[0] < seconds - 0.06), (seconds - 0.05, force), (seconds, 0.0))


def by_ear(strings, body, axis, partials=5, fs=FS):
    """Offsets (cents) that put the first partials in tune on average.

    `PreparedStrings` puts the fundamental in tune. Next to a resonance of the body, the bridge pulls
    the fundamental alone, and the note would then be heard sharp or flat with its other partials.
    """
    offsets = []
    k = np.arange(1, partials + 1)
    for i, s in enumerate(strings):
        y = body.admittance(k * s.f0, fs, 2 * i + axis, 2 * i + axis) * s.impedance
        shift = 1200 / np.log(2) * np.angle((1 - y) / (1 + y)) / (2 * np.pi * k)
        offsets.append(shift[0] - np.mean(shift))
    return offsets


def over_board(p):
    """The strings can hit a fingerboard: each is then computed alone (`instruments/fingerboard.py`)."""
    return bool(p.electric and p.electric.board and not p.sustainer and (p.by == "finger" or p.technique == "slap"))


def render_note(job):
    """One pluck. job: (Plucked, string, fingers, force, damping time, pitch bends).

    fingers: per string, semitones above the open string held when the note starts.
    Returns the pressure, or the voltages of the pickups of an electric instrument.
    """
    p, string, fingers, force, stop, bends = job
    strings = [s.stopped(s.f0 * 2 ** (x / 12), by=p.by) if x else s
               for s, x in zip(p.strings, fingers)]
    # The hand stays at its place when the string is shorter, but not past its middle.
    position = [min(p.from_bridge / s.length, 0.45) for s in strings]
    # In tune along the axis that is pulled the most.
    e = p.electric
    axis = 0 if e else int(p.angle > 0.8)        # a pickup hears the motion towards it
    # Short loops have no room for the filters at the lower rate.
    fs = FS_ELECTRIC if e or max(s.f0 for s in strings) * 2 ** (max([0.0] + [x for _, x in bends]) / 12) > 1300 else FS
    events = [Pluck(0.0, string, force, angle=p.angle, profile=p.profile[string])]
    if p.technique == "slap" and over_board(p):
        events = [slap.attack(slap.way(string, len(strings)), 0.0, string, force)]
    ring = p.ring
    if p.sustainer:
        ring = max(ring, stop + 1.2)
        events = [Sustain(0.0, string, swell(DRIVE * force * (3 if p.harmonic else 1), stop), p.harmonic)]
    if stop < ring:
        events.append(Damp(stop, string, p.damping))
        ring = min(ring, stop + 1.2)
    if bends:
        # Trills are slurred: the finger strikes and leaves in 8 ms.
        curve, level = [(0.0, 0.0)], 0.0
        for t, up in bends:
            if t > curve[-1][0] + 0.005:
                curve += [(t - 0.004, level), (t + 0.004, 100.0 * up)]
                level = 100.0 * up
        events.append(PitchCurve(string, tuple(curve)))
    if over_board(p):
        highest = np.zeros(len(strings))
        highest[string] = 100.0 * max([0.0] + [x for _, x in bends])
        simulator = FingerboardStrings(strings, fs, e.neck, e.pickups, e.board, p.from_bridge, highest,
                                       full=[s.length for s in p.strings], fretted=p.by == "fret")
    else:
        body = solid_body(e.neck, [s.length for s in strings]) if e else p.body
        offsets = by_ear(strings, body, axis, fs=fs) if p.by == "fret" else None
        simulator = StringSimulator(PreparedStrings(strings, fs, body, position, tuning_cents=offsets, tuning_axis=axis,
                                                    pickups=e.pickups if e else (), sustainer=p.sustainer))
    rendered = simulator.render(int(ring * fs), events)
    if e:
        sound = simulator.emf.astype(np.float32)
    else:
        sound = rendered[0]
        if fs != FS:
            sound, fs = resample_poly(sound, FS, fs), FS
    n = min(sound.shape[-1], int(0.3 * fs))
    sound[..., -n:] *= 0.5 * (1 + np.cos(np.linspace(0, np.pi, n)))
    return sound
