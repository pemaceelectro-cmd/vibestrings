"""Left hand of a live player: a string and a stop for each key, without knowing the next ones."""
from __future__ import annotations

from ..performance.fingering import Neck, Request, _ways

FRESH = 0.035            # s: keys pressed closer than this are one chord
RINGS = 2.0              # cost of taking a string that the pedal lets ring


class LiveHand:
    """What each finger holds. A note that no free string can play is refused, never one that sounds already.

    The hand prefers what it can really hold, with the costs of `performance.fingering`. Keys of a chord come one by one, so
    an earlier choice can leave no fingering for the last of them: it then takes any free string that has the note.
    """

    def __init__(self, neck: Neck):
        self.neck = neck
        self.held = {}                   # string: Request
        self.position, self.last = None, None

    def place(self, pitch, ringing=(), near=None, wanted=None):
        """String for a note, or None. ringing: strings to leave alone if possible. near: only a neighbour
        of this string will do, as under a bow. wanted: string that is preferred, as in a slur."""
        neck, top = self.neck, len(self.neck.tuning) - 1
        free = [s for s, p in enumerate(neck.tuning) if s not in self.held and (near is None or abs(s - near) == 1)
                and 0 <= pitch - p <= (neck.top_reach if s == top else neck.reach)]
        if not free:
            return None
        best = None
        for s in free:
            new = Request(0, 1, pitch, string=s)
            chord = sorted([*self.held.values(), new], key=lambda n: n.pitch)
            extra = RINGS * (s in ringing) + (0.8 * abs(s - self.last) if self.last is not None else 0.0) - 3.0 * (s == wanted)
            for own, strings, _, place, fingers in _ways(chord, neck)[:4]:
                cost = own + extra
                if place is not None and self.position is not None and place != self.position:
                    cost += 0.8 + 0.25 * abs(place - self.position)
                if best is None or cost < best[0]:
                    best = cost, s, place, dict(zip(strings, fingers))
        if best is None:                 # a stretch that no hand holds: the lowest stop among the free strings
            s = min(free, key=lambda s: (s in ringing, pitch - neck.tuning[s]))
            best = 0.0, s, self.position, {}
        _, s, place, _ = best
        self.position = self.position if place is None else place
        self.last = s
        self.take(s, pitch)
        return s

    def take(self, string, pitch):
        """The finger is there, chosen elsewhere: a slur or a harmonic."""
        self.held[string] = Request(0, 1, pitch, string=string)

    def exchange(self, pitch, fresh, near=False):
        """No free string has this note, but one just played could make room: (its string, the one it goes to), or None.

        fresh: strings of the notes of the same chord. near: the two strings must be neighbours, under a bow.
        """
        fits = lambda p, s: 0 <= p - self.neck.tuning[s] <= (self.neck.top_reach if s == len(self.neck.tuning) - 1 else self.neck.reach)
        ways = [(abs(s - t), s, t) for s in fresh if s in self.held and fits(pitch, s) for t in range(len(self.neck.tuning))
                if t not in self.held and fits(self.held[s].pitch, t) and (not near or abs(s - t) == 1)]
        return min(ways)[1:] if ways else None

    def leave(self, string):
        self.held.pop(string, None)

    def clear(self):
        self.held.clear()
