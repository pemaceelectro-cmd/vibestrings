"""Reads MusicXML (.musicxml, .xml, and .mxl, which is compressed): notes, signs and order of the bars, without interpreting them.

Written from the public description of the format (W3C Music Notation Community Group, MusicXML 4.0). Times are whole ticks,
`QUARTER` per quarter note, from the start of the bar. Pitches are those that sound: transposing instruments are already transposed.
"""
from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree

from .tempi import figure

QUARTER = 10080                  # ticks: whole triplets, quintuplets and septuplets down to the 128th note
LARGEST = 100_000_000            # bytes once uncompressed; an opera takes less
LONGEST = 20_000                 # bars as played, repeats included
STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SHARPS = "FCGDAEB"
TYPES = {"whole": 4, "half": 2, "quarter": 1, "eighth": Fraction(1, 2), "16th": Fraction(1, 4), "32nd": Fraction(1, 8), "64th": Fraction(1, 16),
         "128th": Fraction(1, 32), "256th": Fraction(1, 64), "breve": 8, "long": 16}
ACCIDENTALS = {"sharp": 1, "natural": 0, "flat": -1, "double-sharp": 2, "sharp-sharp": 2, "flat-flat": -2, "double-flat": -2}
PIZZICATO, BOWED = 46, (41, 42, 43, 44, 45, 49, 50)                 # General MIDI programs, from 1
ORNAMENTS = {"trill-mark": "trill", "mordent": "mordent", "inverted-mordent": "inverted mordent", "turn": "turn", "delayed-turn": "delayed turn",
             "inverted-turn": "inverted turn", "delayed-inverted-turn": "delayed inverted turn"}


READ = ("attributes", "note", "backup", "forward", "direction", "sound", "barline")      # inside a bar


class ScoreError(ValueError):
    """The file cannot be read, or not played as asked."""


@dataclass
class Pitch:
    midi: int
    tied: bool = False           # goes on from the note before
    ties: bool = False           # goes on in the next one
    string: int | None = None    # as written: 1 is the highest


@dataclass
class Event:
    """A note, a chord or a rest of one voice."""
    at: int
    length: int
    staff: int
    voice: str
    pitches: list = field(default_factory=list)      # empty: a rest
    marks: dict = field(default_factory=dict)        # signs written on it
    slurs: list = field(default_factory=list)        # [("start" or "stop", number)]
    grace: bool = False


@dataclass
class Direction:
    """A sign written over or under the staff."""
    at: int
    staff: int | None
    kind: str                    # dynamic, wedge, words, pedal, playback pedal (which one, down), dashes, pizzicato (yes or no, a playback hint), and quarter notes a minute: tempo if it is
                                 # printed, playback tempo if it is not; relation: the tempo is multiplied, as by "quarter = dotted quarter"
    value: object


@dataclass
class Bar:
    """What all the parts share."""
    number: str
    length: int = 0
    beats: int = 4
    beat_type: int = 4
    forward: bool = False
    backward: int = 0            # times that the section is played, 0 without a repeat sign
    ending: tuple = ()           # numbers of the ending that this bar belongs to
    final: bool = False          # ends with a final barline
    jumps: set = field(default_factory=set)          # da capo, dal segno, segno, coda, to coda, fine

    @property
    def beat(self):
        """Ticks of a beat; three eighths in 6/8, 9/8 and 12/8."""
        beat = 4 * QUARTER // self.beat_type
        return 3 * beat if self.beat_type >= 8 and self.beats % 3 == 0 and self.beats > 3 else beat

    @property
    def nominal(self):
        return 4 * QUARTER * self.beats // self.beat_type


@dataclass
class Part:
    id: str
    name: str
    sound: str = ""              # such as strings.violin
    program: int | None = None   # General MIDI, from 1
    staves: int = 1
    plucked: dict = field(default_factory=dict)      # instruments of the part, by id: is it a pizzicato?
    events: list = field(default_factory=list)       # one list per bar
    directions: list = field(default_factory=list)   # the same


@dataclass
class Staff:
    """One line of the list that the person chooses from."""
    number: int                  # from 1, top to bottom
    part: Part
    staff: int                   # inside the part
    notes: int
    lowest: int
    highest: int
    voices: int

    @property
    def name(self):
        name = self.part.name or f"Part {self.part.id}"
        return f"{name}, staff {self.staff}" if self.part.staves > 1 else name


@dataclass
class Score:
    title: str
    composer: str
    bars: list
    parts: list
    staves: list = field(default_factory=list)

    def order(self):
        """Indexes of the bars as they are played: repeats, endings, da capo and dal segno."""
        return unfold(self.bars)


def _text(node, path, default=""):
    found = node.find(path) if node is not None else None
    return (found.text or "").strip() if found is not None else default


def _is_pizzicato(program, *names):
    """A bowed instrument in pizzicato: its General MIDI program, or a name. None if neither says what it is."""
    if any("pizz" in name.lower() for name in names) or program == PIZZICATO:
        return True
    return False if program in BOWED else None


def _pizzicatos(node):
    """{id: True or False} of the instruments of a `score-part` whose way of playing is known."""
    out = {}
    for each in node.findall("score-instrument"):
        id_ = each.get("id")
        program = next((_number(_text(m, "midi-program")) for m in node.findall("midi-instrument") if m.get("id") == id_), None)
        found = _is_pizzicato(program, _text(each, "instrument-name"), _text(each, "instrument-sound"))
        if found is not None:
            out[id_] = found
    return out


def _number(text, default=None):
    try:
        value = float(text)
    except (TypeError, ValueError):
        return default
    return value if abs(value) < 1e9 else default           # also refuses nan and inf


def _units(metronome):
    """Lengths of the notes of a metronome mark, in quarter notes: one, or two in "quarter = dotted quarter". Empty for others, such as swing."""
    out = []
    for node in metronome:
        if node.tag in ("beat-unit", "metronome-note"):
            name = (node.text or "").strip() if node.tag == "beat-unit" else _text(node, "metronome-type")
            if name not in TYPES:
                return []
            out.append(TYPES[name] * (2 - Fraction(1, 2 ** min(4, len(node.findall("metronome-dot"))))))
        elif node.tag == "beat-unit-dot" and out:
            # Each dot adds half of the one before.
            whole = Fraction(out[-1])
            base = next(Fraction(t) for t in TYPES.values() if t <= whole < 2 * t)
            out[-1] = whole + (2 * base - whole) / 2
    return out if len(out) <= 2 else []


def _load(path):
    """The bytes of the score, out of its archive if it has one."""
    path = Path(path)
    if not zipfile.is_zipfile(path):
        if path.stat().st_size > LARGEST:
            raise ScoreError("this file is too large for a score")
        return path.read_bytes()
    with zipfile.ZipFile(path) as archive:
        def read(name):
            if archive.getinfo(name).file_size > LARGEST:
                raise ScoreError("this file is too large for a score")
            return archive.read(name)
        names = archive.namelist()
        if "META-INF/container.xml" in names:
            for node in _parse(read("META-INF/container.xml")).iter("rootfile"):
                kind = node.get("media-type", "")
                if node.get("full-path") in names and (not kind or "musicxml" in kind):
                    return read(node.get("full-path"))
        for name in names:
            if name.lower().endswith((".musicxml", ".xml")) and not name.startswith("META-INF"):
                return read(name)
    raise ScoreError("there is no score in this archive")


def _parse(data):
    try:
        root = ElementTree.fromstring(data)
    except (ElementTree.ParseError, ValueError, LookupError) as error:
        raise ScoreError(f"not a MusicXML file: {error}") from error
    for node in root.iter():
        if isinstance(node.tag, str) and "}" in node.tag:
            node.tag = node.tag.rsplit("}", 1)[1]
    return root


def read(path):
    """`Score` of a file. ScoreError if it is not one."""
    try:
        root = _parse(_load(path))
    except (OSError, zipfile.BadZipFile, KeyError, RuntimeError, NotImplementedError) as error:
        raise ScoreError(f"this file cannot be read: {error}") from error
    if root.tag not in ("score-partwise", "score-timewise"):
        raise ScoreError("not a MusicXML score")
    parts, nodes = [], {}
    for node in root.findall("part-list/score-part"):
        program = _number(_text(node, "midi-instrument/midi-program"))
        parts.append(Part(node.get("id", ""), " ".join(_text(node, "part-name").split()), _text(node, "score-instrument/instrument-sound"),
                          int(program) if program else None, plucked=_pizzicatos(node)))
        nodes[parts[-1].id] = []
    if root.tag == "score-partwise":
        for node in root.findall("part"):
            nodes.setdefault(node.get("id", ""), []).extend(node.findall("measure"))
    else:
        for bar in root.findall("measure"):
            for node in bar.findall("part"):
                node.attrib.update({k: v for k, v in bar.attrib.items() if k != "id"} | {"id": node.get("id", "")})
                nodes.setdefault(node.get("id", ""), []).append(node)
    known = {p.id for p in parts}
    parts += [Part(id_, "") for id_ in nodes if id_ not in known]
    count = max(map(len, nodes.values()), default=0)
    if not count:
        raise ScoreError("there is no bar in this score")
    if count > LONGEST:
        raise ScoreError("this score has too many bars")
    bars = [Bar("") for _ in range(count)]
    for part in parts:
        _Reader(part, bars).read(nodes[part.id])
    for k, bar in enumerate(bars):
        bar.number = bar.number or str(k + 1)
        bar.length = bar.length or bar.nominal
    title = _text(root, "work/work-title") or _text(root, "movement-title")
    composer = next((" ".join((c.text or "").split()) for c in root.findall("identification/creator") if c.get("type") == "composer"), "")
    score = Score(" ".join(title.split()), composer, bars, parts)
    for part in parts:
        for staff in range(1, part.staves + 1):
            events = [e for bar in part.events for e in bar if e.staff == staff and e.pitches]
            if events:
                pitches = [p.midi for e in events for p in e.pitches]
                score.staves.append(Staff(len(score.staves) + 1, part, staff, len(pitches), min(pitches), max(pitches), len({e.voice for e in events})))
    if not score.staves:
        raise ScoreError("there is no note in this score")
    return score


class _Reader:
    """Goes through one part, bar after bar."""

    def __init__(self, part, bars):
        self.part, self.bars = part, bars
        self.divisions, self.key, self.time = Fraction(1), {}, (4, 4)
        self.shift, self.ending = {}, ()

    def ticks(self, text):
        value = _number(text, 0.0)
        return round(Fraction(value).limit_denominator(10**6) * QUARTER / self.divisions)

    def read(self, nodes):
        for bar, node in zip(self.bars, nodes):
            self.events, self.directions, self.bar = [], [], bar
            bar.number = bar.number or node.get("number", "")
            self.now = self.end = self.last = 0
            for child in node:
                if child.tag in READ:
                    getattr(self, f"_{child.tag}")(child)
                self.now = max(0, self.now)
                self.end = max(self.end, self.now)
            bar.beats, bar.beat_type = self.time
            bar.length = max(bar.length, self.end)
            self.part.events.append(self.events)
            self.part.directions.append(self.directions)
            if self.ending and not bar.ending:
                bar.ending = self.ending
            if self.closing:
                self.ending, self.closing = (), False
        missing = len(self.bars) - len(self.part.events)
        self.part.events += [[] for _ in range(missing)]
        self.part.directions += [[] for _ in range(missing)]

    closing = False

    def _attributes(self, node):
        divisions = _number(_text(node, "divisions"))
        if divisions and divisions > 0:
            self.divisions = Fraction(divisions).limit_denominator(10**6)
        for key in node.findall("key"):
            fifths = _number(_text(key, "fifths"))
            if fifths is not None:
                self.key[key.get("number")] = max(-7, min(7, int(fifths)))
        time = node.find("time")
        if time is not None and time.find("beats") is not None:
            try:
                kinds = [int(t.text) for t in time.findall("beat-type")]
                sums = [sum(int(x) for x in b.text.split("+")) for b in time.findall("beats")]
                kind = max(kinds)
                found = sum(b * kind // k for b, k in zip(sums, kinds)), kind
                if found[0] > 0 and kind > 0:
                    self.time = found
            except (TypeError, ValueError, AttributeError, ZeroDivisionError):
                pass                                     # an unusual time signature: the notes give the length of the bar
        staves = _number(_text(node, "staves"))
        if staves:
            self.part.staves = max(self.part.staves, min(16, int(staves)))
        for change in node.findall("transpose"):
            self.shift[change.get("number")] = int(_number(_text(change, "chromatic"), 0)) + 12 * int(_number(_text(change, "octave-change"), 0))

    @staticmethod
    def _of(table, staff, default=0):
        return table.get(str(staff), table.get(None, default))

    def _backup(self, node):
        self.now -= self.ticks(_text(node, "duration"))

    def _forward(self, node):
        self.now += self.ticks(_text(node, "duration"))

    def _midi(self, node):
        step = _text(node, "step").upper()
        octave = _number(_text(node, "octave"))
        if step not in STEPS or octave is None:
            return None
        return step, int(octave), _number(_text(node, "alter"), 0.0)

    def _note(self, node):
        length = self.ticks(_text(node, "duration"))
        chord, grace = node.find("chord") is not None, node.find("grace") is not None
        at = self.last if chord else self.now
        if not chord:
            self.last = self.now
            if not grace:
                self.now += length
        if node.find("cue") is not None or node.find("unpitched") is not None:
            return
        staff = int(_number(_text(node, "staff"), 1))
        self.part.staves = max(self.part.staves, min(16, staff))
        written = self._midi(node.find("pitch")) if node.find("pitch") is not None else None
        voice = _text(node, "voice") or "1"
        event = next((e for e in reversed(self.events) if e.at == at and e.voice == voice and e.staff == staff and e.grace == grace and e.pitches), None) if chord else None
        if event is None:
            event = Event(at, length, staff, voice, grace=grace)
            self.events.append(event)
            if grace:
                event.length = round(TYPES.get(_text(node, "type"), Fraction(1, 2)) * QUARTER)
                event.marks["slash"] = node.find("grace").get("slash") == "yes"
        if written:
            step, octave, alter = written
            midi = round(STEPS[step] + alter + 12 * (octave + 1) + self._of(self.shift, staff))
            pitch = Pitch(min(127, max(0, midi)))
            kinds = {t.get("type") for t in node.findall("tie")} | {t.get("type") for t in node.findall("notations/tied")}
            pitch.tied, pitch.ties = "stop" in kinds, "start" in kinds
            string = _number(_text(node, "notations/technical/string"))
            pitch.string = int(string) if string else None
            event.pitches.append(pitch)
        # A note that says how it is plucked: by itself, or by the instrument that it is given to.
        found = {"yes": True, "no": False}.get(node.get("pizzicato"))
        if found is None and node.find("instrument") is not None and any(self.part.plucked.values()):
            found = self.part.plucked.get(node.find("instrument").get("id"))
        if found is not None:
            event.marks["pizzicato"] = found
        for notations in node.findall("notations"):
            self._marks(notations, event, written, staff)

    def _marks(self, node, event, written, staff):
        for slur in node.findall("slur"):
            if slur.get("type") in ("start", "stop"):
                event.slurs.append((slur.get("type"), slur.get("number", "1")))
        for name in ("articulations", "technical"):
            for mark in node.findall(f"{name}/*"):
                if mark.tag not in ("string", "fret", "fingering"):
                    event.marks[mark.tag] = mark.get("type", "") or True
                if mark.tag.startswith("other-") and (mark.text or "").strip():
                    event.marks["words"] = " ".join(f"{event.marks.get('words', '')} {mark.text}".split())
                if mark.tag == "harmonic":
                    event.marks["harmonic"] = next((t for t in ("base-pitch", "touching-pitch", "sounding-pitch") if mark.find(t) is not None), "sounding-pitch")
        for name in ("glissando", "slide"):
            for mark in node.findall(name):
                if mark.get("type") == "start":
                    event.marks["slide"] = True
        for name in ("fermata", "arpeggiate"):
            if node.find(name) is not None:
                event.marks[name] = True
        for group in node.findall("ornaments"):
            now = None
            for mark in group:
                if mark.tag in ORNAMENTS and written:
                    now = ORNAMENTS[mark.tag]
                    event.marks[now] = {"up": self._neighbour(written, 1, staff), "down": self._neighbour(written, -1, staff)}
                elif mark.tag == "tremolo":
                    event.marks["tremolo"] = mark.get("type", "single"), int(_number(mark.text, 3))
                elif mark.tag == "accidental-mark" and now:
                    way = -1 if mark.get("placement") == "below" or (now == "mordent" and mark.get("placement") is None) else 1
                    sign = ACCIDENTALS.get((mark.text or "").strip())
                    if sign is not None:
                        event.marks[now]["up" if way > 0 else "down"] = self._neighbour(written, way, staff, sign)

    def _neighbour(self, written, way, staff, sign=None):
        """Semitones to the next note of the key, above or below."""
        step, _, alter = written
        k = "CDEFGAB".index(step) + way
        other = "CDEFGAB"[k % 7]
        fifths = self._of(self.key, staff)
        if sign is None:
            sign = (other in SHARPS[:max(0, fifths)]) - (other in SHARPS[::-1][:max(0, -fifths)])
        out = round(STEPS[other] + 12 * (k // 7) + sign - STEPS[step] - alter)
        return out if 1 <= abs(out) <= 3 and out * way > 0 else way * 2

    def _direction(self, node):
        at = max(0, self.now + self.ticks(_text(node, "offset", "0")))
        staff = _number(_text(node, "staff"))
        staff = int(staff) if staff else None

        def add(kind, value):
            self.directions.append(Direction(at, staff, kind, value))
        # Words that change of font halfway are written in pieces: "col" "legno".
        written = " ".join(" ".join(w.text or "" for w in node.iterfind("direction-type/*") if w.tag in ("words", "other-direction")).split())
        if written:
            add("words", written)
        for kind in node.findall("direction-type/*"):
            if kind.tag == "dynamics":
                for mark in kind:
                    name = (mark.text or "").strip() if mark.tag == "other-dynamics" else mark.tag
                    add("dynamic", name)
            elif kind.tag == "wedge":
                add("wedge", (kind.get("type"), kind.get("number", "1")))
            elif kind.tag == "words":
                self._jump_words(" ".join((kind.text or "").split()).lower())
            elif kind.tag == "string-mute":
                add("words", "con sord." if kind.get("type") == "on" else "senza sord.")
            elif kind.tag == "pedal":
                add("pedal", kind.get("type"))
            elif kind.tag in ("segno", "coda"):
                self.bar.jumps.add(kind.tag)
            elif kind.tag in ("dashes", "bracket"):
                add("dashes", (kind.get("type"), (kind.tag, kind.get("number", "1"))))
            elif kind.tag == "metronome":
                value, units = figure(_text(kind, "per-minute")), _units(kind)
                heard = next((t for t in (_number(x.get("tempo")) for x in node.findall("sound")) if t and t > 0), None)
                if heard or value and len(units) == 1:
                    add("tempo", heard or value * float(units[0]))
                elif len(units) == 2:
                    # The note before the sign lasts as long as the one after it.
                    add("relation", float(units[1] / units[0]))
        for sound in node.findall("sound"):
            self._sound(sound, at, staff)

    def _sound(self, node, at=None, staff=None):
        at = self.now if at is None else at
        tempo = _number(node.get("tempo"))
        if tempo and tempo > 0:
            self.directions.append(Direction(at, staff, "playback tempo", tempo))
        if node.get("pizzicato") in ("yes", "no"):
            self.directions.append(Direction(at, staff, "pizzicato", node.get("pizzicato") == "yes"))
        for name, pedal in (("damper-pedal", "sustain"), ("sostenuto-pedal", "sostenuto"), ("soft-pedal", "una corda")):
            value = node.get(name)                       # yes, no, or how far down in %
            if value:
                self.directions.append(Direction(at, staff, "playback pedal", (pedal, value == "yes" or (_number(value) or 0.0) >= 50.0)))
        for change in node.findall("midi-instrument"):
            found = _is_pizzicato(_number(_text(change, "midi-program")))
            if found is not None:
                self.directions.append(Direction(at, staff, "pizzicato", found))
        for name, jump in (("dacapo", "da capo"), ("dalsegno", "dal segno"), ("segno", "segno"), ("coda", "coda"), ("tocoda", "to coda"), ("fine", "fine")):
            if node.get(name) and node.get(name) != "no":
                self.bar.jumps.add(jump)

    def _jump_words(self, words):
        """Da capo and the like are often written as mere words."""
        plain = words.replace(".", "").strip()
        jumps = self.bar.jumps
        if plain.startswith(("dc", "da capo")) or plain.endswith((" dc", " da capo")):
            jumps.add("da capo")
        elif plain.startswith(("ds", "dal segno")):
            jumps.add("dal segno")
        elif plain == "fine":
            jumps.add("fine")
        elif plain in ("to coda", "al coda"):
            jumps.add("to coda")

    def _barline(self, node):
        repeat, ending = node.find("repeat"), node.find("ending")
        if node.find("coda") is not None:
            self.bar.jumps.add("coda")
        if node.find("segno") is not None:
            self.bar.jumps.add("segno")
        if repeat is None and node.get("location", "right") == "right" and _text(node, "bar-style") == "light-heavy":
            self.bar.final = True
        if ending is not None:
            if ending.get("type") == "start":
                numbers = (ending.get("number") or "").replace(".", " ").replace(",", " ").split()
                self.ending = tuple(int(n) for n in numbers if n.isdigit()) or (1,)
                self.closing = False
            else:
                self.closing = True
        if repeat is not None:
            if repeat.get("direction") == "forward":
                self.bar.forward = True
            else:
                self.bar.backward = max(2, min(20, int(_number(repeat.get("times"), 2))))


def _jump(bars, i):
    """(first bar, last bar, bar where to leave for the coda or None, the coda) of the way that starts with the sign of bar i.

    A file can hold several movements, and a minuet its trio: with no "Fine", the last final barline before the sign plays that part.
    """
    finals = [k for k in range(i) if bars[k].final]
    segnos = [k for k in range(i + 1) if "segno" in bars[k].jumps]
    fines = [k for k in range(i) if "fine" in bars[k].jumps]
    fine = fines[-1] if fines else finals[-1] if finals else i
    first = max((k + 1 for k in finals if k < fine), default=0)
    if "da capo" not in bars[i].jumps and segnos:
        first = segnos[-1]
        fine = next((k for k in fines if k >= first), fine if fine >= first else i)
    codas = [k for k in range(first, len(bars)) if "coda" in bars[k].jumps]
    leave = next((k for k in range(first, i + 1) if "to coda" in bars[k].jumps), None)
    if leave is None and len(codas) > 1 and codas[0] <= i:          # the first sign says where to leave
        leave = codas[0]
    coda = None if leave is None else next((k for k in codas if k > i), next((k for k in codas if k > leave), None))
    return first, i if coda is not None else fine, leave if coda is not None else None, coda


def unfold(bars):
    """Indexes of the bars in the order in which they are played. After a jump, repeats are not taken and the last ending is."""
    last_of = {}                     # bar with an ending: highest number of its group
    k = 0
    while k < len(bars):
        end = k
        while end < len(bars) and bars[end].ending:
            end += 1
        for i in range(k, end):
            last_of[i] = max(max(bars[j].ending) for j in range(k, end))
        k = max(end, k + 1)
    out, i, start, turn, way, origin, used = [], 0, 0, 1, None, 0, set()
    while i < len(bars) and len(out) < LONGEST:
        bar = bars[i]
        if bar.forward and i != start:
            start, turn = i, 1
        if not bar.ending or (last_of[i] if way else turn) in bar.ending:
            out.append(i)
            if way and i == way[2]:
                i = start = way[3]
                turn, way = 1, None
                continue
            if bar.backward and not way:
                if turn < (last_of[i] if bar.ending else bar.backward):
                    turn, i = turn + 1, start
                    continue
                start, turn = i + 1, 1
            elif bar.ending and not (i + 1 < len(bars) and bars[i + 1].ending):
                start, turn = i + 1, 1
            if not way and i not in used and bar.jumps & {"da capo", "dal segno"}:
                used.add(i)
                way, origin = _jump(bars, i), i
                i = way[0]
                continue
        if way and i == way[1]:                  # what comes after the sign is another movement
            i = start = origin + 1
            turn, way = 1, None
            continue
        i += 1
    return out
