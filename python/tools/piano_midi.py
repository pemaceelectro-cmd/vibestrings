"""Play a MIDI file on the grand piano, dry.

Usage: python python/tools/piano_midi.py INPUT.mid OUTPUT.wav [--transpose SEMITONES]
           [--seconds N] [--una-corda] [--only-played]
Output: 48 kHz / 32-bit float WAV, stereo: two microphones above the soundboard. Keys from C#6 on are computed at 96 kHz, the rest at 48. All the tracks are played on one piano,
except the percussion channel. The whole piece is one run of one instrument: strings keep
their motion between notes and ring through the soundboard. The three pedals are read from
the file (controllers 64, 66, 67). Strings that are not played are left out when the
sustain pedal is not used, as their dampers keep them still, or with --only-played.
"""
from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")       # small matrices: threads only cost time

import argparse

import numpy as np
import soundfile as sf
from midi_score import read_midi

from vibestrings.instruments.grand_piano import (
    FS,
    FS_OUT,
    SOSTENUTO,
    SUSTAIN,
    UNA_CORDA,
    Piano,
    Press,
    finish,
    hammer_speed,
)
from vibestrings.model.piano import KEYS

__all__ = ["FS", "FS_OUT", "KEYS", "SOSTENUTO", "SUSTAIN", "UNA_CORDA", "Piano", "Press", "finish", "hammer_speed",
           "load"]


def load(path, transpose=0, seconds=None):
    """(presses, pedals) of a MIDI file, from the first note on."""
    pedals = []
    notes, tempo, division, _ = read_midi(path, pedals)
    if not notes:
        raise ValueError(f"{path}: no notes")

    def at(tick):
        total = 0.0
        for (a, pace), (b, _) in zip([(0, 0.5)] + tempo, tempo + [(np.inf, 0)]):
            if tick > a:
                total += (min(tick, b) - a) * pace / division
        return total

    first = at(notes[0].on) - 0.02
    presses = [Press(at(n.on) - first, at(n.off) - first, n.pitch - 20 + transpose, hammer_speed(n.velocity))
               for n in notes]
    if seconds:
        presses = [p for p in presses if p.start < seconds]
    outside = [p.key for p in presses if p.key not in KEYS]
    if outside:
        raise ValueError(f"{len(outside)} notes are outside the 88 keys of the piano")
    return presses, sorted((max(0.0, at(t) - first), c, v) for t, c, v in pedals)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("midi")
    parser.add_argument("wav")
    parser.add_argument("--transpose", type=int, default=0)
    parser.add_argument("--seconds", type=float, help="play only the notes that start before")
    parser.add_argument("--una-corda", action="store_true", help="soft pedal down all along")
    parser.add_argument("--only-played", action="store_true", help="leave out the strings that are not played")
    args = parser.parse_args()
    presses, pedals = load(args.midi, args.transpose, args.seconds)
    if args.una_corda:
        pedals = [(0.0, UNA_CORDA, 127)] + [p for p in pedals if p[1] != UNA_CORDA]
    used = any(c == SUSTAIN and v >= 64 for _, c, v in pedals)
    piano = Piano({p.key for p in presses}, KEYS if used and not args.only_played else ())
    out = finish(piano.render(presses, pedals, stereo=True))
    sf.write(args.wav, 0.89 * out / np.max(np.abs(out)), FS_OUT, subtype="FLOAT")
    print(f"{args.wav}: {len(presses)} notes, {len(piano.strings)} strings, {len(out) / FS_OUT:.1f} s")


if __name__ == "__main__":
    main()
