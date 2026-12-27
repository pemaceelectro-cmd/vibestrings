"""Play a MIDI file on the harpsichord, dry.

Usage: python python/tools/harpsichord_midi.py INPUT.mid OUTPUT.wav [--registration "8' + 8'"] [--a4 HZ]
           [--temperament NAME] [--transpose SEMITONES] [--seconds N] [--skip-unplayable]
Output: 48 kHz / 32-bit float WAV, stereo. All the tracks are played on one harpsichord with one registration, except the
percussion channel. The keys go from F1 to F6. The velocity of a note sets the speed of its jack, which hardly
changes the loudness, as on a real one. Pedals are ignored: a harpsichord has none.
"""
from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")       # small matrices: threads only cost time

import argparse

import numpy as np
import soundfile as sf
from midi_score import read_midi, steady

from vibestrings.audition import note_name
from vibestrings.instruments.grand_piano import FS_OUT, finish
from vibestrings.instruments.harpsichord import (
    KEYS,
    LOWEST,
    REGISTRATIONS,
    Harpsichord,
    HarpsichordPress,
    HarpsichordSettings,
    jack_speed,
)
from vibestrings.model.harpsichord import TEMPERAMENTS

LEAD = 0.1                   # s before the first note: the plectrum lifts the string before it sounds


def load(path, transpose=0, seconds=None, skip_unplayable=False):
    """Presses of a MIDI file, from the first note on."""
    notes, tempo, division, _ = read_midi(path)
    if not notes:
        raise ValueError(f"{path}: no notes")
    at = steady(tempo, division)
    first = at(notes[0].on) - LEAD
    presses = [HarpsichordPress(at(n.on) - first, at(n.off) - first, n.pitch + transpose - LOWEST + 1, jack_speed(n.velocity)) for n in notes]
    if seconds:
        presses = [p for p in presses if p.start < seconds]
    outside = sorted({p.key for p in presses if p.key not in KEYS})
    if outside and not skip_unplayable:
        raise ValueError(f"outside the keyboard (F1 to F6): {', '.join(note_name(k + LOWEST - 1) for k in outside)}")
    presses = [p for p in presses if p.key in KEYS]
    if not presses:
        raise ValueError(f"{path}: no note is on the keyboard")
    return presses


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("midi")
    parser.add_argument("wav")
    usual = HarpsichordSettings()
    parser.add_argument("--registration", choices=tuple(REGISTRATIONS), default=usual.registration)
    parser.add_argument("--a4", type=float, default=usual.a4)
    parser.add_argument("--temperament", choices=tuple(TEMPERAMENTS), default=usual.temperament)
    parser.add_argument("--transpose", type=int, default=0)
    parser.add_argument("--seconds", type=float, help="play only the notes that start before")
    parser.add_argument("--skip-unplayable", action="store_true", help="leave out the notes outside the keyboard")
    args = parser.parse_args()
    presses = load(args.midi, args.transpose, args.seconds, args.skip_unplayable)
    settings = HarpsichordSettings(args.registration, args.a4, args.temperament)
    instrument = Harpsichord({p.key for p in presses}, settings)
    out = finish(instrument.render(presses, stereo=True))
    sf.write(args.wav, 0.89 * out / np.max(np.abs(out)), FS_OUT, subtype="FLOAT")
    print(f"{args.wav}: {len(presses)} notes, {len(instrument.strings)} strings, {len(out) / FS_OUT:.1f} s")


if __name__ == "__main__":
    main()
