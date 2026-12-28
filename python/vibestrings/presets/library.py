"""Presets on disk: the ones of VibeStrings, which are never written, and those of the person."""
from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from . import bodies, ensembles, instruments, microphones, strings
from .fields import PresetError, get

FACTORY = Path(__file__).resolve().parents[3] / "presets"
FOLDERS = {"string": "strings", "body": "bodies", "instrument": "instruments", "ensemble": "ensembles", "microphones": "microphones"}
VERSIONS = {"string": (1, 2), "body": (1,), "instrument": (1,), "ensemble": (1,), "microphones": (1,)}
LARGEST = 20e6               # bytes, no preset comes near


def user_folder():
    """`VibeStrings` in the home folder, or $VIBESTRINGS_HOME."""
    return Path(os.environ.get("VIBESTRINGS_HOME") or Path.home() / "VibeStrings")


def _refuse(text):
    raise PresetError(f"{text} is not a number that a preset can hold")


def parse(text):
    """The content of a preset file, with its envelope checked."""
    try:
        doc = json.loads(text, parse_constant=_refuse)
    except (json.JSONDecodeError, RecursionError) as error:
        raise PresetError(f"not a JSON file: {error}") from error
    return check_envelope(doc)


def check_envelope(doc):
    if not isinstance(doc, dict) or doc.get("type") not in FOLDERS:
        raise PresetError("not a string, body, instrument, ensemble or microphone preset")
    if doc.get("schema_version") not in VERSIONS[doc["type"]]:
        raise PresetError(f"schema version {doc.get('schema_version')} is not supported: this file may come from a newer VibeStrings")
    for key in ("id", "name"):
        if not isinstance(doc.get(key), str) or not doc[key].strip():
            raise PresetError(f"the preset has no {key}")
    if doc["id"] != slug(doc["id"]):
        raise PresetError(f"the id {doc['id']!r} must be made of small letters, digits, - and _")
    if not isinstance(doc.get("parameters"), dict):
        raise PresetError("the preset has no parameters")
    return doc


def text_of(doc):
    """The same content always gives the same text."""
    return json.dumps(doc, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def write(path, text):
    """All or nothing: a crash leaves the file as it was."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    name = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(name, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, path)
    except BaseException:
        name.unlink(missing_ok=True)
        raise


def slug(name):
    return re.sub(r"[^a-z0-9_-]+", "_", name.lower()).strip("_")[:60] or "preset"


@dataclass(frozen=True)
class Entry:
    id: str
    name: str
    path: Path
    factory: bool


class Library:
    def __init__(self, factory=FACTORY, user=None):
        self.factory, self.user = Path(factory), Path(user) if user else user_folder() / "presets"
        self.problems = []           # (path, message) of files left out
        self.refresh()

    def refresh(self):
        self.entries, self._docs, self.problems = {t: {} for t in FOLDERS}, {}, []
        for root, factory in ((self.factory, True), (self.user, False)):
            for type_, folder in FOLDERS.items():
                for path in sorted((root / folder).glob(f"*.{type_}.json")):
                    try:
                        doc = self.read(path, type_)
                        if doc["id"] in self.entries[type_]:
                            raise PresetError(f"the id {doc['id']} is already used")
                    except (PresetError, OSError, UnicodeDecodeError) as error:
                        self.problems.append((path, str(error)))
                        continue
                    self.entries[type_][doc["id"]] = Entry(doc["id"], doc["name"], path, factory)
                    self._docs[type_, doc["id"]] = doc

    @staticmethod
    def read(path, type_=None):
        if Path(path).stat().st_size > LARGEST:
            raise PresetError("this file is too large for a preset")
        doc = parse(Path(path).read_text(encoding="utf-8"))
        if type_ and doc["type"] != type_:
            raise PresetError(f"this is a {doc['type']} preset, not a {type_}")
        return doc

    def list(self, type_):
        """Presets of the person after those of VibeStrings, by name."""
        return sorted(self.entries[type_].values(), key=lambda e: (not e.factory, e.name.lower()))

    def load(self, type_, id_):
        """A copy, free to be changed."""
        if (type_, id_) not in self._docs:
            raise PresetError(f"the {type_} preset {id_} is missing")
        return copy.deepcopy(self._docs[type_, id_])

    def find(self, type_, id_, changed=()):
        """A copy of the one in `changed`, else of the saved one."""
        mine = next((d for d in changed if (d["type"], d["id"]) == (type_, id_)), None)
        return copy.deepcopy(mine) if mine else self.load(type_, id_)

    def is_factory(self, type_, id_):
        entry = self.entries[type_].get(id_)
        return bool(entry and entry.factory)

    def free_id(self, type_, name):
        base = slug(name)
        if base not in self.entries[type_]:
            return base
        return next(f"{base[:56]}_{k}" for k in range(2, 10**6) if f"{base[:56]}_{k}" not in self.entries[type_])

    def save(self, doc):
        """Write a preset of the person. The presets of VibeStrings are never written."""
        doc = check_envelope(copy.deepcopy(doc))
        type_, id_ = doc["type"], doc["id"]
        if self.is_factory(type_, id_):
            raise PresetError("the presets of VibeStrings are protected: save a copy under another name")
        self.build(doc)
        old = self.entries[type_].get(id_)
        path = old.path if old else self.user / FOLDERS[type_] / f"{id_}.{type_}.json"
        write(path, text_of(doc))
        self.entries[type_][id_] = Entry(id_, doc["name"], path, False)
        self._docs[type_, id_] = doc
        return path

    def parts(self, doc, changed=()):
        """(string presets by id, body preset) of an instrument. changed: presets to use instead of the
        saved ones, such as one being edited."""
        names = {row.get("string") for row in get(doc, ("parameters", "strings"), []) if isinstance(row, dict)}
        return {n: self.find("string", n, changed) for n in sorted(map(str, names))}, self.find("body", get(doc, ("references", "body")), changed)

    def build(self, doc, changed=()):
        """The object of the engine; PresetError if the preset cannot be used."""
        if doc["type"] == "string":
            return strings.build(doc)
        if doc["type"] == "body":
            kind = bodies.kind_of(doc)
            return bodies.build(doc, {"solid": (0.65, 0.4), "soundboard": (40,)}.get(kind, 4))
        if doc["type"] == "ensemble":
            return ensembles.build(doc, {id_: self.build(self.find("instrument", id_, changed), changed) for id_ in ensembles.instruments_of(doc)},
                                   self._setup(doc, changed))
        if doc["type"] == "microphones":
            return microphones.build(doc)
        return instruments.build(doc, *self.parts(doc, changed))

    def _setup(self, doc, changed=()):
        id_ = ensembles.microphones_of(doc)
        return None if id_ is None else microphones.build(self.find("microphones", id_, changed))

    def scene(self, doc, changed=()):
        """`Ensemble` without its instruments: room, seats and microphones. Quick, for the plans."""
        for id_ in ensembles.instruments_of(doc):
            if not instruments.is_bowed(self.load("instrument", id_)):
                raise PresetError(f"{id_}: only bowed instruments play in an ensemble in this version")
        return ensembles.build(doc, None, self._setup(doc, changed))

    # One file to give a preset to someone, with all that it needs.
    def bundle(self, doc):
        """An instrument with its strings and body, an ensemble with its instruments and microphones. The others need nothing."""
        parts = []
        if doc["type"] == "instrument":
            found, body = self.parts(doc)
            parts = [*found.values(), body]
        elif doc["type"] == "ensemble":
            for id_ in ensembles.instruments_of(doc):
                whole = self.bundle(self.load("instrument", id_))
                parts += [p for p in whole.pop("embedded") if p not in parts] + [whole]
            if (id_ := ensembles.microphones_of(doc)) is not None:
                parts.append(self.load("microphones", id_))
        return {**copy.deepcopy(doc), "embedded": parts} if parts else copy.deepcopy(doc)

    def unpack(self, doc):
        """The preset of such a file. What it needs is saved when the library does not have it; a different preset
        with the same id gets a new one."""
        doc = copy.deepcopy(doc)
        order = {"string": 0, "body": 0, "instrument": 1, "microphones": 1}
        known = {"instrument": ("string", "body"), "ensemble": tuple(order)}.get(doc["type"], ())
        parts = [check_envelope(part) for part in doc.pop("embedded", [])]
        if any(part["type"] not in known for part in parts):
            raise PresetError(f"a file of type {doc['type']} holds {' and '.join(known) or 'nothing'} presets, nothing else" if known
                              else f"a file of type {doc['type']} holds no other preset")
        parts.sort(key=lambda part: order[part["type"]])
        for part in parts:                   # all are checked before any is written
            self.build(part, parts)
        names = {}
        for part in parts:
            key = part["type"], part["id"]
            part = self._renamed(part, names)
            if self._docs.get(key) == part:
                continue
            if key in self._docs:
                part = {**part, "id": self.free_id(part["type"], part["id"])}
                names[key] = part["id"]
            self.save(part)
        return self._renamed(doc, names)

    @staticmethod
    def _renamed(doc, names):
        """The same preset, with the new ids of what it needs."""
        doc = copy.deepcopy(doc)
        if doc["type"] == "instrument":
            for row in get(doc, ("parameters", "strings"), []):
                row["string"] = names.get(("string", row["string"]), row["string"])
        if doc["type"] == "ensemble":
            for row in get(doc, ("parameters", "sections"), []):
                row["instrument"] = names.get(("instrument", row["instrument"]), row["instrument"])
        for type_, id_ in doc.get("references", {}).items():
            if (type_, id_) in names:
                doc["references"][type_] = names[type_, id_]
        return doc
