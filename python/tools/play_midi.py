"""Play a MIDI file on the bowed violin, dry, 48 kHz / 32-bit float WAV.

Usage: python python/tools/play_midi.py INPUT.mid OUTPUT.wav [BARS]
BARS plays only the first bars.
Every track is one voice of the same violin. A MIDI file has no bowing or fingering, so
they are chosen here with simple rules, not by a violinist:
- each note goes on a string in low position; chords use one string per note;
- the bow changes on each quarter note and holds two strings at most: chords of three or
  four notes are broken, low strings first;
- a voice held under a moving one stays under the bow while its string is next to it;
- pitch bends are played as finger trills (range of two semitones, the MIDI default).
The piece is cut at bar lines and the parts are computed in parallel.
"""
from __future__ import annotations

import itertools
import os
import struct
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace

import numpy as np
import soundfile as sf
from bow_player import FS_OUT
from render_bowed_violin import PLAYER

from vibestrings.calibration.pitch import cents, partial_frequency, period_cents
from vibestrings.exciters.bow import BowStroke
from vibestrings.exciters.finger import PitchCurve

# Heavier than PLAYER on low strings: a light bow makes short notes speak at the octave.
VIOLIN = replace(PLAYER, lift=0.0, force=(0.75, 0.60, 0.41, 0.23))
REACH = 9                 # semitones above the open string
ROLL = 0.20               # s, low strings of a broken chord before the others
BOW = 3.3                 # s, longest stroke
RING = 1.5                # s, kept after each part
TAKES = 4


@dataclass
class Sound:
    """One note of the file; ticks first, then what the player does with it."""
    on: int
    off: int
    pitch: int
    voice: int
    bends: list = field(default_factory=list)  # (tick, semitones)
    string: int = -1
    start: float = 0.0    # s under the bow
    end: float = 0.0
    stroke: int = 0       # number of the bow stroke
    level: float = 1.0
    alone: bool = True    # no other string under the bow
    roll: bool = False    # short low note of a broken chord


def read_midi(path):
    """(notes, tempo changes [(tick, s per quarter)], ticks per quarter, quarters per bar)."""
    data = open(path, "rb").read()
    if data[:4] != b"MThd":
        raise ValueError(f"{path}: not a MIDI file")
    size, _, count, division = struct.unpack(">IHHH", data[4:14])
    if division & 0x8000:
        raise ValueError("SMPTE time division is not supported")
    at, notes, tempo, bar, voice = 8 + size, [], [], 4.0, 0
    for _ in range(count):
        size = struct.unpack(">I", data[at + 4:at + 8])[0]
        i, end, tick, status = at + 8, at + 8 + size, 0, 0
        sounding, bends, found = {}, [], []

        def number():
            nonlocal i
            value = 0
            while True:
                byte = data[i]
                i += 1
                value = value << 7 | byte & 127
                if byte < 128:
                    return value

        def stop(pitch):
            if pitch in sounding:
                on = sounding.pop(pitch)
                if tick > on:
                    found.append(Sound(on, tick, pitch, voice))

        while i < end:
            tick += number()
            if data[i] >= 128:
                status = data[i]
                i += 1
            if status == 0xFF:
                kind = data[i]
                i += 1
                length = number()
                if kind == 0x51:
                    tempo.append((tick, int.from_bytes(data[i:i + 3], "big") / 1e6))
                elif kind == 0x58:
                    bar = 4.0 * data[i] / 2 ** data[i + 1]
                i += length
            elif status in (0xF0, 0xF7):
                i += number()
            else:
                a, kind = data[i], status >> 4
                b = 0 if kind in (0xC, 0xD) else data[i + 1]
                i += 1 if kind in (0xC, 0xD) else 2
                if kind == 9 and b:
                    stop(a)
                    sounding[a] = tick
                elif kind in (8, 9):
                    stop(a)
                elif kind == 14:
                    bends.append((tick, 2.0 * ((b << 7 | a) - 8192) / 8192))
        for n in found:
            n.bends = [(t, x) for t, x in bends if n.on <= t < n.off]
        notes += found
        voice += bool(found)
        at = end
    return sorted(notes, key=lambda n: (n.on, n.pitch)), tempo or [(0, 0.5)], division, bar


def clock(tempo, division):
    """Seconds at a tick, each quarter note starting a little broader than it ends."""
    def seconds(tick):
        total = 0.0
        for (a, pace), (b, _) in zip(tempo, tempo[1:] + [(np.inf, 0)]):
            if tick > a:
                total += (min(tick, b) - a) * pace / division
        return total + 0.02 * np.sin(2 * np.pi * tick / division)
    return seconds


def frets(chord):
    """One string per note of the chord (sorted by pitch), in the lowest position; or None."""
    best = None
    for strings in itertools.combinations(range(4), len(chord)):
        semitones = [n.pitch - VIOLIN.open[s] for n, s in zip(chord, strings)]
        if min(semitones) >= 0 and max(semitones) <= REACH:
            stopped = [x for x in semitones if x]
            cost = max(semitones) + (max(stopped) - min(stopped) if stopped else 0)
            cost += 4 * (strings[-1] - strings[0] - len(chord) + 1)
            if best is None or cost < best[0]:
                best = cost, strings
    return best and best[1]


def choose_strings(groups):
    """Cheapest path through the piece: low positions, few string changes, few open strings."""
    for chord in groups:
        if len(chord) > 1:
            strings = frets(chord)
            if strings is None:
                raise ValueError("chord out of reach: " + " ".join(str(n.pitch) for n in chord))
            for n, s in zip(chord, strings):
                n.string = s
    layers, held = [], []
    for chord in groups:
        if len(chord) > 1:
            held = chord
            layers.append([(0.0, max(chord, key=lambda n: (-n.voice, n.pitch)).string)])
            continue
        n, options = chord[0], []
        for s in range(4):
            x = n.pitch - VIOLIN.open[s]
            if 0 <= x <= REACH:
                taken = any(h.string == s and h.off > n.on and h.voice != n.voice for h in held)
                options.append((0.15 * x + 3.0 * (x > 7) + 0.8 * (x == 0) + 3.0 * taken, s))
        if not options:
            raise ValueError(f"note {n.pitch} is out of the range of this player")
        layers.append(options)
    score, back = [c for c, _ in layers[0]], []
    for before, now in zip(layers, layers[1:]):
        table = [[a + c + 0.8 * abs(s - p) for a, (_, p) in zip(score, before)] for c, s in now]
        back.append([int(np.argmin(row)) for row in table])
        score = [min(row) for row in table]
    k = int(np.argmin(score))
    for i in range(len(groups) - 1, -1, -1):
        if len(groups[i]) == 1:
            groups[i][0].string = layers[i][k][1]
        k = back[i - 1][k] if i else 0


def schedule(groups, seconds, division):
    """Which notes are under the bow, when, in which stroke, and how loud."""
    active, stroke, since, beat = [], 0, 0.0, None
    last = max(n.off for g in groups for n in g)
    for chord, following in zip(groups, groups[1:] + [None]):
        t = seconds(chord[0].on)
        wide = len(chord) > 2 or (len(chord) == 2 and abs(chord[0].string - chord[1].string) > 1)
        length = max(seconds(n.off) for n in chord) - t
        repeated = any(a.string == n.string and a.pitch == n.pitch for a in active for n in chord)
        if beat is None or chord[0].on // division != beat or wide or repeated or t + length - since > BOW:
            stroke, since, beat = stroke + 1, t, chord[0].on // division
        keep = chord
        if wide:
            lead = min(chord, key=lambda n: (n.voice, -n.pitch))
            near = [n for n in chord if abs(n.string - lead.string) == 1]
            keep = [lead] + sorted(near, key=lambda n: -n.pitch)[:1]
        room = seconds(following[0].on) - t if following else 9.0
        roll = min(ROLL, 0.35 * room) if wide else 0.0
        for a in active:
            stays = len(keep) == 1 and len(chord) == 1 and abs(a.string - chord[0].string) == 1
            if a.end > t and not stays:
                a.end = t
        active = [a for a in active if a.end > t][:1]
        for n in chord:
            n.stroke = stroke
            n.start, n.end = (t + roll, seconds(n.off)) if any(n is m for m in keep) else (t, t + roll)
            # Louder on chords and high notes, softer on ornaments and at the very end.
            n.roll = wide and not any(n is m for m in keep)
            n.level = 0.85 + 0.012 * (n.pitch - 70) + 0.12 * (len(chord) > 1)
            n.level *= 0.9 if n.off - n.on < division / 6 else 1.0
            n.level *= 0.85 if len(keep) + len(active) > 1 else 1.0
            n.level *= 0.75 if n.off == last else 1.0
        active += keep
        for n in active:
            n.alone = n.alone and len(active) == 1 and not wide


def pieces(notes, changes):
    """Time spans under the bow on one string: (start, end, note, stroke)."""
    out = []
    for n in notes:
        cuts = [(t, k) for t, k in changes if n.start + 0.08 < t < n.end - 0.08]
        points = [(n.start, n.stroke)] + cuts + [(n.end, None)]
        for (a, k), (b, _) in zip(points, points[1:]):
            parts = int(np.ceil((b - a) / BOW))
            for j in range(parts):
                out.append((a + (b - a) * j / parts, a + (b - a) * (j + 1) / parts, n, k + j))
    return out


def gestures(notes, fixes, seed=0):
    """Bow strokes and finger movements for notes that have a schedule."""
    rng, events = np.random.default_rng(seed), []
    changes = sorted({n.stroke: n.start for n in reversed(notes)}.items())
    changes = [(t, k) for k, t in changes]
    fix = {id(n): c for n, c in zip(notes, fixes)}
    for s in range(4):
        mine = sorted((n for n in notes if n.string == s and n.end - n.start > 0.03),
                      key=lambda n: n.start)
        points, before = [], None

        def close():
            if points:
                t, v, _ = points[-1]
                points.append((t + 0.03, VIOLIN.lift * v, 0.0))
                events.append(BowStroke(s, tuple(points)))
                points.clear()

        for a, b, n, k in pieces(mine, changes):
            slur = before is not None and a - before[0] < 0.002 and k == before[1]
            if before is None or a - before[0] >= 0.002:
                close()
                if before is not None:
                    a = max(a, before[0] + 0.035)
            v = VIOLIN.speed * n.level**0.7 * (-1) ** k
            x = n.pitch - VIOLIN.open[s]
            f = VIOLIN.force[s] * n.level**0.8 * 2 ** (-x * VIOLIN.high_relief / 12)
            f *= 1.3 if n.end - n.start <= ROLL + 1e-6 and n.roll else 1.0
            fast = min(VIOLIN.attack, 0.2 * (b - a))
            if not points:
                points.append((a, 0.0, 0.5 * f))
            elif not slur:
                points.append((max(a, points[-1][0] + 1e-3) + 0.3 * fast, 0.0, 0.6 * f))
            points.append((a + fast, 0.9 * v, (1.0 if slur else 0.85) * f))
            points.append((a + max(fast + 0.01, 0.45 * (b - a)), v, 1.05 * f))
            points.append((b - 0.25 * fast, 0.85 * v, 0.9 * f))
            before = b, k
        close()
        curve, left = [], -1.0
        for n in mine:
            # On a silent string the finger is there before the bow.
            early = 0.04 if n.start - left > 0.1 else 0.004
            left = n.end
            base = 100.0 * (n.pitch - VIOLIN.open[s]) + fix[id(n)] + rng.normal(0, 1.5)
            while curve and curve[-1][0] >= n.start - early - 0.008:
                curve.pop()
            curve.append((n.start - early - 0.004, curve[-1][1]) if curve else (0.0, base))
            curve.append((n.start - early + 0.004, base))
            length = n.end - n.start
            if n.bends:
                # The finger strikes and leaves in 8 ms.
                level = base
                for t, up in n.bends:
                    if n.start + 0.02 < t < n.end - 0.01:
                        curve += [(t - 0.004, level), (t + 0.004, base + 100.0 * up)]
                        level = base + 100.0 * up
            elif length > 0.45 and n.pitch > VIOLIN.open[s]:
                steps = np.arange(0.012, length - 0.012, 0.008)
                grow = np.clip((steps - 0.12) / 0.3, 0, 1) * VIOLIN.vibrato_cents
                wave = np.sin(2 * np.pi * rng.normal(VIOLIN.vibrato_rate, 0.15) * steps)
                curve += zip((n.start + steps).tolist(), (base - grow * (0.35 + wave)).tolist())
        if curve:
            events.append(PitchCurve(s, tuple((max(0.0, t), c) for t, c in curve)))
    return events


def tuning_errors(x, notes):
    """Cents to add to each note; nan where it cannot be measured (short, trill, open string)."""
    out = np.full(len(notes), np.nan)
    for i, n in enumerate(notes):
        length = n.end - n.start
        if length < 0.1 or n.bends or n.pitch == VIOLIN.open[n.string]:
            continue
        part = x[int((n.start + 0.3 * length) * FS_OUT):int((n.start + 0.95 * length) * FS_OUT)]
        target = 440 * 2 ** ((n.pitch - 69) / 12)
        if n.alone:
            off, repeats = period_cents(part, FS_OUT, target)
            if repeats > 0.6:
                out[i] = -off
        elif length > 0.25:
            # Two strings sound: listen to a partial that the other one does not have.
            others = [440 * 2 ** ((m.pitch - 69) / 12) for m in notes
                      if m is not n and m.start < n.end and m.end > n.start - 0.3]
            for k in (1, 2, 3, 4):
                if all(abs(1200 * np.log2(k * target / (j * f))) > 90 for f in others for j in range(1, 9)):
                    off = cents(partial_frequency(part, FS_OUT, k * target), k * target)
                    out[i] = -off if abs(off) < 45 else np.nan
                    break
    return out


def play_part(job):
    """One part: rehearsed, then the best take is kept."""
    notes, start, seed = job
    for n in notes:
        n.start, n.end = n.start - start, n.end - start
        n.bends = [(t - start, x) for t, x in n.bends]
    end = max(n.end for n in notes) + RING
    fixes, best = np.zeros(len(notes)), (np.inf, None, None)
    for _ in range(TAKES):
        x = VIOLIN.play(gestures(notes, fixes, seed), end)
        off = tuning_errors(x, notes)
        heard = np.isfinite(off)
        score = np.mean(off[heard] ** 2) if heard.any() else 0.0
        if score < best[0] or best[1] is None:
            best = score, x, off
        off = np.where(heard & (np.abs(off) > 3), off, 0.0)
        fixes = np.clip(fixes + off, -35, 35)
    return start, best[1], best[2]


def perform(path, bars=None):
    """(sound, notes of each part, their tuning errors)."""
    notes, tempo, division, bar = read_midi(path)
    if bars is not None:
        stop = int(bars * bar * division)
        notes = [replace(n, off=min(n.off, stop)) for n in notes if n.on < stop]
    seconds = clock(tempo, division)
    groups = [list(g) for _, g in itertools.groupby(notes, key=lambda n: n.on)]
    choose_strings(groups)
    schedule(groups, seconds, division)
    for n in notes:
        n.bends = [(seconds(t), x) for t, x in n.bends]
    # Cut where a bar starts and no note is held over.
    workers, bar = os.cpu_count() or 1, int(bar * division)
    jobs, now, size = [], [], min(len(notes) / (2 * workers), 40)
    for g in groups:
        free = all(n.off <= g[0].on for n in now)
        if now and g[0].on % bar == 0 and free and len(now) >= size:
            jobs.append(now)
            now = []
        now = now + g
    jobs.append(now)
    jobs = [(part, min(n.start for n in part) - 0.05, k) for k, part in enumerate(jobs)]
    with ProcessPoolExecutor(workers) as pool:
        done = list(pool.map(play_part, jobs))
    first = done[0][0]
    out = np.zeros(int(max(s - first + len(x) / FS_OUT for s, x, _ in done) * FS_OUT) + 1)
    for start, x, _ in done:
        i = round((start - first) * FS_OUT)
        out[i:i + len(x)] += x
    return out, [j[0] for j in jobs], [d[2] for d in done]


def main():
    out, _, errors = perform(sys.argv[1], int(sys.argv[3]) if len(sys.argv) > 3 else None)
    if not np.all(np.isfinite(out)):
        raise RuntimeError("non-finite output")
    sf.write(sys.argv[2], 0.89 * out / np.max(np.abs(out)), FS_OUT, subtype="FLOAT")
    off = np.concatenate(errors)
    off = off[np.isfinite(off)]
    print(f"{sys.argv[2]}: {len(out) / FS_OUT:.1f} s; {len(off)} notes measured, "
          f"{np.std(off):.1f} cents rms, worst {np.max(np.abs(off)):.0f}")


if __name__ == "__main__":
    main()
