"""The three pedals of a piano: what is written in the score, then when the feet move.

A pedal is up or down, never in between. The foot presses just after the notes are struck and lifts with the next ones, as a pianist
does: pressed exactly with them, it would keep the notes that end there. docs/ALGORITHMS.md, "MusicXML", gives the rules.
"""
from __future__ import annotations

import re
from bisect import bisect_left

SUSTAIN, SOSTENUTO, UNA_CORDA = "sustain", "sostenuto", "una corda"
AFTER = 0.12                     # s, from the notes to the foot, or half of the shortest of them if it is less
GLYPHS = str.maketrans({"\ue650": "ped", "\ue655": "*", "\U0001d1ae": "ped", "\U0001d1af": "*"})       # signs typed as words in a music font
_PEDAL = r"(ped|pedals?|pedale|pédale)\b"
WITHOUT = re.compile(rf"\b(senza|sans|ohne|without|non|no)( il| la| the)? {_PEDAL}")
WITH = re.compile(rf"\b(con|col|mit|avec|with|sempre|molto|simile|sim)\b.*\b{_PEDAL}|\b{_PEDAL}.*\b(simile|sim|sempre|ad lib)\b")
SOFT = re.compile(r"\buna corda\b|\bu\. ?c\b|\bmit verschiebung\b")
OPEN = re.compile(r"\btre corde\b|\btutte le corde\b|\bt\. ?c\b|\bohne verschiebung\b")
TYPED = {"ped": "start", "*": "stop", "* ped": "change", "*ped": "change"}


def understand(words):
    """[(pedal, what to do)] for the words written at one place."""
    words = words.lower().translate(GLYPHS).strip(" .,:;()")
    out = []
    if OPEN.search(words) or SOFT.search(words):
        out.append((UNA_CORDA, "stop" if OPEN.search(words) else "start"))
    if WITHOUT.search(words):
        out.append((SUSTAIN, "never"))
    elif WITH.search(words):
        out.append((SUSTAIN, "free"))
    elif words in TYPED:
        out.append((SUSTAIN, TYPED[words]))
    return out


def _signs(flow, parts):
    """{tick: {(pedal, what to do)}}, in the order of the score."""
    printed, hints = {}, {}
    for part in parts:
        for at, d in flow.items(part.directions):
            if d.kind == "pedal":
                # The end of a sostenuto pedal is written like the one of the other pedal: see `_moves`.
                found = [(SOSTENUTO, "start") if d.value == "sostenuto" else (SUSTAIN, d.value)]
            elif d.kind == "words":
                found = understand(d.value)
            elif d.kind == "playback pedal":
                hints.setdefault(at, set()).add((d.value[0], "start" if d.value[1] else "stop"))
                continue
            else:
                continue
            for x in found:
                printed.setdefault(at, set()).add(x)
    # A program often writes both; the hints only speak for the pedals that nothing printed tells about.
    told = {pedal for found in printed.values() for pedal, _ in found}
    for at, found in hints.items():
        for pedal, what in found:
            if pedal not in told:
                printed.setdefault(at, set()).add((pedal, what))
    return printed


def _harmonies(flow, struck, start, end):
    """[(tick, down)]: "con pedale". A change at each bar, and at each beat that brings notes which were not there."""
    out, held, ticks = [], None, sorted(struck)
    for at, bar in flow.bars():
        for beat in range(at, at + bar.length, max(1, bar.beat)):
            if not start <= beat < end:
                continue
            inside = ticks[bisect_left(ticks, beat):bisect_left(ticks, min(beat + bar.beat, at + bar.length, end))]
            heard = {n.pitch % 12 for t in inside for n in struck[t]}
            if not heard:
                if beat == at and held:                  # a bar that starts with a rest
                    out.append((beat, False))
                    held = None
            elif held is None or beat == at or not heard <= held:
                out.append((inside[0], True))
                held = heard
    return out


def moves(flow, parts, notes, graces, time):
    """[(tick, pedal, down)] for the pianist. notes: the `Sound`s of all the staves played. graces: {tick of a main note: tick of its first grace note}."""
    struck = {}
    for n in notes:
        struck.setdefault(n.on, []).append(n)
    signs = _signs(flow, parts)
    lifts = {at for k, at in enumerate(flow.starts[1:-1], 1)                       # a jump, or another movement: the foot does not wait
             if flow.order[k] != flow.order[k - 1] + 1 or flow.score.bars[flow.order[k - 1]].final}
    wanted = {SUSTAIN: [], SOSTENUTO: [], UNA_CORDA: []}                           # [(tick, down)]; down while it is down is a change
    down, latest, free = dict.fromkeys(wanted, False), SUSTAIN, None

    def put(at, pedal, on):
        wanted[pedal].append((at, on))
        down[pedal] = on
    for at in sorted(set(signs) | lifts):
        found = signs.get(at, set())
        mine = {what for pedal, what in found if pedal == SUSTAIN} - {"continue"}
        if free is not None and mine:
            wanted[SUSTAIN] += _harmonies(flow, struck, free, at)
            down[SUSTAIN], free = bool(wanted[SUSTAIN]) and wanted[SUSTAIN][-1][1], None
        if at in lifts:
            for pedal in (SUSTAIN, SOSTENUTO):
                if down[pedal]:
                    put(at, pedal, False)
        for pedal, what in sorted(found):
            if pedal == UNA_CORDA and (what == "start") != down[pedal]:
                put(at, pedal, what == "start")
        middle = {what for pedal, what in found if pedal == SOSTENUTO}
        if "stop" in middle and down[SOSTENUTO]:
            put(at, SOSTENUTO, False)
        if mine & {"stop", "discontinue"} and latest == SOSTENUTO and down[SOSTENUTO]:
            put(at, SOSTENUTO, False)
            mine -= {"stop"}
            latest = SUSTAIN
        if "start" in middle:
            put(at, SOSTENUTO, True)
            latest = SOSTENUTO
        if mine & {"start", "resume", "change"}:
            put(at, SUSTAIN, True)
            latest = SUSTAIN
        elif mine and down[SUSTAIN]:
            put(at, SUSTAIN, False)
        if "free" in mine:
            free = at
    if free is not None:
        wanted[SUSTAIN] += _harmonies(flow, struck, free, flow.end)

    out = []
    for pedal, line in wanted.items():
        before = [on for at, on in line if at < flow.start][-1:]
        line = [x for x in line if flow.start <= x[0] < flow.end]
        if before == [True] and not (line and line[0][0] == flow.start):
            line.insert(0, (flow.start, True))
        if pedal == UNA_CORDA:
            out += [(at, pedal, on) for at, on in line]
            continue
        held, line = False, [(graces.get(at, at), on) for at, on in line]
        for k, (at, on) in enumerate(line):
            if held:
                out.append((at, pedal, False))
            held = on
            if on:
                after = line[k + 1][0] if k + 1 < len(line) else flow.end
                shortest = min((time(n.off) - time(n.on) for n in struck.get(at, ())), default=0.0)
                wait = min(AFTER, 0.5 * shortest, 0.5 * max(0.0, time(after) - time(at)))
                out.append((time.later(at, wait), pedal, True))
    return sorted(out, key=lambda m: m[0])               # a lift stays before a press at the same tick


__all__ = ["SOSTENUTO", "SUSTAIN", "UNA_CORDA", "moves", "understand"]
