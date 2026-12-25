"""Render the bowed violin, dry, 48 kHz / 24-bit WAV (computed at 96 kHz).

Usage: python python/tools/render_bowed_violin.py OUTPUT_DIR
Writes a short original piece, a file that compares bow settings on one note, and one
that compares a single contact point with the full width of the hair.
Each phrase is one run of the whole violin: slurs, vibrato and bow changes act on
strings that keep ringing.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import soundfile as sf
from render_samples import STR, fade_end
from scipy.signal import resample_poly

from vibestrings.calibration.pitch import cents, partial_frequency
from vibestrings.exciters.bow import Bow, BowStroke
from vibestrings.exciters.finger import PitchCurve
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.resonators.modal_body import violin_like_body

FS_OUT, FS = 48000, 96000
OPEN = (55, 62, 69, 76)           # MIDI notes of G3, D4, A4, E5
# A finger is on the string for most notes: finger losses everywhere.
VIOLIN = [replace(STR[k], eta_friction=3 * STR[k].eta_friction)
          for k in ("violin_g3", "violin_d4", "violin_a4", "violin_e5")]
FORCE = (0.70, 0.62, 0.50, 0.40)  # N, mezzo forte, bow 30 mm from the bridge


@dataclass(frozen=True)
class Note:
    pitch: int            # MIDI
    beats: float
    level: float = 1.0    # 1 = mezzo forte; changes speed and force together
    slur: bool = False    # same bow as the note before
    vibrato: float = 1.0
    string: int | None = None
    gap: float = 0.0      # share of the note with the bow stopped at its end


def choose_string(note):
    if note.string is not None:
        return note.string
    fitting = [s for s in range(4) if 1 <= note.pitch - OPEN[s] <= 9]
    return fitting[-1] if fitting else int(np.argmax([note.pitch == p for p in OPEN]))


def bow_phrase(notes, beat, seed=0, corrections=None):
    """Events for a list of notes: bow strokes and pitch curves, and the duration.

    corrections: cents added to each note by the finger, see `listen`.
    """
    corrections = np.zeros(len(notes)) if corrections is None else corrections
    rng = np.random.default_rng(seed)
    events, curves, t, direction = [], {s: [] for s in range(4)}, 0.05, 1.0
    points, last = [], None                      # stroke being built, and its string

    def close():
        nonlocal points
        if points:
            time, speed, _ = points[-1]
            points.append((time + 0.03, 0.8 * speed, 0.0))
            events.append(BowStroke(last, tuple(points)))
        points = []

    for k, n in enumerate(notes):
        s, length = choose_string(n), n.beats * beat
        semitones = n.pitch - OPEN[s]
        if s != last:
            close()
        if not n.slur:
            direction = -direction
        speed = 0.24 * n.level**0.7 * direction
        # Same place in the playable range when the string is shorter.
        force = FORCE[s] * n.level**0.8 * 2 ** (-semitones / 24)
        fast = min(0.035, 0.2 * length)
        end = t + length * (1 - n.gap)
        start = max(t, points[-1][0] + 1e-3) if points else t
        if not points:
            points.append((start, 0.3 * speed if n.slur else 0.0, 0.5 * force))
        elif not n.slur:
            points.append((start + 0.3 * fast, 0.0, 0.6 * force))
        # Lighter while the note forms: heavy attacks scratch longer.
        points.append((start + fast, 0.9 * speed, (1.0 if n.slur else 0.85) * force))
        points.append((start + max(fast + 0.01, 0.45 * (end - start)), speed, 1.05 * force))
        points.append((end - 0.25 * fast, 0.85 * speed, 0.9 * force))
        if n.gap:
            points.append((end, 0.0, 0.7 * force))
        # Left hand: lands in 8 ms, then vibrato grows, mostly below the note.
        base = 100.0 * semitones + rng.normal(0, 2.0) + corrections[k]
        c = curves[s]
        if c and c[-1][0] >= t - 0.008:
            c.pop()
        if c:
            c.append((t - 0.004, c[-1][1]))
        else:
            c.append((0.0, base))
        c.append((t + 0.004, base))
        depth = 13.0 * n.vibrato * (semitones > 0) * min(1.0, length / 0.5)
        rate, phase = rng.normal(5.7, 0.15), 0.0
        steps = np.arange(0.012, length - 0.012, 0.008)
        grow = np.clip((steps - 0.08) / 0.25, 0, 1)
        phase = 2 * np.pi * rate * steps
        c.extend(zip((t + steps).tolist(),
                     (base - depth * grow * (0.35 + np.sin(phase))).tolist()))
        last, t = s, t + length
    close()
    events += [PitchCurve(s, tuple(c)) for s, c in curves.items() if c]
    return events, t


def listen(notes, beat, seed, **kw):
    """Correct the finger as a player does by ear: cents to add to each note.

    Bow force flattens a note, by an amount that depends on string and pitch. The phrase
    is played once without vibrato and the pitch of each note is measured.
    """
    events, end = bow_phrase([replace(n, vibrato=0.0) for n in notes], beat, seed)
    x = play(events, end + 0.2, **kw)
    out, t = [], 0.05
    for n in notes:
        length = n.beats * beat * (1 - n.gap)
        target = 440 * 2 ** ((n.pitch - 69) / 12)
        part = x[int((t + 0.35 * length) * FS_OUT):int((t + 0.95 * length) * FS_OUT)]
        off = 0.0
        if length > 0.08:
            off = float(np.clip(-cents(partial_frequency(part, FS_OUT, target), target), -35, 35))
        out.append(off if n.pitch != OPEN[choose_string(n)] else 0.0)
        t += n.beats * beat
    # Single short notes scatter: use the median of the notes at the same pitch.
    pitches = np.array([n.pitch for n in notes])
    return [float(np.median(np.asarray(out)[pitches == n.pitch])) if n.beats * beat < 0.3 else c
            for n, c in zip(notes, out)]


def play(events, seconds, distance=0.030, width=0.010):
    prepared = PreparedStrings(VIOLIN, FS, violin_like_body(4), distance / VIOLIN[0].length,
                               tuning_axis=1, bow=Bow(width=width))
    pressure, _ = StringSimulator(prepared).render(int(seconds * FS), events)
    return fade_end(resample_poly(pressure, 1, FS // FS_OUT))


def phrase(notes, beat, ring=0.9, seed=0, **kw):
    events, end = bow_phrase(notes, beat, seed, listen(notes, beat, seed, **kw))
    return play(events, end + ring, **kw)


def slow_melody():
    """Slurred, with vibrato: G string, then up to the E string."""
    n = Note
    return phrase([
        n(57, 1.5, 0.8), n(60, 0.5, 0.8, True), n(64, 1, 0.9), n(65, 1, 0.9, True),
        n(64, 1.5, 1.0), n(62, 0.5, 0.9, True), n(64, 2, 0.8, True),
        n(67, 1.5, 1.0), n(65, 0.5, 1.0, True), n(72, 1.5, 1.2), n(71, 0.5, 1.1, True),
        n(74, 1, 1.2), n(72, 1, 1.2, True), n(77, 2, 1.5), n(79, 1, 1.5, True),
        n(81, 2, 1.6), n(77, 0.5, 1.4), n(74, 0.5, 1.3, True), n(72, 1, 1.1, True),
        n(71, 1, 1.0), n(68, 1, 0.9, True), n(69, 0.5, 0.8), n(71, 0.5, 0.8, True),
        n(72, 1, 0.8, True), n(64, 1, 0.7), n(57, 3, 0.6, True)], 0.62, seed=1)


def lively():
    """Separate bows (detache), then short stopped ones (martele)."""
    n = Note
    run = [57, 60, 64, 65, 64, 60, 64, 67, 65, 64, 67, 72, 71, 72, 74, 77]
    a = [n(p, 0.5, 1.2 if i % 4 == 0 else 1.0, vibrato=0.0) for i, p in enumerate(run)]
    short = [79, 77, 74, 72, 71, 72, 74, 71]
    b = [n(p, 0.5, 1.4, vibrato=0.0, gap=0.45) for p in short]
    return phrase(a + b + [n(68, 0.5, 1.3), n(71, 0.5, 1.2), n(69, 2.5, 1.4, string=1)], 0.42, seed=2)


def tremolo():
    """Fast short strokes, soft to loud, over four notes."""
    notes = [Note(p, 0.25, 0.5 + 0.7 * i / 39, vibrato=0.0)
             for i, p in enumerate(np.repeat([64, 65, 67, 68], 10))]
    return phrase(notes + [Note(69, 5, 1.2, string=1)], 0.38, seed=3)


def double_stops():
    """Two strings under one bow."""
    lower = [Note(p, b, 1.0, vibrato=0.6, string=1) for p, b in ((65, 2), (64, 2), (64, 4))]
    upper = [Note(p, b, 1.0, vibrato=0.6, string=2) for p, b in ((74, 2), (71, 2), (72, 4))]
    a, end = bow_phrase(lower, 0.6, 4, listen(lower, 0.6, 4))
    b, _ = bow_phrase(upper, 0.6, 5, listen(upper, 0.6, 5))
    return play(a + b, end + 1.2)


def held(force, speed=0.24, distance=0.030, seconds=2.2, string=1, semitones=2, width=0.010):
    """One held note, D string, first finger, no vibrato."""
    stroke = BowStroke(string, ((0.05, 0.0, force), (0.10, speed, force),
                                (seconds - 0.6, speed, force), (seconds - 0.55, speed, 0.0)))
    return play([stroke, PitchCurve(string, ((0.0, 100.0 * semitones),))], seconds,
                distance=distance, width=width)


def too_light():
    return held(0.05)


def right_force():
    return held(0.6)


def too_heavy():
    return held(3.5)


def over_fingerboard():
    return held(0.3, 0.22, 0.060)


def near_bridge():
    return held(1.4, 0.16, 0.010)


def soft_to_loud():
    """Crescendo on one bow stroke, with the speeds and forces measured on players."""
    stroke = BowStroke(0, ((0.05, 0.0, 0.3), (0.12, 0.09, 0.3), (3.0, 0.35, 1.1),
                           (3.15, 0.35, 0.0)))
    return play([stroke, PitchCurve(0, ((0.0, 500.0),))], 4.0)


def short_phrase(width):
    n = Note
    return phrase([n(57, 1.5, 0.8), n(60, 0.5, 0.8, True), n(64, 1, 0.9), n(65, 1, 0.9, True),
                   n(67, 1.5, 1.0), n(65, 0.5, 1.0, True), n(72, 1, 1.1), n(71, 1, 1.0, True),
                   n(69, 2, 0.9, string=1)], 0.55, seed=6, width=width)


def phrase_point():
    return short_phrase(0.0)


def phrase_width():
    return short_phrase(0.010)


def firm_point():
    return held(1.3, width=0.0)


def firm_width():
    return held(1.3)


PIECE = (slow_melody, lively, tremolo, double_stops)
SETTINGS = (too_light, right_force, too_heavy, over_fingerboard, right_force, near_bridge,
            soft_to_loud)
WIDTHS = (phrase_point, phrase_width, firm_point, firm_width)


def run(job):
    return job()


def assemble(parts, path, same_level):
    gap = np.zeros(int(0.35 * FS_OUT))
    if same_level:
        parts = [p / np.max(np.abs(p)) for p in parts]
    out, t = [], 0.0
    for p in parts:
        out += [p, gap]
        t += (len(p) + len(gap)) / FS_OUT
    out = np.concatenate(out)
    if not np.all(np.isfinite(out)):
        raise RuntimeError("non-finite output")
    out *= 10 ** (-1 / 20) / np.max(np.abs(out))
    sf.write(path, out, FS_OUT, subtype="PCM_24")
    print(f"{path}: {t:.1f} s; parts start at " + ", ".join(
        f"{x:.1f}" for x in np.r_[0, np.cumsum([(len(p) + len(gap)) / FS_OUT for p in parts])][:-1]))


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        parts = list(pool.map(run, PIECE + SETTINGS + WIDTHS))
    assemble(parts[:len(PIECE)], out / "violin_bowed.wav", False)
    k = len(PIECE) + len(SETTINGS)
    assemble(parts[len(PIECE):k], out / "violin_bow_settings.wav", True)
    assemble(parts[k:], out / "violin_bow_width.wav", True)


if __name__ == "__main__":
    main()
