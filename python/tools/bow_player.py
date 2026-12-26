"""Shared by the render scripts of bowed instruments: parts put end to end in one file."""
from __future__ import annotations

import numpy as np
import soundfile as sf

from vibestrings.performance.bowed import FS_OUT, Note, Player

__all__ = ["FS_OUT", "Note", "Player", "assemble", "run"]


def run(job):
    return job()


def assemble(parts, path, same_level):
    gap = np.zeros(int(0.35 * FS_OUT))
    if same_level:
        parts = [p / np.max(np.abs(p)) for p in parts]
    out, t = [], 0.0
    for p in parts:
        out += [p, gap]
        t += (len(p) + len(gap)) / FS_OUT
    out = np.concatenate(out)
    if not np.all(np.isfinite(out)):
        raise RuntimeError("non-finite output")
    out *= 10 ** (-1 / 20) / np.max(np.abs(out))
    sf.write(path, out, FS_OUT, subtype="PCM_24")
    print(f"{path}: {t:.1f} s; parts start at " + ", ".join(
        f"{x:.1f}" for x in np.r_[0, np.cumsum([(len(p) + len(gap)) / FS_OUT for p in parts])][:-1]))
