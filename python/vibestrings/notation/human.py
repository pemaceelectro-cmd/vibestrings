"""A light humanization of a staff: small deviations of time, strength, pitch and vibrato around what `interpret` decided.

Each staff has its own player, who is a musician of an ensemble (`ensemble.musician`): habits, deviations, and for the bow an instrument and gestures.
They are drawn from a seed and the number of the staff, so a rendering can be made again; another seed is another player.
"""
from __future__ import annotations

import numpy as np

from ..ensemble.musician import DRIFT_TIME, LIMIT, PITCH_DRIFT, PITCH_NOTE, born, equip, offsets, wander
from .interpret import Time

# Standard deviations, for an amount of 1.
STRENGTH_DRIFT, STRENGTH_NOTE = 0.8, 0.9     # dB: over a few seconds, and from note to note
STEP = 1.5                                   # dB: a plucked note has one of three strengths, so that most are still computed once
CHORD = 0.006                                # s, between the keys of a chord
VIBRATO = 0.18                               # relative, depth from note to note


def _db(x):
    return 10 ** (x / 20)


def _own_time(time, ticks, late):
    """`Time` that gives to each of these ticks its delay in s, and to what is between them a share of both."""
    every = np.union1d(time.ticks, ticks)
    return Time(every, np.interp(every, time.ticks, time.at) + np.interp(every, ticks, late), time.swing)


def _key(staves, seed):
    return 61, seed, *staves


def bowing_of(style, amount, staves, seed=1):
    """(style of the player of these staves, with a violin of their own; the seed of their gestures). The gestures are their own even at 0."""
    traits, gesture = born(_key(staves, seed), amount)
    return equip(style, traits, gesture) if amount > 0 else style, int(traits.stream("gestures").integers(2**31))


def humanize(played, amount, kind, staves, seed=1):
    """Moves the notes of a `Played`. amount: 1 is a musician of an ensemble, 0 changes nothing. kind: bowed, plucked or keys."""
    if amount <= 0 or not played.notes:
        return
    traits, _ = born(_key(staves, seed), amount)
    ticks = np.array(sorted({n.on for n in played.notes}))
    at = np.array([played.strict(t) for t in ticks])
    # The notes of a chord stay together, and a note still ends where the next one starts.
    played.seconds = _own_time(played.strict, ticks, offsets(traits, at))
    index = {t: k for k, t in enumerate(ticks.tolist())}

    def noise(name, size):
        return np.clip(traits.stream(name).standard_normal(size), -LIMIT, LIMIT)
    count = len(played.notes)
    louder, sharper = wander(traits.stream("level"), at, DRIFT_TIME), wander(traits.stream("pitch"), at, DRIFT_TIME)
    strength, finger, sway, key = (noise(name, count) for name in ("strength", "finger", "vibrato", "key"))
    for i, n in enumerate(played.notes):
        k = index[n.on]
        db = amount * (STRENGTH_DRIFT * louder[k] + STRENGTH_NOTE * strength[i])
        if kind == "plucked" or n.technique == "pizzicato" or n.technique.startswith("col legno"):
            db = STEP * amount * np.clip(np.round(db / (STEP * amount)), -1, 1)
        n.velocity = float(np.clip(n.velocity * _db(db), 1, 127))
        if n.strength is not None:
            n.strength *= _db(db)
        if kind == "bowed":
            n.cents = float(traits.sharp + amount * (PITCH_DRIFT * sharper[k] + PITCH_NOTE * finger[i]))
            n.vibrato *= float(np.exp(amount * VIBRATO * sway[i]))
        elif kind == "keys" and not n.spread:
            n.late = float(amount * CHORD * abs(key[i]))


__all__ = ["bowing_of", "humanize"]
