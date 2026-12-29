"""The « Play » tab: the instrument of the Instruments tab, under a MIDI keyboard, the mouse or the keys of the computer."""
from __future__ import annotations

import json
import tkinter as tk
from tkinter import filedialog, ttk

from ..audition import note_name, note_number
from ..live.midi import Mapping
from ..live.server import RATES, SIZES, Remote
from ..plugin.container import FOLDER, SUFFIX
from ..presets.fields import PresetError
from ..progress import Step
from .theme import ACCENT, BACK, DARK, EDGE, TEXT
from .widgets import Flow, Scrolled, Tip

POLL = 50                # ms
BLACK = (1, 3, 6, 8, 10)
# Semitones above the C of the octave chosen. The same keys on QWERTY and AZERTY keyboards: no letter has two places.
KEYS = {"a": 0, "q": 0, "w": 1, "z": 1, "s": 2, "e": 3, "d": 4, "f": 5, "t": 6, "g": 7, "y": 8, "h": 9, "u": 10, "j": 11, "k": 12,
        "o": 13, "l": 14, "p": 15, "semicolon": 16, "m": 16}
SWITCHED = ("sustain", "sostenuto", "soft")          # pedals: on or off
START = {"dynamics": 0.6, "vibrato rate": 0.5, "bow place": 0.5}
HELP = {
    "dynamics": "Bow force and speed together. Until it moves, the level follows the velocity; then the velocity only sets the attack.",
    "vibrato": "Depth. Half way is the usual vibrato of a bowed instrument. On an open string of a bowed instrument, the finger vibrates on the string beside it.",
    "vibrato rate": "Half way: the usual rate of the instrument.",
    "bow place": "Left: near the bridge. Half way: the usual place. Right: over the fingerboard.",
    "sustain": "Piano: the dampers rise. Other instruments: notes last after their key is released.",
    "volume": "Of the output. It changes nothing in the instrument.",
    "room": "Reflections and reverberation of a small room, added to the sound at one metre.",
    "tone": "Tone knob of the electric instrument.",
}


class Keyboard(tk.Canvas):
    """Piano keys. The lower the click, the louder the note."""

    def __init__(self, master, theme, pressed, released):
        super().__init__(master, background=DARK, highlightthickness=0, height=theme.px(96), width=theme.px(300))
        self.theme, self.pressed, self.released = theme, pressed, released
        self.low, self.high, self.first, self.last, self.switches = 48, 84, 48, 84, {}
        self.down, self.mouse, self.items = set(), None, {}
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._press)
        self.bind("<ButtonRelease-1>", lambda e: self._leave())

    def show(self, lowest, highest, switches):
        """Range of the instrument, and {note: articulation}."""
        self.first, self.last, self.switches = lowest, highest, dict(switches)
        low, high = min([lowest, *switches]), max([highest, *switches])
        self.low, self.high = low - (low % 12 in BLACK), high + (high % 12 in BLACK)
        self.draw()

    def _colour(self, note):
        if note in self.down:
            return ACCENT
        if note in self.switches:
            return "#7f9c7a"
        if not self.first <= note <= self.last:
            return EDGE
        return DARK if note % 12 in BLACK else TEXT

    def draw(self):
        self.delete("all")
        width, height = max(self.winfo_width(), 50), max(self.winfo_height(), 30)
        white = [n for n in range(self.low, self.high + 1) if n % 12 not in BLACK]
        each, self.items = width / max(1, len(white)), {}
        for k, note in enumerate(white):
            self.items[note] = self.create_rectangle(k * each, 0, (k + 1) * each, height, fill=self._colour(note), outline=BACK)
            if note % 12 == 0 and each > self.theme.px(6):
                self.create_text(k * each + 2, height - 2, anchor="sw", text=f"C{note // 12 - 1}", fill=BACK, font=self.theme.fonts["small"])
        for k, note in enumerate(white[:-1]):
            if note + 1 not in white:
                x = (k + 1) * each
                self.items[note + 1] = self.create_rectangle(x - 0.3 * each, 0, x + 0.3 * each, 0.62 * height, fill=self._colour(note + 1),
                                                             outline=BACK)

    def light(self, note, on):
        (self.down.add if on else self.down.discard)(note)
        if note in self.items:
            self.itemconfigure(self.items[note], fill=self._colour(note))

    def note_at(self, x, y):
        """(note, velocity) under a point, or None."""
        found = [n for n, item in self.items.items() if self._inside(self.coords(item), x, y)]
        if not found:
            return None
        note = max(found, key=lambda n: n % 12 in BLACK)
        depth = 0.62 if note % 12 in BLACK else 1.0
        return note, int(min(120, max(20, 20 + 100 * y / (depth * max(1, self.winfo_height())))))

    @staticmethod
    def _inside(box, x, y):
        return box[0] <= x < box[2] and box[1] <= y < box[3]

    def _press(self, event):
        found = self.note_at(event.x, event.y)
        note = found[0] if found else None
        if note != self.mouse:
            before, self.mouse = self.mouse, note
            if found:                        # first the new note, then the end of the other: a slur
                self.pressed(*found)
            if before is not None:
                self.released(before)

    def _leave(self):
        if self.mouse is not None:
            note, self.mouse = self.mouse, None
            self.released(note)


class PlayTab(ttk.Frame):
    def __init__(self, master, app, remote=None):
        super().__init__(master)
        self.app, self.theme, self.remote = app, app.theme, remote or Remote()
        saved = app.preferences.get("live")
        saved = saved if isinstance(saved, dict) else {}
        self.saved = {k: saved.get(k) for k in ("device", "rate", "block", "input", "volume", "room")}
        self.mapping = Mapping.from_dict(saved.get("mapping"))
        self.loaded, self.wanted, self.kit, self.table = None, None, None, None      # text of the preset that plays; answers of the server
        self.asked, self.timer, self.quiet, self.octave = False, None, False, 4
        self.exporting = False
        self.typed, self.releasing = {}, {}          # keys of the computer: note; key: timer
        self.rows, self.faults = {}, 0
        self._build()

    # --- widgets
    def _combo(self, frame, label, values, width, command, tip=""):
        box = ttk.Frame(frame)
        ttk.Label(box, text=label).pack(side="left", padx=self.theme.px(4))
        combo = ttk.Combobox(box, values=values, state="readonly", width=width, font=self.theme.fonts["text"])
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>", lambda e: (combo.selection_clear(), command()))
        combo.bind("<MouseWheel>", lambda e: "break")
        if tip:
            Tip(box, tip, self.theme)
        return combo

    def _build(self):
        px = self.theme.px
        first = Flow(self, self.theme)
        first.pack(fill="x", padx=px(6), pady=(px(6), px(2)))
        self.instrument = self._combo(first, "Instrument", [], 30, self._chosen, "The one of the Instruments tab, with its changes.")
        self.start = ttk.Button(first, text="▶ Start", style="Accent.TButton", command=self.toggle)
        Tip(self.start, "Prepare the instrument, then play it live. The first time takes up to a minute or two; the result is kept.", self.theme)
        self.panic = ttk.Button(first, text="All notes off", command=self.silence)
        Tip(self.panic, "Escape", self.theme)
        self.input = self._combo(first, "MIDI input", ["None"], 24, self._input)
        self.channel = self._combo(first, "Channel", ["All", *map(str, range(1, 17))], 4, self._mapping)
        self.wheel = self._combo(first, "Pitch bend", ["0", "1", "2"], 3, self._mapping, "Semitones at the end of the wheel.")
        self.export = ttk.Button(first, text="Export to plug-in…", command=self.export_file)
        Tip(self.export, "One file for the VibeStrings plug-in, with everything already computed. An instrument that is not ready yet is prepared "
            "first, for up to a minute or two.", self.theme)
        first.ready()
        second = Flow(self, self.theme)
        second.pack(fill="x", padx=px(6), pady=px(2))
        self.device = self._combo(second, "Output", ["Default"], 34, self._audio,
                                  "On Windows, WASAPI devices answer fastest, above all \"exclusive\", which silences the other programs.")
        self.rate = self._combo(second, "Rate (Hz)", list(map(str, RATES)), 7, self._audio)
        self.block = self._combo(second, "Buffer", list(map(str, SIZES)), 5, self._audio,
                                 "Samples computed at once. Smaller: less delay, but more risk of clicks.")
        self.again = ttk.Button(second, text="Look again", command=self._devices)
        Tip(self.again, "Find the devices plugged in since. Stop playing first to find new audio outputs.", self.theme)
        second.ready()
        self.rate.set(str(self.saved["rate"] if self.saved["rate"] in RATES else 48000))
        self.block.set(str(self.saved["block"] if self.saved["block"] in SIZES else 256))
        self.channel.current(self.mapping.channel)
        self.wheel.set(f"{self.mapping.bend:g}")
        self.input.set("None")
        self.device.set("Default")
        self.meter = ttk.Label(self, style="Status.TLabel", anchor="w", text="Not playing")
        self.meter.pack(side="bottom", fill="x", padx=px(6), pady=(0, px(2)))
        Tip(self.meter, "Delay from a key to the sound: the buffer, the output as its driver announces it, and the change of rate. It leaves out "
            "the keyboard and its cable.\nLoad: time of computation over time of sound. Dropouts: blocks that came too late for the device.", self.theme)
        self.keys = Keyboard(self, self.theme, self.press, self.release)
        self.keys.pack(side="bottom", fill="x", padx=px(6), pady=px(4))
        self.hint = ttk.Label(self, style="DimBack.TLabel", anchor="w")
        self.hint.pack(side="bottom", fill="x", padx=px(6))
        self._hint()
        self.area = Scrolled(self, self.theme, "Panel.TFrame")
        self.area.pack(fill="both", expand=True, padx=px(6), pady=px(4))
        self.area.inside.columnconfigure(0, weight=1)
        self.area.inside.columnconfigure(1, weight=1)
        self._controls()
        for event, command in (("<KeyPress>", self._key_down), ("<KeyRelease>", self._key_up)):
            self.app.root.bind(event, command, add="+")
        self.app.root.bind("<FocusOut>", lambda e: e.widget is self.app.root and self._all_up(), add="+")
        self.bind("<Button-1>", lambda e: self.focus_set())

    def _hint(self):
        self.hint.configure(text=f"Computer keys: A to L play from C{self.octave} (W E T Y U: sharps), Page Up and Page Down change the octave.")

    def _controls(self):
        """Sliders on the left, articulations on the right, made again for each instrument."""
        inside, px = self.area.inside, self.theme.px
        for child in inside.winfo_children():
            child.destroy()
        self.rows = {}
        left, right = ttk.Frame(inside, style="Panel.TFrame"), ttk.Frame(inside, style="Panel.TFrame")
        left.grid(row=0, column=0, sticky="new", padx=px(8), pady=px(4))
        right.grid(row=0, column=1, sticky="new", padx=px(8), pady=px(4))
        left.columnconfigure(1, weight=1)
        ttk.Label(left, text="Controls", style="Title.TLabel", background=self.theme.style.lookup("Panel.TFrame", "background")).grid(
            row=0, column=0, sticky="w")
        ttk.Label(left, text="Controller", style="Dim.TLabel").grid(row=0, column=2, columnspan=2, sticky="w")
        names = [*(self.kit["controls"] if self.kit else ()), "volume", "room"]
        if self.kit and self.kit["electric"]:
            names.append("tone")
        start = {**START, "vibrato": 0.5 if self.kit and self.kit["kind"] == "bowed" else 0.0,
                 "volume": self._number("volume", 0.7), "room": self._number("room", 0.25), "tone": (self.kit or {}).get("tone", 1.0)}
        for line, name in enumerate(names, 1):
            label = ttk.Label(left, text=name[0].upper() + name[1:], style="Panel.TLabel")
            label.grid(row=line, column=0, sticky="w", pady=1)
            if name in HELP:
                Tip(label, HELP[name], self.theme)
            if name in SWITCHED:
                var = tk.StringVar(self, "no")
                slider = ttk.Checkbutton(left, variable=var, onvalue="yes", offvalue="no", style="Panel.TCheckbutton",
                                         command=lambda n=name, v=var: self._moved(n, float(v.get() == "yes")))
                slider.set = lambda x, v=var: v.set("yes" if float(x) >= 0.5 else "no")
                slider.grid(row=line, column=1, sticky="w")
            else:
                slider = ttk.Scale(left, from_=0, to=1, length=px(110), command=lambda x, n=name: self._moved(n, float(x)))
                slider.grid(row=line, column=1, sticky="ew", padx=px(6))
                self.quiet = True
                slider.set(start.get(name, 0.0))
                self.quiet = False
            entry = learn = None
            if self.kit and name not in ("room", "tone"):
                entry, learn = self._learner(left, line, 2, "control", name)
            self.rows["control", name] = slider, entry, learn
        if self.kit and self.kit["articulations"]:
            ttk.Label(right, text="Articulations", style="Title.TLabel", background=self.theme.style.lookup("Panel.TFrame", "background")).grid(
                row=0, column=0, sticky="w")
            ttk.Label(right, text="Silent key", style="Dim.TLabel").grid(row=0, column=1, columnspan=2, sticky="w")
            self.articulation = tk.StringVar(self, self.kit["articulations"][0])
            for line, name in enumerate(self.kit["articulations"], 1):
                button = ttk.Radiobutton(right, text=name[0].upper() + name[1:], value=name, variable=self.articulation,
                                         command=lambda n=name: self.send("articulation", n))
                button.grid(row=line, column=0, sticky="w", padx=(0, px(10)), pady=1)
                button.configure(style="Panel.TRadiobutton")
                self.rows["switch", name] = (button, *self._learner(right, line, 1, "switch", name))
        self._show_table()

    def _learner(self, frame, line, column, kind, name):
        entry = ttk.Entry(frame, width=5, font=self.theme.fonts["text"])
        entry.grid(row=line, column=column, padx=self.theme.px(3), pady=1)
        for key in ("<Return>", "<KP_Enter>", "<FocusOut>"):
            entry.bind(key, lambda e: self._typed(kind, name))
        button = ttk.Button(frame, text="Learn", takefocus=False, command=lambda: self._learn(kind, name))
        button.grid(row=line, column=column + 1, pady=1)
        Tip(button, "Then move the wheel, slider or pedal to use." if kind == "control" else "Then press the key to use. It will make no sound.",
            self.theme)
        return entry, button

    def _number(self, name, usual):
        x = self.saved[name]
        return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= 1 else usual

    # --- the app
    def opened(self):
        """The tab is shown."""
        self.refresh()
        if not self.asked:
            self.asked = True
            self._devices()
        self._poll()

    def refresh(self):
        """The list of instruments, or the one chosen, has changed."""
        editor = self.app.editors[2]
        self.entries = self.app.library.list("instrument")
        self.instrument.configure(values=[e.name if e.factory else f"★ {e.name}" for e in self.entries])
        self.instrument.set(editor.doc["name"])
        self._buttons()

    def _text(self):
        """The instrument and its parts, to know whether what plays is what is shown."""
        doc = self.app.editors[2].doc
        return json.dumps([doc, *self.app.library.parts(doc)], sort_keys=True)

    def _buttons(self):
        busy = self.wanted is not None or self.exporting
        self.export.configure(text="Exporting…" if self.exporting else "Export to plug-in…")
        self.export.state(["disabled" if busy else "!disabled"])
        if self.wanted is not None:
            self.start.configure(text="Preparing…")
            self.start.state(["disabled"])
            return
        self.start.state(["disabled" if busy else "!disabled"])
        try:
            same = self.loaded is not None and self.loaded == self._text()
        except PresetError:
            same = False
        self.start.configure(text="▶ Start" if self.loaded is None else "■ Stop" if same else "▶ Play the changes")

    def zoomed(self):
        self.keys.configure(height=self.theme.px(96))
        self.keys.draw()

    def _chosen(self):
        editor, entry = self.app.editors[2], self.entries[self.instrument.current()]
        if editor.may_leave():
            editor.open(self.app.library.load("instrument", entry.id))
            if self.loaded is not None:
                self.toggle()
        self.refresh()

    def preferences(self):
        slider = lambda name: round(float(self.rows["control", name][0].get()), 3)
        return dict(device=self._device(), rate=int(self.rate.get()), block=int(self.block.get()), input=self._input_name(),
                    volume=slider("volume"), room=slider("room"), mapping=self.mapping.as_dict())

    def close(self):
        if self.timer:
            self.after_cancel(self.timer)
            self.timer = None
        self.remote.close()

    # --- requests
    def ask(self, *request):
        if not self.remote.ask(*request):
            self._gone()
        elif self.timer is None:
            self._poll()

    def send(self, *message):
        """A message for the instrument that plays."""
        if self.loaded is not None:
            self.ask("play", *message)

    def _devices(self):
        self.ask("devices")

    def _device(self):
        return None if self.device.current() == 0 or self.device.get() == "Default" else self.device.get()

    def _input_name(self):
        return None if self.input.get() == "None" else self.input.get()

    def _audio(self):
        self.ask("audio", self._device(), int(self.rate.get()), int(self.block.get()))

    def _input(self):
        self.ask("midi", self._input_name())

    def _mapping(self):
        self.mapping.channel, self.mapping.bend = self.channel.current(), float(self.wheel.get())
        self.ask("mapping", self.mapping.as_dict())

    def toggle(self):
        """Start, stop, or start again with the changes."""
        editor = self.app.editors[2]
        if not editor.flush():
            return
        try:
            text = self._text()
            if self.loaded == text:
                self.stop()
                return
            parts = self.app.library.parts(editor.doc)
        except PresetError as error:
            self.app.error(str(error))
            return
        self._all_up()
        self.loaded, self.wanted, self.faults = None, text, 0
        self._buttons()
        self.app.working("Preparing the instrument. The first time, this can take a minute or two…")
        self.ask("mapping", self.mapping.as_dict())
        self.ask("audio", self._device(), int(self.rate.get()), int(self.block.get()))
        self.ask("play", "volume", self._gain("volume"))
        self.ask("play", "room", self._gain("room"))
        self.ask("load", editor.doc, *parts)
        self.ask("midi", self._input_name())

    def stop(self):
        self._all_up()
        self.loaded = self.wanted = None
        self.ask("unload")
        self.meter.configure(text="Not playing")
        self._buttons()
        self.app.say("")

    def export_file(self):
        """The instrument as it is shown, saved or not, in a file for the plug-in."""
        editor = self.app.editors[2]
        if self.exporting or self.wanted is not None or not editor.flush():
            return
        try:
            self.app.library.build(editor.doc)
            text, parts = self._text(), self.app.library.parts(editor.doc)
        except PresetError as error:
            self.app.error(f"Not exported: {error}")
            return
        try:
            FOLDER.mkdir(exist_ok=True)
        except OSError:
            pass                             # the window then opens where the system wants
        path = filedialog.asksaveasfilename(parent=self, title="Export to plug-in", initialdir=FOLDER, initialfile=editor.doc["id"] + SUFFIX,
                                            defaultextension=SUFFIX, filetypes=[("VibeStrings instrument", "*" + SUFFIX)])
        if not path:
            return
        if self.loaded is not None and self.loaded != text:      # preparing another one would make the sound stutter
            self.stop()
        self.exporting = True
        self._buttons()
        self.app.working("Preparing the instrument for the plug-in…")
        self.ask("export", path, editor.doc, *parts)

    def silence(self):
        self._all_up()
        self.send("panic")
        for note in list(self.keys.down):
            self.keys.light(note, False)

    # --- controls
    def _gain(self, name):
        x = float(self.rows["control", name][0].get())
        return (x / 0.7) ** 2 if name == "volume" else 2.0 * x

    def _moved(self, name, value):
        if self.quiet:
            return
        if name in ("volume", "room"):
            self.send(name, self._gain(name))
        elif name == "tone":
            self.send("circuit", {"tone": value})
        else:
            self.send("control", name, value)

    def _show_table(self):
        """Controllers and silent keys, as the server knows them."""
        if not self.table or not self.kit:
            return
        for (kind, name), (_, entry, learn) in self.rows.items():
            if entry is None:
                continue
            number = self.table["controls" if kind == "control" else "switches"].get(name)
            entry.delete(0, "end")
            entry.insert(0, "" if number is None else str(number) if kind == "control" else note_name(number))
            entry.configure(style="TEntry")
            learn.configure(text="Learn")
        used = {n: name for name, n in self.table["switches"].items() if n is not None and name in self.kit["articulations"]}
        self.keys.show(self.kit["lowest"], self.kit["highest"], used)

    def _typed(self, kind, name):
        """A controller number or a note was typed; nothing removes it."""
        entry, text = self.rows[kind, name][1], self.rows[kind, name][1].get().strip()
        try:
            number = None if not text else int(text) if kind == "control" else note_number(text)
            if number is not None and not 0 <= number <= (119 if kind == "control" else 127):
                raise ValueError
        except (ValueError, PresetError):
            entry.configure(style="Bad.TEntry")
            self.app.error("A controller is a number from 0 to 119" if kind == "control" else "Write a note, such as C1, or a number from 0 to 127")
            return
        if self.table and number != self.table["controls" if kind == "control" else "switches"].get(name):
            self.ask("assign", kind, name, number)

    def _learn(self, kind, name):
        button = self.rows[kind, name][2]
        waiting = button.cget("text") == "Learn"
        for _, _, other in self.rows.values():
            if other is not None:
                other.configure(text="Learn")
        if waiting:
            button.configure(text="Waiting…")
            self.app.say("Move the controller to use" if kind == "control" else "Press the key to use")
        self.ask("learn", kind if waiting else None, name)

    # --- notes
    def press(self, note, velocity):
        name = self.keys.switches.get(note)
        if name:
            self._articulate(name)
            self.send("articulation", name)
        elif self.loaded is not None:
            self.keys.light(note, True)
            self.send("on", note, velocity)

    def release(self, note):
        if note not in self.keys.switches:
            self.keys.light(note, False)
            self.send("off", note)

    def _articulate(self, name):
        if self.kit and self.kit["articulations"]:
            self.articulation.set(name)

    def _listening(self, event):
        """The key is for the instrument: this tab is shown and nobody is typing."""
        if self.app.current is not self or not isinstance(event.widget, tk.Misc) or isinstance(event.widget, (ttk.Entry, ttk.Combobox)):
            return False
        return event.widget.winfo_toplevel() is self.app.root and not event.state & 0x4        # Control

    def _key_down(self, event):
        if not self._listening(event):
            return
        key = event.keysym.lower()
        if key in ("prior", "next"):
            self._all_up()
            self.octave = min(7, max(0, self.octave + (1 if key == "prior" else -1)))
            self._hint()
        elif key in KEYS:
            timer = self.releasing.pop(key, None)
            if timer:                        # X11 repeats a held key as releases and presses
                self.after_cancel(timer)
            elif key not in self.typed:
                self.typed[key] = note = 12 * (self.octave + 1) + KEYS[key]
                self.press(note, 90)

    def _key_up(self, event):
        key = event.keysym.lower()
        if key in self.typed and key not in self.releasing:
            self.releasing[key] = self.after(12, lambda: self._up(key))

    def _up(self, key):
        self.releasing.pop(key, None)
        note = self.typed.pop(key, None)
        if note is not None:
            self.release(note)

    def _all_up(self):
        for key in list(self.typed):
            timer = self.releasing.get(key)
            if timer:
                self.after_cancel(timer)
            self._up(key)
        self.keys._leave()

    # --- answers
    def _poll(self):
        self.timer = None
        for answer in self.remote.answers():
            getattr(self, f"_on_{answer['what']}")(answer)
        if self.loaded is not None or self.wanted is not None or self.exporting or self.app.current is self:
            if self.timer:
                self.after_cancel(self.timer)
            self.timer = self.after(POLL, self._poll)

    def _on_devices(self, a):
        device, wanted = self._device() or self.saved["device"], self._input_name() or self.saved["input"]
        self.device.configure(values=["Default", *a["outputs"]])
        self.device.set(device if device in a["outputs"] else "Default")
        self.input.configure(values=["None", *a["inputs"]])
        self.input.set(wanted if wanted in a["inputs"] else a["inputs"][0] if a["inputs"] and self.saved["input"] is None else "None")
        if a["problem"]:
            self.app.error(a["problem"])
        elif not a["inputs"]:
            self.app.say(a["midi_problem"] or "No MIDI input found: the keys below and those of the computer play too")

    def _on_midi(self, a):
        if a["error"]:
            self.input.set("None")
            self.app.error(a["error"])

    def _on_table(self, a):
        self.table = a
        self.mapping = Mapping.from_dict(a["mapping"])
        self._show_table()
        if a.get("learned"):
            kind, name, number = a["learned"]
            self.app.say(f"{name}: {'controller ' + str(number) if kind == 'control' else 'key ' + note_name(number)}")

    def _on_progress(self, a):
        if self.wanted is not None or self.exporting:        # not stopped meanwhile
            self.app.working(Step(f"Preparing the instrument: {a['text']}", a.get("share")))

    def _on_loaded(self, a):
        text, self.wanted = self.wanted, None
        if a["error"]:
            self.loaded = None
            self.app.error(a["error"])
        elif text is not None:               # not stopped meanwhile
            self.loaded, self.kit = text, a
            self._controls()
            self.app.say("Ready: play")
            self.octave = min(7, max(0, (a["lowest"] + 11) // 12 - 1 + (a["highest"] - a["lowest"] > 40)))
            self._hint()
            self.focus_set()
        self._buttons()

    def _on_exported(self, a):
        self.exporting = False
        self._buttons()
        if a["error"]:
            self.app.error(f"Not exported: {a['error']}")
        else:
            self.app.say(f"Exported to {a['path']} ({a['size'] / 1e6:.1f} MB)")

    def _on_audio(self, a):
        if a["error"]:
            self.app.error(a["error"])
            self.meter.configure(text="No sound")
        self.audio = a

    def _on_status(self, a):
        for message in a["notes"]:
            kind, *rest = message
            if kind in ("on", "off"):
                self.keys.light(rest[0], kind == "on")
            elif kind == "articulation":
                self._articulate(rest[0])
            elif kind == "panic":
                for note in list(self.keys.down):
                    self.keys.light(note, False)
            elif (kind, rest[0]) in self.rows or kind == "volume":
                self.quiet = True
                self.rows["control", "volume" if kind == "volume" else rest[0]][0].set(
                    min(1.0, 0.7 * rest[0] ** 0.5) if kind == "volume" else rest[1])
                self.quiet = False
        for kind, value in a.get("recent", ()):
            if kind == "refused":
                self.app.say(f"{note_name(value)} was not played: no string is free for it, or it is out of the range")
        if self.loaded is None or "strings" not in a:
            return
        if a["faults"] > self.faults:
            self.faults = a["faults"]
            self.app.error(f"The instrument was started again after a fault ({a['failure']})")
        audio = getattr(self, "audio", {})
        if audio.get("error"):
            return
        delay = f"Delay {1000 * audio['latency']:.0f} ms" if audio.get("latency") else ""
        parts = [delay, f"Load {100 * a['load']:.0f} % (highest {100 * a['top']:.0f} %)", f"Strings {a['strings']}",
                 f"Dropouts {a['xruns']}", f"Refused {a['refused']}"]
        if a["dropped"]:
            parts.append(f"Notes cut to keep up {a['dropped']}")
        self.meter.configure(text="    ".join(p for p in parts if p))

    def _on_error(self, a):
        self.app.error(a["error"])

    def _on_gone(self, _):
        self._gone()

    def _gone(self):
        self.loaded = self.wanted = None
        self.asked = self.exporting = False
        self.meter.configure(text="Not playing")
        self._buttons()
        self.app.error("The live instrument stopped unexpectedly: start it again")


__all__ = ["Keyboard", "PlayTab"]
