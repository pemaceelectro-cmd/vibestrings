"""Play a MIDI file on plucked strings: classical or folk guitar, violin family pizzicato,
or electric guitar and bass, dry.

Usage: python python/tools/pluck_midi.py INPUT.mid OUTPUT.wav [--instrument cello]
           [--transpose SEMITONES] [--bars N] [--voices N ...] [--let-ring]
           [--pickup POSITION] [--volume 0-1] [--tone 0-1] [--sustainer] [--harmonic] [--slap]
           [--skip-unplayable] [--bridge-mass FACTOR] [--bridge-stiffness FACTOR] [--mute GRAMS]
Output: 48 kHz / 32-bit float WAV. All the tracks played are voices of the same instrument.
A note is stopped at the end written in the file, or when its string is plucked again;
with --let-ring, only when its string is plucked again. Every note is a run of the whole
instrument, so the free strings ring in sympathy; the runs are computed in parallel and
added up. Electric instruments (single-coils, humbuckers, split-bass, two-coil-bass, slap-bass, fretless-bass) give
the raw signal of their pickups, without amplifier; it is computed at 96 kHz. With --sustainer, an
electromagnetic sustainer drives each note instead of a pick; --harmonic reverses its polarity.
With --slap, a bass is slapped: thumb on the two low strings, finger that pulls the two high ones.
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np
import soundfile as sf
from midi_score import choose_strings, chosen_body, load, options
from scipy.signal import resample_poly
from render_samples import FINGER, GUITAR, NAIL, PICK, STR

from vibestrings.electric.circuit import Electronics
from vibestrings.electric.instruments import ELECTRIC
from vibestrings.exciters.pluck import BASS_FINGER, HARD_PICK
from vibestrings.exciters.sustainer import Sustainer
from vibestrings.performance import fingering
from vibestrings.performance.fingering import Neck
from vibestrings.performance.one_note import FS, FS_ELECTRIC, Plucked, by_ear, render_note
from vibestrings.resonators.modal_body import (
    cello_like_body,
    contrabass_like_body,
    folk_guitar_like_body,
    guitar_like_body,
    viola_like_body,
    violin_like_body,
)

__all__ = ["FS", "FS_ELECTRIC", "INSTRUMENTS", "Plucked", "by_ear", "perform", "plan", "render_note"]


def bowed_family(names, tuning, body, force, from_bridge, damping, hand):
    return Plucked(tuple(STR[k] for k in names), tuning, body, force, from_bridge, (FINGER,) * 4,
                   1.22, damping, hand=hand)


def electric(name, force, **kw):
    e = ELECTRIC[name]
    bass = e.neck == "bass"
    hand = dict(from_bridge=0.17, profile=(BASS_FINGER,) * 4, hand=fingering.CELLO) if bass else dict(
        from_bridge=0.12, profile=(PICK,) * 6, hand=fingering.GUITAR)
    # The pick or finger moves mostly along the plate.
    return Plucked(tuple(STR[k] for k in e.strings), e.tuning, None, force, angle=0.9, damping=6.0,
                   by="finger" if e.fretless else "fret", reach=20 if bass else 21,
                   top_reach=20 if bass else 21, ring=8.0, electric=e, **{**hand, **kw})


INSTRUMENTS = {
    "guitar": Plucked(tuple(GUITAR), (40, 45, 50, 55, 59, 64), guitar_like_body(6),
                      (3.0, 2.8, 2.6, 2.2, 2.2, 2.2), 0.13, (FINGER,) * 3 + (NAIL,) * 3, 0.5, 5.0,
                      by="fret", reach=19, hand=fingering.GUITAR),
    "folk": Plucked(tuple(STR[k] for k in ("bronze_e2", "bronze_a2", "bronze_d3", "bronze_g3",
                                           "steel_b3", "steel_e4")),
                    (40, 45, 50, 55, 59, 64), folk_guitar_like_body(6),
                    (2.6, 2.8, 2.8, 2.6, 2.6, 2.6), 0.12, (HARD_PICK,) * 6, 0.5, 6.0,
                    by="fret", reach=20, top_reach=20, hand=fingering.GUITAR, ring=6.0),
    "violin": bowed_family(("violin_g3", "violin_d4", "violin_a4", "violin_e5"), (55, 62, 69, 76),
                           violin_like_body(4), (1.8, 1.6, 1.5, 1.7), 0.095, 3.0, fingering.VIOLIN),
    "viola": bowed_family(("viola_c3", "viola_g3", "viola_d4", "viola_a4"), (48, 55, 62, 69),
                          viola_like_body(4), (2.0, 1.8, 1.6, 1.5), 0.105, 3.5, fingering.VIOLIN),
    "cello": bowed_family(("cello_c2", "cello_g2", "cello_d3", "cello_a3"), (36, 43, 50, 57),
                          cello_like_body(4), (2.2, 2.0, 1.8, 1.8), 0.17, 6.0, fingering.CELLO),
    "bass": bowed_family(("contrabass_e1", "contrabass_a1", "contrabass_d2", "contrabass_g2"),
                         (28, 33, 38, 43), contrabass_like_body(4), (4.5, 4.5, 4.2, 4.0), 0.30, 6.0, fingering.BASS),
    **{k: electric(k, (2.0, 2.0, 1.8, 1.6, 1.5, 1.4)) for k in ("single-coils", "humbuckers")},
    **{k: electric(k, (5.0, 5.0, 4.5, 4.0)) for k in ("split-bass", "two-coil-bass", "fretless-bass")},
    "slap-bass": electric("two-coil-bass", (5.0, 5.0, 4.5, 4.0), technique="slap"),
}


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
            body=None, controls=None,
            sustainer=None, harmonic=False, skip_unplayable=False, slap=False):
    """(sound, notes). controls: of the circuit of an electric instrument, see `Circuit`."""
    p = INSTRUMENTS[instrument]
    if body is not None:
        p = replace(p, body=body)
    if slap:
        p = replace(p, technique="slap")
    if sustainer:
        p = replace(p, sustainer=sustainer, harmonic=harmonic)
        let_ring = False
    groups, seconds, division, bar = load(path, transpose, bars, voices)
    neck = Neck(p.tuning, p.hand, p.reach, p.top_reach, skip=0.0)
    choose_strings(groups, neck, bar, skip_unplayable, division / seconds(division))
    starts, jobs = plan(groups, seconds, p, let_ring)
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        parts = list(pool.map(render_note, jobs, chunksize=4))
    fs = FS_ELECTRIC if p.electric else FS
    out = np.zeros((*parts[0].shape[:-1], max(int(t * fs) + x.shape[-1] for t, x in zip(starts, parts))))
    for t, x in zip(starts, parts):
        out[..., int(t * fs):int(t * fs) + x.shape[-1]] += x
    if p.electric:        # one circuit for all the notes: it is linear
        circuit = p.electric.circuit.turned(**(controls or {}))
        out = resample_poly(Electronics(p.electric.pickups, circuit, fs).process(out), FS, fs)
    return out, [n for g in groups for n in g]


def main():
    parser = options(__doc__, INSTRUMENTS, "guitar")
    parser.add_argument("--let-ring", action="store_true",
                        help="a note rings until its string is plucked again")
    parser.add_argument("--pickup", help="switch position of an electric instrument, such as neck")
    parser.add_argument("--volume", type=float, help="of an electric instrument, 0 to 1")
    parser.add_argument("--tone", type=float, help="of an electric instrument, 0 to 1")
    parser.add_argument("--sustainer", action="store_true", help="drive an electric instrument with a sustainer")
    parser.add_argument("--harmonic", action="store_true", help="reverse the polarity of the sustainer")
    parser.add_argument("--slap", action="store_true", help="slap an electric bass")
    args = parser.parse_args()
    controls = {k: v for k, v in (("volume", args.volume), ("tone", args.tone)) if v is not None}
    e = INSTRUMENTS[args.instrument].electric
    if (controls or args.pickup) and not e:
        parser.error("this instrument has no pickup")
    if (args.sustainer or args.harmonic) and not e:
        parser.error("the sustainer needs steel strings: choose an electric instrument")
    if args.slap and not (e and e.board):
        parser.error("only an electric bass can be slapped")
    if (args.sustainer or args.harmonic) and (args.slap or INSTRUMENTS[args.instrument].technique == "slap"):
        parser.error("a string is slapped or driven by the sustainer, not both")
    if args.pickup:
        if args.pickup not in e.positions:
            parser.error(f"--pickup is one of: {', '.join(e.positions)}")
        controls["selected"] = e.positions[args.pickup]
    out, notes = perform(args.midi, args.instrument, args.transpose, args.bars, args.voices,
                         args.let_ring, chosen_body(args), controls,
                         Sustainer() if args.sustainer or args.harmonic else None, args.harmonic,
                         args.skip_unplayable, args.slap)
    if not np.all(np.isfinite(out)):
        raise RuntimeError("non-finite output")
    sf.write(args.wav, 0.89 * out / np.max(np.abs(out)), FS, subtype="FLOAT")
    print(f"{args.wav}: {len(notes)} notes, {len(out) / FS:.1f} s")


if __name__ == "__main__":
    main()
