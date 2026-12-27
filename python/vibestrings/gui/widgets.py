"""Widgets shared by the editors: scrolled and wrapping frames, forms made from `Field`s, plots."""
from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk

import numpy as np

from ..audition import note_name, note_number
from ..presets.fields import PresetError, check_value, get, limits
from .theme import ACCENT, BACK, DARK, DIM, EDGE, PANEL, TEXT


class Scrolled(ttk.Frame):
    """A frame with scroll bars that show only when needed. Put the content in `inside`."""

    def __init__(self, master, theme, style="TFrame"):
        super().__init__(master)
        self.theme = theme
        self.canvas = tk.Canvas(self, background=PANEL if style.startswith("Panel") else BACK, highlightthickness=0, width=10, height=10)
        self.bars = (ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview),
                     ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview))
        self.canvas.configure(xscrollcommand=lambda a, b: self._show(0, a, b), yscrollcommand=lambda a, b: self._show(1, a, b))
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.inside = ttk.Frame(self.canvas, style=style)
        self.window = self.canvas.create_window(0, 0, anchor="nw", window=self.inside)
        self.inside.bind("<Configure>", self._fit)
        self.canvas.bind("<Configure>", self._fit)

    def _fit(self, _=None):
        width = max(self.inside.winfo_reqwidth(), self.canvas.winfo_width())
        height = max(self.inside.winfo_reqheight(), self.canvas.winfo_height())
        self.canvas.itemconfigure(self.window, width=width, height=height)
        self.canvas.configure(scrollregion=(0, 0, width, height))

    def _show(self, k, first, last):
        bar = self.bars[k]
        bar.set(first, last)
        needed = float(first) > 0.0 or float(last) < 1.0
        if needed and not bar.winfo_ismapped():
            bar.grid(row=1 - k, column=k, sticky="ns" if k else "ew")
        elif not needed and bar.winfo_ismapped():
            bar.grid_remove()

    def wheel(self, steps):
        if self.bars[1].winfo_ismapped():
            self.canvas.yview_scroll(steps, "units")

    def reveal(self, widget):
        """Scroll to a widget that has the keyboard."""
        height = max(1, self.inside.winfo_height())
        top = widget.winfo_rooty() - self.inside.winfo_rooty()
        seen, room = self.canvas.canvasy(0), self.canvas.winfo_height()
        if top < seen or top + widget.winfo_height() > seen + room:
            self.canvas.yview_moveto(max(0.0, (top - room / 3) / height))


def on_wheel(event):
    """Send the wheel to the scrolled frame under the pointer."""
    if isinstance(event.widget, str):
        return
    widget = event.widget.winfo_containing(event.x_root, event.y_root)
    steps = -1 if event.num == 4 or event.delta > 0 else 1
    while widget is not None:
        if isinstance(widget, (ttk.Treeview, tk.Listbox)):
            return
        if isinstance(widget, Scrolled):
            widget.wheel(3 * steps)
            return
        widget = widget.master


class Flow(ttk.Frame):
    """A row of widgets that goes on to the next line when the window is narrow."""

    def __init__(self, master, theme, **kw):
        super().__init__(master, **kw)
        self.theme, self.lines = theme, 0
        self.bind("<Configure>", self.arrange)

    def arrange(self, _=None):
        gap, width = self.theme.px(4), max(self.winfo_width(), 1)
        x = y = line = 0
        for child in self.winfo_children():
            w, h = child.winfo_reqwidth(), child.winfo_reqheight()
            if x and x + w > width:
                x, y, line = 0, y + line + gap, 0
            child.place(x=x, y=y, width=min(w, width), height=h)
            x, line = x + w + gap, max(line, h)
        if self.winfo_reqheight() != y + line:
            self.configure(height=y + line)

    def ready(self):
        for child in self.winfo_children():
            child.bind("<Configure>", lambda e: self.after_idle(self.arrange), add="+")
        self.after_idle(self.arrange)


class Tip:
    """Help shown after a moment under the pointer."""

    def __init__(self, widget, text, theme):
        self.widget, self.text, self.theme, self.window, self.timer = widget, text, theme, None, None
        widget.bind("<Enter>", self._wait, add="+")
        for event in ("<Leave>", "<ButtonPress>", "<Destroy>"):
            widget.bind(event, self._hide, add="+")

    def _wait(self, _):
        self._hide()
        self.timer = self.widget.after(500, self._show)

    def _show(self):
        self.window = tk.Toplevel(self.widget)
        self.window.overrideredirect(True)
        tk.Label(self.window, text=self.text, background=TEXT, foreground=DARK, font=self.theme.fonts["small"], justify="left",
                 wraplength=self.theme.px(260), padx=6, pady=3).pack()
        self.window.geometry(f"+{self.widget.winfo_rootx()}+{self.widget.winfo_rooty() + self.widget.winfo_height() + 2}")

    def _hide(self, _=None):
        if self.timer:
            self.widget.after_cancel(self.timer)
            self.timer = None
        if self.window:
            self.window.destroy()
            self.window = None


def written(field, value):
    """Text of a value in an entry: short, but exact enough to show every change."""
    if value is None:
        return ""
    if field.kind == "text":
        return value
    if field.kind == "note":
        return note_name(value)
    return f"{value * field.scale + 0.0:.6g}"          # + 0.0: no "-0"


def understood(field, text):
    """The value typed, in the unit of the file. None for an empty optional field."""
    text = text.strip()
    if field.kind == "text":
        return check_value(field, text)
    if not text and field.optional:
        return None
    if field.kind == "note":
        return check_value(field, note_number(text))
    try:
        value = float(text.replace(",", ".").replace("−", "-"))
    except ValueError:
        raise PresetError(f"{field.label}: {text!r} is not a number") from None
    value /= field.scale
    # What is shown is rounded: typing a limit as it is shown must be accepted.
    for limit in (field.low, field.high):
        if value != limit and math.isclose(value, limit, rel_tol=1e-9):
            value = limit
    if field.kind == "whole" and value == int(value):
        value = int(value)
    return check_value(field, value)


def fraction(field, value):
    """Place of the slider, 0 to 100."""
    if value is None:
        return 0.0
    if field.log and field.low > 0:
        x = math.log(max(value, field.low) / field.low) / math.log(field.high / field.low)
    else:
        x = (value - field.low) / (field.high - field.low)
    return 100 * min(1.0, max(0.0, x))


def at_fraction(field, x):
    x = min(1.0, max(0.0, x / 100))
    value = field.low * (field.high / field.low) ** x if field.log and field.low > 0 else field.low + x * (field.high - field.low)
    if field.kind in ("whole", "note"):
        return round(value)
    shown = float(f"{value * field.scale:.3g}") / field.scale          # round numbers, as a person would type
    return min(field.high, max(field.low, shown))


class Row:
    """One field: label, slider, entry and unit, or a list or a tick box."""

    def __init__(self, form, frame, field, row, column=0, slider=True):
        self.form, self.field, self.value, self.quiet = form, field, None, False
        theme, self.slider, self.entry = form.theme, None, None
        self.label = ttk.Label(frame, text=field.label, style="Panel.TLabel")
        self.label.grid(row=row, column=column, sticky="w", padx=(theme.px(8), theme.px(4)), pady=1)
        self.var = tk.StringVar(frame)
        if field.kind == "choice":
            self.shown = list(map(str, field.names or field.choices))
            self.entry = ttk.Combobox(frame, textvariable=self.var, values=self.shown, state="readonly", font=theme.fonts["text"],
                                      width=min(26, max([6, *map(len, self.shown)])))
            self.entry.grid(row=row, column=column + 1, columnspan=3, sticky="w", pady=1)
            self.entry.bind("<<ComboboxSelected>>", self._chosen)
            self.entry.bind("<MouseWheel>", lambda e: "break")          # the wheel scrolls the form, it changes no value
        elif field.kind == "flag":
            self.entry = ttk.Checkbutton(frame, variable=self.var, onvalue="yes", offvalue="no", command=self._ticked, style="Panel.TCheckbutton")
            self.entry.grid(row=row, column=column + 1, columnspan=3, sticky="w", pady=1)
        else:
            text = field.kind == "text"
            if slider and not text and math.isfinite(field.high):
                self.slider = ttk.Scale(frame, from_=0, to=100, length=theme.px(80), command=self._slid)
                self.slider.grid(row=row, column=column + 1, sticky="ew", padx=(0, theme.px(4)))
                self.slider.bind("<ButtonPress-1>", lambda e: form.new_gesture(), add="+")
            self.entry = ttk.Entry(frame, textvariable=self.var, width=30 if text else 9 if slider else 7, font=theme.fonts["text"])
            self.entry.grid(row=row, column=column + (1 if text else 2), columnspan=3 if text else 1, sticky="ew" if text else "w", pady=1)
            if not text:
                ttk.Label(frame, text=field.unit, style="Dim.TLabel").grid(row=row, column=column + 3, sticky="w", padx=theme.px(3))
            for key in ("<Return>", "<KP_Enter>"):
                self.entry.bind(key, lambda e: self.commit())
            self.entry.bind("<Escape>", lambda e: self.show(self.value))
            self.entry.bind("<FocusOut>", lambda e: self.commit(leaving=True))
            self.entry.bind("<FocusIn>", lambda e: form.focused(self))
            if not text:
                self.entry.bind("<Up>", lambda e: self._step(1))
                self.entry.bind("<Down>", lambda e: self._step(-1))
        help = field.help
        if field.kind not in ("choice", "flag", "text"):
            help = f"{help}\n" * bool(help) + f"Range: {limits(field)}."
        if help:
            Tip(self.label, help, theme)

    def show(self, value):
        self.value, self.quiet = value, True
        if self.field.kind == "choice":
            known = value in self.field.choices
            self.var.set(self.shown[self.field.choices.index(value)] if known else f"{value} (missing)")
        elif self.field.kind == "flag":
            self.var.set("yes" if value else "no")
        else:
            self.var.set(written(self.field, value))
            self.entry.configure(style="TEntry")
            if self.slider:
                self.slider.set(fraction(self.field, value))
        self.quiet = False

    def pending(self):
        """Something was typed and not taken yet."""
        return self.field.kind not in ("choice", "flag") and self.var.get().strip() != written(self.field, self.value)

    def commit(self, leaving=False):
        """Take what was typed. False if it cannot be taken."""
        if not self.pending():
            return True
        try:
            value = understood(self.field, self.var.get())
        except PresetError as error:
            self.form.refused(str(error))
            if leaving:
                self.show(self.value)
            else:
                self.entry.configure(style="Bad.TEntry")
            return False
        self.form.new_gesture()
        if not self.form.changed(self.field, value):
            self.show(self.value)
            return False
        return True

    def _chosen(self, _):
        self.entry.selection_clear()
        self.form.changed(self.field, self.field.choices[self.entry.current()])

    def _ticked(self):
        self.form.changed(self.field, self.var.get() == "yes")

    def _slid(self, x):
        if not self.quiet:
            self.form.changed(self.field, at_fraction(self.field, float(x)), merge=True)

    def _step(self, way):
        """Arrow keys: one unit for whole numbers, one per cent otherwise."""
        if not self.commit() or self.value is None:
            return "break"
        v = self.value
        if self.field.kind in ("whole", "note"):
            v += way
        elif v:
            v *= 1 + 0.01 * way * (1 if v > 0 else -1)
        else:
            v = way * 0.001 / self.field.scale
        self.form.changed(self.field, min(self.field.high, max(self.field.low, v)), merge=True)
        return "break"


class Form(ttk.Frame):
    """Groups of fields over one dictionary.

    change(field, value, merge) applies a value and returns whether it was accepted; error(text) shows why a
    typed value is refused. The groups named in `closed` start folded.
    """

    def __init__(self, master, theme, change, error, closed=(), columns=1, slider=True):
        super().__init__(master, style="Panel.TFrame")
        self.theme, self.change, self.error, self.closed = theme, change, error, set(closed)
        self.columns, self.slider = columns, slider
        self.rows, self.groups, self.gesture, self.current = {}, None, 0, None
        self.columnconfigure(0, weight=1)

    def show(self, groups, tree):
        """groups: [(title, fields)]. The widgets are made again only when the fields change."""
        groups = [(t, tuple(f)) for t, f in groups]
        if groups != self.groups:
            self.build(groups)
        for field, row in self.rows.items():
            row.show(get(tree, field.path))

    def build(self, groups):
        for child in self.winfo_children():
            child.destroy()
        self.groups, self.rows, self.current = groups, {}, None
        line = 0
        for title, fields in groups:
            box = ttk.Frame(self, style="Panel.TFrame")
            for c in range(self.columns):
                box.columnconfigure(4 * c + 1, weight=1)
            if title:
                head = ttk.Button(self, style="Group.TButton", takefocus=False)
                head.configure(command=lambda t=title, b=box, h=head: self._fold(t, b, h))
                head.grid(row=line, column=0, sticky="ew", pady=(self.theme.px(3), 1))
                self._head(head, title)
            box.grid(row=line + 1, column=0, sticky="ew")
            if title in self.closed:
                box.grid_remove()
            for i, field in enumerate(fields):
                self.rows[field] = Row(self, box, field, i // self.columns, 4 * (i % self.columns), self.slider)
            line += 2

    def _head(self, head, title):
        head.configure(text=f"{'▸' if title in self.closed else '▾'}  {title}")

    def _fold(self, title, box, head):
        self.closed ^= {title}
        box.grid_remove() if title in self.closed else box.grid()
        self._head(head, title)

    def new_gesture(self):
        self.gesture += 1

    def focused(self, row):
        self.current = row
        parent = self.master
        while parent is not None and not isinstance(parent, Scrolled):
            parent = parent.master
        if parent is not None:
            parent.reveal(row.entry)

    def changed(self, field, value, merge=False):
        return self.change(field, value, (field.name, self.gesture) if merge else None)

    def refused(self, text):
        self.error(text)

    def flush(self):
        """Take the value being typed, before saving or listening."""
        return self.current is None or self.current.commit()


class Plot(tk.Canvas):
    """Curves over one frequency or number axis."""

    def __init__(self, master, theme, height=150, click=None):
        super().__init__(master, background=DARK, highlightthickness=0, height=theme.px(height), width=theme.px(200))
        self.theme, self.data, self.height = theme, None, height
        self.bind("<Configure>", lambda e: self.draw())
        if click:
            self.bind("<Button-1>", lambda e: self.data and click(self._value(e.x)))

    def zoomed(self):
        self.configure(height=self.theme.px(self.height), width=self.theme.px(200))
        self.draw()

    def show(self, title, x_label, curves, x_range, y_range, log_x=False, marks=(), note=""):
        """curves: [(x, y, colour, width)]. marks: x positions of small ticks at the bottom."""
        self.data = title, x_label, curves, x_range, y_range, log_x, marks, note
        self.draw()

    def message(self, text):
        self.data = None
        self.delete("all")
        self.create_text(self.theme.px(8), self.theme.px(8), anchor="nw", text=text, fill=DIM, font=self.theme.fonts["text"],
                         width=max(80, self.winfo_width() - 16))

    def _frame(self):
        px = self.theme.px
        return px(38), px(20), max(px(60), self.winfo_width() - px(8)), max(px(50), self.winfo_height() - px(18))

    def _x(self, v):
        left, _, right, _ = self._frame()
        a, b = self.data[3]
        u = np.log(np.asarray(v) / a) / math.log(b / a) if self.data[5] else (np.asarray(v) - a) / (b - a)
        return left + u * (right - left)

    def _value(self, x):
        left, _, right, _ = self._frame()
        (a, b), u = self.data[3], (x - left) / (right - left)
        return a * (b / a) ** u if self.data[5] else a + u * (b - a)

    @staticmethod
    def _ticks(a, b, log):
        if log:
            steps = [m * 10**e for e in range(-6, 7) for m in (1, 2, 5)]
            return [s for s in steps if a <= s <= b]
        size = 10 ** math.floor(math.log10((b - a) / 2))
        size = next(size * m for m in (1, 2, 5, 10) if (b - a) / (size * m) <= 6)
        return [k * size for k in range(math.ceil(a / size), math.floor(b / size) + 1)]

    def draw(self):
        if not self.data:
            return
        self.delete("all")
        title, x_label, curves, (xa, xb), (ya, yb), log_x, marks, note = self.data
        left, top, right, bottom = self._frame()
        small, px = self.theme.fonts["small"], self.theme.px
        for t in self._ticks(xa, xb, log_x):
            x = float(self._x(t))
            self.create_line(x, top, x, bottom, fill=PANEL)
            if right - x > px(40):
                self.create_text(x, bottom + 2, anchor="n", text=f"{t / 1000:g}k" if t >= 1000 else f"{t:g}", fill=DIM, font=small)
        for t in self._ticks(ya, yb, False):
            y = bottom - (t - ya) / (yb - ya) * (bottom - top)
            self.create_line(left, y, right, y, fill=PANEL)
            self.create_text(left - 3, y, anchor="e", text=f"{t:g}", fill=DIM, font=small)
        self.create_text(right, bottom + 2, anchor="ne", text=x_label, fill=DIM, font=small)
        self.create_text(left, 3, anchor="nw", text=title, fill=ACCENT, font=small)
        self.create_text(right, 3, anchor="ne", text=note, fill=DIM, font=small)
        for v in marks:
            if xa <= v <= xb:
                x = float(self._x(v))
                self.create_line(x, bottom - px(5), x, bottom, fill=ACCENT)
        for xs, ys, colour, width in curves:
            x, y = self._x(xs), bottom - (np.clip(ys, ya, yb) - ya) / (yb - ya) * (bottom - top)
            keep = np.isfinite(x) & np.isfinite(y)
            if keep.sum() > 1:
                self.create_line(*np.column_stack([x[keep], y[keep]]).ravel().tolist(), fill=colour, width=width)
        self.create_rectangle(left, top, right, bottom, outline=EDGE)
