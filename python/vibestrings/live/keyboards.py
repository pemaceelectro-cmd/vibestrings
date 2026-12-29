"""Piano and harpsichord under the fingers: every key is ready, and only what moves is computed.

The soundboard takes most of the time: it is solved together with all the strings, at each sample. Here only
the places of the bridge whose strings move are solved. The strings that rest under their dampers still load the
board, as before, but their load is spread over its modes as damping, mode by mode, instead of being solved place by place.
"""
from __future__ import annotations

import copy
from collections import deque

import numpy as np
from numba import njit

from ..exciters.action_noise import FADE_FROM, LAST
from ..exciters.hammer import Strike
from ..exciters.pluck import F_REF, Damp
from ..instruments.grand_piano import SOSTENUTO, SUSTAIN, UNA_CORDA, hammer_speed
from ..instruments.harpsichord import QUILL, REST_LOAD, STAGGER, jack_speed
from ..instruments.simulator import StringSimulator
from ..resonators.modal_body import AIR_DENSITY
from .bank import release

QUIET = 3e-6             # m/s, waves of a string that is no longer heard: about 90 dB under a soft note
LISTEN = 0.05            # s, between two looks for such strings


@njit(cache=True, nogil=True)
def ring(state, turn_re, turn_im, out):
    """Damped modes ringing on, [mode, microphone, real and imaginary part]."""
    for i in range(out.shape[0]):
        for ch in range(2):
            acc = 0.0
            for k in range(state.shape[0]):
                a, b = state[k, ch, 0], state[k, ch, 1]
                state[k, ch, 0] = turn_re[k] * a - turn_im[k] * b
                state[k, ch, 1] = turn_im[k] * a + turn_re[k] * b
                acc += b
            out[i, ch] += acc


class LiveNoise:
    """Noise of the keys: the modes of `ActionNoise`, as one bank that all the blows set in motion.

    Each blow fades as in `ActionNoise`: full for 0.42 s, then half a cosine, silent at 0.7 s. Half a cosine is the sum of three modes: half
    of the blow as it was, and two quarters a little higher and a little lower. So two more banks are enough, however many blows ring.
    """

    def __init__(self, noise, level):
        self.noise, self.level = noise, level
        end, self.count = int(LAST * noise.fs), len(noise.freq)
        self.when = int(FADE_FROM * LAST * noise.fs), end       # samples after a blow: it starts to fade, it is over
        turn = np.exp((-noise.rate + 2j * np.pi * noise.freq) / noise.fs)
        beside = np.exp(1j * np.pi / (end - self.when[0]))
        self.then = [turn**n for n in self.when]                # what a mode has become at these moments
        turn = np.concatenate([turn, turn * beside, turn / beside])
        self.turn = turn.real.copy(), turn.imag.copy()
        self.state, self.turns, self.now = np.zeros((len(turn), 2, 2)), 0, 0
        self.full, self.fading = deque(), deque()               # (sample of the blow, its modes)

    def blow(self, kind, key, size=1.0):
        if self.level > 0:
            self.turns += 1
            start = self.level * size * self.noise.shares(kind, key, self.turns).T
            self.state[:self.count, :, 0] += start
            self.full.append((self.now, start))

    def _put(self, start, stage, centre, beside):
        """Add these shares of a blow, as it is at this moment, to the bank and to the two beside it."""
        x = start * self.then[stage][:, None]
        x = np.stack([x.real, x.imag], 2)
        for bank, share in enumerate((centre, beside, beside)):
            self.state[bank * self.count:(bank + 1) * self.count] += share * x

    def add(self, out):
        at = 0
        while at < len(out) and (self.full or self.fading):
            while self.full and self.now - self.full[0][0] >= self.when[0]:
                self.fading.append(self.full.popleft())
                self._put(self.fading[-1][1], 0, -0.5, 0.25)
            while self.fading and self.now - self.fading[0][0] >= self.when[1]:
                self._put(self.fading.popleft()[1], 1, -0.5, 0.25)      # the two beside have turned by half a turn: nothing is left
            n = min([len(out) - at] + [blows[0][0] + when - self.now for blows, when in zip((self.full, self.fading), self.when) if blows])
            used = len(self.state) if self.fading else self.count
            ring(self.state[:used], self.turn[0][:used], self.turn[1][:used], out[at:at + n])
            at, self.now = at + n, self.now + n
            if not self.fading:
                self.state[self.count:] = 0.0
        self.now += len(out) - at
        if not (self.full or self.fading):
            self.state[:] = 0.0


class LiveBoard:
    """The strings of a keyboard and their soundboard. Strings are at rest until something moves them."""

    def __init__(self, prepared, keys, rest_load=1.0):
        """keys: key of each string. rest_load: share of the load of the strings at rest that the board feels."""
        self.full, self.keys = prepared, np.asarray(keys)
        self.p = copy.copy(prepared)
        self.sim = StringSimulator(self.p)
        count = len(self.keys)
        self.sim.resting[:] = 1
        self.count, self.fs = count, prepared.fs
        ports = prepared.body.ports[:, 0::2]
        columns, self.place = np.unique(ports, axis=1, return_inverse=True)
        self.place = self.place.reshape(-1)
        self.columns = np.ascontiguousarray(columns)
        self.rest_load = rest_load
        self.load = np.bincount(self.place, prepared.z0, columns.shape[1])      # N s/m, strings of each place
        self.spread = self.columns**2 * self.load              # damping of each mode by each place at rest
        self.den = 0.5 / prepared.cf
        self.num, self.k = prepared.cv * self.den, prepared.cq * self.den
        self.beside = np.zeros(count)
        self.beside[prepared.sideways[:, 0]] = prepared.sideways_law / (2 * prepared.z0[prepared.sideways[:, 0]])
        self.seen, self.nothing = None, {}
        self.refresh()

    def refresh(self):
        """Solve the bridge for the strings that move now."""
        moving = self.sim.resting == 0
        if self.seen is not None and np.array_equal(moving, self.seen):
            return
        self.seen = moving
        p = self.p
        used = np.unique(self.place[moving])
        if not len(used):
            used = np.array([0])
        rest = np.ones(len(self.load), bool)
        rest[used] = False
        half = 0.5 * self.rest_load * self.spread[:, rest].sum(1)
        den = self.den + half
        p.cv, p.cq, p.cf = (self.num - half) / den, self.k / den, 0.5 / den
        # All the strings of a place that moves are solved, also those that rest: they load it.
        mine = np.flatnonzero(np.isin(self.place, used))
        index = np.zeros(len(self.load), np.int64)
        index[used] = np.arange(len(used))
        p.moving, p.place = 2 * mine, index[self.place[mine]]
        p.place_z = self.load[used]
        p.place_share = self.full.z0[mine] / p.place_z[p.place]
        p.move_ports_t = self.columns.T[used]
        p.move_ports = np.ascontiguousarray(p.move_ports_t.T)
        p.move_mobility = (p.move_ports_t * p.cf) @ p.move_ports
        p.move_solve = np.linalg.inv(np.eye(len(used)) + p.move_mobility * p.place_z)
        if len(p.axial):
            p.axial = self.full.axial.copy()
            p.axial[:, 3] = index[self.place[p.axial[:, 0]]]
        if len(p.sideways):
            p.sideways = np.stack([self.full.sideways[:, 0], index[self.place[self.full.sideways[:, 0]]]], 1)

    def rest(self, strings):
        """Stop computing strings that are no longer heard."""
        for s in strings:
            self.sim.rest_in[s] = 1

    def level(self, s):
        """Largest wave on a string over its last period, m/s. Along the board it counts for what the bridge feels of it."""
        sim, n = self.sim, int(self.p.period[s])
        size, at = sim.r1.shape[1], int(sim.pos[0]) * (2 if s >= self.p.first_fast else 1)
        last = (at - 1 - np.arange(min(n, size))) % size
        return max(np.max(np.abs(sim.r1[2 * s, last])), self.beside[s] * np.max(np.abs(sim.r1[2 * s + 1, last])))

    def run(self, n):
        """[sample, left and right microphone] at 1 m, without the noise of the keys."""
        self.refresh()
        body, bridge, side = np.zeros(n), np.zeros(n), np.zeros(n)
        if n not in self.nothing:            # no bow, no bend: large, and only read
            self.nothing[n] = np.zeros((self.count, n))
        zeros = self.nothing[n]
        self.sim._run(body, bridge, side, (zeros, zeros, zeros, zeros, np.zeros((self.count, 0)), np.zeros((2 * self.count, 0))),
                      np.zeros((0, n)))
        return np.stack([body + side, body - side], 1) * (AIR_DENSITY / (2 * np.pi))

    @property
    def sounding(self):
        return int(np.sum(self.sim.resting == 0))


class Keyboard:
    """What piano and harpsichord have in common: keys held, strings that stop, how many are allowed."""

    controls = ()

    def __init__(self, board, groups, noise, lowest, most):
        self.board, self.groups, self.noise = board, groups, noise
        self.lowest, self.most = lowest, most          # MIDI note of key 1; strings computed at most
        self.limit, self.dropped, self.refused = most, 0, 0
        self.held, self.look, self.wait, self.later = {}, 0, 0, None

    def key(self, note):
        k = note - self.lowest + 1
        return k if k in self.groups else None

    def run(self, n):
        out = self.board.run(n)
        self.noise.add(out)
        self.look += n
        if self.look >= LISTEN * self.board.fs:
            self.look = 0
            self._listen()
        return out

    def _listen(self):
        """Strings that no longer sound are put to rest; too many, and the weakest ones are damped."""
        resting, levels = self.board.sim.resting, {}
        for k, group in self.groups.items():
            on = [s for s in group if not resting[s]]
            if not on:
                continue
            level = max(self.board.level(s) for s in on)
            if level < QUIET and not self.board.sim.hammer_on[on[0]] and not np.any(self.board.sim.stage[on]):
                self.board.rest(on)
            elif not self.held.get(k):
                levels[k] = level, len(on)
        over = self.board.sounding - self.limit
        for k in sorted(levels, key=lambda k: levels[k][0]):
            if over <= 0:
                break
            if self.board.sim.rest_in[self.groups[k][0]]:       # already under its damper
                over -= levels[k][1]
                continue
            self.lay(k, forced=True)
            over -= levels[k][1]
            self.dropped += 1

    def busy(self, load):
        """load: share of the time that the last blocks took. Fewer strings when it is too high."""
        if self.wait > 0:                    # what was damped takes a moment to stop
            self.wait -= 1
        elif load > 0.65:                    # room is left for the next chord
            self.limit, self.wait = max(16, min(self.limit, int(0.55 / load * self.board.sounding))), 4
        elif load < 0.5 and self.limit < self.most:
            self.limit += 1

    @property
    def sounding(self):
        return self.board.sounding

    def _back(self, k):
        """The damper lands, then the key comes back on its rest."""
        for kind, after, size in self.noise.noise.action.back:
            self.later(after, lambda kind=kind, size=size: self.noise.blow(kind, k, size))

    def bend(self, semitones):
        """The keys of these instruments do not bend."""


class LivePiano(Keyboard):
    controls = ("sustain", "sostenuto", "soft")

    def __init__(self, piano, most=130):
        numbers = [k for k, group in piano.groups.items() for _ in group]
        super().__init__(LiveBoard(piano.prepared, numbers), piano.groups, LiveNoise(piano.noise, piano.settings.noise), 21, most)
        self.piano = piano
        self.down = {SUSTAIN: False, SOSTENUTO: False, UNA_CORDA: False}
        self.kept = set()
        # The strings of a key stretch alike: the waves along them are computed on the first, for all of them.
        p, group = self.board.p, {g[0]: len(g) for g in piano.groups.values()}
        if len(p.axial):
            p.axial_law = p.axial_law.copy()
            p.axial_law[:, 2] *= [group.get(s, 0) for s in p.axial[:, 0]]
            self.first = np.isin(p.axial[:, 0], list(group))

    def _apply(self, events):
        for e in events:
            self.board.sim._apply(e)

    def lay(self, k, forced=False):
        """The damper falls on the strings of a key. forced: also where the piano has none."""
        on = [s for s in self.groups[k] if not self.board.sim.resting[s]]
        events = self.piano.damper(0.0, k, True)
        if forced and not events:
            events = [Damp(0.0, s, 0.0, 0.05) for s in self.groups[k]]
        self._apply(e for e in events if e.string in on)

    def note_on(self, note, velocity):
        k = self.key(note)
        if k is None:
            self.refused += 1
            return
        self.held[k] = True
        group, speed = self.groups[k], hammer_speed(velocity)
        self._apply(self.piano.damper(0.0, k, False))
        if self.down[UNA_CORDA] and len(group) == 3:
            group = group[:2]
        self._apply([Strike(0.0, group, speed, self.piano.keys[k].hammer)])
        if len(self.board.p.axial):
            self.board.sim.axial_on[~self.first] = 0
        noise = self.piano.noise
        self.later(noise.bottom_delay(speed), lambda: self.noise.blow("bottom", k, speed / noise.action.bottom_speed))

    def note_off(self, note):
        k = self.key(note)
        if k is None or not self.held.pop(k, False):
            return
        self._back(k)
        if not self.down[SUSTAIN] and k not in self.kept:
            self.lay(k)

    def pedal(self, which, on):
        if self.down[which] == on:
            return
        self.down[which] = on
        if which == SOSTENUTO:
            before, self.kept = self.kept, {k for k, p in self.held.items() if p} if on else set()
            if not on and not self.down[SUSTAIN]:
                for k in before:
                    if not self.held.get(k):
                        self.lay(k)
        elif which == SUSTAIN:
            if on:                           # it holds the keys that are played; the other dampers stay down, unlike on a real piano
                return
            for k in self.groups:
                if not self.held.get(k) and k not in self.kept and not self.board.sim.resting[list(self.groups[k])].all():
                    self.lay(k)

    def control(self, name, value):
        which = {"sustain": SUSTAIN, "sostenuto": SOSTENUTO, "soft": UNA_CORDA}.get(name)
        if which:
            self.pedal(which, value >= 0.5)

    def panic(self):
        self.held.clear()
        self.kept.clear()
        for which in self.down:
            self.down[which] = False
        for k in self.groups:
            self.lay(k, forced=True)


class LiveHarpsichord(Keyboard):
    controls = ("sustain",)

    def __init__(self, harpsichord, most=120):
        groups = {k: tuple(v) for k, v in harpsichord.of_key.items()}
        super().__init__(LiveBoard(harpsichord.prepared, [j.key for j in harpsichord.jacks], REST_LOAD), groups,
                         LiveNoise(harpsichord.noise, harpsichord.settings.noise), 29, most)
        self.harpsichord, self.pedal_down, self.waiting = harpsichord, False, set()

    def lay(self, k, forced=False):
        """The dampers, at once."""
        for s in self.groups[k]:
            self._apply_to(s, k, self.harpsichord.damper(s))

    def _fall(self, k):
        """The jacks of a key fall: each quill passes its string, then its damper lands."""
        for s, quill, damper in self.harpsichord.falls(k):
            self.later(quill, lambda s=s: self._apply_to(s, k, self.harpsichord.brush(s)))
            self.later(damper, lambda s=s: self._apply_to(s, k, self.harpsichord.damper(s)))

    def _apply_to(self, s, k, event):
        if not self.board.sim.resting[s] and not self.held.get(k):       # the key may be down again
            self.board.sim._apply(event)

    def note_on(self, note, velocity):
        k = self.key(note)
        if k is None:
            self.refused += 1
            return
        self.held[k] = token = object()
        self.waiting.discard(k)
        speed = jack_speed(velocity)
        # The jacks of a key do not pluck together: the next choirs come a little later.
        for order, s in enumerate(self.groups[k]):
            if order == 0:
                self._pluck(s, speed)
            else:
                self.later(order * STAGGER / speed, lambda s=s: self.held.get(k) is token and self._pluck(s, speed))
        self.noise.blow("bottom", k, speed / self.harpsichord.noise.action.bottom_speed)

    def _pluck(self, s, speed):
        jack = self.harpsichord.jacks[s]
        release(self.board.sim, self.board.full, s, jack.force, 0.0, QUILL, speed * F_REF / jack.force, jack.pluck)

    def note_off(self, note):
        k = self.key(note)
        if k is None or not self.held.pop(k, None):
            return
        self._back(k)
        if self.pedal_down:                  # no such pedal on the instrument: the fingers hold the keys
            self.waiting.add(k)
        else:
            self._fall(k)

    def control(self, name, value):
        if name == "sustain":
            self.pedal_down = value >= 0.5
            if not self.pedal_down:
                for k in self.waiting:
                    self._fall(k)
                self.waiting.clear()

    def panic(self):
        self.held.clear()
        self.waiting.clear()
        self.pedal_down = False
        for k in self.groups:
            self.lay(k)
