"""What an ensemble is made of. The objects are read only; the musicians get their state in `render`."""
from __future__ import annotations

from dataclasses import dataclass

from ..acoustics.scene import Room
from ..performance.bowed import Style


@dataclass(frozen=True)
class Profile:
    """A way of playing: factors on what differs from one musician to the next, and on the usual gestures."""
    timing: float = 1.0          # on the spread of the attacks
    tuning: float = 1.0          # on the spread of the pitch
    level: float = 1.0           # on the level of each note
    vibrato: float = 1.0         # on the depth of the vibrato
    vibrato_rate: float = 1.0
    place: float = 1.0           # on the distance from the bow to the bridge


# Assumed, set by hand: no measurement stands behind these factors.
PROFILES = {
    "usual": Profile(),
    "leader": Profile(timing=0.5, tuning=0.7, level=1.1, vibrato=1.1),
    "discreet": Profile(level=0.85, vibrato=0.7, place=1.05),
    "expressive": Profile(timing=1.2, vibrato=1.4, vibrato_rate=1.05),
}


@dataclass(frozen=True)
class Musician:
    """What is set for one player of a section; the others follow the section."""
    profile: str = "usual"
    level_db: float = 0.0
    seat: tuple | None = None    # (x, y, z) in metres in the room; None: chosen by `layout`


@dataclass(frozen=True)
class Block:
    """Where a section sits: a sector of rings around the conductor. Angles in degrees: 0 is straight in front of the
    conductor, towards the back of the stage, positive to the right as heard from the hall."""
    start: float
    stop: float
    first: float = 2.4           # m, from the conductor to the first row
    row: float = 1.3             # m, between two rows
    desk: float = 1.5            # m, between the middles of two desks, along a row
    chair: float = 0.7           # m, between the two players of a desk
    height: float = 1.0          # m, of the instruments above the floor


@dataclass(frozen=True)
class Section:
    id: str
    name: str
    style: Style                 # the instrument, and how it is bowed
    players: int
    block: Block
    level_db: float = 0.0        # the radiation is set inside each instrument, not between them: docs/ALGORITHMS.md
    double: tuple | None = None  # (id of a section, semitones): what it plays when the score has no part for it
    musicians: tuple = ()        # ((rank, Musician), ...): the players that differ, from 0

    def musician(self, rank):
        return dict(self.musicians).get(rank, Musician())


@dataclass(frozen=True)
class Ensemble:
    id: str
    name: str
    sections: tuple
    room: Room
    conductor: tuple             # (x, y) in metres
    pair: str = "ORTF"           # microphones, see `acoustics.microphone.PAIRS`
    pair_distance: float = 3.0   # m, behind the conductor
    pair_height: float = 3.0     # m
    amount: float = 1.0          # of all that differs between musicians: 0, they play alike
    synchronization: float = 0.4 # 0: attacks as spread as in quartets that were measured; 1: together
    seed: int | None = 1         # None: drawn at each render

    @property
    def players(self):
        return sum(s.players for s in self.sections)
