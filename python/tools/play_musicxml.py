"""Play a staff of a MusicXML score (.musicxml, .xml or .mxl) on any instrument: 48 kHz / 24-bit WAV.

Usage: python python/tools/play_musicxml.py SCORE.mxl                                  (lists the staves)
       python python/tools/play_musicxml.py SCORE.mxl OUTPUT.wav --staff 1 [--instrument violin]
           [--room chamber_hall] [--bars 1-8] [--transpose SEMITONES] [--speed 100] [--expression 100] [--play-with col-legno] [--mute on]
       python python/tools/play_musicxml.py SCORE.mxl FOLDER --staff all               (one file per staff)
Several numbers after --staff are played together on one instrument, such as the two staves of a piano. Without --instrument, it is
chosen from the name of the part. The slurs, dynamics, articulations, ornaments, repeats and tempo marks of the score are followed.
The files of the staves of a score start at the same instant: put them side by side in a sequencer.
"""
from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")       # small matrices: threads only cost time

import argparse
import sys
import time
from pathlib import Path

from vibestrings.audition import note_name
from vibestrings.notation import musicxml, render
from vibestrings.notation.interpret import TECHNIQUES, Reading, tempo_of
from vibestrings.notation.musicxml import ScoreError
from vibestrings.presets.fields import PresetError
from vibestrings.presets.library import Library, slug
from vibestrings.progress import shown


def show(score, library):
    print(" - ".join(x for x in (score.title, score.composer) if x) or "Untitled")
    print(f"{len(score.bars)} bars, {len(score.order())} with the repeats; {tempo_of(score)}")
    for s in score.staves:
        print(f"{s.number:4d}  {s.name:32.32s} {s.notes:5d} notes, {note_name(s.lowest)} to {note_name(s.highest)}   {library.entries['instrument'][render.suggest(s)].name}")


def main():
    library = Library()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("score")
    p.add_argument("output", nargs="?", help="WAV file, or a folder with --staff all")
    p.add_argument("--staff", nargs="+", metavar="N", help="numbers of the staves, or all")
    p.add_argument("--instrument", choices=sorted(library.entries["instrument"]), metavar="ID", help="a preset: " + ", ".join(sorted(library.entries["instrument"])))
    p.add_argument("--room", choices=render.PLACES, default=render.DRY)
    p.add_argument("--bars", metavar="FIRST-LAST", help="numbers printed in the score")
    p.add_argument("--transpose", type=int, metavar="SEMITONES", help="without it, the staff moves by octaves if it is out of the range")
    p.add_argument("--speed", type=float, default=100.0, metavar="PERCENT")
    p.add_argument("--expression", type=float, default=100.0, metavar="PERCENT", help="0: as written, 200: twice the usual")
    p.add_argument("--humanize", type=float, default=50.0, metavar="PERCENT", help="small deviations of time, strength, pitch and vibrato. 0: none, 50: light, 200: a lot")
    p.add_argument("--seed", type=int, default=1, metavar="N", help="who plays: another number is another player, on every staff")
    p.add_argument("--play-with", choices=["bow", *(t.replace(" ", "-") for t in TECHNIQUES[1:])], default="bow",
                   help="a bowed instrument starts this way, until the score says something else (arco, pizz., col legno...). col-legno: the stick strikes; col-legno-tratto: it is drawn")
    p.add_argument("--mute", choices=["score", "on", "off"], default="score", help="of a bowed instrument. score: where con sord. and senza sord. are written")
    p.add_argument("--workers", type=int, help="processes; all the cores by default")
    args = p.parse_args()
    try:
        score = musicxml.read(args.score)
        if not args.output:
            return show(score, library)
        if not args.staff and len(score.staves) > 1:
            show(score, library)
            sys.exit("choose a staff with --staff")
        if not 10 <= args.speed <= 1000 or not 0 <= args.expression <= 200 or not 0 <= args.humanize <= 200 or not 0 <= args.seed <= 9999:
            sys.exit("--speed is between 10 and 1000, --expression and --humanize between 0 and 200, --seed between 0 and 9999")
        first, _, last = (args.bars or "").partition("-")
        reading = Reading(first or None, last or (first or None), args.transpose, args.speed / 100, args.expression / 100,
                          "" if args.play_with == "bow" else args.play_with.replace("-", " "), mute={"on": True, "off": False}.get(args.mute), human=args.humanize / 100, seed=args.seed)
        jobs = [((1,), Path(args.output))]
        if args.staff == ["all"]:
            Path(args.output).mkdir(parents=True, exist_ok=True)
            jobs = [((s.number,), Path(args.output) / f"{s.number:02d}_{slug(s.name)}.wav") for s in score.staves]
        elif args.staff:
            if not all(n.isdigit() and 1 <= int(n) <= len(score.staves) for n in args.staff):
                sys.exit(f"--staff takes numbers from 1 to {len(score.staves)}, or all")
            jobs = [(tuple(map(int, args.staff)), Path(args.output))]
        for staves, path in jobs:
            begin = time.perf_counter()
            id_ = args.instrument or render.suggest(score.staves[staves[0] - 1])
            doc = library.load("instrument", id_)
            strings, body = library.parts(doc)
            done = render.render(render.Request(args.score, staves, doc, strings, body, reading, args.room), lambda text: print(f"\r{shown(text):70s}", end="", flush=True), args.workers)
            render.write(path, done.sound)
            print(f"\r{path}: {doc['name']}, {done.report()}; computed in {time.perf_counter() - begin:.0f} s")
    except (PresetError, ScoreError, OSError) as error:
        sys.exit(f"\n{error}")


if __name__ == "__main__":
    main()
