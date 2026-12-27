"""Stiffness dispersion by a cascade of second-order allpass sections.

Each section has its own pole pair. The starting point follows the band-splitting
idea of Abel and Smith (2006): the group delay that a pure delay cannot provide is
cut into bands of area 2 pi, one section per band. The poles are then refined by
least squares on the partial frequencies.

Section: (a2 + a1 z^-1 + z^-2) / (1 + a1 z^-1 + a2 z^-2), with
a1 = -2 r cos(theta), a2 = r^2, r < 1.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from scipy.optimize import least_squares

CENTS = 1200.0 / np.log(2.0)
OVERLAP = 0.85       # group delay at a band edge relative to its peak
R_MAX = 0.9995


def phase_lag(sections, w) -> np.ndarray:
    """Total phase lag (rad), continuous from 0 at w = 0. sections: [m, 2]."""
    w = np.asarray(w, dtype=float)
    lag = np.zeros_like(w)
    for a1, a2 in np.reshape(sections, (-1, 2)):
        r = np.sqrt(a2)
        lag += _pair_lag(r, np.arccos(np.clip(-a1 / (2 * r), -1, 1)), w)
    return lag


def _pair_lag(r, theta, w):
    def one(x):
        return x + 2 * np.arctan2(r * np.sin(x), 1 - r * np.cos(x))
    return one(w - theta) + one(w + theta)


def _targets(string, fs, count):
    n = np.arange(1, count + 1, dtype=float)
    return n, 2 * np.pi * string.partial_frequency(n) / fs


def _cents(lag, w, n):
    """Partial frequency error in cents, bulk delay chosen to make n = 1 exact."""
    bulk = (2 * np.pi - lag[0]) / w[0]
    return CENTS * (2 * np.pi * n - bulk * w - lag) / (2 * np.pi * n), bulk


def _initial_poles(string, fs, n, w, count):
    edge = w[-1]
    grid = np.linspace(0, edge, 4000)
    phase = 2 * np.pi * string.partial_number(grid * fs / (2 * np.pi))
    phase[0] = 0.0
    bulk = (phase[-1] - 2 * np.pi * count) / edge
    area = np.maximum.accumulate(phase - bulk * grid)
    edges = np.interp(2 * np.pi * np.arange(count + 1), area, grid)
    theta = (edges[1:] + edges[:-1]) / 2
    half = np.maximum((edges[1:] - edges[:-1]) / 2, 1e-4)
    eta = (1 - OVERLAP * np.cos(half)) / (1 - OVERLAP)
    return np.minimum(eta - np.sqrt(eta * eta - 1), 0.999), theta


def _fit(string, fs, n, w, count, fixed_delay):
    r0, t0 = _initial_poles(string, fs, n, w, count)

    def unpack(x):
        return R_MAX / (1 + np.exp(-x[:count])), np.pi / (1 + np.exp(-x[count:]))

    def lag_of(r, t):
        return np.sum(_pair_lag(r[:, None], t[:, None], w[None, :]), axis=0)

    def residual(x):
        cents, bulk = _cents(lag_of(*unpack(x)), w, n)
        return np.r_[cents, 10.0 * max(0.0, fixed_delay + 0.5 - bulk)]

    p, q = r0 / R_MAX, t0 / np.pi
    x0 = np.r_[np.log(p / (1 - p)), np.log(q / (1 - q))]
    x = least_squares(residual, x0, method="trf", max_nfev=40).x
    r, t = unpack(x)
    order = np.argsort(t)
    r, t = r[order], t[order]
    cents, bulk = _cents(lag_of(r, t), w, n)
    return np.c_[-2 * r * np.cos(t), r * r], cents, bulk


@lru_cache(maxsize=1024)         # the arrays it returns are not to be changed
def design(string, fs, fixed_delay, max_sections=24, max_partials=60, fmax=9000.0,
           tolerance=1.0):
    """Return (sections [m, 2], error in cents of each partial).

    Uses the fewest sections whose worst error is below `tolerance` cents.
    """
    count = int(min(max_partials, max(2, string.partial_number(min(fmax, 0.4 * fs)))))
    n, w = _targets(string, fs, count)
    cents, _ = _cents(np.zeros_like(w), w, n)
    best = (np.zeros((0, 2)), cents)
    # Lower bound on the section count: area the pure delay cannot cover.
    f = w[-1] * fs / (2 * np.pi)
    slope = (string.partial_number(f * 1.001) - string.partial_number(f * 0.999)) / (0.002 * f)
    m = max(1, int(np.floor(0.6 * (n[-1] - f * slope))))
    while np.max(np.abs(best[1])) > tolerance and m <= max_sections:
        sections, cents, bulk = _fit(string, fs, n, w, m, fixed_delay)
        if bulk >= fixed_delay and np.max(np.abs(cents)) < np.max(np.abs(best[1])):
            best = (sections, cents)
        m += 1 if m < 6 else 2
    return best
