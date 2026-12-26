"""Reads a MIDI file as a score for one string instrument, and chooses the strings.

Shared by play_midi.py (bow) and pluck_midi.py (plucked strings). Every track with notes
is one voice; the percussion channel is left out. A MIDI file has no fingering, so the
strings are chosen here with simple costs, not by a musician.
"""
from __future__ import annotations

import argparse
import itertools
import struct
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from vibestrings.resonators import modal_body

BEAM = 60                 # fingerings kept at each step of the search


@dataclass
class Sound:
    """One note of the file; ticks first, then what the player does with it."""
    on: int
    off: int
    pitch: int
    voice: int
    velocity: int = 100
    bends: list = field(default_factory=list)  # (tick, then s; semitones)
    string: int = -1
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


def describe(chord):
    names = "C C# D D# E F F# G G# A A# B".split()
    return " ".join(f"{names[n.pitch % 12]}{n.pitch // 12 - 1}" for n in chord)


def fingerings(chord, tuning, reach, skip):
    """Ways to put the notes (sorted by pitch) on different strings: (cost, strings, fingers)."""
    out, top = [], len(tuning) - 1
    for strings in itertools.combinations(range(top + 1), len(chord)):
        x = [n.pitch - tuning[s] for n, s in zip(chord, strings)]
        if min(x) < 0 or any(a > (12 if s == top else reach) for a, s in zip(x, strings)):
            continue
        cost = sum(0.15 * a + 3.0 * (a > 7 and s < top) + 0.8 * (a == 0 and len(x) == 1)
                   for a, s in zip(x, strings))
        cost += skip * (strings[-1] - strings[0] - len(strings) + 1)
        out.append((cost, strings, x))
    return out


def choose_strings(groups, tuning, reach=9, span=5, skip=4.0, bar=None):
    """Cheapest path through the piece (beam search).

    It likes low positions, a hand span of at most `span` semitones, few changes of string,
    and leaves the strings that still sound alone. skip: cost of a string left out inside a
    chord, high for a bow. bar: ticks per bar, for the error message.
    """
    # State: cost, per string (end tick, semitones, voice), last string, link to the past.
    beam = [(0.0, ((0, 0, -1),) * len(tuning), None, None)]
    for chord in groups:
        ways = fingerings(chord, tuning, reach, skip)
        if not ways:
            where = f" in bar {chord[0].on // bar + 1}" if bar else ""
            raise ValueError(f"{describe(chord)}{where} cannot be played on this instrument; "
                             "try --transpose or --voices")
        now, found = chord[0].on, {}
        for cost, held, last, link in beam:
            for own, strings, x in ways:
                total, state = cost + own, list(held)
                for n, s, a in zip(chord, strings, x):
                    end, _, voice = held[s]
                    if end > now and voice != n.voice:
                        total += 3.0
                    state[s] = n.off, a, n.voice
                stopped = [a for end, a, _ in state if end > now and a > 0]
                if stopped:
                    total += 5.0 * max(0, max(stopped) - min(stopped) - span)
                lead = strings[min(range(len(chord)), key=lambda i: (chord[i].voice, -i))]
                if last is not None:
                    total += 0.8 * abs(lead - last)
                key = tuple(state), lead
                if key not in found or total < found[key][0]:
                    found[key] = total, tuple(state), lead, (strings, link)
        beam = sorted(found.values(), key=lambda b: b[0])[:BEAM]
    link = beam[0][3]
    for chord in reversed(groups):
        strings, link = link
        for n, s in zip(chord, strings):
            n.string = s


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
