"""A simple player for bowed instruments: turns written notes into bow and finger gestures.

Gestures are plain defaults, not a model of a musician. One simulation plays the whole
phrase, so a slurred note keeps the vibration of the one before.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from scipy.signal import resample_poly

from ..calibration.pitch import cents, partial_frequency, period_cents
from ..exciters.bow import Bow, BowStroke
from ..exciters.finger import PitchCurve, Touch
from ..exciters.hammer import Hammer, Strike
from ..exciters.pluck import PIZZICATO, Damp, Pluck
from ..instruments.simulator import PreparedStrings, StringSimulator
from ..resonators.modal_body import ModalBody
from . import slur as slurs, vibrato
from .fingering import Hand, Neck, Request, choose
from .left_hand import beside_open, highest_stops, node, touch_range

FS_OUT, FS = 48000, 96000
# Stick of the bow thrown on the string: part of its mass, and hard wood on a thin contact. Assumed.
STICK = Hammer(0.004, 3.0e7, 1.5, 0.3)
# The grip of a loud attack. It starts above the first velocity and is whole at the second. The bow then reaches its speed in this share of
# the usual time, and lets go of the extra force in this many seconds.
GRIP_FROM, GRIP_FULL, GRIP_HASTE, GRIP_RELEASE = 96, 127, 0.5, 0.03
# Spiccato: (share of the contact, speed, force) of a bounce. The bow lands slowly and with all its weight:
# landing fast and light, it slips twice per period and the note jumps to the octave.
BOUNCE = ((0.01, 0.3, 1.0), (0.25, 0.7, 1.5), (0.5, 0.9, 1.8), (0.8, 0.9, 1.2), (1.0, 0.8, 0.0))
TECHNIQUES = ("", "spiccato", "tremolo", "pizzicato", "col legno")


@dataclass(frozen=True)
class Note:
    pitch: int | None     # MIDI; None is a rest
    beats: float
    level: float = 1.0    # 1 = mezzo forte; changes speed and force together
    slur: bool = False    # same bow as the note before
    vibrato: float = 1.0
    string: int | None = None
    gap: float = 0.0      # share of the note with the bow stopped at its end (staccato)
    technique: str = ""   # one of TECHNIQUES
    place: float = 1.0    # bow to bridge over the usual distance: below 1 sul ponticello, above sul tasto
    harmonic: int = 0     # partial left by a light finger; the pitch is the one heard
    slide: float = 0.0    # s, time the finger takes to slide from the note before, on its string
    finger: int | None = None      # of the left hand, imposed or chosen by `finger_phrase`
    position: int | None = None

    def __post_init__(self):
        if self.technique not in TECHNIQUES:
            raise ValueError(f"technique is one of {TECHNIQUES}")

    @property
    def stopped(self):
        """Pitch of the string without the light finger."""
        return self.pitch - (12 * np.log2(self.harmonic) if self.harmonic else 0.0)

    @property
    def bowed(self):
        return self.pitch is not None and self.technique not in ("pizzicato", "col legno")

    @property
    def spot(self):
        """`place`, nearer the bridge for a harmonic, whose loops are short."""
        return self.place * (min(1.0, 1.8 / self.harmonic) if self.harmonic else 1.0)


@dataclass(frozen=True)
class Player:
    """An instrument and the way it is played at a mezzo forte."""
    strings: tuple
    open: tuple              # MIDI notes of the open strings
    body: ModalBody
    force: tuple             # N, per string, for the open string
    distance: float | tuple  # m, bow to bridge; one value, or one per string
    speed: float             # m/s
    attack: float            # s, to reach the bow speed; on the highest string, see `attack_on`
    vibrato_cents: float
    vibrato_rate: float      # Hz, mean; each note has its own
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
    pluck_place: float = 0.095     # m from the bridge, finger of the pizzicato or stick
    pluck_force: tuple = (1.8, 1.6, 1.5, 1.7)       # N, per string
    pluck_damping: float = 3.0     # N s/m, hand that stops a plucked note
    stick_speed: float = 1.0       # m/s, col legno
    high_force: float = 1.0        # share of the force kept from 13 semitones above the open string
    vibrato_habit: vibrato.Habit = vibrato.VIOLIN
    vibrato_life: float = 1.0      # 0: a perfect sine, 1: as irregular as a real hand, see `vibrato`
    reach: int = 19                # semitones above the open string, within the fingerboard
    top_reach: int = 27            # the same on the highest string
    attack_growth: float = 0.0     # the attack grows as (pitch of the highest string over that of the string)^this
    least_attack: tuple = ()       # s, per string: however loud, the bow does not reach its speed sooner; empty: no limit
    grip: tuple = ()               # extra force, as a share of the usual one, per string, at the end of the loudest attacks; empty: no grip
    hair_roughness: float = Bow.roughness    # friction of the hair, relative spread from grain to grain: the noise of the bow
    tremolo_rate: float = 13.0     # strokes per second, assumed
    harmonic_force: float = 0.4    # share of the usual force when a light finger is on the string

    def finger_phrase(self, notes, hand):
        """The same notes with the string, finger and position chosen, see `fingering`.

        hand: a `Hand`. Harmonics and notes that already have a string keep it.
        """
        asked, t = [], 0.0
        for k, n in enumerate(notes):
            if n.pitch is not None and not n.harmonic:
                asked.append((k, Request(t, t + n.beats, n.pitch, string=n.string, finger=n.finger,
                                         position=n.position)))
            t += n.beats
        choose([q for _, q in asked], Neck(self.open, hand, self.reach, self.top_reach), refuse=False, second=2.0)
        out = list(notes)
        for k, q in asked:
            out[k] = replace(notes[k], string=q.string, finger=q.finger, position=q.position)
        return out

    def choose_string(self, note):
        if note.string is not None:
            return note.string
        if note.harmonic:
            stops = [note.stopped - p for p in self.open]
            natural = [s for s, x in enumerate(stops) if abs(x) < 0.3]
            fitting = natural or [s for s, x in enumerate(stops) if 1 <= x <= self.reach]
            if not fitting:
                raise ValueError("this harmonic is out of reach")
            return fitting[-1]
        fitting = [s for s in range(4) if 1 <= note.pitch - self.open[s] <= 9]
        if fitting:
            return fitting[-1]
        if note.pitch in self.open:
            return self.open.index(note.pitch)
        if 0 < note.pitch - self.open[-1] <= self.top_reach:
            return len(self.open) - 1
        raise ValueError(f"note {note.pitch} is out of the range of this instrument")

    def attack_on(self, string, haste=1.0):
        """s, to reach the bow speed on a string: a low one that is started too fast scratches before its waves settle.
        haste: factor on the usual time, under 1 for a sharper attack. It does not go under `least_attack`."""
        usual = self.attack * 2 ** (self.attack_growth * (self.open[-1] - self.open[string]) / 12)
        return max(haste * usual, self.least_attack[string] if self.least_attack else 0.0)

    def grip_on(self, string, velocity):
        """(extra share of the force, factor on the time of the attack) for a loud note: the bow catches the string, then lets go.

        The attack may then be shorter than `least_attack`: a short scratch is wanted here. (0, 1) up to `GRIP_FROM`."""
        amount = min(1.0, max(0.0, (velocity - GRIP_FROM) / (GRIP_FULL - GRIP_FROM)))
        if not self.grip or not self.grip[string] or not amount:
            return 0.0, 1.0
        return amount * self.grip[string], 1 - (1 - GRIP_HASTE) * amount

    def closer(self, semitones):
        """The bow follows the shorter string above the octave: factor on its distance to the bridge."""
        return 2 ** (-max(0.0, semitones - 12) / 12)

    def weight(self, string, semitones, level):
        """Bow force of a note: the same place in the playable range when the string is shorter."""
        high = 1 - (1 - self.high_force) * min(1.0, max(0.0, semitones - 10) / 3)
        return self.force[string] * level**0.8 * 2 ** (-semitones * self.high_relief / 12) * high

    def travels(self, notes):
        """The bow leaves its usual place, or the string is also plucked elsewhere."""
        return any(n.spot != 1.0 or not n.bowed or self.closer(n.stopped - self.open[self.choose_string(n)]) < 1 for n in notes if n.pitch is not None)

    def stroke(self, n, points, start, end, speed, force, fast, way=None):
        """(time, speed, force) of the bow for one note. points: the stroke it goes on with, if any. way: the `Slur` that leads to it."""
        # Near the bridge a string answers only to a slower bow with more force; with the usual one it
        # jumps to the octave.
        force = force * n.place ** (-0.5 if n.place < 1 else -1.2)
        speed = speed * min(1.0, n.place) ** 0.75
        if n.harmonic:
            force = self.harmonic_force * force
        if n.technique == "spiccato":            # lands moving, leaves before the end: a bounce
            contact = min(0.09, 0.6 * (end - start))
            turn = [(start, 0.0, 0.0)] if points else []
            return turn + [(start + x * contact, v * speed, f * force) for x, v, f in BOUNCE]
        out = []
        if n.technique == "tremolo":
            count = max(2, round(self.tremolo_rate * (end - start)))
            each = (end - start) / count
            for k in range(count):
                v = 0.9 * speed * (-1) ** k
                t = start + k * each
                out += [(t, 0.0, 0.7 * force), (t + 0.3 * each, v, force), (t + 0.75 * each, v, force)]
            return out
        if not points:
            moving, weight = self.landing or (0.3 if n.slur else 0.0, 0.5)
            out.append((start, moving * speed, weight * force))
        elif not n.slur:
            out.append((start + 0.3 * fast, 0.0, 0.6 * force))
        # Lighter while the note forms: heavy attacks scratch longer.
        if way and points:
            out += slurs.lighten(way, start, end - start, speed, force)
            fast = out[-1][0] - start
        else:
            out.append((start + fast, 0.9 * speed, (1.0 if n.slur else self.bite) * force))
        out.append((start + max(fast + 0.01, 0.45 * (end - start)), speed, 1.05 * force))
        out.append((end - 0.25 * fast, 0.85 * speed, 0.9 * force))
        if n.gap:
            out.append((end, 0.0, 0.7 * force))
        return out

    def chains(self, notes, beat):
        """[[(number, start, end)]] of the notes of each slur, in s from the start of the phrase."""
        out, t = [], 0.05
        for k, n in enumerate(notes):
            end = t + n.beats * beat
            if n.slur and n.bowed and not n.technique and out and out[-1][-1][0] == k - 1 and not notes[k - 1].gap:
                out[-1].append((k, t, end))
            elif n.bowed and not n.technique:
                out.append([(k, t, end)])
            t = end
        return [x for x in out if len(x) > 1]

    def bow_phrase(self, notes, beat, seed=0, corrections=None):
        """Events for a list of notes: bow strokes and pitch curves, and the duration.

        corrections: cents added to each note by the finger, see `listen`.
        """
        corrections = np.zeros(len(notes)) if corrections is None else corrections
        rng = np.random.default_rng(seed)
        events, curves, t, direction = [], {s: [] for s in range(4)}, 0.05, 1.0
        points, last = [], None                      # stroke being built, and its string
        touched, plucked = {}, {}                    # light finger; plucked notes, by string
        usual = np.broadcast_to(self.distance, (4,))
        travels, ways, sways = self.travels(notes), {}, {}
        for chain in self.chains(notes, beat):       # [(number, start, end)] of the notes of one slur
            own = np.random.default_rng((seed, chain[0][0]))
            depths = [self.vibrato_cents * notes[k].vibrato * notes[k].bowed for k, _, _ in chain]
            line = vibrato.line([x[1:] for x in chain], depths, own.normal(self.vibrato_rate, 0.20), own, self.vibrato_habit, self.vibrato_life)
            sways.update((k, x) for (k, _, _), x in zip(chain, line))
            for (j, _, _), (k, _, _) in zip(chain, chain[1:]):
                same = self.choose_string(notes[j]) == self.choose_string(notes[k])
                ways[k] = slurs.draw(np.random.default_rng((seed, k, 1)), notes[k].stopped - notes[j].stopped if same else 0)

        def close(lift, stays=0.0):
            nonlocal points
            if points:
                time, speed, force = points[-1][:3]
                if stays:                            # the bow rolls over to the next string
                    time += stays
                    points.append((time, speed, 0.9 * force, *points[-1][3:]))
                points.append((time + 0.03, lift * speed, 0.0, *points[-1][3:]))
                events.append(BowStroke(last, tuple(points)))
            points = []

        for k, n in enumerate(notes):
            if n.pitch is None:
                close(0.8)                           # the string is left to ring
                last, t = None, t + n.beats * beat
                continue
            s, length = self.choose_string(n), n.beats * beat
            semitones = n.pitch - self.open[s]
            if n.harmonic:
                semitones = n.stopped - self.open[s]
                semitones = 0.0 if abs(semitones) < 0.3 else semitones
                stop = self.strings[s].length * 2 ** (-semitones / 12)
                bow = usual[s] * n.spot * self.closer(semitones) + 0.01 if n.bowed else 0.0
                events.append(Touch(max(0.0, t - 0.01), s, node(stop, n.harmonic, bow), 0.5))
                touched[s] = True
            elif touched.pop(s, False):
                events.append(Touch(t, s, 0.0, 0.0))
            if not n.bowed:
                close(self.lift)
                force = self.pluck_force[s] * n.level
                if n.technique == "pizzicato":
                    events.append(Pluck(t, s, force, 1.2, PIZZICATO))
                else:
                    events.append(Strike(t, (s,), self.stick_speed * n.level, STICK))
                follower = notes[k + 1] if k + 1 < len(notes) else None
                if follower is None or not (follower.pitch and self.choose_string(follower) == s
                                            and follower.technique == n.technique):
                    events.append(Damp(t + length * (1 - n.gap), s, self.pluck_damping))
            elif s != last:
                stays = ways[k].overlap if k in ways else 0.0
                close(self.lift, stays)
                if self.damping and last is not None:
                    events.append(Damp(t + stays + 0.03, last, self.damping))
            if not n.slur and n.bowed:
                direction = -direction
            speed = self.speed * n.level**0.7 * direction
            force = self.weight(s, semitones, n.level)
            fast = min(self.attack_on(s), 0.2 * length)
            end = t + length * (1 - n.gap)
            start = max(t, points[-1][0] + 1e-3) if points else t
            for time, v, f in self.stroke(n, points, start, end, speed, force, fast, ways.get(k)) if n.bowed else ():
                points.append((time, v, f, usual[s] * n.spot * self.closer(semitones)) if travels else (time, v, f))
            # Left hand: lands in 8 ms, then vibrato grows, mostly below the note.
            base = 100.0 * semitones + rng.normal(0, 2.0) + corrections[k]
            c, landing, (when, swing) = curves[s], 0.004, sways.get(k, ((), ()))
            if k in ways and s == last and not n.slide:
                takes = min(ways[k].glide, 0.5 * length)
                while len(c) > 1 and c[-1][0] >= t - 0.5 * takes - 0.001:
                    c.pop()
                landing = 0.5 * takes
                there = base + (float(np.interp(t + landing, when, swing)) if semitones > 0 and len(when) else 0.0)
                c += slurs.glide(max(t - landing, c[-1][0] + 0.001), takes, c[-1][1], there)
                middle, flesh = t, slurs.WRITTEN * ways[k].flesh * self.strings[s].impedance
                events += [Damp(middle - 0.5 * slurs.LEAVING, s, flesh), Damp(middle + 0.5 * slurs.LEAVING, s, 0.0)]
            elif c and c[-1][0] >= t - 0.008:
                c.pop()
            if k in ways and s == last and not n.slide:
                pass
            elif c and n.slide:
                landing = min(n.slide, 0.8 * length)
                c.append((t, c[-1][1]))
                c += [(t + x * landing, c[-1][1] + (base - c[-1][1]) * 0.5 * (1 - np.cos(np.pi * x)))
                      for x in np.linspace(0, 1, 9)[1:-1]]
            elif c:
                c.append((t - 0.004, c[-1][1]))
            else:
                c.append((0.0, base))
            if c[-1][0] < t + landing - 1e-6:
                c.append((t + landing, base))
            depth = self.vibrato_cents * n.vibrato * (semitones > 0) * n.bowed * min(1.0, length / 0.5)
            rate = rng.normal(self.vibrato_rate, 0.20)
            steps = np.arange(landing + 0.008, length - 0.012, 0.008)
            if k in sways:
                there = c[-1][0] + 0.002
                c.extend((x, base + (y if semitones > 0 else 0.0)) for x, y in zip(when.tolist(), swing.tolist()) if there < x < t + length - 0.002)
            elif depth > 0:
                # A generator of its own: the rest of the phrase does not depend on it.
                own = np.random.default_rng((seed, k))
                sway = vibrato.curve(steps, depth, rate, own, self.vibrato_habit, self.vibrato_life,
                                     delay=landing + 0.076)
                c.extend(zip((t + steps).tolist(), (base + sway).tolist()))
            else:
                c.extend(((t + x), base) for x in steps.tolist())
            if semitones == 0 and n.bowed and not n.harmonic and n.vibrato > 0 and length > 0.3:
                # An open string: the finger vibrates beside it, see `beside_open`.
                other, stop = beside_open(self.open, s)
                if not touched.get(other):
                    c, base, own = curves[other], 100.0 * stop, np.random.default_rng((seed, k))
                    while c and c[-1][0] >= t + 0.076:
                        c.pop()
                    c += [(t + 0.076, c[-1][1]), (t + 0.084, base)] if c else [(0.0, base)]
                    events.append(Damp(t + 0.08, other, 0.0))            # a hand that stopped this string leaves it
                    steps = np.arange(0.092, length - 0.012, 0.008)
                    sway = vibrato.curve(steps, self.vibrato_cents * n.vibrato * min(1.0, length / 0.5), rate, own,
                                         self.vibrato_habit, self.vibrato_life, delay=0.12)
                    c.extend(zip((t + steps).tolist(), (base + sway).tolist()))
            last, t = s if n.bowed else None, t + length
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
            if self.ear_partial == 0 and n.bowed:
                off = -period_cents(part, FS_OUT, target)[0]
            elif length > 0.08 and n.bowed:
                measured = partial_frequency(part, FS_OUT, target)
                off = float(np.clip(-cents(measured, target), -35, 35))
            out.append(off if abs(n.stopped - self.open[self.choose_string(n)]) >= 0.3 else 0.0)
            t += n.beats * beat
        if self.ear_partial == 0:
            return np.array(out)
        # Single short notes scatter: use the median of the notes at the same pitch.
        pitches = np.array([-1 if n.pitch is None else n.pitch for n in notes])
        return np.array([np.median(np.asarray(out)[pitches == n.pitch]) if n.beats * beat < 0.3
                         else c for n, c in zip(notes, out)])

    def play(self, events, seconds, distance=None, width=0.010):
        distance = self.distance if distance is None else distance
        usual, extra = np.asarray(distance), {}
        places = [p[3] for e in events if isinstance(e, BowStroke) and e.moves for p in e.points]
        if places:
            extra["bow_range"] = min(places), max(places)
        if any(isinstance(e, (Pluck, Strike)) for e in events):
            usual = self.pluck_place
        written, above = events, np.full(len(self.strings), 1200.0)
        while True:
            strings, events, extra["highest"] = highest_stops(written, self.strings, above)
            lengths = np.array([s.length for s in strings])
            prepared = PreparedStrings(strings, FS, self.body, np.minimum(usual / lengths, 0.45),
                                       tuning_axis=1, bow=Bow(width=width, roughness=self.hair_roughness),
                                       touch_range=touch_range(events, strings), **extra)
            # The stiffness filter of a low string may fill the loop: the curves it cannot follow get room of their own.
            short = {e.string for e in events if isinstance(e, PitchCurve) and above[e.string] > 0.0
                     and not prepared.has_room(e.string, [c for _, c in e.points])}
            if not short:
                break
            above[list(short)] = 0.0
        pressure, _ = StringSimulator(prepared).render(int(seconds * FS), events)
        out = resample_poly(pressure, 1, FS // FS_OUT)
        n = int(0.15 * FS_OUT)
        out[-n:] *= 0.5 * (1 + np.cos(np.linspace(0, np.pi, n)))
        return out

    def phrase(self, notes, beat, ring=0.9, seed=0, **kw):
        events, end = self.bow_phrase(notes, beat, seed, self.listen(notes, beat, seed, **kw))
        return self.play(events, end + ring, **kw)


@dataclass(frozen=True)
class Style:
    """A player with the hand and the habits that a score needs."""
    player: Player
    hand: Hand
    roll: float           # s, low strings of a broken chord before the others
    stroke: float         # s, longest bow stroke
