"""Render a short listening tour: played phrases, one WAV and its cue list.

Usage: python python/tools/render_demo.py OUTPUT.wav
Sections are levelled to the same loudness, so levels between sections are not physical.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import soundfile as sf
from render_samples import FINGER, FS, GUITAR, NAIL, PICK, STR, Damp, Pluck, fade_end, play

CHORDS = {  # fret per string, low E first; None = not played
    "Am": (None, 0, 2, 2, 1, 0), "F": (1, 3, 3, 2, 1, 1),
    "C": (None, 3, 2, 0, 1, 0), "G": (3, 2, 0, 0, 0, 3),
}
STOP = 5.0  # damper resistance, N s/m


def stopped(string, semitones, by="fret"):
    return string.stopped(string.f0 * 2 ** (semitones / 12), by=by) if semitones else string


def mix(parts):
    """Sum (start time, signal) pairs."""
    out = np.zeros(max(int(t * FS) + len(x) for t, x in parts))
    for t, x in parts:
        out[int(t * FS):int(t * FS) + len(x)] += x
    return out


def chord(name, plucks, stop, ring):
    """plucks: (time, string, force, profile). All strings are damped at `stop`."""
    strings = [stopped(s, k or 0) for s, k in zip(GUITAR, CHORDS[name])]
    events = [Pluck(t, i, f, angle=0.5, profile=p) for t, i, f, p in plucks]
    events += [Damp(0.0, i, STOP) for i, k in enumerate(CHORDS[name]) if k is None]
    if stop is not None:
        events += [Damp(stop, i, STOP) for i in range(6)]
    return play(strings, events, ring)


def guitar_arpeggio():
    step, parts = 0.27, []
    bass = {"Am": 1, "F": 0, "C": 1, "G": 0}
    for bar, name in enumerate(("Am", "F", "C", "G", "Am")):
        order = (bass[name], 3, 4, 5, 4, 3, 4, 3)
        last = bar == 4
        plucks = [(0.03 + step * k, i, 3.0 if k == 0 else 1.9 + 0.3 * (k == 3),
                   FINGER if k == 0 else NAIL) for k, i in enumerate(order)]
        end = 8 * step
        parts.append((bar * end, chord(name, plucks[:6] if last else plucks,
                                       None if last else end + 0.02, 5.0 if last else end + 0.6)))
    return mix(parts)


def guitar_strums():
    parts, bar = [], 1.5
    for k, name in enumerate(("Am", "F", "C", "G", "C")):
        first = 1 if CHORDS[name][0] is None else 0
        last = k == 4
        down = [(0.03 + 0.014 * (i - first), i, 3.2, PICK) for i in range(first, 6)]
        up = [(0.03 + bar / 2 + 0.01 * (5 - i), i, 2.0, PICK) for i in range(5, 2, -1)]
        parts.append((k * bar, chord(name, down if last else down + up,
                                     None if last else bar + 0.02, 4.0 if last else bar + 0.5)))
    return mix(parts)


def line(notes, by, position, force, profile, body=False):
    """Monophonic line. notes: (string id, semitones, start, duration, accent).

    Each note is damped at its end, except the last, which rings and is faded out.
    """
    parts = []
    for i, (name, k, start, length, accent) in enumerate(notes):
        events = [Pluck(0.03, 0, force * accent, profile=profile)]
        if i < len(notes) - 1:
            events.append(Damp(0.03 + length, 0, STOP))
            x = fade_end(play([stopped(STR[name], k, by)], events, length + 0.35, body, position))
        else:
            x = play([stopped(STR[name], k, by)], events, 3.5, body, position)
            n = int(1.5 * FS)
            x[-n:] *= 0.5 * (1 + np.cos(np.linspace(0, np.pi, n)))
        parts.append((start, x))
    return mix(parts)


def electric():
    e, a, d, b = "wound_steel_e2", "wound_steel_a2", "wound_steel_d3", "steel_b3"
    seq = ((e, 0, 2), (e, 3, 1), (a, 0, 1), (a, 2, 2), (d, 0, 1), (d, 2, 1),
           (e, 0, 2), (d, 2, 1), (d, 0, 1), (a, 2, 1), (a, 0, 1), (b, 0, 1), (b, 3, 1), (e, 0, 8))
    notes, t = [], 0.0
    for name, k, n in seq:
        notes.append((name, k, t, 0.21 * n, 1.2 if n > 1 else 1.0))
        t += 0.21 * n
    return line(notes, "fret", 0.12, 2.0, PICK)


def bass(string):
    seq = ((0, 2), (0, 1), (7, 1), (10, 2), (12, 2), (5, 2), (5, 1), (7, 1), (0, 6))
    notes, t = [], 0.0
    for k, n in seq:
        notes.append((string, k, t, 0.24 * n - 0.02, 1.0))
        t += 0.24 * n
    return line(notes, "fret", 0.17, 4.0, FINGER)


def cello():
    c, a = "cello_c2", "cello_a3"
    seq = ((c, 0, 2), (c, 7, 1), (a, 0, 1), (a, 3, 2), (a, 2, 1), (a, 0, 1),
           (c, 5, 2), (a, 3, 1), (a, 7, 1), (a, 5, 2), (c, 0, 6))
    notes, t = [], 0.0
    for name, k, n in seq:
        notes.append((name, k, t, 0.36 * n + 0.1, 1.0))
        t += 0.36 * n
    return line(notes, "finger", 0.22, 4.0, FINGER, body=True)


def single_notes(names, forces, profiles, seconds=2.2, same_level=False):
    parts = [fade_end(play([STR[n]], [Pluck(0.03, 0, f, profile=p)], seconds))
             for n, f, p in zip(names, forces, profiles)]
    if same_level:
        parts = [x / np.max(np.abs(x)) for x in parts]
    return np.concatenate(parts)


def touch():
    return single_notes(["nylon_g3"] * 3, [2.5] * 3, [FINGER, NAIL, PICK])


def dynamics():
    return single_notes(["wound_nylon_d3"] * 3, [0.6, 1.8, 5.0], [FINGER] * 3)


def materials():
    return single_notes(["nylon_e4", "steel_e4", "gut_a3", "steel_wire_c3"],
                        [2.0, 2.0, 4.0, 10.0], [NAIL, NAIL, NAIL, PICK], same_level=True)


def bass_round():
    return bass("bass_e1")


def bass_flat():
    return bass("bass_e1_flat")


SECTIONS = [guitar_arpeggio, guitar_strums, electric, bass_round, bass_flat, cello,
            touch, dynamics, materials]


def section(k):
    return fade_end(SECTIONS[k]())


def loud_level(x):
    """RMS of the louder half of 50 ms blocks."""
    n = FS // 20
    power = np.sort(np.mean(x[: len(x) // n * n].reshape(-1, n) ** 2, axis=1))
    return np.sqrt(np.mean(power[len(power) // 2:]))


def main():
    with ProcessPoolExecutor(4) as pool:
        parts = list(pool.map(section, range(len(SECTIONS))))
    parts = [x / loud_level(x) for x in parts]
    gain = 10 ** (-1 / 20) / max(np.max(np.abs(x)) for x in parts)
    out, t = [], 0.0
    for f, x in zip(SECTIONS, parts):
        if not np.all(np.isfinite(x)):
            raise RuntimeError(f"{f.__name__}: non-finite output")
        print(f"{int(t // 60)}:{t % 60:04.1f}  {f.__name__:16s} peak {20 * np.log10(gain * np.max(np.abs(x))):.1f} dB")
        out += [gain * x, np.zeros(int(0.6 * FS))]
        t += len(x) / FS + 0.6
    sf.write(sys.argv[1], np.concatenate(out), FS, subtype="PCM_24")


if __name__ == "__main__":
    main()
