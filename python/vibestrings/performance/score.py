"""Reads a MIDI file as a score for string instruments, and chooses the strings.

Every track with notes is one voice; the percussion channel is left out. A MIDI file has no fingering, so strings,
fingers and positions are chosen with simple costs, not by a musician.
"""
from __future__ import annotations

import itertools
import struct
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from .fingering import choose, describe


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
    # What a written score adds, see `notation.interpret`; a MIDI file says nothing of it.
    bow: int | None = None           # notes with the same number are under one bow, -1 has its own; None: the player decides
    strength: float | None = None    # loudness of a bowed note, 1 = mezzo forte, instead of the one of the velocity
    swell: tuple = ()                # (tick, then s; strength relative to the start of the note)
    technique: str = ""              # one of `bowed.TECHNIQUES`
    place: float = 1.0               # of the bow, see `bowed.Note`
    vibrato: float = 1.0             # depth, relative
    mute: bool = False               # on the bridge
    harmonic: int = 0                # partial left by a light finger; `pitch` is then that of the stopped string
    slide: bool = False              # the finger slides to the next note: already in `bends`
    legato: bool = False             # the next note is made by the left hand alone, on a plucked string
    spread: float = 0.0              # s, between the notes of a chord, more than usual
    cents: float = 0.0               # how far from its pitch a bowed note is meant to be heard; an open string has no choice
    late: float = 0.0                # s, after the others of a chord, on a keyboard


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
    """String, finger and position of every note, see `fingering`.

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


def load(path, transpose=0, bars=None, voices=None, together=True):
    """(notes grouped by onset, seconds(tick), ticks per quarter, ticks per bar).

    together: all the tracks are played on one instrument, so the same note in two of them is one note.
    """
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
            key = n.pitch if together else (n.pitch, n.voice)
            if key not in chord or n.off > chord[key].off:
                chord[key] = n
        groups.append(sorted(chord.values(), key=lambda n: n.pitch))
    return groups, clock(tempo, division), division, bar


def plan(groups, seconds, p, let_ring=False):
    """Start time and render job (`one_note.render_note`) of each note of a plucked instrument."""
    notes = []
    for g in groups:
        for k, n in enumerate(g):
            n.start = seconds(n.on) + max(p.spread, n.spread) * k
            n.end = max(seconds(n.off), n.start + 0.05)
            notes.append(n)
    starts = np.array([n.start for n in notes])
    starts, jobs = starts - starts.min(), []
    for i, n in enumerate(notes):
        later = next((m.start for m in notes[i + 1:] if m.string == n.string), np.inf)
        stop = later if let_ring else min(n.end, later)
        fingers = [0] * len(p.strings)
        for m in notes:
            if m.on <= n.on < m.off:
                fingers[m.string] = m.pitch - p.tuning[m.string]
        fingers[n.string] = n.pitch - p.tuning[n.string]
        inner = any(m.on == n.on and m.voice < n.voice for m in notes[max(0, i - 6):i + 7])
        force = p.force[n.string] * max(0.1, n.velocity / 100) * (0.85 if inner else 1.0)
        bends = tuple((seconds(t) - seconds(n.on), x) for t, x in n.bends)
        jobs.append((p, n.string, tuple(fingers), force, stop - n.start, bends))
    return starts, jobs
