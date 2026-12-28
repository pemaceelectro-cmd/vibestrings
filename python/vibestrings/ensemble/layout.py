"""Seats: desks of two players, in rows around the conductor. See `scene` for the axes."""
from __future__ import annotations

import numpy as np

SMALLEST_GAP = 0.3               # m, to a wall


def seats(ensemble):
    """{section id: [(x, y, z)]}, by rank: the first desk is the nearest to the conductor and to the hall.

    In a desk the first player is the one on the side of the hall. ValueError if someone would sit in a wall.
    """
    out = {}
    for section in ensemble.sections:
        chosen = _block(section.block, section.players, ensemble.conductor)
        for rank, musician in section.musicians:
            if musician.seat is not None:
                chosen[rank] = tuple(musician.seat)
        for p in chosen:
            if not all(SMALLEST_GAP <= u <= d - SMALLEST_GAP for u, d in zip(p, ensemble.room.size)):
                raise ValueError(f"{section.name}: a seat at ({p[0]:.1f}, {p[1]:.1f}, {p[2]:.1f}) m does not fit in the room")
        out[section.id] = chosen
    return out


def _block(block, players, conductor):
    # Rows start on the side of the hall: the side of the sector that is the farthest from the middle of the stage.
    low, high = sorted((block.start, block.stop))
    outside, inside = (low, high) if abs(low) >= abs(high) else (high, low)
    desks, radius, left = [], block.first, (players + 1) // 2
    while left:
        room = max(1, int(np.radians(high - low) * radius / block.desk + 1e-9))
        width = (inside - outside) / room
        desks += [(radius, outside + (k + 0.5) * width) for k in range(min(room, left))]
        left -= min(room, left)
        radius += block.row
    side = np.sign(outside - inside) or 1.0
    out = []
    for rank in range(players):
        radius, angle = desks[rank // 2]
        alone = rank == players - 1 and rank % 2 == 0
        shift = 0.0 if alone else side * (0.5 - rank % 2) * block.chair / radius
        a = np.radians(angle) + shift
        out.append((float(conductor[0] + radius * np.sin(a)), float(conductor[1] - radius * np.cos(a)), block.height))
    return out
