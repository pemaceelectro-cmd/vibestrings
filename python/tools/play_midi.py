"""Play a MIDI file with a bow, on the violin, viola, cello or double bass, dry.

Usage: python python/tools/play_midi.py INPUT.mid OUTPUT.wav [--instrument cello]
           [--transpose SEMITONES] [--bars N] [--voices N ...]
           [--skip-unplayable] [--bridge-mass FACTOR] [--bridge-stiffness FACTOR] [--mute GRAMS]
Output: 48 kHz / 32-bit float WAV. All the tracks played are voices of the same instrument.
The bowing is chosen by `vibestrings.performance.bowing`.
The piece is cut at bar lines and the parts are computed in parallel.
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np
import soundfile as sf
from bow_player import FS_OUT
from midi_score import choose_strings, chosen_body, load, options
from render_bowed_contrabass import PLAYER as CONTRABASS
from render_quartet import CELLO, VIOLA, VIOLIN

from vibestrings.performance import fingering
from vibestrings.performance.bowed import Style
from vibestrings.performance.bowing import Bowed, beside, gestures, play_part, schedule  # noqa: F401
from vibestrings.performance.fingering import Neck


# Forces and shortest attacks of the bow per string, low ones first: a thick string started fast, or pressed hard, scratches for
# 0.1 to 0.4 s before its waves settle. A bow that is too light, or too near the bridge, makes loud or short notes speak at the octave.
# The grip is the scratch that is wanted on the loudest notes: the thin strings settle sooner, and need more to be heard.
STYLES = {
    "violin": Style(replace(VIOLIN, force=(0.38, 0.60, 0.41, 0.23), least_attack=(0.16, 0.085, 0.0, 0.0), grip=(0.8, 0.8, 3.0, 4.0)), fingering.VIOLIN, 0.20, 3.3),
    "viola": Style(replace(VIOLA, force=(0.65, 0.54, 0.43, 0.54), least_attack=(0.18, 0.11, 0.08, 0.0), grip=(0.8, 0.8, 1.2, 3.5)), fingering.VIOLIN, 0.20, 3.0),
    "cello": Style(replace(CELLO, force=(0.60, 0.68, 0.72, 0.75), least_attack=(0.20, 0.13, 0.10, 0.08), grip=(0.6, 0.8, 0.9, 0.5)), fingering.CELLO, 0.22, 3.0),
    "bass": Style(replace(CONTRABASS, force=(1.70, 2.20, 1.60, 1.14), least_attack=(0.30, 0.19, 0.14, 0.10), distance=(0.19, 0.17, 0.17, 0.17),
                          grip=(0.8, 0.8, 0.8, 0.6), landing=(0.3, 0.5)), fingering.BASS, 0.25, 2.5),
}


def perform(path, instrument="violin", transpose=0, bars=None, voices=None, body=None, skip_unplayable=False):
    """(sound, notes of each part, their tuning errors)."""
    style = STYLES[instrument]
    if body is not None:
        style = replace(style, player=replace(style.player, body=body))
    groups, seconds, division, bar = load(path, transpose, bars, voices)
    groups = [[Bowed(**vars(n)) for n in g] for g in groups]
    choose_strings(groups, Neck(style.player.open, style.hand, style.player.reach, style.player.top_reach), bar, skip_unplayable, division / seconds(division))
    schedule(groups, seconds, division, style)
    count = 0
    for g in groups:
        for n in g:
            n.bends = [(seconds(t), x) for t, x in n.bends]
            count += 1
    # Cut where a bar starts and no note is held over.
    workers = os.cpu_count() or 1
    jobs, now, size = [], [], min(count / (2 * workers), 40)
    for g in groups:
        free = all(n.off <= g[0].on for n in now)
        if now and g[0].on // bar != now[-1].on // bar and free and len(now) >= size:
            jobs.append(now)
            now = []
        now = now + g
    jobs.append(now)
    jobs = [(style, part, min(n.start for n in part) - 0.05, k) for k, part in enumerate(jobs)]
    with ProcessPoolExecutor(workers) as pool:
        done = list(pool.map(play_part, jobs))
    first = done[0][0]
    out = np.zeros(int(max(s - first + len(x) / FS_OUT for s, x, *_ in done) * FS_OUT) + 1)
    for start, x, *_ in done:
        i = round((start - first) * FS_OUT)
        out[i:i + len(x)] += x[:len(out) - i]
    return out, [j[1] for j in jobs], [d[2] for d in done]


def main():
    args = options(__doc__, STYLES, "violin").parse_args()
    out, _, errors = perform(args.midi, args.instrument, args.transpose, args.bars, args.voices,
                             chosen_body(args), args.skip_unplayable)
    if not np.all(np.isfinite(out)):
        raise RuntimeError("non-finite output")
    sf.write(args.wav, 0.89 * out / np.max(np.abs(out)), FS_OUT, subtype="FLOAT")
    off = np.concatenate(errors)
    off = off[np.isfinite(off)]
    report = (f"{len(off)} notes measured, {np.sqrt(np.mean(off**2)):.1f} cents rms, "
              f"worst {np.max(np.abs(off)):.0f}" if len(off) else "no note long enough to measure")
    print(f"{args.wav}: {len(out) / FS_OUT:.1f} s; {report}")


if __name__ == "__main__":
    main()
