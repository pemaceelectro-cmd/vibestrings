"""Play a MIDI file with a bow, on the violin, viola, cello or double bass, dry.

Usage: python python/tools/play_midi.py INPUT.mid OUTPUT.wav [--instrument cello]
           [--transpose SEMITONES] [--bars N] [--voices N ...]
           [--skip-unplayable] [--bridge-mass FACTOR] [--bridge-stiffness FACTOR] [--mute GRAMS]
Output: 48 kHz / 32-bit float WAV. All the tracks played are voices of the same instrument.
A MIDI file has no bowing, so it is chosen here with simple rules, not by a musician:
- the bow changes on each quarter note and holds two strings at most: chords of three or
  four notes are broken, low strings first;
- a voice held under a moving one stays under the bow while its string is next to it;
- pitch bends are played as finger trills (range of two semitones, the MIDI default).
The piece is cut at bar lines and the parts are computed in parallel.
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace

import numpy as np
import soundfile as sf
from bow_player import FS_OUT
from midi_score import Sound, choose_strings, chosen_body, load, options
from render_bowed_contrabass import PLAYER as CONTRABASS
from render_quartet import CELLO, VIOLA, VIOLIN

from vibestrings.calibration.pitch import cents, partial_frequency, period_cents
from vibestrings.exciters.bow import BowStroke
from vibestrings.exciters.finger import PitchCurve
from vibestrings.exciters.pluck import Damp
from vibestrings.performance import fingering, vibrato
from vibestrings.performance.bowed import GRIP_RELEASE, Style
from vibestrings.performance.fingering import Neck
from vibestrings.performance.left_hand import beside_open


# Forces and shortest attacks of the bow per string, low ones first: a thick string started fast, or pressed hard, scratches for
# 0.1 to 0.4 s before its waves settle. A bow that is too light, or too near the bridge, makes loud or short notes speak at the octave.
# The grip is the scratch that is wanted on the loudest notes: the thin strings settle sooner, and need more to be heard.
STYLES = {
    "violin": Style(replace(VIOLIN, force=(0.38, 0.60, 0.41, 0.23), least_attack=(0.16, 0.085, 0.0, 0.0), grip=(0.8, 0.8, 3.0, 4.0)), fingering.VIOLIN, 0.20, 3.3),
    "viola": Style(replace(VIOLA, force=(0.65, 0.54, 0.43, 0.54), least_attack=(0.18, 0.11, 0.08, 0.0), grip=(0.8, 0.8, 1.2, 3.5)), fingering.VIOLIN, 0.20, 3.0),
    "cello": Style(replace(CELLO, force=(0.60, 0.68, 0.72, 0.75), least_attack=(0.20, 0.13, 0.10, 0.08), grip=(0.6, 0.8, 0.9, 0.5)), fingering.CELLO, 0.22, 3.0),
    "bass": Style(replace(CONTRABASS, force=(1.70, 1.80, 1.60, 1.14), least_attack=(0.30, 0.19, 0.14, 0.10), distance=(0.19, 0.17, 0.17, 0.17),
                          grip=(0.8, 0.8, 0.8, 0.6), landing=None), fingering.BASS, 0.25, 2.5),
}
RING = 1.5                # s, kept after each part
TAKES = 4


@dataclass
class Bowed(Sound):
    stroke: int = 0       # number of the bow stroke
    level: float = 1.0
    alone: bool = True    # no other string under the bow
    roll: bool = False    # short low note of a broken chord


def schedule(groups, seconds, division, style):
    """Which notes are under the bow, when, in which stroke, and how loud."""
    active, stroke, since, beat = [], 0, 0.0, None
    middle = np.mean([n.pitch for g in groups for n in g])
    last = max(n.off for g in groups for n in g)
    for chord, following in zip(groups, groups[1:] + [None]):
        t = seconds(chord[0].on)
        wide = len(chord) > 2 or (len(chord) == 2 and abs(chord[0].string - chord[1].string) > 1)
        length = max(seconds(n.off) for n in chord) - t
        repeated = any(a.string == n.string and a.pitch == n.pitch for a in active for n in chord)
        if beat is None or chord[0].on // division != beat or wide or repeated or t + length - since > style.stroke:
            stroke, since, beat = stroke + 1, t, chord[0].on // division
        keep = chord
        if wide:
            lead = min(chord, key=lambda n: (n.voice, -n.pitch))
            near = [n for n in chord if abs(n.string - lead.string) == 1]
            keep = [lead] + sorted(near, key=lambda n: -n.pitch)[:1]
        room = seconds(following[0].on) - t if following else 9.0
        roll = min(style.roll, 0.35 * room) if wide else 0.0
        for a in active:
            stays = len(keep) == 1 and len(chord) == 1 and abs(a.string - chord[0].string) == 1
            if a.end > t and not stays:
                a.end = t
        active = [a for a in active if a.end > t][:1]
        for n in chord:
            n.stroke, n.release = stroke, seconds(n.off)
            n.start, n.end = (t + roll, seconds(n.off)) if any(n is m for m in keep) else (t, t + roll)
            # Louder on chords and high notes, softer on ornaments and at the very end.
            n.roll = wide and not any(n is m for m in keep)
            n.level = 0.85 + 0.012 * (n.pitch - middle) + 0.12 * (len(chord) > 1)
            n.level *= 0.4 + 0.6 * n.velocity / 100
            n.level *= 0.9 if n.off - n.on < division / 6 else 1.0
            n.level *= 0.85 if len(keep) + len(active) > 1 else 1.0
            n.level *= 0.75 if n.off == last else 1.0
        active += keep
        for n in active:
            n.alone = n.alone and len(active) == 1 and not wide


def pieces(notes, changes, longest):
    """Time spans under the bow on one string: (start, end, note, stroke)."""
    out = []
    for n in notes:
        cuts = [(t, k) for t, k in changes if n.start + 0.08 < t < n.end - 0.08]
        points = [(n.start, n.stroke)] + cuts + [(n.end, None)]
        for (a, k), (b, _) in zip(points, points[1:]):
            parts = int(np.ceil((b - a) / longest))
            for j in range(parts):
                out.append((a + (b - a) * j / parts, a + (b - a) * (j + 1) / parts, n, k + j))
    return out


def beside(player, notes, s):
    """[(start, end, stop, note)]: long open notes for which a finger vibrates on string s, free meanwhile."""
    out = []
    for n in notes:
        if n.pitch == player.open[n.string] and not n.bends and n.end - n.start > 0.45:
            other, stop = beside_open(player.open, n.string)
            if other == s and not any(m.string == s and m.start < n.end and m.end > n.start - 0.05 for m in notes):
                out.append((n.start + 0.08, n.end, stop, n))
    return out


def gestures(style, notes, fixes, seed=0):
    """Bow strokes and finger movements for notes that have a schedule."""
    player = style.player
    moving, weight = player.landing or (0.0, 0.5)
    rng, events = np.random.default_rng(seed), []
    changes = sorted({n.stroke: n.start for n in reversed(notes)}.items())
    changes = [(t, k) for k, t in changes]
    fix = {id(n): c for n, c in zip(notes, fixes)}
    usual = np.broadcast_to(player.distance, len(player.open))
    travels = any(player.closer(n.pitch - player.open[n.string]) < 1 for n in notes)
    for s in range(len(player.open)):
        mine = sorted((n for n in notes if n.string == s and n.end - n.start > 0.03),
                      key=lambda n: n.start)
        points, before = [], None

        def close():
            if points:
                t, v = points[-1][:2]
                points.append((t + 0.03, player.lift * v, 0.0, *points[-1][3:]))
                events.append(BowStroke(s, tuple(points)))
                points.clear()

        for a, b, n, k in pieces(mine, changes, style.stroke):
            slur = before is not None and a - before[0] < 0.002 and k == before[1]
            if before is None or a - before[0] >= 0.002:
                close()
                if before is not None:
                    a = max(a, before[0] + 0.035)
            v = player.speed * n.level**0.7 * (-1) ** k
            x = n.pitch - player.open[s]
            f = player.weight(s, x, n.level)
            f *= 1.3 if n.roll else 1.0
            grip, haste = player.grip_on(s, n.velocity) if k == n.stroke and not slur and not n.roll else (0.0, 1.0)
            fast = min(haste * player.attack_on(s), 0.2 * (b - a))
            bite = 1.0 if slur else player.bite
            new = []
            if not points:
                new.append((a, moving * v, weight * f))
            elif not slur:
                new.append((max(a, points[-1][0] + 1e-3) + 0.3 * fast, 0.0, 0.6 * f))
            new.append((a + fast, 0.9 * v, (bite + grip) * f))
            if grip:
                new.append((a + fast + GRIP_RELEASE, 0.9 * v, bite * f))
            new.append((a + max(fast + (GRIP_RELEASE if grip else 0.0) + 0.01, 0.45 * (b - a)), v, 1.05 * f))
            new.append((b - 0.25 * fast, 0.85 * v, 0.9 * f))
            points += [(*p, usual[s] * player.closer(x)) for p in new] if travels else new
            before = b, k
        close()
        if player.damping:
            # The hand stops a string once its note is over and the bow is gone.
            for n, after in zip(mine, mine[1:] + [None]):
                quiet = max(n.end + 0.05, n.release if n.roll else 0.0)
                if quiet < (after.start - 0.05 if after else np.inf):
                    events.append(Damp(quiet, s, player.damping))
        curve, left = [], -1.0
        for n in mine:
            # On a silent string the finger is there before the bow.
            early = 0.04 if n.start - left > 0.1 else 0.004
            left = n.end
            base = 100.0 * (n.pitch - player.open[s]) + fix[id(n)] + rng.normal(0, 1.5)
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
            elif length > 0.45 and n.pitch > player.open[s]:
                steps = np.arange(0.012, length - 0.012, vibrato.STEP)
                own = np.random.default_rng((seed, n.on, n.pitch))
                sway = vibrato.curve(steps, player.vibrato_cents, own.normal(player.vibrato_rate, 0.2), own,
                                     player.vibrato_habit, player.vibrato_life, delay=0.12, rise=0.3)
                curve += zip((n.start + steps).tolist(), (base + sway).tolist())
        for start, end, stop, n in beside(player, notes, s):
            after = [p for p in curve if p[0] > end - 0.012]
            curve = [p for p in curve if p[0] < start - 0.004]
            base, steps = 100.0 * stop, np.arange(0.012, end - start - 0.012, vibrato.STEP)
            own = np.random.default_rng((seed, n.on, n.pitch))
            sway = vibrato.curve(steps, player.vibrato_cents, own.normal(player.vibrato_rate, 0.2), own,
                                 player.vibrato_habit, player.vibrato_life, delay=0.12, rise=0.3)
            curve += [(start - 0.004, curve[-1][1]), (start + 0.004, base)] if curve else [(0.0, base)]
            curve += [*zip((start + steps).tolist(), (base + sway).tolist()), *after]
            events.append(Damp(start, s, 0.0))
        if curve:
            events.append(PitchCurve(s, tuple((max(0.0, t), c) for t, c in curve)))
    return events


def tuning_errors(player, x, notes):
    """Cents to add to each note; nan where it cannot be measured (short, trill, open string)."""
    out = np.full(len(notes), np.nan)
    for i, n in enumerate(notes):
        length = n.end - n.start
        if length < max(0.1, 8 / (440 * 2 ** ((n.pitch - 69) / 12))) or n.bends or n.pitch == player.open[n.string]:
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
    style, notes, start, seed = job
    player = style.player
    for n in notes:
        n.start, n.end, n.release = n.start - start, n.end - start, n.release - start
        n.bends = [(t - start, x) for t, x in n.bends]
    end = max(n.end for n in notes) + RING
    fixes, best = np.zeros(len(notes)), (np.inf, None, None)
    for _ in range(TAKES):
        x = player.play(gestures(style, notes, fixes, seed), end)
        off = tuning_errors(player, x, notes)
        heard = np.isfinite(off)
        score = np.mean(off[heard] ** 2) if heard.any() else 0.0
        if score < best[0] or best[1] is None:
            best = score, x, off
        off = np.where(heard & (np.abs(off) > 3), off, 0.0)
        fixes = np.clip(fixes + off, -35, 35)
    return start, best[1], best[2]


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
    out = np.zeros(int(max(s - first + len(x) / FS_OUT for s, x, _ in done) * FS_OUT) + 1)
    for start, x, _ in done:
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
