"""Radiated balance of the violin and cello bodies, and its phase term in the kernel."""
from dataclasses import replace

import numpy as np
import pytest

from vibestrings.exciters.pluck import Pluck
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.resonators.modal_body import (cello_like_body, contrabass_like_body, radiated,
                                                viola_like_body, violin_like_body)
from test_cello import CELLO

FS = 48000


def band(body, low, high):
    """Mean level in dB along the bow, equal weight per octave."""
    f = np.geomspace(low, high, 3000)
    return 10 * np.log10(np.mean(np.abs(radiated(body, f, 3)) ** 2))


def test_violin_low_range_carries_the_sound():
    """Good violins: strong below 800 Hz, weak near 1300 Hz, strong near 2500 Hz (Jansson)."""
    body = violin_like_body(4)
    assert band(body, 250, 800) > band(body, 1100, 1500) + 3
    assert band(body, 2000, 3000) > band(body, 1100, 1500) + 3


def test_cello_keeps_its_bass_and_its_treble():
    body = cello_like_body(4)
    assert band(body, 90, 300) > band(body, 600, 1400) + 3
    assert band(body, 1700, 3000) > band(body, 600, 1400) - 12


def test_contrabass_low_range_carries_the_sound():
    """Recorded notes: strongest around the air and top plate modes, little above 1500 Hz."""
    body = contrabass_like_body(4)
    assert band(body, 60, 130) > band(body, 260, 1500) + 3
    assert band(body, 260, 1500) > band(body, 1700, 3000) + 6


@pytest.mark.parametrize("make,low", [(violin_like_body, 196), (viola_like_body, 131),
                                      (cello_like_body, 80), (contrabass_like_body, 41)])
def test_few_deep_holes(make, low):
    """Under 5 % of the range lies 15 dB below the upper quartile of the octave around it."""
    f = np.geomspace(low, 4000, 4000)
    level = 20 * np.log10(np.abs(radiated(make(4), f, 3)))
    half = int(len(f) / np.log2(4000 / low) / 3)
    around = [np.percentile(level[max(0, i - half):i + half], 75) for i in range(len(f))]
    assert np.mean(level < np.array(around) - 15) < 0.05


def test_radiation_does_not_act_on_the_strings():
    """Only the output changes, and the phase term adds linearly to it."""
    body = cello_like_body(4)
    silent = np.zeros_like(body.radiation)

    def play(b):
        sim = StringSimulator(PreparedStrings(CELLO, FS, b, 0.2))
        return sim.render(9600, [Pluck(0.002, 1, 2.0)])

    full, bridge = play(body)
    direct, bridge_2 = play(replace(body, quadrature=None))
    late, _ = play(replace(body, radiation=silent))
    assert np.array_equal(bridge, bridge_2)
    assert np.max(np.abs(late)) > 0
    assert np.allclose(full, direct + late, atol=1e-9 * np.max(np.abs(full)))


def test_the_air_of_the_bowed_bodies_is_sparse_and_edited_modes_stay():
    from vibestrings.resonators import modal_body as mb

    for spec in (mb.VIOLIN, mb.VIOLA, mb.CELLO, mb.CONTRABASS):
        keys, rows = mb.bowed_plate_modes(spec)
        below, _ = mb.bowed_plate_modes(replace(spec, air_to=0.0))
        assert [k for k, r in zip(keys, rows) if r[0] < spec.max_freq] == below
        high = np.sort(rows[rows[:, 0] >= spec.max_freq, 0])
        assert high[-1] > 0.98 * spec.air_to and 0.6 * mb.AIR_SPACING < np.mean(np.diff(high)) < 1.5 * mb.AIR_SPACING
        all_keys, all_rows = mb.bowed_plate_modes(replace(spec, max_freq=spec.air_to, air_to=0.0))
        removed = [(k, r) for k, r in zip(all_keys, all_rows) if k not in keys][:1]       # none on the violin, whose modes are few
        assert removed or spec is mb.VIOLIN
        for key, row in removed:
            assert key in mb.bowed_plate_modes(replace(spec, edits=((key, tuple(row)),)))[0]
