"""First-order microphones, the usual stereo arrays, and spot microphones.

Derived from VibeReverb (src/spatial/MicArray.h; GPL v3), without its surround and binaural parts, and with
spot microphones added. Pattern g(theta) = p + (1 - p) cos(theta): 1 omni, 0.5 cardioid, 0 figure-8.
Rear lobes keep their negative sign. See scene.py for the coordinates.

Every microphone goes to the left and right outputs with two gains, `mix`. That is all the decoding there is: an array only
says where its microphones are and what their gains are.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

PATTERNS = {"omni": 1.0, "cardioid": 0.5, "hypercardioid": 0.25, "figure_8": 0.0}
CENTRE = (np.sqrt(0.5), np.sqrt(0.5))


@dataclass(frozen=True)
class Microphone:
    position: tuple
    axis: tuple             # unit vector
    pattern: float = 0.5
    mix: tuple = CENTRE     # gains to the left and right outputs, signed
    delay: float = 0.0      # s, added at the mixing desk
    name: str = ""

    def gain(self, direction):
        """Gain for sound coming from `direction` (unit vectors, last axis xyz)."""
        return self.pattern + (1 - self.pattern) * np.dot(direction, self.axis)

    @property
    def diffuse_energy(self):
        return self.pattern ** 2 + (1 - self.pattern) ** 2 / 3


def heading(degrees, tilt=0.0):
    """Unit vector: 0 faces the stage, positive turns to the right; a negative tilt looks down."""
    a, b = np.radians(degrees), np.radians(tilt)
    return np.array([np.sin(a) * np.cos(b), -np.cos(a) * np.cos(b), np.sin(b)])


def pan_gains(pan):
    """Constant power: -1 left, 0 centre (-3 dB on each side), 1 right."""
    if abs(pan) == 1:
        return (1.0, 0.0) if pan < 0 else (0.0, 1.0)
    a = (pan + 1) * np.pi / 4
    return float(np.cos(a)), float(np.sin(a))


@dataclass(frozen=True)
class Shape:
    """What makes a stereo array. Lengths in m, angle in degrees between the axes of the left and right microphones."""
    spacing: float
    angle: float
    pattern: float
    forward: float = 0.0     # Decca tree: the centre microphone, in front of the two others


ARRAYS = {
    "AB": Shape(0.60, 0.0, 1.0),
    "XY": Shape(0.0, 90.0, 0.5),
    "ORTF": Shape(0.17, 110.0, 0.5),
    "NOS": Shape(0.30, 90.0, 0.5),
    "Blumlein": Shape(0.0, 90.0, 0.0),
    "Decca tree": Shape(2.0, 0.0, 1.0, 1.5),
    "Mid-Side": Shape(0.0, 0.0, 0.5),    # the pattern of the middle one; the other is a figure-8 that faces left
}
SIDE_BY_SIDE = ("AB", "XY", "ORTF", "NOS", "Blumlein")


def members(kind):
    """Names of the microphones of an array, in order."""
    return {"Decca tree": ("Left", "Right", "Centre"), "Mid-Side": ("Mid", "Side")}.get(kind, ("Left", "Right"))


def usual_pans(kind):
    return {"Decca tree": (-1.0, 1.0, 0.0), "Mid-Side": (0.0, 0.0)}.get(kind, (-1.0, 1.0))


@dataclass(frozen=True)
class Channel:
    """One channel of the mixing desk."""
    gain_db: float = 0.0
    pan: float = 0.0
    delay: float = 0.0       # s
    on: bool = True

    @property
    def gains(self):
        return tuple(10 ** (self.gain_db / 20) * g for g in pan_gains(self.pan))


@dataclass(frozen=True)
class Spot:
    name: str
    position: tuple          # as `Setup.position`
    yaw: float = 0.0
    tilt: float = 0.0
    pattern: float = 0.5
    channel: Channel = Channel()
    inverted: bool = False


@dataclass(frozen=True)
class Setup:
    """Microphones around a conductor. Positions in m: to the right of the conductor, behind them (towards the hall), above the floor."""
    kind: str = "ORTF"
    position: tuple = (0.0, 3.0, 3.0)
    yaw: float = 0.0
    tilt: float = 0.0
    shape: Shape = ARRAYS["ORTF"]
    gain_db: float = 0.0     # of the whole array
    width: float = 1.0       # Mid-Side: gain of the side signal
    channels: tuple = ()     # `Channel` of each microphone of the array; empty: the usual ones
    spots: tuple = field(default=())

    def microphones(self, conductor=(0.0, 0.0)):
        """Those that are on, in the axes of the room."""
        base = np.array([*conductor, 0.0])
        return (*self._array(base), *(self._spot(s, base) for s in self.spots if s.channel.on))

    def _array(self, base):
        front, right, s = heading(self.yaw, self.tilt), heading(self.yaw + 90), self.shape
        centre, half = base + self.position, np.radians(s.angle / 2)
        names, level = members(self.kind), 10 ** (self.gain_db / 20)
        if self.kind == "Mid-Side":
            places, axes, patterns = [centre, centre], [front, -right], [s.pattern, 0.0]
        else:
            places = [centre + k * s.spacing / 2 * right for k in (-1, 1)]
            axes = [np.cos(half) * front + k * np.sin(half) * right for k in (-1, 1)]
            patterns = [s.pattern] * 3
            if self.kind == "Decca tree":
                places.append(centre + s.forward * front)
                axes.append(front)
        channels = self.channels or tuple(Channel(pan=p) for p in usual_pans(self.kind))
        out = []
        for k, (name, place, axis, pattern, channel) in enumerate(zip(names, places, axes, patterns, channels)):
            gains = np.array(channel.gains) * level
            if self.kind == "Mid-Side" and k == 1:      # left = (M + width S) / sqrt 2, right = (M - width S) / sqrt 2
                gains = 10 ** (channel.gain_db / 20) * level * self.width * np.array([CENTRE[0], -CENTRE[1]])
            if channel.on:
                out.append(Microphone(tuple(place), tuple(axis), pattern, tuple(gains), channel.delay, name))
        return out

    @staticmethod
    def _spot(s, base):
        sign = -1.0 if s.inverted else 1.0
        return Microphone(tuple(base + s.position), tuple(heading(s.yaw, s.tilt)), s.pattern, tuple(sign * g for g in s.channel.gains),
                          s.channel.delay, s.name)


def stereo_array(position, kind="ORTF", yaw=0.0):
    """The microphones of an array of the usual shape, centred on `position`."""
    return Setup(kind, tuple(position), yaw, shape=ARRAYS[kind]).microphones()


def diffuse_coherence(a, b, f, speed):
    """Coherence of two microphones in a diffuse field at frequency f (Cook et al. 1955).

    Exact for coincident microphones and for spaced omnis; the product of the two
    factors is an approximation for spaced directional ones.
    """
    together = a.pattern * b.pattern + (1 - a.pattern) * (1 - b.pattern) * np.dot(a.axis, b.axis) / 3
    distance = np.linalg.norm(np.subtract(a.position, b.position))
    return together / np.sqrt(a.diffuse_energy * b.diffuse_energy) * np.sinc(2 * f * distance / speed)


def diffuse_outputs(microphones, f, speed):
    """2 x 2 matrix: energies of the left and right outputs, and what they share, in a diffuse field of energy 1.

    The phase between two microphones that have different delays turns with frequency; its mean from 0 to f is used.
    """
    out = np.zeros((2, 2))
    for a in microphones:
        for b in microphones:
            shared = (np.sqrt(a.diffuse_energy * b.diffuse_energy) * diffuse_coherence(a, b, f, speed)
                      * np.sinc(2 * f * (a.delay - b.delay)))
            out += shared * np.outer(a.mix, b.mix)
    return out
