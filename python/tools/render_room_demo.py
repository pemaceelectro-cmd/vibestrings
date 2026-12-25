"""Render dry phrases, then the same phrases in rooms: one stereo WAV and its cue list.

Usage: python python/tools/render_room_demo.py OUTPUT.wav
Every item is levelled to the same loudness, so levels between items are not physical.
Inside an item, the balance of direct sound, reflections and tail is the physical one.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import soundfile as sf
from render_demo import cello, guitar_arpeggio, guitar_strums, loud_level
from render_samples import FS, fade_end

from vibestrings.acoustics.room_reverb import place
from vibestrings.acoustics.scene import ROOMS

PHRASES = (guitar_arpeggio, guitar_strums, cello)
ITEMS = (       # phrase, rooms (None = dry)
    (0, (None, "small_room", "chamber_hall", "concert_hall", "church")),
    (1, (None, "chamber_hall")),
    (2, (None, "concert_hall", "church")),
)
STAGE = ((0.2, 0.18), (0.5, 0.12), (0.8, 0.18))     # x and y, shares of the room


def phrase(k):
    x = fade_end(PHRASES[k]())
    return x / loud_level(x)


def in_room(name, x):
    """One source in the middle of the stage, ORTF pair at 45 % of the length."""
    room = ROOMS[name]
    reverb = place(room, [[0.5 * room.width, 0.15 * room.length, 1.0]], fs=FS)
    return reverb.render(x, tail=1.1 * reverb.rt60.max())


def three_places(phrases):
    """Arpeggio on the left, cello on the right, strums in the centre: one shared reverb."""
    room = ROOMS["concert_hall"]
    reverb = place(room, [[x * room.width, y * room.length, 1.0] for x, y in STAGE],
                   distance_ratio=0.35, fs=FS)
    guitar, strums, cello_line = phrases
    starts = (0, len(guitar) + len(cello_line), len(guitar))
    sources = np.zeros((3, sum(map(len, phrases))))
    for bus, start, x in zip(sources, starts, (guitar, strums, cello_line)):
        bus[start:start + len(x)] = x
    return reverb.render(sources, tail=1.1 * reverb.rt60.max())


def main():
    with ProcessPoolExecutor(len(PHRASES)) as pool:
        phrases = list(pool.map(phrase, range(len(PHRASES))))
    items = [(f"{PHRASES[k].__name__}, {name or 'dry'}",
              np.stack([phrases[k]] * 2) if name is None else in_room(name, phrases[k]))
             for k, names in ITEMS for name in names]
    items.append(("three places on the stage, concert_hall", three_places(phrases)))
    items = [(label, x / loud_level(x.mean(axis=0))) for label, x in items]
    gain = 10 ** (-1 / 20) / max(np.max(np.abs(x)) for _, x in items)
    out, t = [], 0.0
    for label, x in items:
        if not np.all(np.isfinite(x)):
            raise RuntimeError(f"{label}: non-finite output")
        x = np.stack([fade_end(c) for c in x])
        print(f"{int(t // 60)}:{t % 60:04.1f}  {label:42s} peak {20 * np.log10(gain * np.abs(x).max()):.1f} dB")
        out += [gain * x, np.zeros((2, int(0.5 * FS)))]
        t += x.shape[1] / FS + 0.5
    sf.write(sys.argv[1], np.concatenate(out, axis=1).T, FS, subtype="PCM_24")


if __name__ == "__main__":
    main()
