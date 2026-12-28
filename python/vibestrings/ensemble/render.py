"""Computes an ensemble that plays a score: one whole simulation per musician, then one shared room.

Each musician has strings, a body and gestures of their own; nothing is copied from one to another but what the section
agrees on: strings, bow strokes, and the corrections of the finger, found once by a rehearsal for each different part.
The result does not depend on the number of processes.
"""
from __future__ import annotations

import itertools
import multiprocessing
import os
import tempfile
import threading
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from ..acoustics.room_reverb import RoomReverb
from ..performance.bowed import FS_OUT
from ..performance.bowing import RING, Bowed, gestures, play_part, schedule
from ..performance.fingering import Neck
from ..performance.score import choose_strings
from ..progress import Step
from . import divisi, layout, musician

LEAD = 0.15                      # s before the first note, so that a player can be early
REHEARSAL = 2.0                  # time to rehearse a part, for the progress: that of about so many musicians who play
BLOCK = 48000                    # samples of the mix at a time


@dataclass
class Part:
    """The notes of the players who have the same ones, with what they agreed on."""
    notes: list                  # Bowed, with string, stroke, times
    fixes: np.ndarray            # cents of the finger, for an average player
    refused: int = 0


@dataclass
class Performance:
    stems: np.ndarray            # [musician, sample], dry pressure at 1 m, before the level of the section
    who: list                    # [(section id, rank)]
    parts: list                  # [index of the part of each musician in `scores`]
    scores: list                 # [Part]
    seed: int


def doubled(sections, given):
    """{section id: notes}: the parts of the score, and those of the sections that double another one."""
    out = {s.id: given[s.id] for s in sections if given.get(s.id)}
    for s in sections:
        if s.id not in out and s.double and out.get(s.double[0]):
            low, high = _range(s.style.player)
            out[s.id] = [replace(n, pitch=_within(n.pitch + s.double[1], low, high)) for n in out[s.double[0]]]
    return out


def _range(player):
    return player.open[0], player.open[-1] + player.top_reach


def _within(pitch, low, high):
    while pitch < low:
        pitch += 12
    while pitch > high:
        pitch -= 12
    return pitch


def _rehearse(job):
    """Strings, bow strokes and corrections of one part, found by an average player."""
    style, notes, seconds, division, bar, skip = job
    notes = [Bowed(**vars(n)) for n in notes]
    groups = [list(g) for _, g in itertools.groupby(notes, key=lambda n: n.on)]
    p = style.player
    lost = choose_strings(groups, Neck(p.open, style.hand, p.reach, p.top_reach), bar, skip, division / seconds(division))
    if not groups:
        return Part([], np.zeros(0), len(lost))
    schedule(groups, seconds, division, style)
    notes = [n for g in groups for n in g]
    for n in notes:
        n.bends = [(seconds(t), x) for t, x in n.bends]
    copy = [replace(n) for n in notes]
    _, _, _, fixes = play_part((style, copy, -LEAD, 0))
    return Part(notes, fixes, len(lost))


def _perform(job):
    """One musician plays the whole piece, and writes the sound where it belongs."""
    path, shape, row, style, traits, part = job
    notes = [replace(n, start=n.start + LEAD, end=n.end + LEAD, release=n.release + LEAD, bends=[(t + LEAD, x) for t, x in n.bends])
             for n in part.notes]
    if not notes:
        return True
    cents = musician.play_as(traits, notes, part.fixes, style.player.open)
    noise = int(traits.stream("gestures").integers(2**31))
    sound = style.player.play(gestures(style, notes, cents, noise), max(n.end for n in notes) + RING)
    if not np.all(np.isfinite(sound)):
        return False
    stems = np.memmap(path, dtype=np.float32, mode="r+", shape=shape)
    count = min(len(sound), shape[1])
    stems[row, :count] = sound[:count]
    stems.flush()
    return True


class Clock:
    """`score.clock` that can be sent to another process."""

    def __init__(self, seconds, notes, division):
        ticks = sorted({0, division, *(t for n in notes for t in (n.on, n.off, *(b[0] for b in n.bends)))})
        self.times = {t: float(seconds(t)) for t in ticks}

    def __call__(self, tick):
        return self.times[tick]


def leave_with_parent():
    """Ends this process when the one that started it ends, even abruptly."""
    parent = multiprocessing.parent_process()
    if parent is not None:
        threading.Thread(target=lambda: (parent.join(), os._exit(1)), daemon=True).start()


def perform(ensemble, given, seconds, division, bar, folder, workers=None, skip_unplayable=False, say=lambda text: None):
    """Every musician plays; `Performance`, whose stems are a file in `folder`.

    given: {section id: notes (`score.Sound`)}. seconds: time of a tick, see `score.clock`. ValueError if nothing can be played.
    """
    workers = workers or os.cpu_count() or 1
    seed = ensemble.seed if ensemble.seed is not None else int(np.random.default_rng().integers(2**31))
    unknown = set(given) - {s.id for s in ensemble.sections}
    if unknown:
        raise ValueError(f"no section {', '.join(sorted(unknown))} in this ensemble")
    music = doubled(ensemble.sections, given)
    everything = [n for notes in music.values() for n in notes]
    if not everything:
        raise ValueError("no note to play")
    clock = Clock(seconds, everything, division)
    jobs, index, players = [], {}, []
    for section in ensemble.sections:
        if section.id not in music:
            continue
        for rank, notes in enumerate(divisi.share(music[section.id], section.players)):
            key = section.id, tuple((n.on, n.off, n.pitch) for n in notes)
            if key not in index:
                index[key] = len(jobs)
                jobs.append((section.style, notes, clock, division, bar, skip_unplayable))
            players.append((section, rank, index[key]))
    end = LEAD + max(clock(n.off) for n in everything) + RING + 0.1
    shape = len(players), int(end * FS_OUT)
    path = Path(folder) / "stems.f32"
    np.memmap(path, dtype=np.float32, mode="w+", shape=shape).flush()
    with ProcessPoolExecutor(workers, initializer=leave_with_parent) as pool:
        # The low instruments take longest: they go first, so that the cores finish together.
        order = sorted(range(len(jobs)), key=lambda k: jobs[k][0].player.open[0])
        parts, work = {}, 1.03 * (REHEARSAL * len(jobs) + len(players))              # the rest is for the mix
        for k, part in zip(order, pool.map(_rehearse, [jobs[k] for k in order])):
            parts[k] = part
            say(Step(f"{len(parts)} of {len(jobs)} different parts rehearsed", REHEARSAL * len(parts) / work))
        tasks = []
        for row, (section, rank, k) in enumerate(players):
            style, traits = musician.make(section.style, ensemble, section, rank, seed)
            tasks.append((path, shape, row, style, traits, parts[k]))
        tasks.sort(key=lambda t: t[3].player.open[0])
        for done, good in enumerate(pool.map(_perform, tasks), 1):
            if not good:
                raise RuntimeError("non-finite output")
            say(Step(f"{done} of {len(tasks)} musicians", (REHEARSAL * len(jobs) + done) / work))
    stems = np.memmap(path, dtype=np.float32, mode="r", shape=shape)
    return Performance(stems, [(s.id, rank) for s, rank, _ in players], [k for *_, k in players], [parts[k] for k in range(len(jobs))], seed)


def mix(ensemble, performance, tail=None):
    """[left/right, sample]: everyone on their seat, in one shared room."""
    places, levels = layout.seats(ensemble), {s.id: 10 ** (s.level_db / 20) for s in ensemble.sections}
    microphones = ensemble.microphones.microphones(ensemble.conductor)
    room = RoomReverb(ensemble.room, [places[s][rank] for s, rank in performance.who], microphones, FS_OUT)
    gains = np.array([levels[s] for s, _ in performance.who])[:, None]
    tail = 1.1 * room.rt60.max() if tail is None else tail
    count = performance.stems.shape[1]
    out = np.zeros((2, count + int(tail * FS_OUT)))
    for start in range(0, out.shape[1], BLOCK):
        size = min(BLOCK, out.shape[1] - start)
        sources = np.zeros((len(gains), size))
        have = max(0, min(size, count - start))
        sources[:, :have] = gains * performance.stems[:, start:start + have]
        room.process(sources, out[:, start:start + size])
    return out


def render(ensemble, given, seconds, division, bar, **kw):
    """([left/right, sample] at 48 kHz, `Performance` without its stems)."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        performance = perform(ensemble, given, seconds, division, bar, folder, **kw)
        out = mix(ensemble, performance)
        performance.stems = None                 # the file must be free before it can be deleted on Windows
    return out, performance
