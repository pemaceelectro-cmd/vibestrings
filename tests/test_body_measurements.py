"""The bridge mobility of the bodies against measured instruments.

Third-octave averages of |velocity/force| at the bridge, in dB re 1 m/s/N, computed once from
published data sets (docs/ALGORITHMS.md, "Bodies against measurements").
"""
import numpy as np
import pytest

from vibestrings.resonators import modal_body as mb

BANDS = np.array([80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000,
                  2500, 3150, 4000, 5000, 6300, 8000.0])
# Medians over about 40 classical and flamenco guitars, across the top, bass side (Mores 2021).
GUITAR = [-29, -23, -40, -28, -19, -25, -33, -36, -33, -36, -36, -36, -37, -38, -40, -41, -45, -46,
          -46, -45, -45]
# Averages over three violins, bowing direction (CNSM data set 2026).
VIOLIN = [None] * 5 + [-32, -31, -23, -21, -32, -30, -24, -27, -25, -21, -19, -21, -22, -25, -28, -30]


def band_levels(body, port):
    out = []
    for centre in BANDS:
        f = np.linspace(centre / 2 ** (1 / 6), centre * 2 ** (1 / 6), 400)
        out.append(10 * np.log10(np.mean(np.abs(body.admittance(f, 48000, port, port)) ** 2)))
    return np.array(out)


@pytest.mark.parametrize("body,port,measured", [
    (mb.guitar_like_body(6), 2, GUITAR), (mb.violin_like_body(4), 1, VIOLIN)],
    ids=["guitar", "violin"])
def test_mobility_follows_measured_instruments(body, port, measured):
    use = np.array([m is not None for m in measured])
    gap = band_levels(body, port)[use] - np.array([m for m in measured if m is not None])
    assert np.sqrt(np.mean(gap**2)) < 4.0
    assert abs(np.mean(gap)) < 2.0


def test_guitar_low_modes_have_the_measured_peaks():
    body = mb.guitar_like_body(6)
    for freq, _, peak, _, _ in mb.GUITAR_MODES[1:3]:     # air and top
        f = np.linspace(0.97 * freq, 1.03 * freq, 400)
        assert np.abs(body.admittance(f, 48000, 5, 5)).max() < 0.1 * peak   # little in-plane motion
        assert np.abs(body.admittance(f, 48000, 4, 4)).max() == pytest.approx(peak, rel=0.15)


def test_guitar_air_mode_cancels_the_sound_far_below_it():
    body = mb.guitar_like_body(6)
    low, air = (np.abs(mb.radiated(body, f, 4))[0] for f in (40.0, 100.0))
    assert low < 0.05 * air


def test_cello_main_mode_level():
    """Conductance in the bowing direction, 0.11 to 0.19 s/kg (Fleischer 2010)."""
    body, f = mb.cello_like_body(4), np.linspace(160, 185, 500)
    peaks = [body.admittance(f, 48000, p, p).real.max() for p in (1, 3, 5, 7)]
    assert 0.09 < np.mean(peaks) < 0.19
