"""Fields of the preset files: one declaration serves the validation and the editors.

A preset is kept as the plain dictionary of its JSON file. Keys that this version does not know stay in
it and are written back.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


class PresetError(ValueError):
    """A preset that cannot be used. The message is meant for the person."""


@dataclass(frozen=True)
class Field:
    """A value of `parameters`, at `path`. low and high are in the unit of the file (SI)."""
    path: tuple
    label: str
    unit: str = ""           # as shown
    low: float = 0.0
    high: float = math.inf
    scale: float = 1.0       # shown value = value of the file * scale
    kind: str = "number"     # number, whole, note (MIDI), choice, flag or text
    choices: tuple = ()
    names: tuple = ()        # of the choices, as shown
    optional: bool = False   # may be missing
    help: str = ""
    log: bool = False        # the slider moves by ratios

    @property
    def name(self):
        return ".".join(str(p) for p in self.path)


def get(tree, path, default=None):
    for key in path:
        try:
            tree = tree[key]
        except (KeyError, IndexError, TypeError):
            return default
    return tree


def put(tree, path, value):
    for key in path[:-1]:
        tree = tree[key] if isinstance(tree, list) else tree.setdefault(key, {})
    tree[path[-1]] = value


def check_value(field, value):
    """The value, or PresetError."""
    if field.kind == "choice":
        if value not in field.choices:
            raise PresetError(f"{field.label}: choose one of {', '.join(map(str, field.choices))}")
    elif field.kind == "flag":
        if not isinstance(value, bool):
            raise PresetError(f"{field.label}: must be true or false")
    elif field.kind == "text":
        if not isinstance(value, str) or not value.strip():
            raise PresetError(f"{field.label}: must be a text")
    else:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise PresetError(f"{field.label}: must be a number")
        if field.kind in ("whole", "note") and value != int(value):
            raise PresetError(f"{field.label}: must be a whole number")
        if not field.low <= value <= field.high:
            raise PresetError(f"{field.label}: {show(field, value)} is outside {limits(field)}")
    return value


def show(field, value):
    """Text of a value, with the unit."""
    if value is None:
        return ""
    if field.kind in ("choice", "flag", "text"):
        return str(value)
    return f"{value * field.scale:.6g} {field.unit}".strip()


def limits(field):
    if math.isinf(field.high):
        return f"the allowed range (from {show(field, field.low)})"
    return f"{show(field, field.low)} to {show(field, field.high)}"


def check_fields(fields, tree):
    for field in fields:
        value = get(tree, field.path)
        if value is None:
            if field.optional:
                continue
            raise PresetError(f"{field.label}: missing ({field.name})")
        check_value(field, value)
