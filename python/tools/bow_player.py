"""A simple player for bowed instruments: turns written notes into bow and finger gestures.

Used by the render scripts. Gestures are plain defaults, not a model of a musician.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
import soundfile as sf
from render_samples import fade_end
from scipy.signal import resample_poly

from vibestrings.calibration.pitch import cents, partial_frequency, period_cents
from vibestrings.exciters.bow import Bow, BowStroke
from vibestrings.exciters.finger import PitchCurve
from vibestrings.exciters.pluck import Damp
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.resonators.modal_body import ModalBody

FS_OUT, FS = 48000, 96000


@dataclass(frozen=True)
class Note:
    pitch: int | None     # MIDI; None is a rest
    beats: float
    level: float = 1.0    # 1 = mezzo forte; changes speed and force together
    slur: bool = False    # same bow as the note before
    vibrato: float = 1.0
    string: int | None = None
    gap: float = 0.0      # share of the note with the bow stopped at its end


@dataclass(frozen=True)
class Player:
    """An instrument and the way it is played at a mezzo forte."""
    strings: tuple
    open: tuple              # MIDI notes of the open strings
    body: ModalBody
    force: tuple             # N, per string, for the open string
    distance: float | tuple  # m, bow to bridge; one value, or one per string
    speed: float             # m/s
    attack: float            # s, to reach the bow speed
    vibrato_cents: float
    vibrato_rate: float      # Hz
    ear_partial: int = 1     # partial listened to for the pitch; low ones can be weak.
                             # 0: the period of each note, with its vibrato
    high_relief: float = 0.5 # bow force falls as (length of the stopped string)^this
    lift: float = 0.8        # share of the speed when the bow leaves for another string
    rehearsals: int = 1      # times the phrase is played to correct the finger
    damping: float = 0.0     # N s/m, hand laid on a string when the bow has left it for
                             # another one; 0 lets it ring
    landing: tuple | None = None  # shares of the speed and force when the bow meets a
                             # string, already moving; None: it starts there, at rest
    bite: float = 0.85       # share of the force at the end of the attack

    def choose_string(self, note):
        if note.string is not None:
            return note.string
        fitting = [s for s in range(4) if 1 <= note.pitch - self.open[s] <= 9]
        return fitting[-1] if fitting else int(np.argmax([note.pitch == p for p in self.open]))

    def bow_phrase(self, notes, beat, seed=0, corrections=None):
        """Events for a list of notes: bow strokes and pitch curves, and the duration.

        corrections: cents added to each note by the finger, see `listen`.
        """
        corrections = np.zeros(len(notes)) if corrections is None else corrections
        rng = np.random.default_rng(seed)
        events, curves, t, direction = [], {s: [] for s in range(4)}, 0.05, 1.0
        points, last = [], None                      # stroke being built, and its string

        def close(lift):
            nonlocal points
            if points:
                time, speed, _ = points[-1]
                points.append((time + 0.03, lift * speed, 0.0))
                events.append(BowStroke(last, tuple(points)))
            points = []

        for k, n in enumerate(notes):
            if n.pitch is None:
                close(0.8)                           # the string is left to ring
                last, t = None, t + n.beats * beat
                continue
            s, length = self.choose_string(n), n.beats * beat
            semitones = n.pitch - self.open[s]
            if s != last:
                close(self.lift)
                if self.damping and last is not None:
                    events.append(Damp(t + 0.03, last, self.damping))
            if not n.slur:
                direction = -direction
            speed = self.speed * n.level**0.7 * direction
            # Same place in the playable range when the string is shorter.
            force = self.force[s] * n.level**0.8 * 2 ** (-semitones * self.high_relief / 12)
            fast = min(self.attack, 0.2 * length)
            end = t + length * (1 - n.gap)
            start = max(t, points[-1][0] + 1e-3) if points else t
            if not points:
                moving, weight = self.landing or (0.3 if n.slur else 0.0, 0.5)
                points.append((start, moving * speed, weight * force))
            elif not n.slur:
                points.append((start + 0.3 * fast, 0.0, 0.6 * force))
            # Lighter while the note forms: heavy attacks scratch longer.
            points.append((start + fast, 0.9 * speed, (1.0 if n.slur else self.bite) * force))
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
            depth = self.vibrato_cents * n.vibrato * (semitones > 0) * min(1.0, length / 0.5)
            rate = rng.normal(self.vibrato_rate, 0.15)
            steps = np.arange(0.012, length - 0.012, 0.008)
            grow = np.clip((steps - 0.08) / 0.25, 0, 1)
            phase = 2 * np.pi * rate * steps
            c.extend(zip((t + steps).tolist(),
                         (base - depth * grow * (0.35 + np.sin(phase))).tolist()))
            last, t = s, t + length
        close(0.8)                                   # the last note is left to ring
        events += [PitchCurve(s, tuple(c)) for s, c in curves.items() if c]
        return events, t

    def listen(self, notes, beat, seed, **kw):
        """Correct the finger as a player does by ear: cents to add to each note.

        Bow force flattens a note, by an amount that depends on string and pitch. The phrase
        is played without vibrato and the pitch of each note is measured.
        """
        if self.ear_partial == 0:
            return self.practise(notes, beat, seed, **kw)
        plain = [replace(n, vibrato=0.0) for n in notes]
        total = np.zeros(len(notes))
        for _ in range(self.rehearsals):
            events, end = self.bow_phrase(plain, beat, seed, total)
            total = total + self._errors(notes, beat, self.play(events, end + 0.2, **kw))
            total = np.clip(total, -35, 35)
        return total

    def practise(self, notes, beat, seed, good=3.0, **kw):
        """Play the phrase as it is, retune the notes off by more than `good` cents, repeat.

        A bowed string is chaotic, so a correction can also move the notes after it. The
        same gestures give the same sound: the best take is kept and can be played again.
        """
        total, best, kept = np.zeros(len(notes)), np.inf, None
        for take in range(self.rehearsals + 1):
            events, end = self.bow_phrase(notes, beat, seed, total)
            off = self._errors(notes, beat, self.play(events, end + 0.2, **kw))
            if np.mean(off**2) < best:
                best, kept = np.mean(off**2), total
            total = np.clip(total + np.where(np.abs(off) > good, off, 0.0), -35, 35)
        return kept

    def _errors(self, notes, beat, x):
        out, t = [], 0.05
        for n in notes:
            length = n.beats * beat * (1 - n.gap)
            if n.pitch is None:
                out.append(0.0)
                t += n.beats * beat
                continue
            part = x[int((t + 0.35 * length) * FS_OUT):int((t + 0.95 * length) * FS_OUT)]
            target = max(1, self.ear_partial) * 440 * 2 ** ((n.pitch - 69) / 12)
            off = 0.0
            if self.ear_partial == 0:
                off = -period_cents(part, FS_OUT, target)[0]
            elif length > 0.08:
                measured = partial_frequency(part, FS_OUT, target)
                off = float(np.clip(-cents(measured, target), -35, 35))
            out.append(off if n.pitch != self.open[self.choose_string(n)] else 0.0)
            t += n.beats * beat
        if self.ear_partial == 0:
            return np.array(out)
        # Single short notes scatter: use the median of the notes at the same pitch.
        pitches = np.array([-1 if n.pitch is None else n.pitch for n in notes])
        return np.array([np.median(np.asarray(out)[pitches == n.pitch]) if n.beats * beat < 0.3
                         else c for n, c in zip(notes, out)])

    def play(self, events, seconds, distance=None, width=0.010):
        distance = self.distance if distance is None else distance
        prepared = PreparedStrings(self.strings, FS, self.body, np.asarray(distance) / self.strings[0].length,
                                   tuning_axis=1, bow=Bow(width=width))
        pressure, _ = StringSimulator(prepared).render(int(seconds * FS), events)
        return fade_end(resample_poly(pressure, 1, FS // FS_OUT))

    def phrase(self, notes, beat, ring=0.9, seed=0, **kw):
        events, end = self.bow_phrase(notes, beat, seed, self.listen(notes, beat, seed, **kw))
        return self.play(events, end + ring, **kw)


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
