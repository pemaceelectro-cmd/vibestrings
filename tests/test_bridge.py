"""Bridge of the violin family: mass, two springs, mute."""
from dataclasses import replace

import numpy as np
import pytest

from vibestrings.resonators import modal_body as mb

BODIES = [(mb.VIOLIN, mb.violin_like_body), (mb.VIOLA, mb.viola_like_body),
          (mb.CELLO, mb.cello_like_body), (mb.CONTRABASS, mb.contrabass_like_body)]
FS = 96000
NAMES = ["violin", "viola", "cello", "bass"]


def hill(body, port, low, high):
    """Centre (Hz) of the admittance on a port, between two frequencies."""
    f = np.geomspace(low, high, 6000)
    y = np.abs(body.admittance(f, FS, port, port)) ** 2
    return np.exp(np.sum(np.log(f) * y) / np.sum(y))


def test_violin_resonances_with_the_feet_clamped():
    """Rocking 3.1 kHz (2.6 to 3.6 measured, Bissinger), 4.3e-7 kg m2 and 6 kHz (Woodhouse)."""
    b = mb.VIOLIN.bridge
    assert b.rocking_frequency == pytest.approx(3100)
    assert b.bouncing_frequency == pytest.approx(6000)
    assert b.rocking_mass * b.waist**2 == pytest.approx(4.3e-7, rel=0.02)


def test_mass_and_stiffness_move_both_resonances():
    b = mb.CELLO.bridge
    for name in ("rocking_frequency", "bouncing_frequency"):
        rest = getattr(b, name)
        assert getattr(b.changed(mass=2.0), name) == pytest.approx(rest / 2**0.5)
        assert getattr(b.changed(stiffness=2.0), name) == pytest.approx(rest * 2**0.5)
        assert getattr(b.changed(mute=0.01), name) < rest
    with pytest.raises(ValueError):
        b.changed(mass=0.0)


@pytest.mark.parametrize("spec,make", BODIES, ids=NAMES)
def test_entered_resonances_are_kept_with_the_usual_bridge(spec, make):
    got, wanted = make(4).freq, [m[0] for m in spec.signature]
    for f in wanted:
        assert np.min(np.abs(got - f)) < 0.002 * f


@pytest.mark.parametrize("spec,make", BODIES, ids=NAMES)
@pytest.mark.parametrize("change", [{}, {"mass": 0.3, "stiffness": 4.0}, {"mass": 3.0, "stiffness": 0.3},
                                    {"mute": 0.02}, {"stiffness": 1e4}])
def test_every_bridge_is_passive(spec, make, change):
    body = make(4, bridge=spec.bridge.changed(**change))
    f = np.geomspace(30, 40000, 6000)
    assert np.all(body.q_factor > 0.5) and np.all(np.isfinite(body.ports))
    for port in range(8):
        assert np.min(body.admittance(f, FS, port, port).real) > 0


def test_violin_shows_both_resonances_on_the_instrument():
    spec = mb.VIOLIN
    usual, rigid = mb.violin_like_body(4), mb.violin_like_body(4, bridge=spec.bridge.changed(stiffness=1e4))
    f = np.geomspace(1500, 8000, 4000)
    for port, low, high in ((3, 2000, 3300), (2, 4500, 6500)):
        band = (f > low) & (f < high)
        a, b = (np.mean(np.abs(x.admittance(f[band], FS, port, port)) ** 2) for x in (usual, rigid))
        assert a > 2 * b
    softer = mb.violin_like_body(4, bridge=spec.bridge.changed(stiffness=0.6))
    assert hill(softer, 3, 1500, 4500) < 0.9 * hill(usual, 3, 1500, 4500)
    assert hill(softer, 2, 3800, 8000) < 0.95 * hill(usual, 2, 3800, 8000)


def test_a_mute_takes_the_treble_away_and_keeps_the_bass():
    def level(body, low, high):
        f = np.geomspace(low, high, 3000)
        return 10 * np.log10(np.mean(np.abs(mb.radiated(body, f, 3)) ** 2))

    open_, muted = mb.violin_like_body(4), mb.violin_like_body(4, bridge=mb.VIOLIN.bridge.changed(mute=0.005))
    assert level(muted, 2000, 7000) < level(open_, 2000, 7000) - 8
    assert abs(level(muted, 200, 500) - level(open_, 200, 500)) < 3


def test_the_bridge_can_be_edited_field_by_field():
    b = replace(mb.VIOLIN.bridge, bouncing_stiffness=4 * mb.VIOLIN.bridge.bouncing_stiffness)
    assert b.bouncing_frequency == pytest.approx(12000)
    assert b.rocking_frequency == pytest.approx(3100)
