"""Passive electronics of the instrument: coils, pots, tone capacitor, cable and amplifier input.

    e_k -- R_k -- (L_k || eddy_k) --+-- blend pot --+-- switch --+--(volume pot)-- out
                                    |               |            |              |
                                   C_k             ...      tone pot + C      cable C || R_amp

Linear and passive. It is integrated exactly between samples, for voltages that go in
straight lines, so it is stable whatever the values. Out is the voltage at the input of the amplifier, which
is not simulated.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from numba import njit
from scipy.signal import cont2discrete

CONTACT = 10.0           # ohm, a closed switch or the end of a pot


@dataclass(frozen=True)
class Circuit:
    volume_pot: float = 250e3    # ohm
    tone_pot: float = 250e3
    tone_capacitor: float = 22e-9    # F
    blend_pot: float = 0.0       # ohm, one volume per pickup instead of a switch; 0: none
    cable: float = 470e-12       # F
    amplifier: float = 1e6       # ohm
    # Controls, 0 to 1
    volume: float = 1.0
    tone: float = 1.0
    selected: tuple = (True,)
    levels: tuple = ()           # per pickup, with blend_pot only

    def __post_init__(self):
        if not all(0 <= x <= 1 for x in (self.volume, self.tone, *self.levels)):
            raise ValueError("volume, tone and levels go from 0 to 1")
        if not any(self.selected):
            raise ValueError("select at least one pickup")
        if self.levels and not self.blend_pot:
            raise ValueError("levels per pickup need a blend pot")

    def turned(self, **controls):
        return replace(self, **controls)

    @property
    def fixed_level(self):
        return self.levels or (1.0,) * len(self.selected)


def taper(turn):
    """Share of the resistance of an audio pot: about 12 % half way."""
    return turn**3


def state_space(pickups, c: Circuit):
    """(a, b, output row): states are the currents and voltages of the coils, tone capacitor, output."""
    count = len(pickups)
    if len(c.selected) != count or len(c.fixed_level) != count:
        raise ValueError("give one switch position and one level per pickup")
    n = 2 * count + 2
    tone, out = n - 2, n - 1
    a, b = np.zeros((n, n)), np.zeros((n, count))
    # The common point has no capacitor: its voltage is the mean of its neighbours, by conductance.
    share = np.zeros(n)
    g_tone = 1.0 / (taper(c.tone) * c.tone_pot + CONTACT)
    g_top = 1.0 / ((1 - taper(c.volume)) * c.volume_pot + CONTACT)
    g_low = 1.0 / (taper(c.volume) * c.volume_pot + CONTACT)
    g = np.zeros(n)
    g[tone], g[out] = g_tone, g_top
    for k in range(count):
        if c.selected[k]:
            g[2 * k + 1] = 1.0 / (CONTACT + (1 - taper(c.fixed_level[k])) * c.blend_pot)
    share = g / g.sum()
    for k, p in enumerate(pickups):
        i, v = 2 * k, 2 * k + 1
        part = 1.0 / (1.0 + p.resistance / p.eddy)
        # Voltage on the inductance, L di/dt; the eddy resistance carries its own current.
        a[i, i], a[i, v], b[i, k] = -part * p.resistance / p.inductance, -part / p.inductance, part / p.inductance
        a[v, i] = part / p.capacitance
        a[v, v] = -part / p.eddy / p.capacitance
        b[v, k] = part / p.eddy / p.capacitance
        a[v] += g[v] * share / p.capacitance
        a[v, v] -= g[v] / p.capacitance
        if c.blend_pot:
            a[v, v] -= 1.0 / (taper(c.fixed_level[k]) * c.blend_pot + CONTACT) / p.capacitance
    a[tone] += g_tone * share / c.tone_capacitor
    a[tone, tone] -= g_tone / c.tone_capacitor
    a[out] += g_top * share / c.cable
    a[out, out] -= (g_top + g_low + 1.0 / c.amplifier) / c.cable
    return a, b, np.eye(n)[out]


def response(pickups, c, f):
    """Gain from the voltage of each pickup to the output, at frequencies f. [frequency, pickup]"""
    a, b, row = state_space(pickups, c)
    w = 2j * np.pi * np.atleast_1d(np.asarray(f, dtype=float))
    return np.array([row @ np.linalg.solve(s * np.eye(len(a)) - a, b) for s in w])


@njit(cache=True, nogil=True)
def _run(ad, b0, b1, x, last, u, out):
    n, m = b0.shape
    y = np.empty(n)
    for i in range(u.shape[1]):
        for r in range(n):
            acc = 0.0
            for k in range(n):
                acc += ad[r, k] * x[k]
            for k in range(m):
                acc += b0[r, k] * last[k] + b1[r, k] * u[k, i]
            y[r] = acc
        x[:] = y
        last[:] = u[:, i]
        out[i] = x[n - 1]


class Electronics:
    """The circuit while it plays. Controls can move between blocks.

    A move is a cross-fade of FADE seconds between the circuit as it was and the new one, which starts
    with the same charges: a pot or a switch that jumps would click.
    """

    FADE = 0.01

    def __init__(self, pickups, circuit, fs):
        self.pickups, self.fs = tuple(pickups), float(fs)
        self.x, self.last = np.zeros(2 * len(self.pickups) + 2), np.zeros(len(self.pickups))
        self.old, self.left = None, 0
        self.set(circuit)

    def set(self, circuit):
        """Turn the controls. During a fade, the fade starts again from the last circuit asked for."""
        if hasattr(self, "ad"):
            self.old = self.ad, self.b0, self.b1, self.x.copy(), self.last.copy()
            self.left = int(self.FADE * self.fs)
        a, b, _ = state_space(self.pickups, circuit)
        n, m = b.shape
        # x' = a x + b u, with u in a straight line from one sample to the next.
        self.ad, bd, _, dd, _ = cont2discrete((a, b, np.eye(n), np.zeros((n, m))), 1 / self.fs, "foh")
        # SciPy uses the state x - dd u: back to x, which stays valid when the controls move.
        self.b1 = np.ascontiguousarray(dd)
        self.b0 = np.ascontiguousarray(bd - self.ad @ dd)
        self.ad = np.ascontiguousarray(self.ad)
        self.circuit = circuit

    def process(self, emf):
        """Output voltage for the voltages of the coils, [pickup, sample]."""
        emf, out = np.ascontiguousarray(emf), np.empty(emf.shape[1])
        _run(self.ad, self.b0, self.b1, self.x, self.last, emf, out)
        n = min(self.left, len(out))
        if n:
            before = np.empty(n)
            _run(*self.old, np.ascontiguousarray(emf[:, :n]), before)
            gain = (self.left - np.arange(n)) / int(self.FADE * self.fs)
            out[:n] += gain * (before - out[:n])
            self.left -= n
        return out


def piezo_voltage(force, fs, sensitivity=0.05, capacitance=1e-9, load=5e6):
    """Voltage of a piezo saddle for a force (N), loaded by an amplifier input.

    Capacitance and load block the static force: high-pass at 1 / (2 pi load capacitance), 32 Hz here.
    Sensitivity (V/N) and capacitance are assumed.
    """
    from scipy.signal import bilinear, lfilter
    b, a = bilinear([load * capacitance, 0.0], [load * capacitance, 1.0], fs)
    return sensitivity * lfilter(b, a, force)
