"""Image sources of a rectangular room, orders 1 and 2 (Allen and Berry 1979).

Simplified from VibeReverb (src/acoustics/ImageSources.h; GPL v3). Images are grouped in
classes named after the surfaces hit, so that one filter serves a whole class.
"""
from __future__ import annotations

from itertools import product

import numpy as np

# Wall, ceiling and floor hits of each reflection class.
CLASS_HITS = ((1, 0, 0), (0, 1, 0), (0, 0, 1), (2, 0, 0), (1, 1, 0), (1, 0, 1), (0, 1, 1))
IMAGES = 24     # 6 of order 1, 18 of order 2


def image_sources(source, size):
    """Return (positions [IMAGES, 3], class index, order) of a source in the room."""
    axis = ((0, 0), (0, 1), (1, 0), (1, 1), (-1, 0), (-1, 1))   # (m, q)
    positions, classes, orders = [], [], []
    for combo in product(axis, repeat=3):
        far = [abs(m) for m, _ in combo]
        near = [abs(m - q) for m, q in combo]
        hits = (far[0] + near[0] + far[1] + near[1], far[2], near[2])
        if not 1 <= sum(hits) <= 2:
            continue
        positions.append([(1 - 2 * q) * u + 2 * m * d
                          for (m, q), u, d in zip(combo, source, size)])
        classes.append(CLASS_HITS.index(hits))
        orders.append(sum(hits))
    return np.array(positions), np.array(classes), np.array(orders)
