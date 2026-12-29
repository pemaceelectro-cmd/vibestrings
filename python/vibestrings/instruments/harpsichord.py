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
# The key is let go: the jacks fall together. Each quill, above its string since the pluck, comes back on it, turns away on its
# tongue and slips under it; then the cloth of the damper lands. All assumed.
FALL = 0.15                  # m/s
OVER = 0.8e-3                # m, from the string to the quill of the choir that plucks last, key down
DROP = 1.2e-3                # m, from the passage of the quill to the damper
BRUSH = 0.06                 # force of the tongue when it gives way, share of the force of the pluck
LIFT = 0.02                  # s, from the moment the cloth leaves to that of the quill touching the string: it leaves with a 4 ms time constant
# Stops a note faster than on two recorded harpsichords (docs/ALGORITHMS.md): a cloth set on them was refused by listening (docs/DECISIONS.md).
# Live, all the strings are there, those at rest too. With their whole load the board would fall silent up to 10 dB sooner at the end of a note than
# in a rendered piece, which has only the strings of its keys. Set on such a piece (docs/ALGORITHMS.md). Also in cpp/engine/Keyboards.cpp.
REST_LOAD = 0.3              # share of their load
CLOTH = 1.0                  # resistance of the cloth at its place on the string, in 2 Z0
# Jacks and keys. Levels and decays: the release of the keys of a recorded harpsichord, and what its notes hold
# under their fundamental for the key bottom, extended above 700 Hz with the spectrum of the release. Put at the level of the
# notes of this model.
ACTION = Action(
    edges=(20, 60, 150, 330, 670, 1330, 2660, 5310, 10000), per_band=(3, 6, 10, 14, 20, 26, 30, 30),
    bottom=(-10, -12, -12, -14, -25, -26, -28, -29), bottom_speed=0.12,
    # The jacks land with the cloth, and that is all that is heard above 500 Hz; the key that comes to rest is a dull sound under it.
    release=(-33, -32, -36, -40, -46, -46, -49, -50), settle=(-35, -37, -42, -50, -60, -62, -65, -66),
    back=(("return", 0.015, 1.0), ("settle", 0.075, 1.0)),
    loss=((35, 100, 230, 480, 950, 1900, 3800, 7300), (0.074, 0.026, 0.016, 0.0069, 0.0023, 0.00106, 0.00044, 0.00025)),
    late=0.0)                 # with the first choir: never after the next ones (docs/PATENTS.md, VS-P08)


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

    def brush(self, i):
        """The quill of string i passes back over it."""
        force = BRUSH * self.jacks[i].force
        return Pluck(0.0, i, force, np.pi, replace(QUILL, speed=FALL * F_REF / force))

    def damper(self, i):
        """The cloth stops the high partials first, those that move where it touches; `absorption` stands for its width."""
        return Damp(0.0, i, CLOTH * 2 * self.strings[i].impedance, self._absorption(i))

    def falls(self, key):
        """[(string, seconds from the release of the key to the passage of its quill, then to its damper)], the last choir first."""
        mine = self.of_key[key]
        times = [(OVER + (len(mine) - 1 - order) * STAGGER) / FALL for order in range(len(mine))]
        return [(i, t, t + DROP / FALL) for i, t in zip(mine, times)][::-1]

    def events(self, presses):
        out = [self.damper(i) for i in range(len(self.jacks))]
        latest = {}
        for p in sorted(presses, key=lambda p: p.start):
            for order, i in enumerate(self.of_key[p.key]):
                pluck = self._pluck(i, p.start, p.speed, order)
                if i in latest:              # the damper has to land before the jack rises again
                    out += self._fall(i, *latest[i], pluck.time - LIFT - 0.02)
                # The cloth sits above the quill on the jack, so it leaves first. Left to `Pluck`, it would still take a part of the note.
                out += [Damp(max(0.0, pluck.time - LIFT), i, 0.0), pluck]
                latest[i] = p.key, pluck.time + 1e-3, max(p.end, p.start + 0.03)
        for i, last in latest.items():
            out += self._fall(i, *last, np.inf)
        return out

    def _fall(self, i, key, plucked, end, before):
        """Events of string i when its key is let go at `end`. The damper lands before `before`, and after the pluck."""
        quill, damper = next((a, b) for j, a, b in self.falls(key) if j == i)
        land = max(plucked, min(end + damper, before))
        quill = land + quill - damper
        return [replace(self.brush(i), time=quill)] * bool(quill > plucked + 0.02) + [replace(self.damper(i), time=land)]

    def _absorption(self, i):
        """What the cloth takes from all partials: 60 dB in 0.8 s at F1, 0.25 s at F6. Assumed."""
        jack = self.jacks[i]
        return 1 - 10 ** (-3 / (jack.string.f0 * np.interp(jack.key, (1, 61), (0.8, 0.25))))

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
