"""The room seen from above: the stage at the top, the hall below, left and right as heard from the hall."""
from __future__ import annotations

import math
from dataclasses import dataclass

from .theme import ACCENT, DARK, DIM, EDGE, PANEL, TEXT
from .widgets import tk

COLOURS = ("#d9a05b", "#e4cf9a", "#a7b56a", "#c8694a", "#8f7fb0", "#6fa3a0", "#d08fa0", "#a08468")
REACH = 16                       # px at 100 %, how near a click must be


@dataclass(frozen=True)
class Mark:
    """Something in the room. key: given back when it is chosen or moved; None: it is only shown."""
    key: object
    x: float
    y: float
    colour: str = TEXT
    label: str = ""
    selected: bool = False
    yaw: float | None = None     # microphones
    pattern: float | None = 1.0  # None: the middle of an array, which has no lobe of its own
    dim: bool = False


def yaw_of(microphone):
    return math.degrees(math.atan2(microphone.axis[0], -microphone.axis[1]))


class Plan(tk.Canvas):
    """pick(key), move(key, x, y) and turn(key, yaw) are called with the mouse; the last two through a whole drag, with a new `gesture` for each."""

    def __init__(self, master, theme, pick, move, turn=None, height=300):
        super().__init__(master, background=DARK, highlightthickness=0, height=theme.px(height), width=theme.px(200))
        self.theme, self.height, self.pick, self.move, self.turn = theme, height, pick, move, turn
        self.room, self.marks, self.whole, self.gesture, self.held, self.view = None, (), False, 0, None, None
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)

    def zoomed(self):
        self.configure(height=self.theme.px(self.height), width=self.theme.px(200))
        self.draw()

    def show(self, room, marks):
        self.room, self.marks = room, tuple(marks)
        self.draw()

    def set_whole(self, whole):
        self.whole = whole
        self.draw()

    # Metres and pixels
    def _look(self):
        """(left, top, pixels per metre): the whole room, or what surrounds the marks. It stays still while something is held."""
        if self.held is not None and self.view:
            return self.view
        x0, y0, x1, y1 = 0.0, 0.0, self.room.width, self.room.length
        if not self.whole and self.marks:
            xs, ys = [m.x for m in self.marks], [m.y for m in self.marks]
            x0, y0, x1, y1 = max(x0, min(xs) - 1.5), max(y0, min(ys) - 1.5), min(x1, max(xs) + 1.5), min(y1, max(ys) + 1.5)
        gap = self.theme.px(18)
        w, h = max(self.winfo_width() - 2 * gap, 10), max(self.winfo_height() - 2 * gap, 10)
        k = min(w / max(x1 - x0, 0.5), h / max(y1 - y0, 0.5))
        self.view = x0 - (gap + (w - k * (x1 - x0)) / 2) / k, y0 - (gap + (h - k * (y1 - y0)) / 2) / k, k
        return self.view

    def at(self, x, y):
        left, top, k = self._look()
        return (x - left) * k, (y - top) * k

    def metres(self, u, v):
        left, top, k = self._look()
        return left + u / k, top + v / k

    def _handle(self, m):
        """End of the arrow of a microphone, by which it is turned."""
        x, y = self.at(m.x, m.y)
        a, r = math.radians(m.yaw), self.theme.px(34)
        return x + r * math.sin(a), y - r * math.cos(a)

    # Drawing
    def draw(self):
        self.delete("all")
        if self.room is None:
            return
        px, small = self.theme.px, self.theme.fonts["small"]
        x0, y0 = self.at(0, 0)
        x1, y1 = self.at(self.room.width, self.room.length)
        self.create_rectangle(x0, y0, x1, y1, fill=PANEL, outline=ACCENT, width=px(2))
        _, _, k = self.view
        step = next(s for s in (1, 2, 5, 10, 20, 50) if s * k >= px(28) or s == 50)
        w, h = self.winfo_width(), self.winfo_height()
        for i in range(1, int(self.room.width / step) + 1):
            x, _ = self.at(i * step, 0)
            self.create_line(x, max(y0, 0), x, min(y1, h), fill=EDGE, dash=(1, 4))
        for i in range(1, int(self.room.length / step) + 1):
            _, y = self.at(0, i * step)
            self.create_line(max(x0, 0), y, min(x1, w), y, fill=EDGE, dash=(1, 4))
        for m in sorted(self.marks, key=lambda m: (m.yaw is not None, m.selected)):
            self._microphone(m) if m.yaw is not None else self._seat(m)
        self.create_text(px(5), px(3), anchor="nw", text="stage", fill=DIM, font=small)
        self.create_text(px(5), h - px(3), anchor="sw", text="hall", fill=DIM, font=small)
        self.create_text(w - px(5), h - px(3), anchor="se", text=f"room {self.room.width:g} × {self.room.length:g} m, one square {step} m", fill=DIM, font=small)

    def _seat(self, m):
        x, y = self.at(m.x, m.y)
        r = max(self.theme.px(4), min(0.28 * self.view[2], self.theme.px(9)))
        self.create_oval(x - r, y - r, x + r, y + r, fill=m.colour, outline=TEXT if m.selected else DARK, width=self.theme.px(2) if m.selected else 1)
        if m.label:
            self.create_text(x, y + r + 1, anchor="n", text=m.label, fill=TEXT, font=self.theme.fonts["small"])

    def _microphone(self, m):
        x, y = self.at(m.x, m.y)
        a, size, colour = math.radians(m.yaw), self.theme.px(17), DIM if m.dim else m.colour
        points = []
        for i in range(49 if m.pattern is not None else 0):
            b = 2 * math.pi * i / 48
            r = size * abs(m.pattern + (1 - m.pattern) * math.cos(b))
            points += [x + r * math.sin(a + b), y - r * math.cos(a + b)]
        r = self.theme.px(3)
        if points:
            self.create_line(*points, fill=colour, width=self.theme.px(2) if m.selected else 1)
            self.create_oval(x - r, y - r, x + r, y + r, fill=colour, outline="")
        else:
            self.create_rectangle(x - r, y - r, x + r, y + r, fill=DARK, outline=colour)
        if m.selected and m.key is not None and self.turn:
            u, v = self._handle(m)
            self.create_line(x, y, u, v, fill=TEXT)
            self.create_oval(u - r, v - r, u + r, v + r, fill=TEXT, outline="")
        if m.label:
            self.create_text(x, y + size + 1, anchor="n", text=m.label, fill=TEXT if m.selected else DIM, font=self.theme.fonts["small"])

    # Mouse
    def _press(self, event):
        if self.room is None:
            return
        near = self.theme.px(REACH)
        for m in self.marks:
            if m.selected and m.key is not None and m.yaw is not None and self.turn:
                u, v = self._handle(m)
                if math.hypot(u - event.x, v - event.y) < near / 2:
                    self.gesture += 1
                    self.held = "turn", m.key, 0.0, 0.0
                    return
        found = [(math.hypot(u - event.x, v - event.y), not m.selected, k, u, v) for k, m in enumerate(self.marks) if m.key is not None
                 for u, v in (self.at(m.x, m.y),)]
        if not found or min(found)[0] > near:
            return
        *_, k, u, v = min(found)
        self.gesture += 1
        key = self.marks[k].key
        self.pick(key)
        self._look()
        self.held = "move", key, u - event.x, v - event.y
        self.start = event.x, event.y

    def _drag(self, event):
        if self.held is None:
            return
        what, key, du, dv = self.held
        if what == "turn":
            m = next((m for m in self.marks if m.key == key), None)
            if m is not None:
                x, y = self.at(m.x, m.y)
                self.turn(key, round(math.degrees(math.atan2(event.x - x, y - event.y))))
        elif self.start is None or math.hypot(event.x - self.start[0], event.y - self.start[1]) > 3:
            self.start = None                    # a click that trembles moves nothing
            x, y = self.metres(event.x + du, event.y + dv)
            self.move(key, round(x, 2), round(y, 2))

    def _release(self, _):
        if self.held is not None:
            self.held = None
            self.draw()
