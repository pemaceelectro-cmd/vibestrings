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

from ..calibration.pitch import period_cents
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
LEVEL = 0.10             # RMS of one mezzo forte note at the output, before the volume
KEPT = 12                # kits kept on disk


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
                bow=Bow(width=0.010), bow_range=tuple((LiveBowed.NEAREST * x, LiveBowed.FARTHEST * x) for x in usual))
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


def _listen(job):
    """How far from its pitch the bow leaves a stop: cents, and the RMS of the sound."""
    kit, s, stop = job
    clock = Clock(kit, 256)
    voice, player = clock.voice, kit.parts["style"].player
    voice.depth = 0.0
    note = player.open[s] + stop
    voice.hand.place = lambda pitch, **kw: (voice.hand.take(s, pitch), s)[1]
    voice.note_on(note, 80)
    x = clock.run(0.9)[0]
    part = x[int(0.45 * kit.fs):]
    off, _ = period_cents(part, kit.fs, 440 * 2 ** ((note - 69) / 12))
    return off, float(np.sqrt(np.mean(part**2)))


def _tune_bow(kit, work, told):
    """The finger makes up for the bow, which flattens the notes: two takes of a few stops of each string."""
    bank = kit.parts["bank"]
    jobs = [(s, stop) for s in range(4) for stop in sorted({1, 3, 5, 7, 9, 12, 16, 19, 23, 27} | {bank.reach[s]}) if stop <= bank.reach[s]]
    levels = []
    for take in range(2):
        told(f"intonation, take {take + 1} of 2")
        found = list(work(_listen, [(kit, s, stop) for s, stop in jobs]))
        for s in range(4):
            stops = [stop for (t, stop) in jobs if t == s]
            off = [min(40.0, max(-40.0, f[0])) for (t, _), f in zip(jobs, found) if t == s]
            bank.cents[s] -= np.interp(np.arange(bank.cents.shape[1]), [0, *stops], [0.0, *off])
            bank.cents[s, 0] = 0.0
        levels = [f[1] for f in found]
    return float(np.median(levels))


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
        bank = _plucked_bank(p, FS_ELECTRIC if p.electric or top > 1300 else FS, work, told)
        kit = Kit("plucked", bank.fs, {"plucked": p, "bank": bank}, articulations=LivePlucked.articulations, controls=LivePlucked.controls)
    kit.lowest, kit.highest = lowest, p.tuning[-1] + bank.reach[-1]
    if not made.bowed:
        kit.gain = LEVEL / _loudness(kit)
        return kit
    bow = _bowed_bank(made.bowed.player, work, told)
    kit = Kit("bowed", bowed.FS, {"plucked": p, "pizzicato": bank, "style": made.bowed, "bank": bow}, lowest=lowest,
              highest=p.tuning[-1] + bow.reach[-1], articulations=LiveBowed.articulations, controls=LiveBowed.controls)
    kit.gain = LEVEL / _tune_bow(kit, work, told)
    return kit


# --- on disk

def _code():
    """Changes with the code that the kits depend on."""
    digest = hashlib.sha256()
    for name in CHANGES:
        for path in sorted((PACKAGE / name).glob("*.py")):
            digest.update(path.read_bytes())
    return digest.hexdigest()


def engine_version():
    """Short name of the code that computes the kits."""
    return _code()[:16]


def key_of(instrument, strings, body):
    text = json.dumps([instrument, strings, body], sort_keys=True, default=str)
    return hashlib.sha256((_code() + text).encode()).hexdigest()[:24]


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


__all__ = ["Clock", "Kit", "engine_version", "key_of", "load", "prepare", "sound"]
