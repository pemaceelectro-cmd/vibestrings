"""Articulations of a violin and of guitars, dry. Each part is one simulation, never cut.

Usage: python python/tools/render_articulations.py violin|guitar|electric|high OUTPUT.wav
Violin: legato and slides, staccato then spiccato, tremolo, from the bridge to the fingerboard
and back, natural then artificial harmonics, pizzicato then col legno.
Guitar: hammer-ons and pull-offs, slides, harmonics, palm mute then open.
High: up to the end of the fingerboard on the violin, viola, cello, double bass and classical guitar.
Electric (neck pickup, no amplifier): hammer-ons and pull-offs, bends and vibrato, slides, harmonics.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import cache

import numpy as np
from bow_player import Note, assemble
from pluck_midi import FS, FS_ELECTRIC, INSTRUMENTS, by_ear
from render_bowed_contrabass import PLAYER as CONTRABASS
from render_quartet import CELLO, VIOLA, VIOLIN
from scipy.signal import resample_poly

from vibestrings.electric.circuit import Electronics
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.performance import fingering, plucked
from vibestrings.performance.fingering import Neck
from vibestrings.performance.left_hand import highest_stops, touch_range
from vibestrings.performance.plucked import Note as Pick
from vibestrings.resonators.modal_body import solid_body


def line(pitches, beats, **kw):
    return [Note(p, beats, **kw) for p in pitches]


def slurred(notes):
    return [replace(n, slur=k > 0) for k, n in enumerate(notes)]


HANDS = {"violin": fingering.VIOLIN, "viola": fingering.VIOLIN, "cello": fingering.CELLO, "double bass": fingering.BASS}
VIOLIN_PARTS = {
    "legato, then slides": (
        slurred(line((69, 71, 73, 74, 76, 74, 73, 71), 0.5, string=2, vibrato=0.0)) + [
            Note(71, 1.5, string=2), Note(78, 1.5, slur=True, string=2, slide=0.22),
            Note(74, 2.0, slur=True, string=2, slide=0.25)]),
    "staccato, then spiccato": (
        line((62, 66, 69, 74, 78, 74, 69, 66), 0.5, gap=0.45, vibrato=0.0)
        + line((62, 66, 69, 74, 78, 74, 69, 66, 62), 0.5, technique="spiccato", vibrato=0.0)),
    "tremolo": [Note(p, 1.5, level=v, technique="tremolo") for p, v in ((67, 0.6), (70, 0.8), (74, 1.1), (72, 0.8))],
    "ordinary, bridge, ordinary, fingerboard": [
        Note(74, 1.5, slur=k > 0, place=x, string=2, vibrato=0.4) for k, x in enumerate((1.0, 0.4, 1.0, 1.7))],
    "natural, then artificial harmonics": (
        [Note(p, 1.0, string=s, harmonic=k) for p, s, k in ((74, 1, 2), (81, 1, 3), (86, 1, 4), (81, 2, 2), (88, 2, 3))]
        + [Note(p + 24, 1.0, string=2, harmonic=4) for p in (71, 73, 74)]),
    "pizzicato, then col legno": (
        line((62, 66, 69, 74, 69, 66), 0.5, technique="pizzicato") + line((62, 62, 66, 66, 69, 69, 62), 0.5, technique="col legno")),
}


def violin(name):
    notes = VIOLIN.finger_phrase(VIOLIN_PARTS[name], fingering.VIOLIN)
    return VIOLIN.phrase(notes, 0.5, ring=0.7)


def run_of(pitches, attacks, start=0.0, beats=0.5, string=None):
    """Notes that follow each other on one string, each lasting until the next one."""
    return [Pick(start + k * beats, beats, p, attack=a, string=string)
            for k, (p, a) in enumerate(zip(pitches, attacks))]


SLURS = (run_of((64, 66, 67, 66, 64), ("pluck", "hammer", "hammer", "pull", "pull"))
         + run_of((59, 61, 62, 61, 59), ("pluck", "hammer", "hammer", "pull", "pull"), 2.5)
         + run_of((55, 57, 55, 57, 55), ("pluck", "hammer", "pull", "hammer", "pull"), 5.0, 0.25)
         + [Pick(6.25, 2.0, 52), Pick(6.25, 2.0, 40)])
SLIDES = [Pick(0, 1, 57, string=3), Pick(1, 1.5, 62, "slide", move=0.25, string=3), Pick(2.5, 1.0, 64, string=3),
          Pick(3.5, 2, 57, "slide", move=0.3, string=3)]
HARMONICS = [Pick(k * 0.5, 4 - k * 0.5, p, string=s, harmonic=h) for k, (p, s, h) in enumerate(
    ((52, 0, 2), (57, 1, 2), (62, 2, 2), (67, 3, 2), (71, 4, 2), (76, 5, 2)))] + [
    Pick(4 + k * 0.5, 4 - k * 0.5, p, string=s, harmonic=h) for k, (p, s, h) in enumerate(
        ((69, 2, 3), (74, 3, 3), (78, 4, 3), (76, 1, 5), (74, 2, 4)))]
MUTED = [Pick(x + k * 0.5, 0.5, p, mute=m, level=1.0 if k % 4 == 0 else 0.75) for x, m in ((0, True), (4, False))
         for k, p in enumerate((40, 40, 47, 40, 43, 40, 45, 47))]
BENDS = [Pick(0, 1, 62, string=3), Pick(1, 2, 64, "bend", string=3, move=0.18, vibrato=18),
         Pick(3, 0.5, 67, string=4), Pick(3.5, 2.5, 69, "bend", string=4, move=0.25, vibrato=25),
         Pick(6, 0.5, 67, string=3), Pick(6.5, 3.5, 69, "slide", string=3, vibrato=12)]
GUITAR_PARTS = {"hammer-ons and pull-offs": SLURS, "slides": SLIDES, "harmonics": HARMONICS, "palm mute, then open": MUTED}
ELECTRIC_PARTS = {"hammer-ons and pull-offs": SLURS, "bends and vibrato": BENDS, "slides": SLIDES, "harmonics": HARMONICS}


CLIMB = (0, 4, 7, 12, 16, 19)         # semitones above the first note, then the last one held
HIGH_PARTS = {"violin": (VIOLIN, 79, 24), "viola": (VIOLA, 69, 24), "cello": (CELLO, 60, 24), "double bass": (CONTRABASS, 46, 21)}


def high(name):
    """An arpeggio on the highest string, two notes to a bow."""
    player, first, top = HIGH_PARTS[name]
    notes = [Note(first + x, 0.5, slur=k % 2 == 1) for k, x in enumerate(CLIMB)] + [Note(first + top, 2.0)]
    return player.phrase(player.finger_phrase(notes, HANDS[name]), 0.6, ring=0.7)


def guitar(job):
    """A phrase on the classical guitar, or on the electric one through its neck pickup."""
    name, notes = job
    p = INSTRUMENTS[name]
    player = plucked.Player(p.strings, Neck(p.tuning, p.hand, p.reach, p.top_reach, skip=0.0), p.force, p.from_bridge, p.profile,
                            p.angle, p.damping, pushes=p.electric is not None)
    e, fs = p.electric, FS_ELECTRIC
    body = solid_body(e.neck, [s.length for s in p.strings]) if e else p.body

    @cache
    def tune(string, semitones):
        strings = list(p.strings)
        strings[string] = replace(strings[string], f0=strings[string].f0 * 2 ** (semitones / 12))
        return by_ear(strings, body, 0, fs=fs)[string]

    player = replace(player, tune=tune)
    events, end = player.phrase(player.finger_phrase(notes), 0.5)
    strings, events, highest = highest_stops(events, p.strings, 600.0, by="fret")
    prepared = PreparedStrings(strings, fs, body, [p.from_bridge / s.length for s in strings], highest=highest,
                               pickups=e.pickups if e else (), touch_range=touch_range(events, strings))
    simulator = StringSimulator(prepared)
    sound, _ = simulator.render(int((end + 0.6) * fs), events)
    if e:
        circuit = e.circuit.turned(selected=e.positions["neck"])
        sound = Electronics(e.pickups, circuit, fs).process(simulator.emf)
    out = resample_poly(sound, FS, fs)
    n = int(0.4 * FS)                            # the open strings still ring in sympathy
    out[-n:] *= 0.5 * (1 + np.cos(np.linspace(0, np.pi, n)))
    return out


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("violin", "guitar", "electric", "high"):
        sys.exit(__doc__)
    what, path = sys.argv[1:]
    with ProcessPoolExecutor() as pool:
        if what == "violin":
            parts = list(pool.map(violin, VIOLIN_PARTS))
            print(", ".join(VIOLIN_PARTS))
        elif what == "high":
            top = [Pick(k * 0.5, 0.5, 64 + x) for k, x in enumerate((0, 3, 7, 12, 15))] + [Pick(2.5, 2.0, 83)]
            last = pool.submit(guitar, ("guitar", top))
            parts = [*pool.map(high, HIGH_PARTS), last.result()]
            print(", ".join([*HIGH_PARTS, "guitar"]))
        else:
            chosen = GUITAR_PARTS if what == "guitar" else ELECTRIC_PARTS
            parts = list(pool.map(guitar, [("guitar" if what == "guitar" else "single-coils", n) for n in chosen.values()]))
            print(", ".join(chosen))
    # One level per part: techniques differ by more than 20 dB, too much for one listening.
    assemble([np.asarray(x) for x in parts], path, same_level=True)


if __name__ == "__main__":
    main()
