"""Ensemble presets: `.ensemble.json`. Sections, seats, room, microphones, and how much the musicians differ."""
from __future__ import annotations

from dataclasses import replace

from ..acoustics.microphone import ARRAYS, SIDE_BY_SIDE, Setup
from ..acoustics.scene import MATERIALS, ROOMS
from ..ensemble.definition import PROFILES, Block, Ensemble, Musician, Section
from ..ensemble.layout import seats
from .fields import Field, PresetError, check_fields, get

PLAYERS_MAX = 100                # in the whole ensemble

SPACES = {"small_room": "Small room", "chamber_hall": "Chamber hall", "concert_hall": "Concert hall", "church": "Church"}
_MATERIAL = dict(kind="choice", choices=(None, *MATERIALS), names=("Usual one", *(m.replace("_", " ").capitalize() for m in MATERIALS)), optional=True)
SPACE = Field(("room", "space"), "Start from", kind="choice", choices=tuple(ROOMS), names=tuple(SPACES[r] for r in ROOMS),
              help="Gives its size and its materials, which can then be changed.")
ROOM = (                         # what is missing is that of the space
    *(Field(("room", "size_m", i), text, "m", 1.0, 150.0, optional=True) for i, text in enumerate(("Width", "Length", "Height"))),
    Field(("room", "walls"), "Walls", **_MATERIAL), Field(("room", "ceiling"), "Ceiling", **_MATERIAL), Field(("room", "floor"), "Floor", **_MATERIAL),
    Field(("room", "scattering"), "Scattering", "%", 0.0, 1.0, 100.0, optional=True, help="Share of the sound that rough surfaces send everywhere."),
)
CONDUCTOR = (
    Field(("room", "conductor_m", 0), "Middle of the ensemble, from the left wall", "m", 0.3, 150.0),
    Field(("room", "conductor_m", 1), "Middle of the ensemble, from the stage wall", "m", 0.3, 150.0),
)
OLD_PAIR = (                     # files written before the microphones had their own presets
    Field(("microphones", "pair"), "Microphones", kind="choice", choices=SIDE_BY_SIDE),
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


def microphones_of(doc):
    """Id of the microphone preset of an ensemble; None in the old files, which describe a pair themselves."""
    id_ = get(doc, ("references", "microphones"))
    if id_ is None and get(doc, ("parameters", "microphones")) is None:
        raise PresetError("this ensemble has no microphones")
    return id_


def musician(row, rank):
    """What the file says of a player of a section, from 0. {} when they follow the section."""
    return next((m for m in row.get("musicians", []) if m["player"] == rank + 1), {})


def set_musician(row, rank, **values):
    """Change a player of a section; None goes back to what the section does."""
    rows = {m["player"]: m for m in row.get("musicians", [])}
    one = rows.setdefault(rank + 1, {"player": rank + 1})
    for key, value in values.items():
        if value is None:
            one.pop(key, None)
        else:
            one[key] = value
    row["musicians"] = [rows[k] for k in sorted(rows) if len(rows[k]) > 1]


def room_values(space):
    """The `room` block of a space, without the conductor."""
    r = ROOMS[space]
    return dict(space=space, size_m=list(r.size), walls=r.walls, ceiling=r.ceiling, floor=r.floor, scattering=r.scattering)


def _room(p):
    base, changed = ROOMS[p["space"]], {k: p[k] for k in ("walls", "ceiling", "floor", "scattering") if p.get(k) is not None}
    if p.get("size_m") is not None:
        changed.update(zip(("width", "length", "height"), p["size_m"], strict=True))
    return replace(base, **changed)


def build(doc, instruments, microphones=None):
    """`Ensemble`. instruments: what `instruments.build` gives, by id; None: only the scene is wanted, without its sound.
    microphones: `Setup`; None for an old file, which describes its pair."""
    try:
        return _build(doc, instruments, microphones)
    except PresetError:
        raise
    except (KeyError, TypeError, AttributeError, IndexError) as error:
        raise PresetError(f"this ensemble is not complete: {error}") from error
    except ValueError as error:
        raise PresetError(str(error)) from error


def _build(doc, instruments, setup):
    p = doc["parameters"]
    check_fields((SPACE, *ROOM, *CONDUCTOR, *HUMAN, *(() if setup else OLD_PAIR)), p)
    if setup is None:
        mic = p["microphones"]
        setup = Setup(mic["pair"], (0.0, mic["distance_m"], mic["height_m"]), shape=ARRAYS[mic["pair"]])
    rows, sections = p["sections"], []
    if not rows:
        raise PresetError("an ensemble has at least one section")
    for row in rows:
        check_fields(SECTION, row)
        style = instruments[row["instrument"]].bowed if instruments is not None else None
        if style is None and instruments is not None:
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
    human = p["humanization"]
    out = Ensemble(doc["id"], doc["name"], tuple(sections), _room(p["room"]), tuple(p["room"]["conductor_m"]), setup, human["amount"], human["synchronization"], human.get("seed"))
    if out.players > PLAYERS_MAX:
        raise PresetError(f"an ensemble has at most {PLAYERS_MAX} musicians")
    for mic in setup.microphones(out.conductor):
        if not all(0.1 < u < d - 0.1 for u, d in zip(mic.position, out.room.size)):
            raise PresetError(f"the microphones do not fit in the room: {mic.name} is at ({', '.join(f'{u:.1f}' for u in mic.position)}) m")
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
