"""Vibrato of a real hand: no cycle has quite the rate or the depth of the one before.

The spreads were measured on 813 recorded notes of violin, viola and cello (TinySOL, ordinary playing),
cycle by cycle: docs/ALGORITHMS.md, "Vibrato".
"""
from __future__ import annotations

import numpy as np

RATE_SPREAD = 0.052        # relative standard deviation of the rate of a cycle, independent of the others
DEPTH_SPREAD = 0.24        # the same for its depth
DEPTH_MEMORY = 0.65        # correlation of the depths of two cycles that follow each other
DRIFT = 3.5                # cents, slow wandering of the pitch
DRIFT_STEP = 0.35          # s, between its turning points
SECOND = 0.10              # second harmonic of the movement: it is not quite a sine
STEP = 0.008               # s, between two points of the pitch curve


def wave(times, rate, rng, life=1.0):
    """(swing, drift) at the given times, in s from the start of the vibrato.

    swing: about -1 to 1, times the depth; drift in cents. life: 0 is a perfect sine, 1 a real hand.
    """
    times = np.asarray(times, dtype=float)
    if len(times) == 0:
        return times, times
    count = int(np.ceil(times[-1] * rate * 1.5)) + 6
    rates = rate * np.exp(life * RATE_SPREAD * np.clip(rng.standard_normal(count), -2.5, 2.5))
    starts = np.r_[0.0, np.cumsum(1.0 / rates)]
    phase = 2 * np.pi * np.interp(times, starts, np.arange(count + 1))
    noise, depth = np.clip(rng.standard_normal(count + 1), -2.5, 2.5), np.empty(count + 1)
    depth[0] = noise[0]
    for k in range(1, count + 1):
        depth[k] = DEPTH_MEMORY * depth[k - 1] + np.sqrt(1 - DEPTH_MEMORY**2) * noise[k]
    size = np.exp(np.interp(times, starts, life * DEPTH_SPREAD * depth))
    swing = size * (np.sin(phase) + life * SECOND * np.sin(2 * phase + rng.uniform(0, 2 * np.pi)))
    # The pitch wanders between random points, with no corner.
    knots = life * DRIFT * np.clip(rng.standard_normal(int(times[-1] / DRIFT_STEP) + 3), -2, 2)
    knots[0] = 0.0
    x = times / DRIFT_STEP
    k = x.astype(int)
    drift = knots[k] + (knots[k + 1] - knots[k]) * 0.5 * (1 - np.cos(np.pi * (x - k)))
    return swing, drift


def grow(times, rng, delay=0.076, rise=0.25, life=1.0):
    """Share of the depth reached at each time; the hand starts more or less early, more or less fast."""
    delay = delay * rng.uniform(1 - 0.6 * life, 1 + life)
    rise = rise * rng.uniform(1 - 0.3 * life, 1 + 0.5 * life)
    return np.clip((np.asarray(times, dtype=float) - delay) / rise, 0, 1)
