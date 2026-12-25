"""Odd-order Lagrange fractional delay."""
from __future__ import annotations

import numpy as np

ORDER = 5
D_MIN = (ORDER - 1) / 2.0  # centred range [2, 3] keeps |H| <= 1
TAPS = ORDER + 1


def lagrange(delay: float, order: int = ORDER) -> np.ndarray:
    h = np.ones(order + 1)
    for k in range(order + 1):
        for m in range(order + 1):
            if m != k:
                h[k] *= (delay - m) / (k - m)
    return h


def response(h: np.ndarray, w) -> np.ndarray:
    w = np.atleast_1d(np.asarray(w, dtype=float))
    return np.exp(-1j * np.outer(w, np.arange(len(h)))) @ h
