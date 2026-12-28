"""Ensemble presets: `.ensemble.json`. Sections, seats, room, microphones, and how much the musicians differ."""
from __future__ import annotations

from ..acoustics.microphone import PAIRS
from ..acoustics.scene import ROOMS
from ..ensemble.definition import PROFILES, Block, Ensemble, Musician, Section
from ..ensemble.layout import seats
from .fields import Field, PresetError, check_fields, get

PLAYERS_MAX = 100                # in the whole ensemble

SCENE = (
    Field(("room", "space"), "Room", kind="choice", choices=tuple(ROOMS)),
    Field(("room", "conductor_m", 0), "Middle of the ensemble, from the left wall", "m", 0.3, 150.0),
    Field(("room", "conductor_m", 1), "Middle of the ensemble, from the stage wall", "m", 0.3, 150.0),
    Field(("microphones", "pair"), "Microphones", kind="choice", choices=tuple(PAIRS)),
    Field(("microphones", "distance_m"), "Microphones, behind the conductor", "m", -20.0, 100.0),
    Field(("microphones", "height_m"), "Microphones, height", "m", 0.1, 50.0),
)
HUMAN = (
    Field(("humanization", "amount"), "Differences between musicians", "%", 0.0, 2.0, 100.0),
    Field(("humanization", "synchronization"), "Synchronization", "%", 0.0, 1.0, 100.0,
          help="0 %: attacks as spread as in string quartets that were measured. 100 %: all together."),
    Field(("humanization", "seed"), "Seed", kind="whole", low=0, high=2**31 - 1, optional=True,
          help="The same number gives the same sound. Empty: another performance each time."),
)
SECTION = (
    Field(("id",), "Id", kind="text"),
    Field(("name",), "Section", kind="text"),
    Field(("instrument",), "Instrument", kind="text"),
    Field(("players",), "Players", low=1, high=PLAYERS_MAX, kind="whole"),
    Field(("level_db",), "Level", "dB", -60.0, 24.0),
    Field(("seats", "from_deg"), "Sector, from", "°", -180.0, 180.0),
    Field(("seats", "to_deg"), "Sector, to", "°", -180.0, 180.0),
    Field(("seats", "first_row_m"), "First row, from the conductor", "m", 0.5, 30.0),
    Field(("seats", "row_m"), "Between two rows", "m", 0.5, 5.0),
    Field(("seats", "desk_m"), "Between two desks", "m", 0.5, 5.0),
    Field(("seats", "chair_m"), "Between two players of a desk", "m", 0.3, 3.0),
    Field(("seats", "height_m"), "Height of the instruments", "m", 0.1, 20.0),
    Field(("doubles", "section"), "Doubles", kind="text", optional=True, help="The section whose part it plays when the score has none for it."),
    Field(("doubles", "semitones"), "Doubles, at", "semitones", -36, 36, kind="whole", optional=True),
)
MUSICIAN = (
    Field(("player",), "Player", low=1, high=PLAYERS_MAX, kind="whole"),
    Field(("profile",), "Profile", kind="choice", choices=tuple(PROFILES), optional=True),
    Field(("level_db",), "Level", "dB", -60.0, 24.0, optional=True),
    *(Field(("seat_m", i), f"Seat, {axis}", "m", 0.0, 150.0, optional=True) for i, axis in enumerate("xyz")),
)


def instruments_of(doc):
    """Ids of the instrument presets that an ensemble needs."""
    rows = get(doc, ("parameters", "sections"), [])
    return sorted({str(row.get("instrument")) for row in rows if isinstance(row, dict)}) if isinstance(rows, list) else []


def build(doc, instruments):
    """`Ensemble`. instruments: what `instruments.build` gives, by id."""
    try:
        return _build(doc, instruments)
    except PresetError:
        raise
    except (KeyError, TypeError, AttributeError, IndexError) as error:
        raise PresetError(f"this ensemble is not complete: {error}") from error
    except ValueError as error:
        raise PresetError(str(error)) from error


def _build(doc, instruments):
    p = doc["parameters"]
    check_fields(SCENE + HUMAN, p)
    rows, sections = p["sections"], []
    if not rows:
        raise PresetError("an ensemble has at least one section")
    for row in rows:
        check_fields(SECTION, row)
        style = instruments[row["instrument"]].bowed
        if style is None:
            raise PresetError(f"{row['name']}: only bowed instruments play in an ensemble in this version")
        s, double = row["seats"], row.get("doubles")
        block = Block(s["from_deg"], s["to_deg"], s["first_row_m"], s["row_m"], s["desk_m"], s["chair_m"], s["height_m"])
        sections.append(Section(
            row["id"], row["name"], style, int(row["players"]), block, row["level_db"],
            (double["section"], int(double["semitones"])) if double else None, _musicians(row)))
    names = [s.id for s in sections]
    if len(set(names)) != len(names):
        raise PresetError("two sections have the same id")
    for s in sections:
        if s.double and (s.double[0] not in names or s.double[0] == s.id):
            raise PresetError(f"{s.name}: there is no other section {s.double[0]} to double")
    human, mic = p["humanization"], p["microphones"]
    out = Ensemble(doc["id"], doc["name"], tuple(sections), ROOMS[p["room"]["space"]], tuple(p["room"]["conductor_m"]), mic["pair"],
                   mic["distance_m"], mic["height_m"], human["amount"], human["synchronization"], human.get("seed"))
    if out.players > PLAYERS_MAX:
        raise PresetError(f"an ensemble has at most {PLAYERS_MAX} musicians")
    at = out.conductor[1] + out.pair_distance, out.pair_height
    if not all(0.5 < u < d - 0.5 for u, d in zip((out.conductor[0], *at), out.room.size)):
        raise PresetError("the microphones do not fit in the room")
    seats(out)
    return out


def _musicians(row):
    out = {}
    for one in row.get("musicians", []):
        check_fields(MUSICIAN, one)
        rank, seat = int(one["player"]) - 1, one.get("seat_m")
        if rank >= row["players"] or rank in out:
            raise PresetError(f"{row['name']}: player {rank + 1} is described twice, or is not in the section")
        if seat is not None and len(seat) != 3:
            raise PresetError(f"{row['name']}: a seat has three coordinates")
        out[rank] = Musician(one.get("profile", "usual"), one.get("level_db", 0.0), tuple(seat) if seat else None)
    return tuple(sorted(out.items()))
