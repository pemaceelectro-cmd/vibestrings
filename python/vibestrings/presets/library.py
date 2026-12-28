"""Presets on disk: the ones of VibeStrings, which are never written, and those of the person."""
from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from . import bodies, ensembles, instruments, strings
from .fields import PresetError, get

FACTORY = Path(__file__).resolve().parents[3] / "presets"
FOLDERS = {"string": "strings", "body": "bodies", "instrument": "instruments", "ensemble": "ensembles"}
VERSIONS = {"string": (1, 2), "body": (1,), "instrument": (1,), "ensemble": (1,)}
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
        raise PresetError("not a string, body, instrument or ensemble preset")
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
        mine = {(d["type"], d["id"]): d for d in changed}

        def find(type_, id_):
            return copy.deepcopy(mine[type_, id_]) if (type_, id_) in mine else self.load(type_, id_)

        names = {row.get("string") for row in get(doc, ("parameters", "strings"), []) if isinstance(row, dict)}
        return {n: find("string", n) for n in sorted(map(str, names))}, find("body", get(doc, ("references", "body")))

    def build(self, doc, changed=()):
        """The object of the engine; PresetError if the preset cannot be used."""
        if doc["type"] == "string":
            return strings.build(doc)
        if doc["type"] == "body":
            kind = bodies.kind_of(doc)
            return bodies.build(doc, {"solid": (0.65, 0.4), "soundboard": (40,)}.get(kind, 4))
        if doc["type"] == "ensemble":
            return ensembles.build(doc, {id_: self.build(self.load("instrument", id_), changed) for id_ in ensembles.instruments_of(doc)})
        return instruments.build(doc, *self.parts(doc, changed))

    # One file to give an instrument to someone, with its strings and body.
    def bundle(self, doc):
        found, body = self.parts(doc)
        return {**copy.deepcopy(doc), "embedded": [*found.values(), body]}

    def unpack(self, doc):
        """The instrument of such a file. Its strings and body are saved when the library does not have
        them; a different preset with the same id gets a new one."""
        doc = copy.deepcopy(doc)
        names = {}
        parts = [check_envelope(part) for part in doc.pop("embedded", [])]
        if any(part["type"] not in ("string", "body") for part in parts):
            raise PresetError("an instrument holds strings and a body, nothing else")
        for part in parts:                   # all are checked before any is written
            self.build(part)
        for part in parts:
            key = part["type"], part["id"]
            if self._docs.get(key) == part:
                continue
            if key in self._docs:
                part = {**part, "id": self.free_id(part["type"], part["id"])}
                names[key] = part["id"]
            self.save(part)
        for row in get(doc, ("parameters", "strings"), []):
            row["string"] = names.get(("string", row["string"]), row["string"])
        body = get(doc, ("references", "body"))
        if ("body", body) in names:
            doc["references"]["body"] = names["body", body]
        return doc

