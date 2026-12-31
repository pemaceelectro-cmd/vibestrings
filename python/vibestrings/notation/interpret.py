"""Turns staves of a score into what a player does: when, how loud, with which bow stroke, ornament and technique.

Plain rules, not a model of a musician. The time comes from the whole score, never from the staff alone: staves played one by one
stay together. Rules and sources: docs/ALGORITHMS.md, "MusicXML".
"""
from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass, field, replace

import numpy as np

from ..performance.score import Sound
from . import pedals, tempi
from .musicxml import QUARTER, ScoreError

USUAL = 76                       # velocity of a mezzo forte
DYNAMICS = {"pppppp": 12, "ppppp": 14, "pppp": 16, "ppp": 20, "pp": 32, "p": 48, "mp": 62, "mf": USUAL, "f": 92, "ff": 108, "fff": 118,
            "ffff": 122, "fffff": 125, "ffffff": 127}
ACCENTED = {"sf", "sfz", "sffz", "fz", "rf", "rfz", "sfp", "sfpp", "fp", "pf", "sfzp"}
# Level of a bow for a velocity, in dB of `Bowed.level`: the bow keeps the ratio of its speed and force, so soft notes still speak.
BOW_DB = ((1, 20, 32, 48, 62, USUAL, 92, 108, 127), (-26, -22, -18, -13, -8.5, -4.5, -1.0, 1.2, 2.4))
LOUDER = re.compile(r"\b(cresc|crescendo)\b")
_MUTE = r"(sord|sord[io]n\w*|surdin\w*|sourdin\w*|mutes?|muted|(ge)?dämpf\w*)\b"
MUTED = re.compile(rf"\b{_MUTE}")
BARE = re.compile(rf"\b(senza|via|without|no|non|sans|ohne|levare|leva|togliere|ôter|oter|ôtez|otez|enlever|enlevez|retirer|retirez) (il |la |le |les |the )?{_MUTE}|\b{_MUTE}\.? (off|weg|ab)\b|\bunmuted?\b")
# Spellings vary, and so do mistakes: "con legno" is as frequent as "col legno".
PLUCK = re.compile(r"\b(pizz|pizi|pizz?ic|piz\b|pincé|pince\b|pincez|gezupft|gez\b)")
LEGNO = re.compile(r"\blegn[oi]\b|\blengo\b|\bcollegno|\bc\. ?l\b|\bcol\.? l\b|\b(mit|am|with|avec|on)( the| dem| le)? (holz|wood|bois)\b")
DRAWN = re.compile(r"\btratt|\bc\. ?l\. ?t\b|\bgestrichen|\bdrawn\b")
BOW = re.compile(r"\b(arco|coll'arco|crin[ei]|archet|bogen|gestrichen|with (the )?bow)\b|\b(senza|non|sans|ohne|no) (pizz|(col |il |le )?(legno|holz|bois))")
SOFTER = re.compile(r"\b(dim|dimin|diminuendo|decresc|decrescendo|calando|morendo|smorz|smorzando|perdendosi)\b")
TECHNIQUES = ("", "pizzicato", "col legno", "col legno tratto")
TRILL = 0.075                    # s, for each note of a trill
GRACE = 0.085                    # s, of a quick grace note, at most
CELL = QUARTER // 8              # ticks: the tempo is taken as constant on this length


@dataclass(frozen=True)
class Reading:
    """What the person chooses."""
    first: str | None = None     # numbers of the bars, as printed
    last: str | None = None
    transpose: int | None = None # semitones; None: by octaves, only if the staff is out of the range of the instrument
    pace: float = 1.0            # 2 is twice as fast
    expression: float = 1.0      # 0: as written; 1: usual; 2: twice as much
    technique: str = ""          # how a bowed instrument starts, until the staff says something else: "" is the bow, or see TECHNIQUES
    mute: bool | None = None     # on the bridge of a bowed instrument; None: where the staff asks for it
    human: float = 0.0           # small deviations, see `human.humanize`: 1 is a musician of an ensemble
    seed: int = 1                # another number is another player, on every staff

    def __post_init__(self):
        if self.technique not in TECHNIQUES:
            raise ScoreError(f"the technique at the start is one of: {', '.join(TECHNIQUES[1:])}")


@dataclass
class Played:
    """The part, ready for an instrument."""
    notes: list                  # `Sound`, in order of time
    seconds: object              # `Time`
    bar: int                     # ticks, the usual bar
    start: int                   # tick where the recording starts
    pedals: list = field(default_factory=list)       # (tick, one of `pedals`, down)
    remarks: list = field(default_factory=list)      # what was seen and is not played
    tempo: str = ""              # what was understood, for the person
    strict: object = None        # `Time` before `human.humanize`: that of the score, which all the staves share

    def __post_init__(self):
        self.strict = self.strict or self.seconds


class Time:
    """Seconds at a tick. Can be sent to another process."""

    def __init__(self, ticks, seconds, swing=0.0):
        self.ticks, self.at, self.swing = np.asarray(ticks, float), np.asarray(seconds, float), swing

    def __call__(self, tick):
        t = float(np.interp(tick, self.ticks, self.at))
        if tick > self.ticks[-1]:
            t += (tick - self.ticks[-1]) * (self.at[-1] - self.at[-2]) / (self.ticks[-1] - self.ticks[-2])
        # Each quarter note starts a little broader than it ends, as in `score.clock`.
        return t + self.swing * float(np.sin(2 * np.pi * tick / QUARTER))

    def later(self, tick, seconds):
        """The tick that comes `seconds` after another one, or before it."""
        k = min(max(1, int(np.searchsorted(self.ticks, tick, "right"))), len(self.ticks) - 1)
        return int(round(tick + seconds * (self.ticks[k] - self.ticks[k - 1]) / (self.at[k] - self.at[k - 1])))


class Line:
    """A value along the score: steps and straight ramps, given in order of time."""

    def __init__(self, value):
        self.starts, self.parts = [-1], [(-1, 0, value, value)]

    def step(self, at, value):
        self.ramp(at, at + 1, value, value)

    def ramp(self, start, end, first, last):
        self.starts.append(start)
        self.parts.append((start, max(end, start + 1), first, last))

    def __call__(self, at):
        start, end, first, last = self.parts[bisect_right(self.starts, at) - 1]
        return first + (last - first) * min(1.0, max(0.0, (at - start) / (end - start)))


@dataclass
class _Note:
    """A note while the part is being read."""
    on: int
    off: int
    pitch: int
    voice: int
    marks: dict
    string: int | None = None
    tick: int = 0                # where it is written; a grace note sounds earlier
    slur: int | None = None      # number of the slur, the innermost one
    size: int = 0                # notes under it
    ends: bool = True            # its last note
    place: float = 0.5           # 0 to 1 along the slur
    grace: bool = False
    level: float = 0.0           # added to the velocity


def plain(words):
    return words.lower().replace("è", "e").replace("é", "e").replace("ù", "u").replace("ú", "u").strip(" .,:;()")


class Flow:
    """The bars in the order they are played, on one line of time."""

    def __init__(self, score, reading):
        order = score.order()
        self.score, self.whole = score, True
        if reading.first or reading.last:
            numbers = [score.bars[i].number for i in order]
            first = self._find(numbers, reading.first, 0)
            last = self._find(numbers, reading.last, first) if reading.last else len(order) - 1
            self.whole = last == len(order) - 1
            self.lead, order = order[:first], order[first:last + 1]
        else:
            self.lead = []
        # What was said before the first bar chosen still holds: those bars are read, not played.
        self.order = self.lead + order
        lengths = [score.bars[i].length for i in self.order]
        self.starts = [int(x) for x in np.concatenate([[0], np.cumsum(lengths)])]
        self.start, self.end = self.starts[len(self.lead)], self.starts[-1]

    @staticmethod
    def _find(numbers, wanted, start):
        if wanted is None:
            return 0
        found = next((k for k in range(start, len(numbers)) if numbers[k] == str(wanted)), None)
        if found is None:
            raise ScoreError(f"there is no bar {wanted}" + (" after the first one" if start else ""))
        return found

    def items(self, table):
        """(tick, item) of a table of the part: events or directions."""
        for at, i in zip(self.starts, self.order):
            for item in table[i]:
                yield at + item.at, item

    def bars(self):
        return ((at, self.score.bars[i]) for at, i in zip(self.starts, self.order))


def _tempo_signs(flow):
    """What is written about the tempo in any part, by tick: {tick: words}, {tick: (quarter notes a minute, is it printed?)}, {tick: ratio}, {tick: end of its
    dashes}, and the fermatas [(start, end)]."""
    words, marks, relations, dashes, fermatas = {}, {}, {}, {}, []
    for part in flow.score.parts:
        begun, before = {}, None
        for at, d in flow.items(part.directions):
            if d.kind in ("tempo", "playback tempo"):
                shown = d.kind == "tempo"
                if at not in marks or shown and not marks[at][1]:
                    marks[at] = min(tempi.FASTEST, max(tempi.SLOWEST, d.value)), shown
            elif d.kind == "words":
                said = plain(d.value)
                if said not in words.setdefault(at, []):
                    words[at].append(said)
            elif d.kind == "relation":
                relations.setdefault(at, d.value)
            elif d.kind == "dashes":
                way, number = d.value
                if way == "start":
                    # They continue the words written just before them.
                    begun[number] = at if before and before[1].kind == "words" and before[0] == at else None
                elif way == "stop" and begun.get(number) is not None:
                    dashes.setdefault(begun.pop(number), at)
            before = at, d
        fermatas += [(at, at + e.length) for at, e in flow.items(part.events) if "fermata" in e.marks and e.length]
    return {at: " ".join(them) for at, them in words.items()}, marks, relations, dashes, fermatas


def tempo(flow, reading):
    """`Time` of the whole score, and a sentence about it. Every part is read: a sign is often written over the first staff only."""
    words, marks, relations, dashes, fermatas = _tempo_signs(flow)
    bars = list(flow.bars())
    starts = [at for at, _ in bars]

    def bar_at(tick):
        return bars[max(0, bisect_right(starts, tick) - 1)][1]
    said, known = {}, False
    for at in sorted(set(words) | set(marks) | set(relations)):
        found = tempi.understand(words.get(at, ""), bar_at(at).beat / QUARTER, not known and at not in marks)
        if found.kind or at in marks or at in relations:
            said[at] = found
            known = known or at in marks or found.kind in ("mark", "set")
    # A bar played again has the tempo of the first time, whatever came in between, and "piu mosso" does not add up.
    visits = {}
    for k, (at, i) in enumerate(zip(starts, flow.order)):
        visits.setdefault(i, at)
        if k and i <= flow.order[k - 1]:
            said.setdefault(at, tempi.Said("again"))

    def first_time(tick):
        k = bisect_right(starts, tick) - 1
        return tick - starts[k] + visits[flow.order[k]]
    changes = sorted(said)
    usual = first = tempi.MIDDLE
    line, bending, story, movement = Line(usual), False, [(0, usual, "")], 0
    for k, at in enumerate(changes):
        what, after = said[at], changes[k + 1] if k + 1 < len(changes) else flow.end
        mark, printed = marks.get(at, (None, False))
        if mark is None and what.kind == "mark":
            mark, printed = what.value, True
        # A new movement has its own first tempo.
        opens = max((start for (start, _), (_, last) in zip(bars[1:], bars) if last.final and start <= at), default=0)
        new = opens > movement or len(story) == 1
        if what.kind == "bend" and (mark is None or abs(mark / line(at) - 1) < 0.03):
            end = flow.end if what.until_end else dashes.get(at) or (after if what.long else at + 2 * bar_at(at).nominal)
            end = min(end, flow.end, after)
            now = line(at)
            line.ramp(at, end, now, now * what.value if bending else usual * what.value)
            bending = True
            if end < after:
                line.step(end, usual)
                bending = False
            continue
        if mark is not None:
            line.step(at, mark)
            # Programs write a ritardando as a run of playback tempos: the usual tempo is still the one before.
            if what.kind == "bend" or bending and not printed and not what.kind:
                bending = True
                continue
            usual, why = mark, "written" if printed else "set for playback"
        elif what.kind == "again" or first_time(at) < at and (at in relations or what.kind in ("scale", "same")):
            value = [x for x in story if x[0] <= first_time(at)][-1][1]
            if value == usual and not bending:
                continue
            usual, why = value, "as the first time"
        elif at in relations:
            usual, why = usual * relations[at], "from the relation of two notes"
        elif what.kind == "set":
            # Slow music is counted in short beats: an adagio in 6/8 or 2/2 is not in dotted quarters or halves.
            beat = bar_at(at).beat
            usual, why = what.value * (min(beat, QUARTER) if what.value < 90 else beat) / QUARTER, f'from "{words[at]}"'
        elif what.kind == "scale":
            usual, why = usual * what.value, f'from "{words[at]}"'
        elif what.kind == "same":
            usual, why = usual * bar_at(at).beat / bar_at(max(0, at - 1)).beat, f'from "{words[at]}"'
        elif what.kind == "first":
            usual, why, new = first, f'from "{words[at]}"', False
        else:
            why = f'from "{words[at]}"'
        usual, bending = min(tempi.FASTEST, max(tempi.SLOWEST, usual)), False
        line.step(at, usual)
        if new:
            first, movement = usual, opens
        story.append((at, usual, why))
    edges = np.unique(np.concatenate([np.arange(0, flow.end + CELL, CELL), changes, *fermatas]).astype(np.int64))
    middles = (edges[1:] + edges[:-1]) / 2
    pace = 60.0 / QUARTER / np.array([line(m) for m in middles]) / reading.pace        # s per tick
    held = np.zeros(len(middles), bool)
    for on, off in fermatas:
        # Only the end of a long note waits.
        held |= (middles > max(on, off - 2 * QUARTER)) & (middles < off)
    pace[held] *= 1.8
    last = bars[-1][1]
    if flow.whole and reading.expression > 0:
        span = min(last.nominal, flow.end - flow.start)
        near = (middles > flow.end - span) & ~held
        if not any(at > flow.end - 2 * last.nominal for at in changes) and not held.any():
            pace[near] *= 1 + 0.3 * reading.expression * ((middles[near] - flow.end + span) / span) ** 2
    told = _tell(story, flow, sum(w.kind == "bend" for at, w in said.items() if at >= flow.start), reading.pace)
    return Time(edges, np.concatenate([[0.0], np.cumsum(np.diff(edges) * pace)]), 0.004 * min(1.0, reading.expression)), told


def _tell(story, flow, bends, pace):
    """What the person should know of the tempo, from [(tick, quarter notes a minute, reason)]."""
    _, value, why = [x for x in story if x[0] <= flow.start][-1]
    later = [x for before, x in zip(story, story[1:]) if x[0] > flow.start and round(x[1]) != round(before[1])]
    out = [f"tempo: {value:.0f} quarter notes a minute" + (f", {why}" if why else ", as the score does not say" + (" at the start" if later else ""))]
    if later:
        shown = [f"{v:.0f} in bar {flow.score.bars[flow.order[bisect_right(flow.starts, at) - 1]].number}" for at, v, _ in later[:4]]
        out.append("then " + ", ".join(shown) + (f" and {len(later) - 4} more change{'s' * (len(later) > 5)}" if len(later) > 4 else ""))
    if bends:
        out.append(f"{bends} rit. or accel.")
    if pace != 1:
        out.append(f"all played at {100 * pace:.0f} %")
    return ", ".join(out)


def tempo_of(score, reading=Reading()):
    """A sentence about the tempo of a score."""
    return tempo(Flow(score, reading), reading)[1]


def loudness(flow, part, staff):
    """(velocity at a tick, {tick: velocity of the notes that start there}) for one staff."""
    found = {}
    for at, d in flow.items(part.directions):
        if d.kind in ("dynamic", "wedge", "words"):
            found.setdefault(at, []).append(d)
    steps, hits, wedges, said, open_ = {}, {}, [], {}, {}
    for at in sorted(found):
        mine = [d for d in found[at] if d.staff in (None, staff)]
        dynamics = [d for d in mine if d.kind == "dynamic"] or [d for d in found[at] if d.kind == "dynamic"]
        names = [d.value for d in dynamics]
        for d in mine or found[at]:
            if d.kind == "wedge":
                kind, number = d.value
                if kind in ("crescendo", "diminuendo"):
                    open_[number] = at, 1 if kind == "crescendo" else -1
                elif kind == "stop" and number in open_:
                    start, way = open_.pop(number)
                    if at > start:
                        wedges.append((start, at, way))
            elif d.kind == "words":
                words = plain(d.value)
                names += [w for w in words.split() if w in DYNAMICS and len(words.split()) < 4 and "piu" not in words]
                if LOUDER.search(words) or SOFTER.search(words):
                    said[at] = 1 if LOUDER.search(words) else -1
                elif "mezza voce" in words or "sotto voce" in words:
                    steps[at] = DYNAMICS["p"]
                elif words.startswith("piu ") and words[4:] in ("f", "p", "forte", "piano"):
                    steps[at] = "+" if words[4] == "f" else "-"
        for name in names:
            if name in DYNAMICS:
                steps[at] = DYNAMICS[name]
            elif name in ("fp", "ffp", "sfp", "sfpp", "sfzp"):
                hits[at], steps[at] = DYNAMICS["f"] + 6, DYNAMICS["pp" if name.endswith("pp") else "p"]
            elif name in ACCENTED:
                hits[at] = None                          # louder than what is around it
    events = sorted([(at, 0, "step", v) for at, v in steps.items()] + [(a, 1, "wedge", (b, w)) for a, b, w in wedges]
                    + [(at, 2, "said", w) for at, w in said.items()])
    line, now = Line(USUAL), USUAL
    times = sorted(steps)
    limit = 4 * max((b.nominal for b in flow.score.bars[:1]), default=4 * QUARTER)
    for k, (at, _, kind, value) in enumerate(events):
        now = line(at)
        if kind == "step":
            value = now + 12 if value == "+" else now - 12 if value == "-" else value
            line.step(at, min(127, max(12, value)))
            continue
        way = value[1] if kind == "wedge" else value
        if kind == "said" and any(a <= at < b for a, b, _ in wedges):
            continue
        after = next((t for t in times if t > at), None)
        if kind == "wedge":
            end = value[0]
            near = after is not None and after <= end + QUARTER
        else:
            others = [e[0] for e in events[k + 1:] if e[0] > at]
            end = min([at + limit, flow.end, *others[:1]])
            near = after is not None and after <= end
        target = now + 16 * way
        if near and isinstance(steps[after], (int, float)) and (steps[after] - now) * way > 0:
            target = steps[after]
        line.ramp(at, end, now, min(120, max(16, target)))
    for at, value in hits.items():
        hits[at] = value or min(118, line(at) + 22)
    return line, hits


def _is_plucked(part):
    """The whole part is a pizzicato, such as "Violin I pizz." with no bowed instrument beside."""
    return bool(PLUCK.search(plain(part.name))) or bool(part.plucked) and all(part.plucked.values())


def technique_of(words):
    """The one of TECHNIQUES, or another of `bowed`, that some words ask for; None if they say nothing of it."""
    if LEGNO.search(words) and not re.search(r"\b(senza|non|sans|ohne|no) ", words):
        return "col legno tratto" if DRAWN.search(words) else "col legno"
    if BOW.search(words) and "punto" not in words and "punta" not in words:
        # "pizz. (arco)" and "arco, pizz." at the same place: the last word counts.
        pluck = [m.start() for m in PLUCK.finditer(words)]
        return "pizzicato" if pluck and pluck[-1] > [m.end() for m in BOW.finditer(words)][-1] else ""
    if PLUCK.search(words):
        return "pizzicato"
    if re.search(r"\btrem\b|\btremolo\b", words):
        return "tremolo"
    return "spiccato" if re.search(r"\bspicc", words) else None


def technique_line(flow, part, staff, reading):
    """[(tick, {technique, place of the bow, vibrato, share of a short note, mute})]."""
    start = reading.technique or ("pizzicato" if _is_plucked(part) else "")
    state = {"technique": start, "place": 1.0, "vibrato": 1.0, "short": 1.0, "mute": bool(reading.mute)}
    out, told = [(-1, dict(state))], _is_plucked(part)
    found = [(at, d) for at, d in flow.items(part.directions) if d.kind in ("words", "pizzicato") and d.staff in (None, staff)]
    # The words after the hints for playback at the same place: "col legno" often comes with "no pizzicato".
    for at, d in sorted(found, key=lambda x: (x[0], x[1].kind == "words")):
        if d.kind == "pizzicato":
            if d.value or told:                  # nothing to leave yet: the choice of the person holds
                state["technique"], told = "pizzicato" if d.value else "", True
                out.append((at, dict(state)))
            continue
        w, new = plain(d.value), {}
        asked = technique_of(w)
        if asked is not None:
            new["technique"], told = asked, True
        if re.search(r"\bsul? pont|\bsul ponticello", w):
            new["place"] = 0.55
        elif re.search(r"\bsul? tast|\bflautando", w):
            new["place"] = 1.4
        if re.search(r"\b(senza|non|sans) vib", w):
            new["vibrato"] = 0.0
        elif re.search(r"\b(molto|con molto) vib", w):
            new["vibrato"] = 1.5
        elif re.search(r"\b(con vib|vibrato|vib)\b", w) and "senza" not in w and "non" not in w:
            new["vibrato"] = 1.0
        if re.search(r"\bstacc", w):
            new["short"] = 0.5
        elif re.search(r"\blegato\b|\bten\b|\btenuto\b", w):
            new["short"] = 0.8 if "non legato" in w else 1.0
        if re.search(r"\b(ord|ordinario|nat|naturale|modo ord|normale)\b", w):
            new = {"technique": "", "place": 1.0, "vibrato": 1.0, "short": 1.0}
        if reading.mute is None and (MUTED.search(w) or BARE.search(w)):
            new["mute"] = not BARE.search(w)
        if new:
            state.update(new)
            out.append((at, dict(state)))
    return out


class _Voices:
    """Notes of the staves, tied and slurred, with the grace notes in their place."""

    def __init__(self, flow, time):
        self.flow, self.time, self.notes, self.numbers = flow, time, [], {}

    def read(self, part, staff):
        events = sorted(((at, k, e) for k, (at, e) in enumerate(self.flow.items(part.events)) if e.staff == staff), key=lambda x: x[:2])
        spans, sounding, graces, mine = self._slurs(part, staff), {}, {}, {}
        for at, _, e in events:
            if e.voice in graces and graces[e.voice][0] < at:    # their main note is on another staff
                then, waiting = graces.pop(e.voice)
                self._grace(waiting, mine.setdefault(e.voice, []), then, then + QUARTER // 2, self._number(part, staff, e.voice))
            if not e.pitches:
                continue
            voice = self._number(part, staff, e.voice)
            if e.grace:
                graces.setdefault(e.voice, (at, []))[1].append(e)
                continue
            before = mine.setdefault(e.voice, [])
            on, off = at, at + max(1, e.length)
            _, waiting = graces.pop(e.voice, (at, []))
            if waiting:
                on = self._grace(waiting, before, at, off, voice)
            for p in e.pitches:
                held = sounding.get((e.voice, p.midi)) or (p.tied and next((n for (_, m), n in sounding.items() if m == p.midi), None))
                if p.tied and held and abs(held.off - at) <= 2:
                    held.off = off
                    held.marks |= {k: v for k, v in e.marks.items() if k in ("slide", "breath-mark", "caesura")}
                else:
                    held = _Note(on, off, p.midi, voice, dict(e.marks), p.string, tick=at)
                    before.append(held)
                sounding[e.voice, p.midi] = held
        for voice, (then, waiting) in graces.items():
            self._grace(waiting, mine.setdefault(voice, []), then, then + QUARTER // 2, self._number(part, staff, voice))
        for voice, notes in mine.items():
            self._slur(notes, [s for s in spans if s[2] == voice], len(self.notes))
            self.notes += notes

    def _number(self, part, staff, voice):
        return self.numbers.setdefault((part.id, staff, voice), len(self.numbers))

    def _slurs(self, part, staff):
        """[(first tick, last tick, voice)] of the slurs that are closed."""
        out, open_ = [], {}
        events = [(at, 0 if e.grace else 1, k, e) for k, (at, e) in enumerate(self.flow.items(part.events)) if e.slurs]
        for at, _, _, e in sorted(events, key=lambda x: x[:3]):
            for kind, number in sorted(e.slurs, reverse=True):                 # "stop" first
                if kind == "stop" and number in open_:
                    start, voice, where, grace = open_.pop(number)
                    if where == staff and (at > start or grace):
                        out.append((start, at, voice))
                elif kind == "start":
                    open_[number] = at, e.voice, e.staff, e.grace
        return sorted(out)

    def _grace(self, waiting, before, at, off, voice):
        """Puts grace notes before the beat, or on it for a single one that is not crossed out. Returns where the main note starts."""
        main = off - at
        if len(waiting) == 1 and not waiting[0].marks.get("slash") and waiting[0].length >= QUARTER // 2 and main > QUARTER // 2:
            size = min(waiting[0].length, main // 2)
            first, on = at, at + size
        else:
            previous = max((n.on for n in before), default=None)
            room = self.time(at) - self.time(previous) if previous is not None else np.inf
            each = min(GRACE, 0.5 * room / len(waiting))
            if at <= self.flow.start or each < 0.04:             # nothing to take the time from: on the beat
                size = max(1, min(self.time.later(at, GRACE) - at, main // (2 * len(waiting))))
                first, on = at, at + size * len(waiting)
            else:
                size = max(1, (at - self.time.later(at, -each * len(waiting))) // len(waiting))
                first, on = at - size * len(waiting), at
                for n in before:
                    if n.off > first and n.on < first:
                        n.off = first
        for k, e in enumerate(waiting):
            start = first + k * size
            marks = {k: v for k, v in e.marks.items() if k != "slash"}
            before += [_Note(start, start + size, p.midi, voice, marks, p.string, tick=at, grace=True, level=-6.0) for p in e.pitches]
        return on

    @staticmethod
    def _slur(notes, spans, base):
        for k, (start, end, _) in enumerate(spans):              # the later one, inside the other, wins
            held = [n for n in notes if start <= n.tick <= end]
            onsets = sorted({n.on for n in held})
            if len(onsets) < 2:
                continue
            for n in held:
                at = onsets.index(n.on)
                n.slur, n.size, n.ends, n.place = base * 1000 + k, len(onsets), at == len(onsets) - 1, at / (len(onsets) - 1)


def interpret(score, staves, reading=Reading(), kind="bowed"):
    """`Played` for the numbers of some staves, played together. kind: bowed, plucked, or keys."""
    chosen = [s for s in score.staves if s.number in staves]
    if len(chosen) != len(set(staves)):
        raise ScoreError(f"choose staves from 1 to {len(score.staves)}")
    flow = Flow(score, reading)
    time, told = tempo(flow, reading)
    voices, notes, remarks, much = _Voices(flow, time), [], set(), reading.expression
    bars = list(flow.bars())
    starts = [at for at, _ in bars]
    for s in chosen:
        first = len(voices.notes)
        voices.read(s.part, s.staff)
        mine = [n for n in voices.notes[first:] if flow.start <= n.on < flow.end or (n.on < flow.start < n.off and n.grace)]
        line, hits = loudness(flow, s.part, s.staff)
        ways = technique_line(flow, s.part, s.staff, reading)
        times = [at for at, _ in ways]
        middle = np.mean([n.pitch for n in mine]) if mine else 0.0
        for n in mine:
            bar = bars[max(0, bisect_right(starts, n.on) - 1)]
            way = ways[bisect_right(times, n.on) - 1][1]
            notes += _sound(n, line, hits, way, bar, time, kind, much, middle, remarks)
    if not notes:
        raise ScoreError("there is no note to play in these bars")
    if kind != "bowed" and reading.mute:
        remarks.add("mute")
    notes = _together(notes, kind, time)
    if kind == "plucked":
        for n in notes:
            n.bow = None
    first = next(b for at, b in bars if at >= flow.start)
    moves = []
    if kind == "keys":
        graces = {}                                      # before the beat: the foot catches the bass there
        for n in voices.notes:
            if n.grace and n.on < n.tick:
                graces[n.tick] = min(n.on, graces.get(n.tick, n.on))
        moves = pedals.moves(flow, list({s.part.id: s.part for s in chosen}.values()), notes, graces, time)
    return Played(notes, time, max(first.nominal, QUARTER), flow.start, moves, sorted(remarks), told)


def _sound(n, line, hits, way, bar, time, kind, much, middle, remarks):
    """The `Sound`s of a note: usually one, several for a measured tremolo."""
    at, bar = bar
    marks, length = n.marks, time(n.off) - time(n.on)
    # Loudness: what is written, then the bar, the slur, the height of the note.
    level = hits.get(n.on, line(n.on)) + n.level
    beat = (n.on - at) % bar.beat == 0
    level += much * (4.0 if n.on == at else 1.5 if beat else -1.5)
    if n.slur is not None:
        level += much * (7.0 * np.sin(np.pi * n.place) - 3.0 - 3.0 * (n.ends and n.off - n.on <= bar.beat))
    if kind != "bowed":                                  # `bowing.schedule` does it for a bow
        level += much * min(6.0, max(-6.0, 0.35 * (n.pitch - middle)))
    level += 14 * ("accent" in marks) + 20 * ("strong-accent" in marks) + 3 * ("tenuto" in marks) + 10 * ("snap-pizzicato" in marks)
    level = float(min(127, max(8, level)))
    technique = way["technique"] if kind == "bowed" else ""
    if kind == "bowed" and "pizzicato" in marks and (marks["pizzicato"] or technique == "pizzicato"):
        technique = "pizzicato" if marks["pizzicato"] else ""
    if kind == "bowed" and "words" in marks:             # a sign of this note alone
        asked = technique_of(plain(marks["words"]))
        technique = technique if asked is None else asked
    if "snap-pizzicato" in marks and kind == "bowed":
        technique = "pizzicato"
    # Length: how much of the note sounds.
    share, off = way["short"] if n.slur is None else 1.0, n.off
    if "staccatissimo" in marks:
        share = 0.3
    elif "staccato" in marks or "spiccato" in marks:
        share = 0.5 if n.slur is None else 0.65
    elif "strong-accent" in marks:
        share = min(share, 0.8)
    elif "detached-legato" in marks or ("tenuto" in marks and n.slur is not None):
        share = 0.85
    elif "tenuto" in marks:
        share = 1.0
    if kind == "bowed" and technique == "" and ("spiccato" in marks or ("staccatissimo" in marks and length < 0.35)):
        technique, share = "spiccato", 1.0
    if kind == "keys" and share == 1.0:
        off = time.later(n.off, 0.02) if n.slur is not None and not n.ends else n.on + round(0.93 * (n.off - n.on))
    elif share < 1.0:
        off = min(n.off, max(time.later(n.on, min(0.09, length)), n.on + round(share * (n.off - n.on))))
    if ("breath-mark" in marks or "caesura" in marks) and length > 0.15:
        off = min(off, time.later(n.off, -min(0.25 * length, 0.15)))
    if technique == "pizzicato":                         # a pizzicato rings a little longer than it is written
        off = max(off, time.later(n.on, 0.7)) if "staccato" not in marks else off
    swell = ()
    if kind == "bowed" and length > 0.4 and not technique:
        points = np.linspace(n.on, off, 7)
        levels = [line(min(p, n.off - 1)) for p in points]         # not the sign on the next note
        if max(levels) - min(levels) > 2:
            swell = tuple((float(p), _strength(x) / _strength(levels[0])) for p, x in zip(points, levels))
    harmonic = bool(marks.get("harmonic")) and marks["harmonic"] == "sounding-pitch"
    if harmonic and kind != "bowed":
        remarks.add("harmonics")
    # A string number only makes sense on the instrument that the tablature was written for: see `render`.
    out = Sound(n.on, max(n.on + 1, off), n.pitch, n.voice, round(level), _ornament(n, off, time), n.string, bow=n.slur if n.slur is not None else -1,
                strength=_strength(level) if kind == "bowed" else None, swell=swell, technique=technique, place=way["place"], vibrato=way["vibrato"], mute=kind == "bowed" and way["mute"],
                harmonic=int(harmonic and not technique))
    if "slide" in marks and kind != "keys":
        out.slide = True
    elif "slide" in marks:
        remarks.add("slides")
    # On a guitar a long slur is a phrase, a short one is made by the left hand alone.
    out.legato = bool(marks.keys() & {"hammer-on", "pull-off"}) or (n.slur is not None and not n.ends and n.size <= 4)
    if "tremolo" in marks:
        return _tremolo(out, marks["tremolo"], n, time, kind)
    if "arpeggiate" in marks and kind != "bowed":
        out.spread = 0.035
    return [out]


def _strength(velocity):
    return 10 ** (float(np.interp(velocity, *BOW_DB)) / 20)


def _tremolo(sound, mark, n, time, kind):
    """One or two bars across the stem are measured repeats; more, a tremolo as fast as it goes."""
    how, count = mark
    length = n.off - n.on
    beams = {QUARTER // 2: 1, QUARTER // 4: 2, QUARTER // 8: 3}.get(length, 0)
    each = max(QUARTER // 32, QUARTER // 2 ** (count + beams)) if count > 0 else length
    if how != "single" or length <= each or count < 1:
        return [sound]
    fast = time(n.on + each) - time(n.on) < 0.1
    if kind == "bowed" and sound.technique == "" and (count >= 3 or fast):
        sound.technique = "tremolo"
        return [sound]
    if fast:
        each = max(each, length // max(1, round((time(n.off) - time(n.on)) / 0.09)))
    count = max(1, round(length / each))
    edges = [n.on + round(k * length / count) for k in range(count + 1)]
    return [replace(sound, on=a, off=b, bends=[], swell=(), bow=-1, velocity=sound.velocity - 4 * (k % 2)) for k, (a, b) in enumerate(zip(edges, edges[1:]))]


def _ornament(n, off, time):
    """[(tick, semitones)]: what the finger does above and below the note."""
    marks, start, length = n.marks, n.on, time(off) - time(n.on)
    if "trill" in marks:
        up = marks["trill"]["up"]
        count = max(1, int((length - 0.03) / (2 * TRILL)))
        each = (off - start) / (2 * count + 1)
        return [(round(start + k * each), up * (k % 2)) for k in range(1, 2 * count + 1)]
    name = next((m for m in ("mordent", "inverted mordent", "turn", "inverted turn", "delayed turn", "delayed inverted turn") if m in marks), None)
    if name is None:
        return []
    up, down = marks[name]["up"], marks[name]["down"]
    way = {"mordent": (0, down, 0), "inverted mordent": (0, up, 0), "turn": (up, 0, down, 0), "inverted turn": (down, 0, up, 0)}[name.replace("delayed ", "")]
    each = min(TRILL if "mordent" in name else 1.3 * TRILL, 0.8 * length / len(way))
    if name.startswith("delayed"):
        start = time.later(off, -min(0.6 * length, each * len(way) + 0.05))
        out = [(time.later(start, k * each), x) for k, x in enumerate(way)]
    else:
        out = [(time.later(start, k * each), x) for k, x in enumerate(way)]
    return [p for k, p in enumerate(out) if k == 0 and p[1] or k and p[1] != out[k - 1][1]]


def _together(notes, kind, time):
    """In order of time, the same note asked twice at once played once, two-note tremolos and slides set."""
    chosen = {}
    for n in notes:
        key = n.on, n.pitch
        if key not in chosen or n.off > chosen[key].off:
            chosen[key] = n
    notes = sorted(chosen.values(), key=lambda n: (n.on, n.pitch))
    last = {}
    for n in notes:
        before = last.get(n.pitch)
        if before is not None and before.off > n.on:     # struck again: it has to be let go
            before.off = max(before.on + 1, n.on if kind != "keys" else time.later(n.on, -0.03))
        last[n.pitch] = n
    if kind == "keys":
        return notes
    for n in notes:
        if n.slide:
            after = min((m for m in notes if m.voice == n.voice and n.on < m.on <= n.off + QUARTER // 8), key=lambda m: (m.on, abs(m.pitch - n.pitch)), default=None)
            if after is not None and 0 < abs(after.pitch - n.pitch) <= 12:
                total = min(0.35, 0.5 * (time(after.on) - time(n.on)))
                steps = max(2, int(total / 0.012))
                start = time.later(after.on, -total)
                n.bends = [b for b in n.bends if b[0] < start]
                n.bends += [(start + round(k * (after.on - start) / steps), (after.pitch - n.pitch) * 0.5 * (1 - np.cos(np.pi * k / steps))) for k in range(1, steps)]
                n.off = max(n.off, after.on)
    return notes
