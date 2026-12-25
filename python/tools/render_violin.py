"""Render a short violin pizzicato piece (original), dry, 48 kHz / 24-bit WAV.

Usage: python python/tools/render_violin.py OUTPUT.wav
Every note is a run of the whole violin, so the open strings ring in sympathy.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import soundfile as sf
from render_samples import FINGER, FS, STR, Damp, Pluck

from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.resonators.modal_body import violin_like_body

VIOLIN = [STR[k] for k in ("violin_g3", "violin_d4", "violin_a4", "violin_e5")]
G, D, A, E = range(4)
FORCE = (1.8, 1.6, 1.5, 1.7)      # N, a medium pizzicato on each string
FROM_BRIDGE = 0.095               # m, plucking point over the end of the fingerboard


def render_note(job):
    """One note: (string, semitones above open, start, strength, damping time or None)."""
    string, semitones, _, strength, stop = job
    strings = list(VIOLIN)
    if semitones:
        s = strings[string]
        strings[string] = s.stopped(s.f0 * 2 ** (semitones / 12), by="finger")
    prepared = PreparedStrings(strings, FS, violin_like_body(4),
                               FROM_BRIDGE / strings[string].length)
    # The finger pulls mostly along the top, 70 degrees from its normal.
    events = [Pluck(0.0, string, FORCE[string] * strength, angle=1.22, profile=FINGER)]
    ring = 3.0
    if stop is not None:
        events.append(Damp(stop, string, 3.0))
        ring = min(ring, stop + 1.2)
    pressure, _ = StringSimulator(prepared).render(int(ring * FS), events)
    n = min(len(pressure), int(0.3 * FS))
    pressure[-n:] *= 0.5 * (1 + np.cos(np.linspace(0, np.pi, n)))
    return pressure


def score():
    """(string, semitones, start, strength) for each note."""
    notes, t, step = [], 0.05, 0.21

    def run(items):
        nonlocal t
        for length, strength, *chord in items:
            for k, (string, semitones) in enumerate(chord):
                notes.append((string, semitones, t + 0.018 * k, strength))
            t += length * step

    # Open strings, then a rolled G major chord.
    run([(3, 1.0, (s, 0)) for s in (G, D, A)] + [(4, 1.0, (E, 0))])
    run([(6, 0.7, (G, 0), (D, 0), (A, 2), (E, 3))])
    # A light dance tune in G.
    run([(2, 1.1, (G, 0)), (1, 0.8, (A, 2)), (1, 0.8, (A, 5)), (2, 1.1, (E, 3)), (1, 0.8, (E, 2)),
         (1, 0.8, (E, 0)), (2, 1.1, (D, 0)), (1, 0.8, (A, 3)), (1, 0.8, (A, 0)), (2, 1.1, (D, 4)),
         (1, 0.8, (D, 5)), (1, 0.8, (A, 0)),
         (2, 1.1, (G, 5)), (1, 0.8, (A, 3)), (1, 0.8, (E, 0)), (2, 1.1, (E, 3)), (1, 0.8, (E, 5)),
         (1, 0.8, (E, 7)), (2, 0.8, (G, 7), (A, 5), (E, 5)), (1, 0.7, (E, 2)), (1, 0.7, (A, 3)),
         (4, 0.8, (G, 0), (D, 0), (A, 2), (E, 3))])
    # A slower phrase in E minor, soft to loud.
    run([(3, 0.7, (D, 2)), (3, 0.8, (D, 5)), (3, 0.9, (A, 2)), (6, 0.8, (E, 0)), (3, 0.7, (A, 5)),
         (3, 0.7, (A, 2)), (3, 0.9, (E, 3)), (6, 1.1, (E, 7)), (3, 0.8, (E, 2)),
         (12, 0.85, (G, 9), (D, 5), (A, 2), (E, 0))])
    return notes


def main():
    notes = score()
    jobs = []
    for i, (string, semitones, start, strength) in enumerate(notes):
        later = [n[2] for n in notes[i + 1:] if n[0] == string]
        jobs.append((string, semitones, start, strength, later[0] - start if later else None))
    with ProcessPoolExecutor(4) as pool:
        parts = list(pool.map(render_note, jobs))
    out = np.zeros(max(int(j[2] * FS) + len(x) for j, x in zip(jobs, parts)))
    for job, x in zip(jobs, parts):
        start = int(job[2] * FS)
        out[start:start + len(x)] += x
    if not np.all(np.isfinite(out)):
        raise RuntimeError("non-finite output")
    out *= 10 ** (-1 / 20) / np.max(np.abs(out))
    sf.write(sys.argv[1], out, FS, subtype="PCM_24")
    print(f"{len(notes)} notes, {len(out) / FS:.1f} s")


if __name__ == "__main__":
    main()
