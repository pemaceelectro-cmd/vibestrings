"""Strings that can hit the fingerboard or the frets: the "mwah" of a fretless bass, and slap bass.

Each string is computed alone, on the neck and body of the instrument, by `dsp/board_kernel.py`. It takes the
same events as `StringSimulator`, except bows, hammers and sustainers, and gives the voltages of the pickups.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import brentq, least_squares, nnls

from ..dsp import board_kernel, string_kernel
from ..electric import pickups as electric
from ..exciters.finger import EndMotion, PitchCurve, Touch
from ..exciters.pluck import F_REF, Damp, Pluck
from ..exciters.slap import Slap
from ..model.fingerboard import Fingerboard
from ..resonators.modal_body import solid_body
from .simulator import reflection


OVERSAMPLING = 2
RELAXATIONS = np.array([15.0, 60.0, 250.0, 1000.0, 4000.0, 16000.0])      # Hz
ROOM = 1.10                  # tension above the one at rest that keeps the grid stable
HARD_ROOM = 1.35             # the same for a string slapped or pulled hard
HARD = 8.0                   # N
MORE_STIFF = 1.12            # most that the stiffness is raised to correct the grid
MOST_PARTIALS = 40
APERTURE = np.linspace(-1, 1, 13)[1:-1]


class GridString:
    """Coefficients of one string, at its rate. top: cents above f0 that it has to reach."""

    def __init__(self, string, fs, top=0.0, points=None, room=ROOM):
        s = self.string = string
        self.fs, self.room = fs, room
        self.dt = 1.0 / fs
        shortest = s.stopped(s.f0 * 2 ** (max(top, 0.0) / 1200) * 1.01).length
        self.n = points or int(shortest / self.smallest_step())
        if self.n < 12:
            raise ValueError(f"{s.id}: note too high for this rate")
        self.tension, self.stiffness = s.tension, s.bending_stiffness
        self._match()
        self.air, self.inner, self.share = self._losses()

    def smallest_step(self):
        s, k = self.string, self.dt
        c2, bend = self.room * s.tension / s.linear_density, MORE_STIFF * s.bending_stiffness / s.linear_density
        a = c2 * k * k + 4e-3 * k
        return 1.01 * np.sqrt(0.5 * (a + np.sqrt(a * a + 16 * bend * k * k)))

    def partials(self, n, length, tension=None, stiffness=None):
        """Frequencies of partials n of the grid on a rigid support, Hz."""
        tension = self.tension if tension is None else tension
        stiffness = self.stiffness if stiffness is None else stiffness
        rho, h = self.string.linear_density, length / self.n
        x = np.sin(0.5 * np.pi * np.asarray(n) / self.n) ** 2
        y = 0.25 * self.dt**2 / rho * (4 * tension * x / h**2 + 16 * stiffness * x * x / h**4)
        return np.arcsin(np.sqrt(y)) / (np.pi * self.dt)

    def _match(self):
        """The grid lowers high partials a little: make up for it in the tension and the stiffness."""
        s = self.string
        count = int(np.clip(s.partial_number(6000.0), 4, min(MOST_PARTIALS, self.n // 3)))
        n = np.arange(1, count + 1)
        goal = s.partial_frequency(n)

        def cents(x):
            f = self.partials(n, s.length, x[0] * s.tension, x[1] * s.bending_stiffness)
            return 1200 * np.log2(f / goal) * np.where(n == 1, 20.0, 1.0)

        x = least_squares(cents, (1.0, 1.0), bounds=((0.9, 0.5), (1.05, MORE_STIFF))).x
        self.tension, self.stiffness = x[0] * s.tension, x[1] * s.bending_stiffness
        self.error = cents(x) / np.where(n == 1, 20.0, 1.0)

    def _losses(self):
        """Air loss (1/s), inner loss (m^2/s) and share of each relaxation, for the open and for the stopped string."""
        s = self.string
        f = s.f0 * np.geomspace(0.9, max(4.0, 9000.0 / s.f0), 60)
        w = 2 * np.pi * f
        waves = (np.pi * s.partial_number(f) / s.length) ** 2          # squared wave number
        r = 2 * np.pi * RELAXATIONS
        pull = s.tension / s.linear_density * waves / 2
        table = np.c_[np.ones_like(f), waves, pull[:, None] * r / (w[:, None] ** 2 + r**2)]
        goal = np.pi * f * s.loss_factor(f)
        x = nnls(table / goal[:, None], np.ones_like(f), maxiter=1000)[0]
        self.loss_error = np.max(np.abs(table @ x / goal - 1))
        return x[0], x[1], x[2:]

    def length_for(self, f0, body=None):
        """Sounding length for a pitch, taking into account how the bridge moves."""
        want = f0
        if body is not None:
            y = body.admittance(np.array([f0]), self.fs, 0, 0) * self.string.impedance
            want = f0 * 2 * np.pi / (2 * np.pi + np.angle(reflection(y, f0))[0])
        return brentq(lambda x: self.partials(1, x) - want, 0.02, 2 * self.string.length)


class FingerboardStrings:
    """strings: as prepared, stopped or not. full: open length of each. highest: as in `PreparedStrings`.
    fretted: the strings are stopped by frets, and hit them; else by a finger on the wood."""

    def __init__(self, strings, fs, neck, pickups, board: Fingerboard, pluck_place, highest=0.0, full=None, fretted=False):
        self.strings, self.fs, self.pickups, self.board = list(strings), float(fs), tuple(pickups), board
        self.pluck_place, self.neck, self.fretted = pluck_place, neck, fretted
        self.highest = np.broadcast_to(np.asarray(highest, float), (len(self.strings),))
        self.full = [s.length for s in self.strings] if full is None else list(full)
        self.contacts = np.zeros((len(self.strings), 3), np.int64)
        self.emf = np.zeros((len(self.pickups), 0))

    def render(self, frames, events=()):
        """Voltages [pickup, sample]. Strings that no event touches are silent."""
        self.emf = np.zeros((len(self.pickups), frames))
        for e in events:
            if not isinstance(e, (Pluck, Slap, Damp, PitchCurve, EndMotion, Touch)):
                raise ValueError(f"{type(e).__name__}: not on a string over a fingerboard")
        for i in sorted({e.string for e in events if isinstance(e, (Pluck, Slap, EndMotion))}):
            self._string(i, frames, [e for e in events if e.string == i])
        return self.emf

    def _string(self, i, frames, events):
        s, per = self.strings[i], OVERSAMPLING
        curve = next((e for e in events if isinstance(e, PitchCurve)), None)
        points = np.asarray(curve.points if curve else ((0.0, 0.0),), float).T
        if points[1].max() > self.highest[i] + 1e-6 and points[1].max() > 0:
            raise ValueError(f"{s.id}: the pitch curve goes above `highest`")
        body = solid_body(self.neck, [s.length])
        fs = self.fs * per
        hard = any(isinstance(e, Slap) or isinstance(e, Pluck) and e.force > HARD for e in events)
        grid = GridString(s, fs, points[1].max(), room=HARD_ROOM if hard else ROOM)
        t = np.arange(frames) / self.fs
        cents = np.interp(t, *points)
        steps = np.linspace(cents.min(), cents.max(), 1 if np.ptp(cents) == 0 else 2 + int(np.ptp(cents) / 25))
        lengths = np.array([grid.length_for(s.f0 * 2 ** (c / 1200), body) for c in steps])
        length = np.exp(np.interp(cents, steps, np.log(lengths)))
        already = s.length < self.full[i] - 1e-6                   # its losses are those of a stopped string
        stopped = np.ones(frames, np.bool_) if already else cents > 1.0
        if already:
            share = np.array([grid.share, grid.share])
        else:
            pressed = GridString(s.stopped(s.f0, by="fret" if self.fretted else "finger"), fs, points=grid.n)
            share = np.array([grid.share, pressed.share])
        end = np.zeros((2, frames))
        for e in events:
            if isinstance(e, EndMotion):
                x, *moves = np.asarray(e.points, float).T
                end += [np.interp(t, x, m, 0.0, 0.0) for m in moves]
        b = self.board
        full = self.full[i]
        # The open string is set to its pitch by moving the bridge: the neck stays as it is.
        if not already:
            full = max(full, length.max())
        board = np.array([full, b.end, b.nut, b.bridge_height(full), b.relief])
        frets = np.array(b.frets(full) if self.fretted else [], float)
        places, shares, laws = self._coils(i, s)
        n = grid.n
        u, old, lap_old = np.zeros((2, n + 1)), np.zeros((2, n + 1)), np.zeros((2, n + 1))
        lag = np.zeros((2, len(RELAXATIONS), n))
        cv, cq, cf = body.discretize(fs)
        q, v, f_old = np.zeros(len(cv)), np.zeros(len(cv)), np.zeros((len(cv), 2))
        stage, hold = np.zeros(1, np.int64), np.zeros(8)
        gesture, touch_place, pluck_place = np.zeros(8), 0.0, self.pluck_place
        out = np.zeros((len(laws), 2, frames))
        queue = sorted((e for e in events if isinstance(e, (Pluck, Slap, Damp, Touch))), key=lambda e: e.time)
        times = [min(frames, max(0, int(round(e.time * self.fs)))) for e in queue]
        at = 0
        for k in range(len(queue) + 1):
            stop = times[k] if k < len(queue) else frames
            if stop > at:
                board_kernel.render(
                    (stop - at) * per, grid.dt, n, per, s.linear_density, grid.tension, grid.stiffness, s.axial_stiffness,
                    grid.air, grid.inner, share, np.exp(-2 * np.pi * RELAXATIONS / fs), stopped[at:stop], length[at:stop],
                    end[:, at:stop], board, b.hardness, b.friction, frets, b.fret_hardness, b.fret_height if self.fretted else 0.0,
                    cv, cq, cf, body.ports[:, :2],
                    min(pluck_place, (0.6 if stage[0] == board_kernel.STRIKING else 0.45) * length[at]), touch_place, places, shares, gesture,
                    u, old, lap_old, lag, q, v, f_old, stage, hold, self.contacts[i], out[:, :, at:stop])
                at = stop
            if k == len(queue):
                break
            e = queue[k]
            if isinstance(e, Pluck):
                c = e.profile
                hold[1] = hold[2] = hold[5] = 0.0
                gesture = np.array([np.cos(e.angle), np.sin(e.angle), c.speed * e.force / F_REF, c.stiffness, c.exponent,
                                    c.damping, e.force, max(1.0, c.release_time(e.force, s.impedance) * fs)])
                stage[0] = string_kernel.PULLING
                pluck_place = self.pluck_place if e.place is None else e.place
            elif isinstance(e, Slap):
                hold[1] = hold[2] = hold[5] = 0.0
                gesture = np.array([np.cos(e.angle), 0.0, e.speed, e.stiffness, e.exponent, e.damping, e.mass, 1.0])
                stage[0], pluck_place = board_kernel.STRIKING, e.place
            elif isinstance(e, Damp):
                hold[5] = e.resistance
            else:
                hold[7] = e.resistance
                if e.resistance > 0:
                    touch_place = e.place
        if not np.isfinite(u).all():
            raise FloatingPointError(f"{s.id}: the string over the board is not stable")
        owner = np.array([k for k, _ in laws], np.int64)
        electric.transduce(out, owner, np.array([law for _, law in laws], float).reshape(-1, 5), np.zeros((len(laws), 2)), self.fs, self.emf)

    def _coils(self, i, s):
        """Places read, their (coil, share), and per coil its pickup and flux law."""
        weight = 0.5 * (1 + np.cos(np.pi * APERTURE))
        weight /= weight.sum()
        places, shares, laws = [], [], []
        for k, p in enumerate(self.pickups):
            for place in p.places(i):
                places += list(np.maximum(place + APERTURE * p.aperture, 0.0))
                shares += [(len(laws), w) for w in weight]
                strength = p.polarity * p.field.strength * s.diameter / electric.REFERENCE_DIAMETER
                laws.append((k, (strength, p.field.length, p.field.radius**2, p.distance, p.side)))
        return np.array(places, float), np.array(shares, float).reshape(-1, 2), laws
