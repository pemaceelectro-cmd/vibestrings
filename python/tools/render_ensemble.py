"""Play a MIDI file with an ensemble of bowed strings, in its room: 48 kHz / 24-bit stereo WAV.

Usage: python python/tools/render_ensemble.py INPUT.mid OUTPUT.wav [--ensemble symphonic_strings]
           [--parts SECTION=TRACK[,TRACK...] ...] [--bars N] [--transpose SEMITONES] [--skip-unplayable]
           [--microphones ID] [--amount X] [--synchronization X] [--seed N | --new-seed] [--workers N] [--stems FOLDER]
The tracks that have notes go to the sections in order, unless --parts says otherwise. A section without a part doubles another one if
its preset says so (the double basses follow the cellos, an octave lower), else it is silent.
Several notes at once in a part are shared between the players of the section (divisi).
--stems writes the dry sound of each musician.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from vibestrings.ensemble import render
from vibestrings.performance.bowed import FS_OUT
from vibestrings.performance.score import load
from vibestrings.presets.fields import PresetError
from vibestrings.presets.library import Library


def assign(sections, groups, wanted=None):
    """{section id: notes}. wanted: {section id: numbers of tracks, from 1}; None: tracks to sections in order."""
    notes = [n for g in groups for n in g]
    voices = sorted({n.voice for n in notes})
    if wanted is None:
        if len(voices) > len(sections):
            raise ValueError(f"the file has {len(voices)} tracks with notes, for {len(sections)} sections: use --parts")
        wanted = {s.id: [v + 1] for s, v in zip(sections, voices)}
    out = {}
    for id_, tracks in wanted.items():
        missing = [t for t in tracks if t - 1 not in voices]
        if missing:
            raise ValueError(f"{id_}: no note in track {missing[0]}")
        out[id_] = [n for n in notes if n.voice + 1 in tracks]
    return out


def parts(texts):
    out = {}
    for text in texts:
        id_, _, tracks = text.partition("=")
        if not tracks or not all(t.isdigit() for t in tracks.split(",")):
            raise ValueError(f"cannot read {text!r}: write SECTION=TRACK, such as cello=4")
        out[id_] = [int(t) for t in tracks.split(",")]
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("midi")
    p.add_argument("wav")
    p.add_argument("--ensemble", default="symphonic_strings", help="id of a preset, such as string_quartet or chamber_orchestra")
    p.add_argument("--microphones", help="id of a microphone preset, such as hall_decca_spots, instead of those of the ensemble")
    p.add_argument("--parts", nargs="+", metavar="SECTION=TRACK")
    p.add_argument("--bars", type=int)
    p.add_argument("--transpose", type=int, default=0)
    p.add_argument("--skip-unplayable", action="store_true")
    p.add_argument("--amount", type=float, help="differences between musicians: 0 none, 1 usual")
    p.add_argument("--synchronization", type=float, help="0 loose, 1 all together")
    p.add_argument("--seed", type=int)
    p.add_argument("--new-seed", action="store_true", help="another performance each time")
    p.add_argument("--workers", type=int, help="processes; all the cores by default")
    p.add_argument("--stems", metavar="FOLDER")
    args = p.parse_args()
    begin = time.perf_counter()
    try:
        library = Library()
        doc = library.load("ensemble", args.ensemble)
        if args.microphones:
            doc.setdefault("references", {})["microphones"] = args.microphones
        human = doc["parameters"]["humanization"]
        human.update({k: v for k, v in (("amount", args.amount), ("synchronization", args.synchronization), ("seed", args.seed)) if v is not None})
        if args.new_seed:
            human["seed"] = None
        ensemble = library.build(doc)
        # Each part keeps its own notes: two sections in unison are not one note.
        groups, seconds, division, bar = load(args.midi, args.transpose, args.bars, together=False)
        given = assign(ensemble.sections, groups, parts(args.parts) if args.parts else None)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            done = render.perform(ensemble, given, seconds, division, bar, folder, args.workers, args.skip_unplayable, say=print)
            if args.stems:
                Path(args.stems).mkdir(parents=True, exist_ok=True)
                for (id_, rank), x in zip(done.who, done.stems):
                    sf.write(Path(args.stems) / f"{id_}_{rank + 1:02d}.wav", x, FS_OUT, subtype="FLOAT")
            out = render.mix(ensemble, done)
            done.stems = None
    except (PresetError, ValueError) as error:
        sys.exit(str(error))
    sf.write(args.wav, 0.89 * out.T / np.max(np.abs(out)), FS_OUT, subtype="PCM_24")
    refused = sum(p.refused for p in done.scores)
    print(f"{args.wav}: {len(done.who)} musicians, {out.shape[1] / FS_OUT:.1f} s, computed in {time.perf_counter() - begin:.0f} s, seed {done.seed}"
          + (f"; {refused} notes cannot be played and were left out" if refused else ""))


if __name__ == "__main__":
    main()
