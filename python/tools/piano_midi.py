"""Play a MIDI file on the grand piano, dry.

Usage: python python/tools/piano_midi.py INPUT.mid OUTPUT.wav [--transpose SEMITONES]
           [--seconds N] [--una-corda] [--only-played]
Output: 48 kHz / 32-bit float WAV, stereo: two microphones above the soundboard. Keys from C#6 on are computed at 96 kHz, the rest at 48. All the tracks are played on one piano,
except the percussion channel. The whole piece is one run of one instrument: strings keep
their motion between notes and ring through the soundboard. The three pedals are read from
the file (controllers 64, 66, 67). Strings that are not played are left out when the
sustain pedal is not used, as their dampers keep them still, or with --only-played.
"""
from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")       # small matrices: threads only cost time

import argparse
from dataclasses import dataclass

import numpy as np
import soundfile as sf
from midi_score import read_midi
from scipy.signal import resample_poly

from vibestrings.calibration.pitch import unison_offsets
from vibestrings.exciters.action_noise import ActionNoise
from vibestrings.exciters.hammer import Strike
from vibestrings.exciters.pluck import Damp
from vibestrings.instruments.simulator import AxialWaves, PreparedStrings, StringSimulator
from vibestrings.model.piano import KEYS, LAST_WOUND, make_key
from vibestrings.resonators.modal_body import piano_like_body

FS, FS_OUT = 48000, 48000
FIRST_FAST = 65          # keys from here on are computed at 2 FS, their strings are short
LAST_AXIAL = 45          # F4: higher up, the waves along the strings are too short and too weak
# Share of the change of tension that pushes the bridge across the board, wound strings (on
# the bass bridge) and plain ones: set on the phantom partials of recorded notes.
AXIAL_SHARE = (0.8, 0.15)
SUSTAIN, SOSTENUTO, UNA_CORDA = 64, 66, 67


@dataclass(frozen=True)
class Press:
    """One key pressed."""
    start: float
    end: float
    key: int                 # 1 to 88
    speed: float             # hammer speed, m/s


def hammer_speed(velocity):
    """0.3 m/s at velocity 0, 1.2 at 64, 5 at 127, the highest speed seen by Askenfelt and Jansson."""
    return 0.3 * (5.0 / 0.3) ** (velocity / 127)


class Piano:
    def __init__(self, keys, silent=(), fs=FS):
        """keys: complete keys. silent: keys never struck, with one string each to ring along."""
        self.fs, self.keys, self.strings, self.groups = fs, {}, [], {}
        numbers, position = [], []
        for n in sorted(set(keys) | set(silent)):
            key = make_key(n)
            strings = key.strings if n in set(keys) else key.strings[:1]
            self.keys[n] = key
            self.groups[n] = tuple(range(len(self.strings), len(self.strings) + len(strings)))
            self.strings += strings
            numbers += [n] * len(strings)
            position += [key.strike] * len(strings)
        body = piano_like_body(numbers)
        first_fast = sum(n < FIRST_FAST for n in numbers)
        offsets = unison_offsets(self.strings, self.groups.values(), body, fs, first_fast=first_fast)
        rung = {i for n in keys if n <= LAST_AXIAL for i in self.groups[n]}
        axial = None
        if rung and any(AXIAL_SHARE):
            rung = tuple(sorted(rung))
            axial = AxialWaves(rung, tuple(AXIAL_SHARE[numbers[i] > LAST_WOUND] for i in rung))
        self.noise = ActionNoise(fs)
        self.prepared = PreparedStrings(self.strings, fs, body, position, tuning_cents=offsets,
                                        fast=len(numbers) - first_fast, planar=True, axial=axial)

    def damper(self, time, key, down):
        """Events that lay the damper of a key on its strings, or lift it."""
        if not self.keys[key].damped:
            return []
        # Decay time to -60 dB under the damper: assumed, 0.5 s in the bass, 0.12 s at the top.
        absorb = 1 - 10 ** (-3 / (self.strings[self.groups[key][0]].f0 * np.interp(key, (1, 69), (0.5, 0.12))))
        return [Damp(time, s, 0.0, absorb if down else 0.0) for s in self.groups[key]]

    def events(self, presses, pedals=()):
        """pedals: (time, controller, value). A pedal is down from 64."""
        moves = [(p.start, 2, p) for p in presses] + [(p.end, 1, p) for p in presses]
        moves += [(t, 0, (c, v >= 64)) for t, c, v in pedals]
        out = [e for k in self.keys for e in self.damper(0.0, k, True)]
        held, kept, down = {}, set(), {SUSTAIN: False, SOSTENUTO: False, UNA_CORDA: False}
        for time, kind, what in sorted(moves, key=lambda m: m[:2]):
            if kind == 0:
                pedal, on = what
                if down[pedal] == on:
                    continue
                down[pedal] = on
                if pedal == SOSTENUTO:
                    before, kept = kept, set(k for k, p in held.items() if p) if on else set()
                    if not on and not down[SUSTAIN]:
                        for k in before - {k for k, p in held.items() if p}:
                            out += self.damper(time, k, True)
                elif pedal == SUSTAIN:
                    for k in self.keys:
                        if not held.get(k) and k not in kept:
                            out += self.damper(time, k, not on)
            elif kind == 1:
                if held.get(what.key) is what:                # not pressed again since
                    held[what.key] = None
                    if not down[SUSTAIN] and what.key not in kept:
                        out += self.damper(time, what.key, True)
            else:
                held[what.key] = what
                group = self.groups[what.key]
                if down[UNA_CORDA] and len(group) == 3:       # the hammer misses one string
                    out += self.damper(time, what.key, False)
                    group = group[:2]
                out.append(Strike(time, group, what.speed, self.keys[what.key].hammer))
        return out

    def render(self, presses, pedals=(), seconds=None, stereo=False, noise=1.0):
        """Sound at 1 m scale, [sample] or, in stereo, [sample, left and right microphone].
        noise: level of the noise of the keys."""
        end = seconds or max(p.end for p in presses) + 1.5
        simulator = StringSimulator(self.prepared)
        sound, _ = simulator.render(int(end * self.fs), self.events(presses, pedals))
        if simulator.counters[0] or not np.all(np.isfinite(sound)):
            raise RuntimeError("the hammer contact did not converge")
        out = np.stack([sound + simulator.side, sound - simulator.side], 1)
        if noise:
            out += self.noise.render(len(out), [(p.start, p.end, p.key, p.speed) for p in presses], noise)
        return out if stereo else out.mean(1)


def finish(sound, fade=0.5):
    """Sound at FS_OUT, faded at the end."""
    out = resample_poly(sound, FS_OUT, FS) if FS != FS_OUT else sound.copy()
    n = min(len(out), int(fade * FS_OUT))
    out[-n:] = (out[-n:].T * 0.5 * (1 + np.cos(np.linspace(0, np.pi, n)))).T
    return out


def load(path, transpose=0, seconds=None):
    """(presses, pedals) of a MIDI file, from the first note on."""
    pedals = []
    notes, tempo, division, _ = read_midi(path, pedals)
    if not notes:
        raise ValueError(f"{path}: no notes")

    def at(tick):
        total = 0.0
        for (a, pace), (b, _) in zip([(0, 0.5)] + tempo, tempo + [(np.inf, 0)]):
            if tick > a:
                total += (min(tick, b) - a) * pace / division
        return total

    first = at(notes[0].on) - 0.02
    presses = [Press(at(n.on) - first, at(n.off) - first, n.pitch - 20 + transpose, hammer_speed(n.velocity))
               for n in notes]
    if seconds:
        presses = [p for p in presses if p.start < seconds]
    outside = [p.key for p in presses if p.key not in KEYS]
    if outside:
        raise ValueError(f"{len(outside)} notes are outside the 88 keys of the piano")
    return presses, sorted((max(0.0, at(t) - first), c, v) for t, c, v in pedals)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("midi")
    parser.add_argument("wav")
    parser.add_argument("--transpose", type=int, default=0)
    parser.add_argument("--seconds", type=float, help="play only the notes that start before")
    parser.add_argument("--una-corda", action="store_true", help="soft pedal down all along")
    parser.add_argument("--only-played", action="store_true", help="leave out the strings that are not played")
    args = parser.parse_args()
    presses, pedals = load(args.midi, args.transpose, args.seconds)
    if args.una_corda:
        pedals = [(0.0, UNA_CORDA, 127)] + [p for p in pedals if p[1] != UNA_CORDA]
    used = any(c == SUSTAIN and v >= 64 for _, c, v in pedals)
    piano = Piano({p.key for p in presses}, KEYS if used and not args.only_played else ())
    out = finish(piano.render(presses, pedals, stereo=True))
    sf.write(args.wav, 0.89 * out / np.max(np.abs(out)), FS_OUT, subtype="FLOAT")
    print(f"{args.wav}: {len(presses)} notes, {len(piano.strings)} strings, {len(out) / FS_OUT:.1f} s")


if __name__ == "__main__":
    main()
