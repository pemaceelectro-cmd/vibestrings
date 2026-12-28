"""Ensembles: sections, seats, room, and how much the musicians differ."""
from __future__ import annotations

import copy
from dataclasses import replace
from tkinter import ttk

from ..acoustics.microphone import members
from ..ensemble.layout import seats
from ..ensemble.listen import EnsembleRequest
from ..presets import ensembles, instruments
from ..presets.fields import Field, PresetError, get, put
from .editor import Editor
from .plan import COLOURS, Mark, Plan, yaw_of
from .theme import ACCENT
from .widgets import Form, Tip


def request(library, doc, microphones=None, **kw):
    """The ensemble with all that it needs. microphones: a preset to use instead of its own."""
    parts = {}
    for id_ in ensembles.instruments_of(doc):
        instrument = library.load("instrument", id_)
        parts[id_] = instrument, *library.parts(instrument)
    id_ = ensembles.microphones_of(doc)
    return EnsembleRequest(copy.deepcopy(doc), copy.deepcopy(microphones) or (id_ and library.load("microphones", id_)), parts, **kw)


def seat_marks(scene, chosen=None):
    """Marks of the players, by section. chosen: (section, rank or None)."""
    out = []
    for k, (section, places) in enumerate(zip(scene.sections, seats(scene).values())):
        for rank, (x, y, _) in enumerate(places):
            out.append(Mark((k, rank), x, y, COLOURS[k % len(COLOURS)], section.name if rank == 0 else "", chosen in ((k, rank), (k, None))))
    return out


class EnsembleEditor(Editor):
    type = "ensemble"
    closed = ("Conductor",)

    def make(self, frame):
        px = self.theme.px
        self.section, self.rank = 0, None
        self.plan = Plan(frame, self.theme, self._picked, self._moved_seat)
        self.plan.pack(fill="both", expand=True)
        bar = ttk.Frame(frame)
        bar.pack(fill="x", pady=px(3))
        self.whole = ttk.Button(bar, text="Whole room", command=self._whole)
        self.whole.pack(side="left")
        self.facts = ttk.Label(bar, style="DimBack.TLabel")
        self.facts.pack(side="left", padx=px(8))
        self.tree = ttk.Treeview(frame, show="headings", height=5, selectmode="browse", columns=("name", "instrument", "players", "level"))
        self.tree.pack(fill="x")
        self.tree.bind("<<TreeviewSelect>>", self._selected)
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=px(3))
        self.add = ttk.Button(buttons, text="Add section", command=self._add)
        self.remove = ttk.Button(buttons, text="Remove section", command=self._remove)
        self.usual = ttk.Button(buttons, text="Usual seat", command=self._usual)
        for button in (self.add, self.remove, self.usual):
            button.pack(side="left", padx=(0, px(4)))
        Tip(self.usual, "Puts the chosen player back in the rows of the section.", self.theme)
        self.row = Form(frame, self.theme, self._set_section, self.app.error, ("Seats of the section",))
        self.row.pack(fill="x")
        self.player = Form(frame, self.theme, self._set_player, self.app.error)
        self.player.pack(fill="x")

    def forms(self):
        return [*super().forms(), self.row, self.player]

    def zoomed(self):
        self.plan.zoomed()
        self._columns()

    def _columns(self):
        for c, text, width in (("name", "Section", 130), ("instrument", "Instrument", 100), ("players", "Players", 55), ("level", "Level, dB", 65)):
            self.tree.heading(c, text=text)
            self.tree.column(c, width=self.theme.px(width), minwidth=self.theme.px(40), anchor="e" if c in ("players", "level") else "w")

    @property
    def sections(self):
        return self.doc["parameters"]["sections"]

    def groups(self):
        entries = self.library.list("microphones")
        mics = Field(("microphones",), "Microphones", kind="choice", choices=tuple(e.id for e in entries), names=tuple(e.name for e in entries),
                     help="Made in the Microphones tab.")
        return [("Microphones", (mics,)), ("Room", (ensembles.SPACE, *ensembles.ROOM)), ("Conductor", ensembles.CONDUCTOR), ("Musicians", ensembles.HUMAN)]

    def refresh(self, slow=True):
        super().refresh(slow)
        for field, row in self.form.rows.items():        # kept with the references, not the parameters
            if field.path == ("microphones",):
                row.show(get(self.doc, ("references", "microphones")))

    def set_field(self, field, value, merge=None):
        if field.path == ("microphones",):
            return self.edit("Microphones", lambda doc: doc.setdefault("references", {}).update(microphones=value))
        if field.path == ("room", "space"):
            return self.edit("Room", lambda doc: doc["parameters"]["room"].update(ensembles.room_values(value)))
        if field.path[:2] == ("room", "size_m"):
            def apply(doc):                              # an old file does not say its size
                room = doc["parameters"]["room"]
                room.setdefault("size_m", ensembles.room_values(room["space"])["size_m"])[field.path[2]] = value
            return self.edit(field.label, apply, merge)
        return super().set_field(field, value, merge)

    def check(self, doc):
        self.library.scene(doc)

    # Right side
    def display(self):
        self.section = min(self.section, len(self.sections) - 1)
        if self.rank is not None and self.rank >= self.sections[self.section]["players"]:
            self.rank = None
        self.scene = scene = self.library.scene(self.doc)
        self._columns()
        self.tree.delete(*self.tree.get_children())
        for k, s in enumerate(self.sections):
            entry = self.library.entries["instrument"].get(s["instrument"])
            self.tree.insert("", "end", iid=str(k), values=(s["name"], entry.name if entry else s["instrument"], s["players"], f"{s['level_db']:g}"), tags=(str(k),))
            self.tree.tag_configure(str(k), foreground=COLOURS[k % len(COLOURS)])
        self.tree.selection_set(str(self.section))
        self.remove.state(["disabled" if len(self.sections) == 1 else "!disabled"])
        t60 = scene.room.rt60()[2:4].mean()
        self.facts.configure(text=f"{scene.players} players     {scene.room.volume:.0f} m³     reverberation {t60:.1f} s")
        self._chosen_forms()
        self._plan()

    def _plan(self):
        scene, setup = self.scene, self.scene.microphones
        marks = seat_marks(scene, (self.section, self.rank))
        x, y = scene.conductor
        marks.append(Mark("conductor", x, y, ACCENT, "conductor"))
        main = members(setup.kind)
        for m in setup.microphones(scene.conductor):
            marks.append(Mark(None, *m.position[:2], ACCENT, yaw=yaw_of(m), pattern=m.pattern, dim=m.name not in main))
        self.plan.show(scene.room, marks)

    def _chosen_forms(self):
        row = self.sections[self.section]
        bowed = [e for e in self.library.list("instrument") if instruments.is_bowed(self.library.load("instrument", e.id))]
        others = [s for s in self.sections if s is not row]
        fields = {f.path: f for f in ensembles.SECTION}
        about = [fields["name",], fields["id",],
                 replace(fields["instrument",], kind="choice", choices=tuple(e.id for e in bowed), names=tuple(e.name for e in bowed)),
                 fields["players",], fields["level_db",],
                 replace(fields["doubles", "section"], kind="choice", choices=(None, *(s["id"] for s in others)), names=("Nobody", *(s["name"] for s in others)))]
        if row.get("doubles"):
            about.append(replace(fields["doubles", "semitones"], optional=False))
        self.row.show([(f"Section: {row['name']}", about), ("Seats of the section", [f for p, f in fields.items() if p[0] == "seats"])], row)
        self.usual.state(["!disabled" if self.rank is not None and "seat_m" in ensembles.musician(row, self.rank) else "disabled"])
        if self.rank is None:
            self.player.pack_forget()
            return
        seat = seats(self.scene)[row["id"]][self.rank]
        found = {"profile": "usual", "level_db": 0.0, **ensembles.musician(row, self.rank), "seat_m": list(seat)}
        self.player.show([(f"Player {self.rank + 1} of {row['players']}", ensembles.MUSICIAN[1:])], found)
        self.player.pack(fill="x")

    def _whole(self):
        self.plan.set_whole(not self.plan.whole)
        self.whole.configure(text="Musicians only" if self.plan.whole else "Whole room")

    def _selected(self, _):
        picked = self.tree.selection()
        if picked and int(picked[0]) != self.section:
            self.row.flush()
            self.player.flush()
            self.section, self.rank = int(picked[0]), None
            self._chosen_forms()
            self._plan()

    def _picked(self, key):
        if key == "conductor":
            return
        if not (self.row.flush() and self.player.flush()):
            return
        self.section, self.rank = key
        self.tree.selection_set(str(self.section))
        self._chosen_forms()
        self._plan()

    def _moved_seat(self, key, x, y):
        merge = "place", key, self.plan.gesture
        if key == "conductor":
            self.edit("Conductor", lambda doc: doc["parameters"]["room"].update(conductor_m=[x, y]), merge)
        else:
            self._seat({0: x, 1: y}, merge)

    def _seat(self, moved, merge=None):
        seat = [round(float(u), 3) for u in seats(self.scene)[self.sections[self.section]["id"]][self.rank]]
        for axis, value in moved.items():
            seat[axis] = value
        at, rank = self.section, self.rank
        return self.edit(f"Seat of player {rank + 1}", lambda doc: ensembles.set_musician(doc["parameters"]["sections"][at], rank, seat_m=seat), merge)

    # Sections and players
    def _set_section(self, field, value, merge=None):
        at = self.section

        def apply(doc):
            rows = doc["parameters"]["sections"]
            row = rows[at]
            if field.path == ("doubles", "section"):
                row.pop("doubles", None)
                if value is not None:
                    row["doubles"] = dict(section=value, semitones=0)
                return
            if field.path == ("id",):                    # those that double it follow
                for other in rows:
                    if get(other, ("doubles", "section")) == row["id"]:
                        other["doubles"]["section"] = value
            put(row, field.path, value)
            if field.path == ("players",) and "musicians" in row:
                row["musicians"] = [m for m in row["musicians"] if m["player"] <= value]
        return self.edit(f"{field.label}, {self.sections[at]['name']}", apply, merge and (*merge, at))

    def _set_player(self, field, value, merge=None):
        if field.path[0] == "seat_m":
            if value is None:
                self._chosen_forms()
                return False
            return self._seat({field.path[1]: value}, merge and (*merge, self.section, self.rank))
        at, rank = self.section, self.rank
        return self.edit(f"{field.label}, player {rank + 1}",
                         lambda doc: ensembles.set_musician(doc["parameters"]["sections"][at], rank, **{field.path[0]: value}), merge and (*merge, at, rank))

    def _usual(self):
        at, rank = self.section, self.rank
        self.edit("Usual seat", lambda doc: ensembles.set_musician(doc["parameters"]["sections"][at], rank, seat_m=None))

    def _add(self):
        def apply(doc):
            rows = doc["parameters"]["sections"]
            new = copy.deepcopy(rows[self.section])
            ids, base = {r["id"] for r in rows}, new["id"].rstrip("0123456789").rstrip("_")
            new["id"] = next(f"{base}_{k}" for k in range(2, 10**4) if f"{base}_{k}" not in ids)
            new["name"] = f"{new['name']}, copy"
            new.pop("musicians", None)
            # Behind the one it was copied from.
            deep = max(1, new["players"] // 6)
            new["seats"]["first_row_m"] = round(new["seats"]["first_row_m"] + deep * new["seats"]["row_m"], 2)
            rows.append(new)
        if self.edit("Add section", apply):
            self.section, self.rank = len(self.sections) - 1, None
            self.refresh(slow=False)

    def _remove(self):
        def apply(doc):
            rows = doc["parameters"]["sections"]
            if len(rows) == 1:
                raise PresetError("an ensemble keeps at least one section")
            gone = rows.pop(self.section)["id"]
            for row in rows:
                if get(row, ("doubles", "section")) == gone:
                    del row["doubles"]
        self.edit("Remove section", apply)

    def open(self, doc, saved=True):
        self.section, self.rank = 0, None
        super().open(doc, saved)

    # Listening
    def hosts(self):
        return [(None, "All the sections"), *((s["id"], s["name"]) for s in self.sections)]

    def gestures(self, host):
        return ()

    def request(self, host, what="phrase", **_):
        self.library.scene(self.doc)
        return request(self.library, self.doc, what=what, section=host)
