"""Render the double bass, dry, 48 kHz / 24-bit WAV (computed at 96 kHz).

Usage: python python/tools/render_bowed_contrabass.py OUTPUT.wav
An original piece: a slow melody, separate bows, then a plucked walking line. Notes are
written at the pitch that sounds, an octave below the usual double bass notation.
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
from vibestrings.resonators.modal_body import contrabass_like_body

# A finger is on the string for most notes: finger losses everywhere.
CONTRABASS = tuple(replace(STR[k], eta_friction=3 * STR[k].eta_friction)
                   for k in ("contrabass_e1", "contrabass_a1", "contrabass_d2", "contrabass_g2"))
PLAYER = Player(strings=CONTRABASS, open=(28, 33, 38, 43), body=contrabass_like_body(4),
                force=(3.0, 3.6, 3.2, 1.9), distance=(0.14, 0.17, 0.17, 0.17), speed=0.22,
                attack=0.05, vibrato_cents=10.0, vibrato_rate=5.3, vibrato_habit=vibrato.BASS,
                ear_partial=0, rehearsals=4,
                lift=0.0, damping=3.0, landing=(0.6, 0.2), bite=0.7, high_force=0.5, reach=17, top_reach=24, hair_roughness=0.06)
E, A, D, G = range(4)


def slow_melody():
    """Slurred, with vibrato, from the E string to the G string and back."""
    n = Note
    return PLAYER.phrase([
        n(28, 2, 0.9), n(35, 1, 0.9), n(40, 1, 0.9, True), n(43, 2, 1.0, string=D),
        n(42, 1, 0.9, True), n(40, 1, 0.9), n(47, 1.5, 1.1), n(48, 0.5, 1.1, True),
        n(50, 1, 1.2), n(52, 1, 1.3, True), n(55, 3, 1.4, string=G), n(54, 1, 1.2, True, string=G),
        n(52, 1, 1.1), n(50, 1, 1.0, True), n(48, 1, 1.0), n(45, 1, 0.9, True),
        n(42, 2, 0.8), n(39, 2, 0.8), n(40, 1, 0.8), n(35, 1, 0.8, True), n(28, 3.5, 0.7)],
        0.78, ring=1.6, seed=21)


def separate_bows():
    """A dance in detached notes over the four strings."""
    n = Note
    bars = [(28, 35, 40, 43, 40, 35), (33, 36, 40, 45, 40, 36), (30, 38, 42, 45, 42, 38),
            (35, 39, 42, 45, 47, 48)]
    notes = [n(p, 1.0 if i == 0 else 0.5, 1.2 if i == 0 else 0.95, vibrato=0.0) for bar in bars
             for i, p in enumerate(bar)]
    ending = [n(47, 0.5, 1.1), n(43, 0.5, 1.0, string=D), n(40, 3, 1.1)]
    return PLAYER.phrase(notes + ending, 0.72, ring=1.4, seed=22)


def pizzicato():
    """Walking line; the finger plucks 30 cm from the bridge, near the fingerboard."""
    line = ((E, 0), (E, 3), (A, 0), (A, 2), (D, 2), (A, 5), (A, 2), (E, 3),
            (A, 0), (A, 3), (D, 2), (D, 5), (G, 2), (D, 5), (D, 2), (A, 3),
            (A, 2), (D, 1), (D, 4), (G, 2), (G, 4), (D, 4), (A, 2), (E, 2), (E, 0))
    beat, t, events, curves = 0.46, 0.05, [], {s: [] for s in range(4)}
    for i, (string, semitones) in enumerate(line):
        c = curves[string]
        if c:
            c.append((t - 0.02, c[-1][1]))
        c.append((t - 0.01, 100.0 * semitones))
        events.append(Pluck(t, string, 5.0 if i % 4 == 0 else 4.0, angle=1.22, profile=FINGER))
        t += beat
        if i + 1 < len(line) and line[i + 1][0] != string:
            events.append(Damp(t + 0.05, string, 6.0))
    events += [PitchCurve(s, tuple(c)) for s, c in curves.items() if c]
    return PLAYER.play(events, t + 4.0, distance=0.30)


PIECE = (slow_melody, separate_bows, pizzicato)


def main():
    with ProcessPoolExecutor(3) as pool:
        parts = list(pool.map(run, PIECE))
    assemble(parts, sys.argv[1], False)


if __name__ == "__main__":
    main()
