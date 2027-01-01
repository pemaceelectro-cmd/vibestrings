"""Render an original piece for string quartet in a small hall: 48 kHz / 24-bit stereo WAV.

Usage: python python/tools/render_quartet.py OUTPUT.wav [STEMS_DIR]
Andante in G major, 26 bars, A B A'. The four players share one tempo map, with small
differences in timing, and one reverb. STEMS_DIR receives the four dry parts.
"""
from __future__ import annotations

import re
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import soundfile as sf
from bow_player import FS_OUT, Note, Player
from render_bowed_cello import PLAYER as CELLO
from render_bowed_violin import PLAYER as VIOLIN
from render_samples import STR

from vibestrings.acoustics.room_reverb import place
from vibestrings.acoustics.scene import ROOMS
from vibestrings.performance import vibrato
from vibestrings.resonators.modal_body import viola_like_body

VIOLA = Player(
    strings=tuple(replace(STR[k], eta_friction=3 * STR[k].eta_friction)
                  for k in ("viola_c3", "viola_g3", "viola_d4", "viola_a4")),
    open=(48, 55, 62, 69), body=viola_like_body(4), force=(1.30, 0.68, 0.54, 0.54),
    distance=(0.058, 0.048, 0.041, 0.035), speed=0.30, attack=0.03, high_relief=0.8, lift=0.0,
    vibrato_cents=13.0, vibrato_rate=5.5, vibrato_habit=vibrato.VIOLA, ear_partial=0, rehearsals=6, top_reach=24, hair_roughness=0.09)


# In the quartet everyone tunes the whole note by ear, vibrato included.
VIOLIN = replace(VIOLIN, ear_partial=0, rehearsals=3)
CELLO = replace(CELLO, rehearsals=3)
# Short notes speak sooner and settle on their pitch with a faster, lighter bow.
SECOND = replace(VIOLIN, speed=0.32, force=tuple(0.8 * f for f in VIOLIN.force))


def sister(player, ratio):
    """Another instrument of the same model: body modes moved by a ratio, other vibrato."""
    body = replace(player.body, freq=player.body.freq * ratio)
    return replace(player, body=body, vibrato_rate=player.vibrato_rate * 0.95, vibrato_cents=11.0)


# One bar per "|". A note is NAME:BEATS, "~" slurs it to the one before, "." shortens it,
# "R" is a rest. Without a length, a note lasts half a beat.
VIOLIN_1 = """
D5:1.5 E5:.5~ D5:1 B4:1~ | G5:2 F#5:1~ E5:1~ | E5:1.5 D5:.5~ C5:1 E5:1~ | D5:2 A4:1 C5:1~ |
B4:1.5 C5:.5~ D5:1 G5:1~ | G5:1 E5:1~ C5:1 E5:1~ | C5:1 E5:1~ D5:1 F#5:1~ | G5:4 |
R:2 E5:1 B4:1~ | C5:1 D5:1~ E5:2 | R:2 D5:1 A4:1~ | B4:1 C5:1~ D5:2 |
G5:2 E5:1 G5:1~ | F#5:3 E5:1~ | D#5:2 F#5:2 | E5:2 D5:1 C5:1~ |
D5:1.5 E5:.5~ D5:1 G5:1~ | B5:2 A5:1~ G5:1~ | G5:1.5 F#5:.5~ E5:1 C6:1~ | A5:2 F#5:1 D5:1~ |
G5:1.5 A5:.5~ B5:1 G5:1~ | E5:1 G5:1~ C6:1 A5:1~ | B5:1 G5:1~ A5:1 F#5:1~ | G5:4 |
Eb5:2 C5:2~ | D5:4"""
VIOLIN_2 = """
B3 D4~ G4~ D4~ B3 D4~ G4~ D4~ | B3 E4~ G4~ E4~ B3 E4~ G4~ E4~ | C4 E4~ G4~ E4~ C4 E4~ G4~ E4~ |
C4 D4~ F#4~ D4~ A3 D4~ F#4~ D4~ | B3 D4~ G4~ D4~ B3 D4~ G4~ D4~ | C4 E4~ G4~ E4~ C4 E4~ G4~ E4~ |
C4 E4~ A4~ E4~ C4 D4~ F#4~ D4~ | B3 D4~ G4~ D4~ B3:2 |
G4. G4. G4. G4. G4. G4. G4. G4. | E4. E4. E4. E4. E4. E4. E4. E4. |
F#4. F#4. F#4. F#4. F#4. F#4. F#4. F#4. | D4. D4. D4. D4. D4. D4. D4. D4. |
G4. G4. G4. G4. G4. G4. G4. G4. | A4. A4. A4. A4. A4. A4. A4. A4. |
A4. A4. A4. A4. A4. A4. A4. A4. | G4. G4. G4. G4. F#4. F#4. F#4. F#4. |
B4:1.5 C5:.5~ B4:1 D5:1~ | G5:2 F#5:1~ E5:1~ | E5:1.5 D5:.5~ C5:1 E5:1~ | F#5:2 D5:1 C5:1~ |
D5:1.5 C5:.5~ D5:1 B4:1~ | C5:1 E5:1~ E5:1 C5:1~ | D5:2 D5:1 C5:1~ | B4:4 |
G4:4 | G4:4"""
VIOLA_PART = """
G3:2 B3:2~ | G3:2 B3:2~ | E4:2 C4:2~ | A3:2 F#3:2~ |
G3:2 D4:2~ | E4:2 C4:2~ | A3:2 C4:2~ | B3:4 |
E3. E3. E3. E3. E3. E3. E3. E3. | A3. A3. A3. A3. A3. A3. A3. A3. |
D3. D3. D3. D3. D3. D3. D3. D3. | G3. G3. G3. G3. G3. G3. G3. G3. |
C3. C3. C3. C3. C3. C3. C3. C3. | F#3. F#3. F#3. F#3. F#3. F#3. F#3. F#3. |
B3. B3. B3. B3. B3. B3. B3. B3. | B3. B3. B3. B3. C4. C4. C4. C4. |
G3 B3~ D4~ B3~ G3 B3~ D4~ B3~ | E3 G3~ B3~ G3~ E3 G3~ B3~ G3~ | E3 G3~ C4~ G3~ E3 G3~ C4~ G3~ |
F#3 A3~ D4~ A3~ F#3 A3~ C4~ A3~ | G3 B3~ D4~ B3~ G3 B3~ D4~ B3~ | G3 C4~ E4~ C4~ A3 C4~ E4~ C4~ |
G3 B3~ D4~ B3~ F#3 A3~ C4~ A3~ | G3 B3~ D4~ B3~ D4:2 | C4:2 Eb4:2~ | B3:4"""
CELLO_PART = """
G2:2 B2:1 D3:1~ | E3:2 B2:1 G2:1~ | C3:2 E3:1 G2:1~ | D3:3 C3:1~ |
B2:2 G2:2~ | C3:2 E3:2~ | A2:2 D3:2 | G2:4 |
E3:1.5 F#3:.5~ G3:1 B3:1~ | C4:2 B3:1~ A3:1~ | F#3:1.5 G3:.5~ A3:1 C4:1~ | B3:2 A3:1~ G3:1~ |
E4:2 D4:1~ C4:1~ | A3:2 C4:1 A3:1~ | B2:2 D#3:1 F#3:1~ | E3:2 D3:2 |
G2:2 B2:1 D3:1~ | E3:2 B2:1 E2:1~ | C3:2 G2:1 C2:1~ | D2:2 D3:1 C3:1~ |
B2:2 G2:2~ | C3:2 A2:2 | D3:2 D2:2 | G2:4 |
G2:4 | G2:4"""

# Level of each part, bar by bar (1 = mezzo forte): (bar, level) points.
DYNAMICS = {
    "violin 1": ((1, 0.85), (6, 1.05), (8, 0.8), (9, 0.6), (12, 0.75), (15, 1.1), (16, 0.85),
                 (17, 1.1), (22, 1.4), (24, 1.0), (25, 0.75), (26, 0.55)),
    "violin 2": ((1, 0.55), (6, 0.65), (8, 0.55), (9, 0.55), (15, 0.8), (16, 0.6), (17, 0.85),
                 (22, 1.1), (24, 0.8), (25, 0.6), (26, 0.5)),
    "viola": ((1, 0.65), (6, 0.8), (8, 0.6), (9, 0.6), (15, 0.8), (16, 0.65), (17, 0.7),
              (22, 0.95), (24, 0.8), (25, 0.7), (26, 0.55)),
    "cello": ((1, 0.7), (6, 0.85), (8, 0.7), (9, 1.0), (13, 1.3), (15, 1.0), (16, 0.85),
              (17, 0.9), (22, 1.2), (24, 0.9), (25, 0.7), (26, 0.55)),
}
# Seconds per beat along the piece, by bar: ends of sections breathe, the last bars slow down.
TEMPO = ((1, 0.80), (7, 0.77), (8.6, 0.88), (9, 0.74), (15, 0.72), (16.8, 0.90), (17, 0.78),
         (22, 0.76), (24, 0.90), (26, 1.05), (27, 1.15))
STEPS = dict(zip("CDEFGAB", (0, 2, 4, 5, 7, 9, 11)))
NOTE = re.compile(r"(R|([A-G])([#b]?)(\d))(?::([\d.]+))?([.~]?)$")


def read_part(text, name, seed):
    """Notes with lengths in seconds, from the score, the tempo map and the dynamics."""
    rng = np.random.default_rng(seed)
    grid = np.arange(0, 26 * 4 + 0.01, 0.125)                      # beats
    pace = np.interp(1 + grid / 4, *zip(*TEMPO))
    clock = np.concatenate([[0.0], np.cumsum((pace[1:] + pace[:-1]) / 2 * 0.125)])
    notes, beat, start = [], 0.0, 0.0
    bars = text.split("|")
    for number, bar in enumerate(bars, 1):
        for token in bar.split():
            letter = NOTE.match(token)
            if letter is None:
                raise ValueError(f"{name}, bar {number}: cannot read {token!r}")
            whole, step, sign, octave, length, mark = letter.groups()
            beats = float(length or 0.5)
            pitch = None if whole == "R" else (STEPS[step] + {"#": 1, "b": -1, "": 0}[sign]
                                               + 12 * (int(octave) + 1))
            level = np.interp(1 + beat / 4, *zip(*DYNAMICS[name]))
            if beat % 4 == 0:
                level *= 1.05
            beat += beats
            # Nobody plays exactly together: each note may start a few ms early or late.
            end = np.interp(beat, grid, clock) + np.clip(rng.normal(0, 0.006), -0.015, 0.015)
            notes.append(Note(pitch, end - start, level, slur=mark == "~",
                              vibrato=min(1.0, beats), gap=0.3 if mark == "." else 0.0))
            start = end
        if abs(beat - 4 * number) > 1e-9:
            raise ValueError(f"{name}, bar {number}: {beat - 4 * number + 4} beats")
    return notes


# The gains set the balance: radiation is calibrated inside each instrument, not between them.
PARTS = (       # name, player, score, seat (x, y in metres from the middle of the stage), gain in dB
    ("violin 1", VIOLIN, VIOLIN_1, (-1.3, 0.5), 0.0),
    ("violin 2", sister(SECOND, 0.985), VIOLIN_2, (-0.6, -0.3), -2.0),
    ("viola", VIOLA, VIOLA_PART, (0.6, -0.3), -5.0),
    ("cello", CELLO, CELLO_PART, (1.3, 0.5), -3.0),
)


def play_part(k):
    name, player, text, _, _ = PARTS[k]
    return player.phrase(read_part(text, name, 20 + k), 1.0, ring=1.5, seed=30 + k)


def mix(stems):
    """Each part at its level, on its seat, in one shared room, heard from close by."""
    room = ROOMS["chamber_hall"]
    seats = [(room.width / 2 + x, 0.2 * room.length + y, 1.0) for _, _, _, (x, y), _ in PARTS]
    reverb = place(room, seats, distance_ratio=0.32, fs=FS_OUT)
    sources = np.zeros((len(stems), max(map(len, stems))))
    for bus, x, (*_, gain) in zip(sources, stems, PARTS):
        bus[:len(x)] = x * 10 ** (gain / 20)
    return reverb.render(sources, tail=1.1 * reverb.rt60.max())


def main():
    with ProcessPoolExecutor(4) as pool:
        stems = list(pool.map(play_part, range(4)))
    if len(sys.argv) > 2:
        folder = Path(sys.argv[2])
        folder.mkdir(parents=True, exist_ok=True)
        for (name, *_), x in zip(PARTS, stems):
            sf.write(folder / f"{name.replace(' ', '_')}.wav", x, FS_OUT, subtype="FLOAT")
    out = mix(stems)
    if not np.all(np.isfinite(out)):
        raise RuntimeError("non-finite output")
    sf.write(sys.argv[1], 0.89 * out.T / np.max(np.abs(out)), FS_OUT, subtype="PCM_24")
    print(f"{sys.argv[1]}: {out.shape[1] / FS_OUT:.1f} s")


if __name__ == "__main__":
    main()
