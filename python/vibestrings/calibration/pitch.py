"""Measurements on rendered signals: partial frequency and decay."""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.signal.windows import blackmanharris

from ..instruments.simulator import reflection


def cents(measured, target):
    return 1200.0 * np.log2(measured / target)


def partial_frequency(x, fs, guess, span_cents=60.0):
    """Frequency of the spectral peak near `guess` (maximum of a windowed DFT)."""
    y = x * blackmanharris(len(x), sym=False)
    t = np.arange(len(x)) / fs
    span = 2 ** (span_cents / 1200)
    size = 2 * len(x)
    freqs = np.fft.rfftfreq(size, 1 / fs)
    inside = np.flatnonzero((freqs >= guess / span) & (freqs <= guess * span))
    step = freqs[1]
    if len(inside):
        spectrum = np.abs(np.fft.rfft(y, size)[inside])
        centre = freqs[inside[int(np.argmax(spectrum))]]
    else:
        centre, step = guess, guess * (span - 1)

    def power(f):
        return -abs(np.dot(y, np.exp(-2j * np.pi * f * t)))

    return minimize_scalar(power, bounds=(centre - step, centre + step), method="bounded",
                           options={"xatol": 1e-7 * guess}).x


def unison_offsets(strings, groups, body, fs, partials=5, first_fast=None):
    """Offsets (cents), per string, that put strings struck together in tune on average.

    `PreparedStrings` puts the fundamental of each string alone in tune. Strings that move
    together push the bridge together, which pulls them more, and each partial by another
    amount. The mean of the first partials is put in tune. groups: string numbers.
    first_fast: first string computed at 2 fs, see `PreparedStrings`.
    """
    offsets = np.zeros(len(strings))
    k = np.arange(1, partials + 1)

    def shift(y, f, rate):
        return 1200 / np.log(2) * np.angle(reflection(y, f, rate)) / (2 * np.pi * k)

    for group in groups:
        for i in group:
            s = strings[i]
            rate = 2 * fs if first_fast is not None and i >= first_fast else None
            f = s.partial_frequency(k)
            f = np.where(f < 0.4 * fs, f, s.f0)
            own = body.admittance(f, fs, 2 * i, 2 * i) * s.impedance
            all_ = sum(body.admittance(f, fs, 2 * i, 2 * j) * strings[j].impedance
                       for j in group)
            offsets[i] = shift(own, f, rate)[0] - np.mean(shift(all_, f, rate)[f == s.partial_frequency(k)])
    return offsets


def decay_rate(x, fs, freq, start, stop, width=0.15):
    """Amplitude decay rate (1/s) of one partial by log-linear regression."""
    n = int(width * fs)
    win = np.hanning(n)
    times = np.linspace(start, stop - width, 12)
    level = []
    for t0 in times:
        i = int(t0 * fs)
        t = np.arange(i, i + n) / fs
        level.append(np.log(abs(np.dot(x[i:i + n] * win, np.exp(-2j * np.pi * freq * t)))))
    return -np.polyfit(times, level, 1)[0]


def period_cents(x, fs, target, span=60, periods=12):
    """Offset in cents of a periodic sound from `target`, and how periodic it is (0 to 1).

    Normalised autocorrelation, averaged over several periods. For bowed notes, even short
    ones or with a weak fundamental; with vibrato, it gives about the mean pitch.
    """
    count, size = len(x), 1 << int(np.ceil(np.log2(2 * len(x))))
    power = np.abs(np.fft.rfft(x, size)) ** 2
    r = 4 * np.fft.irfft(power, 4 * size)                  # four points per sample
    energy = np.concatenate([[0.0], np.cumsum(x * x)])
    c = np.arange(-span, span + 1.0)
    most = max(1, min(periods, int(0.35 * count * target / fs)))
    lag = np.arange(1, most + 1)[:, None] * fs / (target * 2 ** (c / 1200))
    whole = lag.astype(int)
    if whole.max() + 2 >= count:
        raise ValueError("sound shorter than one period")
    overlap = np.sqrt(energy[count - whole] * (energy[count] - energy[whole])) + 1e-30
    score = np.mean(np.interp(lag * 4, np.arange(4 * count), r[:4 * count]) / overlap, axis=0)
    best = int(np.argmax(score))
    return float(c[best]), float(score[best])


def heard_cents(x, fs, partials, span=45.0):
    """Offset in cents of a note as it is heard: the mean of its partials, each with the weight of its amplitude.

    A string that shares its energy with the body has partials that are not all moved alike: near a resonance, the
    fundamental alone goes sharp or flat. partials: where they should be, Hz, the stretch of a stiff string included.
    """
    partials = [f for f in np.atleast_1d(partials) if f < 0.42 * fs]
    window, t = blackmanharris(len(x), sym=False), np.arange(len(x)) / fs
    found = np.array([partial_frequency(x, fs, f, span) for f in partials])
    size = np.abs(np.exp(-2j * np.pi * found[:, None] * t) @ (x * window))
    return float(np.sum(size * cents(found, np.array(partials))) / max(np.sum(size), 1e-300))
