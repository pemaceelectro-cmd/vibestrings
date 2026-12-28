"""What the words over a score say about the tempo: "Allegro ma non troppo", "♩ = 72", "un peu plus vite", "poco rit.", "a tempo"...

The words come from `interpret.plain`: small letters, without most accents. The figures for tempo words are usual values, set by judgement.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MIDDLE = 100.0                   # beats a minute: neither slow nor fast, and what is played when the score says nothing
SLOWEST, FASTEST = 10.0, 600.0   # quarter notes a minute
LONGEST = 100                    # characters: a longer text is a remark, not a tempo

# Beats a minute. In the text, the first name wins; at the same place, the longest one.
NAMES = {
    "larghissimo": 36, "grave": 40, "largo": 48, "larghetto": 60, "lento": 52, "adagissimo": 48, "adagio": 58, "adagietto": 68, "andante": 76, "andantino": 84,
    "moderato": 100, "allegretto": 108, "allegro moderato": 116, "allegro": 128, "allegro molto": 144, "allegro vivace": 144, "molto allegro": 144, "animato": 126,
    "vivace": 150, "vivo": 150, "vivacissimo": 164, "presto": 172, "prestissimo": 190,
    "lent": 52, "lentement": 52, "modere": 96, "moderement": 96, "anime": 126, "vif": 144, "vivement": 144, "vite": 150, "rapide": 150,
    "langsam": 56, "mäßig": 96, "mässig": 96, "massig": 96, "gehend": 80, "bewegt": 116, "lebhaft": 138, "schnell": 144, "rasch": 144, "geschwind": 144,
    "slow": 56, "slowly": 56, "moderate": 100, "moderately": 100, "lively": 138, "fast": 144, "quickly": 144,
    "menuet": 116, "menuett": 116, "menuetto": 116, "minuet": 116, "minuetto": 116, "tempo di valse": 156, "tempo di valzer": 156, "waltz": 156, "tempo di marcia": 112,
    "alla marcia": 112}
# Rather a character than a tempo: followed only when the score has said nothing else yet.
CHARACTERS = {"sostenuto": 66, "maestoso": 84, "tranquillo": 72, "cantabile": 72, "ruhig": 66, "calme": 60, "feierlich": 60, "agitato": 138, "con fuoco": 138, "con brio": 138,
              "con moto": 108, "valse": 156, "walzer": 156, "marcia": 112, "marche": 112, "marsch": 112, "march": 112}


def _any(names):
    return re.compile(rf"\b({'|'.join(sorted(map(re.escape, names), key=len, reverse=True))})\b")


_NAMES, _CHARACTERS = _any(NAMES), _any(CHARACTERS)
_QUICK = r"(mosso|allegro|presto|vivace|vivo|animato|agitato|stretto|vite|vif|rapide|anime|fast|quickly|lively|schnell|lebhaft|bewegt|rasch)"
_CALM = r"(lento|largo|adagio|tranquillo|calmo|sostenuto|ritenuto|lent|lentement|calme|retenu|slow|slowly|langsam|ruhig)"
_MORE, _LESS = r"\b(piu|più|plus|more)", r"\b(meno|moins|less|weniger)"
QUICKER = re.compile(rf"{_MORE} {_QUICK}\b|{_LESS} {_CALM}\b|\b(schneller|geschwinder|rascher|bewegter|lebhafter|belebter|faster|quicker|livelier)\b")
CALMER = re.compile(rf"{_MORE} {_CALM}\b|{_LESS} {_QUICK}\b|\b(langsamer|ruhiger|breiter|slower|broader|calmer)\b")
SLOWING = re.compile(r"\b(rit|ritard|ritardando|ritar|riten|ritenuto|ritenendo|rall|rallent|rallentando|allarg|allargando|slargando|slentando|lentando|trattenuto|calando|"
                     r"morendo|smorz|smorzando|cedez|cédez|cedant|retenu|retenez|en retenant|ralentir|ralentissez|(en )?ralentissant|en elargissant|elargir|elargissez|"
                     r"gedehnt|zögernd|zurückhalten|zurückhaltend|verlangsamen|verbreitern|slow down|slowing)\b")
HURRYING = re.compile(r"\b(accel|acceler|accelerando|stringendo|stretto|affrett|affrettando|incalzando|animando|pressez|en pressant|serrez|en serrant|animez|en animant|"
                      r"accelerez|en accelerant|beschleunigen|beschleunigend|eilend|drängend|speed up|speeding up)\b")
# Alone it is short for stringendo, elsewhere it is a string: "on the G string".
STRING = re.compile(r"^((poco|molto|un|sempre|a) )*string\b(?! \w+et\b| orch| trio)")
GRADUAL = re.compile(r"\b(poco a poco|peu a peu|peu à peu|nach und nach|allmählich|gradually|little by little|immer|sempre|werden|werdend|de plus en plus)\b")
LITTLE = re.compile(r"\b(poco|pochiss|pochissimo|un peu|etwas|a little|slightly|ein wenig)\b")
MUCH = re.compile(r"\b(molto|assai|tres|sehr|very|beaucoup|viel|much)\b")
# Shades of a tempo word.
NOT_TOO = re.compile(r"\b(non (troppo|tanto|molto)|pas trop|nicht (zu|allzu)|not too|sans (lenteur|rigueur|presser))\b")
NOT = re.compile(r"\b(nicht|not|pas)\b")
FAIRLY = re.compile(r"\b(poco|un peu|assez|etwas|ziemlich|fairly|rather|quasi)\b")

FIRST = re.compile(r"\btempo (primo|i|1|del principio|del tema)(\b|[º°])|\b(i|1|1o)[º°]? tempo\b|\b(premier|1er|1 er) (mouvement|mouvt|mvt|tempo)\b|\b(erstes|1\.) (tempo|zeitma(ß|ss))|"
                   r"\b(mouvement|tempo) (initial|du debut)\b|\bcome prima\b|\boriginal tempo\b")
BACK = re.compile(r"\b(a|al|in|im|au) ?tempo\b|\b(au|a) (mouvement|mouvt|mvt)\b|^(tempo|mouvement|mouvt)$|\btempo giusto\b|\bim zeitma(ß|ss)")
SAME = re.compile(r"\b(l'istesso|l’istesso|istesso|lo stesso|(le )?m[eê]me|the same|dasselbe|gleiches) (tempo|mouvement|mouvt|zeitma(ß|ss))")
DOUBLED = re.compile(r"\bdoppio movimento\b|\b(doppio|twice) (piu mosso|più mosso|as fast)\b|\bdeux fois plus vite\b|\bdoppelt so schnell\b|\bdouble time\b")
HALVED = re.compile(r"\bdoppio (piu|più) lento\b|\b(twice|half) as (slow|fast)\b|\bdeux fois (plus lent|moins vite)\b|\bhalf time\b|\b(la )?met[aà] (movimento|tempo)\b")
# Heads of the minuet played again, and remarks about another passage.
ELSEWHERE = re.compile(r"\b(da capo|d\. ?c|dal segno|d\. ?s|seconda volta|2nd time|2e fois)\b")

# "♩. = 72", "q = 72", "noire pointée = 72", "M.M. 72", "(= 72)", "72 bpm". The private characters are those of the music fonts (SMuFL).
_SIGNS = (("\U0001d15d\ueca2\ue1d2", 4.0), ("\U0001d15e\ueca3\ue1d3", 2.0), ("♩\U0001d15f\ueca5\ue1d5", 1.0), ("♪\U0001d160\ueca7\ue1d7", 0.5), ("\U0001d161\ueca9\ue1d9", 0.25))
_LENGTHS = {**{sign: length for signs, length in _SIGNS for sign in signs},
            **dict.fromkeys(("w", "ronde", "whole", "semibreve", "ganze"), 4.0), **dict.fromkeys(("h", "blanche", "half", "minim", "halbe", "minima"), 2.0),
            **dict.fromkeys(("q", "noire", "quarter", "crotchet", "viertel", "semiminima"), 1.0), **dict.fromkeys(("e", "croche", "eighth", "quaver", "achtel", "croma"), 0.5),
            **dict.fromkeys(("s", "double croche", "sixteenth", "semiquaver", "sechzehntel"), 0.25)}
_UNIT = "|".join(sorted(map(re.escape, _LENGTHS), key=len, reverse=True))
_FIGURE = r"(?P<low>\d{1,3}([.,]\d+)?)( ?(-|–|—|/|a|à|to|bis) ?(?P<high>\d{2,3}([.,]\d+)?))?(?![\d.,]*\d)"
_ABOUT = r"((ca|circa|c|env|environ|about|approx|etwa)\b\.? ?|~ ?|≈ ?)?"
MARK = re.compile(rf"(?<!\w)(?P<unit>{_UNIT})(( note)? ?(?P<dot>\.|·|\U0001d16d|\uecb7|pointee|dotted|punktierte?))?( note)? ?(=|≈) ?{_ABOUT}{_FIGURE}")
BARE_MARK = re.compile(rf"(\bm\. ?m\b\.? ?=? ?|\bmm\b\.? ?=? ?|(^|[ (\[])= ?){_ABOUT}{_FIGURE}|\b(?P<bpm>\d{{2,3}}([.,]\d+)?) ?bpm\b")


def figure(text):
    """Of a metronome mark: "72", "ca. 72", "120-132" (the middle). None without a figure."""
    found = re.search(_FIGURE, (text or "").strip())
    return _between(found) if found else None


def _between(found):
    low, high = (float(x.replace(",", ".")) if x else None for x in (found["low"], found["high"]))
    return (low + high) / 2 if high and high > low else low


def written_mark(words, beat):
    """Quarter notes a minute of a metronome mark typed as text, or None. beat: quarter notes, when no note is named."""
    found = MARK.search(words)
    if found:
        value = _between(found) * _LENGTHS[found["unit"]] * (1.5 if found["dot"] else 1.0)
    else:
        found = BARE_MARK.search(words)
        if not found:
            return None
        value = (float(found["bpm"].replace(",", ".")) if found["bpm"] else _between(found)) * beat
    return value if SLOWEST <= value <= FASTEST else None


def named(words, opening=False):
    """Beats a minute of a tempo word, or None. opening: nothing gave a tempo before, so a character counts."""
    if len(words) > LONGEST or ELSEWHERE.search(words):
        return None
    found, table = _NAMES.search(words), NAMES
    if not found and opening:
        found, table = _CHARACTERS.search(words), CHARACTERS
    if not found:
        return None
    value, rest = float(table[found[0]]), words[:found.start()] + words[found.end():]
    way = 1.0 if value > MIDDLE else -1.0 if value < 90.0 else 0.0
    if NOT_TOO.search(rest):
        return value * (1 - 0.07 * way)
    if NOT.search(rest):
        return MIDDLE
    if "con moto" in rest:
        return value * 1.1
    if MUCH.search(rest):
        return value * (1 + 0.1 * way)
    # "quasi allegretto" after the name is about the other word.
    return value * (1 - 0.07 * way) if FAIRLY.search(words[:found.start()]) else value


@dataclass(frozen=True)
class Said:
    """What some words ask for. kind: "", "set" (value: beats a minute), "mark" (quarter notes a minute), "scale" (value: a ratio), "bend" (the same,
    little by little), "back" (to the usual tempo), "first" (to the first one), "same" (the beat keeps its length)."""
    kind: str = ""
    value: float = 0.0
    long: bool = False           # a bend: poco a poco, over all that follows
    until_end: bool = False


def understand(words, beat=1.0, opening=False):
    """`Said` for the words over one place. beat: quarter notes in a beat."""
    value = written_mark(words, beat)
    if value:
        return Said("mark", value)
    if len(words) > LONGEST:
        return Said()
    if FIRST.search(words):
        return Said("first")
    if SAME.search(words):
        return Said("same")
    if HALVED.search(words) or DOUBLED.search(words):
        return Said("scale", 0.5 if HALVED.search(words) else 2.0)
    slower, faster = CALMER.search(words), QUICKER.search(words)
    gradual, power = bool(GRADUAL.search(words)), 1.0
    if LITTLE.search(re.sub(r"poco a poco|peu (a|à) peu", "", words)):
        power = 0.5
    elif MUCH.search(words):
        power = 1.5
    if ELSEWHERE.search(words):
        return Said()
    if (slower or faster) and not gradual:
        return Said("scale", (0.88 if slower else 1.12) ** power)
    slower, faster = slower or SLOWING.search(words), faster or HURRYING.search(words) or STRING.search(words)
    if slower or faster:
        return Said("bend", (0.72 if slower else 1.3) ** power, gradual, bool(re.search(r"\b(al|alla|à la|bis zum|to the) (fine|fin|ende|schluss|end)\b", words)))
    if BACK.search(words):
        return Said("back")
    value = named(words, opening)
    return Said("set", value) if value else Said()
