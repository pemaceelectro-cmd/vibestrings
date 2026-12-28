"""Writes the taps of the early diffuse field for the C++ engine: numpy drew them, C++ cannot draw the same ones.

    python -m vibestrings.plugin.room_taps          # writes cpp/engine/RoomTaps.h
"""
from __future__ import annotations

from pathlib import Path

from ..acoustics.room_reverb import field_taps

PATH = Path(__file__).resolve().parents[3] / "cpp" / "engine" / "RoomTaps.h"
WIDTH = 140


def header():
    times, _, sign, group = field_taps()
    lines, line = [], ""
    for t, s, g in zip(times.tolist(), sign, group):
        item = f"{{{t!r}, {int(s)}, {int(g)}}}, "
        if len(line) + len(item) > WIDTH:
            lines.append(line.rstrip())
            line = ""
        line += item
    lines.append(line.rstrip())
    return "\n".join([
        "// Taps of the early diffuse field of a room: time in s, sign, group. Written by python/vibestrings/plugin/room_taps.py: not to be edited.", "",
        "#pragma once", "", "namespace vibestrings {", "",
        "struct FieldTap { double time; int sign, group; };",
        "inline constexpr FieldTap kFieldTaps[] = {", *("    " + x for x in lines), "};", "", "}  // namespace vibestrings", ""])


if __name__ == "__main__":
    PATH.write_text(header(), encoding="utf-8", newline="\n")
