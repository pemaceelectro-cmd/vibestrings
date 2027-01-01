"""Render the bowed violin, dry, 48 kHz / 24-bit WAV (computed at 96 kHz).

Usage: python python/tools/render_bowed_violin.py OUTPUT_DIR
Writes a short original piece, a file that compares bow settings on one note, and one
that compares a single contact point with the full width of the hair.
Each phrase is one run of the whole violin: slurs, vibrato and bow changes act on
strings that keep ringing.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
from bow_player import Note, Player, assemble, run
from render_samples import STR

from vibestrings.exciters.bow import BowStroke
from vibestrings.exciters.finger import PitchCurve
from vibestrings.resonators.modal_body import violin_like_body

# A finger is on the string for most notes: finger losses everywhere.
VIOLIN = [replace(STR[k], eta_friction=3 * STR[k].eta_friction)
          for k in ("violin_g3", "violin_d4", "violin_a4", "violin_e5")]
PLAYER = Player(strings=tuple(VIOLIN), open=(55, 62, 69, 76), body=violin_like_body(4),
                force=(0.60, 0.55, 0.30, 0.23), distance=(0.038, 0.030, 0.030, 0.030),
                speed=0.24, attack=0.025, attack_growth=0.85, high_relief=1.0, lift=0.0,
                vibrato_cents=13.0, vibrato_rate=5.7, hair_roughness=0.10)
# Chosen for the least scratching (sound that does not repeat from one period to the next)
# with one slip per period: heavier scratches, lighter makes some fast notes jump an octave.
play, phrase = PLAYER.play, PLAYER.phrase


def slow_melody():
    """Slurred, with vibrato: G string, then up to the E string."""
    n = Note
    return phrase([
        n(57, 1.5, 0.8), n(60, 0.5, 0.8, True), n(64, 1, 0.9), n(65, 1, 0.9, True),
        n(64, 1.5, 1.0), n(62, 0.5, 0.9, True), n(64, 2, 0.8, True),
        n(67, 1.5, 1.0), n(65, 0.5, 1.0, True), n(72, 1.5, 1.2), n(71, 0.5, 1.1, True),
        n(74, 1, 1.2), n(72, 1, 1.2, True), n(77, 2, 1.5), n(79, 1, 1.5, True),
        n(81, 2, 1.6), n(77, 0.5, 1.4), n(74, 0.5, 1.3, True), n(72, 1, 1.1, True),
        n(71, 1, 1.0), n(68, 1, 0.9, True), n(69, 0.5, 0.8), n(71, 0.5, 0.8, True),
        n(72, 1, 0.8, True), n(64, 1, 0.7), n(57, 3, 0.6, True)], 0.62, seed=1)


def lively():
    """Separate bows (detache), then short stopped ones (martele)."""
    n = Note
    run = [57, 60, 64, 65, 64, 60, 64, 67, 65, 64, 67, 72, 71, 72, 74, 77]
    a = [n(p, 0.5, 1.2 if i % 4 == 0 else 1.0, vibrato=0.0) for i, p in enumerate(run)]
    short = [79, 77, 74, 72, 71, 72, 74, 71]
    b = [n(p, 0.5, 1.4, vibrato=0.0, gap=0.45) for p in short]
    return phrase(a + b + [n(68, 0.5, 1.3), n(71, 0.5, 1.2), n(69, 2.5, 1.4, string=1)], 0.42, seed=2)


def tremolo():
    """Fast short strokes, soft to loud, over four notes."""
    notes = [Note(p, 0.25, 0.5 + 0.7 * i / 39, vibrato=0.0)
             for i, p in enumerate(np.repeat([64, 65, 67, 68], 10))]
    return phrase(notes + [Note(69, 5, 1.2, string=1)], 0.38, seed=3)


def double_stops():
    """Two strings under one bow."""
    lower = [Note(p, b, 1.0, vibrato=0.6, string=1) for p, b in ((65, 2), (64, 2), (64, 4))]
    upper = [Note(p, b, 1.0, vibrato=0.6, string=2) for p, b in ((74, 2), (71, 2), (72, 4))]
    a, end = PLAYER.bow_phrase(lower, 0.6, 4, PLAYER.listen(lower, 0.6, 4))
    b, _ = PLAYER.bow_phrase(upper, 0.6, 5, PLAYER.listen(upper, 0.6, 5))
    return play(a + b, end + 1.2)


def held(force, speed=0.24, distance=0.030, seconds=2.2, string=1, semitones=2, width=0.010):
    """One held note, D string, first finger, no vibrato."""
    stroke = BowStroke(string, ((0.05, 0.0, force), (0.10, speed, force),
                                (seconds - 0.6, speed, force), (seconds - 0.55, speed, 0.0)))
    return play([stroke, PitchCurve(string, ((0.0, 100.0 * semitones),))], seconds,
                distance=distance, width=width)


def too_light():
    return held(0.05)


def right_force():
    return held(0.55)


def too_heavy():
    return held(3.5)


def over_fingerboard():
    return held(0.3, 0.22, 0.060)


def near_bridge():
    return held(1.4, 0.16, 0.010)


def soft_to_loud():
    """Crescendo on one bow stroke, with the speeds and forces measured on players."""
    stroke = BowStroke(0, ((0.05, 0.0, 0.3), (0.12, 0.09, 0.3), (3.0, 0.35, 1.1),
                           (3.15, 0.35, 0.0)))
    return play([stroke, PitchCurve(0, ((0.0, 500.0),))], 4.0)


def short_phrase(width):
    n = Note
    return phrase([n(57, 1.5, 0.8), n(60, 0.5, 0.8, True), n(64, 1, 0.9), n(65, 1, 0.9, True),
                   n(67, 1.5, 1.0), n(65, 0.5, 1.0, True), n(72, 1, 1.1), n(71, 1, 1.0, True),
                   n(69, 2, 0.9, string=1)], 0.55, seed=6, width=width)


def phrase_point():
    return short_phrase(0.0)


def phrase_width():
    return short_phrase(0.010)


def firm_point():
    return held(1.3, width=0.0)


def firm_width():
    return held(1.3)


PIECE = (slow_melody, lively, tremolo, double_stops)
SETTINGS = (too_light, right_force, too_heavy, over_fingerboard, right_force, near_bridge,
            soft_to_loud)
WIDTHS = (phrase_point, phrase_width, firm_point, firm_width)


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        parts = list(pool.map(run, PIECE + SETTINGS + WIDTHS))
    assemble(parts[:len(PIECE)], out / "violin_bowed.wav", False)
    k = len(PIECE) + len(SETTINGS)
    assemble(parts[len(PIECE):k], out / "violin_bow_settings.wav", True)
    assemble(parts[k:], out / "violin_bow_width.wav", True)


if __name__ == "__main__":
    main()
