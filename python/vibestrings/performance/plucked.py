"""Plays a phrase on one plucked instrument, in one simulation: slurs keep the vibration.

A note is plucked, or only made by the left hand on a string that already sounds: hammer-on,
pull-off, slide or bend. The gestures are plain defaults, not a model of a musician.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np

from ..exciters.pluck import FINGER, Damp, Pluck, PluckProfile
from . import slap
from .fingering import Neck, Request, choose
from .left_hand import LeftHand, node

STRUCK = ("pluck", "slap", "pop")      # by the right hand; the last two need a fingerboard to hit
ATTACKS = (*STRUCK, "hammer", "pull", "slide", "bend")
MUTE = 0.35              # N s/m, side of the hand on the strings near the bridge, assumed


@dataclass(frozen=True)
class Note:
    start: float             # beats
    beats: float
    pitch: float             # MIDI, as heard
    attack: str = "pluck"    # one of ATTACKS; those that are not in STRUCK go on from the note before on the string
    level: float = 1.0
    harmonic: int = 0        # partial left by a light finger, lifted once the string is plucked
    mute: bool = False       # palm mute
    vibrato: float = 0.0     # cents each way; none on an open string
    move: float = 0.08       # s, length of a slide or bend
    string: int | None = None
    finger: int | None = None
    position: int | None = None

    def __post_init__(self):
        if self.attack not in ATTACKS:
            raise ValueError(f"attack is one of {ATTACKS}")
        if self.harmonic and self.attack != "pluck":
            raise ValueError("a harmonic is plucked")


@dataclass(frozen=True)
class Player:
    strings: tuple
    neck: Neck
    force: tuple             # N, per string
    from_bridge: float       # m, plucking point
    profile: tuple = (FINGER,) * 6
    angle: float = 0.5
    damping: float = 5.0     # N s/m, hand that stops a string
    vibrato_rate: float = 4.0
    pushes: bool = False     # vibrato by pushing the string aside: the pitch only rises, except on a bent string
    tune: Callable | None = None      # (string, semitones) -> cents that put the note in tune by ear

    def finger_phrase(self, notes):
        """The same notes, in order of time, with string, finger and position. ValueError if one cannot be played."""
        notes = sorted(notes, key=lambda n: (n.start, n.pitch))
        out, asked = list(notes), []
        for k, n in enumerate(notes):
            if n.harmonic and n.string is None:
                stop = n.pitch - 12 * np.log2(n.harmonic)
                near = [s for s, p in enumerate(self.neck.tuning) if abs(stop - p) < 0.3]
                if not near:
                    raise ValueError("give the string of an artificial harmonic")
                out[k] = replace(n, string=near[-1])
            elif not n.harmonic:
                asked.append((k, Request(n.start, n.start + n.beats, n.pitch, 0, n.string, n.finger, n.position)))
        # A slur stays on the string of the note it goes on from, so that string must reach both.
        group = list(range(len(asked)))          # notes tied by slurs have the same number
        for i, (k, q) in enumerate(asked):
            if notes[k].attack not in STRUCK:
                before = [j for j in range(i) if asked[j][1].off >= q.on - 1e-6 and asked[j][1].on < q.on]
                if not before:
                    raise ValueError("a slurred note needs a note before it that still sounds")
                nearest = min(before, key=lambda j: abs(asked[j][1].pitch - q.pitch))
                asked[nearest][1].off = q.on
                group[i] = group[nearest]
        for g in {g for g in group if group.count(g) > 1}:
            line = [i for i, x in enumerate(group) if x == g]
            pitches = [asked[j][1].pitch for j in line]
            given = next((asked[j][1].string for j in line if asked[j][1].string is not None), None)
            fitting = [s for s, p in enumerate(self.neck.tuning) if p <= min(pitches) and max(pitches) - p <= 12]
            if given is None and not fitting:
                raise ValueError("no string can hold this slur")
            for j in line:
                asked[j][1].string = fitting[-1] if given is None else given
        choose([q for _, q in asked], self.neck, refuse=False, second=2.0)
        for k, q in asked:
            out[k] = replace(notes[k], string=q.string, finger=q.finger, position=q.position,
                             beats=q.off - q.on if q.cut is None else q.cut - q.on)
        return out

    def pull_time(self, string, semitones, force):
        """The pick or finger takes the string this long before the note sounds."""
        s = self.strings[string]
        length = s.length * 2 ** (-semitones / 12)
        a = min(self.from_bridge, 0.45 * length)
        return self.profile[string].pull_time(force, a * (length - a) / (length * s.tension))

    def _lead(self, n):
        """Time between the start of the gesture of the right hand and the sound."""
        x = n.pitch - self.neck.tuning[n.string]
        if n.attack == "pluck":
            return self.pull_time(n.string, x, self.force[n.string] * n.level)
        s = self.strings[n.string]
        return slap.lead(n.attack, s, s.length * 2 ** (-x / 12), self.force[n.string] * n.level)

    def phrase(self, notes, beat, fretted=True, spread=0.012, lead=0.15):
        """(events, duration in s) for notes that have a string. The first one sounds at `lead` seconds."""
        hand, events, end = LeftHand(len(self.strings), fretted), [], 0.0
        notes = sorted(notes, key=lambda n: (n.start, n.string))
        for i, n in enumerate(notes):
            s = n.string
            chord = [m for m in notes if m.start == n.start]
            t = lead + n.start * beat + spread * chord.index(n)
            stop = t + n.beats * beat
            after = next((m for m in notes[i + 1:] if m.string == s), None)
            x = n.pitch - self.neck.tuning[s]
            if n.harmonic:
                x -= 12 * np.log2(n.harmonic)
                x = 0.0 if abs(x) < 0.3 else x
            exact = x + (self.tune(s, x) / 100 if self.tune else 0.0)
            if n.attack in ("slap", "pop"):
                hand.stop(t - 0.006, s, exact)
                events.append(slap.attack(n.attack, max(0.0, t - self._lead(n)), s, self.force[s] * n.level))
            elif n.attack == "pluck":
                hand.stop(t - 0.006, s, exact)
                force = self.force[s] * n.level
                events.append(Pluck(max(0.0, t - self.pull_time(s, x, force)), s, force, self.angle, self.profile[s]))
                if n.harmonic:
                    place = node(self.strings[s].length * 2 ** (-x / 12), n.harmonic, self.from_bridge + 0.01)
                    hand.harmonic(t - 0.012, s, place, 1.0)
                    hand.lift(t + 0.09, s)
                if n.mute:
                    events.append(Damp(t + 0.015, s, MUTE))
            elif n.attack == "hammer":
                hand.hammer(t, s, exact)
            elif n.attack == "pull":
                hand.pull(t, s, exact)
            elif n.attack == "slide":
                hand.slide(t, s, exact, n.move)
            else:
                hand.bend(t, s, exact - hand.at(s), n.move)
            if n.vibrato and hand.at(s) > 0:
                begin = t + (n.move if n.attack in ("slide", "bend") else 0.0)
                hand.vibrato(begin, stop - 0.02, s, n.vibrato, self.vibrato_rate,
                             upward=self.pushes and n.attack != "bend")
            free = np.inf                    # when the string is taken again: a hand laid later would stop the next note
            if after is not None:
                free = lead + after.start * beat - 0.02
                if after.attack in STRUCK and not after.harmonic:
                    free = min(free, lead + after.start * beat - self._lead(after))
            if stop < free:
                events.append(Damp(stop, s, self.damping))
            end = max(end, stop)
        return events + hand.events(), end
