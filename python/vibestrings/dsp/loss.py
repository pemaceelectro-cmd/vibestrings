"""Loop loss filter: linear-phase FIR designed under a passivity constraint."""
from __future__ import annotations

import numpy as np
from scipy.optimize import linprog


def design(freqs, gains, chain_gain, fs, half_order):
    """Minimax-relative fit of round-trip gains, with 0 <= H <= 1.

    H itself is bounded, not only H*chain: tension variation moves the fractional
    delay, so the damping of the interpolator at rest cannot be relied upon.

    freqs, gains  : target round-trip magnitude at given frequencies
    chain_gain(w) : magnitude of the other loop filters (Lagrange), <= 1
    Returns 2*half_order+1 symmetric taps (group delay = half_order).
    """
    k = np.arange(half_order + 1)
    w = 2 * np.pi * np.asarray(freqs) / fs
    # Where the interpolator alone already damps more than the target, no passive
    # H can compensate: aim at H = 1 there so that other partials stay accurate.
    g = np.minimum(np.asarray(gains), chain_gain(w) * (1.0 - 1e-6))
    basis = np.cos(np.outer(w, k)) * chain_gain(w)[:, None]
    scale = 1.0 / np.maximum(1.0 - g, 1e-6)  # relative error on decay rate
    fine = np.linspace(0, np.pi, 65536)
    grid = np.linspace(0, np.pi, 512)
    margin = 2e-7
    n = half_order + 1
    # Exchange: add the points where the last solution leaves [0, 1] and solve
    # again. Rescaling a violation away instead would over-damp every partial.
    for _ in range(12):
        gb = np.cos(np.outer(grid, k))
        a_ub = np.vstack([
            np.c_[basis * scale[:, None], -np.ones(len(w))],
            np.c_[-basis * scale[:, None], -np.ones(len(w))],
            np.c_[gb, np.zeros(len(grid))],
            np.c_[-gb, np.zeros(len(grid))],
        ])
        b_ub = np.r_[g * scale, -g * scale, np.full(len(grid), 1 - margin),
                     np.zeros(len(grid))]
        c = np.r_[np.zeros(n), 1.0]
        res = linprog(c, A_ub=a_ub, b_ub=b_ub,
                      bounds=[(None, None)] * n + [(0, None)], method="highs")
        if not res.success:
            raise RuntimeError(f"loss filter design failed: {res.message}")
        coef = res.x[:-1]
        h = np.cos(np.outer(fine, k)) @ coef
        peak = np.max(np.abs(h))
        inner = np.r_[True, h[1:] >= h[:-1]] & np.r_[h[:-1] >= h[1:], True]
        dips = np.r_[True, h[1:] <= h[:-1]] & np.r_[h[:-1] <= h[1:], True]
        new = fine[(inner & (h > 1 - margin / 2)) | (dips & (h < -margin))]
        if len(new) == 0:
            break
        grid = np.union1d(grid, new)
    taps = np.r_[coef[:0:-1] / 2, coef[0], coef[1:] / 2]
    # What is left is of the order of the solver tolerance.
    return taps / max(1.0, peak * (1 + 1e-7)), float(res.x[-1])
