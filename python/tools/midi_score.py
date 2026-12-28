"""The command line shared by play_midi.py (bow) and pluck_midi.py (plucked strings), and the bodies that it can change.

The reading of the score and the choice of the strings are in `vibestrings.performance.score`.
"""
from __future__ import annotations

import argparse

from vibestrings.performance.score import Sound, choose_strings, load, read_midi, steady  # noqa: F401
from vibestrings.resonators import modal_body


def options(text, instruments, default):
    """The command line shared by both players."""
    p = argparse.ArgumentParser(description=text.split("\n")[0])
    p.add_argument("midi")
    p.add_argument("wav")
    p.add_argument("--instrument", choices=list(instruments), default=default)
    p.add_argument("--transpose", type=int, default=0, metavar="SEMITONES")
    p.add_argument("--bars", type=int, help="play only the first bars")
    p.add_argument("--voices", type=int, nargs="+", metavar="N",
                   help="play only these tracks (1 is the first one that has notes)")
    p.add_argument("--skip-unplayable", action="store_true",
                   help="leave out the notes that the hand cannot take, instead of stopping")
    bridge = p.add_argument_group("bridge (not for the guitar)")
    bridge.add_argument("--bridge-mass", type=float, default=1.0, metavar="FACTOR")
    bridge.add_argument("--bridge-stiffness", type=float, default=1.0, metavar="FACTOR")
    bridge.add_argument("--mute", type=float, default=0.0, metavar="GRAMS",
                        help="mass clamped on top of the bridge")
    return p


BODIES = {"violin": (modal_body.VIOLIN, modal_body.violin_like_body),
          "viola": (modal_body.VIOLA, modal_body.viola_like_body),
          "cello": (modal_body.CELLO, modal_body.cello_like_body),
          "bass": (modal_body.CONTRABASS, modal_body.contrabass_like_body)}


def chosen_body(args):
    """The body with the bridge asked for, or None to keep the usual one."""
    if (args.bridge_mass, args.bridge_stiffness, args.mute) == (1.0, 1.0, 0.0):
        return None
    if args.instrument not in BODIES:
        raise ValueError(f"the bridge of the {args.instrument} cannot be changed")
    spec, make = BODIES[args.instrument]
    return make(4, bridge=spec.bridge.changed(args.bridge_mass, args.bridge_stiffness,
                                              args.mute / 1000))
