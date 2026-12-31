"""What makes a musician different from the next one: instrument, habits, and slow or small deviations while playing.

Everything comes from the seed of the ensemble, the section and the rank, so a player does not change when others are
added, nor with the order of the computation.
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass, replace

import numpy as np

from .definition import PROFILES, Profile

# Standard deviations between players, for an amount of 1. docs/ALGORITHMS.md, "Ensembles", says what they rest on.
ONSET = 0.018                    # s, of an attack around the beat of the ensemble
HABIT, WANDER = 0.35, 0.75       # shares of this spread: always early or late; from note to note, with a memory
PITCH_HABIT, PITCH_DRIFT, PITCH_NOTE = 2.5, 3.0, 4.0            # cents
DRIFT_TIME = 4.0                 # s, memory of the drifts of the pitch and of the level
LEVEL_HABIT, LEVEL_DRIFT = 0.10, 0.08                           # relative
FORCE, SPEED, PLACE = 0.06, 0.05, 0.05                          # relative: bow
VIBRATO_DEPTH, VIBRATO_RATE = 0.22, 0.05                        # relative: 0.05 is about 0.3 Hz
OPEN_STRING = 1.5                # cents, tuning of the open strings
MODES, MODE, RADIATION = 0.012, 0.012, 0.12                     # relative: all the modes of a body, each one, its sound
LIMIT = 2.2                      # standard deviations, never more
KEPT = 0.6                       # share of the time between two attacks that is always left


def _normal(rng, size=None):
    return np.clip(rng.standard_normal(size), -LIMIT, LIMIT)


@dataclass(frozen=True)
class Traits:
    """One player, for one ensemble."""
    seed: tuple
    amount: float
    onset: float                 # s
    tuning: float                # factor
    level: float
    late: float                  # standard deviations
    sharp: float                 # cents

    def stream(self, name):
        """Random numbers for one use only: another use never changes them."""
        return np.random.default_rng((*self.seed, zlib.crc32(name.encode())))


def make(style, ensemble, section, rank, seed):
    """(style of this player on this instrument, `Traits`)."""
    who = section.musician(rank)
    traits, gesture = born((seed, zlib.crc32(section.id.encode()), rank), ensemble.amount, ensemble.synchronization, PROFILES[who.profile])
    return equip(style, traits, gesture, PROFILES[who.profile]), replace(traits, level=traits.level * 10 ** (who.level_db / 20))


def born(key, x, synchronization=0.0, profile=Profile()):
    """(`Traits`, what `equip` needs) of the player that this key names. x: 0 to 2, 1 is usual."""
    traits = Traits(key, x, x * (1 - synchronization) * profile.timing * ONSET, x * profile.tuning, 1.0, 0.0, 0.0)
    late, sharp, level, *gesture = _normal(traits.stream("traits"), 9)
    return replace(traits, late=HABIT * late, sharp=traits.tuning * PITCH_HABIT * sharp, level=profile.level * (1 + x * LEVEL_HABIT * level)), gesture


def equip(style, traits, gesture, profile=Profile()):
    """The style of this player, with an instrument of their own."""
    force, speed, place, depth, rate, size = gesture
    x, p, rng = traits.amount, style.player, traits.stream("instrument")
    detuned = 2 ** (x * OPEN_STRING * _normal(rng, len(p.strings)) / 1200)
    count = len(p.body.freq)
    freq = p.body.freq * np.exp(x * (MODES * size + MODE * _normal(rng, count)))
    loud = np.exp(x * RADIATION * _normal(rng, count))
    body = replace(p.body, freq=freq, radiation=p.body.radiation * loud,
                   quadrature=None if p.body.quadrature is None else p.body.quadrature * loud)
    distance = np.broadcast_to(p.distance, len(p.open)) * profile.place * (1 + x * PLACE * place)
    player = replace(
        p, strings=tuple(replace(s, f0=s.f0 * d) for s, d in zip(p.strings, detuned.tolist())), body=body,
        force=tuple(f * (1 + x * FORCE * force) for f in p.force), distance=tuple(distance.tolist()),
        speed=p.speed * (1 + x * SPEED * speed), vibrato_cents=p.vibrato_cents * profile.vibrato * np.exp(x * VIBRATO_DEPTH * depth),
        vibrato_rate=p.vibrato_rate * profile.vibrato_rate * (1 + x * VIBRATO_RATE * rate))
    return replace(style, player=player)


def wander(rng, times, memory):
    """Correlated values of standard deviation 1 at increasing times; `memory`: s until two values are almost strangers."""
    out, noise = np.zeros(len(times)), _normal(rng, len(times))
    for k in range(len(times)):
        keep = np.exp(-(times[k] - times[k - 1]) / memory) if k else 0.0
        out[k] = keep * (out[k - 1] if k else 0.0) + np.sqrt(1 - keep * keep) * noise[k]
    return out


def offsets(traits, onsets):
    """s, early or late, for each attack. The order and most of the length of the notes are kept."""
    onsets = np.asarray(onsets, dtype=float)
    rng = traits.stream("timing")
    small = np.sqrt(1 - HABIT**2 - WANDER**2) * _normal(rng, len(onsets))
    out = traits.onset * np.clip(traits.late + WANDER * wander(rng, onsets, 1.5) + small, -LIMIT, LIMIT)
    for k in range(1, len(out)):
        slack = (1 - KEPT) * (onsets[k] - onsets[k - 1])
        out[k] = np.clip(out[k], out[k - 1] - slack, out[k - 1] + slack)
    return out


def play_as(traits, notes, fixes, open_notes):
    """Moves notes that have a schedule to where this player puts them; the cents of the finger for each."""
    onsets = np.array(sorted({n.start for n in notes}))
    late = offsets(traits, onsets)
    starts = np.array([n.start for n in notes])
    order = np.argsort(starts, kind="stable")
    drift, louder = np.zeros(len(notes)), np.zeros(len(notes))
    drift[order] = wander(traits.stream("pitch"), starts[order], DRIFT_TIME)
    louder[order] = wander(traits.stream("level"), starts[order], DRIFT_TIME)
    own = _normal(traits.stream("finger"), len(notes))
    cents = np.array(fixes, dtype=float)
    for i, n in enumerate(notes):
        if n.pitch != open_notes[n.string]:
            cents[i] += traits.sharp + traits.tuning * (PITCH_DRIFT * drift[i] + PITCH_NOTE * own[i])
        n.level *= traits.level * (1 + traits.amount * LEVEL_DRIFT * louder[i])
        n.start, n.end, n.release = (t + float(np.interp(t, onsets, late)) for t in (n.start, n.end, n.release))
        n.bends = [(t + float(np.interp(t, onsets, late)), x) for t, x in n.bends]
    return cents
