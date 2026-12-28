"""The grand piano: keys, dampers, pedals and soundboard in one simulation."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal import resample_poly

from ..calibration.pitch import unison_offsets
from ..exciters.action_noise import ActionNoise
from ..exciters.hammer import Strike
from ..exciters.pluck import Damp
from ..model.piano import LAST_WOUND, make_key
from ..resonators.modal_body import Soundboard, piano_body
from .simulator import AxialWaves, PreparedStrings, Sideways, StringSimulator

FS, FS_OUT = 48000, 48000
FIRST_FAST = 65          # keys from here on are computed at 2 FS, their strings are short
LAST_AXIAL = 45          # F4: higher up, the waves along the strings are too short and too weak
# Share of the change of tension that pushes the bridge across the board, wound strings (on
# the bass bridge) and plain ones: set on the phantom partials of recorded notes.
AXIAL_SHARE = (0.8, 0.15)
# The hammer does not strike quite square, and the bridge rocks a little when it is pushed along the board. The strings of a key do
# this together: it is computed on the first, for all. Only the product counts; set on the slow end of recorded notes.
ASKEW = 0.3                  # rad
ROCKING = ((1, 40, 46, 61, 67, 70), (0.8, 0.8, 1.35, 1.35, 0.2, 0.0))        # key, force across the board / force along it
SUSTAIN, SOSTENUTO, UNA_CORDA = 64, 66, 67


@dataclass(frozen=True)
class Press:
    """One key pressed."""
    start: float
    end: float
    key: int                 # 1 to 88
    speed: float             # hammer speed, m/s


@dataclass(frozen=True)
class PianoSettings:
    a4: float = 440.0
    detune: float = 0.5            # cents, between the strings of a key
    felt: float = 1.0              # stiffness of the hammers, factor
    felt_damping: float = 0.10     # s/m
    axial_share: tuple = AXIAL_SHARE       # wound strings, plain strings
    noise: float = 1.0             # level of the noise of the keys
    board: Soundboard = Soundboard()
    rocking: float = 1.0           # level of the slow end of the notes, factor


def hammer_speed(velocity):
    """0.3 m/s at velocity 0, 1.2 at 64, 5 at 127, the highest speed seen by Askenfelt and Jansson."""
    return 0.3 * (5.0 / 0.3) ** (velocity / 127)


class Piano:
    def __init__(self, keys, silent=(), fs=FS, settings=PianoSettings()):
        """keys: complete keys. silent: keys never struck, with one string each to ring along."""
        self.fs, self.keys, self.strings, self.groups = fs, {}, [], {}
        self.settings = settings
        numbers, position = [], []
        for n in sorted(set(keys) | set(silent)):
            key = make_key(n, settings.a4, settings.detune, settings.felt_damping, settings.felt)
            strings = key.strings if n in set(keys) else key.strings[:1]
            self.keys[n] = key
            self.groups[n] = tuple(range(len(self.strings), len(self.strings) + len(strings)))
            self.strings += strings
            numbers += [n] * len(strings)
            position += [key.strike] * len(strings)
        body = piano_body(settings.board, numbers)
        first_fast = sum(n < FIRST_FAST for n in numbers)
        offsets = unison_offsets(self.strings, self.groups.values(), body, fs, first_fast=first_fast)
        rung = {i for n in keys if n <= LAST_AXIAL for i in self.groups[n]}
        axial = None
        if rung and any(settings.axial_share):
            rung = tuple(sorted(rung))
            axial = AxialWaves(rung, tuple(settings.axial_share[numbers[i] > LAST_WOUND] for i in rung))
        rocking = {n: settings.rocking * np.interp(n, *ROCKING) * len(self.groups[n]) for n in sorted(set(keys))}
        rocking = {self.groups[n][0]: share for n, share in rocking.items() if share}
        sideways = Sideways(tuple(rocking), ASKEW, tuple(rocking.values())) if rocking else None
        self.noise = ActionNoise(fs)
        self.prepared = PreparedStrings(self.strings, fs, body, position, tuning_cents=offsets,
                                        fast=len(numbers) - first_fast, planar=True, axial=axial, sideways=sideways)

    def damper(self, time, key, down):
        """Events that lay the damper of a key on its strings, or lift it."""
        if not self.keys[key].damped:
            return []
        # Decay time to -60 dB under the damper: assumed, 0.5 s in the bass, 0.12 s at the top.
        absorb = 1 - 10 ** (-3 / (self.strings[self.groups[key][0]].f0 * np.interp(key, (1, 69), (0.5, 0.12))))
        return [Damp(time, s, 0.0, absorb if down else 0.0) for s in self.groups[key]]

    def events(self, presses, pedals=()):
        """pedals: (time, controller, value). A pedal is down from 64."""
        moves = [(p.start, 2, p) for p in presses] + [(p.end, 1, p) for p in presses]
        moves += [(t, 0, (c, v >= 64)) for t, c, v in pedals]
        out = [e for k in self.keys for e in self.damper(0.0, k, True)]
        held, kept, down = {}, set(), {SUSTAIN: False, SOSTENUTO: False, UNA_CORDA: False}
        for time, kind, what in sorted(moves, key=lambda m: m[:2]):
            if kind == 0:
                pedal, on = what
                if down[pedal] == on:
                    continue
                down[pedal] = on
                if pedal == SOSTENUTO:
                    before, kept = kept, set(k for k, p in held.items() if p) if on else set()
                    if not on and not down[SUSTAIN]:
                        for k in before - {k for k, p in held.items() if p}:
                            out += self.damper(time, k, True)
                elif pedal == SUSTAIN:
                    for k in self.keys:
                        if not held.get(k) and k not in kept:
                            out += self.damper(time, k, not on)
            elif kind == 1:
                if held.get(what.key) is what:                # not pressed again since
                    held[what.key] = None
                    if not down[SUSTAIN] and what.key not in kept:
                        out += self.damper(time, what.key, True)
            else:
                held[what.key] = what
                group = self.groups[what.key]
                if down[UNA_CORDA] and len(group) == 3:       # the hammer misses one string
                    out += self.damper(time, what.key, False)
                    group = group[:2]
                out.append(Strike(time, group, what.speed, self.keys[what.key].hammer))
        return out

    def render(self, presses, pedals=(), seconds=None, stereo=False, noise=None):
        """Sound at 1 m scale, [sample] or, in stereo, [sample, left and right microphone].
        noise: level of the noise of the keys, instead of the one of the settings."""
        noise = self.settings.noise if noise is None else noise
        end = seconds or max(p.end for p in presses) + 1.5
        simulator = StringSimulator(self.prepared)
        sound, _ = simulator.render(int(end * self.fs), self.events(presses, pedals))
        if simulator.counters[0] or not np.all(np.isfinite(sound)):
            raise RuntimeError("the hammer contact did not converge")
        out = np.stack([sound + simulator.side, sound - simulator.side], 1)
        if noise:
            out += self.noise.render(len(out), [(p.start, p.end, p.key, p.speed) for p in presses], noise)
        return out if stereo else out.mean(1)


def finish(sound, fade=0.5):
    """Sound at FS_OUT, faded at the end."""
    out = resample_poly(sound, FS_OUT, FS) if FS != FS_OUT else sound.copy()
    n = min(len(out), int(fade * FS_OUT))
    out[-n:] = (out[-n:].T * 0.5 * (1 + np.cos(np.linspace(0, np.pi, n)))).T
    return out
