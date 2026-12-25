"""Reduced modal body: mass-spring-damper modes with collocated force/velocity ports.

Mode data come from a structural estimate (orthotropic plate formula) plus
manually entered modes. No measured impulse response is used (PATENTS.md VS-P05).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np
from scipy.linalg import eigh

AIR_SOUND_SPEED = 343.0
AIR_DENSITY = 1.2


@dataclass(frozen=True)
class ModalBody:
    freq: np.ndarray        # Hz
    q_factor: np.ndarray
    mass: np.ndarray        # kg
    ports: np.ndarray       # [mode, port] participation, port = 2*string + axis
    radiation: np.ndarray   # m^2, pressure at 1 m = rho/(2 pi) sum(R q'' + 2 pi f S q')
    quadrature: np.ndarray | None = None    # m^2, S above: part a quarter period late

    @property
    def velocity_radiation(self):
        """Factor of q' in the radiated pressure."""
        s = np.zeros(len(self.freq)) if self.quadrature is None else self.quadrature
        return 2 * np.pi * self.freq * s

    def discretize(self, fs):
        """Trapezoidal rule with exact pole placement; positive real by design."""
        t = 1.0 / fs
        w = 2 * np.pi * self.freq
        sigma = w / (2 * self.q_factor)
        z = np.exp((-sigma + 1j * np.sqrt(w * w - sigma * sigma)) * t)
        s = 2 / t * (z - 1) / (z + 1)
        r = -2 * s.real * self.mass
        k = np.abs(s) ** 2 * self.mass
        den = self.mass / t + r / 2 + k * t / 4
        num = self.mass / t - r / 2 - k * t / 4
        return num / den, k / den, 0.5 / den

    def admittance(self, f, fs, port_a, port_b):
        """Discrete-time admittance seen by the kernel at frequencies f."""
        cv, cq, cf = self.discretize(fs)
        f = np.atleast_1d(np.asarray(f, dtype=float))
        zi = np.exp(-2j * np.pi * f / fs)[:, None]
        t = 1.0 / fs
        # v = cv v z + (-cq q z) + cf (1+z) F ;  q = t/2 (1+z)/(1-z) v
        with np.errstate(divide="ignore", invalid="ignore"):
            y = cf * (1 + zi) / (1 - cv * zi + cq * zi * (t / 2) * (1 + zi) / (1 - zi))
        return y @ (self.ports[:, port_a] * self.ports[:, port_b])


def radiated(body, f, port):
    """Pressure at 1 m per newton on one port, at frequencies f (continuous-time modes)."""
    w = 2 * np.pi * np.atleast_1d(np.asarray(f, dtype=float))[:, None]
    w0 = 2 * np.pi * body.freq
    velocity = 1j * w * body.ports[:, port] / body.mass / (w0**2 - w**2 + 1j * w * w0 / body.q_factor)
    return AIR_DENSITY / (2 * np.pi) * np.sum(
        velocity * (1j * w * body.radiation + body.velocity_radiation), axis=1)


def _sin_integral(m, size, k):
    """Integral over [0,size] of sin(m pi x/size) exp(-j k (x-size/2))."""
    x, wx = np.polynomial.legendre.leggauss(80)
    x = (x + 1) * size / 2
    return np.sum(wx * size / 2 * np.sin(m * np.pi * x / size)
                  * np.exp(-1j * k * (x - size / 2)))


def guitar_like_body(string_count, spacing=0.0105, max_freq=9000.0):
    """Effective braced spruce plate, plus one air mode.

    Frequencies use wavenumbers shifted by `clamp` to represent partly clamped
    edges; shapes stay sinusoidal (approximation). Values are plausible
    effective parameters, not a measured instrument.
    """
    a, b = 0.30, 0.27                     # effective plate, m (grain, cross)
    d_long, d_cross, d_mix = 92.0, 47.0, 34.0   # N m
    surface_mass = 3.6                    # kg/m^2, braces included
    bridge_mass = 0.070                   # kg, lumped on each mode at the bridge
    clamp = 0.32                          # edge fixity: 0 supported, 0.5 clamped
    x0, y0 = 0.38 * a, 0.5 * b + 0.004    # bridge centre, slightly off axis
    height = 0.011                        # string height above the plate, m
    ys = y0 + (np.arange(string_count) - (string_count - 1) / 2) * spacing
    freq, q, mass, ports, rad = [], [], [], [], []

    # Manually entered air (Helmholtz) mode, as an equivalent piston.
    freq.append(101.0); q.append(22.0); mass.append(0.30)
    row = np.zeros(2 * string_count); row[0::2] = 1.0; row[1::2] = 0.05
    ports.append(row); rad.append(0.030)

    for m in range(1, 40):
        for n in range(1, 40):
            km, kn = m * np.pi / a, n * np.pi / b
            ke, kf = (m + clamp) * np.pi / a, (n + clamp) * np.pi / b
            stiff = d_long * ke**4 + 2 * d_mix * ke**2 * kf**2 + d_cross * kf**4
            phi0 = np.sin(km * x0) * np.sin(kn * y0)
            modal_mass = surface_mass * a * b / 4 + bridge_mass * phi0**2
            f = np.sqrt(stiff * a * b / 4 / modal_mass) / (2 * np.pi)
            if f > max_freq:
                continue
            row = np.zeros(2 * string_count)
            row[0::2] = np.sin(km * x0) * np.sin(kn * ys)
            # In-plane string force acts through the bridge height (rocking).
            row[1::2] = height * np.sin(km * x0) * kn * np.cos(kn * ys)
            k_air = 2 * np.pi * f / AIR_SOUND_SPEED
            wx = _sin_integral(m, a, k_air * np.sin(np.radians(20)))
            wy = _sin_integral(n, b, k_air * np.sin(np.radians(25)))
            weight = wx * wy
            freq.append(f); mass.append(modal_mass); ports.append(row)
            q.append(1.0 / (0.022 + 0.012 * np.sqrt(f / 1000.0)))
            rad.append(np.abs(weight) * (1.0 if weight.real >= 0 else -1.0))
    order = np.argsort(freq)
    return ModalBody(*(np.asarray(x, dtype=float)[order]
                       for x in (freq, q, mass, ports, rad)))


@dataclass(frozen=True)
class Bridge:
    """Bridge of the violin family: a foot part and a top part joined by springs. SI units.

    The top part rocks sideways about the waist (first resonance) and bounces up and down
    (second resonance), after the model of Woodhouse. Its rocking inertia is written as a mass
    at the strings. The feet move with the body.
    """
    mass: float                 # whole bridge
    rocking_stiffness: float    # N m/rad, about the waist
    bouncing_stiffness: float   # N/m
    waist: float                # m, from the waist to the strings
    q_factor: float = 15.0      # of both springs
    mute: float = 0.0           # kg, clamped at the strings
    rocking_share: float = 0.50   # shares of the mass that move at the strings, sideways
    bouncing_share: float = 0.60  # and up and down; the rest moves with the feet

    @classmethod
    def tuned(cls, mass, rocking, bouncing, waist, **kw):
        """From the resonances (Hz) of the bridge with its feet clamped."""
        b = cls(mass, 1.0, 1.0, waist, **kw)
        return replace(b, rocking_stiffness=(2 * np.pi * rocking * waist) ** 2 * b.rocking_mass,
                       bouncing_stiffness=(2 * np.pi * bouncing) ** 2 * b.bouncing_mass)

    @property
    def rocking_mass(self):
        return self.rocking_share * self.mass + self.mute

    @property
    def bouncing_mass(self):
        return self.bouncing_share * self.mass + self.mute

    @property
    def rocking_frequency(self):
        """Hz, feet clamped, no strings."""
        return np.sqrt(self.rocking_stiffness / self.rocking_mass) / (2 * np.pi * self.waist)

    @property
    def bouncing_frequency(self):
        return np.sqrt(self.bouncing_stiffness / self.bouncing_mass) / (2 * np.pi)

    def changed(self, mass=1.0, stiffness=1.0, mute=0.0):
        """The same bridge with its mass and both stiffnesses multiplied, and a mute (kg)."""
        if not (mass > 0 and stiffness > 0 and mute >= 0):
            raise ValueError("bridge mass and stiffness must be > 0, mute >= 0")
        return replace(self, mass=self.mass * mass, mute=self.mute + mute,
                       rocking_stiffness=self.rocking_stiffness * stiffness,
                       bouncing_stiffness=self.bouncing_stiffness * stiffness)


@dataclass(frozen=True)
class BowedBody:
    """What sets apart the bodies of the violin family. SI units.

    A mode moves the two feet of the bridge; the strings act on them through the bridge. Below `plate_from`, modes are entered by hand: (frequency, Q, modal mass, bass
    foot, treble foot, radiation area). Above, they are plate modes.

    The radiation areas and `radiation_trim` are set so that bowed notes have the balance of
    recorded ones (docs/ALGORITHMS.md). The air mode radiates against the body modes: this
    fills the gap above it and removes the sound below it, as the two flows cancel there.
    """
    length: float               # effective plate, along and across the grain
    width: float
    feet: tuple                 # ((x, y) of the bass foot, (x, y) of the treble foot)
    string_height: float        # above the feet
    string_span: float          # from the lowest to the highest string
    arch: float                 # radius of the top of the bridge: each string has its bow angle
    bridge: Bridge
    signature: tuple
    plates: tuple               # (thickness, density, four moduli, is_top)
    plate_from: float           # Hz
    damping_from: float         # Hz, where Q = 32; Q grows as f^0.4 (Bissinger, violins)
    radiation_trim: tuple       # (Hz, dB) points: gain on the radiation of the plate modes
    bar: float = 0.4            # share of motion left to the feet: bass bar, soundpost
    post: float = 0.2


SPRUCE = 420.0, (1100e6, 67e6, 84e6, 230e6)
MAPLE = 650.0, (860e6, 140e6, 170e6, 230e6)

VIOLIN = BowedBody(
    length=0.321, width=0.204, feet=((0.120, 0.087), (0.120, 0.117)),
    string_height=0.033, string_span=0.034, arch=0.042,
    # Resonances, inertia and waist: Woodhouse (euphonics.org, 7.5); mass of his middle bridge.
    bridge=Bridge.tuned(0.0024, 2900.0, 6000.0, 0.019),
    signature=((275.0, 18.0, 0.16, 0.65, 0.10, -0.0200),    # A0, breathing
               (407.0, 35.0, 0.20, 0.60, -0.10, 0.0008),    # CBR, radiates little
               (475.0, 35.0, 0.16, 0.85, 0.10, 0.0100),     # B1-
               (541.0, 35.0, 0.16, 0.90, -0.10, -0.0100)),  # B1+
    plates=((2.9e-3, *SPRUCE, True), (4.0e-3, *MAPLE, False)),
    plate_from=620.0, damping_from=500.0,
    radiation_trim=((620, -6), (1000, -14), (1500, -16), (2000, -8), (2500, -8), (3000, -11), (3700, -2),
                    (4700, 11), (5800, -4), (7500, 2)))

VIOLA = BowedBody(              # violin plates enlarged 1.155 times (body of 410 mm)
    length=0.371, width=0.236, feet=((0.139, 0.101), (0.139, 0.135)),
    string_height=0.038, string_span=0.038, arch=0.048,
    bridge=Bridge.tuned(0.0036, 2300.0, 4700.0, 0.022),
    signature=((221.0, 18.0, 0.20, 0.65, 0.10, -0.0495),    # A0, breathing
               (288.0, 21.0, 0.30, 0.50, 0.15, 0.0300),
               (346.0, 20.0, 0.20, 0.85, 0.10, 0.0440),     # B1-
               (418.0, 30.0, 0.20, 0.90, -0.10, 0.0060),    # B1+
               (483.0, 26.0, 0.25, 0.60, 0.10, -0.0460),
               (725.0, 16.0, 0.18, 0.60, -0.10, 0.0250)),
    plates=((3.1e-3, *SPRUCE, True), (4.3e-3, *MAPLE, False)),
    plate_from=780.0, damping_from=420.0,
    radiation_trim=((800, -10), (1100, -7), (1500, -3), (1900, 0), (2300, 1), (2800, -1), (3400, 15),
                    (4200, 4), (5200, -2), (6500, 2), (8000, 3)))

CELLO = BowedBody(
    length=0.690, width=0.390, feet=((0.258, 0.157), (0.258, 0.232)),
    string_height=0.085, string_span=0.047, arch=0.065,
    bridge=Bridge.tuned(0.019, 1400.0, 2800.0, 0.049),
    signature=((98.0, 18.0, 0.50, 0.55, 0.10, -0.0730),     # A0, breathing
               (144.0, 30.0, 0.60, 0.35, 0.05, -0.1030),     # top plate
               (172.0, 35.0, 0.315, 0.85, 0.00, -0.0100),     # main body mode, the wolf
               (203.0, 30.0, 0.50, 0.50, 0.10, 0.1380),     # A1 and ring mode
               (219.0, 30.0, 0.50, 0.55, -0.10, 0.0600),
               (281.0, 30.0, 0.50, 0.60, -0.10, 0.0020)),
    plates=((4.5e-3, *SPRUCE, True), (5.0e-3, *MAPLE, False)),
    plate_from=320.0, damping_from=200.0,
    radiation_trim=((320, 5), (400, -1), (500, -5), (630, -3), (800, -13), (1000, -1), (1300, -5),
                    (1600, -3), (2000, 4), (2500, 7), (3200, 3), (4200, 5), (6000, 14)))

CONTRABASS = BowedBody(         # a 3/4 bass, 1.05 m strings
    length=1.12, width=0.56, feet=((0.42, 0.223), (0.42, 0.337)),
    string_height=0.155, string_span=0.085, arch=0.090,
    bridge=Bridge.tuned(0.060, 1500.0, 3000.0, 0.090),
    signature=((72.0, 16.0, 2.0, 0.55, 0.10, -1.120),      # A0, breathing
               (101.0, 12.0, 2.0, 0.50, 0.10, -0.660),
               (113.5, 15.0, 1.2, 0.85, 0.00, 0.325),      # T1, top plate and body
               (141.5, 12.0, 1.8, 0.50, 0.10, 0.255),
               (192.0, 11.5, 1.8, 0.55, -0.10, -0.200),
               (238.5, 31.0, 1.5, 0.60, -0.10, 0.155)),
    plates=((6.5e-3, *SPRUCE, True), (6.5e-3, *MAPLE, False)),
    plate_from=270.0, damping_from=140.0,
    radiation_trim=((270, 13), (340, 9), (430, 8), (540, 0), (660, -5), (820, 1), (1000, 4),
                    (1180, 10), (1400, 10), (1700, 8), (2200, 1), (2900, 11), (3800, 14), (5000, 14)))


def violin_like_body(string_count=4, max_freq=9000.0, bridge=None):
    """Published: signature frequencies (Bissinger 2008 averages), plate and bridge
    dimensions (Woodhouse 2005). Modal masses, participations and damping are assumed;
    radiation is set on recordings.
    """
    return _bowed_body(VIOLIN, string_count, max_freq, bridge)


def viola_like_body(string_count=4, max_freq=9000.0, bridge=None):
    """Published: main air and wood resonances near 230, 350 and 440 Hz (Johannsson), spectrum
    peaks 23 to 44 % below the violin's (Patynen and Lokki). The rest is the violin enlarged
    or assumed; radiation is set on recordings.
    """
    return _bowed_body(VIOLA, string_count, max_freq, bridge)


def cello_like_body(string_count=4, max_freq=6000.0, bridge=None):
    """Published: mode frequencies (Bynum and Rossing; Zhang and Woodhouse), bridge
    resonance and foot width (Zhang and Woodhouse), and the conductance at the main mode, about
    0.11 s/kg (Fleischer 2010), which sets its mass. Other masses, plate
    dimensions, participations and damping are assumed; radiation is set on recordings.
    """
    return _bowed_body(CELLO, string_count, max_freq, bridge)


def contrabass_like_body(string_count=4, max_freq=5000.0, bridge=None):
    """Published: air mode near 65 Hz, top plate near 110 Hz, modes near 145 and 240 Hz
    (Askenfelt 1982; Brown 2004). Frequencies are then set on recorded notes, as the radiation
    is. Masses, plate dimensions, participations, bridge resonance and damping are assumed.
    """
    return _bowed_body(CONTRABASS, string_count, max_freq, bridge)


def _bowed_body(spec, string_count, max_freq, bridge=None):
    """Port order: string 0 is the lowest (bass side); axis 0 is normal to the top of the
    bridge at that string, axis 1 along the bowing direction.
    """
    # The entered resonances are those of the instrument with its usual bridge on.
    modes = _body_modes(replace(spec, signature=_without_bridge(spec, max_freq)), max_freq)
    return _on_bridge(spec, modes, bridge or spec.bridge, string_count)


@lru_cache(maxsize=32)
def _without_bridge(spec, max_freq):
    """Signature modes whose frequencies become the entered ones once the bridge is on."""
    count = len(spec.signature)
    wanted = np.array([m[0] for m in spec.signature])
    signature = spec.signature
    for _ in range(4):
        modes = _body_modes(replace(spec, signature=signature), max_freq)
        freq, _, shapes = _coupled(spec, modes, spec.bridge)
        got = freq[np.argmax(np.abs(shapes[:count]) * np.sqrt(modes[2][:count, None]), axis=1)]
        signature = tuple((m[0] * w / g, *m[1:]) for m, w, g in zip(signature, wanted, got))
    return signature


def _body_modes(spec, max_freq):
    """Arrays (freq, Q, mass, bass foot, treble foot, radiation, quadrature)."""
    entered = np.array([(*mode, 0.0) for mode in spec.signature]).T.reshape(7, -1)
    return np.hstack([entered, _plate_modes(replace(spec, signature=()), max_freq)])


@lru_cache(maxsize=32)
def _plate_modes(spec, max_freq):
    a, b, feet = spec.length, spec.width, spec.feet
    rows = []
    trim_at, trim = np.log([f for f, _ in spec.radiation_trim]), [g for _, g in spec.radiation_trim]
    for thick, density, moduli, is_top in spec.plates:
        d1, d2, d3, d4 = (thick**3 * d for d in moduli)
        modal_mass = density * thick * a * b / 4
        for m in range(1, 60):
            for n in range(1, 60):
                km, kn = m * np.pi / a, n * np.pi / b
                stiff = d1 * km**4 + (d2 + d4) * km**2 * kn**2 + d3 * kn**4
                f = np.sqrt(stiff / (density * thick)) / (2 * np.pi)
                if not spec.plate_from < f < max_freq:  # below: the entered modes
                    continue
                at_feet = [np.sin(km * x) * np.sin(kn * y) for x, y in feet]
                bass = spec.bar * at_feet[0] if is_top else 0.0
                treble = spec.post * at_feet[1]    # the back moves through the post
                k_air = 2 * np.pi * f / AIR_SOUND_SPEED
                weight = (_sin_integral(m, a, k_air * np.sin(np.radians(20)))
                          * _sin_integral(n, b, k_air * np.sin(np.radians(25))))
                # The parts of a mode are at different distances from the listener, so its
                # sound keeps a phase. The back faces away: opposite sign, half the level.
                weight *= 10 ** (np.interp(np.log(f), trim_at, trim) / 20)
                weight *= 1.0 if is_top else -0.5
                rows.append((f, 32.0 * (f / spec.damping_from) ** 0.4, modal_mass, bass, treble,
                             weight.real, weight.imag))
    return np.array(rows).T


def _coupled(spec, modes, bridge):
    """Modes of the body with the bridge on: (freq, Q, shapes), of unit modal mass.

    Coordinates: the body modes, then the rocking (rad) and bouncing (m) of the top of the
    bridge relative to its feet. Mass, stiffness and damping matrices are symmetric and
    positive, so the result is passive; only the damping between modes is left out.
    """
    freq, q, mass, bass, treble = modes[:5]
    count, w = len(freq), 2 * np.pi * freq
    lateral, vertical, _ = _bridge_motion(spec, modes, bridge)
    feet = [np.r_[x, 0.0, 0.0] for x in (bass, treble)]
    inertia = np.diag(np.r_[mass, 0.0, 0.0])
    inertia += bridge.rocking_mass * np.outer(lateral, lateral)
    inertia += bridge.bouncing_mass * np.outer(vertical, vertical)
    for x in feet:
        inertia += 0.5 * (1 - bridge.bouncing_share) * bridge.mass * np.outer(x, x)
    springs = np.array([bridge.rocking_stiffness, bridge.bouncing_stiffness])
    resonances = 2 * np.pi * np.array([bridge.rocking_frequency, bridge.bouncing_frequency])
    squared, shapes = eigh(np.diag(np.r_[mass * w**2, springs]), inertia)
    damping = np.r_[mass * w / q, springs / (bridge.q_factor * resonances)]
    new_w = np.sqrt(squared)
    return new_w / (2 * np.pi), new_w / (damping @ shapes**2), shapes


def _bridge_motion(spec, modes, bridge):
    """Motion of the top of the bridge for each coordinate: sideways, up, tilt (rad)."""
    bass, treble = modes[3:5]
    tilt = (bass - treble) / (spec.feet[1][1] - spec.feet[0][1])
    return (np.r_[spec.string_height * tilt, bridge.waist, 0.0],
            np.r_[(bass + treble) / 2, 0.0, 1.0], np.r_[tilt, 1.0, 0.0])


def _on_bridge(spec, modes, bridge, string_count):
    """The body as the strings meet it."""
    freq, q, shapes = _coupled(spec, modes, bridge)
    lateral, vertical, tilt = _bridge_motion(spec, modes, bridge)
    side = np.linspace(-0.5, 0.5, string_count) if string_count > 1 else np.zeros(1)
    side = side * spec.string_span
    slope = np.arcsin(side / spec.arch)
    ports = np.zeros((len(freq), 2 * string_count))
    for i, (x, turn) in enumerate(zip(side, slope)):
        up = vertical - x * tilt
        ports[:, 2 * i] = shapes.T @ (np.cos(turn) * up + np.sin(turn) * lateral)
        ports[:, 2 * i + 1] = shapes.T @ (np.cos(turn) * lateral - np.sin(turn) * up)
    direct = shapes.T @ np.r_[modes[5], 0.0, 0.0]
    late = shapes.T @ np.r_[2 * np.pi * modes[0] * modes[6], 0.0, 0.0]
    heard = freq < 20000.0       # a very stiff bridge puts its own resonances out of reach
    return ModalBody(*(x[heard] for x in (freq, q, np.ones(len(freq)), ports, direct,
                                          late / (2 * np.pi * freq))))


def rigid_body(string_count):
    """Effectively immovable bridge, for isolated-string tests."""
    return ModalBody(np.array([1000.0]), np.array([10.0]), np.array([1e12]),
                     np.ones((1, 2 * string_count)), np.zeros(1))
