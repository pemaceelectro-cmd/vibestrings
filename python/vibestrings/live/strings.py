"""Plucked, electric and bowed instruments under the keys: which string, which finger, which gesture."""
from __future__ import annotations

import math

import numpy as np

from ..performance import slap, slur, vibrato
from ..performance.bowed import BOUNCE, GRIP_RELEASE
from ..performance.fingering import Neck
from ..performance.left_hand import FRET_HEIGHT, PULL, beside_open, node
from ..performance.one_note import over_board
from ..performance.plucked import MUTE
from .hand import FRESH, LiveHand
from .sway import Sway

PLUCKED = ("normal", "palm mute", "harmonic", "legato")
BOWED = ("arco legato", "arco sustain", "pizzicato", "spiccato", "tremolo", "sul ponticello", "sul tasto", "harmonic")
GRIPPING = ("arco legato", "arco sustain", "sul ponticello", "sul tasto")       # articulations whose loud notes catch the string
PARTIALS = (2, 3, 4)
FINGER_CENTS, FINGER_RATE = 12.0, 4.8        # vibrato of a plucked note with the wheel full up: assumed


class LivePlucked:
    """A guitar, a bass, or the pizzicato of the violin family."""

    articulations = PLUCKED
    controls = ("vibrato", "vibrato rate", "sustain")

    def __init__(self, plucked, strings, now):
        """strings: `LiveStrings`, or something that plays the same calls. now: () -> time in s."""
        self.p, self.strings, self.now = plucked, strings, now
        count = len(plucked.strings)
        reach = strings.reach
        self.hand = LiveHand(Neck(plucked.tuning, plucked.hand, min(plucked.reach, *reach), min(plucked.top_reach, reach[-1]), skip=0.0))
        self.where, self.pedal, self.waiting = {}, False, set()       # note: string; strings held by the pedal
        self.articulation, self.refused, self.later = PLUCKED[0], 0, None
        self.wheel, self.depth, self.faster = 0.0, 0.0, 1.0
        self.sways = [Sway(vibrato.FRETTED if plucked.by == "fret" else vibrato.VIOLIN, FINGER_RATE, FINGER_CENTS,
                           upward=plucked.by == "fret", seed=i) for i in range(count)]
        self.turn = [0] * count                      # number of the last note of each string
        self.struck, self.velocity = [-1.0] * count, [0] * count      # when and how the last one was played
        self.touched = [False] * count
        self.slaps = over_board(plucked) and plucked.technique == "slap"

    # --- notes
    def note_on(self, note, velocity):
        kind, pitch, partial = self.articulation, note, 0
        if note in self.where:                       # the same key again: the same string
            self._free(self.where.pop(note))
        if kind == "harmonic":
            s, pitch, partial = self._harmonic(note)
            if s is None:
                self.refused += 1
                return
            self.hand.take(s, pitch)
        else:
            slur = self._slur(note) if kind == "legato" else None
            if slur is not None:
                self._legato(slur, note)
                return
            s = self.hand.place(note, self.waiting)
            if s is None:
                s = self._make_room(note)
            if s is None:
                self.refused += 1
                return
        self.where[note] = s
        self._strike(s, pitch - self.p.tuning[s], velocity, kind, partial)

    def _make_room(self, note):
        """A note of the same chord goes to another string, if that lets this one be played."""
        found = self.hand.exchange(note, [s for s, t in enumerate(self.struck) if self.now() - t < FRESH])
        if found is None:
            return None
        s, to = found
        moved = next(n for n, t in self.where.items() if t == s)
        self._free(s)
        self.hand.take(to, moved)
        self.where[moved] = to
        self._strike(to, moved - self.p.tuning[to], self.velocity[s], self.articulation)
        self.hand.take(s, note)
        return s

    def _strike(self, s, stop, velocity, kind, partial=0):
        self.waiting.discard(s)
        self.turn[s] += 1
        self.struck[s], self.velocity[s] = self.now(), velocity
        turn, strings, p = self.turn[s], self.strings, self.p
        if self.touched[s]:
            strings.touch(s, 0.0, 0.0)
            self.touched[s] = False
        self.sways[s].start()
        strings.jump(s, stop)
        force = p.force[s] * max(0.1, velocity / 100)
        if self.slaps:
            strings.slap(s, slap.way(s, len(self.turn)), force)
        else:
            strings.pluck(s, force, p.angle, p.profile[s])
        if partial:
            length = strings.length(s, stop)
            self.touched[s] = strings.touch(s, node(length, partial, p.from_bridge * 0.5), 1.0)
            self.later(0.09, lambda: self.turn[s] == turn and self._lift(s))
        if kind == "palm mute":
            self.later(0.015, lambda: self.turn[s] == turn and strings.damp(s, MUTE))

    def _lift(self, s):
        self.strings.touch(s, 0.0, 0.0)
        self.touched[s] = False

    def _harmonic(self, note):
        """(string, stopped pitch, partial) of a harmonic that sounds at this note: natural ones first."""
        found = []
        for partial in PARTIALS:
            stop = note - 12 * np.log2(partial)
            for s, p in enumerate(self.p.tuning):
                x = stop - p
                natural = abs(x) < 0.3
                if s in self.hand.held or not (natural or 1 <= round(x) <= min(self.strings.reach[s], self.p.reach)):
                    continue
                x = 0 if natural else round(x)
                if self.strings.can_touch(s, x, partial, self.p.from_bridge * 0.5):
                    found.append((not natural, partial, x, s))
        if not found:
            return None, note, 0
        _, partial, x, s = min(found)
        return s, self.p.tuning[s] + x, partial

    def _slur(self, note):
        """String of the held note that this one goes on from: the nearest that can reach it."""
        near = [(abs(n - note), s) for n, s in self.where.items()
                if n != note and 0 <= note - self.p.tuning[s] <= self.strings.reach[s] and abs(n - note) <= 7]
        return min(near)[1] if near else None

    def _legato(self, s, note):
        """Hammer-on or pull-off: the finger alone makes the string sound again."""
        before = self.strings.stop_at[s]
        stop = note - self.p.tuning[s]
        self.where[note] = s
        self.hand.take(s, note)
        self.turn[s] += 1
        if stop > before:
            self.strings.push_end(s, 0.002, -FRET_HEIGHT, lifted=FRET_HEIGHT)
            self.later(0.002, lambda: self.strings.stop(s, stop, 0.002))
        elif stop < before:
            self.strings.push_end(s, 0.006, -0.3 * PULL, PULL)
            self.later(0.006, lambda: (self.strings.push_end(s, 0.001, 0.3 * PULL, -PULL), self.strings.stop(s, stop, 0.002)))

    def note_off(self, note):
        s = self.where.pop(note, None)
        if s is None:
            return
        left = [n for n, t in self.where.items() if t == s]
        if left:                                     # a slur back to the note still held
            if self.hand.held.get(s) is not None and self.hand.held[s].pitch == note:
                self._legato(s, left[-1])
            return
        if self.pedal:
            self.waiting.add(s)
            self.hand.leave(s)
        else:
            self._free(s)

    def _free(self, s):
        self.hand.leave(s)
        self.waiting.discard(s)
        self.strings.damp(s, self.p.damping)

    def control(self, name, value):
        if name == "sustain":
            self.pedal = value >= 0.5
            if not self.pedal:
                for s in list(self.waiting):
                    self._free(s)
        elif name == "vibrato":
            self.depth = value
        elif name == "vibrato rate":
            self.faster = 0.5 + value

    def bend(self, semitones):
        self.wheel = 100.0 * semitones

    def panic(self):
        self.where.clear()
        self.waiting.clear()
        self.hand.clear()
        for s in range(len(self.turn)):
            self.turn[s] += 1
            self._free(s)

    @property
    def sounding(self):
        return self.strings.sounding

    def run(self, n):
        seconds = n / self.strings.fs
        for s, sway in enumerate(self.sways):
            moving = self.depth > 0 and self.strings.stop_at[s] > 0
            self.strings.sway[s] = self.wheel + (sway.step(seconds, self.depth, self.faster) if moving else 0.0)
        return self.strings.run(n)


class LiveBowed:
    """The violin family. Two strings at most sound together under the bow, neighbours.

    "arco legato" plays one line: notes that touch or overlap share a bow, a chord keeps its top note, and a key played again or a
    long phrase changes the bow. "arco sustain" gives each note its own stroke, and keys held together are a double stop. In the
    other articulations, keys that overlap are slurred, and keys pressed within FRESH seconds are a double stop. Detached keys change the direction of the bow, except on a string
    that it has just left. The level follows the velocity until the
    dynamics control moves; from then on the control sets the level, and the velocity the attack.
    An open string has its vibrato from a finger on the string beside it, see `beside_open`.
    """

    articulations = BOWED
    controls = ("dynamics", "vibrato", "vibrato rate", "bow place", "sustain")
    PLACES = {"sul ponticello": 0.45, "sul tasto": 1.6}
    NEAREST, FARTHEST = 0.4, 1.7                     # places of the bow, over the usual one
    SETTLE = 0.04                                    # s, time constant of the dynamics
    BESIDE = 0.08                                    # s, before a finger comes beside an open string
    RINGING = 0.08                                   # s, time constant of the speed at which the bow comes back to a string that it left
    BACK = 0.7                                       # share of the speed when it comes back at once
    BRIDGE = 0.06                                    # s, legato: silence between two keys that the bow does not hear
    PHRASE = 0.6                                     # legato: share of the longest stroke after which the bow turns with the next note
    LEAP = 3                                         # semitones: the least interval of a double stop whose keys do not come together
    RETAKEN = 0.2                                    # s, silence under which the bow goes on in the same direction

    def __init__(self, style, strings, pizzicato, now):
        """pizzicato: a `LivePlucked` for the notes without the bow."""
        self.style, self.player, self.strings, self.pizz, self.now = style, style.player, strings, pizzicato, now
        p = self.player
        self.hand = LiveHand(Neck(p.open, style.hand, min(p.reach, *strings.reach), min(p.top_reach, strings.reach[-1]), skip=4.0))
        self.articulation, self.refused, self.later = BOWED[0], 0, None
        self.held = []                               # keys down: [note, velocity, string], oldest first
        self.under = {}                              # strings under the bow: articulation
        self.tracks = {}                             # string: [(time, speed, force)], shares and newtons
        self.usual = np.broadcast_to(np.asarray(p.distance, float), (4,)).copy()
        self.direction, self.since, self.latest = 1.0, 0.0, -1.0
        self.level = self.goal = 0.8
        self.moved = False                           # the dynamics control has been used
        self.pedal, self.wheel, self.depth, self.faster, self.place = False, 0.0, 1.0, 1.0, 1.0
        self.sways = [Sway(p.vibrato_habit, p.vibrato_rate, p.vibrato_cents, p.vibrato_life, seed=i) for i in range(4)]
        self.slurs = np.random.default_rng(0x51F)    # no two slurs alike
        self.at_place = self.usual.copy()            # m, where the bow is on each string
        self.touched, self.harmonics = [False] * 4, [0] * 4
        self.left = [-math.inf] * 4                  # when the bow last left each string
        self.taken = [-math.inf] * 4                 # when it last took it
        self.lifted, self.lifts = None, 0            # legato: the key just released, whose bow waits for the next note
        self.returned = -1.0                         # when a slur last went back to a key still down
        self.beside = [None] * 4                     # the open string under the bow for which a finger vibrates on this one
        self.fingered = [0] * 4                      # times that a finger came or left, to know an old reminder
        self.kept = set()                            # keys up, held by the pedal
        self.serial = 0
        for s in range(4):
            strings.bowed(s)

    # --- gestures
    def _weight(self, s, stop, kind):
        """Force in N at level 1. A harmonic brings the bow nearer the bridge, but does not press more."""
        place = self.PLACES.get(kind, 1.0) * self.place
        force = self.player.weight(s, stop, 1.0) * place ** (-0.5 if place < 1 else -1.2)
        return force * (self.player.harmonic_force if kind == "harmonic" else 1.0)

    def _spot(self, s, kind):
        spot = self.PLACES.get(kind, 1.0) * self.place
        if kind == "harmonic" and self.harmonics[s]:
            spot *= min(1.0, 1.8 / self.harmonics[s])
        return min(self.FARTHEST, max(self.NEAREST, spot))

    def _pace(self, s, kind):
        return min(1.0, self.PLACES.get(kind, 1.0) * self.place) ** 0.75

    def _value(self, s, t):
        """(speed, force) of the bow on string s at time t."""
        track = self.tracks.get(s)
        if not track:
            return 0.0, 0.0
        x = [p[0] for p in track]
        return float(np.interp(t, x, [p[1] for p in track])), float(np.interp(t, x, [p[2] for p in track]))

    def _set(self, s, points):
        """The bow goes from where it is through these points, then keeps the last one."""
        t = self.now()
        self.tracks[s] = [(t, *self._value(s, t)), *(p for p in points if p[0] > t)]

    def _leave(self, s, slurred=False):
        """The bow leaves the string, which rings on. slurred: it rolls over to the next one."""
        t = self.now()
        speed, force = self._value(s, t)
        stays = slur.draw(self.slurs, 0).overlap if slurred else 0.0
        self.under.pop(s, None)
        self.left[s] = t
        self._alone(s)
        self._set(s, [(t + stays, speed, 0.8 * force)] * slurred + [(t + stays + 0.03, self.player.lift * speed, 0.0)])
        if self.player.damping:
            self.later(stays + 0.03, lambda: s in self.under or self.strings.damp(s, self.player.damping))

    def _attack(self, s, stop, velocity, kind, slurred):
        """The bow takes string s, or turns on it."""
        t, w, v = self.now(), self._weight(s, stop, kind), self.direction * self._pace(s, kind)
        grip, haste = self.player.grip_on(s, velocity) if kind in GRIPPING and not slurred else (0.0, 1.0)
        fast = haste * self.player.attack_on(s, 1.5 - 0.7 * velocity / 127)
        bite = 1.0 if slurred else self.player.bite * (0.85 + 0.25 * velocity / 127)
        fresh = s not in self.under
        self.strings.damp(s, 0.0)                    # the hand that stopped the string leaves it
        self.under[s] = kind
        self.taken[s] = t
        self.serial += 1
        serial = self.serial
        if kind == "spiccato":                       # lands moving slowly, leaves before the end: a bounce
            self._set(s, [(t + x * 0.09, a * v, b * w) for x, a, b in BOUNCE])
            self.later(0.09, lambda: self.serial == serial and self.under.pop(s, None))
            return
        points = []
        if fresh:
            moving, weight = self.player.landing or (0.3 if slurred else 0.0, 0.5)
            # A bow that starts at rest on a ringing string fights with it, and scratches.
            moving += (self.BACK - moving) * math.exp(-(t - self.left[s]) / self.RINGING)
            self.tracks[s] = [(t, moving * v, weight * w)]
        elif not slurred:
            points.append((t + 0.3 * fast, 0.0, 0.6 * w))
        points.append((t + fast, 0.9 * v, (bite + grip) * w))
        if grip:
            points.append((t + fast + GRIP_RELEASE, 0.925 * v, bite * w))
        points.append((t + fast + 0.12, v, 1.05 * w))
        self._set(s, points)
        if kind == "tremolo":
            self._shake(s, serial, fast)

    def _shake(self, s, serial, after):
        each = 1 / self.player.tremolo_rate

        def turn():
            if self.serial != serial or self.under.get(s) != "tremolo":
                return
            self.direction = -self.direction
            t, v = self.now(), 0.9 * self.direction * self._pace(s, "tremolo")
            w = self._weight(s, self.strings.stop_at[s], "tremolo")
            self._set(s, [(t + 0.15 * each, 0.0, 0.7 * w), (t + 0.4 * each, v, w)])
            self.later(each, turn)

        self.later(max(after, 0.7 * each), turn)

    def _turn(self):
        """The bow comes to its end and goes back, under the same notes."""
        self.direction, self.since = -self.direction, self.now()
        for s, kind in self.under.items():
            if kind not in ("spiccato", "tremolo"):
                self._reverse(s)

    def _reverse(self, s):
        """The bow stops on a string and goes on in the present direction, as softly as it can."""
        t, kind = self.now(), self.under[s]
        fast, v, w = self.player.attack_on(s, 1.5), self.direction * self._pace(s, kind), self._weight(s, self.strings.stop_at[s], kind)
        self._set(s, [(t + 0.35 * fast, 0.0, 0.7 * w), (t + fast, 0.9 * v, w), (t + fast + 0.1, v, 1.05 * w)])

    # --- notes
    def _finger(self, s, stop, start=None):
        """The left hand goes to a stop, before the sound on a silent string. start: the string of the note before in a slur, whose hand
        goes on. Returns what this slur is like."""
        way = slur.draw(self.slurs, stop - self.strings.stop_at[s]) if start is not None else None
        self.strings.damp(s, 0.0)
        if self.touched[s] and self.under.get(s) != "harmonic":
            self.strings.touch(s, 0.0, 0.0)
            self.touched[s] = False
        if self.strings.quiet(s):
            self.strings.jump(s, stop)
        elif start == s:
            self.strings.slide(s, stop, way.glide)
        else:
            self.strings.stop(s, stop)
        if start is None:
            self.sways[s].start()
        else:
            self.sways[s].follow(self.sways[start])
        self._alone(s)
        self.beside[s] = None
        self.fingered[s] += 1
        if stop == 0:
            serial = self.fingered[s]
            self.later(self.BESIDE, lambda: self.fingered[s] == serial and self._beside(s))
        return way

    def _slur(self, s, stop, kind, way):
        """The next note of a slur on the same string: the bow gives a little while the finger moves."""
        t, v, w, serial = self.now(), self.direction * self._pace(s, kind), self._weight(s, stop, kind), self.fingered[s]
        self._set(s, [(t + slur.EASED, way.speed * v, way.force * w), (t + slur.BACK_AGAIN, v, 1.05 * w)])
        self.strings.damp(s, way.flesh * self.strings.impedance(s))          # the finger that leaves, or comes, is soft
        self.later(slur.LEAVING, lambda: self.fingered[s] == serial and self.strings.damp(s, 0.0))

    def _alone(self, s):
        """No finger vibrates any more for string s."""
        self.beside = [None if x == s else x for x in self.beside]

    def _beside(self, s):
        """Vibrato of an open string under the bow: a finger comes on the string beside it, if that one is free."""
        if self.strings.stop_at[s] or self.under.get(s) in (None, "harmonic", "spiccato") or self.depth <= 0:
            return
        k, stop = beside_open(self.player.open, s)
        if self.beside[k] is not None or k in self.under or stop > self.strings.reach[k]:
            return
        self.strings.damp(k, 0.0)
        self._finger(k, stop)
        self.beside[k] = s

    def note_on(self, note, velocity):
        kind, t = self.articulation, self.now()
        if kind == "pizzicato":
            for s in list(self.under):
                self._leave(s)
            self.held.clear()
            self.hand.clear()
            self.lifted, self.lifts = None, self.lifts + 1
            self.pizz.note_on(note, velocity)
            self.refused, self.pizz.refused = self.refused + self.pizz.refused, 0
            return
        legato = kind == "arco legato"
        self.lifts += 1                              # the bow that waited has its note
        lifted, self.lifted = self.lifted, None
        waiting = next((h for h in self.held if h[0] == lifted), None)
        if waiting and (not legato or lifted == note):       # the same note again: only a new attack tells it
            self._release(waiting)
        self._drop(note)
        chord = t - self.latest < FRESH and kind != "spiccato" and lifted is None
        others = [h for h in self.held if h[2] in self.under]
        if kind == "arco sustain":
            others = [h for h in others if h[2] in self.hand.held and self.hand.held[h[2]].pitch == h[0] and h[0] not in self.kept]
            fresh = [h for h in others if t - self.taken[h[2]] < FRESH]
            if len(fresh) >= 2:                      # the bow has no third string
                self.refused += 1
                return
            first = (fresh or others or [None])[-1]
            # A key held is a double stop with this one, whenever it was pressed. A step above or below, it is more likely the
            # end of a line whose keys overlap a little: the hand would jump to another string for nothing.
            if first and (fresh or abs(first[0] - note) >= self.LEAP):
                for x in [x for x in self.under if x != first[2]]:
                    self.hand.leave(x)
                    self._leave(x)
                if self._join(note, velocity, kind, first, bool(fresh)):
                    return
                if fresh:
                    self.refused += 1
                    return
            others = []                              # alone, with its own stroke
            for x in list(self.under):
                self._leave(x)
        elif chord and others and legato:            # one line: the top of a chord
            if note < others[-1][0]:
                return
            self.held.remove(others[-1])
            others = []
        elif chord and others:
            if len(others) == 2 or not self._join(note, velocity, kind, others[-1], True):
                self.refused += 1
            return
        else:
            chord = False
        slurred = bool(others) and kind not in ("spiccato", "tremolo")
        before = others[-1][2] if others else None
        self.hand.clear()
        stop, s = None, None
        if kind == "harmonic":
            s, stop = self._harmonic(note)
        else:
            s = self.hand.place(note, wanted=before)
            if s is not None:
                self.harmonics[s], stop = 0, note - self.player.open[s]
        if s is None:
            self.refused += 1
            return
        self.latest = t
        for other in [x for x in self.under if x != s]:
            self._leave(other, slurred)
        turns = slurred and legato and t - self.since > self.PHRASE * self.style.stroke      # better with a note than inside the next one
        if turns:
            self.direction, self.since = -self.direction, t
        elif not slurred and not (legato and chord):                     # the rest of a chord does not turn the bow again
            if s in self.under or t - self.left[s] > self.RETAKEN:       # else the string still moves with the last stroke
                self.direction = -self.direction
            self.since = t
        if not self.moved:
            self.goal = max(0.25, velocity / 90)
            if not self.under:
                self.level = self.goal
        way = self._finger(s, stop, before if slurred else None)
        if kind == "harmonic":
            length = self.strings.length(s, stop)
            self.touched[s] = self.strings.touch(s, node(length, self.harmonics[s], self.usual[s] * self._spot(s, kind) + 0.01), 0.5)
        self.held.append([note, velocity, s])
        for h in self.held:                          # slurred notes come back to the string they left
            if h[2] is not s and h[0] == note:
                h[2] = s
        if turns and self.under.get(s) == kind:
            self._reverse(s)
        elif slurred and self.under.get(s) == kind:
            self._slur(s, stop, kind, way)
        else:
            self._attack(s, stop, velocity, kind, slurred)
        gone = self.kept | {lifted} - {note}         # their keys are up: no slur goes back to them
        self.held = [h for h in self.held if h[0] not in gone]
        self.kept.clear()

    def _join(self, note, velocity, kind, first, exchange):
        """A second note under the bow, on a string beside the first. exchange: the first one may move to make room.
        False if there is no place."""
        s = self.hand.place(note, near=first[2])
        if s is None:
            found = self.hand.exchange(note, [first[2]], near=True) if exchange else None
            if found is None:                        # nor a second one farther away
                return False
            s, to = found
            self.hand.leave(s)
            self.hand.take(to, first[0])
            self._leave(s)
            first[2], self.harmonics[to] = to, 0
            self._finger(to, first[0] - self.player.open[to])
            self._attack(to, first[0] - self.player.open[to], first[1], kind, False)
            self.hand.take(s, note)
        self.harmonics[s] = 0
        self._finger(s, note - self.player.open[s])
        self.held.append([note, velocity, s])
        self._attack(s, note - self.player.open[s], velocity, kind, False)
        return True

    def _harmonic(self, note):
        found = []
        for partial in (2, 3, 4, 5):
            for s, p in enumerate(self.player.open):
                x = note - 12 * np.log2(partial) - p
                natural = abs(x) < 0.3
                if not (natural or partial == 4 and 1 <= round(x) <= self.strings.reach[s]):
                    continue
                x = 0 if natural else round(x)
                bow = self.usual[s] * min(1.0, 1.8 / partial) * self.place + 0.01
                if self.strings.can_touch(s, x, partial, bow):
                    found.append((not natural, partial, x, s))
        if not found:
            return None, None
        _, partial, x, s = min(found)
        self.harmonics[s] = partial
        self.hand.take(s, self.player.open[s] + x)
        return s, x

    def _drop(self, note):
        self.held = [h for h in self.held if h[0] != note]
        self.kept.discard(note)

    def note_off(self, note):
        self.pizz.note_off(note)
        mine = next((h for h in self.held if h[0] == note), None)
        if mine is None:
            return
        if self.pedal:                               # the bow goes on until the next note
            self.kept.add(note)
            return
        s = mine[2]
        waits = self.under.get(s) == "arco legato" and s in self.hand.held and self.hand.held[s].pitch == note and len(self.held) == 1
        if waits and self.now() - self.returned > self.BRIDGE:
            # The end of a phrase, or only of a key: the bow waits a little for the next one.
            self.lifted, self.lifts = note, self.lifts + 1
            mark = self.lifts
            self.later(self.BRIDGE, lambda: self.lifts == mark and self._lift(mine))
            return
        self._release(mine)

    def _lift(self, mine):
        self.lifted = None
        self._release(mine)

    def _release(self, mine):
        self.held.remove(mine)
        s = mine[2]
        if self.under.get(s) in (None, "spiccato"):
            return
        playing = self.hand.held.get(s)
        if playing is None or self.harmonics[s] == 0 and playing.pitch != mine[0]:
            return                                   # another key already moved this finger
        left = [h for h in self.held if h[2] not in self.under or h[2] == s]
        if left and self.under[s] not in ("harmonic", "arco sustain"):       # back to a key that is still down, in the same bow
            self.returned = self.now()
            note, velocity, _ = left[-1]
            kind = self.under[s]
            self.hand.leave(s)
            near = next((x for x in self.under if x != s), None)
            t = self.hand.place(note, near=near, wanted=s)
            if t is not None:
                left[-1][2] = t
                stop = note - self.player.open[t]
                self.harmonics[t] = 0
                if t != s:
                    self._leave(s, True)
                    self._finger(t, stop, s)
                    self._attack(t, stop, velocity, kind, True)
                else:
                    self._slur(s, stop, kind, self._finger(s, stop, s))
                return
        self.hand.leave(s)
        self._leave(s)

    def control(self, name, value):
        if name == "dynamics":
            self.moved, self.goal = True, 0.25 + 1.15 * value
        elif name == "vibrato":
            self.depth = 2 * value
            for s in sorted(self.under):
                self._beside(s)
        elif name == "vibrato rate":
            self.faster = 0.5 + value
        elif name == "bow place":                    # half way: the usual place
            self.place = self.NEAREST ** (1 - 2 * value) if value < 0.5 else self.FARTHEST ** (2 * value - 1)
        elif name == "sustain":
            self.pedal = value >= 0.5
            if not self.pedal:
                for note in list(self.kept):
                    mine = next((h for h in self.held if h[0] == note), None)
                    if mine:
                        self._release(mine)
                self.kept.clear()
            self.pizz.control(name, value)

    def bend(self, semitones):
        self.wheel = 100.0 * semitones
        self.pizz.bend(semitones)

    def panic(self):
        self.held.clear()
        self.kept.clear()
        self.hand.clear()
        self.lifted, self.lifts = None, self.lifts + 1
        self.pedal = False
        for s in list(self.under):
            self._leave(s)
        for s in range(4):
            self.strings.damp(s, 5.0)
            self.fingered[s] += 1                    # no slur ends any more
        self.pizz.panic()

    @property
    def sounding(self):
        return self.strings.sounding + self.pizz.sounding

    # --- sound
    def run(self, n):
        strings, fs = self.strings, self.strings.fs
        t0, seconds = self.now(), n / fs
        out = np.zeros(n)
        if self.under and self.now() - self.since > self.style.stroke:
            self._turn()
        before = self.level
        self.level += (self.goal - before) * (1 - np.exp(-seconds / self.SETTLE))
        if self.under or not strings.silent:
            level = np.linspace(before, self.level, n)
            speed, force, times = np.zeros((4, n)), np.zeros((4, n)), t0 + np.arange(n) / fs
            place, moves = np.full((4, n), np.nan), False
            for s in range(4):
                track = self.tracks.get(s)
                if not track:
                    continue
                x, v, f = np.array(track).T
                speed[s] = np.interp(times, x, v) * self.player.speed * level**0.7
                force[s] = np.interp(times, x, f) * level**0.8
                while len(track) > 2 and track[1][0] < t0:
                    track.pop(0)
                if s not in self.under and track[-1][0] < t0:
                    del self.tracks[s]
                kind = self.under.get(s)
                if kind is not None:
                    goal = self.usual[s] * self._spot(s, kind) * self.player.closer(strings.stop_at[s])
                    old, self.at_place[s] = self.at_place[s], self.at_place[s] + (goal - self.at_place[s]) * (1 - np.exp(-seconds / 0.03))
                    if abs(self.at_place[s] / self.usual[s] - 1) > 0.02 or abs(old / self.usual[s] - 1) > 0.02:
                        place[s], moves = strings.p.offset(s, np.linspace(old, self.at_place[s], n)), True
            strings.speed, strings.force, strings.place = speed, force, place if moves else None
            if not moves:
                strings.sim.share[:] = strings.p.share
            for s, sway in enumerate(self.sways):
                moving = strings.stop_at[s] > 0 and self.depth > 0 and (self.beside[s] is not None or self.under.get(s, "harmonic") != "harmonic")
                strings.sway[s] = self.wheel + (sway.step(seconds, self.depth, self.faster) if moving else 0.0)
            out += strings.run(n)[0]
        if not self.pizz.strings.silent:
            out += self.pizz.run(n)[0]
        return out, None


__all__ = ["BOWED", "PLUCKED", "LiveBowed", "LivePlucked"]
