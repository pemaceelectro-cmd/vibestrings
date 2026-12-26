"""Chooses the string, finger and hand position of each note.

A hand stands at a position, the stop (semitones above the open string) of its first finger.
Each finger then reaches a few stops, and holds one note at a time, or neighbouring strings
at the same stop. The cheapest path through the piece is found by beam search; the costs
are plain preferences, not a model of a musician. A note that no finger can take is refused,
never moved to another pitch and never given a string of its own.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field

THUMB = 5                 # number given to the thumb on the string; 0 is the open string
BEAM = 60                 # fingerings kept at each step of the search


@dataclass(frozen=True)
class Hand:
    """fingers: per finger, the stops it reaches above the hand position, the easiest first."""
    fingers: tuple
    barre: bool = False      # the first finger can lie across all the strings
    share: float = 0.5       # cost of one of the others on two neighbouring strings
    thumb: tuple = ()        # thumb position: stops of the thumb, then of fingers 1, 2 and 3
    thumb_from: int = 9      # hand position where it starts; the usual hand goes up to there

    def ways(self, stop, position):
        """(cost, finger) for a stop, with the hand at a position."""
        sets = []
        if not self.thumb or position <= self.thumb_from:
            sets.append([(f + 1, 0.2 * (f == 3), reached) for f, reached in enumerate(self.fingers)])
        if self.thumb and position >= self.thumb_from:
            sets.append([(f or THUMB, 0.3 * (f == 0), reached) for f, reached in enumerate(self.thumb)])
        return tuple((0.5 * k + extra, f) for fingers in sets for f, extra, reached in fingers
                     for k, d in enumerate(reached) if position + d == stop)

    def offsets(self):
        return sorted({d for f in (*self.fingers, *self.thumb) for d in f})


VIOLIN = Hand(((0, -1), (2, 1), (4, 3, 2), (5, 6, 4, 7)))
HIGH = ((0,), (2, 1), (4, 3), (5, 6))           # an octave from the thumb to the third finger on the next string
CELLO = Hand(((0, -1), (1,), (2,), (3,)), thumb=HIGH)
BASS = Hand(((0,), (1,), (), (2,)), thumb=HIGH, thumb_from=10)    # the third finger helps the fourth
GUITAR = Hand(((0,), (1, 2), (2, 1, 3), (3, 2, 4)), barre=True, share=1.5)


@dataclass
class Request:
    """A note to play. Times in any unit; `string`, `finger` and `position` impose a choice."""
    on: float
    off: float
    pitch: float             # MIDI note
    voice: int = 0
    string: int | None = None
    finger: int | None = None        # 0 is the open string, 5 the thumb
    position: int | None = None
    # Result:
    refused: bool = field(default=False, compare=False)
    cut: float | None = field(default=None, compare=False)   # when its string or finger was needed elsewhere


@dataclass(frozen=True)
class Neck:
    """What the hand plays on: open strings (MIDI notes, low to high) and how far it goes."""
    tuning: tuple
    hand: Hand
    reach: int = 9           # semitones above the open string
    top_reach: int = 12      # the same on the highest string
    skip: float = 4.0        # cost of a string left out inside a chord, high for a bow

    def grips(self, stops, strings, hand):
        """Ways to hold `stops` with the hand at a position: (cost, fingers)."""
        return _grips(self.hand, tuple(stops), tuple(strings), hand)


def _grips(hand, stops, strings, position):
    options = []
    for x in stops:
        if x == 0:
            options.append(((0.0, 0),))
            continue
        ways = hand.ways(x, position)
        if not ways:
            return []
        options.append(ways)
    out = []
    for way in itertools.product(*options):
        cost, held, bars = sum(c for c, _ in way), {}, set()
        for (_, f), x, s in zip(way, stops, strings):
            if f and f in held:
                before = held[f]
                across = hand.barre and f == 1
                if before[0] != x or not (across or abs(s - before[1]) == 1):
                    break
                bars.add(f)
            held[f] = x, s
        else:
            # Fingers are in the order of the stops: the hand does not cross itself.
            used = sorted((x, f % THUMB) for (_, f), x in zip(way, stops) if f)      # the thumb is the lowest
            if all(a[1] <= b[1] for a, b in zip(used, used[1:])):
                out.append((cost + sum(0.5 if hand.barre and f == 1 else hand.share for f in bars), tuple(f for _, f in way)))
    return sorted(out)[:3]


def _ways(chord, neck):
    """(cost, strings, stops, position, fingers) for notes sorted by pitch, all on different strings."""
    out, top = [], len(neck.tuning) - 1
    reached = neck.hand.offsets()
    for strings in itertools.combinations(range(top + 1), len(chord)):
        stops = [n.pitch - neck.tuning[s] for n, s in zip(chord, strings)]
        if min(stops) < 0 or any(x > (neck.top_reach if s == top else neck.reach) for x, s in zip(stops, strings)):
            continue
        if any(n.string not in (None, s) for n, s in zip(chord, strings)):
            continue
        cost = sum(0.15 * x + 3.0 * (x > 7 and s < top) + 0.8 * (x == 0 and len(chord) == 1)
                   for x, s in zip(stops, strings))
        cost += neck.skip * (strings[-1] - strings[0] - len(strings) + 1)
        first = next((x for x in stops if x), None)
        asked = {n.position for n in chord if n.position is not None}
        places = asked or ([None] if first is None else sorted({first - d for d in reached if first - d >= 1}))
        for place in places:
            for extra, fingers in neck.grips(stops, strings, 1 if place is None else place):
                if all(n.finger in (None, f) for n, f in zip(chord, fingers)):
                    out.append((cost + extra, strings, tuple(stops), place, fingers))
    return sorted(out, key=lambda w: w[0])


def possible(chord, neck):
    """The notes of a chord that can be played together, and those that are refused.

    As few as possible are refused: inner voices first, then low ones.
    """
    chord = sorted(chord, key=lambda n: n.pitch)
    for lost in range(len(chord) + 1):
        order = sorted(itertools.combinations(range(len(chord)), lost),
                       key=lambda out: (sum(i == len(chord) - 1 for i in out), sum(i == 0 for i in out), out))
        for out in order:
            kept = [n for i, n in enumerate(chord) if i not in out]
            ways = _ways(kept, neck) if kept else [(0.0, (), (), None, ())]
            if ways:
                return kept, [chord[i] for i in out], ways
    raise AssertionError("an empty chord can always be played")


def choose(notes, neck, refuse=True, second=1.0, bar=None):
    """Sets string, finger and position of each `Request` (or object with its fields).

    refuse: mark the notes that cannot be played (`refused`); if False, raise ValueError.
    A held note stays under its finger as long as a cheap path allows it; if its string or
    finger is needed elsewhere, `cut` tells when. second: length of a second in the unit of the times. bar:
    ticks per bar, for the error message. Returns the refused notes.
    """
    notes = sorted(notes, key=lambda n: (n.on, n.pitch))
    refused, steps = [], []
    # State: cost, per string (end, stop, finger, voice, note), hand, time, last string, link.
    empty = ((0.0, 0, 0, -1, -1),) * len(neck.tuning)
    beam = [(0.0, empty, None, None, None, None)]
    index = {id(n): i for i, n in enumerate(notes)}
    for now, chord in itertools.groupby(notes, key=lambda n: n.on):
        chord, lost, ways = possible(list(chord), neck)
        if lost and not refuse:
            where = f" in bar {int(now // bar) + 1}" if bar else ""
            raise ValueError(f"{describe(chord + lost)}{where} cannot be played on this instrument")
        for n in lost:
            n.refused = True
        refused += lost
        if not chord:
            continue
        steps.append(chord)
        found = {}
        for cost, held, hand, since, last, link in beam:
            for own, strings, stops, place, fingers in ways:
                total, state, cuts = cost + own, list(held), []
                moved = hand is not None and place is not None and place != hand
                if moved:
                    hurry = 0.12 * second / max(now - since, 0.02 * second)
                    total += (0.8 + 0.25 * abs(place - hand)) * (1.0 + hurry)
                mine = set(strings)
                for s, (end, x, f, voice, who) in enumerate(held):
                    if end <= now:
                        continue
                    if s in mine:                       # its string is needed
                        cuts.append(who)
                        total += 3.0 * (voice != chord[strings.index(s)].voice)
                    elif x > 0 and (moved or any(f == g and y != x for g, y in zip(fingers, stops))):
                        same = any(n.voice == voice for n in chord)
                        total += 1.0 if same else 5.0   # let go before its end
                        cuts.append(who)
                        state[s] = now, x, f, voice, who
                for n, s, x, f in zip(chord, strings, stops, fingers):
                    if held[s][2] == f and f and held[s][1] != x and not moved and now - held[s][0] < 0.1 * second:
                        total += 0.6                    # the finger slides
                    state[s] = n.off, x, f, n.voice, index[id(n)]
                lead = strings[min(range(len(chord)), key=lambda i: (chord[i].voice, -i))]
                if last is not None:
                    total += 0.8 * abs(lead - last)
                at = hand if place is None else place
                key = tuple(state), at, lead
                if key not in found or total < found[key][0]:
                    found[key] = (total, tuple(state), at, now, lead,
                                  (strings, fingers, at, cuts, now, link))
        beam = sorted(found.values(), key=lambda b: b[0])[:BEAM]
    link = beam[0][5]
    for chord in reversed(steps):
        strings, fingers, at, cuts, now, link = link
        for n, s, f in zip(chord, strings, fingers):
            n.string, n.finger, n.position = s, f, at
        for who in cuts:
            notes[who].cut = now
    return refused


def describe(chord):
    names = "C C# D D# E F F# G G# A A# B".split()
    return " ".join(f"{names[n.pitch % 12]}{n.pitch // 12 - 1}" for n in sorted(chord, key=lambda n: n.pitch))
