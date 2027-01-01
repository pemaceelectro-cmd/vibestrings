"""An instrument preset made ready to be played: everything slow is done here, once, and kept on disk.

`prepare` gives a `Kit`, which can be stored. `Kit.voice` starts an instrument from it in a few milliseconds.
"""
from __future__ import annotations

import hashlib
import json
import os
import pickle
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from ..calibration.pitch import heard_cents
from ..electric.circuit import Electronics
from ..exciters.bow import Bow
from ..instruments.grand_piano import Piano
from ..instruments.harpsichord import Harpsichord
from ..performance.one_note import FS, FS_ELECTRIC, by_ear, over_board
from ..performance import bowed
from ..presets import instruments as presets
from ..presets.library import user_folder
from ..resonators.modal_body import solid_body
from .bank import LiveStrings, Neck, StringBank
from .boards import BoardBank, LiveBoardStrings
from .keyboards import LiveHarpsichord, LivePiano
from .strings import LiveBowed, LivePlucked

PACKAGE = Path(__file__).resolve().parents[1]
CHANGES = ("acoustics", "calibration", "dsp", "electric", "exciters", "instruments", "live", "model", "performance", "presets", "resonators")
# Files of these folders that only some families of instruments need: a change in one does not prepare the others again. A file that is
# not here counts for all of them, which is always safe. tests/test_live.py checks that no family runs what is said not to be its own.
PRIVATE = {
    "acoustics/*": (), "dsp/band_filter": (), "exciters/sustainer": (), "live/engine": (), "live/midi": (), "live/rate": (), "live/server": (),
    "performance/bowing": (), "performance/score": (), "presets/ensembles": (), "presets/library": (), "presets/microphones": (),
    "model/piano": ("piano",), "instruments/grand_piano": ("piano",), "resonators/piano_voicing": ("piano",),
    "model/harpsichord": ("harpsichord",), "instruments/harpsichord": ("harpsichord",), "resonators/harpsichord_board": ("harpsichord",),
    "exciters/action_noise": ("piano", "harpsichord"), "live/keyboards": ("piano", "harpsichord"),
    "electric/*": ("plucked",), "live/boards": ("plucked",), "dsp/board_kernel": ("plucked",), "instruments/fingerboard": ("plucked",),
    "model/fingerboard": ("plucked",),
}
LEVEL = 0.10             # RMS of one mezzo forte note at the output, before the volume
KEPT = 40                # kits kept on disk


@dataclass
class Kit:
    kind: str
    fs: float                            # of the strings
    parts: dict
    gain: float = 1.0                    # from pascals or volts to the output
    lowest: int = 0                      # MIDI notes
    highest: int = 127
    articulations: tuple = ()
    controls: tuple = ()
    stereo: bool = False
    ways: dict = field(default_factory=dict)

    def __post_init__(self):
        plucked = self.parts.get("pizzicato")
        if plucked is not None and plucked.fs != self.fs:
            raise ValueError(f"pizzicato strings at {plucked.fs} Hz with a bow at {self.fs} Hz: they would be out of tune")

    def voice(self, now, later):
        """The instrument, at rest."""
        p = self.parts
        if self.kind == "piano":
            voice = LivePiano(p["piano"])
        elif self.kind == "harpsichord":
            voice = LiveHarpsichord(p["harpsichord"])
        elif self.kind == "board":
            voice = LivePlucked(p["plucked"], LiveBoardStrings(p["bank"]), now)
        elif self.kind == "bowed":
            pizzicato = LivePlucked(p["plucked"], LiveStrings(p["pizzicato"]), now)
            pizzicato.later = later
            voice = LiveBowed(p["style"], LiveStrings(p["bank"]), pizzicato, now)
        else:
            voice = LivePlucked(p["plucked"], LiveStrings(p["bank"]), now)
        voice.later = later
        return voice

    def electronics(self):
        e = self.parts["plucked"].electric if "plucked" in self.parts else None
        return Electronics(e.pickups, e.circuit, self.fs) if e else None


def _plucked_bank(p, fs, work, told):
    e, count = p.electric, len(p.strings)
    body = solid_body(e.neck, [s.length for s in p.strings]) if e else p.body
    axis = 0 if e else int(p.angle > 0.8)
    neck = Neck(tuple(p.strings), fs, body, (p.from_bridge,) * count, (p.reach,) * (count - 1) + (p.top_reach,), p.by, axis,
                pickups=e.pickups if e else ())
    bank = StringBank(neck, work, told)
    if p.by == "fret":
        for stop in range(bank.cents.shape[1]):
            strings = [replace(s, f0=s.f0 * 2 ** (stop / 12)) for s in p.strings]
            bank.cents[:, stop] = by_ear(strings, body, axis, fs=fs)
    return bank


def _bowed_bank(player, work, told):
    usual = tuple(float(x) for x in np.broadcast_to(np.asarray(player.distance, float), (4,)))
    neck = Neck(tuple(player.strings), bowed.FS, player.body, usual, (player.reach,) * 3 + (player.top_reach,), "finger", 1,
                bow=Bow(width=0.010, roughness=player.hair_roughness), bow_range=tuple((LiveBowed.NEAREST * x, LiveBowed.FARTHEST * x) for x in usual))
    return StringBank(neck, work, told)


class Clock:
    """Plays a voice without an audio device, for the preparation and the tests. Events fall between blocks."""

    def __init__(self, kit, block=128):
        self.kit, self.block, self.time, self.queue = kit, block, 0.0, []
        self.voice = kit.voice(lambda: self.time, self.later)

    def later(self, seconds, action):
        self.queue.append((self.time + seconds, len(self.queue), action))

    def run(self, seconds):
        """Pressure, or voltages of the pickups, [channel, sample]."""
        out = []
        for _ in range(max(1, int(round(seconds * self.kit.fs / self.block)))):
            for one in sorted(q for q in self.queue if q[0] <= self.time + 1e-9):
                self.queue.remove(one)
                one[2]()
            out.append(sound(self.voice.run(self.block)))
            self.time += self.block / self.kit.fs
        return np.concatenate(out, 1)


def sound(block):
    """[channel, sample] of what a voice gives."""
    if isinstance(block, tuple):
        pressure, emf = block
        return pressure[None] if emf is None or not len(emf) else emf
    return block.T


HEARD = np.arange(1, 7)  # partials that make the pitch of a note
IN_TUNE = 0.5            # cents, good enough
FARTHEST = 60.0          # cents, the finger does not look for a note beyond


def take(kit, s, stop, velocity=80):
    """One note of an instrument with a neck, on string s: how far it is heard from its pitch in cents, and its RMS."""
    clock = Clock(kit, 256)
    voice, bow = clock.voice, kit.kind == "bowed"
    open_note = kit.parts["style"].player.open[s] if bow else kit.parts["plucked"].tuning[s]
    voice.depth = 0.0
    voice.hand.place = lambda pitch, *_, **__: (voice.hand.take(s, pitch), s)[1]
    voice.note_on(open_note + stop, velocity)
    f0 = 440 * 2 ** ((open_note + stop - 69) / 12)
    if bow:                                          # its partials are exact multiples, once the note is formed
        x = clock.run(0.9)[0, int(0.45 * kit.fs):]
        partials = HEARD * f0
    else:                                            # after the pluck, before the note is gone
        x, circuit = clock.run(0.6), kit.electronics()
        x = (circuit.process(x) if circuit else x.mean(0))[int(0.08 * kit.fs):]
        string = kit.parts["plucked"].strings[s]
        string = string.stopped(f0, by=kit.parts["plucked"].by) if stop else string
        partials = string.partial_frequency(HEARD) * f0 / string.f0
    return heard_cents(x, kit.fs, partials), float(np.sqrt(np.mean(x**2)))


def _takes(job):
    kit, stops = job
    return [take(kit, s, stop) for s, stop in stops]


def _tune(kit, work, told, takes=5):
    """The finger puts every stop in tune by ear, and the pegs the open strings: each note is played, heard and corrected.

    What is computed beforehand cannot do it alone. The bow flattens the notes, the bridge moves the partials that are near a resonance
    of the body, and a hard pluck stretches the string. A note that is in tune is not played again; one that never settles keeps the
    best of its takes. Returns the median RMS of the notes.
    """
    bank = kit.parts["bank"]
    left = [(s, stop) for s, reach in enumerate(bank.reach) for stop in range(reach + 1)]
    best, levels = {}, {}                            # stop: (cents that were left, move of the finger)
    for k in range(takes):
        told(f"intonation, take {k + 1} of {takes} at most")
        parts = [part for part in (left[j::16] for j in range(16)) if part]
        for part, heard in zip(parts, list(work(_takes, [(kit, part) for part in parts]))):
            for at, (off, level) in zip(part, heard):
                levels[at] = level
                best[at] = min(best.get(at, (np.inf, 0.0)), (abs(off), bank.cents[at]))
                bank.cents[at] = np.clip(bank.cents[at] - off, -FARTHEST, FARTHEST)
        left = [at for at in left if best[at][0] > IN_TUNE]
        if not left:
            break
    for at, (_, cents) in best.items():
        bank.cents[at] = cents
    return float(np.median(list(levels.values())))


def _loudness(kit):
    """Median RMS of a few notes, through the electronics."""
    levels = []
    for x in (0.2, 0.4, 0.6):
        clock = Clock(kit, 256)
        clock.voice.note_on(int(round(kit.lowest + x * (kit.highest - kit.lowest))), 90)
        out = clock.run(0.5)
        circuit = kit.electronics()
        out = circuit.process(out) if circuit else out.mean(0)
        levels.append(np.sqrt(np.mean(out**2)))
    return float(np.median(levels))


def prepare(made, work=map, told=lambda text: None):
    """Kit of an `Instrument`, see `presets.instruments.build`."""
    if made.piano or made.harpsichord:
        told("soundboard and strings")
        if made.piano:
            kit = Kit("piano", FS, {"piano": Piano(range(1, 89), settings=made.piano)}, lowest=21, highest=108, stereo=True,
                      controls=LivePiano.controls)
        else:
            kit = Kit("harpsichord", FS, {"harpsichord": Harpsichord(range(1, 62), made.harpsichord)}, lowest=29, highest=89, stereo=True,
                      controls=LiveHarpsichord.controls)
        kit.gain = LEVEL / _loudness(kit)
        return kit
    p = made.plucked
    lowest = p.tuning[0]
    if over_board(p):
        bank = BoardBank(p, FS_ELECTRIC, work, told)
        kit = Kit("board", FS_ELECTRIC, {"plucked": p, "bank": bank}, articulations=LivePlucked.articulations, controls=LivePlucked.controls)
    else:
        top = p.strings[-1].f0 * 2 ** (p.top_reach / 12)
        # Under the keys of a bowed instrument, the pizzicato is computed along with the bow, at its rate: at another one it would be out of tune.
        fs = bowed.FS if made.bowed else FS_ELECTRIC if p.electric or top > 1300 else FS
        bank = _plucked_bank(p, fs, work, told)
        kit = Kit("plucked", bank.fs, {"plucked": p, "bank": bank}, articulations=LivePlucked.articulations, controls=LivePlucked.controls)
    kit.lowest, kit.highest = lowest, p.tuning[-1] + bank.reach[-1]
    _tune(kit, work, told)
    if not made.bowed:
        kit.gain = LEVEL / _loudness(kit)
        return kit
    bow = _bowed_bank(made.bowed.player, work, told)
    kit = Kit("bowed", bowed.FS, {"plucked": p, "pizzicato": bank, "style": made.bowed, "bank": bow}, lowest=lowest,
              highest=p.tuning[-1] + bow.reach[-1], articulations=LiveBowed.articulations, controls=LiveBowed.controls)
    kit.gain = LEVEL / _tune(kit, work, told)
    return kit


# --- on disk

def family(instrument):
    """Of a preset: "piano", "harpsichord", "bowed" or "plucked"."""
    p = instrument["parameters"]
    return p["kind"] if p["kind"] in ("piano", "harpsichord") else "bowed" if p.get("bow") else "plucked"


def concerns(path, family):
    """If a file, "folder/name" without its suffix, matters to the kits of a family."""
    return family in PRIVATE.get(path, PRIVATE.get(path.split("/")[0] + "/*", (family,)))


def engine_version(family):
    """Changes with the code that the kits of a family depend on."""
    digest = hashlib.sha256()
    for name in CHANGES:
        for path in sorted((PACKAGE / name).glob("*.py")):
            if concerns(f"{name}/{path.stem}", family):
                digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def key_of(instrument, strings, body):
    text = json.dumps([instrument, strings, body], sort_keys=True, default=str)
    return hashlib.sha256((engine_version(family(instrument)) + text).encode()).hexdigest()[:24]


def folder():
    return user_folder() / "cache"


def load(instrument, strings, body, work=map, told=lambda text: None):
    """Kit of a preset with its parts, from the disk if it was already prepared by the same code."""
    path = folder() / f"{key_of(instrument, strings, body)}.kit"
    try:
        with open(path, "rb") as f:
            kit = pickle.load(f)
        os.utime(path)
        return kit
    except FileNotFoundError:
        pass
    except Exception:                    # noqa: BLE001  a damaged file is made again
        path.unlink(missing_ok=True)
    kit = prepare(presets.build(instrument, strings, body), work, told)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}")
        with open(part, "wb") as f:
            pickle.dump(kit, f, pickle.HIGHEST_PROTOCOL)
        os.replace(part, path)
        for old in sorted(path.parent.glob("*.kit"), key=lambda p: p.stat().st_mtime)[:-KEPT]:
            old.unlink(missing_ok=True)
    except OSError:
        pass                             # no room on the disk: it is prepared again next time
    return kit


__all__ = ["Clock", "Kit", "concerns", "engine_version", "family", "key_of", "load", "prepare", "sound", "take"]
