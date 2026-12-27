"""From timed messages to blocks of stereo sound. Knows nothing of MIDI ports or audio devices."""
from __future__ import annotations

import heapq
from collections import deque
from itertools import count

import numpy as np

from ..acoustics.room_reverb import place
from .rate import Resampler

GRID = 16                # samples of the strings: smallest step between two events, 0.2 or 0.3 ms
LONGEST = 512            # samples computed at once: the gestures are updated at least this often
KNEE = 0.7               # of full scale: above it the output bends instead of being cut


def bend_peaks(x):
    """Full scale is never passed. In place; returns how many samples were bent."""
    high = np.abs(x) > KNEE
    if not high.any():
        return 0
    y = x[high]
    x[high] = np.sign(y) * (KNEE + (1 - KNEE) * np.tanh((np.abs(y) - KNEE) / (1 - KNEE)))
    return int(high.sum())


class Engine:
    """One instrument. Messages are tuples:

    ("on", note, velocity), ("off", note), ("bend", semitones), ("control", name, 0..1), ("articulation", name),
    ("volume", gain), ("room", gain), ("circuit", {name: value}), ("panic",)
    """

    def __init__(self, kit, fs=48000, room=None):
        self.kit, self.fs = kit, float(fs)
        self.time = 0                                # samples of the strings
        self.queue, self.order = [], count()
        self.volume = self.reached = 1.0
        self.wet = self.wet_reached = 0.0
        self.held = {}                               # what the controls are at, to give it back after a fault
        self.faults = self.bent = self.refused = self.dropped = 0
        self.failure = ""
        self.recent = deque(maxlen=8)                # articulation changes and refusals, for the display
        self.electronics = kit.electronics()
        self.channels = 2 if kit.stereo else 1
        self.reverb = None
        if room is not None:
            self.reverb = place(room, [(0.5 * room.width, 0.2 * room.length, 1.2)], fs=self.fs, levels=(0.0, 1.0, 1.0))
        self._fresh()

    def _fresh(self):
        self.voice = self.kit.voice(lambda: self.time / self.kit.fs, self.later)
        self.rate = Resampler(self.channels, self.kit.fs, self.fs)
        self.queue.clear()

    def later(self, seconds, action):
        heapq.heappush(self.queue, (self.time + int(round(seconds * self.kit.fs)), next(self.order), action))

    def tell(self, message, offset=0):
        """offset: samples of the strings from the start of the next block."""
        heapq.heappush(self.queue, (self.time + int(offset), next(self.order), message))

    @property
    def delay(self):
        """Seconds that the change of rate adds."""
        return self.rate.delay

    def _do(self, message):
        if callable(message):
            message()
            return
        kind, *rest = message
        voice = self.voice
        if kind == "on":
            before = voice.refused
            voice.note_on(rest[0], max(1, min(127, rest[1])))
            if voice.refused > before:
                self.refused += 1
                self.recent.append(("refused", rest[0]))
        elif kind == "off":
            voice.note_off(rest[0])
        elif kind == "bend":
            voice.bend(rest[0])
        elif kind == "control":
            if rest[0] in voice.controls:
                voice.control(rest[0], min(1.0, max(0.0, rest[1])))
                self.held[rest[0]] = rest[1]
        elif kind == "articulation":
            if rest[0] in self.kit.articulations:
                voice.articulation = rest[0]
                self.recent.append(("articulation", rest[0]))
        elif kind == "volume":
            self.volume = max(0.0, rest[0])
        elif kind == "room":
            self.wet = max(0.0, rest[0])
        elif kind == "circuit":
            if self.electronics:
                self.electronics.set(self.electronics.circuit.turned(**rest[0]))
        elif kind == "panic":
            voice.panic()

    def _strings(self, n):
        """n samples at the rate of the strings, [channel, sample]."""
        out, at = np.empty((self.channels, n)), 0
        while at < n:
            while self.queue and self.queue[0][0] <= self.time:
                self._do(heapq.heappop(self.queue)[2])
            size = min(n - at, LONGEST)
            if self.queue:
                size = min(size, max(GRID, self.queue[0][0] - self.time))
            block = self.voice.run(size)
            if isinstance(block, tuple):
                pressure, emf = block
                out[:, at:at + size] = self.electronics.process(emf) if self.electronics else pressure
            else:
                out[:, at:at + size] = block.T
            at += size
            self.time += size
        return out

    def process(self, out, events=()):
        """Fill out [sample, 2]. events: (sample of this block, message)."""
        n = len(out)
        need = self.rate.need(n)
        for offset, message in events:
            self.tell(message, offset * need / n)
        try:
            x = self._strings(need)
            if not np.all(np.isfinite(x)):
                raise FloatingPointError("the strings are not stable")
            x = self.rate.give(x, n)
        except Exception as error:                   # noqa: BLE001  the sound must go on: a new instrument, at rest
            self.faults += 1
            self.failure = f"{type(error).__name__}: {error}"
            articulation = getattr(self.voice, "articulation", None)
            self._fresh()
            for name, value in self.held.items():
                self.voice.control(name, value)
            if articulation:
                self.voice.articulation = articulation
            self.electronics = self.kit.electronics()
            out[:] = 0.0
            return
        x = x * (self.kit.gain * np.linspace(self.reached, self.volume, n))
        self.reached = self.volume
        y = np.repeat(x, 2, 0) if len(x) == 1 else x
        if self.reverb is not None and (self.wet > 0 or self.wet_reached > 0):
            wet = np.zeros((2, n))
            self.reverb.process(np.ascontiguousarray(x.mean(0, keepdims=True)), wet)
            y = y + wet * np.linspace(self.wet_reached, self.wet, n)
            self.wet_reached = self.wet
        self.bent += bend_peaks(y)
        out[:] = y.T

    def busy(self, load):
        """Share of the time that the computation takes: some instruments can then do less."""
        if hasattr(self.voice, "busy"):
            self.voice.busy(load)
            self.dropped = self.voice.dropped

    @property
    def sounding(self):
        return self.voice.sounding


def warm(kit, fs, room=None):
    """Play every way of playing once, without a device: what is compiled at the first call must not be so live."""
    engine, out = Engine(kit, fs, room), np.zeros((256, 2))
    engine.tell(("room", 1.0))
    middle = (kit.lowest + kit.highest) // 2
    for name in kit.articulations or ("",):
        engine.tell(("articulation", name))
        for note in (kit.lowest, middle, middle + 2):
            engine.tell(("on", note, 100))
            for _ in range(6):
                engine.process(out)
        for note in (middle + 2, middle, kit.lowest):
            engine.tell(("off", note))
            engine.process(out)
    for name in kit.controls:
        for value in (1.0, 0.0):
            engine.tell(("control", name, value))
            engine.process(out)
    engine.tell(("bend", 1.0))
    engine.process(out)
    if engine.faults:
        raise RuntimeError(f"this instrument cannot be played live: {engine.failure}")


__all__ = ["Engine", "warm"]
