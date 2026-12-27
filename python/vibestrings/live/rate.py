"""From the rate of the strings to the one of the audio device, block by block."""
from __future__ import annotations

from math import gcd

import numpy as np
from numba import njit
from scipy.signal import firwin

HALF = 24                # coefficients on each side, at the lower rate: 0.5 ms of delay


@njit(cache=True, nogil=True, fastmath=True)
def _resample(x, bank, first, phase, down, out):
    """first: sample of x under the first coefficient of the first output."""
    up, taps = bank.shape
    for i in range(out.shape[1]):
        for ch in range(out.shape[0]):
            acc = 0.0
            for m in range(taps):
                acc += bank[phase, m] * x[ch, first + m]
            out[ch, i] = acc
        phase += down
        first += phase // up
        phase %= up
    return first, phase


class Resampler:
    """Ask `need` for the number of samples to give, then give them."""

    def __init__(self, channels, fs_in, fs_out):
        a, b = int(round(fs_in)), int(round(fs_out))
        self.up, self.down = b // gcd(a, b), a // gcd(a, b)
        self.same = self.up == self.down
        taps = 2 * int(np.ceil(HALF * max(1.0, a / b)))
        h = firwin(taps * self.up, 0.92 * min(1.0, b / a) / self.up, window=("kaiser", 7.0)) * self.up
        self.bank = np.ascontiguousarray(h.reshape(taps, self.up).T[:, ::-1])
        self.bank /= self.bank.sum(1, keepdims=True)
        self.kept, self.first, self.phase = np.zeros((channels, taps - 1)), 0, 0
        self.delay = 0.0 if self.same else 0.5 * (taps - 1 / self.up) / a        # s

    def need(self, n):
        if self.same:
            return n
        last = self.first + (self.phase + (n - 1) * self.down) // self.up + self.bank.shape[1]
        return max(0, last - self.kept.shape[1])

    def give(self, x, n):
        """n output samples, [channel, sample]."""
        if self.same:
            return x
        x = np.concatenate([self.kept, x], 1)
        out = np.empty((x.shape[0], n))
        first, self.phase = _resample(x, self.bank, self.first, self.phase, self.down, out)
        used = min(first, x.shape[1])
        self.kept, self.first = x[:, used:].copy(), first - used
        return out


__all__ = ["Resampler"]
