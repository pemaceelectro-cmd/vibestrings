"""Strings ready for any note at any time: the coefficients of every stop, prepared before the sound starts.

A render that knows its score prepares each string for the notes it will play. Live, the notes are not
known. Each string is then prepared open, and at one stop out of `STEP`: each of these sets keeps the
stiffness and the losses of its notes, and the moving delay of `PitchCurve` does the semitones in between, the
vibrato and the pitch wheel. Changing a set only changes the filters at the nut: the waves on the string stay,
as when a finger lands.
"""
from __future__ import annotations

import copy
import warnings
from dataclasses import dataclass

import numpy as np

from ..exciters.pluck import F_REF
from ..dsp.string_kernel import RELEASING
from ..instruments.simulator import PreparedStrings, StringSimulator
from ..performance.left_hand import node
from ..resonators.modal_body import AIR_DENSITY

STEP = 4                 # semitones covered by one set
SPARE = 250.0            # cents above the highest stop of a set: pitch wheel and vibrato
GOOD = 15.0              # cents: worst partial that is worth no other try
LOW, HIGH = -195.0, 100.0 * (STEP - 1) + SPARE - 5.0       # cents a set can be moved by
ROWS = ("dist", "far_delay", "nut_gap", "bridge_gap", "period", "stretch", "ap_m", "loss_n", "pitch")


def _padded(rows, shape):
    out = np.zeros(shape)
    out[tuple(slice(0, n) for n in rows.shape)] = rows
    return out


@dataclass(frozen=True)
class Neck:
    """What a bank is made from. Hashable by its text, so that the result can be kept on disk."""
    strings: tuple           # open
    fs: float
    body: object
    places: tuple            # contact of the finger, pick or bow, m from the bridge, one per string
    reach: tuple             # highest stop of each string, semitones
    by: str = "finger"
    tuning_axis: int = 0
    bow: object = None
    bow_range: tuple | None = None       # one pair per string; above the octave the bow follows the shorter string
    pickups: tuple = ()
    harmonics: bool = True


def prepare_set(job):
    """(PreparedStrings, reach) for one set. job: (Neck, first stop).

    The loops have to hold the filters, the room for the finger that touches the string and the one for the pitch
    wheel. On short strings these two are given up first, then the place of the highest partials.
    """
    neck, first = job
    # A string too short for this set keeps the one before: it is not used there.
    reach = list(neck.reach)
    count, stops = len(neck.strings), [first if first <= r else 0 for r in reach]
    need = [100.0 * (min(STEP - 1, r - first) if x else 0) for x, r in zip(stops, reach)]
    # Light finger: at the middle of the open string, or at a quarter of a stopped one.
    touch = (0.52 if first == 0 else 0.27) if neck.harmonics else 0.0
    ways = [(touch, SPARE + 150.0, 60), (touch, SPARE, 60)] if touch else []
    ways += [(0.35, SPARE, 60)] if touch > 0.35 else []
    ways += [(0.0, SPARE, 60), (0.0, SPARE, 24), (0.0, SPARE, 12), (0.0, SPARE / 4, 6)]
    best, chosen, made = np.full(count, np.inf), [ways[-1]] * count, None
    for way in ways:
        trying = [way if best[i] > GOOD else chosen[i] for i in range(count)]
        made = _made(neck, stops, reach, need, trying)
        for i in range(count):
            if best[i] > GOOD:
                left = max(0.0, made.far_delay[i] - made.nut_gap[i] - 3.6)
                cents = -1200 * np.log2(1 - min(0.9, left / made.period[i]))
                error = np.max(np.abs(made.dispersion_cents[i])) + max(0.0, need[i] + 200.0 - cents)
                if error < best[i]:
                    best[i], chosen[i] = error, way
        if np.all(best <= GOOD):
            break
    if chosen != trying:            # the last try was not the best for every string
        made = _made(neck, stops, reach, need, chosen)
    return made, reach


def _made(neck, stops, reach, need, ways):
    while True:
        close = [2 ** (-max(0.0, x - 12) / 12) if neck.bow else 1.0 for x in stops]
        travel = neck.bow_range and [(a * c * 2 ** (-(STEP - 1) / 12), b * c) for (a, b), c in zip(neck.bow_range, close)]
        strings = [s.stopped(s.f0 * 2 ** (x / 12), by=neck.by) if x else s for s, x in zip(neck.strings, stops)]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")          # judged by the caller, who has other ways to try
            try:
                return PreparedStrings(
                    strings, neck.fs, neck.body, [min(place * c / s.length, 0.45) for place, c, s in zip(neck.places, close, strings)],
                    highest=[n + w[1] for n, w in zip(need, ways)], tuning_axis=neck.tuning_axis, bow=neck.bow,
                    bow_range=travel, pickups=neck.pickups, touch_range=[w[0] for w in ways],
                    partials=[w[2] for w in ways])
            except ValueError as error:
                i = next((i for i, s in enumerate(strings) if stops[i] and str(error).startswith(f"{s.id}:")), None)
                if i is None:
                    raise
                reach[i], stops[i] = stops[i] - 1, 0          # no room at this rate


class StringBank:
    """work: `map`, or that of a pool of processes. told: called with the progress in words.

    cents [string, stop]: moves of the finger that put each note in tune by ear, zero until someone fills it.
    """

    def __init__(self, neck, work=map, told=lambda text: None):
        self.strings, self.fs = list(neck.strings), float(neck.fs)
        self.firsts = [0, *range(1, max(neck.reach) + 1, STEP)]
        self.sets, self.reach = [], [int(r) for r in neck.reach]
        for k, (made, reach) in enumerate(work(prepare_set, [(neck, first) for first in self.firsts])):
            self.sets.append(made)
            self.reach = [min(a, b) for a, b in zip(self.reach, reach)]
            told(f"strings, {k + 1} of {len(self.firsts)}")
        self.cents = np.zeros((len(self.strings), max(neck.reach) + 1))
        self._merge()

    def _merge(self):
        """One object with the shape that suits every set; `use` fills the rows of a string."""
        sets, count = self.sets, len(self.strings)
        self.live = live = copy.copy(sets[0])
        for name in ROWS:
            setattr(live, name, getattr(sets[0], name).copy())
        live.strings = list(sets[0].strings)
        sections, taps = max(p.ap_coef.shape[1] for p in sets), max(p.loss.shape[1] for p in sets)
        groups = max(p.share.shape[1] for p in sets)
        self.filters = [(_padded(p.ap_coef, (count, sections, 2)), _padded(p.loss, (count, taps))) for p in sets]
        self.hair = [np.pad(p.share, ((0, 0), ((groups - p.share.shape[1]) // 2,) * 2)) for p in sets]
        live.ap_coef, live.loss = (x.copy() for x in self.filters[0])
        live.share, live.torsion = self.hair[0].copy(), sets[0].torsion.copy()
        # Pickups: the same rows in every set, silent where the string is stopped before the coil.
        slots = [(k, i, c) for k, p in enumerate(live.pickups) for i in range(count) for c in range(len(p.places(i)))]
        width = max((p.read_weight.shape[1] for p in sets), default=0)
        self.reads = []
        for p in sets:
            first, weight, law = np.zeros(len(slots), np.int64), np.zeros((len(slots), width)), np.zeros((len(slots), 5))
            law[:, 1:4] = 1.0
            row = 0
            for at, (k, i, c) in enumerate(slots):
                if p.pickups[k].places(i)[c] >= p.strings[i].length:
                    continue
                first[at], law[at] = p.read_first[row], p.read_law[row]
                weight[at, :p.read_weight.shape[1]] = p.read_weight[row]
                row += 1
            self.reads.append((first, weight, law))
        live.read_string = np.array([i for _, i, _ in slots], np.int64)
        live.read_owner = np.array([k for k, _, _ in slots], np.int64)
        live.read_first, live.read_weight, live.read_law = (x.copy() for x in self.reads[0])
        self.used = [0] * count
        self.tables = [[None] * count for _ in sets]
        for i in range(count):
            for k in range(len(sets)):
                if self.firsts[k] > self.reach[i]:
                    break
                try:
                    self._table(k, i)
                except ValueError:                   # the loop is too short for any finger to move: stop before
                    if k == 0:
                        raise
                    self.reach[i] = self.firsts[k] - 1

    def _table(self, k, i):
        """(cents, delay) of string i moved around the pitch of set k, within what its loop allows."""
        p = self.sets[k]
        p.bend_delay(i, 0.0)
        grid, shift = p._bend[i]
        keep = (grid >= -200) & (grid <= HIGH + 5) & (p.far_delay[i] + shift >= 3.6 + p.nut_gap[i])
        self.tables[k][i] = grid[keep], shift[keep]

    def set_of(self, i, stop):
        """Number of the set whose own stop is just under this one."""
        if stop < 0.5:
            return 0
        return min(1 + int((stop - 0.5) // STEP), 1 + (self.reach[i] - 1) // STEP if self.reach[i] else 0)

    def offset(self, i, stop):
        """Cents that put a stop in tune by ear."""
        return np.interp(stop, np.arange(self.cents.shape[1]), self.cents[i])

    def delay(self, i, cents):
        """Samples to add to the delay of string i, for cents above the open string."""
        k = self.used[i]
        grid, shift = self.tables[k][i]
        return np.interp(cents - 100.0 * self.firsts[k], grid, shift)

    def use(self, i, k):
        p, live = self.sets[k], self.live
        for name in ROWS:
            getattr(live, name)[i] = getattr(p, name)[i]
        live.strings[i] = p.strings[i]
        live.ap_coef[i], live.loss[i] = self.filters[k][0][i], self.filters[k][1][i]
        live.share[i], live.torsion[i] = self.hair[k][i], p.torsion[i]
        rows = live.read_string == i
        for mine, new in zip((live.read_first, live.read_weight, live.read_law), self.reads[k]):
            mine[rows] = new[rows]
        self.used[i] = k


def release(sim, p, i, force, angle, profile, speed, share, keep=0.3):
    """String i leaves the finger, pick or plectrum that had already pulled it, `share` of its length from the bridge.

    A player starts to pull 20 to 80 ms before the note; a key cannot. So the string starts from the shape
    that the slow pull gives it: two straight lines, at rest. In terms of waves, constant values on the
    lines; the body is under the same static force. What still vibrated is mostly stopped by the finger, `keep`.
    """
    sim.resting[i] = sim.rest_in[i] = 0
    sim.damper_target[i] = sim.absorb_target[i] = sim.damper[i] = sim.absorb[i] = 0.0
    ports, z = slice(2 * i, 2 * i + 2), p.z0[i]
    for x in (sim.r1, sim.l1, sim.n2, sim.n3, sim.ap_state, sim.loss_hist):
        x[ports] *= keep
    for x in (sim.square, sim.square_sum, sim.smooth):
        x[i] *= keep**2
    # A string at twice the rate gives the board the mean of two samples: nothing changes for a constant force.
    for ax, f in enumerate(force * np.array([np.cos(angle), np.sin(angle)])[:p.axes]):
        j, near, far = 2 * i + ax, f * (1 - share) / (2 * z), f * share / (2 * z)
        sim.r1[j] += near
        sim.l1[j] -= near
        sim.n2[j] += far                             # beyond the finger the string slopes the other way
        sim.n3[j] -= far
        sim.ap_state[j, :p.ap_m[i]] += far * (1 - p.ap_coef[i, :p.ap_m[i], 1:2])
        sim.loss_hist[j, :p.loss_n[i]] += far
        load = p.body.ports[:, j] * f * (1 - share)
        sim.q += load * 2 * p.cf / p.cq
        sim.f_old += load
        sim.square[i] += near**2
        sim.square_sum[i] += near**2 * p.period[i]
    sim.smooth[i] = sim.square_sum[i]
    sim.gesture[i] = (np.cos(angle), np.sin(angle), speed * force / F_REF, profile.stiffness, profile.exponent, profile.damping,
                      force, max(1.0, profile.release_time(force, z) * p.rate[i]))
    sim.ext[i], sim.u_old[i], sim.fade[i] = (force / profile.stiffness) ** (1 / profile.exponent), 0.0, 0.0
    sim.stage[i] = RELEASING


class LiveStrings:
    """The strings while they are played. All calls take effect at the next sample computed."""

    LANDING = 0.008          # s, a finger that lands or leaves

    def __init__(self, bank):
        self.bank, self.p = bank, bank.live
        for i in range(len(bank.strings)):
            bank.use(i, 0)
        self.sim = StringSimulator(self.p)
        count = len(bank.strings)
        self.sim.ap_state = np.zeros((2 * count, self.p.ap_coef.shape[1], 2))       # room for every set
        self.fs, self.count = bank.fs, count
        self.stop_at = np.zeros(count)               # semitones, where each finger is
        self.target, self.pitch, self.pace = bank.cents[:, 0].copy(), bank.cents[:, 0].copy(), np.zeros(count)
        self.slides = [None] * count
        self.sway = np.zeros(count)                  # cents of vibrato and pitch wheel, at the end of the block
        self.swayed = np.zeros(count)                # the same, reached
        self.pushes = []                             # ends that move: (string, samples left, across, along)
        self.speed, self.force, self.place = None, None, None        # of the bow, set for each block by the player

    @property
    def reach(self):
        return self.bank.reach

    def length(self, i, semitones):
        """m, of string i stopped there."""
        return self.bank.strings[i].length * 2 ** (-semitones / 12)

    def can_touch(self, i, semitones, partial, nearest=0.0):
        """There is room for the light finger of a harmonic."""
        p = self.bank.sets[self.bank.set_of(i, semitones)]
        try:
            at = p.offset(i, node(self.length(i, semitones), partial, nearest))
        except ValueError:                           # no node of this partial beyond `nearest`
            return False
        return -p.nut_gap[i] <= at <= p.dist[i] - 2

    # --- left hand
    def stop(self, i, semitones, seconds=LANDING):
        """The finger goes to a stop. The string keeps its vibration."""
        k = self.bank.set_of(i, semitones)
        if k != self.bank.used[i]:
            self._change(i, k)
        self.stop_at[i] = semitones
        self.target[i] = 100.0 * semitones + self.bank.offset(i, semitones)
        self.pace[i] = abs(self.target[i] - self.pitch[i]) / max(1.0, seconds * self.fs)
        self.slides[i] = None

    def slide(self, i, semitones, seconds):
        """The finger of a slur: the pitch leaves gently and arrives gently."""
        self.stop(i, semitones)
        self.slides[i] = [self.pitch[i], 0.0, max(1.0, seconds * self.fs)]       # cents at the start; samples done, and in all

    def impedance(self, i):
        return float(self.p.z0[i])

    def jump(self, i, semitones):
        """The same on a string about to be plucked: at once."""
        self.stop(i, semitones)
        self.pitch[i], self.pace[i] = self.target[i], 0.0

    def _change(self, i, k):
        """Other filters at the nut, and the contact point elsewhere: the waves keep their place on the string."""
        sim, p, size, at = self.sim, self.p, self.sim.r1.shape[1], int(self.sim.pos[0])
        d, g = int(p.dist[i]), int(p.nut_gap[i])
        ports = slice(2 * i, 2 * i + 2)
        self.bank.use(i, k)
        d2, g2 = int(p.dist[i]), int(p.nut_gap[i])
        sim.share[i] = p.share[i]
        if (d, g) != (d2, g2):
            # Before this sample is computed, the newest one is `at - 1`.
            last = at - 1
            age = np.arange(d + g)
            towards = np.concatenate([sim.r1[ports][:, (last - age[:d][::-1]) % size], sim.n3[ports][:, (last - age[:g][::-1]) % size]], 1)
            far = size - max(d, d2) - 1
            age = np.arange(far)
            away = np.concatenate([sim.l1[ports][:, (last - age[:d]) % size], sim.n2[ports][:, (last - age) % size]], 1)
            whole = np.zeros((2, d2 + g2))
            n = min(d + g, d2 + g2)
            whole[:, :n] = towards[:, :n]
            sim.r1[ports] = sim.n3[ports] = 0.0
            for j in range(2):
                sim.r1[2 * i + j, (last - np.arange(d2)[::-1]) % size] = whole[j, :d2]
                sim.n3[2 * i + j, (last - np.arange(g2)[::-1]) % size] = whole[j, d2:]
                sim.l1[2 * i + j, (last - np.arange(d2)) % size] = away[j, :d2]
                rest = away[j, d2:d2 + far]
                sim.n2[2 * i + j, (last - np.arange(len(rest))) % size] = rest
        sim.square_sum[i] = sim.square[i, :p.period[i]].sum()
        sim.ap_state[ports, int(p.ap_m[i]):] = 0.0

    def push_end(self, i, seconds, across, along=0.0, lifted=0.0):
        """The stopped end is moved by so many metres: a finger that falls on the string or leaves it.

        lifted: height it falls from, for strings that know where they are; here only its speed counts.
        """
        n = max(1, int(seconds * self.fs))
        self.pushes.append([i, n, across / n * self.fs, along / n * self.fs])

    # --- right hand
    def pluck(self, i, force, angle, profile):
        p = self.p
        share = min(p.dist[i] * 2 * p.pitch[i] / self.fs, 0.45)
        release(self.sim, p, i, force, angle, profile, profile.speed, share)

    def wake(self, i):
        self.sim.resting[i] = self.sim.rest_in[i] = 0
        self.sim.damper_target[i] = self.sim.absorb_target[i] = 0.0

    def damp(self, i, resistance):
        self.sim.damper_target[i] = resistance

    def touch(self, i, place, resistance):
        """Light finger, m from the bridge; False if this string has no room for it there."""
        at = self.p.offset(i, place)
        if resistance > 0 and not -self.p.nut_gap[i] <= at <= self.p.dist[i] - 2:
            return False
        if resistance > 0:
            self.sim.touch_at[i] = at
        self.sim.touch_target[i] = resistance
        return True

    def bowed(self, i, angle=np.pi / 2):
        self.wake(i)
        self.sim.bow_dir[i] = np.cos(angle), np.sin(angle)
        self.sim.bowed[i] = True
        self.sim.hair_half[i] = self.p._half_width(i, self.p.bow.width)

    # --- sound
    def quiet(self, i):
        """The string does not sound enough for a jump of its pitch to be heard."""
        return self.sim.square_sum[i] < 1e-6 and not self.sim.stage[i]

    @property
    def silent(self):
        """Nothing left to compute."""
        sim = self.sim
        return (np.max(sim.square_sum) < 1e-13 and not np.any(sim.stage) and (self.force is None or not np.any(self.force))
                and np.max(np.abs(sim.v)) < 1e-9)

    def _bends(self, n):
        out = np.empty((self.count, n))
        for i in range(self.count):
            a, b = self.pitch[i], self.target[i]
            sway, new = self.swayed[i], self.sway[i]
            if a == b and sway == new:
                out[i] = self.bank.delay(i, a + sway)
                continue
            x = np.linspace(0, n, 2 + n // 64)
            if self.slides[i]:
                start, done, whole = self.slides[i]
                share = np.minimum(1.0, (done + x) / whole)
                cents = start + (b - start) * share * share * (3 - 2 * share)
                self.slides[i] = [start, done + n, whole] if share[-1] < 1 else None
                there = share[-1] >= 1
            else:
                way = np.minimum(self.pace[i] * x, abs(b - a))
                cents, there = a + np.sign(b - a) * way, way[-1] >= abs(b - a)
            self.pitch[i], self.swayed[i] = (b if there else cents[-1]), new
            out[i] = np.interp(np.arange(n), x, self.bank.delay(i, cents + sway + (new - sway) * x / n))
        return out

    def _ends(self, n):
        if not self.pushes:
            return np.zeros((2 * self.count, 0))
        out = np.zeros((2 * self.count, n))
        for one in self.pushes:
            i, left, across, along = one
            m = min(left, n)
            out[2 * i, :m] += across
            out[2 * i + 1, :m] += along
            one[1] -= m
        self.pushes = [one for one in self.pushes if one[1] > 0]
        return out

    def run(self, n):
        """(pressure at 1 m [n], voltages of the pickups [pickup, n]) at the internal rate."""
        shape = self.count, n
        body, bridge, side, emf = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros((len(self.p.pickups), n))
        speed = np.zeros(shape) if self.speed is None else self.speed
        force = np.zeros(shape) if self.force is None else self.force
        place = np.zeros((self.count, 0)) if self.place is None else self.place
        self.sim._run(body, bridge, side, (speed, force, self._bends(n), np.zeros(shape), place, self._ends(n)), emf)
        return body * AIR_DENSITY / (2 * np.pi), emf

    @property
    def sounding(self):
        return int(np.sum(self.sim.square_sum > 1e-9))


__all__ = ["HIGH", "LOW", "LiveStrings", "Neck", "StringBank", "release"]
