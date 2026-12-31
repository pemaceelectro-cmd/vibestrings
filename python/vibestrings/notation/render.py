"""Plays staves of a MusicXML score on one instrument, offline, and writes 48 kHz / 24-bit WAV files.

The recording starts `LEAD` before the first bar asked for, whatever the staff: the staves of a score, played one by one, stay together.
"""
from __future__ import annotations

import itertools
import multiprocessing
import os
import pickle
import re
import wave
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from functools import lru_cache, partial

import numpy as np
from scipy.signal import resample_poly

from ..acoustics.room_reverb import place
from ..acoustics.scene import ROOMS
from ..electric.circuit import Electronics
from ..ensemble.render import leave_with_parent
from ..instruments.grand_piano import SOSTENUTO, SUSTAIN, UNA_CORDA, Piano, Press, finish, hammer_speed
from ..instruments.harpsichord import Harpsichord, HarpsichordPress, jack_speed
from ..model import harpsichord
from ..performance import bowing
from ..performance.fingering import Neck, describe
from ..performance.one_note import FS_ELECTRIC, render_note
from ..performance.one_note import FS as FS_PLUCKED
from ..performance.score import choose_strings, plan
from ..progress import Course
from . import musicxml, pedals, wood
from .human import bowing_of, humanize
from .interpret import Reading, interpret
from .musicxml import QUARTER, ScoreError

FS = 48000
SAME = 0.01                      # s: two plucked notes whose lengths differ by less than about this are one computation
SCENE = 12.0                     # s, least length of a passage of a keyboard
TAIL, OPEN_TAIL = 1.5, 5.0       # s, kept after a passage of a keyboard: with dampers, and for the high strings of a piano that have none
# Mute: 6.44 g on the bridge of 2.4 g of a violin, a classic ebony mute weighed by the source of docs/ALGORITHMS.md. A heavier bridge has a
# heavier mute, by this power of its mass (assumed): 8 g on a viola, 22 g on a cello, 44 g on a double bass.
MUTE, MUTED_BRIDGE, MUTE_GROWTH = 6.44e-3, 2.4e-3, 0.6
# Level of the muted notes. The mass alone changes the colour and hardly the level; a real mute also makes the instrument softer.
MUTED_LEVEL = 10 ** (-8 / 20)
PEDALS = {pedals.SUSTAIN: SUSTAIN, pedals.SOSTENUTO: SOSTENUTO, pedals.UNA_CORDA: UNA_CORDA}
LEAD = 0.2                       # s before the first note
PEAK = 10 ** (-1 / 20)           # of the file
DRY = "dry"
PLACES = (DRY, *ROOMS)
DISTANCE = 0.32                  # of the microphones, share of the length of the room: near, as for the quartet
# Names of the parts, in English, French, German and Italian; the first that fits is taken.
NAMES = (
    (r"double ?bass|contrabass|contreb|kontrab|string bass|\bcb\b", "contrabass"),
    (r"violoncel|\bcell[oi]\b|\bvlc\b|\bvc\b", "cello"),
    (r"harpsi|clavec|cembal|spinet|epinette", "harpsichord"),
    (r"viol[ao]n|\bvln?\b|\bvni\b|geige|fiddle|\bviolin[oi]\b", "violin"),
    (r"\bviole?\b|\bviolas?\b|bratsche|\balti?o?s?\b|\bvla\b", "viola"),
    (r"slap", "slap_bass"),
    (r"fretless", "fretless_bass"),
    (r"(elec|elek|elet).*bass|bass.*(guitar|gitar|chitar|elec|elek)|guitare basse|\bbasse?\b", "split_coil_bass"),
    (r"(elec|elek|elet|él|jazz|dist|overdr).*(guit|gitar|chitar)", "electric_single_coils"),
    (r"(folk|acoustic|steel|acoust).*(guit|gitar)", "folk_guitar"),
    (r"guit|gitar|chitar|luth?e|laute|harp", "classical_guitar"),
    (r"piano|klavier|keyboard|pianoforte", "grand_piano"),
)
SOUNDS = (("strings.violin", "violin"), ("strings.viola", "viola"), ("strings.cello", "cello"), ("strings.contrabass", "contrabass"),
          ("pluck.bass.acoustic", "contrabass"), ("pluck.bass.fretless", "fretless_bass"), ("pluck.bass", "split_coil_bass"),
          ("pluck.guitar.electric", "electric_single_coils"), ("pluck.guitar.steel", "folk_guitar"), ("pluck.guitar.acoustic", "folk_guitar"),
          ("pluck.guitar", "classical_guitar"), ("pluck.harpsichord", "harpsichord"), ("keyboard.harpsichord", "harpsichord"), ("keyboard.piano", "grand_piano"))
PROGRAMS = {7: "harpsichord", 25: "classical_guitar", 26: "folk_guitar", 27: "electric_humbuckers", 28: "electric_single_coils", 29: "electric_single_coils",
            30: "electric_humbuckers", 31: "electric_humbuckers", 33: "contrabass", 34: "split_coil_bass", 35: "two_coil_bass", 36: "fretless_bass",
            37: "slap_bass", 38: "slap_bass", 41: "violin", 42: "viola", 43: "cello", 44: "contrabass"}


def suggest(staff):
    """Id of the instrument that suits a staff: by its name, its sound, its MIDI program, else its range."""
    name = staff.part.name.lower()
    found = next((id_ for pattern, id_ in NAMES if re.search(pattern, name)), None)
    found = found or next((id_ for sound, id_ in SOUNDS if staff.part.sound.startswith(sound)), None)
    found = found or PROGRAMS.get(staff.part.program)
    if found is None and staff.part.staves > 1:
        found = "grand_piano"
    if found is None:
        middle = (staff.lowest + staff.highest) / 2
        found = ("violin" if staff.lowest >= 55 else "viola" if staff.lowest >= 48 and middle >= 57 else "cello" if staff.lowest >= 36 else "contrabass")
    return found


@dataclass(frozen=True)
class Request:
    """All that is needed, so that another process can do the work."""
    path: str
    staves: tuple                # numbers in `Score.staves`
    instrument: dict             # presets: the instrument, its strings by id, its body
    strings: dict
    body: dict
    reading: Reading = Reading()
    place: str = DRY             # one of PLACES


@dataclass
class Result:
    sound: np.ndarray            # [sample] or [sample, left and right], at PEAK, or less with a mute
    notes: int
    refused: list = field(default_factory=list)      # notes that the instrument cannot play
    moved: int = 0               # semitones
    remarks: list = field(default_factory=list)      # what is written and not played

    ways: dict = field(default_factory=dict)         # notes by technique, apart from the plain bow
    tempo: str = ""              # what was understood in the score
    pedals: dict = field(default_factory=dict)       # how many times each one goes down

    @property
    def seconds(self):
        return len(self.sound) / FS

    def report(self):
        """What the person should know, in a few sentences."""
        out = [f"{self.notes} notes, {int(self.seconds // 60)} min {self.seconds % 60:02.0f} s"]
        if self.ways:
            out.append("of which " + ", ".join(f"{count} {name}" for name, count in self.ways.items()))
        if self.tempo:
            out.append(self.tempo)
        if self.pedals:
            out.append("pedal: " + ", ".join(f"{name} {count}" for name, count in self.pedals.items()) + " times down")
        if self.moved:
            out.append(f"moved by {self.moved:+d} semitones to fit the instrument")
        if self.refused:
            names = describe(self.refused[:8]) + (" ..." if len(self.refused) > 8 else "")
            out.append(f"{len(self.refused)} notes cannot be played and are left out: {names}")
        if self.remarks:
            out.append(f"written but played without: {', '.join(self.remarks)}")
        return "; ".join(out)


def _range(made):
    if made.piano:
        return 21, 108
    if made.harpsichord:
        return harpsichord.LOWEST, harpsichord.LOWEST + 60
    if made.bowed:
        return made.bowed.player.open[0], made.bowed.player.open[-1] + made.bowed.player.top_reach
    return made.plucked.tuning[0], made.plucked.tuning[-1] + made.plucked.top_reach


def _fit(notes, lowest, highest):
    """Semitones, whole octaves, that bring the most notes in the range; 0 if they all are."""
    pitches = np.array([n.pitch for n in notes])
    outside = {12 * k: int(np.sum((pitches + 12 * k < lowest) | (pitches + 12 * k > highest))) for k in range(-4, 5)}
    return min(outside, key=lambda k: (outside[k], abs(k), k))


def muted_body(body):
    """The preset of a body of the violin family with a mute on its bridge."""
    bridge = body["parameters"]["bridge"]
    return {**body, "parameters": {**body["parameters"], "bridge": {**bridge, "mute_kg": bridge["mute_kg"] + MUTE * (bridge["mass_kg"] / MUTED_BRIDGE) ** MUTE_GROWTH}}}


def render(request, say=lambda text: None, workers=None):
    """`Result` of a `Request`. ScoreError or PresetError if it cannot be played."""
    from ..presets import instruments        # it needs the whole engine: not to read a score

    made = instruments.build(request.instrument, request.strings, request.body)
    if request.place not in PLACES:
        raise ScoreError(f"the place is one of: {', '.join(PLACES)}")
    kind = "keys" if made.piano or made.harpsichord else "bowed" if made.bowed else "plucked"
    say("Reading the score")
    played = interpret(musicxml.read(request.path), request.staves, request.reading, kind)
    who = request.reading.human, request.staves, request.reading.seed
    humanize(played, who[0], kind, *who[1:])
    lowest, highest = _range(made)
    moved = request.reading.transpose
    if moved is None:
        moved = _fit(played.notes, lowest, highest)
    for n in played.notes:
        n.pitch += moved
    refused = [n for n in played.notes if not lowest <= n.pitch <= highest]
    played.notes = [n for n in played.notes if lowest <= n.pitch <= highest]
    if not played.notes:
        raise ScoreError("no note of this staff is in the range of the instrument")
    count, share = len(played.notes), 1.0
    course = Course(say, 1.03 * count)           # the rest is for the end
    ways = Counter(n.technique for n in played.notes if n.technique)
    ways += Counter({"with the mute": sum(n.mute for n in played.notes)})
    workers = workers or os.cpu_count() or 1
    with ProcessPoolExecutor(workers, mp_context=multiprocessing.get_context("spawn"), initializer=leave_with_parent) as pool:
        if kind == "keys":
            sound, first, lost = _keys(made, played, pool, course)
        elif kind == "bowed":
            sound, first, lost, share = _bowed(made, lambda: instruments.build(request.instrument, request.strings, muted_body(request.body)), played, pool, workers, course, who)
        else:
            sound, first, lost = _plucked(made, played, pool, course)
    if not np.all(np.isfinite(sound)):
        raise ScoreError("the simulation is not stable with this instrument")
    # Silence before the first note of this staff, if the others have begun.
    origin = played.strict(played.start) - LEAD
    shift = round((first - origin) * FS)
    sound = np.concatenate([np.zeros((max(0, shift), *sound.shape[1:])), sound[max(0, -shift):]])
    if request.place != DRY:
        course.stage(0)("Putting it in the room")
        sound = in_room(sound, request.place)
    top = np.max(np.abs(sound))
    if not top:
        raise ScoreError("this staff makes no sound")
    refused = sorted(refused + lost, key=lambda n: n.on)
    return Result((sound * (share * PEAK / top)).astype(np.float32), count - len(lost), refused, moved, played.remarks, dict(ways), played.tempo,
                  dict(Counter(name for _, name, down in played.pedals if down)) if made.piano else {})


def _groups(notes):
    return [list(g) for _, g in itertools.groupby(sorted(notes, key=lambda n: (n.on, n.pitch)), key=lambda n: n.on)]


def _strings(groups, tuning, reach, top_reach):
    """String numbers of a tablature, 1 for the highest, where this instrument can follow them."""
    for g in groups:
        asked = [len(tuning) - n.string if n.string else None for n in g]
        for n, s in zip(g, asked):
            fits = s is not None and 0 <= s < len(tuning) and asked.count(s) == 1 and 0 <= n.pitch - tuning[s] <= (top_reach if s == len(tuning) - 1 else reach)
            n.string = s if fits else None


def _limit(notes, tuning):
    """A finger does not go under the open string."""
    for n in notes:
        n.bends = [(t, max(x, tuning[n.string] - n.pitch)) for t, x in n.bends]


def _harmonics(notes, tuning, remarks):
    """The pitch written is the one heard. On an open string if it has this partial, else two octaves above a stopped note."""
    for n in notes:
        if not n.harmonic:
            continue
        heard, n.harmonic, n.string = n.pitch, 0, None
        found = [(h, s) for s, low in enumerate(tuning) for h in (2, 3, 4, 5) if abs(heard - low - 12 * np.log2(h)) < 0.3]
        if found:
            n.harmonic, n.string = min(found)
            n.pitch = tuning[n.string]
        elif heard - 24 > tuning[0]:
            n.harmonic, n.pitch = 4, heard - 24
        else:
            remarks.append("harmonics too low for the instrument")
        n.bends = [] if n.harmonic else n.bends


def _bowed(made, muted, played, pool, workers, course, who):
    """Notes without the mute, then with it: another bridge is another instrument, and the two sounds are added.
    Also gives how much the mute lowers the peak, so that a staff with the mute from end to end is not brought back to full level."""
    found, lost, levels = [], [], []
    for mute, each in ((False, lambda: made), (True, muted)):
        notes = [n for n in played.notes if n.mute == mute]
        if notes:
            sounds, out = _with_a_bridge(each(), notes, played, pool, workers, course, who)
            found += sounds
            levels += [MUTED_LEVEL if mute else 1.0] * len(sounds)
            lost += out
    if not found:
        raise ScoreError("no note of this staff can be played on this instrument")
    first = min(start for _, start in found)
    at = [round((start - first) * FS) for _, start in found]
    full, out = np.zeros((2, max(k + len(x) for k, (x, _) in zip(at, found))))
    for k, (x, _), level in zip(at, found, levels):
        full[k:k + len(x)] += x
        out[k:k + len(x)] += level * x
    return out, first, lost, np.max(np.abs(out)) / max(np.max(np.abs(full)), 1e-30)


def _with_a_bridge(made, notes, played, pool, workers, course, who):
    """[(sound, its first instant)] and the notes left out. The bow plays its notes in passages; those that are plucked or played with the wood take one computation each."""
    (style, seed), seconds = bowing_of(made.bowed, *who), played.seconds
    p = style.player
    plucked = [n for n in notes if n.technique == "pizzicato"]
    struck = [n for n in notes if n.technique in wood.TECHNIQUES]
    notes = [bowing.Bowed(**vars(n)) for n in notes if n.technique != "pizzicato" and n.technique not in wood.TECHNIQUES]
    for n in notes + plucked + struck:
        n.string = None                          # the numbers of a tablature are for another instrument
    found, lost = [], []
    if notes:
        _harmonics(notes, p.open, played.remarks)
        groups = _groups(notes)
        lost += choose_strings(groups, Neck(p.open, style.hand, p.reach, p.top_reach), played.bar, True, _second(played.strict))
        if groups:
            _limit([n for g in groups for n in g], p.open)
            bowing.schedule(groups, seconds, QUARTER, style)
            say = course.stage(sum(map(len, groups)))
            say(f"{sum(map(len, groups))} notes for the bow")
            x, first, *_ = bowing.perform(groups, seconds, played.bar, style, pool, workers, lambda k, n, share: say(f"Passage {k} of {n} played", share), seed)
            found.append((x, first))
    for some, play in ((plucked, partial(_one_by_one, made.plucked)), (struck, partial(_with_the_wood, made))):
        for n in some:
            n.harmonic = 0
        groups = _groups(some)
        lost += _neck(groups, made.plucked, played) if groups else []
        if groups:
            _limit([n for g in groups for n in g], p.open)
            found.append(play(groups, played, pool, course))
    return found, lost


def _second(seconds):
    """Ticks per second at the start of the piece."""
    return QUARTER / (seconds(QUARTER) - seconds(0))


def _bind(notes, apart):
    """Notes that the left hand makes alone become bends of the one before: hammer-ons, pull-offs, slides, short slurs.
    apart: (tick, pitch) of the notes that keep their own pluck."""
    out, chain = [], {}                          # chain: last note of a voice, and the plucked one it hangs on
    onsets = {}
    for n in notes:
        onsets.setdefault((n.voice, n.on), []).append(n)
    for (voice, on), g in sorted(onsets.items(), key=lambda x: (x[0][1], x[0][0])):
        n, before = g[0], chain.pop(voice, None)
        if len(g) > 1:
            out += g
            continue
        if before is not None:
            last, root = before
            tied = (last.legato and abs(n.pitch - last.pitch) <= 5 or last.slide) and last.off >= on - QUARTER // 16
            if tied and 0 < abs(n.pitch - root.pitch) <= 12 and (on, n.pitch) not in apart:
                up = n.pitch - root.pitch
                root.bends = [b for b in root.bends if b[0] < on] + [(on, up)] + [(t, x + up) for t, x in n.bends if t > on]
                root.off = max(on + 1, n.off)
                chain[voice] = n, root
                continue
        out.append(n)
        chain[voice] = n, n
    return out


def _neck(groups, p, played):
    """Strings of the notes of a plucked instrument; returns those that cannot be played, which are taken out."""
    return choose_strings(groups, Neck(p.tuning, p.hand, p.reach, p.top_reach, skip=0.0), played.bar, True, _second(played.strict))


def _plucked(made, played, pool, course):
    p, apart = made.plucked, set()
    pitches = {(n.on, n.pitch) for n in played.notes}
    while True:
        groups = _groups(_bind([replace(n) for n in played.notes], apart))
        _strings(groups, p.tuning, p.reach, p.top_reach)
        lost = _neck(groups, p, played)
        # A pull-off under the open string, or a note over the last fret: it is plucked, and the hand thinks again.
        wrong = {(t, n.pitch + x) for g in groups for n in g for t, x in n.bends
                 if not 0 <= n.pitch + x - p.tuning[n.string] <= (p.top_reach if n.string == len(p.tuning) - 1 else p.reach)}
        wrong = wrong & pitches - apart
        if not wrong:
            break
        apart |= wrong
    if not groups:
        raise ScoreError("no note of this staff can be played on this instrument")
    _limit([n for g in groups for n in g], p.tuning)
    return *_one_by_one(p, groups, played, pool, course), lost


def _from_below(job):
    """A string is prepared at the lowest note of its job, and starts at the height of the first one: a curve goes up better than down."""
    p, string, fingers, force, stop, bends = job
    low = min([0, *(x for _, x in bends)])
    if low < 0:
        fingers = tuple(x + low * (s == string) for s, x in enumerate(fingers))
        bends = ((0.006, -low), *((t, x - low) for t, x in bends if t > 0.012))
    return p, string, fingers, force, stop, bends


def _note(job):
    """One plucked note with what the left hand adds. High on a thick string the curve may not fit: each pitch then has its own pluck."""
    try:
        return render_note(_from_below(job))
    except ValueError:
        p, string, fingers, force, stop, bends = job
        if not bends:
            raise
    steps = [(0.0, 0)]
    for t, x in bends:
        if t - steps[-1][0] > 0.08:
            steps.append((t, x))
        else:                                    # too short for a pluck
            steps[-1] = steps[-1][0], x if len(steps) > 1 else steps[-1][1]
    ends, out, fs = [*(t for t, _ in steps[1:]), stop], None, FS_ELECTRIC if p.electric else FS_PLUCKED
    for (t, x), end in zip(steps, ends):
        there = tuple(max(0, y + x) if s == string else y for s, y in enumerate(fingers))
        sound, at = render_note((p, string, there, force * (1.0 if t == 0 else 0.7), max(0.05, end - t), ())), int(t * fs)
        whole = np.zeros((*sound.shape[:-1], max(at + sound.shape[-1], 0 if out is None else out.shape[-1])), sound.dtype)
        whole[..., at:at + sound.shape[-1]] = sound
        if out is not None:
            whole[..., :out.shape[-1]] += out
        out = whole
    return out


def _once(pool, work, jobs, chunk):
    """The result of each job, in order. Two notes alike, as in a passage that is repeated, are one computation."""
    keys = [pickle.dumps(j) for j in jobs]
    left, different = Counter(keys), dict(zip(keys, jobs))
    done, made = pool.map(work, different.values(), chunksize=chunk), {}
    for key in keys:
        if key not in made:
            made[key] = next(done)
        left[key] -= 1
        yield made[key] if left[key] else made.pop(key)


def _planned(groups, played, p):
    """`plan`, with the lengths of the score and the starts of the player: notes that differ only by a small delay are still computed once."""
    _, jobs = plan(groups, played.strict, p)
    starts, _ = plan(groups, played.seconds, p)
    return starts, jobs


def _rounded(stop, bends):
    return max(0.05, round(stop / SAME) * SAME), tuple((round(t, 3), x) for t, x in bends)


def _with_the_wood(made, groups, played, pool, course):
    """(sound, its first instant in s) of the notes played col legno."""
    starts, jobs = _planned(groups, played, made.plucked)
    notes = [n for g in groups for n in g]
    first = min(n.start for n in notes)
    jobs = [(made.bowed.player, n.technique, string, fingers, n.strength, *_rounded(stop, bends)) for n, (_, string, fingers, _, stop, bends) in zip(notes, jobs)]
    sounds, say = [], course.stage(len(jobs))
    for k, x in enumerate(_once(pool, wood.render, jobs, 2), 1):
        sounds.append(x)
        if k % 4 == 0 or k == len(jobs):
            say(f"{k} of {len(jobs)} notes with the wood", k / len(jobs))
    at = [int(t * FS) for t in starts]
    out = np.zeros(max(k + len(x) for k, x in zip(at, sounds)))
    for k, x in zip(at, sounds):
        out[k:k + len(x)] += x
    return out, first


def _one_by_one(p, groups, played, pool, course):
    """(sound, its first instant in s): each note is a computation of the whole instrument."""
    starts, jobs = _planned(groups, played, p)
    jobs = [(*j[:4], *_rounded(*j[4:])) for j in jobs]
    first = min(n.start for g in groups for n in g)
    fs = FS_ELECTRIC if p.electric else FS_PLUCKED
    say = course.stage(len(jobs))
    out, end = None, int((max(j[4] + t for t, j in zip(starts, jobs)) + 1.5) * fs)
    for k, (t, x) in enumerate(zip(starts, _once(pool, _note, jobs, 4)), 1):
        if out is None:
            out = np.zeros((*x.shape[:-1], end), np.float32)
        at = int(t * fs)
        size = min(x.shape[-1], end - at)
        out[..., at:at + size] += x[..., :size]
        if k % 4 == 0 or k == len(jobs):
            say(f"{k} of {len(jobs)} notes plucked", k / len(jobs))
    if p.electric:                               # one circuit for all the notes: it is linear
        out = resample_poly(Electronics(p.electric.pickups, p.electric.circuit, fs).process(out), FS, fs)
    return out.astype(float), first


def _keyed(notes, seconds):
    """[(start, end, pitch, velocity)]: the ornaments of a keyboard are notes of their own."""
    out = []
    for n in notes:
        edges = [(n.on, 0), *((t, x) for t, x in n.bends if t < n.off), (n.off, 0)]
        for k, ((a, x), (b, _)) in enumerate(zip(edges, edges[1:])):
            start, end = seconds(a), seconds(b)
            start += min(n.late, 0.3 * (end - start)) if k == 0 else 0.0
            if end - start > 0.01:
                out.append((start, end, n.pitch + x, max(8, n.velocity - 6 * (k > 0))))
    # A roll: the low notes first, all held together.
    rolled = {}
    for n in notes:
        if n.spread:
            rolled.setdefault(n.on, []).append(n)
    later = {(seconds(on), n.pitch): k * n.spread for on, g in rolled.items() for k, n in enumerate(sorted(g, key=lambda n: n.pitch))}
    out = [(s + min(later.get((s, q), 0.0), 0.5 * (e - s)), e, q, v) for s, e, q, v in out]
    out.sort()
    # A key has to be up before it goes down again.
    last, kept = {}, []
    for s, e, q, v in out:
        if q in last and kept[last[q]][1] > s - 0.02:
            i = last[q]
            a = kept[i]
            if s - a[0] < 0.04:
                continue
            kept[i] = (a[0], max(a[0] + 0.02, s - 0.03), *a[2:])
        last[q] = len(kept)
        kept.append((s, e, q, v))
    return kept


def scenes(presses, pedals=()):
    """[(presses, pedals, its first instant)]: passages of at least `SCENE` that start when no key and no pedal is down.
    The dampers are then on the strings: what still sounds is added to the next passage."""
    out, now, until = [], [], 0.0
    moves = sorted(pedals)
    for p in sorted(presses, key=lambda p: p.start):
        now_down = {c: value for t, c, value in moves if t <= p.start}
        up = not now_down.get(SUSTAIN) and not now_down.get(SOSTENUTO)
        if now and until <= p.start + 1e-3 and up and p.start - now[0].start >= SCENE:
            out.append(now)
            now = []
        now.append(p)
        until = max(until, p.end)
    out.append(now)
    begins = [0.0, *(round((part[0].start - 0.05) * FS) / FS for part in out[1:])]      # whole samples
    ends = [*(b + 0.05 for b in begins[1:]), np.inf]
    # The soft pedal stays down from one passage to the next.
    soft = [[(0.0, c, v) for t, c, v in moves if c == UNA_CORDA and t <= a + 0.05][-1:] if a else [] for a in begins]
    return [([replace(p, start=p.start - a, end=p.end - a) for p in part],
             [*(m for m in held if m[2]), *((t - a, *m) for t, *m in moves if a + 0.05 * (a > 0) < t <= b or a == 0 == t)], a) for part, a, b, held in zip(out, begins, ends, soft)]


@lru_cache(maxsize=1)
def _piano(keys, silent, settings):
    return Piano(set(keys), silent, settings=settings)


@lru_cache(maxsize=1)
def _harpsichord(keys, settings):
    return Harpsichord(set(keys), settings)


def _scene(job):
    """One passage of a keyboard: [sample, left and right]."""
    settings, keys, silent, presses, pedals = job
    if silent is None:
        return finish(_harpsichord(keys, settings).render(presses, seconds=max(p.end for p in presses) + TAIL, stereo=True))
    piano = _piano(keys, silent, settings)
    ends = [p.end + (TAIL if piano.keys[p.key].damped else OPEN_TAIL) for p in presses]
    return finish(piano.render(presses, pedals, seconds=max(ends), stereo=True))


def _keys(made, played, pool, course):
    seconds = played.seconds
    notes = _keyed(played.notes, seconds)
    first, moves = notes[0][0] - 0.1, []
    if made.piano:
        presses = [Press(s - first, e - first, q - 20, hammer_speed(v)) for s, e, q, v in notes]
        presses = [p for p in presses if 1 <= p.key <= 88]
        moves = [(max(0.0, seconds(t) - first), PEDALS[name], 127 if down else 0) for t, name, down in played.pedals]
        last = max(p.end for p in presses) + 1.0
        moves += [(max(last, t), c, 0) for c, (t, value) in {c: (t, v) for t, c, v in moves}.items() if value and c != UNA_CORDA]
        # All the strings ring along when their dampers are up.
        settings, silent = made.piano, tuple(range(1, 89)) if any(c == SUSTAIN for _, c, _ in moves) else ()
    else:
        if played.pedals:
            played.remarks.append("pedal")
        presses = [HarpsichordPress(s - first, e - first, q - harpsichord.LOWEST + 1, jack_speed(v)) for s, e, q, v in notes]
        presses = [p for p in presses if p.key in harpsichord.KEYS]
        settings, silent = made.harpsichord, None
    keys = tuple(sorted({p.key for p in presses}))
    parts = scenes(presses, moves)
    say = course.stage(len(notes))
    say(f"{len(notes)} notes on one keyboard" + (", in one computation" if len(parts) == 1 else ""))
    sounds = []
    for k, x in enumerate(pool.map(_scene, [(settings, keys, silent, *part[:2]) for part in parts]), 1):
        sounds.append(x)
        say(f"Passage {k} of {len(parts)} played", k / len(parts))
    at = [round(a * FS) for *_, a in parts]
    out = np.zeros((max(k + len(x) for k, x in zip(at, sounds)), 2))
    for k, x in zip(at, sounds):
        out[k:k + len(x)] += x
    return out, first, []


def in_room(sound, name):
    """[sample, left and right]: the instrument on the stage of a room, heard from near by."""
    room = ROOMS[name]
    sources = np.atleast_2d(sound.T)
    wide = 0.6 if len(sources) > 1 else 0.0      # m, each side of a keyboard
    seats = [(room.width / 2 + x, 0.2 * room.length, 1.0) for x in ((-wide, wide) if wide else (0.0,))]
    reverb = place(room, seats, distance_ratio=max(DISTANCE, 0.2 + 1.5 / room.length), fs=FS)
    return reverb.render(np.ascontiguousarray(sources, float), tail=1.1 * reverb.rt60.max()).T


def write(path, sound):
    """48 kHz / 24-bit WAV, mono or stereo."""
    whole = np.clip(np.round(np.asarray(sound, float) * (2**23 - 1)), -(2**23), 2**23 - 1).astype("<i4")
    data = whole.reshape(-1, 1).view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1 if whole.ndim == 1 else whole.shape[1])
        file.setsampwidth(3)
        file.setframerate(FS)
        file.writeframes(data)
