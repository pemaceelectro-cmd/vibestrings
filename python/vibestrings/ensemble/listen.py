"""A few chords played by an ensemble in its room, to judge its seats, its room and its microphones.

The musicians play once, which is the long part. Their dry sound is kept, so that another room, other seats, levels or
microphones only cost a new mix.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import dataclass

import numpy as np

from ..performance.score import Sound, clock
from ..presets import ensembles, instruments
from ..presets import microphones as microphone_presets
from . import render

QUARTER, PACE = 480, 0.65        # ticks, s
KEPT = 3                         # performances
TAIL = 2.5                       # s of reverberation after the last note at most
# Own chords in G: (length in quarters, soprano, alto, tenor, bass).
PHRASE = ((1, 71, 67, 62, 43), (1, 72, 67, 64, 48), (1, 74, 67, 62, 47), (1, 76, 67, 60, 48),
          (1, 74, 66, 57, 50), (1, 72, 66, 57, 50), (2, 71, 67, 59, 43))
CHORD = ((3, 74, 67, 59, 43),)


@dataclass(frozen=True)
class EnsembleRequest:
    """All that is needed, so that another process can do the work."""
    ensemble: dict
    microphones: dict | None     # presets; None: an old file, which describes its pair
    instruments: dict            # by id: (instrument, its strings by id, its body)
    what: str = "phrase"
    section: str | None = None   # the only one that plays; None: all


def _voice(style, first):
    """Which note of the chord an instrument plays, and its octave: by its lowest string."""
    low = style.player.open[0]
    return (1, 0) if low >= 55 and not first else (0, 0) if low >= 55 else (2, 0) if low >= 48 else (3, 0) if low >= 36 else (3, -12)


def music(sections, what):
    """{section id: notes} of the example."""
    out, first = {}, True
    for s in sections:
        voice, octave = _voice(s.style, first)
        first = first and voice != 0
        tick, out[s.id] = 0, []
        for length, *chord in CHORD if what == "note" else PHRASE:
            out[s.id].append(Sound(tick, tick + length * QUARTER, chord[voice] + octave, 0, 84))
            tick += length * QUARTER
    return out


class Listener:
    """folder: where the sounds are kept; its owner deletes it."""

    def __init__(self, folder):
        self.folder, self.kept = folder, []          # [(key, folder, Performance)], the newest last

    def render(self, request, say=lambda text: None):
        """Stereo sound, [sample, side], with the natural balance; the caller sets its level."""
        made = {k: instruments.build(*parts) for k, parts in request.instruments.items()}
        setup = request.microphones and microphone_presets.build(request.microphones)
        ensemble = ensembles.build(request.ensemble, made, setup)
        performance = self._performance(request, ensemble, say)
        say("Mixing in the room")
        rows = [k for k, (id_, _) in enumerate(performance.who) if request.section in (None, id_)]
        if not rows:
            raise ValueError("this section does not play")
        chosen = render.Performance(performance.stems[rows], [performance.who[k] for k in rows], [], [], performance.seed)
        return render.mix(ensemble, chosen, tail=min(TAIL, 1.1 * ensemble.room.rt60().max())).T

    def _performance(self, request, ensemble, say):
        """The one that was kept if nothing that changes the playing has changed."""
        sections = [{k: v for k, v in s.items() if k not in ("name", "level_db", "seats")} for s in request.ensemble["parameters"]["sections"]]
        for s in sections:
            s["musicians"] = [{k: v for k, v in m.items() if k != "seat_m"} for m in s.get("musicians", [])]
        key = json.dumps([request.what, sections, request.ensemble["parameters"]["humanization"], request.instruments], sort_keys=True)
        found = next((k for k in self.kept if k[0] == key), None)
        if found and ensemble.seed is not None:
            return found[2]
        say(f"{ensemble.players} musicians play. Next time, only what changed is computed again.")
        folder = tempfile.mkdtemp(dir=self.folder)
        try:
            performance = render.perform(ensemble, music(ensemble.sections, request.what), clock([(0, PACE)], QUARTER), QUARTER, 4 * QUARTER, folder, say=say)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        self.kept.append((key, folder, performance))
        while len(self.kept) > KEPT:
            self._drop()
        return performance

    def _drop(self):
        _, folder, performance = self.kept.pop(0)
        performance.stems = None                 # the file must be free before it can be deleted on Windows
        shutil.rmtree(folder, ignore_errors=True)


def to_level(sound, peak):
    top = np.max(np.abs(sound))
    if not np.isfinite(top) or top == 0:
        raise ValueError("no sound with these values")
    return (sound * (peak / top)).astype(np.float32)
