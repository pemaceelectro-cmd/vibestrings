"""Bass strings above their fingerboard, played live: slap, and the fretless bass.

The same grid as `instruments.fingerboard`, without its second sample per sample: the strings of a bass leave little above
the 48 kHz of the grid. Each string is computed alone, so several can be computed at the same time.
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from ..dsp import board_kernel
from ..dsp.string_kernel import RELEASING
from ..electric import pickups as electric
from ..exciters.pluck import F_REF
from ..instruments.fingerboard import HARD_ROOM, RELAXATIONS, FingerboardStrings, GridString
from ..performance import slap
from ..resonators.modal_body import solid_body

STEP, SPARE = 4, 250.0       # semitones for one grid; cents above, for the wheel and the vibrato
LANDING = 0.008              # s
QUIET = 2e-5                 # m/s at the pickups: nearly 90 dB under a note


def prepare_grid(job):
    """What one string needs around some stops. job: (string, fs, neck, first stop, last stop, fretted)."""
    s, fs, neck, first, last, fretted = job
    body = solid_body(neck, [s.length])
    grid = GridString(s, fs, 100.0 * last + SPARE, room=HARD_ROOM)
    pressed = GridString(s.stopped(s.f0, by="fret" if fretted else "finger"), fs, points=grid.n)
    cents = np.arange(100.0 * first - 200.0, 100.0 * last + SPARE + 1, 25.0)
    lengths = np.array([grid.length_for(s.f0 * 2 ** (c / 1200), body) for c in cents])
    return dict(n=grid.n, tension=grid.tension, stiffness=grid.stiffness, air=grid.air, inner=grid.inner,
                share=np.array([grid.share, pressed.share]), cents=cents, lengths=lengths)


class BoardBank:
    """Grids of every string, ready for any stop."""

    def __init__(self, plucked, fs, work=map, told=lambda text: None):
        self.plucked, self.fs = plucked, float(fs)
        e, count = plucked.electric, len(plucked.strings)
        self.fretted = plucked.by == "fret"
        self.reach = [plucked.reach] * (count - 1) + [plucked.top_reach]
        jobs = [(i, k, (s, self.fs, e.neck, first, min(first + STEP - 1, self.reach[i]) if first else 0, self.fretted))
                for i, s in enumerate(plucked.strings) for k, first in enumerate([0, *range(1, self.reach[i] + 1, STEP)])]
        self.grids = {}
        for (i, k, _), grid in zip(jobs, work(prepare_grid, [job for *_, job in jobs])):
            self.grids[i, k] = grid
            told(f"strings, {len(self.grids)} of {len(jobs)}")
        self.cents = np.zeros((count, max(self.reach) + 1))      # moves that put each stop in tune by ear, as in `StringBank`
        self.bodies = []
        for s in plucked.strings:
            body = solid_body(e.neck, [s.length])
            self.bodies.append((*body.discretize(self.fs), body.ports[:, :2].copy()))
        reader = FingerboardStrings(plucked.strings, fs, e.neck, e.pickups, e.board, plucked.from_bridge)
        self.coils = [reader._coils(i, s) for i, s in enumerate(plucked.strings)]

    def offset(self, i, stop):
        return np.interp(stop, np.arange(self.cents.shape[1]), self.cents[i])

    @staticmethod
    def set_of(stop):
        return 0 if stop < 0.5 else 1 + int((stop - 0.5) // STEP)


class _String:
    """State of one string."""

    def __init__(self, bank, i):
        self.bank, self.i, self.string, self.k = bank, i, bank.plucked.strings[i], 0
        g = bank.grids[i, 0]
        n, modes = g["n"], len(bank.bodies[i][0])
        self.g = g
        self.u, self.old, self.lap_old = (np.zeros((2, n + 1)) for _ in range(3))
        self.lag = np.zeros((2, len(RELAXATIONS), n))
        self.q, self.v, self.f_old = np.zeros(modes), np.zeros(modes), np.zeros((modes, 2))
        self.stage, self.hold, self.gesture = np.zeros(1, np.int64), np.zeros(8), np.zeros(8)
        self.contacts = np.zeros(3, np.int64)
        self.place, self.touch_place = bank.plucked.from_bridge, 0.0
        b = bank.plucked.electric.board
        full = max(self.string.length, np.interp(0.0, g["cents"], g["lengths"]))
        self.board = np.array([full, b.end, b.nut, b.bridge_height(full), b.relief])
        self.frets = np.array(b.frets(full) if bank.fretted else [], float)
        self.awake = False
        self.turn = np.zeros((len(bank.coils[i][2]), 2))

    def use(self, k):
        """The grid for other stops: the shape and the speed of the string are kept."""
        if k == self.k:
            return
        self.k, before, g = k, self.g["n"], self.bank.grids[self.i, k]
        self.g, n = g, g["n"]
        if n == before:
            return
        x, y = np.linspace(0, 1, n + 1), np.linspace(0, 1, before + 1)
        self.u, self.old = (np.array([np.interp(x, y, row) for row in a]) for a in (self.u, self.old))
        self.lap_old = np.zeros((2, n + 1))
        self.lap_old[:, 1:-1] = self.old[:, 2:] - 2 * self.old[:, 1:-1] + self.old[:, :-2]
        middle = lambda m: (np.arange(m) + 0.5) / m
        self.lag = np.array([[np.interp(middle(n), middle(before), row) * before / n for row in a] for a in self.lag])

    def run(self, cents, stopped, end, out):
        p, g, n = self.bank.plucked, self.g, len(cents)
        b, (cv, cq, cf, ports) = p.electric.board, self.bank.bodies[self.i]
        length = np.interp(np.clip(cents, g["cents"][0], g["cents"][-1]), g["cents"], g["lengths"])
        s, (places, shares, laws) = self.string, self.bank.coils[self.i]
        fs = self.bank.fs
        most = 0.6 if self.stage[0] == board_kernel.STRIKING else 0.45
        board_kernel.render(
            n, 1 / fs, g["n"], 1, s.linear_density, g["tension"], g["stiffness"], s.axial_stiffness, g["air"], g["inner"], g["share"],
            np.exp(-2 * np.pi * RELAXATIONS / fs), stopped, length, end, self.board, b.hardness, b.friction, self.frets, b.fret_hardness,
            b.fret_height if self.bank.fretted else 0.0, cv, cq, cf, ports, min(self.place, most * length[0]), self.touch_place,
            places, shares, self.gesture, self.u, self.old, self.lap_old, self.lag, self.q, self.v, self.f_old, self.stage, self.hold,
            self.contacts, out)


class LiveBoardStrings:
    """The calls of `bank.LiveStrings` that a plucked instrument needs, for strings that can hit the board."""

    def __init__(self, bank, threads=None):
        self.bank, self.fs = bank, bank.fs
        self.reach = bank.reach
        count = self.count = len(bank.plucked.strings)
        self.strings = [_String(bank, i) for i in range(count)]
        self.stop_at, self.pace = np.zeros(count), np.zeros(count)
        self.target, self.pitch = bank.cents[:, 0].copy(), bank.cents[:, 0].copy()
        self.sway, self.swayed = np.zeros(count), np.zeros(count)
        self.pushes, self.end_at = [], np.zeros((count, 2))              # m, where each stop is
        threads = threads or min(count, (os.cpu_count() or 2) - 1)       # the strings wait for each other: one core each if possible
        self.pool = ThreadPoolExecutor(threads) if threads > 1 else None
        self.owner = [np.array([k for k, _ in laws], np.int64) for *_, laws in bank.coils]
        self.law = [np.array([law for _, law in laws], float).reshape(-1, 5) for *_, laws in bank.coils]

    def close(self):
        if self.pool:
            self.pool.shutdown(wait=False)

    def length(self, i, semitones):
        return self.bank.plucked.strings[i].length * 2 ** (-semitones / 12)

    def can_touch(self, i, semitones, partial, nearest=0.0):
        return True

    # --- hands
    def stop(self, i, semitones, seconds=LANDING):
        self.strings[i].use(self.bank.set_of(semitones))
        self.stop_at[i], self.target[i] = semitones, 100.0 * semitones + self.bank.offset(i, semitones)
        self.pace[i] = abs(self.target[i] - self.pitch[i]) / max(1.0, seconds * self.fs)

    def jump(self, i, semitones):
        self.stop(i, semitones)
        self.pitch[i], self.pace[i] = self.target[i], 0.0

    def push_end(self, i, seconds, across, along=0.0, lifted=0.0):
        n = max(1, int(seconds * self.fs))
        self.end_at[i, 0] += lifted
        self.pushes.append([i, n, across / n, along / n])                # metres here, not a speed

    def pluck(self, i, force, angle, profile, place=None):
        """The string leaves the finger that had pulled it: it starts from the shape of a slow pull."""
        one, s = self.strings[i], self.bank.plucked.strings[i]
        place = self.bank.plucked.from_bridge if place is None else place
        one.awake, one.place = True, place
        n = one.g["n"]
        length = np.interp(self.pitch[i], one.g["cents"], one.g["lengths"])
        at = n - min(place, 0.45 * length) / (length / n)                # counted from the stop
        x = np.arange(n + 1)
        corner = min(max(at, 1.0), n - 1.0)
        pull = force * corner * (n - corner) / n * (length / n) / one.g["tension"]
        shape = pull * np.minimum(x / corner, (n - x) / (n - corner))
        across = np.array([np.cos(angle), np.sin(angle)])
        for a in (one.u, one.old):
            a *= 0.3
            a += across[:, None] * shape
        lap = one.old[:, 2:] - 2 * one.old[:, 1:-1] + one.old[:, :-2]
        one.lap_old[:, 1:-1] = lap
        slope = np.diff(one.old, axis=1)
        one.lag[:] = slope[:, None, :]                                   # the material has followed
        one.gesture = np.array([across[0], across[1], profile.speed * force / F_REF, profile.stiffness, profile.exponent, profile.damping,
                                force, max(1.0, profile.release_time(force, s.impedance) * self.fs)])
        one.hold[:] = 0.0
        one.hold[1] = (force / profile.stiffness) ** (1 / profile.exponent)      # the finger already pushes with this force
        one.stage[0] = RELEASING

    def slap(self, i, kind, force):
        one = self.strings[i]
        if kind == "pop":
            self.pluck(i, slap.POP * force, 0.0, slap.HOOK, slap.POP_PLACE)
            return
        e = slap.attack("slap", 0.0, i, force)
        one.awake = True
        one.hold[1] = one.hold[2] = one.hold[5] = 0.0
        one.gesture = np.array([np.cos(e.angle), 0.0, e.speed, e.stiffness, e.exponent, e.damping, e.mass, 1.0])
        one.stage[0], one.place = board_kernel.STRIKING, e.place

    def damp(self, i, resistance):
        self.strings[i].hold[5] = resistance

    def touch(self, i, place, resistance):
        self.strings[i].hold[7] = resistance
        if resistance > 0:
            self.strings[i].touch_place = place
        return True

    # --- sound
    def quiet(self, i):
        return not self.strings[i].awake

    @property
    def silent(self):
        return not any(one.awake for one in self.strings)

    @property
    def sounding(self):
        return sum(one.awake for one in self.strings)

    def _one(self, i, n, out):
        a, b, sway, new = self.pitch[i], self.target[i], self.swayed[i], self.sway[i]
        x = np.arange(1, n + 1)
        way = np.minimum(self.pace[i] * x, abs(b - a))
        self.pitch[i], self.swayed[i] = (b if way[-1] >= abs(b - a) else a + np.sign(b - a) * way[-1]), new
        cents = a + np.sign(b - a) * way + sway + (new - sway) * x / n
        end = np.repeat(self.end_at[i][:, None], n, 1)
        for push in self.pushes:
            if push[0] == i and push[1] > 0:
                end += np.array(push[2:])[:, None] * np.minimum(np.arange(1, n + 1), push[1])
                push[1] -= min(push[1], n)
        self.end_at[i] = end[:, -1] if np.max(np.abs(end[:, -1])) > 1e-9 else 0.0
        self.strings[i].run(cents, cents - self.bank.cents[i, 0] > 1.0, end, out)

    def run(self, n):
        emf = np.zeros((len(self.bank.plucked.electric.pickups), n))
        on = [i for i in range(self.count) if self.strings[i].awake]
        outs = [np.zeros((len(self.owner[i]), 2, n)) for i in on]
        if len(on) > 1 and self.pool:
            list(self.pool.map(lambda k: self._one(on[k], n, outs[k]), range(len(on))))
        else:
            for i, out in zip(on, outs):
                self._one(i, n, out)
        self.pushes = [push for push in self.pushes if push[1] > 0]
        for i, out in zip(on, outs):
            one = self.strings[i]
            electric.transduce(out, self.owner[i], self.law[i], one.turn, self.fs, emf)
            if not one.stage[0] and np.max(np.abs(out)) < QUIET:
                one.awake = False
                one.u[:] = one.old[:] = one.lap_old[:] = one.lag[:] = one.q[:] = one.v[:] = one.f_old[:] = 0.0
        return None, emf


__all__ = ["BoardBank", "LiveBoardStrings"]
