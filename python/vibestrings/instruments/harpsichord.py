"""The harpsichord: two 8-foot choirs, one 4-foot, their jacks and dampers on one soundboard."""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from ..calibration.pitch import unison_offsets
from ..exciters.action_noise import Action, ActionNoise
from ..exciters.pluck import F_REF, Damp, Pluck, PluckProfile
from ..model.harpsichord import CHOIRS, FOUR, KEYS, LOWER, LOWEST, UPPER, feet, make_jack
from ..resonators.harpsichord_board import HarpsichordBoard, harpsichord_body
from .simulator import PreparedStrings, StringSimulator

FS = 48000
FAST_FROM = 1000.0           # Hz: strings from here on are computed at 2 FS
# Ways to play. "buff": the lower 8-foot against its leather pads.
REGISTRATIONS = {"lower 8'": (LOWER,), "upper 8'": (UPPER,), "8' + 8'": (LOWER, UPPER), "8' + 4'": (LOWER, FOUR),
                 "full": (LOWER, UPPER, FOUR), "4'": (FOUR,), "buff": (LOWER,)}
BUFF_LOSS = 0.02             # loss factor added by the leather, assumed
STAGGER = 1.2e-3             # m, height between the plectra of two choirs: they do not pluck together
# A quill is a small beam: it bends in proportion to the force, about 1 mm at 1.6 N (Pate et al.). Damping, slip: assumed.
QUILL = PluckProfile("quill", 1.6e3, 1.0, 0.05, 0.03e-3, 0.30, 0.10)
# Jacks and keys. Levels and decays: the release of the keys of a recorded harpsichord, and what its notes hold
# under their fundamental for the key bottom, extended above 700 Hz with the spectrum of the release. Put at the level of the
# notes of this model.
ACTION = Action(
    edges=(20, 60, 150, 330, 670, 1330, 2660, 5310, 10000), per_band=(3, 6, 10, 14, 20, 26, 30, 30),
    bottom=(-10, -12, -12, -14, -25, -26, -28, -29), release=(-32, -37, -36, -40, -47, -47, -50, -51), bottom_speed=0.12,
    loss=((35, 100, 230, 480, 950, 1900, 3800, 7300), (0.074, 0.026, 0.016, 0.0069, 0.0023, 0.00106, 0.00044, 0.00025)))


@dataclass(frozen=True)
class HarpsichordPress:
    """One key pressed. The string of the first choir sounds at `start`."""
    start: float
    end: float
    key: int                 # 1 (F1) to 61 (F6)
    speed: float = 0.12      # of the jack, m/s


@dataclass(frozen=True)
class HarpsichordSettings:
    registration: str = "8' + 8'"
    a4: float = 440.0
    temperament: str = "equal"
    unison: float = 0.6            # cents, between the two 8-foot strings of a key
    voicing: float = 1.0           # force of the plectra, factor
    noise: float = 1.0             # level of the noise of the jacks and keys
    board: HarpsichordBoard = HarpsichordBoard()


def jack_speed(velocity):
    """0.05 to 0.3 m/s, the speeds seen in playing (Pate et al.). The loudness hardly changes."""
    return 0.05 * 6.0 ** (velocity / 127)


class Harpsichord:
    def __init__(self, keys, settings=HarpsichordSettings(), fs=FS):
        """keys: those that will be played. The others are damped, and left out."""
        self.fs, self.settings = fs, settings
        choirs = REGISTRATIONS[settings.registration]
        found = []
        for key in sorted(set(keys)):
            for choir in choirs:
                cents = settings.unison * {LOWER: -0.5, UPPER: 0.5, FOUR: 0.0}[choir] if len(choirs) > 1 else 0.0
                found.append(make_jack(key, choir, settings.a4, settings.temperament, cents, settings.voicing,
                                       BUFF_LOSS if settings.registration == "buff" else 0.0))
        self.jacks = sorted(found, key=lambda j: j.string.f0 >= FAST_FROM)      # the fast ones last
        self.of_key = {k: [i for i, j in enumerate(self.jacks) if j.key == k] for k in set(keys)}
        self.strings = [j.string for j in self.jacks]
        fast = sum(s.f0 >= FAST_FROM for s in self.strings)
        first_fast = len(self.jacks) - fast
        body = harpsichord_body(settings.board, [(j.key, feet(j.choir)) for j in self.jacks])
        # The two 8-foot of a key pull the bridge together, the 4-foot has its own bridge.
        groups = [[i for i in mine if (self.jacks[i].choir == FOUR) == four] for mine in self.of_key.values() for four in (False, True)]
        offsets = unison_offsets(self.strings, [g for g in groups if g], body, fs, first_fast=first_fast)
        self.noise = ActionNoise(fs, seed=61, action=ACTION)
        self.prepared = PreparedStrings(self.strings, fs, body, [j.pluck for j in self.jacks], tuning_cents=offsets,
                                        fast=fast, planar=True, matrix=True)

    def _pluck(self, i, start, speed, order):
        """The event whose string leaves the plectrum at `start`, later for each choir in turn."""
        jack = self.jacks[i]
        s, x = jack.string, jack.pluck
        lift = QUILL.pull_time(jack.force, x * (1 - x) * s.length / s.tension) * QUILL.speed * jack.force / F_REF      # m
        out = start + order * STAGGER / speed
        begin = max(0.0, out - lift / speed)
        return Pluck(begin, i, jack.force, 0.0, replace(QUILL, speed=speed * F_REF / jack.force))

    def events(self, presses):
        out = [Damp(0.0, i, 0.0, self._absorption(i)) for i in range(len(self.jacks))]
        latest = {}
        for p in sorted(presses, key=lambda p: p.start):
            for order, i in enumerate(self.of_key[p.key]):
                pluck = self._pluck(i, p.start, p.speed, order)
                if i in latest:              # the damper has to land before the jack rises again
                    out.append(Damp(max(latest[i][0], min(latest[i][1], pluck.time - 0.02)), i, 0.0, self._absorption(i)))
                out.append(pluck)
                latest[i] = pluck.time + 1e-3, max(p.end, p.start + 0.03)
        return out + [Damp(end, i, 0.0, self._absorption(i)) for i, (_, end) in latest.items()]

    def _absorption(self, i):
        """Felt of the jack on the string: 60 dB in 0.5 s at F1, 0.15 s at F6. Assumed."""
        jack = self.jacks[i]
        return 1 - 10 ** (-3 / (jack.string.f0 * np.interp(jack.key, (1, 61), (0.5, 0.15))))

    def render(self, presses, seconds=None, stereo=False, noise=None):
        """Sound at about 1 m, Pa: [sample] or, in stereo, [sample, left and right microphone]."""
        noise = self.settings.noise if noise is None else noise
        end = seconds or max(p.end for p in presses) + 1.5
        simulator = StringSimulator(self.prepared)
        sound, _ = simulator.render(int(end * self.fs), self.events(presses))
        if simulator.counters[0] or not np.all(np.isfinite(sound)):
            raise RuntimeError("the contact of a plectrum did not converge")
        out = np.stack([sound + simulator.side, sound - simulator.side], 1)
        if noise:
            out += self.noise.render(len(out), [(p.start, p.end, p.key, p.speed) for p in presses], noise)
        return out if stereo else out.mean(1)


__all__ = ["CHOIRS", "FS", "KEYS", "LOWEST", "REGISTRATIONS", "Harpsichord", "HarpsichordPress", "HarpsichordSettings",
           "jack_speed"]
