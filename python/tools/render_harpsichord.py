"""Harpsichord: the first bars of a Bach prelude, or a tour of its registrations and of its keyboard.

Usage: python python/tools/render_harpsichord.py prelude|tour OUTPUT.wav [--room]
Dry sound, or in a small hall with --room. The prelude is the first of the Well-Tempered Clavier (BWV 846), bars 1 to 11, on the two 8-foot.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor

from harpsichord_midi import FS_OUT, LOWEST, REGISTRATIONS, Harpsichord, HarpsichordPress, HarpsichordSettings, finish  # isort: skip
import numpy as np
import soundfile as sf
from render_piano import PRELUDE

from vibestrings.acoustics.room_reverb import place
from vibestrings.acoustics.scene import ROOMS

SPEED = 0.12                 # m/s, of the jacks


def bars(count, pace=72, last=3.5):
    """The prelude as harpsichordists hold it, without pedal: the notes of each half bar stay down until the next one."""
    rng, step = np.random.default_rng(846), 60 / pace / 4
    presses = []
    for bar, notes in enumerate(PRELUDE[:count]):
        for half in range(2):
            start = 0.15 + (16 * bar + 8 * half) * step
            for i, k in enumerate((0, 1, 2, 3, 4, 2, 3, 4)):
                t = start + i * step + rng.normal(0, 0.004) + (0.02 if i == 0 else 0.0)
                held = k < 2 or i > 4                        # a key struck twice is let go in between
                end = start + 8 * step - 0.03 if held else t + 2.6 * step
                presses.append(HarpsichordPress(t, end, notes[k] - LOWEST + 1, SPEED * np.exp(rng.normal(0, 0.15))))
    final = presses[-1].start
    held = [HarpsichordPress(p.start, final + last - 1.0, p.key, p.speed) if p.start > final - 7.5 * step and (i > 2 or p.key != q) else p
            for i, (p, q) in enumerate((p, presses[-1].key) for p in presses)] if last else presses
    return without_overlap(held), final + last


def without_overlap(presses):
    """A key goes up before it goes down again."""
    out, following = [], {}
    for p in sorted(presses, key=lambda p: -p.start):
        end = min(p.end, following.get(p.key, np.inf) - 0.05)
        out.append(HarpsichordPress(p.start, end, p.key, p.speed))
        following[p.key] = p.start
    return out[::-1]


def sound(registration, presses, seconds):
    instrument = Harpsichord({p.key for p in presses}, HarpsichordSettings(registration=registration))
    return finish(instrument.render(presses, seconds, stereo=True), 0.3)


def passage(registration):
    presses, seconds = bars(1, last=1.5)
    return sound(registration, presses, seconds)


def keyboard():
    """Every F and C, from F1 to F6, on the two 8-foot."""
    keys = (1, 8, 13, 20, 25, 32, 37, 44, 49, 56, 61)
    return sound("8' + 8'", [HarpsichordPress(0.15 + 0.7 * i, 0.8 + 0.7 * i, k, SPEED) for i, k in enumerate(keys)], 0.7 * len(keys) + 0.8)


def in_room(x):
    """The two microphones as two sources a metre apart, heard from close by."""
    room = ROOMS["chamber_hall"]
    seats = [(room.width / 2 + side, 0.2 * room.length, 1.0) for side in (-0.5, 0.5)]
    reverb = place(room, seats, distance_ratio=0.32, fs=FS_OUT)
    return reverb.render(x.T, tail=1.1 * reverb.rt60.max()).T


def main():
    what, path = sys.argv[1:3]
    if what == "prelude":
        presses, seconds = bars(11)
        out = sound("8' + 8'", presses, seconds)
    elif what == "tour":
        with ProcessPoolExecutor(4) as pool:
            parts = list(pool.map(passage, REGISTRATIONS))
        out = np.concatenate([*parts, keyboard()])
        print("; ".join(f"{name} at {sum(map(len, parts[:i])) / FS_OUT:.0f} s" for i, name in enumerate(REGISTRATIONS)))
    else:
        raise SystemExit(__doc__)
    if "--room" in sys.argv:
        out = in_room(out)
    sf.write(path, 0.89 * out / np.max(np.abs(out)), FS_OUT, subtype="FLOAT")
    print(f"{path}: {len(out) / FS_OUT:.1f} s")


if __name__ == "__main__":
    main()
