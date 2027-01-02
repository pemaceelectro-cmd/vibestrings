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
    """The force of a bowed string falls with frequency, so notes keep more bass than these levels show."""
    body = cello_like_body(4)
    assert band(body, 90, 300) > band(body, 600, 1400) + 1
    assert band(body, 1700, 3000) > band(body, 600, 1400) - 12


def test_cello_has_a_body_and_no_metal():
    """Recorded cellos: as strong from 500 to 1000 Hz as just below, and not lifted from 2500 to 5000 Hz."""
    body = cello_like_body(4)
    assert abs(band(body, 500, 1000) - band(body, 350, 500)) < 6
    assert band(body, 2500, 5000) < band(body, 500, 1000) + 2


def test_the_hair_of_the_preset_reaches_the_bow():
    """Rougher hair puts more sound between the partials, the same amount of note."""
    from vibestrings.performance.bowed import Note
    from vibestrings.presets import instruments
    from vibestrings.presets.library import Library

    library = Library()
    doc = library.load("instrument", "cello")
    player = instruments.build(doc, *library.parts(doc)).bowed.player
    assert player.hair_roughness == doc["parameters"]["bow"]["hair_roughness"] > 0.03
    between = []
    for p in (replace(player, hair_roughness=0.03), player):
        events, end = p.bow_phrase([Note(50, 1.2, vibrato=0.0)], 1.0)
        x = p.play(events, end)[int(0.5 * FS):int(1.1 * FS)]
        power = np.abs(np.fft.rfft(x * np.blackman(len(x)))) ** 2
        order = np.fft.rfftfreq(len(x), 1 / FS) / 146.8
        away = np.abs(order - np.round(order))
        middle = (order > 8) & (order < 25)
        between.append(10 * np.log10(power[middle & (away > 0.35)].sum() / power[middle].sum()))
    assert between[1] > between[0] + 4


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


@pytest.mark.parametrize("make", [violin_like_body, viola_like_body, cello_like_body, contrabass_like_body])
def test_high_modes_are_damped_like_wood(make):
    """Left to grow, the Q of the plates reaches 80 to 140 near 5 kHz: narrow peaks that ring like metal."""
    body = make(4)
    high = (body.freq > 4500) & (body.freq < 12000)
    assert high.sum() > 30
    assert np.median(body.q_factor[high]) < 30


@pytest.mark.parametrize("make", [viola_like_body, cello_like_body])
def test_the_lowest_string_is_not_harder_than_the_others(make):
    """The slope of the bridge gave it up to 10 dB more than the middle strings above 2.5 kHz."""
    body = make(4)
    f = np.geomspace(2800, 5600, 2000)
    level = [10 * np.log10(np.mean(np.abs(radiated(body, f, 2 * s + 1)) ** 2)) for s in range(4)]
    assert level[0] < np.mean(level[1:]) + 4


def test_no_hole_at_the_a_of_the_violin():
    """The low modes have signs: a wrong set cancels the fundamental of one note, which balances by band do not show."""
    body = violin_like_body(4)
    f = 440 * 2 ** (np.arange(-3, 4) / 12)
    for port in range(6):
        level = 20 * np.log10(np.abs(radiated(body, f, port)))
        assert level[3] > np.mean(level) - 6
