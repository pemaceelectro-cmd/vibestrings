"""Instrument presets: `.instrument.json`. Strings, body, hands, and what sets the strings in motion."""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

from ..electric.circuit import Circuit
from ..electric.instruments import ElectricInstrument
from ..electric.pickups import Field as Flux
from ..electric.pickups import MagneticPickup
from ..exciters.bow import Bow
from ..exciters.pluck import BASS_FINGER, FINGER, HARD_PICK, NAIL, PICK, PIZZICATO
from ..instruments.grand_piano import PianoSettings
from ..instruments.harpsichord import REGISTRATIONS, HarpsichordSettings
from ..model.fingerboard import Fingerboard
from ..model.harpsichord import TEMPERAMENTS
from ..performance import fingering, vibrato
from ..performance.bowed import Player, Style
from ..performance.one_note import TECHNIQUES, Plucked
from ..resonators.harpsichord_board import HarpsichordBoard
from ..resonators.modal_body import Soundboard
from . import bodies, strings
from .fields import Field, PresetError, check_fields, get

KINDS = ("acoustic", "electric", "piano", "harpsichord")
PROFILES = {"finger": FINGER, "nail": NAIL, "pick": PICK, "hard pick": HARD_PICK, "bass finger": BASS_FINGER, "pizzicato": PIZZICATO}
HANDS = {"violin": fingering.VIOLIN, "cello": fingering.CELLO, "bass": fingering.BASS, "guitar": fingering.GUITAR}
HABITS = {"violin": vibrato.VIOLIN, "viola": vibrato.VIOLA, "cello": vibrato.CELLO, "bass": vibrato.BASS}
STRINGS_MAX = 12
BOWED_STRINGS = 4            # `performance.bowed` is written for four strings

STRING = (
    Field(("string",), "String", kind="text"),
    Field(("open_note",), "Open note", "", 12, 108, kind="note", help="A name such as F#3 or Bb2, or a MIDI number."),
    Field(("detune_cents",), "Detuning", "cents", -100.0, 100.0),
    Field(("pluck_force_n",), "Pluck force", "N", 0.05, 30.0, log=True, help="At velocity 100."),
    Field(("pluck_with",), "Plucked with", kind="choice", choices=tuple(PROFILES)),
)
BOWED_STRING = (
    Field(("bow_force_n",), "Bow force", "N", 0.02, 20.0, log=True),
    Field(("bow_to_bridge_m",), "Bow to bridge", "mm", 5e-3, 0.5, 1e3, log=True),
    Field(("least_attack_s",), "Shortest attack", "ms", 0.0, 0.5, 1e3, optional=True,
          help="However loud the note, the bow takes this time to reach its speed. A thick string that is started faster scratches."),
    Field(("grip",), "Grip of a loud attack", "%", 0.0, 6.0, 1e2, optional=True,
          help="Extra bow force at the start of the notes of velocity 127. It fades down to velocity 96: under it, no grip."),
)
LEFT = ("Left hand", (
    Field(("left_hand", "stop"), "Notes stopped by", kind="choice", choices=("finger", "fret")),
    Field(("left_hand", "hand"), "Fingering of a", kind="choice", choices=tuple(HANDS)),
))
PLUCK = ("Plucking", (
    Field(("pluck", "from_bridge_m"), "Place, from the bridge", "mm", 3e-3, 0.8, 1e3, log=True),
    Field(("pluck", "angle_rad"), "Angle", "°", 0.0, math.pi / 2, 180 / math.pi, help="0° across the plate, 90° along it."),
    Field(("pluck", "damping_n_s_per_m"), "Hand that stops a string", "N s/m", 0.1, 50.0, log=True),
    Field(("pluck", "chord_spread_s"), "Spread of a chord", "ms", 0.0, 0.2, 1e3),
    Field(("pluck", "ring_s"), "Longest note", "s", 0.5, 30.0),
    Field(("pluck", "reach_semitones"), "Highest stop", "semitones", 1, 36, kind="whole", help="Above the open string."),
    Field(("pluck", "top_reach_semitones"), "Highest stop, top string", "semitones", 1, 36, kind="whole"),
))
TECHNIQUE = Field(("pluck", "technique"), "Technique", kind="choice", choices=TECHNIQUES, optional=True,
                  help="Slap: the thumb hits the lower strings, a finger pulls the higher ones away. The strings hit the frets. "
                       "Place, angle and what plucks are then those of slap; the pluck force sets the strength.")
BOW = ("Bowing", (
    Field(("bow", "speed_m_per_s"), "Bow speed", "m/s", 0.02, 2.0, log=True),
    Field(("bow", "attack_s"), "Attack", "ms", 2e-3, 0.5, 1e3, log=True),
    Field(("bow", "attack_growth"), "Slower attack on low strings", "", 0.0, 2.0, optional=True,
          help="0: the same attack on all strings. Above, it grows as the pitch of the highest string over that of the string, to this power."),
    Field(("bow", "bite"), "Force at the attack", "%", 0.1, 2.0, 100.0),
    Field(("bow", "lift"), "Speed when the bow leaves", "%", 0.0, 1.0, 100.0),
    Field(("bow", "force_relief"), "Force relief on short strings", "", 0.0, 2.0, help="The force falls as the length of the stopped string to this power."),
    Field(("bow", "high_force"), "Force kept on high notes", "%", 0.05, 1.0, 100.0),
    Field(("bow", "hair_roughness"), "Roughness of the hair", "%", 0.0, 0.3, 100.0, optional=True,
          help="Spread of the friction along the hair: the breath of the bow between the partials. 3 % when empty."),
    Field(("bow", "finger_loss"), "Damping by the finger", "× friction", 0.5, 20.0),
    Field(("bow", "damping_n_s_per_m"), "Hand on a left string", "N s/m", 0.0, 50.0),
    Field(("bow", "reach_semitones"), "Highest stop", "semitones", 1, 36, kind="whole"),
    Field(("bow", "top_reach_semitones"), "Highest stop, top string", "semitones", 1, 36, kind="whole"),
    Field(("bow", "longest_stroke_s"), "Longest stroke", "s", 0.2, 20.0),
    Field(("bow", "broken_chord_s"), "Broken chords, low strings first by", "ms", 0.0, 1.0, 1e3),
    Field(("bow", "rehearsals"), "Takes to tune the finger", "", 0, 10, kind="whole", help="Each one costs a whole computation."),
))
VIBRATO = ("Vibrato", (
    Field(("bow", "vibrato_cents"), "Depth", "cents", 0.0, 100.0),
    Field(("bow", "vibrato_rate_hz"), "Rate", "Hz", 1.0, 12.0),
    Field(("bow", "vibrato_habit"), "Irregular as on a", kind="choice", choices=tuple(HABITS)),
    Field(("bow", "vibrato_life"), "Irregularity", "%", 0.0, 2.0, 100.0, help="0 % is a perfect sine."),
))
CIRCUIT = ("Controls and electronics", (
    Field(("circuit", "volume"), "Volume", "%", 0.0, 1.0, 100.0),
    Field(("circuit", "tone"), "Tone", "%", 0.0, 1.0, 100.0),
    Field(("circuit", "volume_pot_ohm"), "Volume pot", "kΩ", 1e3, 1e7, 1e-3, log=True),
    Field(("circuit", "tone_pot_ohm"), "Tone pot", "kΩ", 1e3, 1e7, 1e-3, log=True),
    Field(("circuit", "tone_capacitor_f"), "Tone capacitor", "nF", 1e-11, 1e-6, 1e9, log=True),
    Field(("circuit", "blend_pot_ohm"), "Blend pots", "kΩ", 0.0, 1e7, 1e-3, help="One volume per pickup. 0: none, a switch instead."),
    Field(("circuit", "cable_f"), "Cable", "pF", 1e-12, 1e-8, 1e12, log=True),
    Field(("circuit", "amplifier_ohm"), "Amplifier input", "kΩ", 1e4, 1e8, 1e-3, log=True),
))
BOARD = ("Fingerboard", (
    Field(("fingerboard", "action_m"), "Strings at the 12th fret", "mm", 2e-4, 0.01, 1e3, log=True, help="Under the open strings, half way. Lower buzzes more."),
    Field(("fingerboard", "relief_m"), "Hollow of the board", "mm", 0.0, 3e-3, 1e3),
    Field(("fingerboard", "nut_m"), "Strings at the nut", "mm", 0.0, 3e-3, 1e3),
    Field(("fingerboard", "end_m"), "End, from the bridge", "mm", 0.05, 0.5, 1e3),
    Field(("fingerboard", "hardness_n_per_m2"), "Hardness", "N/mm²", 0.0, 3e9, 1e-6, help="0: the strings never touch the board."),
    Field(("fingerboard", "friction"), "Friction", "", 0.0, 1.0),
))
FRETS = (
    Field(("fingerboard", "fret_height_m"), "Height of the frets", "mm", 0.0, 3e-3, 1e3, optional=True),
    Field(("fingerboard", "fret_hardness_n_per_m"), "Hardness of the frets", "N/mm", 0.0, 1e8, 1e-3, optional=True, help="0: the strings never touch the frets."),
)
PIANO = (
    ("Tuning", (Field(("piano", "a4_hz"), "A4", "Hz", 380.0, 480.0),
                Field(("piano", "unison_cents"), "Spread of the unisons", "cents", 0.0, 10.0))),
    ("Hammers", (Field(("piano", "felt_stiffness"), "Hardness of the felt", "×", 0.05, 20.0, log=True, help="1 is the published piano. Higher is brighter."),
                 Field(("piano", "felt_damping_s_per_m"), "Damping of the felt", "s/m", 0.0, 1.0))),
    ("Metal and wood", (Field(("piano", "phantom_wound"), "Metallic sound, wound strings", "%", 0.0, 2.0, 100.0),
                        Field(("piano", "phantom_plain"), "Metallic sound, plain strings", "%", 0.0, 2.0, 100.0),
                        Field(("piano", "key_noise"), "Noise of the keys", "%", 0.0, 4.0, 100.0))),
)

HARPSICHORD = (
    ("Registration", (Field(("harpsichord", "registration"), "Choirs", kind="choice", choices=tuple(REGISTRATIONS),
                            help="Sets of strings that each key plucks. The upper 8' is plucked nearer the nut. Buff: leather against the strings."),)),
    ("Tuning", (Field(("harpsichord", "a4_hz"), "A4", "Hz", 380.0, 480.0, help="415 and 392 Hz are usual for baroque music."),
                Field(("harpsichord", "temperament"), "Temperament", kind="choice", choices=tuple(TEMPERAMENTS)),
                Field(("harpsichord", "unison_cents"), "Between the two 8'", "cents", 0.0, 10.0))),
    ("Jacks", (Field(("harpsichord", "voicing"), "Force of the plectra", "×", 0.2, 3.0, log=True, help="1 is about 1 N in the middle."),
               Field(("harpsichord", "action_noise"), "Noise of the jacks and keys", "%", 0.0, 4.0, 100.0))),
)


def pickup_fields(i, per_string=False):
    at = ("pickups", i)
    place = () if per_string else tuple(
        Field((*at, "coils_m", j), f"Coil {j + 1} from the bridge", "mm", 5e-3, 0.6, 1e3) for j in range(2))
    return (f"Pickup {i + 1}", (
        Field((*at, "name"), "Name", kind="text"), *place,
        Field((*at, "distance_m"), "String to pole", "mm", 1e-3, 0.02, 1e3, help="Nearer is louder and less linear."),
        Field((*at, "side_m"), "String beside the pole", "mm", 0.0, 0.02, 1e3),
        Field((*at, "aperture_m"), "Width along the string", "mm", 1e-3, 0.1, 1e3),
        Field((*at, "polarity"), "Polarity", kind="choice", choices=(1, -1)),
        Field((*at, "resistance_ohm"), "Resistance", "kΩ", 10.0, 1e5, 1e-3, log=True),
        Field((*at, "inductance_h"), "Inductance", "H", 1e-3, 50.0, log=True),
        Field((*at, "capacitance_f"), "Capacitance", "pF", 1e-12, 1e-8, 1e12, log=True),
        Field((*at, "eddy_ohm"), "Losses in the metal", "MΩ", 1e4, 1e9, 1e-6, log=True, help="Lower loses more treble."),
        Field((*at, "flux", "strength"), "Magnet strength", "×10⁻³", 1e-5, 1.0, 1e3, log=True),
        Field((*at, "flux", "length_m"), "Magnet length", "mm", 1e-4, 0.1, 1e3, log=True),
        Field((*at, "flux", "radius_m"), "Magnet radius", "mm", 1e-4, 0.05, 1e3, log=True)))


def kind_of(doc):
    kind = get(doc, ("parameters", "kind"))
    if kind not in KINDS:
        raise PresetError(f"unknown kind of instrument: {kind}")
    return kind


def is_bowed(doc):
    return isinstance(get(doc, ("parameters", "bow")), dict)


def has_board(doc):
    """A fingerboard is described: the strings can be slapped."""
    return kind_of(doc) == "electric" and isinstance(get(doc, ("parameters", "fingerboard")), dict)


def hits_board(doc):
    """The strings can hit the fingerboard: always without frets, only when slapped with frets."""
    p = doc["parameters"]
    return has_board(doc) and (get(p, ("left_hand", "stop")) == "finger" or get(p, TECHNIQUE.path) == "slap")


def string_fields(doc):
    return STRING + (BOWED_STRING if is_bowed(doc) else ())


def fields(doc):
    """[(title, fields)] of an instrument, without the table of its strings."""
    kind, p = kind_of(doc), doc["parameters"]
    if kind == "piano":
        return list(PIANO)
    if kind == "harpsichord":
        return list(HARPSICHORD)
    groups = [LEFT, (PLUCK[0], (TECHNIQUE, *PLUCK[1])) if has_board(doc) else PLUCK]
    if is_bowed(doc):
        groups += [BOW, VIBRATO]
    if hits_board(doc):
        fretted = get(p, ("left_hand", "stop")) == "fret"
        groups.append((BOARD[0], BOARD[1] + (FRETS if fretted else ())))
    if kind == "electric":
        pickups = get(p, ("pickups",), [])
        for i, one in enumerate(pickups):
            coils = get(one, ("coils_m",), [])
            title, group = pickup_fields(i, any(isinstance(c, list) for c in coils))
            groups.append((title, tuple(f for f in group if f.path[2] != "coils_m" or f.path[3] < len(coils))))
        title, group = CIRCUIT
        if get(p, ("circuit", "blend_pot_ohm")):
            group += tuple(Field(("circuit", "levels", i), f"Level of pickup {i + 1}", "%", 0.0, 1.0, 100.0) for i in range(len(pickups)))
        switch = Field(("circuit", "position"), "Switch", kind="choice", choices=tuple(get(p, ("circuit", "positions"), {})))
        groups.append((title, (switch, *group)))
    return groups


@dataclass(frozen=True)
class Instrument:
    """What the players of the engine need. Only what the instrument can do is given."""
    kind: str
    plucked: Plucked | None = None
    bowed: Style | None = None
    piano: PianoSettings | None = None
    harpsichord: HarpsichordSettings | None = None


def nominal(string):
    """MIDI note nearest to the pitch of a string preset."""
    return round(69 + 12 * math.log2(string.f0 / 440.0))


def tuned(string, note, cents):
    """The string under another tension, for this open note."""
    steps = note - nominal(string)
    if not steps and not cents:
        return string
    out = replace(string, f0=string.f0 * 2 ** (steps / 12 + cents / 1200))
    try:
        out.tension
    except ValueError as error:
        raise PresetError(str(error)) from error
    return out


def build(doc, string_docs, body_doc):
    """`Instrument`. string_docs: the string presets by id."""
    try:
        kind, p = kind_of(doc), doc["parameters"]
        for _, group in fields(doc):
            check_fields(group, p)
        if kind == "piano":
            return _piano(p, body_doc)
        if kind == "harpsichord":
            return _harpsichord(p, body_doc)
        return _with_strings(doc, kind, p, string_docs, body_doc)
    except PresetError:
        raise
    except (KeyError, TypeError, AttributeError, IndexError) as error:
        raise PresetError(f"this instrument is not complete: {error}") from error
    except ValueError as error:
        raise PresetError(str(error)) from error


def _piano(p, body_doc):
    board, q = bodies.spec_of(body_doc), p["piano"]
    if not isinstance(board, Soundboard) or isinstance(board, HarpsichordBoard):
        raise PresetError("a piano needs the soundboard of a piano as its body")
    return Instrument("piano", piano=PianoSettings(
        q["a4_hz"], q["unison_cents"], q["felt_stiffness"], q["felt_damping_s_per_m"],
        (q["phantom_wound"], q["phantom_plain"]), q["key_noise"], board))


def _harpsichord(p, body_doc):
    board, q = bodies.spec_of(body_doc), p["harpsichord"]
    if not isinstance(board, HarpsichordBoard):
        raise PresetError("a harpsichord needs the soundboard of a harpsichord as its body")
    return Instrument("harpsichord", harpsichord=HarpsichordSettings(
        q["registration"], q["a4_hz"], q["temperament"], q["unison_cents"], q["voicing"], q["action_noise"], board))


def _with_strings(doc, kind, p, string_docs, body_doc):
    rows, bow, left, pluck = p["strings"], p.get("bow"), p["left_hand"], p["pluck"]
    if not 1 <= len(rows) <= STRINGS_MAX:
        raise PresetError(f"an instrument has 1 to {STRINGS_MAX} strings")
    if bow and len(rows) != BOWED_STRINGS:
        raise PresetError(f"a bowed instrument has {BOWED_STRINGS} strings in this version")
    found = []
    for i, row in enumerate(rows):
        check_fields(STRING + (BOWED_STRING if bow else ()), row)
        if row["string"] not in string_docs:
            raise PresetError(f"string {i + 1}: the preset {row['string']} is missing")
        found.append(tuned(strings.build(string_docs[row["string"]]), row["open_note"], row["detune_cents"]))
    tuning = tuple(int(row["open_note"]) for row in rows)
    if any(a >= b for a, b in zip(tuning, tuning[1:])):
        raise PresetError("strings go from the lowest to the highest open note")
    count, body, electric = len(rows), bodies.kind_of(body_doc), None
    if kind == "electric":
        if body != "solid":
            raise PresetError("an electric instrument needs a solid body")
        electric = _electric(p, rows, tuning, bodies.spec_of(body_doc), left["stop"] == "finger", p["fingerboard"] if has_board(doc) else None)
    elif body not in ("bowed", "guitar"):
        raise PresetError("an acoustic instrument needs the body of a guitar or of the violin family")
    built = None if electric else bodies.build(body_doc, count)
    plucked = Plucked(
        tuple(found), tuning, built, tuple(row["pluck_force_n"] for row in rows), pluck["from_bridge_m"],
        tuple(PROFILES[row["pluck_with"]] for row in rows), pluck["angle_rad"], pluck["damping_n_s_per_m"],
        by=left["stop"], hand=HANDS[left["hand"]], reach=pluck["reach_semitones"], top_reach=pluck["top_reach_semitones"],
        spread=pluck["chord_spread_s"], ring=pluck["ring_s"], electric=electric,
        technique=pluck.get("technique", TECHNIQUES[0]))
    if not bow:
        return Instrument(kind, plucked)
    landing = bow.get("landing")
    player = Player(
        strings=tuple(replace(s, eta_friction=bow["finger_loss"] * s.eta_friction) for s in found), open=tuning, body=built,
        force=tuple(row["bow_force_n"] for row in rows), distance=tuple(row["bow_to_bridge_m"] for row in rows),
        speed=bow["speed_m_per_s"], attack=bow["attack_s"], attack_growth=bow.get("attack_growth", 0.0),
        hair_roughness=bow.get("hair_roughness", Bow.roughness),
        least_attack=tuple(row.get("least_attack_s", 0.0) for row in rows) if any("least_attack_s" in row for row in rows) else (),
        grip=tuple(row.get("grip", 0.0) for row in rows) if any("grip" in row for row in rows) else (),
        vibrato_cents=bow["vibrato_cents"], vibrato_rate=bow["vibrato_rate_hz"],
        ear_partial=0, high_relief=bow["force_relief"], lift=bow["lift"], rehearsals=bow["rehearsals"],
        damping=bow["damping_n_s_per_m"], landing=tuple(landing) if landing else None, bite=bow["bite"],
        pluck_place=pluck["from_bridge_m"], pluck_force=plucked.force, pluck_damping=pluck["damping_n_s_per_m"],
        high_force=bow["high_force"], vibrato_habit=HABITS[bow["vibrato_habit"]], vibrato_life=bow["vibrato_life"],
        reach=bow["reach_semitones"], top_reach=bow["top_reach_semitones"])
    return Instrument(kind, plucked, Style(player, plucked.hand, bow["broken_chord_s"], bow["longest_stroke_s"]))


def _electric(p, rows, tuning, neck, fretless, board):
    c, pickups = p["circuit"], []
    if not p["pickups"]:
        raise PresetError("an electric instrument needs a pickup")
    for q in p["pickups"]:
        coils = tuple(tuple(x) if isinstance(x, list) else x for x in q["coils_m"])
        if any(isinstance(x, tuple) and len(x) != len(rows) for x in coils):
            raise PresetError(f"{q['name']}: a coil with one place per string needs {len(rows)} places")
        flux = q["flux"]
        pickups.append(MagneticPickup(
            q["name"], coils, Flux(flux["strength"], flux["length_m"], flux["radius_m"]), q["distance_m"], q["side_m"],
            q["aperture_m"], q["polarity"], q["resistance_ohm"], q["inductance_h"], q["capacitance_f"], q["eddy_ohm"]))
    positions = {name: tuple(on) for name, on in c["positions"].items()}
    if any(len(on) != len(pickups) or not any(on) for on in positions.values()):
        raise PresetError("each switch position needs one value per pickup, and at least one pickup on")
    circuit = Circuit(c["volume_pot_ohm"], c["tone_pot_ohm"], c["tone_capacitor_f"], c["blend_pot_ohm"], c["cable_f"], c["amplifier_ohm"],
                      c["volume"], c["tone"], positions[c["position"]], tuple(c.get("levels", ())) if c["blend_pot_ohm"] else ())
    return ElectricInstrument(tuple(row["string"] for row in rows), tuning, neck, tuple(pickups), circuit, positions, fretless,
                              board and _board(board))


def _board(p):
    frets = {name: p[key] for name, key in (("fret_height", "fret_height_m"), ("fret_hardness", "fret_hardness_n_per_m")) if p.get(key) is not None}
    return Fingerboard(*(p[k] for k in ("action_m", "relief_m", "nut_m", "end_m", "hardness_n_per_m2", "friction")), **frets)
