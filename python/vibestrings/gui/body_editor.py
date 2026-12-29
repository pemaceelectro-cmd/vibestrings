"""Bodies: size, wood, bridge and modes."""
from __future__ import annotations

from tkinter import ttk

import numpy as np

from ..audition import Request
from ..presets import bodies
from ..presets.fields import Field, PresetError, check_fields, get
from ..resonators.modal_body import radiated
from .editor import Editor
from .theme import ACCENT, DIM
from .widgets import Form, Plot

COLUMNS = ("source", "waves", "first", "second", "third")
VIEWS = ("Motion of the bridge", "Sound at 1 m")
SIZES = {("length_m",), ("width_m",)}
CURVE_NAMES = {"radiation_trim": "Balance of the computed modes", "mobility": "Mobility at the bridge", "loss": "Loss factor"}
# (strings to build the body with, port that is shown)
SHOWN = {"bowed": (4, 3), "guitar": (6, 4), "solid": ((0.65, 0.55, 0.45), 0), "soundboard": ((40,), 0)}


class BodyEditor(Editor):
    type = "body"
    closed = ("Feet of the bridge", "Strings on the bridge", "Computed modes", "Microphones", *CURVE_NAMES.values())

    def make(self, frame):
        px = self.theme.px
        self.selected = None                       # ("entered", index) or ("computed", key)
        self.cache = None
        self.view = ttk.Combobox(frame, values=VIEWS, state="readonly", width=22, font=self.theme.fonts["text"])
        self.view.current(0)
        self.view.pack(anchor="e")
        self.view.bind("<<ComboboxSelected>>", lambda e: (self.view.selection_clear(), self.draw()))
        self.plot = Plot(frame, self.theme, 150, click=self._near)
        self.plot.pack(fill="x", pady=px(3))
        box = ttk.Frame(frame)
        box.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(box, show="headings", height=5, selectmode="browse", columns=COLUMNS)
        bar = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Configure>", lambda e: self.after(30, self._keep_in_view))
        self.tree.bind("<<TreeviewSelect>>", self._selected)
        self.tree.tag_configure("computed", foreground=DIM)
        self.tree.tag_configure("edited", foreground=ACCENT)
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=px(3))
        self.add = ttk.Button(buttons, text="Add mode", command=self._add)
        self.remove = ttk.Button(buttons, text="Delete mode", command=self._remove)
        self.release = ttk.Button(buttons, text="Back to computed", command=self._release)
        for b in (self.add, self.remove, self.release):
            b.pack(side="left", padx=(0, px(4)))
        self._columns()
        self.mode = Form(frame, self.theme, self._set_mode, self.app.error, columns=2, slider=False)
        self.mode.pack(fill="x")

    def forms(self):
        return [*super().forms(), self.mode]

    def zoomed(self):
        self.plot.zoomed()
        self._columns()

    def groups(self):
        doc = self.doc
        groups = list(bodies.fields(doc))
        for key, unit, low, high in bodies.CURVES[bodies.kind_of(doc)]:
            scale, shown = (1e6, "×10⁻⁶ s/kg") if key == "mobility" else (100.0, "%") if key == "loss" else (1.0, unit)
            points = get(doc, ("parameters", key), [])
            if not points:
                continue
            groups.append((CURVE_NAMES[key], tuple(
                Field((key, i, 1), f"{hz:g} Hz", shown, low, high, scale, log=key != "radiation_trim") for i, (hz, _) in enumerate(points))))
        return groups

    def check(self, doc):
        bodies.spec_of(doc)

    def set_field(self, field, value, merge=None):
        if field.path in SIZES and bodies.kind_of(self.doc) in ("bowed", "guitar", "soundboard"):
            return self.edit(field.label, lambda doc: bodies.resize(doc, field.path, value), merge)
        return super().set_field(field, value, merge)

    # Modes
    def display(self):
        kind = self.kind = bodies.kind_of(self.doc)
        entered = self.doc["parameters"].get("modes", [])
        if self.selected and self.selected[0] == "entered" and self.selected[1] >= len(entered):
            self.selected = None
        self.add.state(["!disabled" if bodies.ENTERED[kind] else "disabled"])
        self._mode_form()

    def draw(self):
        """The table and the curve: they need the modes to be computed."""
        try:
            self.computed = bodies.computed_modes(self.doc)
            strings, port = SHOWN[self.kind]
            body = bodies.build(self.doc, strings)
        except PresetError as error:
            self.plot.message(str(error))
            self.app.error(str(error))
            return
        self._table()
        top = max(1500.0, 1.05 * float(body.freq.max()))
        f = np.geomspace(20.0, top, 700)
        # Resonances are narrow: put points on each of them.
        f = np.unique(np.r_[f, body.freq[body.freq > 20.0]])
        curves = []
        key = self.doc["id"], self.view.get()
        if self.cache is None or self.cache[0] != key:
            old = None
            if self.doc["id"] in self.library.entries["body"]:
                old = bodies.build(self.library.load("body", self.doc["id"]), strings)
            self.cache = key, old and (f, self._level(old, f, port))
        if self.cache[1]:
            curves.append((*self.cache[1], DIM, 1))
        level = self._level(body, f, port)
        curves.append((f, level, ACCENT, 2))
        peak = np.max(level[np.isfinite(level)], initial=-200.0)
        self.plot.show(f"{self.view.get()}, dB", "Hz", curves, (20.0, top), (peak - 60, peak + 5), True,
                       [m["frequency_hz"] for m in self.doc["parameters"].get("modes", [])] + [v[0] for _, v, e in self.computed if e],
                       f"{len(body.freq)} modes")

    def _level(self, body, f, port):
        if self.view.current() == 1:
            y = radiated(body, f, port)
        else:
            w, w0 = 2 * np.pi * f[:, None], 2 * np.pi * body.freq
            y = np.sum(body.ports[:, port] ** 2 * 1j * w / body.mass / (w0**2 - w**2 + 1j * w * w0 / body.q_factor), axis=1)
        with np.errstate(divide="ignore"):
            return 20 * np.log10(np.abs(y))

    def _columns(self):
        kind = bodies.kind_of(self.doc)
        shown = (bodies.COMPUTED[kind] or bodies.ENTERED[kind])[:3]
        names = ["", "Half waves", *(f"{f.label}, {f.unit}" if f.unit else f.label for f in shown), ""]
        for c, name, width in zip(COLUMNS, names, (62, 72, 82, 46, 86)):
            self.tree.heading(c, text=name)
            self.tree.column(c, width=self.theme.px(width), minwidth=self.theme.px(40), anchor="w" if c in ("source", "waves") else "e")

    def _table(self):
        self._columns()
        self.tree.delete(*self.tree.get_children())
        self.items = {}
        shown = (bodies.COMPUTED[self.kind] or bodies.ENTERED[self.kind])[:3]
        rows = [(m["frequency_hz"], ("entered", i), "entered", "", [m.get(f.path[0]) for f in shown])
                for i, m in enumerate(self.doc["parameters"].get("modes", []))]
        for key, values, edited in self.computed:
            rows.append((values[0], ("computed", key), "edited" if edited else "computed", self._waves(key), values[:3]))
        for _, which, source, waves, values in sorted(rows, key=lambda r: r[0]):
            texts = ["" if v is None else f"{v * f.scale:.4g}" for v, f in zip(values, shown)]
            item = self.tree.insert("", "end", values=(source, waves, *texts), tags=(source,))
            self.items[item] = which
        self._select()

    def _waves(self, key):
        if self.kind == "guitar":
            return f"{key[0]} × {key[1]}"
        where = bodies.PLATES[key[0]] if self.kind == "bowed" else "ribs" if key[0] == "ribs" else "board"
        return f"{where} {key[1]} × {key[2]}"

    def _select(self):
        for item, which in self.items.items():
            if which == self.selected:
                self.tree.selection_set(item)
                self.after(30, self._keep_in_view)
                break
        self._mode_form()

    def _keep_in_view(self):
        """The form below the table changes its height."""
        for item in self.tree.selection():
            self.tree.see(item)

    def _selected(self, _):
        picked = self.tree.selection()
        if picked and self.items[picked[0]] != self.selected:
            self.mode.flush()
            self.selected = self.items[picked[0]]
            self._mode_form()

    def _near(self, hz):
        """A click on the curve picks the nearest mode."""
        def freq(which):
            return (self.doc["parameters"]["modes"][which[1]]["frequency_hz"] if which[0] == "entered"
                    else next(v[0] for k, v, _ in self.computed if k == which[1]))
        if self.items:
            self.selected = min(self.items.values(), key=lambda w: abs(np.log(freq(w) / hz)))
            self._select()

    def _mode_form(self):
        source, key = self.selected or (None, None)
        edited = False
        if source == "entered":
            fields, values = bodies.ENTERED[self.kind], self.doc["parameters"]["modes"][key]
            title = "Entered mode"
        elif source == "computed":
            found = next(((v, e) for k, v, e in getattr(self, "computed", []) if k == key), None)
            if found is None:
                self.selected = None
                return self._mode_form()
            fields, edited = bodies.COMPUTED[self.kind], found[1]
            values = {f.path[0]: v for f, v in zip(fields, found[0])}
            title = f"{'Edited' if edited else 'Computed'} mode, {self._waves(key)}" + ("" if edited else ": a change fixes its values")
        if source is None:
            self.mode.show([("Choose a mode to change it", ())], {})
        else:
            self.mode.show([(title, fields)], values)
        self.remove.state(["!disabled" if source == "entered" else "disabled"])
        self.release.state(["!disabled" if edited else "disabled"])

    def _set_mode(self, field, value, merge=None):
        if self.selected is None:
            return False
        source, key = self.selected

        def apply(doc):
            if source == "entered":
                mode = doc["parameters"]["modes"][key]
                mode[field.path[0]] = value
                check_fields(bodies.ENTERED[self.kind], mode)
            else:
                values = next(v for k, v, _ in self.computed if k == key)
                bodies.edit_mode(doc, key, [value if f == field else v for f, v in zip(bodies.COMPUTED[self.kind], values)])
        accepted = self.edit(f"{field.label} of a mode", apply, merge)
        if accepted and source == "computed":
            self.computed = bodies.computed_modes(self.doc)       # the next change starts from these values
            self._mode_form()
        return accepted

    def _add(self):
        def apply(doc):
            modes = doc["parameters"]["modes"]
            near = dict(modes[self.selected[1]] if self.selected and self.selected[0] == "entered" else modes[-1])
            near["frequency_hz"] = round(near["frequency_hz"] * 1.1, 1)
            if near.get("radiation_m2", 0) is None:
                near["radiation_m2"] = 0.0
            modes.append(near)
        if self.edit("Add mode", apply):
            self.selected = "entered", len(self.doc["parameters"]["modes"]) - 1
            self._mode_form()

    def _remove(self):
        key = self.selected[1]
        self.selected = None
        self.edit("Delete mode", lambda doc: doc["parameters"]["modes"].pop(key))

    def _release(self):
        key = self.selected[1]
        if self.edit("Back to computed", lambda doc: bodies.release_mode(doc, key)):
            self.computed = bodies.computed_modes(self.doc)
            self._mode_form()

    def open(self, doc, saved=True):
        self.selected = None
        super().open(doc, saved)

    def undo(self):
        self.computed = []
        super().undo()

    def redo(self):
        self.computed = []
        super().redo()

    def hosts(self):
        """The instruments that have this body, then those that can take it."""
        kind, me, found = bodies.kind_of(self.doc), self.doc["id"], []
        for e in self.library.list("instrument"):
            other = get(self.library.load("instrument", e.id), ("references", "body"))
            if other == me or (("body", other) in self.library._docs and bodies.kind_of(self.library.load("body", other)) == kind):
                found.append((other != me, e.id, e.name))
        return [(id_, name) for _, id_, name in sorted(found, key=lambda f: f[0])]

    def request(self, host, **kw):
        doc = self.library.load("instrument", host)
        doc["references"]["body"] = self.doc["id"]
        found, body = self.library.parts(doc, (self.doc,))
        return Request(doc, found, body, **kw)
