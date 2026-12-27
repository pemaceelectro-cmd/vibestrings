"""Strings: dimensions, material, construction, losses."""
from __future__ import annotations

import copy
from tkinter import ttk

import numpy as np

from ..audition import Request, note_name
from ..presets import instruments, strings
from ..presets.fields import PresetError
from .editor import Editor
from .theme import ACCENT, DIM, EDGE, TEXT
from .widgets import Plot, tk

WIRE = ("#9d8f80", "#b5793f", "#d3a15f", "#8f6a45", "#c7b299")


class StringEditor(Editor):
    type = "string"
    closed = ("Torsion (bow)",)

    def make(self, frame):
        px = self.theme.px
        self.facts = ttk.Label(frame, justify="left")
        self.facts.pack(fill="x", padx=px(4))
        self.section = tk.Canvas(frame, height=px(96), width=px(200), background=self.theme.root["background"], highlightthickness=0)
        self.section.pack(fill="x", pady=px(3))
        self.section.bind("<Configure>", lambda e: self._cut())
        self.stretch = Plot(frame, self.theme, 135)
        self.stretch.pack(fill="both", expand=True)
        self.decay = Plot(frame, self.theme, 135)
        self.decay.pack(fill="both", expand=True, pady=px(4))
        self.tools = ttk.Frame(frame)
        self.tools.pack(fill="x")
        self.solid = [ttk.Button(self.tools, text=f"Plain {m}", command=lambda m=m: self._solid(m)) for m in strings.SOLIDS]
        self.wound = [ttk.Button(self.tools, text="Add winding", command=self._add), ttk.Button(self.tools, text="Remove winding", command=self._remove)]

    def zoomed(self):
        self.section.configure(height=self.theme.px(96), width=self.theme.px(200))
        self.stretch.zoomed()
        self.decay.zoomed()

    def groups(self):
        return strings.fields(self.doc)

    def check(self, doc):
        strings.build(doc)

    def display(self):
        s = strings.build(self.doc)
        self.string = s
        self.facts.configure(text=(
            f"Tension {s.tension:.1f} N ({s.tension / 9.81:.1f} kgf)     Open note {note_name(instruments.nominal(s))}\n"
            f"Diameter {s.diameter * 1e3:.3f} mm     Mass {s.linear_density * 1e3:.3f} g/m\n"
            f"Inharmonicity B {s.inharmonicity:.2e}     Impedance {s.impedance:.3f} kg/s"))
        wound = "construction" in self.doc["parameters"]
        for button in (*self.solid, *self.wound):
            button.pack_forget()
        for button in self.wound if wound else self.solid:
            button.pack(side="left", padx=(0, self.theme.px(4)))
        self._cut()

    def _cut(self):
        """The string seen from its end, and along."""
        c, p = self.section, self.doc["parameters"]
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        size, y = 0.44 * h, h / 2
        x = size + 8
        layers = [(self.string.diameter, WIRE[0])]
        if "construction" in p:
            from ..model.wound import from_json
            core = from_json(p["construction"])
            sizes = [core.winding_seat]
            for winding in core.windings:
                sizes.append(sizes[-1] + 2 * winding.thickness)
            layers = [(d, WIRE[i % len(WIRE)]) for i, d in enumerate(sizes)][::-1]
        for d, colour in layers:
            r = size * d / self.string.diameter
            c.create_oval(x - r, y - r, x + r, y + r, fill=colour, outline=EDGE)
        # Seen along, at the same scale: each layer is peeled further back.
        start, room = 2 * size + 24, w - 2 * size - 32
        for k, (d, colour) in enumerate(layers):
            r, end = size * d / self.string.diameter, start + room * (k + 1) / len(layers)
            begin = start + room * k / len(layers)
            c.create_rectangle(begin, y - r, end, y + r, fill=colour, outline=EDGE)
            if k + 1 < len(layers):
                wire = max(3.0, size * (d - layers[k + 1][0]) / self.string.diameter)
                for u in np.arange(begin + wire, end, wire):
                    c.create_line(u, y - r, u, y + r, fill=EDGE)
        c.create_text(w - 4, h - 1, anchor="se", text=f"⌀ {self.string.diameter * 1e3:.3f} mm", fill=TEXT, font=self.theme.fonts["small"])

    def draw(self):
        before = None
        if self.doc["id"] in self.library.entries["string"]:
            before = strings.build(self.library.load("string", self.doc["id"]))
        n = np.arange(1, 41)

        def sharp(s):
            return 1200 * np.log2(s.partial_frequency(n) / (n * s.f0))

        def fall(s):          # s, to -60 dB, by the losses of the string alone
            f = s.partial_frequency(n)
            return 6 * np.log(10) / (2 * np.pi * f * s.loss_factor(f))

        now, old = sharp(self.string), sharp(before) if before else None
        self.stretch.show("Partials above the exact multiples, cents", "partial", self._pair(n, now, old), (1, 40), (0, max(5.0, 1.1 * now.max())))
        now, old = fall(self.string), fall(before) if before else None
        self.decay.show("Decay to −60 dB without the body, s", "partial", self._pair(n, now, old), (1, 40), (0, 1.1 * now.max()))

    @staticmethod
    def _pair(x, now, old):
        return [(x, old, DIM, 1)] * (old is not None) + [(x, now, ACCENT, 2)]

    def _solid(self, material):
        self.edit(f"Plain {material}", lambda doc: strings.make_solid(doc, material))

    def _add(self):
        def apply(doc):
            windings = doc["parameters"]["construction"]["windings"]
            windings.append(copy.deepcopy(windings[-1]))
        self.edit("Add winding", apply)

    def _remove(self):
        def apply(doc):
            windings = doc["parameters"]["construction"]["windings"]
            if len(windings) < 2:
                raise PresetError("a wound string keeps at least one winding")
            windings.pop()
        self.edit("Remove winding", apply)

    def hosts(self):
        """The instruments that have this string, then the others that have strings, the nearest first."""
        me, note = self.doc["id"], instruments.nominal(strings.build(self.doc))
        found = []
        for e in self.library.list("instrument"):
            rows = self.library.load("instrument", e.id)["parameters"].get("strings", [])
            if rows:
                mine = any(r.get("string") == me for r in rows)
                found.append((not mine, min(abs(r.get("open_note", 0) - note) for r in rows), e.id, e.name))
        return [(id_, name) for *_, id_, name in sorted(found, key=lambda f: f[:2])]

    def request(self, host, **kw):
        doc = self.library.load("instrument", host)
        rows, me = doc["parameters"]["strings"], self.doc["id"]
        at = next((i for i, r in enumerate(rows) if r["string"] == me), None)
        if at is None:        # in the place of the nearest one, at its own pitch
            note = instruments.nominal(strings.build(self.doc))
            at = min(range(len(rows)), key=lambda i: abs(rows[i]["open_note"] - note))
            rows[at].update(string=me, open_note=note, detune_cents=0.0)
        found, body = self.library.parts(doc, (self.doc,))
        return Request(doc, found, body, string=at, **kw)
