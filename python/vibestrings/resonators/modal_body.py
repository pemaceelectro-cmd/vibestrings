"""Reduced modal body: mass-spring-damper modes with collocated force/velocity ports.

Mode data come from a structural estimate (orthotropic plate formula) plus
manually entered modes. No measured impulse response is used (PATENTS.md VS-P05).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

AIR_SOUND_SPEED = 343.0
AIR_DENSITY = 1.2


@dataclass(frozen=True)
class ModalBody:
    freq: np.ndarray        # Hz
    q_factor: np.ndarray
    mass: np.ndarray        # kg
    ports: np.ndarray       # [mode, port] participation, port = 2*string + axis
    radiation: np.ndarray   # m^2, pressure at 1 m = rho/(2 pi) sum(R q'')

    def discretize(self, fs):
        """Trapezoidal rule with exact pole placement; positive real by design."""
        t = 1.0 / fs
        w = 2 * np.pi * self.freq
        sigma = w / (2 * self.q_factor)
        z = np.exp((-sigma + 1j * np.sqrt(w * w - sigma * sigma)) * t)
        s = 2 / t * (z - 1) / (z + 1)
        r = -2 * s.real * self.mass
        k = np.abs(s) ** 2 * self.mass
        den = self.mass / t + r / 2 + k * t / 4
        num = self.mass / t - r / 2 - k * t / 4
        return num / den, k / den, 0.5 / den

    def admittance(self, f, fs, port_a, port_b):
        """Discrete-time admittance seen by the kernel at frequencies f."""
        cv, cq, cf = self.discretize(fs)
        f = np.atleast_1d(np.asarray(f, dtype=float))
        zi = np.exp(-2j * np.pi * f / fs)[:, None]
        t = 1.0 / fs
        # v = cv v z + (-cq q z) + cf (1+z) F ;  q = t/2 (1+z)/(1-z) v
        with np.errstate(divide="ignore", invalid="ignore"):
            y = cf * (1 + zi) / (1 - cv * zi + cq * zi * (t / 2) * (1 + zi) / (1 - zi))
        return y @ (self.ports[:, port_a] * self.ports[:, port_b])


def _sin_integral(m, size, k):
    """Integral over [0,size] of sin(m pi x/size) exp(-j k (x-size/2))."""
    x, wx = np.polynomial.legendre.leggauss(80)
    x = (x + 1) * size / 2
    return np.sum(wx * size / 2 * np.sin(m * np.pi * x / size)
                  * np.exp(-1j * k * (x - size / 2)))


def guitar_like_body(string_count, spacing=0.0105, max_freq=9000.0):
    """Effective braced spruce plate, plus one air mode.

    Frequencies use wavenumbers shifted by `clamp` to represent partly clamped
    edges; shapes stay sinusoidal (approximation). Values are plausible
    effective parameters, not a measured instrument.
    """
    a, b = 0.30, 0.27                     # effective plate, m (grain, cross)
    d_long, d_cross, d_mix = 92.0, 47.0, 34.0   # N m
    surface_mass = 3.6                    # kg/m^2, braces included
    bridge_mass = 0.070                   # kg, lumped on each mode at the bridge
    clamp = 0.32                          # edge fixity: 0 supported, 0.5 clamped
    x0, y0 = 0.38 * a, 0.5 * b + 0.004    # bridge centre, slightly off axis
    height = 0.011                        # string height above the plate, m
    ys = y0 + (np.arange(string_count) - (string_count - 1) / 2) * spacing
    freq, q, mass, ports, rad = [], [], [], [], []

    # Manually entered air (Helmholtz) mode, as an equivalent piston.
    freq.append(101.0); q.append(22.0); mass.append(0.30)
    row = np.zeros(2 * string_count); row[0::2] = 1.0; row[1::2] = 0.05
    ports.append(row); rad.append(0.030)

    for m in range(1, 40):
        for n in range(1, 40):
            km, kn = m * np.pi / a, n * np.pi / b
            ke, kf = (m + clamp) * np.pi / a, (n + clamp) * np.pi / b
            stiff = d_long * ke**4 + 2 * d_mix * ke**2 * kf**2 + d_cross * kf**4
            phi0 = np.sin(km * x0) * np.sin(kn * y0)
            modal_mass = surface_mass * a * b / 4 + bridge_mass * phi0**2
            f = np.sqrt(stiff * a * b / 4 / modal_mass) / (2 * np.pi)
            if f > max_freq:
                continue
            row = np.zeros(2 * string_count)
            row[0::2] = np.sin(km * x0) * np.sin(kn * ys)
            # In-plane string force acts through the bridge height (rocking).
            row[1::2] = height * np.sin(km * x0) * kn * np.cos(kn * ys)
            k_air = 2 * np.pi * f / AIR_SOUND_SPEED
            wx = _sin_integral(m, a, k_air * np.sin(np.radians(20)))
            wy = _sin_integral(n, b, k_air * np.sin(np.radians(25)))
            weight = wx * wy
            freq.append(f); mass.append(modal_mass); ports.append(row)
            q.append(1.0 / (0.022 + 0.012 * np.sqrt(f / 1000.0)))
            rad.append(np.abs(weight) * (1.0 if weight.real >= 0 else -1.0))
    order = np.argsort(freq)
    return ModalBody(*(np.asarray(x, dtype=float)[order]
                       for x in (freq, q, mass, ports, rad)))


def violin_like_body(string_count=4, max_freq=9000.0):
    """Four entered signature modes, then plate modes of the top and back.

    Port order: string 0 is the lowest (bass side); axis 0 is normal to the top,
    axis 1 along the bowing direction. Published values: signature frequencies
    (Bissinger 2008 averages), plate and bridge dimensions (Woodhouse 2005).
    Modal masses, participations, damping and radiation areas are assumed.
    """
    a, b = 0.321, 0.204                   # plate, m
    feet = ((0.120, 0.087), (0.120, 0.117))   # bass foot, treble foot
    lever = 0.033 / 0.030                 # string height / foot spacing
    bar, post = 0.4, 0.2                  # feet held by the bass bar and the soundpost
    side = np.linspace(-0.5, 0.5, string_count) if string_count > 1 else np.zeros(1)
    side = side * 0.034 / 0.030           # string offset / foot spacing
    freq, q, mass, ports, rad = [], [], [], [], []

    def q_factor(f):
        return 32.0 * (f / 500.0) ** 0.4  # damping falls as f^-0.4 (Bissinger)

    def add(f, quality, m, bass, treble, area):
        """Mode with displacements `bass` and `treble` of the bridge feet."""
        # The bridge rocks near 2.4 kHz: it boosts, then isolates, the body.
        x = f / 2400.0
        hill = 1.0 / np.sqrt((1 - x * x) ** 2 + (x / 1.6) ** 2)
        row = np.zeros(2 * string_count)
        row[0::2] = (bass + treble) / 2 + side * (treble - bass)
        row[1::2] = lever * (bass - treble) * hill
        freq.append(f); q.append(quality); mass.append(m); ports.append(row); rad.append(area)

    add(275.0, 18.0, 0.16, 0.65, 0.10, 0.0200)    # A0, breathing
    add(407.0, 35.0, 0.20, 0.60, -0.10, 0.0008)   # CBR, radiates little
    add(475.0, 35.0, 0.16, 0.85, 0.10, 0.0090)    # B1-
    add(541.0, 35.0, 0.16, 0.90, -0.10, -0.0090)  # B1+

    for thick, density, moduli, is_top in (
            (2.9e-3, 420.0, (1100e6, 67e6, 84e6, 230e6), True),
            (4.0e-3, 650.0, (860e6, 140e6, 170e6, 230e6), False)):
        d1, d2, d3, d4 = (thick**3 * d for d in moduli)
        modal_mass = density * thick * a * b / 4
        for m in range(1, 40):
            for n in range(1, 40):
                km, kn = m * np.pi / a, n * np.pi / b
                stiff = d1 * km**4 + (d2 + d4) * km**2 * kn**2 + d3 * kn**4
                f = np.sqrt(stiff / (density * thick)) / (2 * np.pi)
                if not 620.0 < f < max_freq:  # below: the entered modes
                    continue
                at_feet = [np.sin(km * x) * np.sin(kn * y) for x, y in feet]
                bass = bar * at_feet[0] if is_top else 0.0
                treble = post * at_feet[1]    # the back moves through the post
                k_air = 2 * np.pi * f / AIR_SOUND_SPEED
                weight = (_sin_integral(m, a, k_air * np.sin(np.radians(20)))
                          * _sin_integral(n, b, k_air * np.sin(np.radians(25))))
                area = np.abs(weight) * (1.0 if weight.real >= 0 else -1.0)
                add(f, q_factor(f), modal_mass, bass, treble, area if is_top else 0.5 * area)
    order = np.argsort(freq)
    return ModalBody(*(np.asarray(x, dtype=float)[order]
                       for x in (freq, q, mass, ports, rad)))


def rigid_body(string_count):
    """Effectively immovable bridge, for isolated-string tests."""
    return ModalBody(np.array([1000.0]), np.array([10.0]), np.array([1e12]),
                     np.ones((1, 2 * string_count)), np.zeros(1))
