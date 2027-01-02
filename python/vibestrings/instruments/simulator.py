"""Preparation and block rendering of coupled strings on one body."""
from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
from scipy.optimize import brentq

from ..dsp import dispersion, fractional_delay, loss, string_kernel
from ..electric import pickups as electric
from ..exciters.bow import Bow, BowStroke
from ..exciters.finger import EndMotion, PitchCurve, Touch
from ..exciters.hammer import Strike
from ..exciters.pluck import F_REF, Damp, Pluck
from ..exciters.sustainer import Sustain, Sustainer
from ..resonators.modal_body import AIR_DENSITY, rigid_body


REST_DROP = 80.0      # dB, fall of a damped string before it is no longer computed


@dataclass(frozen=True)
class AxialWaves:
    """Waves along the strings, driven by the stretch of their transverse motion."""
    strings: tuple            # indices
    share: tuple              # per string, force on the bridge across the plate / change of tension
    decay: float = 0.1        # s, time constant
    corner: float = 1000.0    # Hz: lower down, the bridge rocks but hardly moves the board


@dataclass(frozen=True)
class Sideways:
    """Vibration of struck strings along the plate, on a body that only moves across it (`planar`)."""
    strings: tuple            # indices
    angle: float              # rad, between the blow of the hammer and the normal to the plate
    share: tuple              # per string, force across the plate / force along it at the bridge


class PreparedStrings:
    """Rate-specific coefficients. Not modified while rendering.

    pluck_position: contact point of the finger, pick or bow, as a share of the string
    length from the bridge. tuning_axis: vibration axis in tune once the string is
    coupled to the body, 0 normal to the plate, 1 along the bow. matrix: solve the
    bridge with matrix products, faster above a dozen strings; the result is the same.
    fast: number of strings, the last ones, computed at 2 fs on a body at fs. For high
    strings, whose loops are too short at fs. planar: leave out the vibration along the
    plate, for a body that does not feel it. axial: `AxialWaves`, or None. sideways: `Sideways`, or None.
    bow_range: (nearest, farthest) places of the middle of the bow, m from the bridge, for
    strokes that say where they are; one pair, or one per string. touch_range: farthest place of a
    `Touch`, as a share of the string from the bridge, one value or one per string; it takes room from the highest notes.
    highest: cents above f0 that a `PitchCurve` has to reach, one value or one per string. The
    stiffness filter then leaves more room in the loop, and its partials are less exact.
    partials: how many the stiffness filter puts in place, one value or one per string; fewer take less room.
    sustainer: a `Sustainer` that `Sustain` events bring over a string, or None.
    pickups: `MagneticPickup`s; their voltages are in `StringSimulator.emf` after a render. Counts and delays of a string are at its rate.
    """

    BEND_STEP = 5.0      # cents, grid of the pitch curve table

    def __init__(self, strings, fs, body=None, pluck_position=0.2,
                 loss_half_order=None, tuning_cents=None,
                 tension_variation=True, tuning_axis=0, bow=None, matrix=None, fast=0,
                 planar=False, pickups=(), axial=None, sideways=None,
                 sustainer: Sustainer | None = None, bow_range=None, touch_range=0.0, highest=0.0, partials=60):
        self.strings = list(strings)
        self.fs = float(fs)
        self.tuning_axis = tuning_axis
        self.bow = bow if bow is not None else Bow()
        self.body = body if body is not None else rigid_body(len(self.strings))
        ns = len(self.strings)
        if planar and np.any(self.body.ports[:, 1::2]):
            raise ValueError("this body moves along the plate too")
        self.axes = 1 if planar else 2
        self.first_fast = ns - fast
        self.pickups, self.sustainer = tuple(pickups), sustainer
        if (self.pickups or sustainer) and fast:
            raise ValueError("no pickup or sustainer on strings at twice the rate")
        self.touch_range = np.broadcast_to(np.asarray(touch_range, float), (ns,))
        if not np.all((0.0 <= self.touch_range) & (self.touch_range <= 1.0)):
            raise ValueError("touch_range is a share of the string, 0 to 1")
        self.partials = np.broadcast_to(partials, (ns,))
        self.highest = np.broadcast_to(np.asarray(highest, float), (ns,))
        self.bow_range = None if bow_range is None else np.broadcast_to(np.asarray(bow_range, float), (ns, 2))
        if bow_range is not None and not np.all((0 < self.bow_range[:, 0]) & (self.bow_range[:, 0] <= self.bow_range[:, 1])):
            raise ValueError("bow_range is (nearest, farthest), in metres from the bridge")
        self.rate = np.where(np.arange(ns) < self.first_fast, self.fs, 2 * self.fs)
        self.z0 = np.array([s.impedance for s in self.strings])
        self.dist = np.zeros(ns, np.int64)
        self.far_delay = np.zeros(ns)     # samples, fractional, at rest
        self.nut_gap = np.zeros(ns, np.int64)
        self.bridge_gap = np.zeros(ns, np.int64)
        self.period = np.zeros(ns, np.int64)
        self.pitch = np.zeros(ns)         # Hz, coupled to the body
        self.stretch = np.zeros(ns)       # samples per (m/s)^2
        self.tension_variation = tension_variation
        self.ap_m = np.zeros(ns, np.int64)
        sections = []
        self.loss_n = np.zeros(ns, np.int64)
        loss_taps = []
        self.frac = np.zeros((ns, fractional_delay.TAPS))  # taps at rest
        self.dispersion_cents = []        # fit error of each partial, per string
        self.loss_fit_error = np.zeros(ns)
        position = np.broadcast_to(pluck_position, (ns,))
        cents = np.zeros(ns) if tuning_cents is None else np.asarray(tuning_cents)
        for i, s in enumerate(self.strings):
            half = loss_half_order or self._loss_half_order(s.f0, self.rate[i])
            allpass, taps = self._prepare_string(i, s, position[i], half, cents[i])
            sections.append(allpass)
            loss_taps.append(taps)
            self.loss_n[i] = len(taps)
        self.loss = np.zeros((ns, int(self.loss_n.max())))
        for i, taps in enumerate(loss_taps):
            self.loss[i, :len(taps)] = taps
        self.ap_coef = np.zeros((ns, max(1, int(self.ap_m.max())), 2))
        for i, c in enumerate(sections):
            self.ap_coef[i, :len(c)] = c
        self.friction, self.friction_step = self.bow.friction_table()
        self.hair = self.bow.hair_profile()
        self.heat = np.array(self.bow.heat(1.0))
        self.hair_r, self.hair_k = self.bow.hair()
        self.share = np.array([self.hair_share(i, self.bow.width) for i in range(ns)])
        self.torsion = np.array([self._prepare_torsion(i, s)
                                 for i, s in enumerate(self.strings)])
        self._bend = [None] * ns
        self._prepare_pickups()
        self._prepare_sustainer()
        self.cv, self.cq, self.cf = self.body.discretize(self.fs)
        g = (self.body.ports * self.cf[:, None]).T @ self.body.ports
        z = np.repeat(self.z0, 2)
        self.solve = np.linalg.inv(np.eye(2 * ns) + g * z)
        self.drive = 2.0 * self.solve @ (g * z)
        # Many strings: the same solution with matrix products, on the places that can move.
        if matrix is None:
            matrix = ns > 12 or axial is not None or sideways is not None
        ports = self.body.ports
        self.moving = np.flatnonzero(np.any(ports != 0.0, axis=0)) if matrix else np.zeros(0, np.int64)
        columns, self.place = np.unique(ports[:, self.moving], axis=1, return_inverse=True)
        self.place = self.place.reshape(-1).astype(np.int64)
        moving_z = z[self.moving]
        self.place_z = np.bincount(self.place, moving_z, columns.shape[1])
        self.place_share = moving_z / self.place_z[self.place]
        self.move_ports = np.ascontiguousarray(columns)
        self.move_ports_t = np.ascontiguousarray(columns.T)
        g = (columns * self.cf[:, None]).T @ columns
        self.move_solve = np.linalg.inv(np.eye(len(self.place_z)) + g * self.place_z)
        self.move_mobility = g
        self._prepare_axial(axial, matrix)
        self._prepare_sideways(sideways, matrix)

    def _loss_half_order(self, f0, fs):
        """Long loops need, and have room for, a finer loss filter."""
        period = fs / f0
        return 8 if period < 300 else 12 if period < 1000 else 16

    def _prepare_string(self, i, s, position, half, cents):
        fs = self.rate[i]
        f_target = s.f0 * 2 ** (cents / 1200)
        w0 = 2 * np.pi * f_target / fs
        minimum = half + fractional_delay.D_MIN + 1 + 6
        if self.highest[i] > 0.0:
            # Length of the loop that goes away, and the way to the bow and back, which stays.
            # The hair, a bow that travels and the coils also need their share on the nut side.
            coils = [x + p.aperture for p in self.pickups for x in p.places(i)]
            if self.sustainer:
                coils += [x + self.sustainer.aperture for x in self.sustainer.coils]
            farthest = max([0.0 if self.bow_range is None else self.bow_range[i, 1]] + coils)
            beyond = max(0.0, farthest - position * s.length)
            minimum += fs / f_target * (1 - 2 ** (-self.highest[i] / 1200) + position)
            minimum += 2 * (self._half_width(i, self.bow.width) + beyond / self._spacing(i, f_target) + 1)
        sections, errors = dispersion.design(s, fs, minimum, max_partials=int(self.partials[i]))
        worst = np.max(np.abs(errors))
        # Loop phase lag at the fundamental must be exactly 2 pi.
        bridge_lag = self._bridge_lag(i, np.array([f_target]))[0]
        need = (2 * np.pi - dispersion.phase_lag(sections, w0) - bridge_lag) / w0 - half
        whole = int(np.floor(need - fractional_delay.D_MIN))
        if whole < 4:
            raise ValueError(f"{s.id}: f0 too high for fs={fs} and these filters")
        d = need - whole
        for _ in range(20):  # Lagrange phase delay is only nearly linear
            h = fractional_delay.lagrange(d)
            got = -np.angle(fractional_delay.response(h, w0)[0]) / w0
            d += (need - whole) - got
        self.frac[i] = h
        self.ap_m[i] = len(sections)
        self.dispersion_cents.append(errors)
        # 2*dist + far = whole; contact is `position` of the length from the bridge
        dist = int(round(position * fs / f_target / 2))
        self.dist[i] = min(max(dist, 1), (whole - 1) // 2)
        self.far_delay[i] = whole - 2 * self.dist[i] + d
        # Groups of hairs on each side of the contact point, where the line leaves room.
        reach = int(np.ceil(self._half_width(i, self.bow.width)))
        coils = [x + p.aperture for p in self.pickups for x in p.places(i)]
        if self.sustainer:
            coils += [x + self.sustainer.aperture for x in self.sustainer.coils]
        # Farthest places used on each side: hair of a bow that travels, coils, touching finger.
        near = far = int(self.dist[i])
        if self.bow_range is not None:
            near, far = (x / self._spacing(i, f_target) for x in self.bow_range[i])
            far = max(int(np.ceil(far)), int(self.dist[i]))
        coils.append(self.touch_range[i] * s.length)
        nut_reach = max([reach + far - int(self.dist[i])]
                        + [int(np.ceil(x / self._spacing(i, f_target))) - int(self.dist[i]) for x in coils])
        self.nut_gap[i] = max(0, min(nut_reach, int(self.far_delay[i] - 8) // 2))
        self.bridge_gap[i] = min(reach + max(0, int(self.dist[i]) - int(near)), self.dist[i] - 1)
        self.far_delay[i] -= self.nut_gap[i]
        # elongation = sum(a^2) / (2 c fs);  dT = EA elongation / L
        # round trip shortened by period * dT / (2 T)
        self.pitch[i] = f_target
        self.period[i] = max(1, int(round(fs / f_target)))
        if self.tension_variation:
            c = np.sqrt(s.tension / s.linear_density)
            self.stretch[i] = (s.axial_stiffness / s.length / (2 * c * fs)
                               * (fs / f_target) / (2 * s.tension))
        # Round-trip gain from the physical loss factor and group delay.
        count = int(max(3, s.partial_number(min(12000.0, 0.42 * fs))))
        n = np.unique(np.round(np.geomspace(1, count, 48)))
        f = s.partial_frequency(n)
        df = 1e-3 * f
        group = (s.partial_number(f + df) - s.partial_number(f - df)) / (2 * df)
        gain = np.exp(-np.pi * f * s.loss_factor(f) * group)
        # A static slope (DC loop mode) must not outlive the fundamental.
        f, gain = np.r_[0.0, f], np.r_[gain[0], gain]
        chain = lambda w: np.abs(fractional_delay.response(h, w))
        taps, self.loss_fit_error[i] = loss.design(f, gain, chain, fs, half)
        if worst > (30.0 if self.highest[i] > 0 else 5.0) or self.loss_fit_error[i] > 0.35:
            warnings.warn(
                f"{s.id}: poor filter fit at {fs:.0f} Hz (worst partial {worst:.0f} cents off, "
                f"loss {self.loss_fit_error[i]:.0%}); outside the validated range")
        return sections, taps

    def _spacing(self, i, f_target):
        """Length of string i travelled in one sample, m."""
        return 2 * self.strings[i].length * f_target / self.rate[i]

    def _prepare_pickups(self):
        """One row per pickup, coil and string. A coil beyond the stop senses nothing.

        On very short notes the line leaves less room on the nut side: the coil is then
        read up to a few samples nearer the bridge than it is.
        """
        rows, owner, law = [], [], []
        for k, p in enumerate(self.pickups):
            for i, s in enumerate(self.strings):
                step = self._spacing(i, self.pitch[i])
                for place in p.places(i):
                    if place >= s.length:
                        continue
                    first, weights = electric.window(place, p.aperture, step, 0,
                                                     int(self.dist[i] + self.nut_gap[i]))
                    # Counted from the bridge; the kernel counts from the contact point.
                    rows.append((i, int(self.dist[i]) - first - len(weights) + 1, weights[::-1]))
                    owner.append(k)
                    strength = p.polarity * p.field.strength * s.diameter / electric.REFERENCE_DIAMETER
                    law.append((strength, p.field.length, p.field.radius**2, p.distance, p.side))
        self.read_string = np.array([r[0] for r in rows], np.int64)
        self.read_first = np.array([r[1] for r in rows], np.int64)
        self.read_weight = np.zeros((len(rows), max([len(r[2]) for r in rows], default=0)))
        for w, r in zip(self.read_weight, rows):
            w[:len(r[2])] = r[2]
        self.read_owner = np.array(owner, np.int64)
        self.read_law = np.array(law, dtype=float).reshape(-1, 5)

    def _prepare_sustainer(self):
        """One row per string that is long enough to pass under the whole device."""
        d, rows, weights = self.sustainer, [], []
        for i, s in enumerate(self.strings) if d else ():
            if d.coils[1] + d.aperture >= s.length:
                continue
            step, reach = self._spacing(i, self.pitch[i]), int(self.dist[i] + self.nut_gap[i])
            # One sample away from the bridge, where a wave has already been taken.
            found = [electric.window(x, d.aperture, step, 1, reach) for x in d.coils]
            rows.append((i, *(int(self.dist[i]) - first - len(w) + 1 for first, w in found)))
            weights.append([w[::-1] for _, w in found])
        self.sus = np.array(rows, np.int64).reshape(-1, 3)
        self.sus_weight = np.zeros((len(rows), 2, max((len(w) for pair in weights for w in pair), default=0)))
        for r, pair in enumerate(weights):
            for k, w in enumerate(pair):
                self.sus_weight[r, k, :len(w)] = w
        law = (d.gain, d.noise * np.sqrt(self.fs / 48000), *d.corners(self.fs)) if d else (0.0,) * 5
        self.sus_law = np.tile(law, (len(rows), 1))

    def _prepare_axial(self, axial, matrix):
        """One row per string with waves along it: whole numbers of samples and of cells, so
        the longitudinal modes are placed to within half a cell."""
        rows, law = [], []
        for i, share in zip(axial.strings, axial.share, strict=True) if axial else ():
            s = self.strings[i]
            port = np.flatnonzero(self.moving == 2 * i)
            if not matrix or i >= self.first_fast or not len(port):
                raise ValueError("waves along a string need the matrix solution, the rate of the body "
                                 "and a bridge that moves")
            cells = int(round(s.length * self.fs / np.sqrt(s.axial_stiffness / s.linear_density)))
            half = int(round(0.5 * self.fs / self.pitch[i]))
            if not 2 <= cells <= half:
                raise ValueError(f"{s.id}: too short for waves along the string")
            c = 2 * s.length * self.pitch[i]
            rows.append((i, half, cells, self.place[port[0]]))
            law.append((s.axial_stiffness / (2 * c**2), np.exp(-cells / (self.fs * axial.decay)), share,
                        1 - np.exp(-2 * np.pi * axial.corner / self.fs)))
        self.axial = np.array(rows, np.int64).reshape(-1, 4)
        self.axial_law = np.array(law, float).reshape(-1, 4)

    def _prepare_sideways(self, sideways, matrix):
        """One row per string that also vibrates along the plate."""
        self.string_axes = np.full(len(self.strings), self.axes)
        self.sideways, self.sideways_law = np.zeros((0, 2), np.int64), np.zeros(0)
        self.sideways_angle = 0.0
        if sideways is None:
            return
        on = np.array(sideways.strings, np.int64)
        port = np.searchsorted(self.moving, 2 * on)
        if self.axes != 1 or not matrix or not np.array_equal(self.moving[np.minimum(port, len(self.moving) - 1)], 2 * on):
            raise ValueError("vibration along the plate needs planar strings, the matrix solution and a bridge that moves")
        self.string_axes[on] = 2
        self.sideways = np.stack([on, self.place[port]], 1)
        self.sideways_law = 2 * self.z0[on] * np.array(sideways.share, float)     # a rigid end doubles the force of the wave
        self.sideways_angle = float(sideways.angle)

    def _bridge_lag(self, i, f):
        """Phase lag (rad) of the reflection of string i at the bridge."""
        port = 2 * i + self.tuning_axis
        y = self.body.admittance(f, self.fs, port, port) * self.z0[i]
        return -np.angle(reflection(y, f, self.rate[i] if i >= self.first_fast else None))

    def _prepare_torsion(self, i, s):
        """Impedance, bridge delay, speed ratio, nut gain and pole, filter delay.

        A one-pole lowpass at the nut carries all the losses; it matches the wanted Q
        for torsional modes 1 and 5 (or the highest one below 0.4 fs).
        """
        ratio = s.torsion_speed_ratio
        f1 = s.f0 * ratio
        high = min(5, int(0.4 * self.rate[i] / f1))
        pole = 0.0

        def level(a, n):
            return 1.0 / abs(1.0 - a * np.exp(-2j * np.pi * n * f1 / self.rate[i]))

        if high >= 2:
            drop = np.exp(-np.pi * (high - 1) / s.torsion_q)
            pole = brentq(lambda a: level(a, high) / level(a, 1) - drop, 0.0, 0.999)
        # The gain at zero frequency must stay below 1.
        gain = min(np.exp(-np.pi / s.torsion_q) / level(pole, 1), 0.999 * (1.0 - pole))
        return (s.torsion_impedance_ratio * self.z0[i], max(1.0, 2 * self.dist[i] / ratio),
                ratio, gain, pole, (self.loss_n[i] - 1) / 2 + self.nut_gap[i])

    def bend_delay(self, i, cents):
        """Samples to add to the far delay so that string i sounds `cents` above f0."""
        if self._bend[i] is None:
            s, step = self.strings[i], self.BEND_STEP
            grid = np.arange(-200.0, 3600.0 + step, step)
            w0 = 2 * np.pi * s.f0 / self.rate[i]
            w = w0 * 2 ** (grid / 1200)
            lag = self._bridge_lag(i, w * self.rate[i] / (2 * np.pi))
            lag = lag + dispersion.phase_lag(self.ap_coef[i, :self.ap_m[i]], w)
            fixed = (self.loss_n[i] - 1) / 2 + 2 * self.dist[i]
            delay = (2 * np.pi - lag) / w - fixed
            self._bend[i] = grid, delay - np.interp(0.0, grid, delay)
        grid, shift = self._bend[i]
        if np.min(cents) < grid[0] or np.max(cents) > grid[-1]:
            raise ValueError(f"{self.strings[i].id}: pitch curve outside {grid[0]:.0f} to "
                             f"{grid[-1]:.0f} cents")
        out = np.interp(cents, grid, shift)
        if self.far_delay[i] + np.min(out) < 3.5 + self.nut_gap[i]:
            raise ValueError(f"{self.strings[i].id}: pitch curve too high for fs={self.fs:.0f}; "
                             "raise fs or prepare a higher note")
        return out

    def has_room(self, i, cents):
        """Whether the loop of string i is long enough to sound `cents` above f0."""
        try:
            self.bend_delay(i, cents)
        except ValueError:
            return False
        return True

    def _half_width(self, i, width):
        """Half the width of the hair, in samples of wave travel on string i."""
        s = self.strings[i]
        return 0.5 * width * self.rate[i] / np.sqrt(s.tension / s.linear_density)

    def hair_share(self, i, width):
        """Share of the bow force on each group of hairs of string i, even pressure.

        Hair that would lie beyond the bridge or too near the nut is left out, and the
        others carry the whole force.
        """
        half = self._half_width(i, width)
        size = max(int(self.nut_gap.max()), int(self.bridge_gap.max()))
        x = np.arange(-size, size + 1)
        if half <= 0.0:
            return (x == 0).astype(float)
        cover = np.minimum(x + 0.5, half) - np.maximum(x - 0.5, -half)
        cover[(x < -self.nut_gap[i]) | (x > self.bridge_gap[i])] = 0.0
        cover = np.maximum(cover, 0.0)
        cover[cover < 0.02 * cover.max()] = 0.0
        return cover / cover.sum()

    def offset(self, i, metres):
        """Samples from the contact point of string i to a place given in metres from the bridge."""
        return self.dist[i] - np.asarray(metres) / self._spacing(i, self.pitch[i])

    def _whole_far(self, i):
        return np.floor(self.far_delay[i]) + self.nut_gap[i] - fractional_delay.D_MIN

    def loop_response(self, i, f):
        """Rigid-bridge loop gain of string i (complex), for verification."""
        w = 2 * np.pi * np.atleast_1d(np.asarray(f, float)) / self.rate[i]
        h = fractional_delay.response(self.loss[i], w)
        h = h * fractional_delay.response(self.frac[i], w)
        lag = dispersion.phase_lag(self.ap_coef[i, :self.ap_m[i]], w)
        return h * np.exp(-1j * (lag + w * (2 * self.dist[i] + self._whole_far(i))))


def reflection(y, f, rate=None):
    """Reflection at a bridge of admittance y (relative to the string) at frequencies f.

    rate: that of a string computed at twice the rate of the body, else None. The mean of
    two samples, then the velocity held for two, each give a factor cos(pi f / rate).
    """
    if rate is None:
        return (1 - y) / (1 + y)
    return 1 - 2 * np.cos(np.pi * np.asarray(f) / rate) ** 2 * y / (1 + y)


class StringSimulator:
    """Mutable state of one instrument. Independent of block size."""

    def __init__(self, prepared: PreparedStrings):
        self.p = p = prepared
        ns = len(p.strings)
        # Room for a pitch curve 200 cents below f0.
        size = int(max(p.far_delay.max(), p.dist.max(), p.share.shape[1]) + 0.13 * p.period.max()) + 8
        modes = len(p.cv)
        self.pos = np.zeros(1, np.int64)
        self.r1, self.l1, self.n2, self.n3 = (np.zeros((2 * ns, size)) for _ in range(4))
        self.ap_state = np.zeros((2 * ns, max(1, int(p.ap_m.max())), 2))
        self.loss_hist = np.zeros((2 * ns, p.loss.shape[1]))
        self.square = np.zeros((ns, int(p.period.max())))
        self.square_sum = np.zeros(ns)
        self.smooth = np.zeros(ns)
        self.counters = np.zeros(3, np.int64)
        self.q, self.v, self.f_old = (np.zeros(modes) for _ in range(3))
        self.stage = np.zeros(ns, np.int64)
        self.ext, self.u_old = np.zeros(ns), np.zeros(ns)
        self.fade, self.damper, self.damper_target = (np.zeros(ns) for _ in range(3))
        self.gesture = np.zeros((ns, 8))
        self.bow_dir = np.zeros((ns, 2))
        self.travel, self.tors_lp = np.zeros(ns), np.zeros(ns)
        self.share = p.share.copy()       # changes with the tilt of each stroke
        self.temperature, self.hair_x = np.zeros(p.share.shape), np.zeros(p.share.shape)
        self.tors_b, self.tors_n = np.zeros((ns, size)), np.zeros((ns, size))
        self.bowed = np.zeros(ns, np.bool_)
        self.cents = np.zeros(ns)         # pitch held between renders
        self.hammer_strings = np.full((ns, 3), -1, np.int64)
        self.hammer = np.ones((ns, 4))
        self.hammer_on = np.zeros(ns, np.int64)
        self.hammer_v, self.hammer_f = np.zeros(ns), np.zeros(ns)
        self.absorb, self.absorb_target = np.zeros(ns), np.zeros(ns)
        self.resting, self.rest_in = np.zeros(ns, np.int64), np.zeros(ns, np.int64)
        self.place = np.zeros((len(p.read_string), 2))   # of the strings above the coils, m
        self.touch_at, self.touch, self.touch_target = (np.zeros(ns) for _ in range(3))
        self.hair_half = np.zeros(ns)     # samples, half the hair on the string
        self.emf = np.zeros((len(p.pickups), 0))         # V, voltages of the pickups
        rows, half, cells = len(p.axial), p.axial[:, 1].max(initial=0), p.axial[:, 2].max(initial=0)
        self.axial_on, self.axial_at = np.zeros(rows, np.int64), np.zeros(rows, np.int64)
        self.axial_history = np.zeros((rows, 4 * half + 2))
        self.axial_slow = np.zeros(rows)
        self.axial_square, self.axial_near, self.axial_away = (np.zeros((rows, cells)) for _ in range(3))
        self.sus_polarity, self.sus_state = np.zeros(ns), np.zeros((len(p.sus), 3))
        self.sus_seed = np.arange(1, len(p.sus) + 1, dtype=np.int64)
        self.side = np.zeros(0)
        self.sample = 0

    def _apply(self, event):
        if self.p.axes == 1 and abs(np.sin(getattr(event, "angle", 0.0))) > 1e-9:
            raise ValueError("these strings only move across the plate; use angle 0 or pi")
        if isinstance(event, Strike):
            self._strike(event)
            return
        s = event.string
        if isinstance(event, Sustain):
            if s not in self.p.sus[:, 0]:
                raise ValueError("no sustainer over this string, or the string is too short for it")
            self.sus_polarity[s] = -1.0 if event.harmonic else 1.0
            self.absorb_target[s] = self.damper_target[s] = 0.0
            self.resting[s] = self.rest_in[s] = 0
            return
        if isinstance(event, Touch):
            self.touch_target[s] = event.resistance
            if event.resistance > 0.0:
                at = self.p.offset(s, event.place)
                if not -self.p.nut_gap[s] <= at <= self.p.dist[s] - 2:
                    raise ValueError("touch out of reach: see touch_range of PreparedStrings")
                self.touch_at[s] = at
            return
        if isinstance(event, Damp):
            self.damper_target[s] = event.resistance
            self.absorb_target[s] = event.absorption
            if event.absorption > 0.0:
                self._rest_later(s)
            else:
                self.resting[s] = self.rest_in[s] = 0
            return
        self.absorb_target[s] = 0.0
        self.resting[s] = self.rest_in[s] = 0
        if self._struck(s):
            raise ValueError("a string cannot be plucked or bowed while a hammer touches it")
        if isinstance(event, BowStroke):
            self.damper_target[s] = 0.0
            self.bow_dir[s] = np.cos(event.angle), np.sin(event.angle)
            self.bowed[s] = True
            width = self.p.bow.width if event.width is None else event.width
            if width > self.p.bow.width:
                raise ValueError("a stroke cannot use more hair than the bow has")
            self.share[s] = self.p.hair_share(s, width)
            self.hair_half[s] = self.p._half_width(s, width)
            return
        if event.place is not None:
            raise ValueError("the plucking place is that of PreparedStrings")
        c = event.profile
        self.damper_target[s] = 0.0
        release = c.release_time(event.force, self.p.z0[s])
        self.gesture[s] = (np.cos(event.angle), np.sin(event.angle), c.speed * event.force / F_REF,
                           c.stiffness, c.exponent, c.damping, event.force,
                           max(1.0, release * self.p.rate[s]))
        self.ext[s] = self.u_old[s] = 0.0
        self.stage[s] = string_kernel.PULLING

    def _rest_later(self, s):
        """Stop computing string s once its damper has taken REST_DROP dB, or now if it is still.

        A damped string at rest still loads the bridge, as an endless string would, but no
        longer answers to the others.
        """
        if self.resting[s]:
            return
        p = self.p
        still = not (self.r1[2 * s:2 * s + 2].any() or self.n2[2 * s:2 * s + 2].any())
        trips = REST_DROP / 20 * np.log(10) / -np.log1p(-min(self.absorb_target[s], 0.999))
        closing = 0.02 * p.rate[s]                # the damper lands with a 4 ms time constant
        self.rest_in[s] = 1 if still else int(closing + trips * p.period[s])

    def _struck(self, s):
        return any(self.hammer_on[g] and s in self.hammer_strings[g] for g in range(len(self.hammer)))

    def _strike(self, event):
        """The hammer arrives on its strings. The row of the hammer is that of its first string."""
        if min(event.strings) < self.p.first_fast <= max(event.strings):
            raise ValueError("strings struck together must have the same rate")
        for g in range(len(self.hammer)):     # struck again before the hammer has left
            if self.hammer_on[g] and set(event.strings) & set(self.hammer_strings[g]):
                self.hammer_on[g] = 0
        g, h = event.strings[0], event.hammer
        self.hammer_strings[g] = -1
        self.hammer_strings[g, :len(event.strings)] = event.strings
        self.hammer[g] = h.mass, h.stiffness, h.exponent, h.damping
        self.hammer_on[g], self.hammer_v[g], self.hammer_f[g] = 1, event.speed, 0.0
        for s in event.strings:
            self.stage[s] = string_kernel.IDLE
            self.damper_target[s] = self.absorb_target[s] = 0.0
            self.resting[s] = self.rest_in[s] = 0
            angle = event.angle if self.p.axes == 2 else self.p.sideways_angle if self.p.string_axes[s] == 2 else 0.0
            self.gesture[s, :2] = np.cos(angle), np.sin(angle)
            self.ext[s] = self.u_old[s] = 0.0
            self.axial_on[self.p.axial[:, 0] == s] = 1

    def _controls(self, start, stop, strokes, curves, sustains, ends):
        """Bow speed, bow force, finger delay, largest force of the sustainer, place of the bow
        and speed of the stopped ends for samples start..stop of a render.

        strokes: [(BowStroke, its points as an array)]; curves: {string: points as an array}."""
        p, shape = self.p, (len(self.p.strings), stop - start)
        speed, force, bend, limit = (np.zeros(shape) for _ in range(4))
        t = np.arange(start, stop) / p.fs
        place = np.full((shape[0], shape[1] if any(b.moves for b, _ in strokes) else 0), np.nan)
        end = np.zeros((2 * shape[0], shape[1] if ends else 0))
        for e in ends:
            x, *moves = np.asarray(e.points, dtype=float).T
            for ax, y in enumerate(moves):
                # Mean speed over each sample, so that the end travels exactly as asked.
                end[2 * e.string + ax] += np.diff(np.interp(np.arange(start, stop + 1) / p.fs, x, y)) * p.fs
        for b, points in strokes:
            if b.time <= t[-1] and b.end >= t[0]:
                on = (t >= b.time) & (t <= b.end)
                x, v, f = points.T[:3]
                speed[b.string, on] = np.interp(t[on], x, v)
                force[b.string, on] = np.interp(t[on], x, f)
                if b.moves:
                    where = points[:, 3]
                    limits = p.bow_range
                    if limits is None or where.min() < limits[b.string, 0] - 1e-9 or where.max() > limits[b.string, 1] + 1e-9:
                        raise ValueError("bow out of its range: see bow_range of PreparedStrings")
                    place[b.string, on] = p.offset(b.string, np.interp(t[on], x, where))
        for b in sustains:
            if b.time <= t[-1] and b.end >= t[0]:
                x, f = np.asarray(b.points, dtype=float).T
                limit[b.string] += np.interp(t, b.time + x, f, 0.0, 0.0)
        for s in range(shape[0]):
            if s in curves:
                x, c = curves[s].T
                bend[s] = p.bend_delay(s, np.interp(t, x, c))
            elif self.cents[s] != 0.0:
                bend[s] = p.bend_delay(s, self.cents[s])
        return speed, force, bend, limit, place, end

    def _run(self, body_out, bridge_out, side_out, controls, emf):
        p = self.p
        read = np.zeros((len(p.read_string), 2, len(body_out)))
        string_kernel.render(
            len(body_out), p.fs, p.z0, p.dist, p.far_delay, p.ap_coef, p.ap_m, p.loss, p.loss_n,
            p.period, p.stretch,
            p.cv, p.cq, p.cf, p.body.ports, p.body.radiation, p.body.velocity_radiation, p.body.side_factors,
            p.solve, p.drive, p.moving, p.place, p.place_share, p.place_z, p.move_ports, p.move_ports_t, p.move_solve,
            self.pos, self.r1, self.l1, self.n2, self.ap_state, self.loss_hist,
            self.square, self.square_sum, self.smooth, self.q, self.v, self.f_old, self.stage, self.ext,
            self.u_old, self.fade, self.damper, self.damper_target, self.gesture,
            p.torsion, p.nut_gap, self.share, p.hair_r, p.hair_k, p.friction, p.friction_step, p.hair, p.bow.grain,
            p.heat, self.bow_dir, self.n3, self.temperature, self.hair_x, self.travel, self.tors_b, self.tors_n,
            self.tors_lp, self.bowed, *controls[:3],
            controls[4], self.hair_half, p.bridge_gap, controls[5], self.touch_at, self.touch, self.touch_target,
            self.hammer_strings, self.hammer, self.hammer_on, self.hammer_v, self.hammer_f,
            self.absorb, self.absorb_target, p.string_axes, p.first_fast, self.resting, self.rest_in,
            p.axial, p.axial_law, p.move_mobility, p.sideways, p.sideways_law, self.axial_on, self.axial_at,
            self.axial_history, self.axial_slow, self.axial_square, self.axial_near, self.axial_away,
            p.read_string, p.read_first, p.read_weight,
            p.sus, p.sus_weight, p.sus_law, controls[3], self.sus_polarity, self.sus_state, self.sus_seed,
            self.counters, body_out, bridge_out, side_out, read)
        electric.transduce(read, p.read_owner, p.read_law, self.place, p.fs, emf)

    def tension_ratio(self, i):
        """Current mean tension divided by the tension at rest."""
        p = self.p
        return 1.0 + 2.0 * p.stretch[i] * self.square_sum[i] / p.period[i]

    def render(self, frames, events=(), block=512):
        """Return (pressure at 1 m in Pa, normal bridge force in N).

        events: Pluck, Strike, Damp, Touch, BowStroke and Sustain (one at a time per string), PitchCurve
        and EndMotion (one of each per string). Times count from the start of this call. The voltages of the pickups are
        left in `emf` [pickup, sample], and half the difference between two
        microphones in `side` for a body heard in stereo (the pressure is then their mean).
        """
        fs = self.p.fs
        body_out, bridge_out = np.zeros(frames), np.zeros(frames)
        self.emf = np.zeros((len(self.p.pickups), frames))
        self.side = np.zeros(frames)
        strokes = sorted((e for e in events if isinstance(e, BowStroke)), key=lambda e: e.time)
        for s in {b.string for b in strokes}:
            mine = [b for b in strokes if b.string == s]
            if any(a.end >= b.time for a, b in zip(mine, mine[1:])):
                raise ValueError("strokes overlap on one string; use one stroke with more points")
        sustains = sorted((e for e in events if isinstance(e, Sustain)), key=lambda e: e.time)
        if any(a.string == b.string and a.end > b.time for k, a in enumerate(sustains) for b in sustains[k + 1:]):
            raise ValueError("sustains overlap on one string; use one with more points")
        curves = {e.string: e for e in events if isinstance(e, PitchCurve)}
        if len(curves) != sum(isinstance(e, PitchCurve) for e in events):
            raise ValueError("give one pitch curve per string")
        ends = [e for e in events if isinstance(e, EndMotion)]
        if len({e.string for e in ends}) != len(ends):
            raise ValueError("give one end motion per string")
        if ends and (self.p.axes == 1 or max(e.string for e in ends) >= self.p.first_fast):
            raise ValueError("the stopped end moves only on strings with two axes, at the rate of the body")
        queue = sorted((e for e in events if not isinstance(e, (PitchCurve, EndMotion))), key=lambda e: e.time)
        # Once here, not at each block: the scores of an ensemble are long.
        strokes = [(b, np.asarray(b.points, dtype=float)) for b in strokes]
        curves = {s: np.asarray(c.points, dtype=float) for s, c in curves.items()}
        i = k = 0
        while i < frames:
            while k < len(queue) and int(round(queue[k].time * fs)) <= i:
                self._apply(queue[k]); k += 1
            stop = min(i + block, frames)
            if k < len(queue):
                stop = min(stop, int(round(queue[k].time * fs)))
            self._run(body_out[i:stop], bridge_out[i:stop], self.side[i:stop],
                      self._controls(i, stop, strokes, curves, sustains, ends), self.emf[:, i:stop])
            i = stop
        self.side *= AIR_DENSITY / (2 * np.pi)
        self.sample += frames
        for s, c in curves.items():
            x, values = c.T
            self.cents[s] = np.interp(frames / fs, x, values)
        return body_out * AIR_DENSITY / (2 * np.pi), bridge_out
