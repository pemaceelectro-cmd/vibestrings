"""Reduced modal body: mass-spring-damper modes with collocated force/velocity ports.

Mode data come from a structural estimate (orthotropic plate formula) plus
manually entered modes. No measured impulse response is used (PATENTS.md VS-P05).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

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
class BowedBody:
    """What sets apart the bodies of the violin family. SI units.

    A mode moves the two feet of the bridge; the strings act on them through a rocking
    bridge. Below `plate_from`, modes are entered by hand: (frequency, Q, modal mass, bass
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
    bridge_hill: float          # Hz, rocking resonance of the bridge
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
    string_height=0.033, string_span=0.034, bridge_hill=2400.0,
    signature=((275.0, 18.0, 0.16, 0.65, 0.10, -0.0200),    # A0, breathing
               (407.0, 35.0, 0.20, 0.60, -0.10, 0.0008),    # CBR, radiates little
               (475.0, 35.0, 0.16, 0.85, 0.10, 0.0100),     # B1-
               (541.0, 35.0, 0.16, 0.90, -0.10, -0.0100)),  # B1+
    plates=((2.9e-3, *SPRUCE, True), (4.0e-3, *MAPLE, False)),
    plate_from=620.0, damping_from=500.0,
    radiation_trim=((620, -2), (1000, -14), (1500, -14), (2200, -3), (3200, 1), (4500, 6),
                    (7000, 0)))

VIOLA = BowedBody(              # violin plates enlarged 1.155 times (body of 410 mm)
    length=0.371, width=0.236, feet=((0.139, 0.101), (0.139, 0.135)),
    string_height=0.038, string_span=0.038, bridge_hill=1900.0,
    signature=((221.0, 18.0, 0.20, 0.65, 0.10, -0.0495),    # A0, breathing
               (288.0, 21.0, 0.30, 0.50, 0.15, 0.0300),
               (346.0, 20.0, 0.20, 0.85, 0.10, 0.0440),     # B1-
               (418.0, 30.0, 0.20, 0.90, -0.10, 0.0060),    # B1+
               (483.0, 26.0, 0.25, 0.60, 0.10, -0.0460),
               (725.0, 16.0, 0.18, 0.60, -0.10, 0.0250)),
    plates=((3.1e-3, *SPRUCE, True), (4.3e-3, *MAPLE, False)),
    plate_from=780.0, damping_from=420.0,
    radiation_trim=((800, -7), (1100, -8), (1500, -4), (2000, 6), (2500, -2), (3000, 17),
                    (3400, 24), (4000, 13), (4800, 4), (6000, 9), (8000, 10)))

CELLO = BowedBody(
    length=0.690, width=0.390, feet=((0.258, 0.157), (0.258, 0.232)),
    string_height=0.085, string_span=0.047, bridge_hill=1350.0,
    signature=((98.0, 18.0, 0.50, 0.55, 0.10, -0.0730),     # A0, breathing
               (144.0, 30.0, 0.60, 0.35, 0.05, -0.1030),     # top plate
               (172.0, 35.0, 0.27, 0.85, 0.00, -0.0100),     # main body mode, the wolf
               (203.0, 30.0, 0.50, 0.50, 0.10, 0.1380),     # A1 and ring mode
               (219.0, 30.0, 0.50, 0.55, -0.10, 0.0600),
               (281.0, 30.0, 0.50, 0.60, -0.10, 0.0020)),
    plates=((4.5e-3, *SPRUCE, True), (5.0e-3, *MAPLE, False)),
    plate_from=320.0, damping_from=200.0,
    radiation_trim=((320, 5), (400, 1), (500, -7), (630, -9), (800, -11), (1000, 0), (1300, -9),
                    (1600, 2), (2000, 13), (2500, 7), (3200, 4), (4200, 9), (6000, 12)))

CONTRABASS = BowedBody(         # a 3/4 bass, 1.05 m strings
    length=1.12, width=0.56, feet=((0.42, 0.223), (0.42, 0.337)),
    string_height=0.155, string_span=0.085, bridge_hill=1000.0,
    signature=((72.0, 16.0, 2.0, 0.55, 0.10, -1.120),      # A0, breathing
               (101.0, 12.0, 2.0, 0.50, 0.10, -0.660),
               (113.5, 15.0, 1.2, 0.85, 0.00, 0.325),      # T1, top plate and body
               (141.5, 12.0, 1.8, 0.50, 0.10, 0.255),
               (192.0, 11.5, 1.8, 0.55, -0.10, -0.200),
               (238.5, 31.0, 1.5, 0.60, -0.10, 0.155)),
    plates=((6.5e-3, *SPRUCE, True), (6.5e-3, *MAPLE, False)),
    plate_from=270.0, damping_from=140.0,
    radiation_trim=((270, 7), (340, 9), (430, 9), (540, -5), (660, -9), (820, -3), (1000, -6),
                    (1180, 11), (1400, 13), (1700, 4), (2200, -6), (2900, -3), (3800, -4),
                    (5000, -2)))


def violin_like_body(string_count=4, max_freq=9000.0):
    """Published: signature frequencies (Bissinger 2008 averages), plate and bridge
    dimensions (Woodhouse 2005). Modal masses, participations and damping are assumed;
    radiation is set on recordings.
    """
    return _bowed_body(VIOLIN, string_count, max_freq)


def viola_like_body(string_count=4, max_freq=9000.0):
    """Published: main air and wood resonances near 230, 350 and 440 Hz (Johannsson), spectrum
    peaks 23 to 44 % below the violin's (Patynen and Lokki). The rest is the violin enlarged
    or assumed; radiation is set on recordings.
    """
    return _bowed_body(VIOLA, string_count, max_freq)


def cello_like_body(string_count=4, max_freq=6000.0):
    """Published: mode frequencies (Bynum and Rossing; Zhang and Woodhouse), bridge
    resonance and foot width (Zhang and Woodhouse), and the conductance at the main mode, about
    0.11 s/kg (Fleischer 2010), which sets its mass. Other masses, plate
    dimensions, participations and damping are assumed; radiation is set on recordings.
    """
    return _bowed_body(CELLO, string_count, max_freq)


def contrabass_like_body(string_count=4, max_freq=5000.0):
    """Published: air mode near 65 Hz, top plate near 110 Hz, modes near 145 and 240 Hz
    (Askenfelt 1982; Brown 2004). Frequencies are then set on recorded notes, as the radiation
    is. Masses, plate dimensions, participations, bridge resonance and damping are assumed.
    """
    return _bowed_body(CONTRABASS, string_count, max_freq)


def _bowed_body(spec, string_count, max_freq):
    """Port order: string 0 is the lowest (bass side); axis 0 is normal to the top,
    axis 1 along the bowing direction.
    """
    a, b, feet = spec.length, spec.width, spec.feet
    foot_spacing = round(feet[1][1] - feet[0][1], 6)
    lever = spec.string_height / foot_spacing
    side = np.linspace(-0.5, 0.5, string_count) if string_count > 1 else np.zeros(1)
    side = side * spec.string_span / foot_spacing
    freq, q, mass, ports, rad, late = [], [], [], [], [], []

    def add(f, quality, m, bass, treble, area, quadrature=0.0):
        """Mode with displacements `bass` and `treble` of the bridge feet."""
        # The rocking bridge boosts, then isolates, the body.
        x = f / spec.bridge_hill
        hill = 1.0 / np.sqrt((1 - x * x) ** 2 + (x / 1.6) ** 2)
        row = np.zeros(2 * string_count)
        row[0::2] = (bass + treble) / 2 + side * (treble - bass)
        row[1::2] = lever * (bass - treble) * hill
        freq.append(f); q.append(quality); mass.append(m); ports.append(row); rad.append(area)
        late.append(quadrature)

    for mode in spec.signature:
        add(*mode)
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
                add(f, 32.0 * (f / spec.damping_from) ** 0.4, modal_mass, bass, treble,
                    weight.real, weight.imag)
    order = np.argsort(freq)
    return ModalBody(*(np.asarray(x, dtype=float)[order]
                       for x in (freq, q, mass, ports, rad, late)))


def rigid_body(string_count):
    """Effectively immovable bridge, for isolated-string tests."""
    return ModalBody(np.array([1000.0]), np.array([10.0]), np.array([1e12]),
                     np.ones((1, 2 * string_count)), np.zeros(1))
