"""The « Score » tab: a staff of a MusicXML file, an instrument, and a WAV file."""
from __future__ import annotations

from pathlib import Path
from tkinter import filedialog, ttk

from ..audition import note_name
from ..notation import musicxml, render
from ..notation.interpret import Reading, tempo_of
from ..presets.fields import PresetError
from ..presets.library import slug
from .widgets import Flow, Tip

FILES = [("MusicXML scores", "*.musicxml *.mxl *.xml"), ("All files", "*.*")]
ROOMS = {"No room (dry)": render.DRY, "Small room": "small_room", "Chamber hall": "chamber_hall", "Concert hall": "concert_hall", "Church": "church"}
WAYS = {"Bow": "", "Pizzicato": "pizzicato", "Col legno, struck": "col legno", "Col legno, drawn": "col legno tratto"}
MUTES = {"As in the score": None, "On": True, "Off": False}
POLL = 100                       # ms


class ScoreTab(ttk.Frame):
    def __init__(self, master, app, worker):
        super().__init__(master)
        self.app, self.theme, self.worker = app, app.theme, worker
        self.score, self.path, self.asked, self.done, self.target, self.picked = None, None, None, None, None, False
        self._build()
        self.opened()

    def _build(self):
        px = self.theme.px
        top = Flow(self, self.theme)
        top.pack(fill="x", padx=px(6), pady=(px(6), px(2)))
        self.open_button = ttk.Button(top, text="Open score…", command=self.choose, style="Accent.TButton")
        Tip(self.open_button, "A MusicXML file: .musicxml, .xml or .mxl. MuseScore, Finale, Sibelius and Dorico export it.", self.theme)
        self.title = ttk.Label(top, text="No score yet", style="Title.TLabel")
        top.ready()
        box = ttk.Frame(self)
        box.pack(fill="both", expand=True, padx=px(6), pady=px(3))
        self.tree = ttk.Treeview(box, show="headings", selectmode="extended", columns=("number", "name", "notes", "range"), height=8)
        bar = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._selected())
        self.help = ttk.Label(self, text="Choose a staff. Ctrl+click adds another one on the same instrument, such as the two staves of a piano.", style="DimBack.TLabel")
        self.help.pack(anchor="w", padx=px(8))
        self.options = Flow(self, self.theme)
        self.options.pack(fill="x", padx=px(6), pady=px(4))
        self.instrument = self._combo("Instrument", 30, "Proposed from the name of the staff. Your saved instruments are there too.")
        self.instrument.bind("<<ComboboxSelected>>", lambda e: (self.instrument.selection_clear(), setattr(self, "picked", True), self._buttons()))
        self.room = self._combo("Room", 16, "Dry, the sound can be mixed elsewhere. In a room, the file is stereo.", list(ROOMS))
        self.room.current(0)
        self.first = self._entry("Bars", 5, "", "Numbers printed in the score. Empty: the whole piece.")
        self.last = self._entry("to", 5, "", "Numbers printed in the score. Empty: the whole piece.")
        self.speed = self._entry("Speed, %", 5, "100", "100 % is the tempo of the score, or 100 quarter notes a minute if it has none. 10 to 1000.")
        self.expression = self._entry("Expression, %", 5, "100", "Accents of the bar, shape of the slurs, last bar that slows down. 0: only what is written. Up to 200.")
        self.human = self._entry("Humanize, %", 5, "50", "Small deviations of time, strength, pitch and vibrato, as a player makes. 0: none. 50: light. Up to 200. Each staff has its own.")
        self.seed = self._entry("Player", 5, "1", "Who plays: another number is another person, with other habits. Two parts on the same staff need two numbers. 0 to 9999.")
        self.transpose = self._entry("Transpose, semitones", 5, "", "Empty: by octaves, only if the staff is out of the range of the instrument.")
        self.way = self._combo("Play with", 17, "How a bowed instrument starts, until the staff says something else, such as « arco » or « pizz. ». Col legno: with the wood of the bow.", list(WAYS))
        self.way.current(0)
        self.mute = self._combo("Mute", 14, "On the bridge of a bowed instrument. As in the score: where « con sord. » and « senza sord. » are written.", list(MUTES))
        self.mute.current(0)
        self.options.ready()
        actions = Flow(self, self.theme)
        actions.pack(fill="x", padx=px(6), pady=(px(2), px(6)))
        self.wav = ttk.Button(actions, text="Create WAV…", command=self.create, style="Accent.TButton")
        Tip(self.wav, "48 kHz, 24 bits. The files of the staves of a score start together: put them side by side in a sequencer.", self.theme)
        self.listen = ttk.Button(actions, text="▶ Listen", command=self.play)
        Tip(self.listen, "Compute the staff, then play it. Choose a few bars first: a whole piece takes a while.", self.theme)
        self.halt = ttk.Button(actions, text="■ Stop", command=self.app.stop)
        Tip(self.halt, "Stop the sound, or the computation. Escape", self.theme)
        actions.ready()

    def _field(self, label, tip):
        box = ttk.Frame(self.options)
        ttk.Label(box, text=label).pack(side="left", padx=self.theme.px(4))
        Tip(box, tip, self.theme)
        return box

    def _combo(self, label, width, tip, values=()):
        combo = ttk.Combobox(self._field(label, tip), values=list(values), state="readonly", width=width, font=self.theme.fonts["text"])
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>", lambda e: combo.selection_clear())
        combo.bind("<MouseWheel>", lambda e: "break")
        return combo

    def _entry(self, label, width, value, tip):
        entry = ttk.Entry(self._field(label, tip), width=width, font=self.theme.fonts["text"])
        entry.insert(0, value)
        entry.pack(side="left")
        return entry

    def zoomed(self):
        for name, text, width in (("number", "Staff", 50), ("name", "Name", 260), ("notes", "Notes", 70), ("range", "Range", 110)):
            self.tree.heading(name, text=text)
            self.tree.column(name, width=self.theme.px(width), minwidth=self.theme.px(40), anchor="e" if name in ("number", "notes") else "w")
        self.options.after_idle(self.options.arrange)

    def opened(self):
        """The tab is shown, or the list of instruments may have changed."""
        chosen = self._instrument()
        self.entries = self.app.library.list("instrument")
        self.instrument.configure(values=[e.name if e.factory else f"★ {e.name}" for e in self.entries])
        self._choose_instrument(chosen or "violin")
        self.zoomed()
        self._buttons()

    # --- choices
    def _instrument(self):
        at = self.instrument.current()
        return self.entries[at].id if at >= 0 else None

    def _choose_instrument(self, id_):
        at = next((k for k, e in enumerate(self.entries) if e.id == id_), 0)
        self.instrument.current(at)

    def choose(self):
        path = filedialog.askopenfilename(parent=self, title="Open a score", filetypes=FILES)
        if path:
            self.load(path)

    def load(self, path):
        try:
            score = musicxml.read(path)
        except musicxml.ScoreError as error:
            self.app.error(f"the score {Path(path).name} was not opened: {error}")
            return
        self.score, self.path, self.picked = score, str(path), False
        self.title.configure(text=" - ".join(x for x in (score.title or Path(path).stem, score.composer) if x))
        self.tree.delete(*self.tree.get_children())
        for s in score.staves:
            self.tree.insert("", "end", iid=str(s.number), values=(s.number, s.name, s.notes, f"{note_name(s.lowest)} to {note_name(s.highest)}"))
        self.tree.selection_set("1")
        self.app.say(f"{len(score.bars)} bars, {len(score.order())} with the repeats; {tempo_of(score)}. Choose a staff.")

    def _selected(self):
        """Another staff: the instrument follows, unless one was chosen by hand."""
        staves = self.chosen()
        if staves and not self.picked:
            self._choose_instrument(render.suggest(self.score.staves[staves[0] - 1]))
        self._buttons()

    def chosen(self):
        return tuple(sorted(map(int, self.tree.selection())))

    def _buttons(self):
        ready = "!disabled" if self.score and self.chosen() and not self.asked else "disabled"
        self.wav.state([ready])
        self.listen.state([ready])

    def _number(self, entry, label, low, high, empty=None):
        text = entry.get().strip().replace(",", ".").replace("−", "-")
        if not text and empty is not None or not text and label.startswith("Transpose"):
            return empty
        try:
            value = float(text)
        except ValueError:
            raise PresetError(f"{label}: {text!r} is not a number") from None
        if not low <= value <= high:
            raise PresetError(f"{label}: from {low} to {high}")
        return value

    def request(self):
        """What to compute. PresetError if a value cannot be taken."""
        move = self._number(self.transpose, "Transpose", -60, 60)
        first, last = self.first.get().strip() or None, self.last.get().strip() or None
        reading = Reading(first, last, None if move is None else round(move), self._number(self.speed, "Speed", 10, 1000, 100.0) / 100,
                          self._number(self.expression, "Expression", 0, 200, 100.0) / 100, WAYS[self.way.get()], mute=MUTES[self.mute.get()],
                          human=self._number(self.human, "Humanize", 0, 200, 0.0) / 100, seed=round(self._number(self.seed, "Player", 0, 9999, 1)))
        doc = self.app.library.load("instrument", self._instrument())
        return render.Request(self.path, self.chosen(), doc, *self.app.library.parts(doc), reading, ROOMS[self.room.get()])

    # --- work
    def create(self):
        name = slug(f"{Path(self.path).stem}_{self.chosen()[0]:02d}_{self._instrument()}")
        path = filedialog.asksaveasfilename(parent=self, title="Create a WAV file", defaultextension=".wav", initialfile=f"{name}.wav",
                                            filetypes=[("WAV, 48 kHz, 24 bits", "*.wav")])
        if path:
            self._ask(path)

    def play(self):
        self._ask(None)

    def _ask(self, target):
        """Compute, unless it is the same as just before; then write the file, or play."""
        try:
            request = self.request()
        except PresetError as error:
            self.app.error(str(error))
            return
        self.app.output.stop()
        self.target = target
        stamp = request, Path(self.path).stat().st_mtime_ns if Path(self.path).exists() else 0
        if self.done and self.done[0] == stamp:
            self._deliver(self.done[1])
            return
        self.asked = stamp
        self.worker.ask(request)
        self.app.working("Reading the score…")
        self._buttons()
        self.after(POLL, self._wait)

    def _wait(self):
        if not self.asked:
            return
        answer = self.worker.answer()
        if answer is None:
            if getattr(self.worker, "news", ""):
                self.app.working(self.worker.news)
            self.after(POLL, self._wait)
            return
        stamp, self.asked = self.asked, None
        self._buttons()
        result, error = answer
        if error:
            self.app.error(error)
            return
        self.done = stamp, result
        self._deliver(result)

    def _deliver(self, result):
        if self.target:
            try:
                render.write(self.target, result.sound)
            except OSError as error:
                self.app.error(f"the file was not written: {error}")
                return
            self.app.say(f"{Path(self.target).name} written: {result.report()}")
        else:
            problem = self.app.output.play(result.sound)
            self.app.error(problem) if problem else self.app.say(f"Playing: {result.report()}")

    def stop(self):
        if self.asked:
            self.asked = None
            self.worker.forget()
            self._buttons()

    def close(self):
        self.asked = None
        self.worker.close()
