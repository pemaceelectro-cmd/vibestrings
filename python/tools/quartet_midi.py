"""Write the piece of render_quartet.py as a MIDI file of four tracks, for render_ensemble.py.

Usage: python python/tools/quartet_midi.py OUTPUT.mid [FIRST_BAR LAST_BAR]
Dynamics become velocities. The slurs and the staccato bow of the quartet have no place in a MIDI file: the short notes are only shorter.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

import numpy as np
from render_quartet import DYNAMICS, NOTE, PARTS, STEPS, TEMPO

DIVISION = 480


def _length(x):
    out = [x & 127]
    while x := x >> 7:
        out.insert(0, x & 127 | 128)
    return bytes(out)


def _track(events):
    body, now = b"", 0
    for tick, message in sorted(events, key=lambda e: e[0]):
        body += _length(tick - now) + message
        now = tick
    body += b"\x00\xff\x2f\x00"
    return b"MTrk" + struct.pack(">I", len(body)) + body


def midi(first=1, last=26):
    """The bytes of the file."""
    tempo = []
    for eighth in range((last - first + 1) * 8):
        pace = np.interp(first + eighth / 8, *zip(*TEMPO))
        tempo.append((eighth * DIVISION // 2, b"\xff\x51\x03" + int(pace * 1e6).to_bytes(3, "big")))
    tracks = [_track(tempo)]
    for name, _, text, *_ in PARTS:
        events, beat = [], 0.0
        for bar, tokens in enumerate(text.split("|")[first - 1:last], first):
            for token in tokens.split():
                whole, step, sign, octave, length, mark = NOTE.match(token).groups()
                beats = float(length or 0.5)
                if whole != "R":
                    pitch = STEPS[step] + {"#": 1, "b": -1, "": 0}[sign] + 12 * (int(octave) + 1)
                    level = np.interp(first + beat / 4, *zip(*DYNAMICS[name]))
                    velocity = int(np.clip(30 + 66 * (level - 0.5) / 0.9, 20, 96))        # no grip, which starts above 96
                    on, off = round(beat * DIVISION), round((beat + beats * (0.7 if mark == "." else 1.0)) * DIVISION)
                    events += [(off, bytes([0x80, pitch, 0])), (on, bytes([0x90, pitch, velocity]))]
                beat += beats
        tracks.append(_track(events))
    return b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), DIVISION) + b"".join(tracks)


if __name__ == "__main__":
    Path(sys.argv[1]).write_bytes(midi(*map(int, sys.argv[2:4])))
