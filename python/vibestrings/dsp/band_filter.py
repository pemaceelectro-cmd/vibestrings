"""Cascade of seven biquads (octave bands) fitted to a gain curve in dB.

Simplified from VibeReverb (src/dsp/AttenuationEq.cpp, Biquad.h; GPL v3): low shelf,
five peaks, high shelf and a broadband gain, found by least squares on the measured
interaction between bands (after Valimaki and Liski 2017). VibeReverb uses 12 bands.
Shelf and peak formulas: R. Bristow-Johnson, Audio EQ Cookbook.
"""
from __future__ import annotations

import numpy as np

BANDS = np.array([125.0, 250.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0])
SECTIONS = len(BANDS)
# Band centres, then midpoints, then two points beyond each end.
_POINTS = np.r_[BANDS, np.sqrt(BANDS[1:] * BANDS[:-1]), BANDS[0] / np.array([1.6, 3.0]),
                BANDS[-1] * np.array([1.4, 2.0])]
_WEIGHTS = np.r_[np.full(SECTIONS, 3.0), np.ones(SECTIONS - 1), np.full(4, 0.5)]
_MAX_LOOP_DB = -0.02


def _section(k, gain_db, fs):
    """Coefficients (b0, b1, b2, a1, a2) of band k."""
    a = 10 ** (gain_db / 40)
    if 0 < k < SECTIONS - 1:
        w = 2 * np.pi * BANDS[k] / fs
        alpha = np.sin(w) * np.sinh(np.log(2) / 2)     # one octave wide
        b = [1 + alpha * a, -2 * np.cos(w), 1 - alpha * a]
        d = [1 + alpha / a, -2 * np.cos(w), 1 - alpha / a]
    else:
        edge = np.sqrt(BANDS[0] * BANDS[1]) if k == 0 else np.sqrt(BANDS[-2] * BANDS[-1])
        w = 2 * np.pi * edge / fs
        c = np.cos(w) if k == 0 else -np.cos(w)        # the high shelf mirrors the low one
        s = np.sqrt(2 * a) * np.sin(w)
        sign = 1 if k == 0 else -1
        b = [a * (a + 1 - (a - 1) * c + s), sign * 2 * a * (a - 1 - (a + 1) * c),
             a * (a + 1 - (a - 1) * c - s)]
        d = [a + 1 + (a - 1) * c + s, sign * -2 * (a - 1 + (a + 1) * c), a + 1 + (a - 1) * c - s]
    return np.array([b[0], b[1], b[2], d[1], d[2]]) / d[0]


def response_db(coef, f, fs):
    """Gain in dB of each section, [section, frequency]."""
    z = np.exp(-2j * np.pi * np.atleast_1d(np.asarray(f, float)) / fs)
    c = np.atleast_2d(coef)
    num = c[:, 0, None] + c[:, 1, None] * z + c[:, 2, None] * z * z
    den = 1 + c[:, 3, None] * z + c[:, 4, None] * z * z
    return 20 * np.log10(np.abs(num / den))


def design(gain_db, fs, limit_loop=False):
    """Fit `gain_db`, given at BANDS. Returns [SECTIONS, 5], gain included in section 0.

    Between bands the curve is interpolated in log frequency; it is flat outside.
    limit_loop: lower the whole curve if needed so that the gain stays below 0 dB at
    every frequency (filters inside a feedback loop).
    """
    if fs < 2.05 * _POINTS[-1]:
        raise ValueError(f"fs={fs:.0f} Hz is too low for the {BANDS[-1]:.0f} Hz band")
    target = np.interp(np.log(_POINTS), np.log(BANDS), np.asarray(gain_db, float))
    gains = np.full(SECTIONS, -1.0)
    for _ in range(4):      # interactions depend on the gains: measure again
        probe = np.where(np.abs(gains) < 0.05, -0.05, gains)
        coef = np.array([_section(k, g, fs) for k, g in enumerate(probe)])
        matrix = np.c_[(response_db(coef, _POINTS, fs) / probe[:, None]).T, np.ones(len(_POINTS))]
        fit = np.linalg.lstsq(matrix * _WEIGHTS[:, None], target * _WEIGHTS, rcond=1e-6)[0]
        gains, offset = fit[:-1], fit[-1]
    coef = np.array([_section(k, g, fs) for k, g in enumerate(gains)])
    if limit_loop:
        grid = np.r_[0.0, np.geomspace(10.0, fs / 2, 400)]
        offset = min(offset, _MAX_LOOP_DB - response_db(coef, grid, fs).sum(axis=0).max())
    coef[0, :3] *= 10 ** (offset / 20)
    return coef
