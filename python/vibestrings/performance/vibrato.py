"""Vibrato of a real hand: no cycle has quite the rate or the depth of the one before.

The habits of each instrument were set so that the finished pitch curves, analysed like recorded notes,
spread as much as these: docs/ALGORITHMS.md, "Vibrato".
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import slur

STEP = 0.008               # s, between two points of the pitch curve
DRIFT_STEP = 0.35          # s, between the turning points of the slow wandering
NOTE_SPREAD = 0.15         # of the mean depth from note to note, assumed


@dataclass(frozen=True)
class Habit:
    """How irregular a hand is."""
    rate_spread: float     # relative standard deviation of the rate of a cycle, independent of the others
    depth_spread: float    # the same for its depth
    drift: float           # cents, slow wandering of the pitch
    depth_memory: float = 0.65     # correlation of the depths of two cycles that follow each other
    second: float = 0.10   # second harmonic of the movement: it is not quite a sine


VIOLIN = Habit(0.064, 0.285, 3.9)
VIOLA = Habit(0.050, 0.220, 3.3)
CELLO = Habit(0.072, 0.210, 4.3)
BASS = Habit(0.076, 0.350, 4.7)
FRETTED = Habit(0.058, 0.260, 0.0, 0.2, 0.0)      # the fret holds the pitch between two swings


def _swing(times, rate, rng, habit, life):
    """(size, wave, drift): size of the cycle at each time, its shape between about -1 and 1, and cents."""
    times = np.asarray(times, dtype=float)
    if len(times) == 0:
        return times, times, times
    count = int(np.ceil(times[-1] * rate * 1.5)) + 6
    rates = rate * np.exp(life * habit.rate_spread * np.clip(rng.standard_normal(count), -2.5, 2.5))
    starts = np.r_[0.0, np.cumsum(1.0 / rates)]
    phase = 2 * np.pi * np.interp(times, starts, np.arange(count + 1))
    noise, depth = rng.standard_normal(count + 1), np.empty(count + 1)
    depth[0] = noise[0]
    for k in range(1, count + 1):
        depth[k] = habit.depth_memory * depth[k - 1] + np.sqrt(1 - habit.depth_memory**2) * noise[k]
    size = np.exp(np.interp(times, starts, life * habit.depth_spread * np.clip(depth, -2.0, 2.0)))
    shape = np.sin(phase) + life * habit.second * np.sin(2 * phase + rng.uniform(0, 2 * np.pi))
    # The pitch wanders between random points, with no corner.
    knots = life * habit.drift * np.clip(rng.standard_normal(int(times[-1] / DRIFT_STEP) + 3), -2, 2)
    knots[0] = 0.0
    x = times / DRIFT_STEP
    k = x.astype(int)
    drift = knots[k] + (knots[k + 1] - knots[k]) * 0.5 * (1 - np.cos(np.pi * (x - k)))
    return size, shape, drift


def wave(times, rate, rng, habit=VIOLIN, life=1.0):
    """(swing, drift) at the given times, in s from the start of the vibrato.

    swing: about -1 to 1, times the depth; drift in cents. life: 0 is a perfect sine, 1 a real hand.
    """
    size, shape, drift = _swing(times, rate, rng, habit, life)
    return size * shape, drift


def grow(times, rng, delay=0.076, rise=0.25, life=1.0):
    """Share of the depth reached at each time; the hand starts more or less early, more or less fast."""
    delay = delay * rng.uniform(1 - 0.6 * life, 1 + life)
    rise = rise * rng.uniform(1 - 0.3 * life, 1 + 0.5 * life)
    return np.clip((np.asarray(times, dtype=float) - delay) / rise, 0, 1)


def curve(times, depth, rate, rng, habit=VIOLIN, life=1.0, below=0.35, upward=False, delay=0.076, rise=0.25):
    """Cents to add to the note at the given times.

    depth: cents each way, around a centre `below` depths under the note. upward: the finger pushes the string
    aside behind a fret, so the pitch only rises, by twice the depth, and comes back to the note.
    """
    depth = depth * np.exp(life * NOTE_SPREAD * rng.standard_normal())
    size, shape, drift = _swing(times, rate, rng, habit, life)
    share = grow(times, rng, delay, rise, life)
    if upward:
        return share * depth * size * np.maximum(0.0, 1.0 + shape)
    return share * (drift - depth * (below + size * shape))


def line(spans, depths, rate, rng, habit=VIOLIN, life=1.0, below=0.35, delay=0.12, rise=0.3):
    """[(times, cents)] for the notes of a slur, whose hand goes on from one to the next: only a part of the movement is lost at each change.

    spans: [(start, end)] of the notes, in s, that follow each other. depths: cents each way, one per note. A note under 0.1 s has no
    vibrato, one over 0.3 s all of it.
    """
    first, out, share = spans[0][0], [], 0.0
    times = np.arange(0.0, spans[-1][1] - first + STEP, STEP)
    size, shape, drift = _swing(times, rate, rng, habit, life)
    for k, ((start, end), depth) in enumerate(zip(spans, depths)):
        if k:
            delay, rise = slur.DELAY, slur.RISE
            share *= rng.uniform(*slur.KEPT)
        here = (times >= start - first) & (times < end - first)
        t = times[here]
        if len(t):
            grown = share + (1 - share) * grow(t - t[0], rng, delay, rise, life)
            much = grown * np.exp(life * NOTE_SPREAD * rng.standard_normal()) * np.clip((end - start - 0.1) / 0.2, 0, 1)
            out.append((first + t, much * (drift[here] * min(1.0, depth) - depth * (below + (size * shape)[here]))))
            share = float(grown[-1])
        else:
            out.append((t, t))
    return out
