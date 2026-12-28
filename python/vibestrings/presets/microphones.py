"""Microphone presets: `.microphones.json`. A stereo array, spot microphones, and the channel of each one on the desk.

Positions are counted from the conductor: to the right, behind (towards the hall), and above the floor. The same file so
serves in several rooms.
"""
from __future__ import annotations

import numpy as np

from ..acoustics.microphone import ARRAYS, PATTERNS, Channel, Setup, Shape, Spot, members, usual_pans
from .fields import Field, PresetError, check_fields

SPOTS_MAX = 32
NAMES = {"omni": "Omni", "cardioid": "Cardioid", "hypercardioid": "Hypercardioid", "figure_8": "Figure-8"}
_PATTERN = dict(kind="choice", choices=tuple(PATTERNS), names=tuple(NAMES[p] for p in PATTERNS))


def _place(at=()):
    return tuple(Field((*at, "position_m", i), text, "m", low, high) for i, (text, low, high) in enumerate(
        (("To the right of the conductor", -75.0, 75.0), ("Behind the conductor", -75.0, 150.0), ("Height", 0.1, 50.0)))) + (
        Field((*at, "yaw_deg"), "Turned to", "°", -180.0, 180.0, help="0 faces the back of the stage, 90 the right, 180 the hall."),
        Field((*at, "tilt_deg"), "Tilt", "°", -90.0, 90.0, help="Negative: looks down."))


GAIN = Field(("gain_db",), "Gain", "dB", -60.0, 24.0)
PAN = Field(("pan",), "Pan", "%", -1.0, 1.0, 100.0, help="-100 is left, 100 is right. In the middle, each side gets 3 dB less.")
DELAY = Field(("delay_s",), "Delay", "ms", 0.0, 0.2, 1000.0, help="Added to the time that the sound takes to travel.")
ON = Field(("on",), "On", kind="flag")
KIND = Field(("array", "kind"), "Array", kind="choice", choices=tuple(ARRAYS))
SHAPE = {
    "spacing": Field(("array", "spacing_m"), "Between left and right", "m", 0.0, 20.0),
    "angle": Field(("array", "angle_deg"), "Angle between them", "°", 0.0, 180.0),
    "forward": Field(("array", "forward_m"), "Centre microphone, in front", "m", 0.0, 10.0),
    "width": Field(("array", "width"), "Side signal", "%", 0.0, 2.0, 100.0, help="Left is middle plus side, right is middle minus side."),
}
LEVEL = Field(("array", "gain_db"), "Gain of the array", "dB", -60.0, 24.0)
PATTERN = Field(("array", "pattern"), "Pattern", **_PATTERN)
SPOT = (Field(("name",), "Name", kind="text"), ON, *_place(), Field(("pattern",), "Pattern", **_PATTERN), GAIN, PAN, DELAY,
        Field(("inverted",), "Inverted polarity", kind="flag"))


def shape_fields(kind):
    """What can be set in the shape of an array of this kind."""
    names = {"Decca tree": ("spacing", "forward"), "Mid-Side": ("width",)}.get(kind, ("spacing", "angle"))
    return tuple(SHAPE[n] for n in names)


def fields(doc):
    """[(title, fields)] of the form, without the channels and the spots."""
    kind = doc["parameters"]["array"]["kind"]
    return [("Array", (KIND, *shape_fields(kind), PATTERN, LEVEL)), ("Place of the array", _place(("array",)))]


def channel_fields(kind, k):
    """Channel of microphone k of an array: the side signal of Mid-Side has no pan."""
    return (ON, GAIN, DELAY) if (kind, k) == ("Mid-Side", 1) else (ON, GAIN, PAN, DELAY)


def _pattern_name(value):
    return next(name for name, p in PATTERNS.items() if p == value)


def new_array(kind, position, yaw=0.0, tilt=0.0):
    """The `array` block of an array of the usual shape."""
    s = ARRAYS[kind]
    return dict(kind=kind, position_m=list(position), yaw_deg=yaw, tilt_deg=tilt, spacing_m=s.spacing, angle_deg=s.angle, forward_m=s.forward,
                width=1.0, pattern=_pattern_name(s.pattern), gain_db=0.0,
                channels=[dict(on=True, gain_db=0.0, pan=p, delay_s=0.0) for p in usual_pans(kind)])


def set_kind(doc, kind):
    """Another kind of array, with its usual shape, at the same place and level."""
    a = doc["parameters"]["array"]
    doc["parameters"]["array"] = {**a, **new_array(kind, a["position_m"], a["yaw_deg"], a["tilt_deg"]), "gain_db": a["gain_db"]}


def new_spot(name, position, yaw=0.0, tilt=-45.0, pan=0.0, gain_db=-8.0):
    return dict(name=name, on=True, position_m=[round(float(x), 2) for x in position], yaw_deg=yaw, tilt_deg=tilt, pattern="cardioid",
                gain_db=gain_db, pan=pan, delay_s=0.0, inverted=False)


def spot_over(name, seats, conductor, width=6.5):
    """A spot microphone for some players: 1 m from the middle of their seats, towards the conductor, 1.2 m above, aimed at them.

    Its pan follows their place, from the left to the right of `width` m on each side."""
    middle = np.mean(seats, axis=0) - (*conductor, 0.0)
    flat = middle[:2] / max(np.hypot(*middle[:2]), 0.1)
    at = middle + (*(-flat), 1.2)
    yaw = float(np.degrees(np.arctan2(flat[0], -flat[1])))
    return new_spot(name, at, round(yaw, 1), -50.0, round(float(np.clip(middle[0] / width, -1, 1)), 2))


def align(doc, seats, conductor, speed=343.0):
    """Delay each spot so that its nearest player arrives there when they arrive at the array. seats: [(x, y, z)] in the room."""
    p, places = doc["parameters"], np.asarray(seats, float) - (*conductor, 0.0)
    for spot in p["spots"]:
        near = places[np.argmin(np.linalg.norm(places - spot["position_m"], axis=1))]
        ahead = np.linalg.norm(near - p["array"]["position_m"]) - np.linalg.norm(near - spot["position_m"])
        spot["delay_s"] = round(float(np.clip(ahead / speed, DELAY.low, DELAY.high)), 5)


def _channel(row):
    return Channel(row["gain_db"], row.get("pan", 0.0), row["delay_s"], row["on"])


def build(doc):
    """`Setup`."""
    try:
        return _build(doc)
    except PresetError:
        raise
    except (KeyError, TypeError, AttributeError, IndexError) as error:
        raise PresetError(f"these microphones are not complete: {error}") from error


def _build(doc):
    a, rows = doc["parameters"]["array"], doc["parameters"]["spots"]
    check_fields((KIND, *SHAPE.values(), PATTERN, LEVEL, *_place(("array",))), doc["parameters"])
    names = members(a["kind"])
    if len(a["channels"]) != len(names):
        raise PresetError(f"{a['kind']}: {len(names)} channels are needed, for {', '.join(names)}")
    for k, row in enumerate(a["channels"]):
        check_fields(channel_fields(a["kind"], k), row)
    if len(rows) > SPOTS_MAX:
        raise PresetError(f"at most {SPOTS_MAX} spot microphones")
    for row in rows:
        check_fields(SPOT, row)
    shape = Shape(a["spacing_m"], a["angle_deg"], PATTERNS[a["pattern"]], a["forward_m"])
    spots = tuple(Spot(r["name"], tuple(r["position_m"]), r["yaw_deg"], r["tilt_deg"], PATTERNS[r["pattern"]], _channel(r), r["inverted"]) for r in rows)
    out = Setup(a["kind"], tuple(a["position_m"]), a["yaw_deg"], a["tilt_deg"], shape, a["gain_db"], a["width"],
                tuple(_channel(r) for r in a["channels"]), spots)
    if not out.microphones():
        raise PresetError("at least one microphone must be on")
    return out
