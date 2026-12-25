"""Preparation and block rendering of coupled strings on one body."""
from __future__ import annotations

import warnings

import numpy as np

from ..dsp import dispersion, fractional_delay, loss, string_kernel
from ..exciters.pluck import F_REF, Damp, Pluck
from ..resonators.modal_body import AIR_DENSITY, rigid_body


class PreparedStrings:
    """Rate-specific coefficients. Not modified while rendering."""

    def __init__(self, strings, fs, body=None, pluck_position=0.2,
                 loss_half_order=None, tuning_cents=None,
                 tension_variation=True):
        self.strings = list(strings)
        self.fs = float(fs)
        self.body = body if body is not None else rigid_body(len(self.strings))
        ns = len(self.strings)
        self.z0 = np.array([s.impedance for s in self.strings])
        self.dist = np.zeros(ns, np.int64)
        self.far_delay = np.zeros(ns)     # samples, fractional, at rest
        self.period = np.zeros(ns, np.int64)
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
            half = loss_half_order or self._loss_half_order(s.f0)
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
        self.cv, self.cq, self.cf = self.body.discretize(self.fs)
        g = (self.body.ports * self.cf[:, None]).T @ self.body.ports
        z = np.repeat(self.z0, 2)
        self.solve = np.linalg.inv(np.eye(2 * ns) + g * z)
        self.drive = 2.0 * self.solve @ (g * z)

    def _loss_half_order(self, f0):
        """Long loops need, and have room for, a finer loss filter."""
        period = self.fs / f0
        return 8 if period < 300 else 12 if period < 1000 else 16

    def _prepare_string(self, i, s, position, half, cents):
        fs = self.fs
        f_target = s.f0 * 2 ** (cents / 1200)
        w0 = 2 * np.pi * f_target / fs
        minimum = half + fractional_delay.D_MIN + 1 + 6
        sections, errors = dispersion.design(s, fs, minimum)
        worst = np.max(np.abs(errors))
        # Loop phase lag at the fundamental must be exactly 2 pi.
        y = self.body.admittance([f_target], fs, 2 * i, 2 * i)[0] * self.z0[i]
        bridge_lag = -np.angle((1 - y) / (1 + y))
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
        # elongation = sum(a^2) / (2 c fs);  dT = EA elongation / L
        # round trip shortened by period * dT / (2 T)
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
        if worst > 5.0 or self.loss_fit_error[i] > 0.35:
            warnings.warn(
                f"{s.id}: poor filter fit at {fs:.0f} Hz (worst partial {worst:.0f} cents off, "
                f"loss {self.loss_fit_error[i]:.0%}); outside the validated range")
        return sections, taps

    def _whole_far(self, i):
        return np.floor(self.far_delay[i]) - fractional_delay.D_MIN

    def loop_response(self, i, f):
        """Rigid-bridge loop gain of string i (complex), for verification."""
        w = 2 * np.pi * np.atleast_1d(np.asarray(f, float)) / self.fs
        h = fractional_delay.response(self.loss[i], w)
        h = h * fractional_delay.response(self.frac[i], w)
        lag = dispersion.phase_lag(self.ap_coef[i, :self.ap_m[i]], w)
        return h * np.exp(-1j * (lag + w * (2 * self.dist[i] + self._whole_far(i))))


class StringSimulator:
    """Mutable state of one instrument. Independent of block size."""

    def __init__(self, prepared: PreparedStrings):
        self.p = p = prepared
        ns = len(p.strings)
        size = int(max(p.far_delay.max(), p.dist.max())) + 8
        modes = len(p.cv)
        self.pos = np.zeros(1, np.int64)
        self.r1, self.l1, self.n2 = (np.zeros((2 * ns, size)) for _ in range(3))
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
        self.sample = 0

    def _apply(self, event):
        s = event.string
        if isinstance(event, Damp):
            self.damper_target[s] = event.resistance
            return
        c = event.profile
        self.damper_target[s] = 0.0
        release = c.release_time(event.force, self.p.z0[s])
        self.gesture[s] = (np.cos(event.angle), np.sin(event.angle), c.speed * event.force / F_REF,
                           c.stiffness, c.exponent, c.damping, event.force,
                           max(1.0, release * self.p.fs))
        self.ext[s] = self.u_old[s] = 0.0
        self.stage[s] = string_kernel.PULLING

    def _run(self, body_out, bridge_out):
        p = self.p
        string_kernel.render(
            len(body_out), p.fs, p.z0, p.dist, p.far_delay, p.ap_coef, p.ap_m, p.loss, p.loss_n,
            p.period, p.stretch,
            p.cv, p.cq, p.cf, p.body.ports, p.body.radiation, p.solve, p.drive,
            self.pos, self.r1, self.l1, self.n2, self.ap_state, self.loss_hist,
            self.square, self.square_sum, self.smooth, self.q, self.v, self.f_old, self.stage, self.ext,
            self.u_old, self.fade, self.damper, self.damper_target, self.gesture,
            self.counters, body_out, bridge_out)

    def tension_ratio(self, i):
        """Current mean tension divided by the tension at rest."""
        p = self.p
        return 1.0 + 2.0 * p.stretch[i] * self.square_sum[i] / p.period[i]

    def render(self, frames, events=(), block=512):
        """Return (pressure at 1 m in Pa, normal bridge force in N)."""
        fs = self.p.fs
        body_out, bridge_out = np.zeros(frames), np.zeros(frames)
        queue = sorted(events, key=lambda e: e.time)
        i = k = 0
        while i < frames:
            while k < len(queue) and int(round(queue[k].time * fs)) <= i:
                self._apply(queue[k]); k += 1
            stop = min(i + block, frames)
            if k < len(queue):
                stop = min(stop, int(round(queue[k].time * fs)))
            self._run(body_out[i:stop], bridge_out[i:stop])
            i = stop
        self.sample += frames
        return body_out * AIR_DENSITY / (2 * np.pi), bridge_out
