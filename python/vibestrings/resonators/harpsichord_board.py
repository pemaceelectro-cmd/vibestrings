"""Soundboard of a harpsichord: a thin plate that carries two bridges, seen as a plate clamped at its edges.

Published: 36 modes below 600 Hz (Fletcher and Beebe). The mobility at the
bridges follows the decay of recorded notes, and `TRIM` their balance (docs/ALGORITHMS.md). The place of the
bridges is assumed. No impulse response is used.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .modal_body import ModalBody, Soundboard, _changed, _clamped, _heard, _kept, piano_board_modes, piano_body

WIDTH, LENGTH = 0.85, 1.75                                    # m
# Bridge of the 8-foot, then of the 4-foot: keys, share of the width, share of the length from the treble end.
BRIDGES = {8: ((1, 8, 20, 32, 44, 61), (0.50, 0.46, 0.40, 0.45, 0.60, 0.78), (0.86, 0.80, 0.60, 0.38, 0.22, 0.12)),
           4: ((1, 8, 20, 32, 44, 61), (0.44, 0.42, 0.42, 0.50, 0.63, 0.80), (0.56, 0.48, 0.33, 0.21, 0.13, 0.08))}
MOBILITY = ((60, 3.0e-3), (150, 6.5e-3), (300, 6.5e-3), (600, 4.0e-3), (1200, 2.5e-3), (2500, 3.0e-3), (9000, 3.0e-3))   # Hz, s/kg
LOSS = ((60, 0.035), (300, 0.030), (1000, 0.022), (9000, 0.020))
TRIM = ((50, -8), (75, -8), (100, -2), (180, -4), (560, -4), (800, -2), (1500, -1), (3000, 0), (9000, 1))                                   # Hz, dB
MICROPHONES = ((0.20, 0.60, 1.0), (0.65, 0.60, 1.0))          # m, above the board, under the open lid: assumed


@dataclass(frozen=True)
class HarpsichordBoard(Soundboard):
    """Same description as the soundboard of a piano, with the bridges of a harpsichord."""
    width: float = WIDTH
    length: float = LENGTH
    wave: float = WIDTH * LENGTH / (2 * 0.086)                # m^2/s: 36 modes below 600 Hz
    mobility: tuple = MOBILITY
    loss: tuple = LOSS
    trim: tuple = TRIM
    microphones: tuple = MICROPHONES
    max_freq: float = 10000.0


@lru_cache(maxsize=8)
def _board(spec, places):
    a, b = spec.width, spec.length
    x, y = np.array([[np.interp(key, BRIDGES[feet][0], line) for line in BRIDGES[feet][1:]] for key, feet in places]).T
    grid = 64
    gx, gy = (np.arange(grid) + 0.5) / grid, (np.arange(grid) + 0.5) / grid
    distance = [np.sqrt((a * gx[:, None] - mx) ** 2 + (b * gy[None, :] - my) ** 2 + mz**2) for mx, my, mz in spec.microphones]
    names, freq, sound, shape = [], [], [], []
    for m in range(1, 60):
        for n in range(1, 90):
            f = np.pi / 2 * spec.wave * (((m + 0.45) / a) ** 2 + ((n + 0.45) / b) ** 2)
            if not _kept(spec.edits, ("board", m, n), f <= spec.max_freq):
                continue
            names.append(("board", m, n))
            f = _changed(spec.edits, names[-1], (f,))[0]
            freq.append(f)
            sound.append(_heard(np.outer(_clamped(m, gx), _clamped(n, gy)) * (a * b / grid**2), distance, f))
            shape.append(_clamped(m, x) * _clamped(n, y))
    freq = np.array(freq)
    at = np.log(np.maximum(freq, 1.0))

    def curve(points, values=lambda v: v):
        return np.interp(at, np.log([p[0] for p in points]), values([p[1] for p in points]))

    density = a * b / (2 * spec.wave)
    q, mass = 1 / curve(spec.loss), density / (4 * np.exp(curve(spec.mobility, np.log)))
    left, right = np.array(sound).T * 10 ** (curve(spec.trim) / 20)
    for i, name in enumerate(names):
        for key, (_, own_q, own_mass, radiation) in spec.edits:
            if key == name:
                scale = radiation / max(abs(left[i] + right[i]) / 2, 1e-30)
                q[i], mass[i], left[i], right[i] = own_q, own_mass, left[i] * scale, right[i] * scale
    ports = np.zeros((len(freq), 2 * len(places)))
    ports[:, 0::2] = np.array(shape)
    middle, side = 0.5 * (left + right), 0.5 * (left - right)
    return names, ModalBody(freq, q, mass, ports, middle.real, -middle.imag, np.array([side.real, -side.imag]))


def harpsichord_body(spec, places):
    """The board under one string per entry of `places`: (key from 1 to 61, 8 or 4 feet)."""
    return _board(spec, tuple(places))[1]


def board_body(spec, keys):
    """The soundboard of a keyboard instrument under these keys, on the bridge of the 8-foot for a harpsichord."""
    if isinstance(spec, HarpsichordBoard):
        return harpsichord_body(spec, [(k, 8) for k in keys])
    return piano_body(spec, keys)


def board_modes(spec):
    """(keys, array [mode, (freq, Q, mass, radiation)]) of a soundboard; no string is needed."""
    if not isinstance(spec, HarpsichordBoard):
        return piano_board_modes(spec)
    names, body = _board(spec, ((40, 8),))
    return names, np.array([body.freq, body.q_factor, body.mass, np.hypot(body.radiation, body.quadrature)]).T
