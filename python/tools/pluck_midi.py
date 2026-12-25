"""Play a MIDI file on plucked strings: classical or folk guitar, or violin family pizzicato, dry.

Usage: python python/tools/pluck_midi.py INPUT.mid OUTPUT.wav [--instrument cello]
           [--transpose SEMITONES] [--bars N] [--voices N ...] [--let-ring]
           [--bridge-mass FACTOR] [--bridge-stiffness FACTOR] [--mute GRAMS]
Output: 48 kHz / 32-bit float WAV. All the tracks played are voices of the same instrument.
A note is stopped at the end written in the file, or when its string is plucked again;
with --let-ring, only when its string is plucked again. Every note is a run of the whole
instrument, so the free strings ring in sympathy; the runs are computed in parallel and
added up.
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace

import numpy as np
import soundfile as sf
from midi_score import choose_strings, chosen_body, load, options
from render_samples import FINGER, GUITAR, NAIL, PICK, STR, Damp, Pluck

from vibestrings.exciters.finger import PitchCurve
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.resonators.modal_body import (
    ModalBody,
    cello_like_body,
    contrabass_like_body,
    folk_guitar_like_body,
    guitar_like_body,
    viola_like_body,
    violin_like_body,
)

FS = 48000


@dataclass(frozen=True)
class Plucked:
    strings: tuple
    tuning: tuple            # MIDI notes of the open strings
    body: ModalBody
    force: tuple             # N, per string, at velocity 100
    from_bridge: float       # m, plucking point
    profile: tuple           # per string
    angle: float             # rad, 0 = perpendicular to the plate
    damping: float           # N s/m, hand that stops a string
    by: str = "finger"       # what stops the string: "fret" or "finger"
    reach: int = 9           # semitones above the open string, 12 on the highest one
    span: int = 5            # semitones under the hand
    spread: float = 0.018    # s, between the notes of a chord, low strings first
    ring: float = 5.0        # s, longest note


def bowed_family(names, tuning, body, force, from_bridge, damping, span):
    return Plucked(tuple(STR[k] for k in names), tuning, body, force, from_bridge, (FINGER,) * 4,
                   1.22, damping, span=span)


INSTRUMENTS = {
    "guitar": Plucked(tuple(GUITAR), (40, 45, 50, 55, 59, 64), guitar_like_body(6),
                      (3.0, 2.8, 2.6, 2.2, 2.2, 2.2), 0.13, (FINGER,) * 3 + (NAIL,) * 3, 0.5, 5.0,
                      by="fret", reach=12, span=4),
    "folk": Plucked(tuple(STR[k] for k in ("bronze_e2", "bronze_a2", "bronze_d3", "bronze_g3",
                                           "steel_b3", "steel_e4")),
                    (40, 45, 50, 55, 59, 64), folk_guitar_like_body(6),
                    (2.6, 2.8, 2.8, 2.6, 2.6, 2.6), 0.12, (PICK,) * 6, 0.5, 6.0,
                    by="fret", reach=12, span=4, ring=6.0),
    "violin": bowed_family(("violin_g3", "violin_d4", "violin_a4", "violin_e5"), (55, 62, 69, 76),
                           violin_like_body(4), (1.8, 1.6, 1.5, 1.7), 0.095, 3.0, 5),
    "viola": bowed_family(("viola_c3", "viola_g3", "viola_d4", "viola_a4"), (48, 55, 62, 69),
                          viola_like_body(4), (2.0, 1.8, 1.6, 1.5), 0.105, 3.5, 5),
    "cello": bowed_family(("cello_c2", "cello_g2", "cello_d3", "cello_a3"), (36, 43, 50, 57),
                          cello_like_body(4), (2.2, 2.0, 1.8, 1.8), 0.17, 6.0, 4),
    "bass": bowed_family(("contrabass_e1", "contrabass_a1", "contrabass_d2", "contrabass_g2"),
                         (28, 33, 38, 43), contrabass_like_body(4), (4.5, 4.5, 4.2, 4.0), 0.30, 6.0, 2),
}


def by_ear(strings, body, axis, partials=5):
    """Offsets (cents) that put the first partials in tune on average.

    `PreparedStrings` puts the fundamental in tune. Next to a resonance of the body, the bridge pulls
    the fundamental alone, and the note would then be heard sharp or flat with its other partials.
    """
    offsets = []
    k = np.arange(1, partials + 1)
    for i, s in enumerate(strings):
        y = body.admittance(k * s.f0, FS, 2 * i + axis, 2 * i + axis) * s.impedance
        shift = 1200 / np.log(2) * np.angle((1 - y) / (1 + y)) / (2 * np.pi * k)
        offsets.append(shift[0] - np.mean(shift))
    return offsets


def render_note(job):
    """One pluck. job: (Plucked, string, fingers, force, damping time, pitch bends).

    fingers: per string, semitones above the open string held when the note starts.
    """
    p, string, fingers, force, stop, bends = job
    strings = [s.stopped(s.f0 * 2 ** (x / 12), by=p.by) if x else s
               for s, x in zip(p.strings, fingers)]
    # The hand stays at its place when the string is shorter, but not past its middle.
    position = [min(p.from_bridge / s.length, 0.45) for s in strings]
    # In tune along the axis that is pulled the most.
    axis = int(p.angle > 0.8)
    offsets = by_ear(strings, p.body, axis) if p.by == "fret" else None
    prepared = PreparedStrings(strings, FS, p.body, position, tuning_cents=offsets, tuning_axis=axis)
    events = [Pluck(0.0, string, force, angle=p.angle, profile=p.profile[string])]
    ring = p.ring
    if stop < p.ring:
        events.append(Damp(stop, string, p.damping))
        ring = min(ring, stop + 1.2)
    if bends:
        # Trills are slurred: the finger strikes and leaves in 8 ms.
        curve, level = [(0.0, 0.0)], 0.0
        for t, up in bends:
            if t > curve[-1][0] + 0.005:
                curve += [(t - 0.004, level), (t + 0.004, 100.0 * up)]
                level = 100.0 * up
        events.append(PitchCurve(string, tuple(curve)))
    pressure, _ = StringSimulator(prepared).render(int(ring * FS), events)
    n = min(len(pressure), int(0.3 * FS))
    pressure[-n:] *= 0.5 * (1 + np.cos(np.linspace(0, np.pi, n)))
    return pressure


def plan(groups, seconds, p, let_ring=False):
    """Start time and render job of each note."""
    notes = []
    for g in groups:
        for k, n in enumerate(g):
            n.start = seconds(n.on) + p.spread * k
            n.end = max(seconds(n.off), n.start + 0.05)
            notes.append(n)
    starts = np.array([n.start for n in notes])
    starts, jobs = starts - starts.min(), []
    for i, n in enumerate(notes):
        later = next((m.start for m in notes[i + 1:] if m.string == n.string), np.inf)
        stop = later if let_ring else min(n.end, later)
        fingers = [0] * len(p.strings)
        for m in notes:
            if m.on <= n.on < m.off:
                fingers[m.string] = m.pitch - p.tuning[m.string]
        fingers[n.string] = n.pitch - p.tuning[n.string]
        inner = any(m.on == n.on and m.voice < n.voice for m in notes[max(0, i - 6):i + 7])
        force = p.force[n.string] * max(0.1, n.velocity / 100) * (0.85 if inner else 1.0)
        bends = tuple((seconds(t) - seconds(n.on), x) for t, x in n.bends)
        jobs.append((p, n.string, tuple(fingers), force, stop - n.start, bends))
    return starts, jobs


def perform(path, instrument="guitar", transpose=0, bars=None, voices=None, let_ring=False,
            body=None):
    """(sound, notes)."""
    p = INSTRUMENTS[instrument]
    if body is not None:
        p = replace(p, body=body)
    groups, seconds, _, bar = load(path, transpose, bars, voices)
    choose_strings(groups, p.tuning, p.reach, p.span, skip=0.0, bar=bar)
    starts, jobs = plan(groups, seconds, p, let_ring)
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        parts = list(pool.map(render_note, jobs, chunksize=4))
    out = np.zeros(max(int(t * FS) + len(x) for t, x in zip(starts, parts)))
    for t, x in zip(starts, parts):
        out[int(t * FS):int(t * FS) + len(x)] += x
    return out, [n for g in groups for n in g]


def main():
    parser = options(__doc__, INSTRUMENTS, "guitar")
    parser.add_argument("--let-ring", action="store_true",
                        help="a note rings until its string is plucked again")
    args = parser.parse_args()
    out, notes = perform(args.midi, args.instrument, args.transpose, args.bars, args.voices,
                         args.let_ring, chosen_body(args))
    if not np.all(np.isfinite(out)):
        raise RuntimeError("non-finite output")
    sf.write(args.wav, 0.89 * out / np.max(np.abs(out)), FS, subtype="FLOAT")
    print(f"{args.wav}: {len(notes)} notes, {len(out) / FS:.1f} s")


if __name__ == "__main__":
    main()
