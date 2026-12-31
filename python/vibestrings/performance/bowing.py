"""Plays a written score with a bow: bow strokes, finger movements, and rehearsals until the notes are in tune.

A MIDI file has no bowing, so it is chosen here with simple rules, not by a musician:
- the bow changes on each quarter note and holds two strings at most: chords of three or
  four notes are broken, low strings first;
- a voice held under a moving one stays under the bow while its string is next to it;
- pitch bends are played as finger trills (range of two semitones, the MIDI default).
A written score has slurs and techniques (`notation.interpret`): its notes come with them, and they are followed.
"""
from __future__ import annotations

from collections import Counter
from concurrent.futures import as_completed
from dataclasses import dataclass

import numpy as np

from ..calibration.pitch import cents, partial_frequency, period_cents
from ..exciters.bow import BowStroke
from ..exciters.finger import PitchCurve, Touch
from ..exciters.pluck import Damp
from . import slur as slurs, vibrato
from .bowed import FS_OUT, GRIP_RELEASE
from .left_hand import beside_open, node
from .score import Sound

RING = 1.5                # s, kept after each part
TAKES = 4
NEAR = 5.0                # cents: with no note further than this, the take is kept
SHORT = 0.25              # s: the pitch of a shorter note is less certain, for the measurement and for the ear
SCOUTS = 3                # one passage out of 3 at most is played before the others, which then start with the corrections found
PASSAGE = 16              # notes in a passage, about: short ones share the cores better and are rehearsed less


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
        written = min(chord, key=lambda n: (n.voice, -n.pitch)).bow
        turn = chord[0].on // division if written is None else ("alone", chord[0].on) if written < 0 else ("slur", written)
        if beat is None or turn != beat or wide or repeated or t + length - since > style.stroke:
            stroke, since, beat = stroke + 1, t, turn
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
            n.level *= 0.4 + 0.6 * n.velocity / 100 if n.strength is None else n.strength
            n.level *= 0.9 if n.off - n.on < division / 6 else 1.0
            n.level *= 0.85 if len(keep) + len(active) > 1 else 1.0
            n.level *= 0.75 if n.off == last and n.strength is None else 1.0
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
        if n.pitch == player.open[n.string] and not n.bends and n.end - n.start > 0.45 and not n.harmonic and n.vibrato:
            other, stop = beside_open(player.open, n.string)
            if other == s and not any(m.string == s and m.start < n.end and m.end > n.start - 0.05 for m in notes):
                out.append((n.start + 0.08, n.end, stop, n))
    return out


def lines(player, notes, strokes, seed):
    """({id: `Slur`}, {id: (times, cents)}) of the notes slurred to the one before, and of the vibrato of all the notes of a slur.

    strokes: {id: (first, last)} numbers of the strokes of each note."""
    ways, sways, chain = {}, {}, []

    def vibrate():
        if len(chain) > 1:
            own = np.random.default_rng((seed, chain[0].on, chain[0].pitch))
            depths = [player.vibrato_cents * n.vibrato for n in chain]
            sway = vibrato.line([(n.start, n.end) for n in chain], depths, own.normal(player.vibrato_rate, 0.2), own, player.vibrato_habit,
                                player.vibrato_life)
            sways.update((id(n), x) for n, x in zip(chain, sway))

    for n in sorted((n for n in notes if id(n) in strokes and not n.technique), key=lambda n: (n.start, n.pitch)):
        last = chain[-1] if chain else None
        if last and abs(n.start - last.end) < 0.002 and strokes[id(last)][1] == strokes[id(n)][0]:
            ways[id(n)] = slurs.draw(np.random.default_rng((seed, n.on, n.pitch, 1)), n.pitch - last.pitch if n.string == last.string else 0)
            chain.append(n)
        elif last is None or n.start >= last.end - 0.002:            # else a second voice, with its own vibrato
            vibrate()
            chain = [n]
    vibrate()
    return ways, sways


def swelling(n, time):
    """Loudness during a note, relative to its start."""
    return float(np.interp(time, *zip(*n.swell))) if n.swell else 1.0


def place_on(player, n, s, stop):
    """m, from the bow to the bridge, as in `Player.bow_phrase`. stop: semitones above the open string."""
    usual = np.broadcast_to(player.distance, len(player.open))[s]
    return usual * n.place * (min(1.0, 1.8 / n.harmonic) if n.harmonic else 1.0) * player.closer(stop)


def light_finger(player, notes, s):
    """Touches of the finger that lets only a harmonic sound."""
    out, down = [], False
    for n in notes:
        if n.harmonic:
            stop = n.pitch - player.open[s]
            place = place_on(player, n, s, stop) + 0.01
            out.append(Touch(max(0.0, n.start - 0.01), s, node(player.strings[s].length * 2 ** (-stop / 12), n.harmonic, place), 0.5))
        elif down:
            out.append(Touch(n.start, s, 0.0, 0.0))
        down = bool(n.harmonic)
    return out


def gestures(style, notes, fixes, seed=0):
    """Bow strokes and finger movements for notes that have a schedule."""
    player = style.player
    moving, weight = player.landing or (0.0, 0.5)
    rng, events = np.random.default_rng(seed), []
    changes = sorted({n.stroke: n.start for n in reversed(notes)}.items())
    changes = [(t, k) for k, t in changes]
    fix = {id(n): c for n, c in zip(notes, fixes)}
    travels = any(player.closer(n.pitch - player.open[n.string]) < 1 or n.place != 1 or n.harmonic for n in notes)
    strokes = {}
    for _, _, n, k in pieces([n for n in notes if n.end - n.start > 0.03], changes, style.stroke):
        strokes[id(n)] = strokes.get(id(n), (k,))[0], k
    ways, sways = lines(player, notes, strokes, seed)
    # {(end, stroke) of a note whose bow rolls over to the next string: s that it stays}
    rolls = {(m.end, strokes[id(m)][1]): min(ways[id(n)].overlap, 0.25 * (n.end - n.start)) for n in notes if id(n) in ways
             for m in notes if id(m) in strokes and m.string != n.string and abs(m.end - n.start) < 0.002}
    for s in range(len(player.open)):
        mine = sorted((n for n in notes if n.string == s and n.end - n.start > 0.03),
                      key=lambda n: n.start)
        events += light_finger(player, mine, s)
        points, before = [], None

        def close():
            if points:
                t, v, f = points[-1][:3]
                stays = rolls.get(before, 0.0)
                if stays:
                    t = before[0] + stays
                    points.append((t, v, 0.9 * f, *points[-1][3:]))
                points.append((t + 0.03, player.lift * v, 0.0, *points[-1][3:]))
                events.append(BowStroke(s, tuple(points)))
                points.clear()

        for a, b, n, k in pieces(mine, changes, style.stroke):
            slur = before is not None and a - before[0] < 0.002 and k == before[1]
            if before is None or a - before[0] >= 0.002:
                close()
                if before is not None:
                    a = max(a, before[0] + 0.035 + rolls.get(before, 0.0))
            v = player.speed * n.level**0.7 * (-1) ** k
            x = n.pitch - player.open[s]
            f = player.weight(s, x, n.level)
            f *= 1.3 if n.roll else 1.0
            if n.technique in ("spiccato", "tremolo"):
                fast, a = min(player.attack_on(s), 0.2 * (b - a)), max(a, points[-1][0] + 1e-3) if points else a
                points += [(*p, place_on(player, n, s, x)) if travels else p for p in player.stroke(n, points, a, b, v, f, fast)]
                before = b, k
                continue
            # Near the bridge a string answers only to a slower bow with more force, see `Player.stroke`.
            f *= n.place ** (-0.5 if n.place < 1 else -1.2) * (player.harmonic_force if n.harmonic else 1.0)
            v *= min(1.0, n.place) ** 0.75
            grip, haste = player.grip_on(s, n.velocity) if k == n.stroke and not slur and not n.roll else (0.0, 1.0)
            fast = min(haste * player.attack_on(s), 0.2 * (b - a))
            bite = 1.0 if slur else player.bite
            new = []
            if not points:
                new.append((a, moving * v, weight * f))
            elif not slur:
                new.append((max(a, points[-1][0] + 1e-3) + 0.3 * fast, 0.0, 0.6 * f))
            if slur and id(n) in ways:
                new += slurs.lighten(ways[id(n)], a, b - a, v, f)
                fast = new[-1][0] - a
                flesh = slurs.WRITTEN * ways[id(n)].flesh * player.strings[s].impedance
                events += [Damp(max(0.0, a - 0.5 * slurs.LEAVING), s, flesh), Damp(a + 0.5 * slurs.LEAVING, s, 0.0)]
            else:
                new.append((a + fast, 0.9 * v, (bite + grip) * f))
            if grip:
                new.append((a + fast + GRIP_RELEASE, 0.9 * v, bite * f))
            new.append((a + max(fast + (GRIP_RELEASE if grip else 0.0) + 0.01, 0.45 * (b - a)), v, 1.05 * f))
            new.append((b - 0.25 * fast, 0.85 * v, 0.9 * f))
            if n.swell:
                here = [p[0] for p in new]
                more = [t for t, _ in n.swell if new[0][0] < t < new[-1][0] and min(abs(t - u) for u in here) > 0.01]
                new += [(t, *(float(np.interp(t, here, column)) for column in list(zip(*new))[1:3])) for t in more]
                new = [(t, u * r**0.7, w * r**0.8) for t, u, w in sorted(new) for r in (swelling(n, t),)]
            points += [(*p, place_on(player, n, s, x)) for p in new] if travels else new
            before = b, k
        close()
        if player.damping:
            # The hand stops a string once its note is over and the bow is gone.
            for n, after in zip(mine, mine[1:] + [None]):
                quiet = max(n.end + 0.05, n.release if n.roll else 0.0)
                if quiet < (after.start - 0.05 if after else np.inf):
                    events.append(Damp(quiet, s, player.damping))
        curve, left, last = [], -1.0, None
        for n in mine:
            # On a silent string the finger is there before the bow.
            early = 0.04 if n.start - left > 0.1 else 0.004
            left = n.end
            base = 100.0 * (n.pitch - player.open[s]) + fix[id(n)] + n.cents * (n.pitch != player.open[s]) + rng.normal(0, 1.5)
            length, way, (steps, sway) = n.end - n.start, ways.get(id(n)), sways.get(id(n), ((), ()))
            swayed = n.pitch > player.open[s] and n.vibrato and len(steps) and not n.bends
            if way and last and last.string == s and abs(last.end - n.start) < 0.002:
                begin, takes = n.start - 0.5 * way.glide, min(way.glide, 0.5 * length)
                while len(curve) > 1 and curve[-1][0] >= begin - 0.001:
                    curve.pop()
                to = base + (float(np.interp(begin + takes, steps, sway)) if swayed else 0.0)
                curve += slurs.glide(max(begin, curve[-1][0] + 0.001), takes, curve[-1][1], to)
            else:
                while curve and curve[-1][0] >= n.start - early - 0.008:
                    curve.pop()
                curve.append((n.start - early - 0.004, curve[-1][1]) if curve else (0.0, base))
                curve.append((n.start - early + 0.004, base))
            last = n
            if n.bends:
                # The finger strikes and leaves in 8 ms.
                level = base
                for t, up in n.bends:
                    if n.start + 0.02 < t < n.end - 0.01:
                        curve += [(t - 0.004, level), (t + 0.004, base + 100.0 * up)]
                        level = base + 100.0 * up
            elif swayed:
                curve += [(t, base + x) for t, x in zip(steps.tolist(), sway.tolist()) if curve[-1][0] + 0.002 < t < n.end - 0.002]
            elif length > 0.45 and n.pitch > player.open[s] and n.vibrato:
                steps = np.arange(0.012, length - 0.012, vibrato.STEP)
                own = np.random.default_rng((seed, n.on, n.pitch))
                sway = vibrato.curve(steps, player.vibrato_cents * n.vibrato, own.normal(player.vibrato_rate, 0.2), own,
                                     player.vibrato_habit, player.vibrato_life, delay=0.12, rise=0.3)
                curve += zip((n.start + steps).tolist(), (base + sway).tolist())
        for start, end, stop, n in beside(player, notes, s):
            after = [p for p in curve if p[0] >= start - 0.004]
            curve = [p for p in curve if p[0] < start - 0.004]
            # The finger leaves in time for the next note of this string, whose place it takes a little early.
            end = min(end, after[0][0]) if after else end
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
        if length < max(0.1, 8 / (440 * 2 ** ((n.pitch - 69) / 12))) or n.bends or n.pitch == player.open[n.string] or n.harmonic or n.technique:
            continue
        part = x[int((n.start + 0.3 * length) * FS_OUT):int((n.start + 0.95 * length) * FS_OUT)]
        target = 440 * 2 ** ((n.pitch - 69) / 12)
        if n.alone:
            off, repeats = period_cents(part, FS_OUT, target)
            if repeats > 0.6:
                out[i] = n.cents - off
        elif length > 0.25:
            # Two strings sound: listen to a partial that the other one does not have.
            others = [440 * 2 ** ((m.pitch - 69) / 12) for m in notes
                      if m is not n and m.start < n.end and m.end > n.start - 0.3]
            for k in (1, 2, 3, 4):
                if all(abs(1200 * np.log2(k * target / (j * f))) > 90 for f in others for j in range(1, 9)):
                    off = cents(partial_frequency(part, FS_OUT, k * target), k * target)
                    out[i] = n.cents - off if abs(off) < 45 else np.nan
                    break
    return out


def play_part(job):
    """One part, rehearsed: (start, best take, its tuning errors, cents that the finger added in it).

    job: (style, notes, start, seed), and the corrections to begin with if some are known, {(string, pitch): cents}."""
    style, notes, start, seed, *known = job
    player = style.player
    for n in notes:
        n.start, n.end, n.release = n.start - start, n.end - start, n.release - start
        n.bends = [(t - start, x) for t, x in n.bends]
        n.swell = tuple((t - start, x) for t, x in n.swell)
    end = max(n.end for n in notes) + RING
    fixes, best = np.zeros(len(notes)), (np.inf, None, None, None)
    if known:
        fixes = np.array([0.0 if n.harmonic else known[0].get((n.string, n.pitch), 0.0) for n in notes])
    length = np.array([n.end - n.start for n in notes])
    # A short note answers to a full correction by an error the other way.
    near, share = NEAR * np.clip(SHORT / length, 1.0, 2.0), np.where(length < 0.8 * SHORT, 0.5, 1.0)
    for _ in range(TAKES):
        try:
            x = player.play(gestures(style, notes, fixes, seed), end)
        except ValueError:
            if not any(n.harmonic for n in notes):
                raise
            for n in notes:                      # the finger presses these harmonics where they sound
                n.pitch, n.harmonic = n.pitch + round(12 * np.log2(max(1, n.harmonic))), 0
            x = player.play(gestures(style, notes, fixes, seed), end)
        off = tuning_errors(player, x, notes)
        heard = np.isfinite(off)
        score = np.mean(off[heard] ** 2) if heard.any() else 0.0
        if score < best[0] or best[1] is None:
            best = score, x, off, fixes
        if not np.any(np.abs(off[heard]) > near[heard]):
            break
        fixes = np.clip(fixes + np.where(heard & (np.abs(off) > 3), share * off, 0.0), -35, 35)
    return start, *best[1:]


def cut(groups, bar, workers):
    """Parts that can be computed apart: they start with a bar where no note is held over and no slur goes on."""
    out, now, size = [], [], min(sum(map(len, groups)) / (2 * workers), PASSAGE)
    for g in groups:
        free = all(n.off <= g[0].on for n in now)
        slurred = now and any(n.bow is not None and n.bow >= 0 and n.bow == m.bow for n in g for m in now[-4:])
        if now and g[0].on // bar != now[-1].on // bar and free and not slurred and len(now) >= size:
            out.append(now)
            now = []
        now = now + g
    return [piece for part in [*out, now] for piece in apart(part)]


def apart(part):
    """A part cut around its harmonics: a string cannot be prepared for a light finger far from the nut and for high stops."""
    if not any(n.harmonic for n in part):
        return [part]
    out, light = [], False
    for n in sorted(part, key=lambda n: n.on):
        held = out and any(m.off > n.on for m in out[-1])
        if out and (held or not (light or n.harmonic)):
            out[-1].append(n)
        else:
            out.append([n])
        light = any(m.harmonic for m in out[-1])
    return out


def scouts(parts):
    """Indexes of the few passages that have the most different notes: what they teach serves the others."""
    asked = Counter((n.string, n.pitch) for part in parts for n in part)
    out, left = [], set(range(len(parts)))
    while left and len(out) < len(parts) // SCOUTS:
        best = max(left, key=lambda k: (sum(max(0, asked[at] - 1) for at in {(n.string, n.pitch) for n in parts[k]}), -k))
        if not any(asked[n.string, n.pitch] > 1 for n in parts[best]):
            break
        out.append(best)
        left.discard(best)
        for n in parts[best]:
            asked[n.string, n.pitch] = 0
    return out


def perform(groups, seconds, bar, style, pool, workers, told=lambda done, count, share: None, seed=0):
    """(sound, its first instant in s, notes of each part, their tuning errors) of notes that have a schedule. seed: of the gestures."""
    for g in groups:
        for n in g:
            n.bends = [(seconds(t), x) for t, x in n.bends]
            n.swell = tuple((seconds(t), x) for t, x in n.swell)
    jobs = [(style, part, min(n.start for n in part) - 0.05, seed + k) for k, part in enumerate(cut(groups, bar, workers))]
    first = jobs[0][2]
    out, errors = np.zeros(int((max(n.end for g in groups for n in g) + RING - first) * FS_OUT) + 2), [None] * len(jobs)
    before = scouts([j[1] for j in jobs])
    length = [max(n.end for n in j[1]) - j[2] + RING for j in jobs]
    # The longest first, so that the cores finish together.
    order = sorted(range(len(jobs)), key=lambda k: -length[k])
    found, done, played = {}, 0, 0.0
    for wave in ([k for k in order if k in before], [k for k in order if k not in before]):
        known = {at: float(np.median(x)) for at, x in found.items()}
        asked = {pool.submit(play_part, (*jobs[k], known)): k for k in wave}
        for task in as_completed(asked):
            k = asked[task]
            start, x, off, fixes = task.result()
            i = round((start - first) * FS_OUT)
            out[i:i + len(x)] += x[:max(0, len(out) - i)]
            errors[k] = off
            for n, miss, fix in zip(jobs[k][1], off, fixes):
                if np.isfinite(miss):
                    found.setdefault((n.string, n.pitch), []).append(fix + miss)
            done += 1
            played += length[k]
            told(done, len(jobs), played / sum(length))
    return out, first, [j[1] for j in jobs], errors
