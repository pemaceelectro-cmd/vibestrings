"""What the editors share: the preset being edited, its history, its files."""
from __future__ import annotations

import copy
from tkinter import filedialog, messagebox, simpledialog, ttk

from ..presets.fields import Field, PresetError, put
from ..presets.library import text_of, write
from .history import History
from .widgets import Form, Scrolled

ABOUT = (Field(("name",), "Name", kind="text"), Field(("description",), "Notes", kind="text", optional=True),
         Field(("provenance",), "Sources", kind="text", optional=True))
DELAY = 60                   # ms, drawings wait for the end of a quick series of changes


class Editor(ttk.Frame):
    type = ""                # of preset
    closed = ()              # groups folded at first

    def __init__(self, master, app, first):
        super().__init__(master)
        self.app, self.theme, self.library, self.timer = app, app.theme, app.library, None
        self.history = History(self.library.load(self.type, first))
        px = self.theme.px
        top = ttk.Frame(self)
        top.pack(fill="x", padx=px(6), pady=px(5))
        ttk.Label(top, text="Preset").pack(side="left")
        self.menu = ttk.Combobox(top, state="readonly", width=34, font=self.theme.fonts["text"])
        self.menu.pack(side="left", padx=px(6))
        self.menu.bind("<<ComboboxSelected>>", self._chosen)
        self.menu.bind("<MouseWheel>", lambda e: "break")
        self.mark = ttk.Label(top, style="DimBack.TLabel")
        self.mark.pack(side="left")
        self.panes = ttk.PanedWindow(self, orient="horizontal")
        self.panes.pack(fill="both", expand=True, padx=px(6), pady=(0, px(4)))
        left = Scrolled(self.panes, self.theme, "Panel.TFrame")
        self.form = Form(left.inside, self.theme, self.set_field, self.app.error, self.closed)
        self.form.pack(fill="both", expand=True)
        self.about = Form(left.inside, self.theme, self.set_about, self.app.error, ("About this preset",))
        self.about.pack(fill="x", side="bottom")
        right = Scrolled(self.panes, self.theme)
        self.right = right.inside
        self.panes.add(left, weight=1)
        self.panes.add(right, weight=1)
        self.make(self.right)
        self.refresh_list()

    # To be written by each editor
    def make(self, frame):
        """Widgets of the right side."""

    def groups(self):
        """[(title, fields)] of the form."""

    def draw(self):
        """Slow part of the display, called a little after the last change."""

    def display(self):
        """Quick part of the display."""

    def zoomed(self):
        """Sizes in pixels follow the zoom."""

    def check(self, doc):
        """Raise PresetError if this state must be refused."""

    def forms(self):
        return [self.form, self.about]

    # State
    @property
    def doc(self):
        return self.history.doc

    def set_field(self, field, value, merge=None):
        def apply(doc):
            tree = doc["parameters"]
            if value is None:
                for key in field.path[:-1]:
                    tree = tree[key]
                tree.pop(field.path[-1], None)
            else:
                put(tree, field.path, value)
        return self.edit(field.label, apply, merge)

    def set_about(self, field, value, merge=None):
        return self.edit(field.label, lambda doc: doc.update({field.path[0]: value or ""}), merge)

    def edit(self, label, apply, merge=None):
        """Change a copy, check it, and make it the current state. Returns whether it was accepted."""
        doc = copy.deepcopy(self.doc)
        try:
            apply(doc)
            self.check(doc)
        except PresetError as error:
            self.app.error(str(error))
            self.refresh(slow=False)
            return False
        if self.history.change(label, doc, merge):
            self.app.say("")
            self.refresh()
        return True

    def undo(self):
        self._moved(self.history.undo(), "Undone")

    def redo(self):
        self._moved(self.history.redo(), "Redone")

    def _moved(self, label, word):
        self.app.say(f"{word}: {label}" if label else f"Nothing to {'undo' if word == 'Undone' else 'redo'}")
        self.refresh()

    def flush(self):
        return all([form.flush() for form in self.forms()])

    def refresh(self, slow=True):
        try:
            self.form.show(self.groups(), self.doc["parameters"])
            self.about.show([("About this preset", ABOUT)], self.doc)
            self.display()
        except PresetError as error:
            self.app.error(str(error))
        factory = self.library.is_factory(self.type, self.doc["id"])
        words = ["VibeStrings preset" if factory else "your preset"] + ["not saved"] * self.history.dirty
        self.mark.configure(text=", ".join(words))
        self.app.show_history()
        if slow:
            if self.timer:
                self.after_cancel(self.timer)
            self.timer = self.after(DELAY, self._draw)

    def _draw(self):
        self.timer = None
        self.draw()

    # Files
    def refresh_list(self):
        self.entries = self.library.list(self.type)
        self.menu.configure(values=[e.name if e.factory else f"★ {e.name}" for e in self.entries])
        at = next((i for i, e in enumerate(self.entries) if e.id == self.doc["id"]), None)
        if at is None:
            self.menu.set(self.doc["name"])
        else:
            self.menu.current(at)

    def _chosen(self, _):
        self.menu.selection_clear()
        entry = self.entries[self.menu.current()]
        if self.may_leave():
            self.open(self.library.load(self.type, entry.id))
        else:
            self.refresh_list()

    def may_leave(self):
        """Offer to save the changes. False to stay."""
        self.flush()
        if not self.history.dirty:
            return True
        answer = messagebox.askyesnocancel("VibeStrings", f"Save the changes to {self.doc['name']}?", parent=self)
        return False if answer is None else self.save() if answer else True

    def open(self, doc, saved=True):
        self.history = History(doc)
        if not saved:
            self.history.saved = None
        self.refresh_list()
        self.refresh()
        self.app.preset_opened(self)

    def save(self):
        """Save under the same name, or ask for one when the preset belongs to VibeStrings."""
        if not self.flush():
            return False
        if self.library.is_factory(self.type, self.doc["id"]):
            return self.save_as()
        return self._write(self.doc)

    def save_as(self):
        if not self.flush():
            return False
        name = simpledialog.askstring("Save as", "Name of your preset:", initialvalue=self._free_name(), parent=self)
        if not name or not name.strip():
            return False
        return self._write({**copy.deepcopy(self.doc), "name": name.strip(), "id": self.library.free_id(self.type, name)})

    def _free_name(self):
        taken = {e.name for e in self.library.list(self.type)}
        base = self.doc["name"]
        return next(n for n in (f"{base} ({k})" for k in ("mine", *range(2, 10**6))) if n not in taken)

    def _write(self, doc):
        try:
            path = self.library.save(doc)
        except (PresetError, OSError) as error:
            self.app.error(f"Not saved: {error}")
            return False
        self.history.mark_saved(doc)
        self.refresh_list()
        self.refresh()
        self.app.preset_saved(self)
        self.app.say(f"Saved in {path}")
        return True

    def import_file(self):
        if not self.may_leave():
            return
        path = filedialog.askopenfilename(parent=self, title="Open a preset", filetypes=[(f"{self.type.capitalize()} preset", f"*.{self.type}.json")])
        if path:
            self.load_file(path)

    def load_file(self, path):
        try:
            doc = self.library.read(path, self.type)
            doc = self.library.unpack(doc)
            self.library.build(doc)
        except (PresetError, OSError, UnicodeDecodeError) as error:
            self.app.error(f"Cannot open this file: {error}")
            return False
        known = doc["id"] in self.library.entries[self.type]
        if known and self.library.load(self.type, doc["id"]) != doc:
            doc["id"] = self.library.free_id(self.type, doc["id"])
            known = False
        self.app.library_changed()
        self.open(doc, saved=known)
        self.app.say(f"Opened {path}" + ("" if known else ": save it to keep it in your library"))
        return True

    def export_file(self):
        if not self.flush():
            return
        path = filedialog.asksaveasfilename(parent=self, title="Export", initialfile=f"{self.doc['id']}.{self.type}.json",
                                            defaultextension=".json", filetypes=[("Preset", f"*.{self.type}.json")])
        if path:
            self.write_file(path)

    def write_file(self, path):
        """The preset in one file, with those that it needs."""
        try:
            self.library.build(self.doc)
            write(path, text_of(self.library.bundle(self.doc)))
        except (PresetError, OSError) as error:
            self.app.error(f"Not exported: {error}")
            return False
        self.app.say(f"Exported to {path}")
        return True

    # Listening
    def hosts(self):
        """Instruments on which this preset can be heard: [(id, name)], the best first."""
        return []

    def gestures(self, host):
        """Ways to play on this host: "bow", "pluck". None where there is no choice."""
        doc = self.library.load("instrument", host) if host else self.doc
        return tuple(g for g, block in (("bow", "bow"), ("pluck", "strings")) if block in doc["parameters"])

    def shown(self):
        """Its tab comes to the front."""

    def host_changed(self):
        """Another host was chosen."""

    def request(self, host, **kw):
        """`audition.Request` for this preset."""
        raise NotImplementedError
