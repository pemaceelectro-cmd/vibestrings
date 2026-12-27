"""Instruments: strings and tuning, body, hands, bow, pickups."""
from __future__ import annotations

import copy
from dataclasses import replace
from tkinter import ttk

import numpy as np

from ..audition import Request, note_name
from ..model import harpsichord, piano
from ..presets import bodies, instruments, strings
from ..presets.fields import Field, PresetError, check_fields, get
from .editor import Editor
from .theme import ACCENT, DARK, DIM, EDGE, PANEL, TEXT
from .widgets import Form, Plot, tk

FAMILIES = {"acoustic": ("bowed", "guitar"), "electric": ("solid",), "piano": ("soundboard",), "harpsichord": ("soundboard",)}
KEYBOARDS = ("piano", "harpsichord")


class InstrumentEditor(Editor):
    type = "instrument"
    closed = ("Bowing", "Vibrato", "Controls and electronics", "Pickup 1", "Pickup 2", "Pickup 3")

    def make(self, frame):
        px = self.theme.px
        self.selected = 0
        self.neck = tk.Canvas(frame, height=px(140), width=px(200), background=DARK, highlightthickness=0)
        self.neck.pack(fill="x", pady=(0, px(4)))
        self.neck.bind("<Configure>", lambda e: self._neck())
        self.neck.bind("<Button-1>", self._pick)
        self.stretch = Plot(frame, self.theme, 220)
        self.with_strings = ttk.Frame(frame)
        self.tree = ttk.Treeview(self.with_strings, show="headings", height=6, selectmode="browse", columns=("note", "name", "tension"))
        self.tree.pack(fill="x")
        self.tree.bind("<<TreeviewSelect>>", self._selected)
        buttons = ttk.Frame(self.with_strings)
        buttons.pack(fill="x", pady=px(3))
        self.add = ttk.Button(buttons, text="Add string", command=self._add)
        self.remove = ttk.Button(buttons, text="Remove string", command=self._remove)
        self.add.pack(side="left", padx=(0, px(4)))
        self.remove.pack(side="left")
        self.row = Form(self.with_strings, self.theme, self._set_string, self.app.error)
        self.row.pack(fill="x")

    def forms(self):
        return [*super().forms(), self.row]

    def zoomed(self):
        self.neck.configure(height=self.theme.px(140), width=self.theme.px(200))
        self.stretch.zoomed()
        self._columns()

    def groups(self):
        kind = instruments.kind_of(self.doc)
        found = [e for e in self.library.list("body") if self._fits(kind, self.library.load("body", e.id))]
        body = Field(("body",), "Body", kind="choice", choices=tuple(e.id for e in found), names=tuple(e.name for e in found))
        return [("Body", (body,)), *instruments.fields(self.doc)]

    @staticmethod
    def _fits(kind, body):
        return bodies.kind_of(body) in FAMILIES[kind] and (kind not in KEYBOARDS or bodies.layout_of(body) == kind)

    def refresh(self, slow=True):
        super().refresh(slow)
        for field, row in self.form.rows.items():        # it is kept with the references, not the parameters
            if field.path == ("body",):
                row.show(get(self.doc, ("references", "body")))

    def set_field(self, field, value, merge=None):
        if field.path == ("body",):
            return self.edit("Body", lambda doc: doc["references"].update(body=value))
        return super().set_field(field, value, merge)

    def check(self, doc):
        """Everything but the modes of the body, which take time."""
        for _, group in instruments.fields(doc):
            check_fields(group, doc["parameters"])
        self._tuned(doc)
        if doc["parameters"]["kind"] == "electric":
            light = copy.deepcopy(doc)
            instruments.build(light, *self.library.parts(light))

    def _tuned(self, doc):
        """The strings at their tension."""
        rows, out = doc["parameters"].get("strings", []), []
        for row in rows:
            check_fields(instruments.string_fields(doc), row)
            s = strings.build(self.library.load("string", row["string"]))
            out.append(instruments.tuned(s, row["open_note"], row["detune_cents"]))
        if any(a["open_note"] >= b["open_note"] for a, b in zip(rows, rows[1:])):
            raise PresetError("strings go from the lowest to the highest open note")
        return out

    # Right side
    def display(self):
        kind = instruments.kind_of(self.doc)
        if kind in KEYBOARDS:
            self.with_strings.pack_forget()
            self.neck.pack_forget()
            self.stretch.pack(fill="both", expand=True)
            return
        self.stretch.pack_forget()
        self.neck.pack(fill="x", pady=(0, self.theme.px(4)))
        self.with_strings.pack(fill="both", expand=True)
        rows = self.doc["parameters"]["strings"]
        self.selected = min(self.selected, len(rows) - 1)
        self.strings = self._tuned(self.doc)
        self._columns()
        self.tree.delete(*self.tree.get_children())
        for i, (row, s) in enumerate(zip(rows, self.strings)):
            cents = f" {row['detune_cents']:+g}" if row["detune_cents"] else ""
            self.tree.insert("", "end", iid=str(i), values=(note_name(row["open_note"]) + cents, self._string_name(row["string"]), f"{s.tension:.1f}"))
        self.tree.selection_set(str(self.selected))
        bowed = instruments.is_bowed(self.doc)
        for button in (self.add, self.remove):
            button.state(["disabled" if bowed else "!disabled"])
        self._string_form()
        self._neck()

    def _string_name(self, id_):
        entry = self.library.entries["string"].get(id_)
        return entry.name if entry else f"{id_} (missing)"

    def _columns(self):
        for c, text, width in (("note", "Open note", 72), ("name", "String", 200), ("tension", "Tension, N", 76)):
            self.tree.heading(c, text=text)
            self.tree.column(c, width=self.theme.px(width), minwidth=self.theme.px(50), anchor="e" if c == "tension" else "w")

    def _string_form(self):
        entries = self.library.list("string")
        first, *others = instruments.string_fields(self.doc)
        first = replace(first, kind="choice", choices=tuple(e.id for e in entries), names=tuple(e.name for e in entries))
        self.row.show([(f"String {self.selected + 1}", (first, *others))], self.doc["parameters"]["strings"][self.selected])

    def _selected(self, _):
        picked = self.tree.selection()
        if picked and int(picked[0]) != self.selected:
            self.row.flush()
            self.selected = int(picked[0])
            self._string_form()
            self._neck()

    def draw(self):
        kind = instruments.kind_of(self.doc)
        if kind == "piano":
            keys = np.arange(1, 89)
            self.stretch.show("Stretch of the tuning, cents. Strings and hammers are computed key by key.", "key",
                              [(keys, piano.stretch(), ACCENT, 2)], (1, 88), (-20, 40))
        elif kind == "harpsichord":
            keys = np.array(harpsichord.KEYS)
            curves = [(keys, [np.log2(100 * harpsichord.length(k, choir)) for k in keys], colour, 2)
                      for choir, colour in ((harpsichord.LOWER, ACCENT), (harpsichord.FOUR, TEXT))]
            self.stretch.show("Length of the strings, octaves above 1 cm: 8', then 4' below. Strings and jacks are computed key by key.", "key",
                              curves, (1, 61), (2, 8))

    def _neck(self):
        """Static view: strings, frets, and what sets them in motion or listens to them."""
        if instruments.kind_of(self.doc) in KEYBOARDS or not hasattr(self, "strings"):
            return
        c, p, px = self.neck, self.doc["parameters"], self.theme.px
        c.delete("all")
        w, h, small = c.winfo_width(), c.winfo_height(), self.theme.fonts["small"]
        longest = max(s.length for s in self.strings)
        left, right, top, bottom = px(34), w - px(12), px(18), h - px(18)

        def x(from_bridge):
            return right - from_bridge / longest * (right - left)

        reach = p["pluck"]["top_reach_semitones"]
        end = x(longest * 2 ** (-reach / 12))
        c.create_rectangle(left, top - px(6), end, bottom + px(6), fill=PANEL, outline="")
        c.create_line(left, top - px(6), left, bottom + px(6), fill=TEXT, width=px(3))
        c.create_line(right, top - px(6), right, bottom + px(6), fill=ACCENT, width=px(4))
        if p["left_hand"]["stop"] == "fret":
            for k in range(1, reach + 1):
                at = x(longest * 2 ** (-k / 12))
                c.create_line(at, top - px(6), at, bottom + px(6), fill=DIM if k % 12 == 0 else EDGE, width=px(2))
                if k in (3, 5, 7, 9, 12, 15, 17, 19, 21, 24):
                    c.create_text((at + x(longest * 2 ** (-(k - 1) / 12))) / 2, h - 2, anchor="s", text=str(k), fill=DIM, font=small)
        count = len(self.strings)
        self.lanes = [bottom - (bottom - top) * (i / (count - 1) if count > 1 else 0.5) for i in range(count)]
        gap = (bottom - top) / max(1, count - 1)
        for i, pickup in enumerate(p.get("pickups", [])):
            for coil in pickup["coils_m"]:
                for k, y in enumerate(self.lanes):
                    place = coil[k] if isinstance(coil, list) else coil
                    if place is not None:
                        at, half = x(place), max(2, pickup["aperture_m"] / 2 / longest * (right - left))
                        c.create_rectangle(at - half, y - 0.45 * min(gap, px(24)), at + half, y + 0.45 * min(gap, px(24)), fill=EDGE, outline=DIM)
        thickest = max(s.diameter for s in self.strings)
        for i, (row, s, y) in enumerate(zip(p["strings"], self.strings, self.lanes)):
            chosen = i == self.selected
            c.create_line(x(s.length), y, right, y, fill=ACCENT if chosen else TEXT, width=max(1, px(1 + 3 * s.diameter / thickest)))
            c.create_text(left - px(5), y, anchor="e", text=note_name(row["open_note"]), fill=ACCENT if chosen else TEXT, font=small)
            if "bow_to_bridge_m" in row:
                at = x(row["bow_to_bridge_m"])
                c.create_rectangle(at - px(2), y - px(7), at + px(2), y + px(7), fill=DIM, outline="")
        at = x(p["pluck"]["from_bridge_m"])
        c.create_line(at, top - px(6), at, bottom + px(6), fill=ACCENT, dash=(3, 3))
        c.create_text(at, 1, anchor="n", text="pluck", fill=ACCENT, font=small)
        if instruments.is_bowed(self.doc):
            c.create_text(x(min(r["bow_to_bridge_m"] for r in p["strings"])), 1, anchor="n", text="bow", fill=DIM, font=small)

    def _pick(self, event):
        """A click near a string chooses it."""
        if getattr(self, "lanes", None):
            at = min(range(len(self.lanes)), key=lambda i: abs(self.lanes[i] - event.y))
            self.tree.selection_set(str(at))

    # Strings
    def _set_string(self, field, value, merge=None):
        at = self.selected

        def apply(doc):
            row = doc["parameters"]["strings"][at]
            row[field.path[0]] = value
            if field.path[0] == "string":          # a new string comes with its own pitch when it fits there
                note = instruments.nominal(strings.build(self.library.load("string", value)))
                notes = [r["open_note"] for r in doc["parameters"]["strings"]]
                if (at == 0 or notes[at - 1] < note) and (at + 1 == len(notes) or note < notes[at + 1]):
                    row["open_note"] = note
        return self.edit(f"{field.label}, string {at + 1}", apply, merge and (*merge, at))

    def _add(self):
        def apply(doc):
            rows = doc["parameters"]["strings"]
            if len(rows) >= instruments.STRINGS_MAX:
                raise PresetError(f"an instrument has 1 to {instruments.STRINGS_MAX} strings")
            if any(isinstance(c, list) for q in doc["parameters"].get("pickups", []) for c in q["coils_m"]):
                raise PresetError("a pickup of this instrument has one coil per string: their number is fixed")
            rows.append({**rows[-1], "open_note": rows[-1]["open_note"] + 5})
        if self.edit("Add string", apply):
            self.selected = len(self.doc["parameters"]["strings"]) - 1
            self.refresh(slow=False)

    def _remove(self):
        def apply(doc):
            rows = doc["parameters"]["strings"]
            if len(rows) == 1:
                raise PresetError("an instrument keeps at least one string")
            if any(isinstance(c, list) for q in doc["parameters"].get("pickups", []) for c in q["coils_m"]):
                raise PresetError("a pickup of this instrument has one coil per string: their number is fixed")
            rows.pop(self.selected)
        self.edit("Remove string", apply)

    def open(self, doc, saved=True):
        self.selected = 0
        super().open(doc, saved)

    def request(self, host, **kw):
        found, body = self.library.parts(self.doc)
        at = self.selected if "strings" in self.doc["parameters"] and kw.get("what") == "note" else None
        return Request(copy.deepcopy(self.doc), found, body, string=at, **kw)
