"""Microphones: the main array, spot microphones, and the mixing desk. Shown around one of the ensembles."""
from __future__ import annotations

from tkinter import ttk

from ..acoustics.microphone import members
from ..ensemble.layout import seats
from ..presets import microphones
from ..presets.fields import PresetError, put
from . import ensemble_editor
from .editor import Editor
from .plan import Mark, Plan, yaw_of
from .theme import ACCENT, TEXT
from .widgets import Form, Tip


class MicrophoneEditor(Editor):
    type = "microphones"

    def make(self, frame):
        px = self.theme.px
        self.selected, self.problem = 0, ""          # row of the desk: the array, then the spots
        self.plan = Plan(frame, self.theme, self._picked, self._moved_mark, self._turned)
        self.plan.pack(fill="both", expand=True)
        bar = ttk.Frame(frame)
        bar.pack(fill="x", pady=px(3))
        self.whole = ttk.Button(bar, text="Whole room", command=self._whole)
        self.whole.pack(side="left")
        self.facts = ttk.Label(bar, style="DimBack.TLabel")
        self.facts.pack(side="left", padx=px(8))
        self.tree = ttk.Treeview(frame, show="headings", height=7, selectmode="browse", columns=("name", "on", "gain", "pan", "delay"))
        self.tree.pack(fill="x")
        self.tree.bind("<<TreeviewSelect>>", self._selected)
        self.buttons = ttk.Frame(frame)
        self.buttons.pack(fill="x", pady=px(3))
        for k, (text, command, help) in enumerate((
                ("Add spot", self._add, "A microphone close to some players."),
                ("Spot on each section", self._each, "One over each section of the ensemble shown, in place of the present spots."),
                ("Remove spot", self._remove, "The array keeps its microphones: switch them off instead."),
                ("Align delays", self._align, "Delays each spot so that the players nearest to it are heard there when they are heard by the array."))):
            button = ttk.Button(self.buttons, text=text, command=command)
            button.grid(row=k // 2, column=k % 2, sticky="ew", padx=(0, px(4)), pady=(0, px(3)))
            Tip(button, help, self.theme)
            if command == self._remove:
                self.remove = button
        self.row = Form(frame, self.theme, self._set_row, self.app.error)
        self.row.pack(fill="x")

    def forms(self):
        return [*super().forms(), self.row]

    def zoomed(self):
        self.plan.zoomed()
        self._columns()

    def _columns(self):
        for c, text, width in (("name", "Microphone", 150), ("on", "On", 35), ("gain", "Gain, dB", 60), ("pan", "Pan, %", 55), ("delay", "Delay, ms", 65)):
            self.tree.heading(c, text=text)
            self.tree.column(c, width=self.theme.px(width), minwidth=self.theme.px(30), anchor="w" if c in ("name", "on") else "e")

    @property
    def array(self):
        return self.doc["parameters"]["array"]

    @property
    def spots(self):
        return self.doc["parameters"]["spots"]

    @property
    def names(self):
        return members(self.array["kind"])

    def groups(self):
        return microphones.fields(self.doc)

    def set_field(self, field, value, merge=None):
        if field == microphones.KIND:
            return self.edit("Array", lambda doc: microphones.set_kind(doc, value))
        return super().set_field(field, value, merge)

    def check(self, doc):
        microphones.build(doc)

    # The ensemble around them
    def ensemble(self):
        """The preset chosen in the bar at the bottom: the one of the Ensemble tab by default."""
        id_ = self.app.host_id() if self.app.ready and self.app.editor is self else None
        return self.library.load("ensemble", id_) if id_ else self.app.ensemble.doc

    def _around(self):
        doc = self.ensemble()
        scene = self.library.scene(doc)
        try:
            self.library.scene({**doc, "references": {"microphones": self.doc["id"]}}, (self.doc,))
            self.problem = ""
        except PresetError as error:
            self.problem = str(error)
        return scene

    def host_changed(self):
        self.refresh(slow=False)

    shown = host_changed                     # the ensemble may have changed on its tab

    # Right side
    def display(self):
        self.selected = min(self.selected, len(self.names) + len(self.spots) - 1)
        self.setup = microphones.build(self.doc)
        self.scene = self._around()
        self._columns()
        self.tree.delete(*self.tree.get_children())
        rows = [*zip(self.names, self.array["channels"]), *((s["name"], s) for s in self.spots)]
        for k, (name, r) in enumerate(rows):
            pan = "" if (self.array["kind"], k) == ("Mid-Side", 1) else f"{100 * r['pan']:g}"
            self.tree.insert("", "end", iid=str(k), values=(name, "yes" if r["on"] else "no", f"{r['gain_db']:g}", pan, f"{1000 * r['delay_s']:.3g}"))
        self.tree.selection_set(str(self.selected))
        self._row_form()
        self._plan()

    def _row_form(self):
        k = self.selected - len(self.names)
        self.remove.state(["!disabled" if k >= 0 else "disabled"])
        if k >= 0:
            self.row.show([(f"Spot {k + 1}", microphones.SPOT)], self.spots[k])
        else:
            self.row.show([(f"{self.array['kind']}: {self.names[self.selected]}", microphones.channel_fields(self.array["kind"], self.selected))],
                          self.array["channels"][self.selected])

    def _plan(self):
        scene, spot = self.scene, self.selected - len(self.names)
        marks = [Mark(None, m.x, m.y, m.colour) for m in ensemble_editor.seat_marks(scene)]
        cx, cy = scene.conductor
        marks.append(Mark(None, cx, cy, ACCENT, "conductor"))
        a = self.array
        for m, name in zip(self.setup.microphones(scene.conductor), self.names):
            if name == m.name:                           # those that are on: the spots come after
                marks.append(Mark(None, *m.position[:2], ACCENT, yaw=yaw_of(m), pattern=m.pattern, selected=spot < 0))
        marks.append(Mark("array", cx + a["position_m"][0], cy + a["position_m"][1], ACCENT, a["kind"], spot < 0, a["yaw_deg"], None))
        for k, s in enumerate(self.spots):
            marks.append(Mark(k, cx + s["position_m"][0], cy + s["position_m"][1], TEXT, s["name"], k == spot, s["yaw_deg"],
                              microphones.PATTERNS[s["pattern"]], not s["on"]))
        self.plan.show(scene.room, marks)
        count = len(self.setup.microphones())
        self.facts.configure(text=self.problem or f"{count} microphone{'s' * (count > 1)} on. {self.ensemble()['name']}",
                             style="Error.Status.TLabel" if self.problem else "DimBack.TLabel")

    def _whole(self):
        self.plan.set_whole(not self.plan.whole)
        self.whole.configure(text="Musicians only" if self.plan.whole else "Whole room")

    def _choose(self, k):
        if k != self.selected and self.row.flush():
            self.selected = k
            self.tree.selection_set(str(k))
            self._row_form()
            self._plan()

    def _selected(self, _):
        picked = self.tree.selection()
        if picked:
            self._choose(int(picked[0]))

    def _picked(self, key):
        if key != "array":
            self._choose(len(self.names) + key)
        elif self.selected >= len(self.names):
            self._choose(0)

    def _block(self, doc, key):
        p = doc["parameters"]
        return p["array"] if key == "array" else p["spots"][key]

    def _moved_mark(self, key, x, y):
        cx, cy = self.scene.conductor
        self.edit("Place", lambda doc: self._block(doc, key).update(position_m=[round(x - cx, 2), round(y - cy, 2), self._block(doc, key)["position_m"][2]]),
                  ("place", key, self.plan.gesture))

    def _turned(self, key, yaw):
        self.edit("Turned to", lambda doc: self._block(doc, key).update(yaw_deg=yaw), ("turn", key, self.plan.gesture))

    # The desk
    def _set_row(self, field, value, merge=None):
        at, count = self.selected, len(self.names)

        def apply(doc):
            p = doc["parameters"]
            put(p["array"]["channels"][at] if at < count else p["spots"][at - count], field.path, value)
        return self.edit(f"{field.label}, {self.names[at] if at < count else self.spots[at - count]['name']}", apply, merge and (*merge, at))

    def _add(self):
        def apply(doc):
            doc["parameters"]["spots"].append(microphones.new_spot(f"Spot {len(self.spots) + 1}", (0.0, -1.5, 2.2)))
        if self.edit("Add spot", apply):
            self.selected = len(self.names) + len(self.spots) - 1
            self.refresh(slow=False)

    def _each(self):
        places, scene = seats(self.scene), self.scene

        def apply(doc):
            doc["parameters"]["spots"] = [microphones.spot_over(s.name, places[s.id], scene.conductor) for s in scene.sections]
            self._on_time(doc)
        self.edit("Spot on each section", apply)

    def _remove(self):
        at = self.selected - len(self.names)
        if at >= 0:
            self.edit("Remove spot", lambda doc: doc["parameters"]["spots"].pop(at))

    def _on_time(self, doc):
        everyone = [p for places in seats(self.scene).values() for p in places]
        microphones.align(doc, everyone, self.scene.conductor, self.scene.room.sound_speed)

    def _align(self):
        self.edit("Align delays", self._on_time)

    def open(self, doc, saved=True):
        self.selected = 0
        super().open(doc, saved)

    # Listening
    def hosts(self):
        mine = self.app.ensemble.doc
        return [(None, f"{mine['name']} (Ensemble tab)"), *((e.id, e.name) for e in self.library.list("ensemble"))]

    def gestures(self, host):
        return ()

    def request(self, host, what="phrase", **_):
        doc = self.ensemble()
        self.library.scene({**doc, "references": {"microphones": self.doc["id"]}}, (self.doc,))
        return ensemble_editor.request(self.library, doc, self.doc, what=what)
