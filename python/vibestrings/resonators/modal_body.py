"""Reduced modal body: mass-spring-damper modes with collocated force/velocity ports.

Mode data come from a structural estimate (orthotropic plate formula) plus
manually entered modes, some with published measured values. No impulse response is
converted into modes (PATENTS.md VS-P05).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np
from scipy.linalg import eigh

from .piano_voicing import VOICING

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

    side: np.ndarray | None = None          # m^2, [2, mode]: R and S of half the difference of two microphones

    @property
    def side_factors(self):
        """Factors of q'' and q' in the difference signal; no column when the body is heard in mono."""
        if self.side is None:
            return np.zeros((2, 0))
        return self.side * np.array([np.ones(len(self.freq)), 2 * np.pi * self.freq])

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


def _changed(edits, key, values):
    """The computed values of a mode, or those that were entered by hand for it.

    edits: ((key, values), ...). A mode keeps its key, its number of half waves, when the plate changes.
    """
    for k, mine in edits:
        if k == key:
            return mine
    return values


def _kept(edits, key, inside):
    """An edited mode stays in the body even when the plate would now put it out of range."""
    return inside or any(k == key for k, _ in edits)


def _sin_integral(m, size, k):
    """Integral over [0,size] of sin(m pi x/size) exp(-j k (x-size/2))."""
    x, wx = np.polynomial.legendre.leggauss(80)
    x = (x + 1) * size / 2
    return np.sum(wx * size / 2 * np.sin(m * np.pi * x / size)
                  * np.exp(-1j * k * (x - size / 2)))


# Low modes of a classical guitar: frequency, Q, peak bridge mobility (s/kg), radiation area,
# and whether the mode rocks the bridge about its middle (1) or lifts it (0). Medians of the
# peaks read on about 40 guitars of full size (Mores 2021), rounded.
GUITAR_MODES = (
    (78.0, 16.0, 0.040, 0.000, 0),      # neck; measured from 76 to 90, kept off the low E
    (100.0, 22.0, 0.143, None, 0),      # A0; radiation set below
    (204.0, 15.0, 0.190, 0.035, 0),     # T1, top with back; 184 to 209, kept off the open G
    (229.0, 20.0, 0.070, 0.015, 0),     # T2, top against back
    (255.0, 31.0, 0.120, 0.003, 1),     # cross mode
    (352.0, 26.0, 0.018, 0.008, 0),
    (411.0, 34.0, 0.032, 0.013, 0),     # A1
    (443.0, 32.0, 0.024, -0.013, 0))
# Folk guitar with steel strings. Frequencies: modal analysis of one large flat-top guitar
# (Russell, Penn State). Peaks: main top mode below that of the best factory steel-string
# guitars, 0.012 s/kg times Q (Gore); the others are assumed, and so are Q and radiation areas.
# The gain on the radiation of the plate is set on recorded guitars (docs/ALGORITHMS.md).
FOLK_GUITAR_MODES = (
    (103.0, 22.0, 0.075, None, 0),      # A0
    (188.0, 15.0, 0.110, 0.040, 0),     # top with air
    (231.0, 20.0, 0.035, 0.015, 0),
    (262.0, 30.0, 0.050, 0.003, 1),     # cross mode
    (315.0, 30.0, 0.018, 0.010, 0),
    (385.0, 32.0, 0.015, 0.010, 0),     # back
    (440.0, 32.0, 0.015, -0.010, 0))
GUITAR_ARM = 0.021                      # m, from the middle of the bridge to the measured points


@dataclass(frozen=True)
class GuitarBody:
    """Entered low modes, then the modes of an effective braced plate. SI units.

    Above `plate_from` the plate carries the bridge as a rigid part. Its stiffness, masses and
    damping are assumed values, checked against the band averages of the same guitars
    (docs/ALGORITHMS.md). Radiation areas are assumed too.
    """
    modes: tuple = GUITAR_MODES
    length: float = 0.30            # effective plate, along and across the grain
    width: float = 0.27
    stiffness: tuple = (23.0, 12.0, 8.5)    # N m, along, across, mixed
    surface_mass: float = 2.5       # kg/m^2, braces included
    clamp: float = 0.32             # edge fixity: 0 supported, 0.5 clamped
    bridge_place: tuple = (0.38, 0.5)       # share of the length and width
    bridge_offset: float = 0.004    # m, slightly off axis
    bridge_mass: float = 0.015      # kg, moving at the strings
    bridge_radius: float = 0.035    # m, radius of gyration about its middle
    share: float = 0.42             # motion that the bridge patch and the braces leave
    string_height: float = 0.011    # above the plate
    string_spacing: float = 0.0105
    loss: tuple = (0.016, 0.004)    # loss factor of the plate at 0 Hz, and what each kHz adds
    plate_from: float = 450.0       # Hz
    max_freq: float = 9000.0
    edits: tuple = ()               # (((m, n), (freq, Q, mass, lift, turn, radiation)), ...)
    radiation_trim: tuple = ()      # (Hz, dB) points: gain on the radiation of the plate modes


GUITAR_BODY = GuitarBody()
FOLK_GUITAR_BODY = GuitarBody(modes=FOLK_GUITAR_MODES, bridge_mass=0.025, share=0.34,
                              radiation_trim=((450, 0), (1200, 2), (1850, 8), (2600, 3), (3800, 11), (5500, 9), (9000, 8)))


def guitar_plate_modes(spec):
    """(keys, array [mode, (freq, Q, mass, lift, turn, radiation)]) of the plate alone, before the bridge."""
    a, b = spec.length, spec.width
    d_long, d_cross, d_mix = spec.stiffness
    x0, y0 = spec.bridge_place[0] * a, spec.bridge_place[1] * b + spec.bridge_offset
    modal_mass = spec.surface_mass * a * b / 4
    keys, rows = [], []
    for m in range(1, 60):
        for n in range(1, 60):
            km, kn = m * np.pi / a, n * np.pi / b
            ke, kf = (m + spec.clamp) * np.pi / a, (n + spec.clamp) * np.pi / b
            stiff = d_long * ke**4 + 2 * d_mix * ke**2 * kf**2 + d_cross * kf**4
            f = np.sqrt(stiff / spec.surface_mass) / (2 * np.pi)
            if not _kept(spec.edits, (m, n), spec.plate_from < f < 1.3 * spec.max_freq):
                continue
            k_air = 2 * np.pi * f / AIR_SOUND_SPEED
            wx = _sin_integral(m, a, k_air * np.sin(np.radians(20)))
            wy = _sin_integral(n, b, k_air * np.sin(np.radians(25)))
            weight = wx * wy
            if spec.radiation_trim:
                weight *= 10 ** (np.interp(np.log(f), np.log([p[0] for p in spec.radiation_trim]), [p[1] for p in spec.radiation_trim]) / 20)
            keys.append((m, n))
            rows.append(_changed(spec.edits, (m, n), (
                f, 1 / _plate_loss(spec, f), modal_mass,
                spec.share * (np.sin(km * x0) * np.sin(kn * y0)),
                spec.share * (np.sin(km * x0) * kn * np.cos(kn * y0)),
                np.abs(weight) * (1.0 if weight.real >= 0 else -1.0))))
    return keys, np.array(rows, dtype=float).reshape(-1, 6)


def _plate_loss(spec, f):
    return spec.loss[0] + spec.loss[1] * f / 1000.0


def guitar_body(spec, string_count):
    """The body that `string_count` strings meet."""
    side = (np.arange(string_count) - (string_count - 1) / 2) * spec.string_spacing
    freq, q, peak, area, rocks = (np.array(x) for x in zip(*spec.modes))
    inverse_mass = peak * 2 * np.pi * freq / q
    # Far below the modes, the air that leaves the hole is what the plate pushes: no net flow.
    static = inverse_mass / freq**2
    for air in [i for i, x in enumerate(area) if x is None][:1]:
        area[air] = 0.0
        area[air] = -np.sum(static * area * (rocks == 0)) / static[air]
    lift, tilt = 1.0 - rocks, rocks / GUITAR_ARM

    keys, rows = guitar_plate_modes(spec)
    f, own_q, mass, up, turn, sound = rows.T
    inertia = np.diag(mass) + spec.bridge_mass * (
        np.outer(up, up) + spec.bridge_radius**2 * np.outer(turn, turn))
    squared, shapes = eigh(np.diag(mass * (2 * np.pi * f) ** 2), inertia)
    plate_f, f = f, np.sqrt(squared) / (2 * np.pi)
    loss = _plate_loss(spec, f)
    for i, key in enumerate(keys):
        if any(k == key for k, _ in spec.edits):    # its own loss goes with its share in each new mode
            loss = loss + shapes[i] ** 2 * mass[i] * (1 / own_q[i] - _plate_loss(spec, plate_f[i]))
    loss = np.maximum(loss, 1e-4)
    keep = f < spec.max_freq
    f, shapes, loss = f[keep], shapes[:, keep], loss[keep]

    lift, tilt = np.r_[lift, shapes.T @ up], np.r_[tilt, shapes.T @ turn]
    ports = np.zeros((len(lift), 2 * string_count))
    ports[:, 0::2] = lift[:, None] + tilt[:, None] * side
    ports[:, 1::2] = spec.string_height * tilt[:, None]     # in-plane force acts through the bridge height
    return ModalBody(np.r_[freq, f], np.r_[q, 1 / loss], np.r_[1 / inverse_mass, np.ones(len(f))],
                     ports, np.r_[area, shapes.T @ sound].astype(float))


def guitar_like_body(string_count, spacing=0.0105, max_freq=9000.0, modes=GUITAR_MODES,
                     bridge_mass=0.015, share=0.42):
    """Measured low modes (GUITAR_MODES), then the modes of an effective braced spruce plate.

    bridge_mass: kg, moving at the strings. share: motion that the bridge patch and the braces leave.
    """
    return guitar_body(replace(GUITAR_BODY, string_spacing=spacing, max_freq=max_freq, modes=modes,
                               bridge_mass=bridge_mass, share=share), string_count)


def folk_guitar_like_body(string_count, max_freq=9000.0):
    """Steel-string flat-top guitar: FOLK_GUITAR_MODES, then the plate of the classical guitar with
    a heavier bridge and stiffer braces (assumed)."""
    return guitar_body(replace(FOLK_GUITAR_BODY, max_freq=max_freq), string_count)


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
    rocking_q: float = 3.0      # low: the hill of measured violins and cellos is broad
    bouncing_q: float = 15.0
    mute: float = 0.0           # kg, clamped at the strings
    rocking_share: float = 0.50   # shares of the mass that move at the strings, sideways
    bouncing_share: float = 0.60  # and up and down; the rest moves with the feet
    slope_share: float = 1.0      # of the bouncing that a bow reaches through the slope of the top; 1: a rigid top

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
    damping_from: float         # Hz, where Q = 32; Q grows as f^0.4 (Bissinger, violins), until the loss below takes over
    radiation_trim: tuple       # (Hz, dB) points: gain on the radiation of the plate modes
    bar: float = 0.4            # share of motion left to the feet: bass bar, soundpost
    post: float = 0.16
    max_freq: float = 9000.0    # Hz, highest plate mode
    edits: tuple = ()           # (((plate, m, n), (freq, Q, mass, bass foot, treble foot, R, S)), ...)
    air_to: float = 0.0         # Hz: above max_freq, a few modes go on up to here, one every AIR_SPACING; 0 for none
    high_loss: float = 0.0      # loss factor that each kHz adds to the computed modes: wood and sound damp the high ones more

    def plate_q(self, f):
        return 1 / ((self.damping_from / f) ** 0.4 / 32.0 + self.high_loss * f / 1000.0)


SPRUCE = 420.0, (1100e6, 67e6, 84e6, 230e6)
MAPLE = 650.0, (860e6, 140e6, 170e6, 230e6)

VIOLIN = BowedBody(
    length=0.321, width=0.204, feet=((0.120, 0.087), (0.120, 0.117)),
    string_height=0.033, string_span=0.034, arch=0.042,
    # Resonances, inertia and waist: Woodhouse (euphonics.org, 7.5); mass of his middle bridge.
    bridge=Bridge.tuned(0.0024, 3100.0, 6000.0, 0.019, rocking_q=2.0),
    signature=((275.0, 16.0, 0.23, 0.65, 0.10, -0.0282),    # A0, breathing
               (407.0, 26.0, 0.32, 0.60, -0.10, 0.0008),    # CBR, radiates little
               (475.0, 22.0, 0.100, 0.85, 0.10, 0.0138),    # B1-
               (541.0, 22.0, 0.082, 0.90, -0.10, -0.0097),  # B1+
               (1020.0, 28.0, 0.110, 0.90, -0.10, 0.0024)),
    plates=((2.9e-3, *SPRUCE, True), (4.0e-3, *MAPLE, False)),
    plate_from=620.0, damping_from=500.0,
    radiation_trim=((620, -3), (780, -6), (980, -9), (1240, -11), (1560, -9), (1970, -2), (2480, 3.4), (3120, 5.7), (3940, 8),
                    (4960, 7.5), (6250, 1), (7870, 4), (9920, 14.9), (12500, 14.9)), air_to=14000.0, high_loss=0.005)

VIOLA = BowedBody(              # violin plates enlarged 1.155 times (body of 410 mm)
    length=0.371, width=0.236, feet=((0.139, 0.101), (0.139, 0.135)),
    string_height=0.038, string_span=0.038, arch=0.048,
    bridge=Bridge.tuned(0.0036, 2450.0, 4700.0, 0.022, rocking_q=2.0, slope_share=0.3),
    signature=((221.0, 18.0, 0.20, 0.65, 0.10, -0.0317),    # A0, breathing
               (288.0, 21.0, 0.30, 0.50, 0.15, 0.0054),
               (346.0, 20.0, 0.135, 0.85, 0.10, 0.0275),     # B1-
               (418.0, 22.0, 0.115, 0.90, -0.10, 0.0104),    # B1+
               (483.0, 26.0, 0.25, 0.60, 0.10, -0.0938),
               (725.0, 16.0, 0.18, 0.60, -0.10, 0.0505)),
    plates=((3.1e-3, *SPRUCE, True), (4.3e-3, *MAPLE, False)),
    plate_from=780.0, damping_from=420.0,
    radiation_trim=((780, -10.5), (980, -6.4), (1240, -1.9), (1560, 4.5), (1970, 10.3), (2480, 8.7), (3120, 11.2), (3930, 13.9), (4950, 10.1),
                    (6240, 13.3), (7860, 14.5), (9910, 21.7), (12500, 21.7)), air_to=14000.0, high_loss=0.005)

CELLO = BowedBody(
    length=0.690, width=0.390, feet=((0.258, 0.157), (0.258, 0.232)),
    string_height=0.085, string_span=0.047, arch=0.065,
    bridge=Bridge.tuned(0.019, 1050.0, 2800.0, 0.049, rocking_q=2.5, slope_share=0.3),
    signature=((98.0, 18.0, 0.50, 0.55, 0.10, -0.1116),     # A0, breathing
               (144.0, 30.0, 0.60, 0.35, 0.05, -0.0371),     # top plate
               (172.0, 24.0, 0.250, 0.85, 0.00, -0.0126),     # main body mode, the wolf
               (203.0, 30.0, 0.50, 0.50, 0.10, 0.1374),     # A1 and ring mode
               (219.0, 30.0, 0.50, 0.55, -0.10, 0.0694),
               (281.0, 30.0, 0.22, 0.60, -0.10, 0.0218)),
    plates=((4.5e-3, *SPRUCE, True), (5.0e-3, *MAPLE, False)),
    plate_from=320.0, damping_from=200.0,
    radiation_trim=((320, 6.7), (360, 3.2), (400, 0.5), (450, 0.3), (500, 1.7), (560, 2.6), (630, 0.4), (710, -5.4), (800, -6.7),
                    (900, -2.6), (1000, -0.1), (1130, -1.2), (1300, -0.9), (1500, 5), (1700, 13.7), (1900, 20.3), (2150, 21.4), (2400, 21.3),
                    (2700, 22.9), (3000, 19.6), (3400, 14.6), (3800, 17.2), (4300, 20), (5000, 16.4), (6000, 25), (7000, 30), (8500, 33),
                    (10500, 33), (14000, 33)),
    max_freq=6000.0, air_to=14000.0, high_loss=0.005)

CONTRABASS = BowedBody(         # a 3/4 bass, 1.05 m strings
    length=1.12, width=0.56, feet=((0.42, 0.223), (0.42, 0.337)),
    string_height=0.155, string_span=0.085, arch=0.090,
    bridge=Bridge.tuned(0.060, 900.0, 2000.0, 0.090, rocking_q=2.5),
    signature=((72.0, 16.0, 2.0, 0.55, 0.10, -0.3479),      # A0, breathing
               (101.0, 12.0, 2.0, 0.50, 0.10, -0.4366),
               (113.5, 15.0, 1.2, 0.85, 0.00, 0.2043),      # T1, top plate and body
               (141.5, 12.0, 1.8, 0.50, 0.10, 0.1736),
               (192.0, 11.5, 1.8, 0.55, -0.10, -0.1826),
               (238.5, 31.0, 1.5, 0.60, -0.10, 0.0458)),
    plates=((6.5e-3, *SPRUCE, True), (6.5e-3, *MAPLE, False)),
    plate_from=270.0, damping_from=140.0,
    radiation_trim=((270, 5.2), (340, -1.4), (430, -10.4), (540, -18.9), (680, -19.9), (860, -18.2), (1080, -12.3), (1360, -5.2), (1710, -0.2),
                    (2160, 4.2), (2720, 5), (3430, 6), (4320, 13.6), (5440, 25.6), (6860, 36.6), (8640, 36.6), (10890, 30.6), (12500, 30.6)),
    max_freq=5000.0, air_to=14000.0, high_loss=0.005)


def violin_like_body(string_count=4, max_freq=9000.0, bridge=None):
    """Published: signature frequencies (Bissinger 2008 averages), plate and bridge
    dimensions (Woodhouse 2005). Modal masses, damping and bridge rocking follow the
    bridge mobility of three violins; participations are assumed; radiation is set on recordings.
    """
    return bowed_body(replace(VIOLIN, max_freq=max_freq), string_count, bridge)


def viola_like_body(string_count=4, max_freq=9000.0, bridge=None):
    """Published: main air and wood resonances near 230, 350 and 440 Hz (Johannsson), spectrum
    peaks 23 to 44 % below the violin's (Patynen and Lokki). The rest is the violin enlarged
    or assumed; radiation is set on recordings.
    """
    return bowed_body(replace(VIOLA, max_freq=max_freq), string_count, bridge)


def cello_like_body(string_count=4, max_freq=6000.0, bridge=None):
    """Published: mode frequencies (Bynum and Rossing; Zhang and Woodhouse), bridge
    resonance and foot width (Zhang and Woodhouse), and the conductance at the main mode, about
    0.11 s/kg (Fleischer 2010), which sets its mass. Other masses, plate
    dimensions, participations and damping are assumed; radiation is set on recordings.
    """
    return bowed_body(replace(CELLO, max_freq=max_freq), string_count, bridge)


def contrabass_like_body(string_count=4, max_freq=5000.0, bridge=None):
    """Published: air mode near 65 Hz, top plate near 110 Hz, modes near 145 and 240 Hz
    (Askenfelt 1982; Brown 2004). Frequencies are then set on recorded notes, as the radiation
    is. Masses, plate dimensions, participations, bridge resonance and damping are assumed.
    """
    return bowed_body(replace(CONTRABASS, max_freq=max_freq), string_count, bridge)


def bowed_body(spec, string_count, bridge=None):
    """Port order: string 0 is the lowest (bass side); axis 0 is normal to the top of the
    bridge at that string, axis 1 along the bowing direction.
    """
    # The entered resonances are those of the instrument with its usual bridge on.
    modes = _body_modes(replace(spec, signature=_without_bridge(spec)))
    return _on_bridge(spec, modes, bridge or spec.bridge, string_count)


@lru_cache(maxsize=32)
def _without_bridge(spec):
    """Signature modes whose frequencies become the entered ones once the bridge is on."""
    count = len(spec.signature)
    wanted = np.array([m[0] for m in spec.signature])
    signature = spec.signature
    for _ in range(4):
        modes = _body_modes(replace(spec, signature=signature))
        freq, _, shapes = _coupled(spec, modes, spec.bridge)
        got = freq[np.argmax(np.abs(shapes[:count]) * np.sqrt(modes[2][:count, None]), axis=1)]
        signature = tuple((m[0] * w / g, *m[1:]) for m, w, g in zip(signature, wanted, got))
    return signature


def _body_modes(spec):
    """Arrays (freq, Q, mass, bass foot, treble foot, radiation, quadrature)."""
    entered = np.array([(*mode, 0.0) for mode in spec.signature]).T.reshape(7, -1)
    return np.hstack([entered, bowed_plate_modes(replace(spec, signature=()))[1].T])


AIR_SPACING = 60.0      # Hz. The modes are already some 100 Hz wide there: more of them would cost and not be heard


@lru_cache(maxsize=32)
def bowed_plate_modes(spec):
    """(keys, array [mode, (freq, Q, mass, bass foot, treble foot, R, S)]) of the plates, before the bridge."""
    a, b, feet = spec.length, spec.width, spec.feet
    keys, rows = [], []
    trim_at, trim = np.log([f for f, _ in spec.radiation_trim]), [g for _, g in spec.radiation_trim]
    for plate, (thick, density, moduli, is_top) in enumerate(spec.plates):
        d1, d2, d3, d4 = (thick**3 * d for d in moduli)
        modal_mass = density * thick * a * b / 4
        for m in range(1, 60):
            for n in range(1, 60):
                km, kn = m * np.pi / a, n * np.pi / b
                stiff = d1 * km**4 + (d2 + d4) * km**2 * kn**2 + d3 * kn**4
                f = np.sqrt(stiff / (density * thick)) / (2 * np.pi)
                key = plate, m, n
                if not _kept(spec.edits, key, spec.plate_from < f < max(spec.max_freq, spec.air_to)):  # below: the entered modes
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
                keys.append(key)
                rows.append(_changed(spec.edits, key, (
                    f, spec.plate_q(f), modal_mass, bass, treble,
                    weight.real, weight.imag)))
    edited = {key for key, _ in spec.edits}
    high = sorted((i for i, key in enumerate(keys) if rows[i][0] >= spec.max_freq and key not in edited), key=lambda i: rows[i][0])
    if high:
        step = max(1, round(len(high) * AIR_SPACING / (spec.air_to - spec.max_freq)))
        left = set(high) - set(high[step // 2::step])
        keys, rows = ([x for i, x in enumerate(those) if i not in left] for those in (keys, rows))
    return keys, np.array(rows, dtype=float).reshape(-1, 7)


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
    damping = np.r_[mass * w / q, springs / (np.array([bridge.rocking_q, bridge.bouncing_q]) * resonances)]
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
        up[-1] *= bridge.slope_share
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


# Neck and body of solid instruments: bending of the whole as a beam hinged at the bridge and
# free at the head. Frequencies after Fleischer, 2001 for a guitar and 1999 for basses, rounded; the
# last mode of each, the sizes and all Q are assumed. Then the highest conductance along the
# neck, s/kg: 0.03 is the highest one of the basses; guitars are published from 0.013 (nut, Fleischer) to
# 0.1 (one fret, Pate et al.), and the same value is taken.
SOLID_Q = 35.0


@dataclass(frozen=True)
class SolidBody:
    modes: tuple               # (frequency, Q) of the bending modes, lowest first
    conductance: float         # s/kg, highest one along the neck
    length: float              # m, of the beam
    bridge: float = 0.06       # conductance of the bridge against that one: 1.8e-3 s/kg (Pate et al.)
    side: float = 0.4          # motion along the plate against across, assumed


SOLID = {"guitar": SolidBody(tuple((f, SOLID_Q) for f in (58.0, 195.0, 432.0, 700.0)), 0.03, 0.81),
         "bass": SolidBody(tuple((f, SOLID_Q) for f in (42.0, 140.0, 285.0, 440.0)), 0.03, 1.08)}


def solid_body(spec, lengths):
    """Neck and body that take energy from the strings and radiate nothing.

    spec: `SolidBody`, or its name in SOLID. lengths: sounding length of each string (m). The neck
    moves where the string is stopped, so some notes die faster ("dead spots"). Both ends of the string
    are lumped at the bridge.
    """
    spec = SOLID[spec] if isinstance(spec, str) else spec
    freq, q = np.array(spec.modes).T
    roots = (np.arange(1, len(freq) + 1) + 0.25) * np.pi       # tan = tanh: hinged, then free

    def shape(x):
        k = roots * x / spec.length
        return np.sin(k) + np.sin(roots) / np.sinh(roots) * np.sinh(k)

    frets = 0.8 * spec.length * 2.0 ** (-np.arange(0, 20, 0.25) / 12)
    highest = np.max([shape(x) ** 2 for x in frets], axis=0)
    ports = np.zeros((len(freq), 2 * len(lengths)))
    for i, length in enumerate(lengths):
        ports[:, 2 * i] = np.sqrt(shape(length) ** 2 / highest + spec.bridge)
        ports[:, 2 * i + 1] = spec.side * ports[:, 2 * i]
    mass = q / (2 * np.pi * freq * spec.conductance)
    return ModalBody(freq, q, mass, ports, np.zeros(len(freq)))


# Piano soundboard. Published: number of modes per hertz and their loss (Ege, Boutillon and
# Rebillat, upright of 1.39 x 0.91 m), 1.1 kHz as the frequency above which the waves run
# between the ribs, and the place of five strings on the bridges of a Steinway D
# (Chabassier, Chaigne and Joly). The mobility at the bridge follows the decay of recorded
# notes, and `PIANO_TRIM` their balance (docs/ALGORITHMS.md).
PIANO_BRIDGE = ((1, 7, 16, 33, 53, 71, 88),                      # keys
                (0.44, 0.47, 0.59, 0.54, 0.88, 1.16, 1.27),      # m, across, then along the case
                (1.75, 1.63, 1.26, 0.83, 0.23, 0.05, 0.03))
PIANO_LOSS = ((0, 60, 200, 1200, 1500, 2000, 9000), (0.045, 0.040, 0.023, 0.021, 0.028, 0.020, 0.020))
PIANO_TRIM = ((50, -21), (65, -13), (80, -7), (100, -4), (130, -5), (165, -8), (210, -7), (270, -6),
              (350, -7), (450, -4), (600, 0), (800, 3), (1000, -2), (1250, -18), (1600, -14),
              (2000, -13), (2500, -16), (3200, -22), (4200, -28), (5500, -34), (8000, -40))
PIANO_MOBILITY = ((60, 1.2e-3), (150, 1.0e-3), (300, 6e-4), (600, 3e-4), (1160, 1.2e-4),
                  (2000, 1e-4))     # Hz, s/kg
# The board narrows towards the treble, where it cannot follow low frequencies: key, Hz. Set on the
# attack of recorded notes, whose low thump almost vanishes in the treble.
PIANO_NARROW = ((28, 40, 52, 64, 70, 76, 88), (70, 200, 380, 520, 900, 2200, 3500))
PIANO_TREBLE = ((46, 58, 66, 74, 82), (2, 13, 21, 30, 22))        # key, dB: level of recorded high notes
# The bridge moves more easily where the board is narrow, less on the bass bridge: key, factor on the mobility. Set on the first
# quarter of a second of recorded notes, whose partials fall two to four times faster from A4 up than with one mobility for all.
PIANO_EASE = ((1, 20, 30, 37, 49, 61, 73, 88), (0.8, 0.8, 1.0, 1.6, 2.8, 4.5, 6.0, 6.0))
RIB_CUTOFF = 1160.0          # Hz


# Two microphones above the board, m, in the axes of the plate (across, along, up): assumed.
PIANO_MICROPHONES = ((0.40, 0.45, 0.35), (0.95, 0.75, 0.35))
PIANO_BOARD = (1.30, 1.50)   # m, plate with the area of the board


@dataclass(frozen=True)
class Soundboard:
    """Piano soundboard. Curves are ((Hz, value), ...) points."""
    width: float = PIANO_BOARD[0]      # m; the bridges keep their relative place on the board
    length: float = PIANO_BOARD[1]
    wave: float = 1.39 * 0.91 / (2 * 0.0513)     # m^2/s, sqrt(D / mass per area)
    mobility: tuple = PIANO_MOBILITY   # Hz, s/kg
    loss: tuple = tuple(zip(*PIANO_LOSS))        # Hz, loss factor
    trim: tuple = PIANO_TRIM           # Hz, dB
    microphones: tuple = PIANO_MICROPHONES
    max_freq: float = 8000.0
    # Keys: ("board", m, n) or ("ribs", space, n). Values: freq, Q, mass, radiation (m^2, middle signal)
    edits: tuple = ()


def _clamped(m, u):
    """Shape of bending mode m of a beam clamped at both ends, u from 0 to 1. Mean square 1."""
    k = (m + 0.5) * np.pi
    even = -1.0 if m % 2 else 1.0
    return np.sin(k * u) - np.cos(k * u) + np.exp(-k * u) - even * np.exp(-k * (1 - u))


def _heard(motion, distance, f):
    """Sum of the motion seen from each microphone, times exp(-j k (r - nearest)) / r. Complex, m^2."""
    k = 2 * np.pi * f / AIR_SOUND_SPEED
    nearest = min(np.min(r) for r in distance)
    return np.array([np.sum(motion * np.exp(-1j * k * (r - nearest)) / r) for r in distance])


def piano_like_body(keys, mobility=PIANO_MOBILITY, max_freq=8000.0, trim=PIANO_TRIM):
    return piano_body(Soundboard(mobility=mobility, max_freq=max_freq, trim=trim), keys)


def piano_body(spec, keys):
    return _piano_body(spec, tuple(keys))[1]


def unvoiced_piano_body(spec, keys):
    """(mode keys, body) before `piano_voicing.py`: only for the tool that writes it."""
    return _piano_body(spec, tuple(keys), False)


@lru_cache(maxsize=8)
def _piano_body(spec, keys, voiced=True):
    """(mode keys, body). Soundboard under the strings of `keys` (1 to 88, one entry per string).

    Below 1160 Hz, the modes of a clamped plate with the mean mobility (s/kg) wanted at the
    bridge. Above, each space between two ribs has its own modes, felt by the strings near it.
    Only the motion perpendicular to the board is coupled.
    """
    a, b = spec.width, spec.length
    keys = np.asarray(keys, dtype=float)
    x = 0.05 + 0.85 * np.interp(keys, PIANO_BRIDGE[0], PIANO_BRIDGE[1]) * (a / PIANO_BOARD[0])
    y = 0.05 + 0.74 * np.interp(keys, PIANO_BRIDGE[0], PIANO_BRIDGE[2]) * (b / PIANO_BOARD[1])
    edge = 1.0 - np.exp(-(y / 0.16) ** 2)       # a clamped edge holds the end of the treble bridge
    narrow = np.interp(keys, *PIANO_NARROW)
    names, rows, shape = [], [], []
    grid = 48
    gx, gy = (np.arange(grid) + 0.5) * a / grid, (np.arange(grid) + 0.5) * b / grid
    distance = [np.sqrt((gx[:, None] - mx) ** 2 + (gy[None, :] - my) ** 2 + mz**2) for mx, my, mz in spec.microphones]
    for m in range(1, 40):
        for n in range(1, 40):
            f = np.pi / 2 * spec.wave * (((m + 0.45) / a) ** 2 + ((n + 0.45) / b) ** 2)
            if not _kept(spec.edits, ("board", m, n), f <= RIB_CUTOFF):
                continue
            names.append(("board", m, n))
            f = _changed(spec.edits, names[-1], (f,))[0]
            motion = np.outer(_clamped(m, gx / a), _clamped(n, gy / b)) * (a / grid) * (b / grid)
            rows.append((f, _heard(motion, distance, f)))
            shape.append(_clamped(m, x / a) * _clamped(n, y / b) / (1 + (narrow / f) ** 4))
    density = len(rows) / RIB_CUTOFF
    wanted = np.log([p[0] for p in spec.mobility]), np.log([p[1] for p in spec.mobility])

    def mean_mobility(f):
        return np.exp(np.interp(np.log(f), *wanted))

    mass = [density / (4 * mean_mobility(f)) for f, _ in rows]
    # Between the ribs: cut-off, then f = cut-off + 11.7 n^2 (one mode per 250 Hz at 2.5 kHz).
    spaces = 12
    span = 0.8                                  # m, length of a space that moves
    along = np.linspace(-span / 2, span / 2, 200)
    window = np.cos(np.pi * along / span)
    centre = np.linspace(1, 88, spaces)
    width = centre[1] - centre[0]
    rng = np.random.default_rng(88)
    for i, c in enumerate(centre):
        near = np.exp(-0.5 * ((keys - c) / (0.75 * width)) ** 2) * np.sqrt(edge)
        treble = 10 ** (np.interp(c, *PIANO_TREBLE) / 20)    # level of recorded high notes
        middle = (0.05 + 0.85 * np.interp(c, PIANO_BRIDGE[0], PIANO_BRIDGE[1]),
                  0.05 + 0.74 * np.interp(c, PIANO_BRIDGE[0], PIANO_BRIDGE[2]))
        middle = middle[0] * (a / PIANO_BOARD[0]), middle[1] * (b / PIANO_BOARD[1])
        reach = [np.sqrt((middle[0] + 0.7 * along - mx) ** 2 + (middle[1] + 0.7 * along - my) ** 2 + mz**2)
                 for mx, my, mz in spec.microphones]
        cutoff = RIB_CUTOFF * rng.uniform(0.97, 1.12)       # ribs are not evenly spaced
        for n in range(1, 40):
            f = cutoff + 11.7 * (n - 0.5 + rng.uniform(-0.2, 0.2)) ** 2
            if f > spec.max_freq:
                break
            names.append(("ribs", i, n))
            f = _changed(spec.edits, names[-1], (f,))[0]
            step = 2 * np.sqrt(11.7 * max(0.0, f - cutoff) + 30.0**2)
            overlap = 0.75 * np.sqrt(np.pi)                 # sum of near^2 over the spaces
            # Half waves along the space between the ribs, which crosses the bridge.
            motion = np.sin((n + 0.5) * np.pi * along / span + rng.uniform(0, np.pi)) * window
            strength = 0.10 * treble * np.sqrt(1000.0 / f) * rng.choice((-1.0, 1.0))
            rows.append((f, strength * _heard(motion / np.sqrt(np.sum(motion**2)), reach, f)))
            shape.append(near / (1 + (narrow / f) ** 4))
            mass.append(overlap / (4 * mean_mobility(f) * step))
    freq = np.array([f for f, _ in rows])
    gain = 10 ** (np.interp(np.log(freq), np.log([p[0] for p in spec.trim]), [p[1] for p in spec.trim]) / 20)
    left, right = np.array([w for _, w in rows]).T * gain
    if voiced:
        # The same tone from key to key, as on a real piano: see tools/voice_piano.py. Modes that a larger board adds keep their own.
        more = np.array([VOICING.get(name, (0.0, 0.0, 0.0, 0.0)) for name in names]) * ((np.abs(left) + np.abs(right)) / 2)[:, None]
        left, right = left + more[:, 0] + 1j * more[:, 1], right + more[:, 2] + 1j * more[:, 3]
    ports = np.zeros((len(freq), 2 * len(keys)))
    ports[:, 0::2] = np.array(shape) * np.sqrt(np.interp(keys, *PIANO_EASE))
    q, mass = 1 / np.interp(freq, *zip(*spec.loss)), np.array(mass)
    for i, name in enumerate(names):
        for key, (_, own_q, own_mass, radiation) in spec.edits:
            if key == name:
                scale = radiation / max(abs(left[i] + right[i]) / 2, 1e-30)
                q[i], mass[i], left[i], right[i] = own_q, own_mass, left[i] * scale, right[i] * scale
    middle, side = 0.5 * (left + right), 0.5 * (left - right)
    return names, ModalBody(freq, q, mass, ports, middle.real, -middle.imag, np.array([side.real, -side.imag]))


def piano_board_modes(spec):
    """(keys, array [mode, (freq, Q, mass, radiation)]) of the board; no string is needed."""
    names, body = _piano_body(spec, (40,))
    return names, np.array([body.freq, body.q_factor, body.mass, np.hypot(body.radiation, body.quadrature)]).T
