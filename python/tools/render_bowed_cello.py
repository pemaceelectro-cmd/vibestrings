"""Render the cello, dry, 48 kHz / 24-bit WAV (computed at 96 kHz).

Usage: python python/tools/render_bowed_cello.py OUTPUT.wav
An original piece: a slow melody, separate bows, double stops, then pizzicato.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

from bow_player import Note, Player, assemble, run
from render_samples import STR

from vibestrings.exciters.finger import PitchCurve
from vibestrings.exciters.pluck import FINGER, Damp, Pluck
from vibestrings.performance import vibrato
from vibestrings.resonators.modal_body import cello_like_body

# A finger is on the string for most notes: finger losses everywhere.
CELLO = tuple(replace(STR[k], eta_friction=3 * STR[k].eta_friction)
              for k in ("cello_c2", "cello_g2", "cello_d3", "cello_a3"))
PLAYER = Player(strings=CELLO, open=(36, 43, 50, 57), body=cello_like_body(4),
                force=(0.90, 0.85, 0.65, 0.60), distance=(0.115, 0.115, 0.100, 0.085),
                speed=0.19, attack=0.04,
                vibrato_cents=14.0, vibrato_rate=5.2, vibrato_habit=vibrato.CELLO,
                ear_partial=0, rehearsals=4,
                lift=0.0, damping=1.5, high_force=0.5, hair_roughness=0.09)
C, G, D, A = range(4)


def slow_melody():
    """Slurred, with vibrato, from the C string to the A string and back."""
    n = Note
    return PLAYER.phrase([
        n(38, 2, 0.9), n(45, 1, 0.9), n(48, 1, 0.9, True), n(53, 2, 1.0, string=D),
        n(52, 1, 0.9, True), n(50, 1, 0.9, string=G), n(57, 1.5, 1.0, string=D),
        n(58, 0.5, 1.0, True, string=D), n(60, 1, 1.1), n(62, 1, 1.2, True), n(65, 3, 1.4),
        n(64, 1, 1.3, True), n(62, 1, 1.2), n(60, 1, 1.1, True), n(58, 1, 1.0),
        n(55, 1, 0.9, True), n(52, 2, 0.8), n(49, 2, 0.8), n(50, 1, 0.8, string=G),
        n(45, 1, 0.8, True), n(38, 3.5, 0.7)], 0.72, ring=1.4, seed=11)


def separate_bows():
    """A dance in detached notes over the four strings."""
    n = Note
    bars = [(38, 45, 50, 53, 50, 45), (39, 46, 51, 55, 51, 46), (41, 48, 53, 57, 53, 48),
            (40, 45, 49, 52, 55, 58)]
    notes = [n(p, 1.0 if i == 0 else 0.5, 1.2 if i == 0 else 0.95, vibrato=0.0) for bar in bars
             for i, p in enumerate(bar)]
    ending = [n(57, 0.5, 1.1, string=D), n(53, 0.5, 1.0), n(50, 3, 1.2, string=G)]
    return PLAYER.phrase(notes + ending, 0.58, ring=1.2, seed=12)


def double_stops():
    """Two strings under one bow, D and A."""
    lower = [Note(p, b, 1.0, vibrato=0.6, string=D) for p, b in ((53, 2), (52, 2), (54, 4))]
    upper = [Note(p, b, 1.0, vibrato=0.6, string=A) for p, b in ((62, 2), (61, 2), (62, 4))]
    a, end = PLAYER.bow_phrase(lower, 0.7, 13, PLAYER.listen(lower, 0.7, 13))
    b, _ = PLAYER.bow_phrase(upper, 0.7, 14, PLAYER.listen(upper, 0.7, 14))
    return PLAYER.play(a + b, end + 1.4)


def pizzicato():
    """Walking line, then a rolled chord; the finger plucks 17 cm from the bridge."""
    line = ((C, 2), (G, 2), (D, 0), (D, 3), (G, 5), (G, 2), (C, 9), (C, 7),
            (C, 5), (G, 0), (G, 4), (D, 2), (G, 2), (C, 9), (C, 5), (C, 4))
    beat, events, curves = 0.42, [], {s: [] for s in range(4)}

    def pluck(t, string, semitones, force):
        c = curves[string]
        if c:
            c.append((t - 0.02, c[-1][1]))
        c.append((t - 0.01, 100.0 * semitones))
        events.append(Pluck(t, string, force, angle=1.22, profile=FINGER))

    t = 0.05
    for i, (string, semitones) in enumerate(line):
        pluck(t, string, semitones, 2.2 if i % 4 == 0 else 1.7)
        t += beat
        if i + 1 == len(line) or line[i + 1][0] != string:
            events.append(Damp(t + 0.05, string, 6.0))
    for k, (string, semitones) in enumerate(((C, 2), (G, 2), (D, 3), (A, 5))):
        pluck(t + 0.2 + 0.045 * k, string, semitones, 1.8)
    events += [PitchCurve(s, tuple(c)) for s, c in curves.items() if c]
    return PLAYER.play(events, t + 4.0, distance=0.17)


PIECE = (slow_melody, separate_bows, double_stops, pizzicato)


def main():
    with ProcessPoolExecutor(4) as pool:
        parts = list(pool.map(run, PIECE))
    assemble(parts, sys.argv[1], False)


if __name__ == "__main__":
    main()
