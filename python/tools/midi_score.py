"""Reads a MIDI file as a score for one string instrument, and chooses the strings.

Shared by play_midi.py (bow) and pluck_midi.py (plucked strings). Every track with notes
is one voice; the percussion channel is left out. A MIDI file has no fingering, so strings,
fingers and positions are chosen with simple costs, not by a musician.
"""
from __future__ import annotations

import argparse
import itertools
import struct
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from vibestrings.performance.fingering import choose, describe
from vibestrings.resonators import modal_body


@dataclass
class Sound:
    """One note of the file; ticks first, then what the player does with it."""
    on: int
    off: int
    pitch: int
    voice: int
    velocity: int = 100
    bends: list = field(default_factory=list)  # (tick, then s; semitones)
    string: int | None = None
    finger: int | None = None
    position: int | None = None
    refused: bool = False
    cut: float | None = None   # tick at which the hand had to leave it
    start: float = 0.0    # s, played from here
    end: float = 0.0      # s, to here
    release: float = 0.0  # s, end written in the file


def read_midi(path, pedals=None):
    """(notes, tempo changes [(tick, s per quarter)], ticks per quarter, quarters per bar).

    pedals: list to which the moves of the three piano pedals are added, as (tick, controller,
    value): 64 sustain, 66 sostenuto, 67 una corda.
    """
    data = Path(path).read_bytes()
    if data[:4] != b"MThd":
        raise ValueError(f"{path}: not a MIDI file")
    size, _, count, division = struct.unpack(">IHHH", data[4:14])
    if division & 0x8000:
        raise ValueError("SMPTE time division is not supported")
    at, notes, tempo, bar, voice = 8 + size, [], [], 4.0, 0
    for _ in range(count):
        size = struct.unpack(">I", data[at + 4:at + 8])[0]
        i, end, tick, status = at + 8, at + 8 + size, 0, 0
        sounding, bends, found = {}, [], []

        def number():
            nonlocal i
            value = 0
            while True:
                byte = data[i]
                i += 1
                value = value << 7 | byte & 127
                if byte < 128:
                    return value

        def stop(pitch):
            if pitch in sounding:
                on, velocity = sounding.pop(pitch)
                if tick > on:
                    found.append(Sound(on, tick, pitch, voice, velocity))

        while i < end:
            tick += number()
            if data[i] >= 128:
                status = data[i]
                i += 1
            if status == 0xFF:
                kind = data[i]
                i += 1
                length = number()
                if kind == 0x51:
                    tempo.append((tick, int.from_bytes(data[i:i + 3], "big") / 1e6))
                elif kind == 0x58:
                    bar = 4.0 * data[i] / 2 ** data[i + 1]
                i += length
            elif status in (0xF0, 0xF7):
                i += number()
            else:
                a, kind = data[i], status >> 4
                drums = status & 15 == 9
                b = 0 if kind in (0xC, 0xD) else data[i + 1]
                i += 1 if kind in (0xC, 0xD) else 2
                if kind == 9 and b and not drums:
                    stop(a)
                    sounding[a] = tick, b
                elif kind in (8, 9):
                    stop(a)
                elif kind == 11 and a in (64, 66, 67) and pedals is not None:
                    pedals.append((tick, a, b))
                elif kind == 14:
                    bends.append((tick, 2.0 * ((b << 7 | a) - 8192) / 8192))
        for n in found:
            n.bends = [(t, x) for t, x in bends if n.on <= t < n.off]
        notes += found
        voice += bool(found)
        at = end
    return sorted(notes, key=lambda n: (n.on, n.pitch)), tempo or [(0, 0.5)], division, bar


def clock(tempo, division):
    """Seconds at a tick, each quarter note starting a little broader than it ends."""
    def seconds(tick):
        total = 0.0
        for (a, pace), (b, _) in zip(tempo, tempo[1:] + [(np.inf, 0)]):
            if tick > a:
                total += (min(tick, b) - a) * pace / division
        pace = [p for t, p in tempo if t <= tick][-1:] or [tempo[0][1]]
        return total + 0.009 * pace[0] * np.sin(2 * np.pi * tick / division)
    return seconds


def steady(tempo, division):
    """Seconds at a tick, exactly as written."""
    def seconds(tick):
        total = 0.0
        for (a, pace), (b, _) in zip([(0, 0.5)] + tempo, tempo + [(np.inf, 0)]):
            if tick > a:
                total += (min(tick, b) - a) * pace / division
        return total
    return seconds


def choose_strings(groups, neck, bar=None, skip_unplayable=False, second=960.0):
    """String, finger and position of every note, see `vibestrings.performance.fingering`.

    A note that the hand has to leave early ends there. Notes that cannot be played are
    left out of the groups, or raise ValueError. second: ticks per second.
    """
    try:
        lost = choose([n for g in groups for n in g], neck, skip_unplayable, second, bar)
    except ValueError as error:
        raise ValueError(f"{error}; try --transpose, --voices or --skip-unplayable") from None
    if lost:
        print(f"{len(lost)} notes cannot be played and are left out: {describe(lost[:12])}"
              + (" ..." if len(lost) > 12 else ""))
    for g in groups:
        g[:] = [n for n in g if not n.refused]
        for n in g:
            if n.cut is not None:
                n.off = max(n.on + 1, int(n.cut))
    groups[:] = [g for g in groups if g]
    return lost


def options(text, instruments, default):
    """The command line shared by both players."""
    p = argparse.ArgumentParser(description=text.split("\n")[0])
    p.add_argument("midi")
    p.add_argument("wav")
    p.add_argument("--instrument", choices=list(instruments), default=default)
    p.add_argument("--transpose", type=int, default=0, metavar="SEMITONES")
    p.add_argument("--bars", type=int, help="play only the first bars")
    p.add_argument("--voices", type=int, nargs="+", metavar="N",
                   help="play only these tracks (1 is the first one that has notes)")
    p.add_argument("--skip-unplayable", action="store_true",
                   help="leave out the notes that the hand cannot take, instead of stopping")
    bridge = p.add_argument_group("bridge (not for the guitar)")
    bridge.add_argument("--bridge-mass", type=float, default=1.0, metavar="FACTOR")
    bridge.add_argument("--bridge-stiffness", type=float, default=1.0, metavar="FACTOR")
    bridge.add_argument("--mute", type=float, default=0.0, metavar="GRAMS",
                        help="mass clamped on top of the bridge")
    return p


BODIES = {"violin": (modal_body.VIOLIN, modal_body.violin_like_body),
          "viola": (modal_body.VIOLA, modal_body.viola_like_body),
          "cello": (modal_body.CELLO, modal_body.cello_like_body),
          "bass": (modal_body.CONTRABASS, modal_body.contrabass_like_body)}


def chosen_body(args):
    """The body with the bridge asked for, or None to keep the usual one."""
    if (args.bridge_mass, args.bridge_stiffness, args.mute) == (1.0, 1.0, 0.0):
        return None
    if args.instrument not in BODIES:
        raise ValueError(f"the bridge of the {args.instrument} cannot be changed")
    spec, make = BODIES[args.instrument]
    return make(4, bridge=spec.bridge.changed(args.bridge_mass, args.bridge_stiffness,
                                              args.mute / 1000))


def load(path, transpose=0, bars=None, voices=None):
    """(notes grouped by onset, seconds(tick), ticks per quarter, ticks per bar)."""
    notes, tempo, division, bar = read_midi(path)
    bar = int(bar * division)
    stop = bars * bar if bars else np.inf
    notes = [replace(n, pitch=n.pitch + transpose, off=int(min(n.off, stop))) for n in notes
             if n.on < stop and (voices is None or n.voice + 1 in voices)]
    if not notes:
        raise ValueError("no note to play")
    # The same note twice at once is played once, for as long as the longer one.
    groups = []
    for _, g in itertools.groupby(notes, key=lambda n: n.on):
        chord = {}
        for n in g:
            if n.pitch not in chord or n.off > chord[n.pitch].off:
                chord[n.pitch] = n
        groups.append(sorted(chord.values(), key=lambda n: n.pitch))
    return groups, clock(tempo, division), division, bar
