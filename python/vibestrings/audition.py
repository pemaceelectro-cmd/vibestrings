"""Short sounds to judge a preset: a note, or a phrase that suits the instrument. Dry, 48 kHz."""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import cache

import numpy as np
from scipy.signal import resample_poly

from .electric.circuit import Electronics
from .instruments.grand_piano import SUSTAIN, Piano, Press, finish, hammer_speed
from .instruments.fingerboard import FingerboardStrings
from .instruments.harpsichord import Harpsichord, HarpsichordPress, jack_speed
from .instruments.simulator import PreparedStrings, StringSimulator
from .model import harpsichord
from .performance import bowed, plucked, slap
from .performance.fingering import Neck
from .performance.left_hand import highest_stops, touch_range
from .performance.one_note import FS, FS_ELECTRIC, by_ear, over_board, render_note
from .presets import instruments
from .presets.fields import PresetError
from .resonators.modal_body import solid_body

GESTURES = ("pluck", "bow")
WHAT = ("note", "phrase")
LONGEST = 4.0                # s, single notes
PEAK = 0.5                   # every sound is played at this level: listen to the timbre, not to the loudness
NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


@dataclass(frozen=True)
class Request:
    """All that is needed, so that another process can do the work."""
    instrument: dict
    strings: dict            # presets by id
    body: dict
    what: str = "note"
    note: int | None = None  # MIDI; None: the open string, or C4 on a keyboard
    string: int | None = None        # number, from the lowest
    gesture: str = "pluck"
    velocity: int = 90


def note_name(midi):
    return f"{NAMES[midi % 12]}{midi // 12 - 1}"


def note_number(text):
    """MIDI note of a name such as F#3, Bb2 or 60."""
    text = text.strip()
    if text.lstrip("-").isdigit():
        return int(text)
    letter, rest = text[:1].upper(), text[1:]
    if letter not in "ABCDEFG" or not letter:
        raise PresetError(f"{text!r} is not a note: write F#3, Bb2 or a MIDI number")
    step = NAMES.index(letter)
    while rest[:1] in ("#", "b") and rest:
        step += 1 if rest[0] == "#" else -1
        rest = rest[1:]
    if not rest.lstrip("-").isdigit():
        raise PresetError(f"{text!r} is not a note: write F#3, Bb2 or a MIDI number")
    return step + 12 * (int(rest) + 1)


def render(request):
    """Sound of a `Request`, float32, [sample] or, for the keyboards, [sample, channel]."""
    made = instruments.build(request.instrument, request.strings, request.body)
    if made.piano:
        out = _piano(made.piano, request)
    elif made.harpsichord:
        out = _harpsichord(made.harpsichord, request)
    elif request.gesture == "bow":
        if not made.bowed:
            raise PresetError("this instrument has no bow")
        out = _bowed(made.bowed, request)
    else:
        out = _plucked(made.plucked, request)
    top = np.max(np.abs(out))
    if not np.isfinite(top):
        raise PresetError("the simulation is not stable with these values")
    if top == 0:
        raise PresetError("this preset makes no sound")
    return (out * (PEAK / top)).astype(np.float32)


def _place(request, tuning, reach, top_reach):
    """(string, note) of a single note, checked."""
    string, note = request.string, request.note
    if string is not None and not 0 <= string < len(tuning):
        raise PresetError(f"this instrument has {len(tuning)} strings")
    if note is None:
        string = string or 0
        return string, tuning[string]
    if string is None:
        fitting = [s for s, p in enumerate(tuning) if 0 <= note - p <= (top_reach if s == len(tuning) - 1 else reach)]
        if not fitting:
            raise PresetError(f"{note_name(note)} cannot be played: strings go from {note_name(tuning[0])} to "
                              f"{note_name(tuning[-1] + top_reach)}")
        string = fitting[-1]
    if not 0 <= note - tuning[string] <= max(reach, top_reach):
        raise PresetError(f"{note_name(note)} is not on the {note_name(tuning[string])} string")
    return string, note


def _tune(tuning, reach):
    """Notes of a phrase: up the open strings, then a small melody on the highest ones."""
    top = tuning[-1]
    low = [tuning[0], *(p for p in tuning[1:-1])][:5]
    steps = [x for x in (2, 4, 5, 7) if x <= reach]
    return low, [top, *(top + x for x in steps)]


def _faded(x, seconds=0.3):
    n = min(len(x), int(seconds * FS))
    x[-n:] *= 0.5 * (1 + np.cos(np.linspace(0, np.pi, n)))
    return x


def _circuit(p, emf, fs=FS_ELECTRIC):
    return resample_poly(Electronics(p.electric.pickups, p.electric.circuit, fs).process(emf), FS, fs)


def _plucked(p, request):
    if request.what == "note":
        string, note = _place(request, p.tuning, p.reach, p.top_reach)
        fingers = [0] * len(p.strings)
        fingers[string] = note - p.tuning[string]
        p = replace(p, ring=min(p.ring, LONGEST))
        x = render_note((p, string, tuple(fingers), p.force[string] * request.velocity / 100, np.inf, ()))
        x = x.astype(float)
        return _circuit(p, x) if p.electric else x
    low, high = _tune(p.tuning, p.top_reach)
    N = plucked.Note
    notes = [N(0.5 * k, 3.0, q, string=s) for s, (k, q) in enumerate(enumerate(low))]
    notes += [N(0.5 * (len(low) + k), 0.5 if k + 1 < len(high) else 3.0, q, string=len(p.tuning) - 1) for k, q in enumerate(high)]
    if over_board(p) and p.technique == "slap":
        notes = [replace(n, attack=slap.way(n.string, len(p.strings))) for n in notes]
    fs = FS_ELECTRIC if p.electric or 440 * 2 ** ((high[-1] - 69) / 12) > 1300 else FS
    body = solid_body(p.electric.neck, [s.length for s in p.strings]) if p.electric else p.body
    axis = 0 if p.electric else int(p.angle > 0.8)

    @cache
    def tune(string, semitones):
        strings = list(p.strings)
        strings[string] = replace(strings[string], f0=strings[string].f0 * 2 ** (semitones / 12))
        return by_ear(strings, body, axis, fs=fs)[string]

    player = plucked.Player(p.strings, Neck(p.tuning, p.hand, p.reach, p.top_reach, skip=0.0), p.force, p.from_bridge, p.profile,
                            p.angle, p.damping, tune=tune if p.by == "fret" and not over_board(p) else None)
    events, end = player.phrase(notes, 0.55, fretted=p.by == "fret")
    strings, events, highest = highest_stops(events, p.strings, 100.0, by=p.by)
    if over_board(p):
        e = p.electric
        board = FingerboardStrings(strings, fs, e.neck, e.pickups, e.board, p.from_bridge, highest,
                                   full=[s.length for s in p.strings], fretted=p.by == "fret")
        return _faded(_circuit(p, board.render(int((end + 0.5) * fs), events), fs))
    prepared = PreparedStrings(strings, fs, body, [min(p.from_bridge / s.length, 0.45) for s in strings], highest=highest,
                               tuning_axis=axis, pickups=p.electric.pickups if p.electric else (), touch_range=touch_range(events, strings))
    simulator = StringSimulator(prepared)
    sound, _ = simulator.render(int((end + 0.5) * fs), events)
    if p.electric:
        return _faded(_circuit(p, simulator.emf, fs))
    return _faded(resample_poly(sound, FS, fs) if fs != FS else sound.astype(float))


def _bowed(style, request):
    player, level, N = style.player, request.velocity / 90, bowed.Note
    if request.what == "note":
        string, note = _place(request, player.open, player.reach, player.top_reach)
        return _once_corrected(player, [N(note, 1.0, level, string=string)], 2.0, 1.0)
    low, high = _tune(player.open, player.top_reach)
    notes = [N(q + 2, 0.5, level, string=s) for s, q in enumerate(low)]
    notes += [N(q, 0.5 if k + 1 < len(high) else 1.5, level, slur=k % 2 == 1, string=3) for k, q in enumerate(high[1:])]
    return _once_corrected(player, notes, 0.8, 0.8)


def _once_corrected(player, notes, beat, ring):
    """The phrase after a single take to tune the finger: `Player.phrase` listens longer."""
    events, end = player.bow_phrase(notes, beat, 0)
    if player.rehearsals:
        off = np.clip(player._errors(notes, beat, player.play(events, end + 0.1)), -35, 35)
        events, end = player.bow_phrase(notes, beat, 0, off)
    return player.play(events, end + ring)


def _piano(settings, request):
    speed = hammer_speed(request.velocity)
    if request.what == "note":
        key = (60 if request.note is None else request.note) - 20
        if not 1 <= key <= 88:
            raise PresetError("the piano goes from A0 to C8")
        return finish(Piano((key,), settings=settings).render([Press(0.02, 3.0, key, speed)], stereo=True))
    chord = [28, 40, 44, 47, 52, 56, 59, 64]            # C2, then C major up to C5
    presses = [Press(0.02 + 0.22 * k, 3.2, key, speed) for k, key in enumerate(chord)]
    return finish(Piano(chord, settings=settings).render(presses, [(0.0, SUSTAIN, 127), (3.4, SUSTAIN, 0)], stereo=True))


def _harpsichord(settings, request):
    speed, low = jack_speed(request.velocity), harpsichord.LOWEST
    if request.what == "note":
        key = (60 if request.note is None else request.note) - low + 1
        if key not in harpsichord.KEYS:
            raise PresetError(f"the harpsichord goes from {note_name(low)} to {note_name(low + 60)}")
        return finish(Harpsichord((key,), settings).render([HarpsichordPress(0.1, 3.0, key, speed)], stereo=True))
    notes = [48, 60, 64, 67, 72, 71, 72, 74, 76, 79, 84]          # C3, a broken chord, then a melody above it
    keys = [n - low + 1 for n in notes]
    presses = [HarpsichordPress(0.1 + 0.2 * k, 2.0 if k < 4 else 0.28 + 0.2 * k, key, speed) for k, key in enumerate(keys[:-1])]
    presses += [HarpsichordPress(2.1, 4.0, key, speed) for key in (keys[0], keys[2], keys[3], keys[-1])]
    return finish(Harpsichord(keys, settings).render(presses, stereo=True))
