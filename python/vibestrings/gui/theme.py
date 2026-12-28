"""Colours, fonts and zoom."""
from __future__ import annotations

from tkinter import font as fonts
from tkinter import ttk

BACK, PANEL, ACCENT, TEXT = "#30251d", "#443329", "#bf9163", "#eedac1"
FIELD, EDGE, DIM, DARK, ERROR = "#241b15", "#6b5442", "#b39d86", "#1b1410", "#ef9a80"
ZOOMS = (80, 90, 100, 110, 125, 150, 175, 200)


class Theme:
    def __init__(self, root, zoom=100):
        self.root, self.style = root, ttk.Style(root)
        self.style.theme_use("clam")
        family = "Segoe UI" if "Segoe UI" in fonts.families(root) else fonts.nametofont("TkDefaultFont").actual("family")
        self.sizes = {"text": 12, "small": 10, "title": 13}          # pixels at 100 %
        self.fonts = {k: fonts.Font(root, name=f"VS{k}", family=family, size=-v, weight="bold" if k == "title" else "normal")
                      for k, v in self.sizes.items()}
        self.set_zoom(zoom)

    def set_zoom(self, zoom):
        self.zoom, self.k = zoom, zoom / 100
        for name, size in self.sizes.items():
            self.fonts[name].configure(size=-round(size * self.k))
        self._styles()

    def px(self, n):
        return max(1, round(n * self.k))

    def _styles(self):
        s, px, root = self.style, self.px, self.root
        root.configure(background=BACK)
        text = self.fonts["text"]
        s.configure(".", background=BACK, foreground=TEXT, font=text, bordercolor=EDGE, darkcolor=PANEL, lightcolor=PANEL,
                    troughcolor=FIELD, focuscolor=ACCENT, insertcolor=TEXT, selectbackground=ACCENT, selectforeground=DARK,
                    fieldbackground=FIELD, arrowcolor=TEXT)
        s.configure("Panel.TFrame", background=PANEL)
        s.configure("Panel.TLabel", background=PANEL)
        s.configure("Dim.TLabel", background=PANEL, foreground=DIM, font=self.fonts["small"])
        s.configure("DimBack.TLabel", foreground=DIM)
        s.configure("Title.TLabel", foreground=ACCENT, font=self.fonts["title"])
        s.configure("Status.TLabel", background=DARK, padding=(px(6), px(2)))
        s.configure("Error.Status.TLabel", foreground=ERROR)
        s.configure("TButton", background=PANEL, padding=(px(7), px(2)), relief="flat", width=0)
        s.map("TButton", background=[("disabled", BACK), ("active", EDGE)], foreground=[("disabled", EDGE)])
        s.configure("Accent.TButton", background=ACCENT, foreground=DARK)
        s.map("Accent.TButton", background=[("disabled", BACK), ("active", TEXT)], foreground=[("disabled", EDGE)])
        s.configure("Group.TButton", background=EDGE, anchor="w", padding=(px(6), px(2)))
        s.map("Group.TButton", background=[("active", ACCENT)], foreground=[("active", DARK)])
        s.configure("TEntry", padding=(px(3), px(1)))
        s.configure("Bad.TEntry", fieldbackground="#6e2c1e")
        s.configure("TCombobox", padding=(px(3), px(1)), arrowsize=px(12), background=PANEL)
        s.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)],
              selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)])
        for kind in ("TCheckbutton", "TRadiobutton"):
            s.configure(kind, background=BACK, indicatorbackground=FIELD, indicatorforeground=ACCENT, indicatorsize=px(11))
            s.map(kind, background=[("active", BACK)], indicatorbackground=[("selected", FIELD)])
        s.configure("Panel.TCheckbutton", background=PANEL)
        s.map("Panel.TCheckbutton", background=[("active", PANEL)])
        s.configure("Panel.TRadiobutton", background=PANEL)
        s.map("Panel.TRadiobutton", background=[("active", PANEL)])
        s.configure("Horizontal.TScale", background=ACCENT, sliderlength=px(12), sliderthickness=px(12), gripcount=0)
        s.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=FIELD, thickness=px(12))
        for side in ("Vertical", "Horizontal"):
            s.configure(f"{side}.TScrollbar", background=EDGE, arrowsize=px(11), gripcount=0)
            s.map(f"{side}.TScrollbar", background=[("disabled", BACK), ("active", ACCENT)])
        s.configure("TNotebook", background=BACK, tabmargins=(px(4), px(3), 0, 0), borderwidth=0)
        s.configure("TNotebook.Tab", background=PANEL, foreground=DIM, padding=(px(12), px(3)))
        s.map("TNotebook.Tab", background=[("selected", ACCENT)], foreground=[("selected", DARK)])
        s.configure("Treeview", background=FIELD, fieldbackground=FIELD, foreground=TEXT, rowheight=px(19), borderwidth=0)
        s.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", DARK)])
        s.configure("Treeview.Heading", background=PANEL, foreground=DIM, font=self.fonts["small"], relief="flat")
        s.map("Treeview.Heading", background=[("active", PANEL)])
        s.configure("TPanedwindow", background=BACK)
        s.configure("Sash", sashthickness=px(6), gripcount=0, background=EDGE)
        for key, value in (("background", FIELD), ("foreground", TEXT), ("selectBackground", ACCENT), ("selectForeground", DARK),
                           ("font", text)):
            root.option_add(f"*TCombobox*Listbox.{key}", value)
        # Menus that were already opened keep their options: update them too.
        for name in self._popdowns(root):
            root.tk.call(name, "configure", "-font", text)

    def _popdowns(self, widget):
        for child in widget.winfo_children():
            if isinstance(child, ttk.Combobox):
                name = f"{child}.popdown.f.l"
                if int(self.root.tk.call("winfo", "exists", name)):
                    yield name
            yield from self._popdowns(child)
