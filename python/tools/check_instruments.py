"""Play every note of the instruments, and say how far each is heard from its pitch and how even the levels are.

    python python/tools/check_instruments.py violin grand_piano
    python python/tools/check_instruments.py --all --velocity 60

Every stop of every string is played, or every key: dry, without vibrato. The pitch is the mean of the first six partials, each with the
weight of its amplitude, against the partials of the stiff string (exact multiples under a bow). An instrument is the id of a preset.
"""
import argparse
import multiprocessing
import os
import sys
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np  # noqa: E402

from vibestrings.calibration.pitch import heard_cents  # noqa: E402
from vibestrings.live import rig  # noqa: E402
from vibestrings.presets.library import Library  # noqa: E402


def key(kit, note, velocity):
    """One key of a piano or harpsichord: cents, RMS."""
    keyboard = kit.parts[kit.kind]
    if kit.kind == "piano":
        strings = [keyboard.strings[i] for i in keyboard.groups[note - 20]]
        partials = np.mean([s.partial_frequency(rig.HEARD) for s in strings], 0)
    else:                                            # the pitch of the lower choir of 8 feet
        partials = keyboard.strings[keyboard.of_key[note - 28][0]].partial_frequency(rig.HEARD)
    clock = rig.Clock(kit, 256)
    clock.voice.note_on(note, velocity)
    x = clock.run(0.6).mean(0)[int(0.08 * kit.fs):]
    return heard_cents(x, kit.fs, partials), float(np.sqrt(np.mean(x**2)))


def some(job):
    kit, notes, velocity = job
    return [rig.take(kit, *n, velocity) if isinstance(n, tuple) else key(kit, n, velocity) for n in notes]


def check(kit, velocity, work):
    """(name of each note, cents, level in dB)."""
    if kit.kind in ("piano", "harpsichord"):
        notes = list(range(kit.lowest, kit.highest + 1))
        names = [f"note {n}" for n in notes]
    else:
        notes = [(s, stop) for s, reach in enumerate(kit.parts["bank"].reach) for stop in range(reach + 1)]
        names = [f"string {s + 1} + {stop}" for s, stop in notes]
    parts = [slice(j, None, 16) for j in range(16)]
    found = np.zeros((len(notes), 2))
    for part, some_of_them in zip(parts, work(some, [(kit, notes[p], velocity) for p in parts])):
        if some_of_them:
            found[part] = some_of_them
    return names, found[:, 0], 20 * np.log10(np.maximum(found[:, 1], 1e-12))


def main():
    library = Library()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("instruments", nargs="*")
    parser.add_argument("--all", action="store_true", help="every instrument of the library")
    parser.add_argument("--velocity", type=int, default=80)
    a = parser.parse_args()
    ids = [e.id for e in library.list("instrument")] if a.all else a.instruments
    if not ids:
        parser.error("name an instrument, or use --all")
    print(f"{'':24s}{'notes':>6s}{'median':>8s}{'95 %':>7s}{'worst':>7s}{'> 1 cent':>10s}{'level':>9s}")
    with ProcessPoolExecutor(max(1, min(8, (os.cpu_count() or 2) - 1)), multiprocessing.get_context("spawn")) as pool:
        for one in ids:
            doc = library.load("instrument", one)
            names, off, level = check(rig.load(doc, *library.parts(doc), pool.map), a.velocity, pool.map)
            size = np.abs(off)
            print(f"{one:24s}{len(off):6d}{np.median(size):8.2f}{np.percentile(size, 95):7.1f}{size.max():7.1f}{np.sum(size > 1):10d}"
                  f"{np.std(level):6.1f} dB", flush=True)
            far = [i for i in np.argsort(-size)[:5] if size[i] > 1]
            if far:
                print("    " + ", ".join(f"{names[i]}: {off[i]:+.1f}" for i in far), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
