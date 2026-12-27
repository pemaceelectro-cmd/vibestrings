"""Vibrato that goes on for as long as a key is held: `performance.vibrato`, one cycle after the other."""
from __future__ import annotations

import math

import numpy as np

from ..performance.vibrato import DRIFT_STEP, NOTE_SPREAD, Habit


class Sway:
    """One hand on one string. `at` gives the cents, for times that follow each other."""

    def __init__(self, habit: Habit, rate, depth, life=1.0, upward=False, below=0.35, seed=0):
        """rate: Hz. depth: cents each way. upward: behind a fret, the pitch only rises."""
        self.habit, self.rate, self.depth, self.life = habit, rate, depth, life
        self.upward, self.below = upward, below
        self.rng = np.random.default_rng(seed)
        self.start(0.0)

    def start(self, delay=0.12, rise=0.3):
        """A new note: the hand waits, then the movement grows."""
        draw = self.rng.uniform
        self.time, self.phase, self.memory = 0.0, 0.0, self.rng.standard_normal()
        self.delay, self.rise = delay * draw(1 - 0.4 * self.life, 1 + 0.5 * self.life), rise * draw(1 - 0.3 * self.life, 1 + 0.5 * self.life)
        self.size = math.exp(self.life * NOTE_SPREAD * self.rng.standard_normal())
        self.turn = draw(0, 2 * math.pi)
        self.drift = 0.0, 0.0
        self.before = self.now = self._cycle()

    def _cycle(self):
        h, x = self.habit, self.rng.standard_normal()
        self.memory = h.depth_memory * self.memory + math.sqrt(1 - h.depth_memory**2) * x
        self.pace = math.exp(self.life * h.rate_spread * min(2.5, max(-2.5, self.rng.standard_normal())))
        return math.exp(self.life * h.depth_spread * min(2.0, max(-2.0, self.memory)))

    def step(self, seconds, amount=1.0, faster=1.0):
        """Cents after `seconds` more. amount, faster: factors on the depth and the rate, from the controls."""
        h, before = self.habit, self.time
        self.time += seconds
        if int(self.time / DRIFT_STEP) != int(before / DRIFT_STEP):
            self.drift = self.drift[1], self.life * h.drift * min(2.0, max(-2.0, self.rng.standard_normal()))
        self.phase += seconds * self.rate * faster * self.pace
        while self.phase >= 1.0:
            self.phase -= 1.0
            self.before, self.now = self.now, self._cycle()
        size = self.size * (self.before + (self.now - self.before) * self.phase)
        x = 2 * math.pi * self.phase
        shape = math.sin(x) + self.life * h.second * math.sin(2 * x + self.turn)
        share = min(1.0, max(0.0, (self.time - self.delay) / self.rise))
        depth = self.depth * amount
        if self.upward:
            return share * depth * size * max(0.0, 1.0 + shape)
        part = self.time / DRIFT_STEP % 1.0
        drift = self.drift[0] + (self.drift[1] - self.drift[0]) * 0.5 * (1 - math.cos(math.pi * part))
        return share * (drift * min(1.0, amount) - depth * (self.below + size * shape))


__all__ = ["Sway"]
