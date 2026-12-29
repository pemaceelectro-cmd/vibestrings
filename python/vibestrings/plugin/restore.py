"""From the file back to a kit that plays, without the presets and without computing anything again.

It proves that the file holds all that the strings need: `tests/test_plugin_file.py` compares the sound of a kit with that of its
file. It also shows, for the C++ port, where each array goes.
"""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from ..electric.circuit import Circuit
from ..electric.pickups import MagneticPickup
from ..exciters.action_noise import KINDS, PIANO, ActionNoise
from ..exciters.hammer import Hammer
from ..exciters.pluck import F_REF, Damp, Pluck, PluckProfile
from ..instruments.simulator import PreparedStrings
from ..live.bank import ROWS, StringBank
from ..live.boards import BoardBank
from ..live.rig import Kit
from ..live.strings import BOWED
from ..model.fingerboard import Fingerboard
from ..performance.bowed import Player, Style
from ..performance.fingering import Hand
from ..performance.one_note import Plucked
from ..performance.vibrato import Habit
from .container import read
from .export import COIL, EMPTY, HABIT, KNOBS, PHYSICS, PROFILE, STROKE


def part(entries, prefix):
    """The entries under a prefix, which is taken off."""
    return {name[len(prefix) + 1:]: value for name, value in entries.items() if name.startswith(prefix + "/")}


def words(text):
    return tuple(text.split("\n")) if text else ()


def named(e, names):
    return {name: e[name].item() for name in names}


def _rows(a):
    return tuple(tuple(x for x in row if x != EMPTY) for row in a.tolist())


def _strings(e, lengths=None):
    out = []
    for k, (name, row) in enumerate(zip(words(e["name"]), e["physics"].tolist())):
        s = SimpleNamespace(id=name, **dict(zip(PHYSICS, row)))
        if lengths is not None:
            s.length = float(lengths[k])
        out.append(s)
    return out


def _prepared(e):
    """`PreparedStrings` with what the kernel and the simulator read; what the file lacks is empty."""
    p = PreparedStrings.__new__(PreparedStrings)
    count = len(e["physics"])
    p.fs, p.axes, p.strings = e["fs"].item(), e["axes"].item(), _strings(e)
    p.first_fast = e["first_fast"].item() if "first_fast" in e else count
    p.rate = np.where(np.arange(count) < p.first_fast, p.fs, 2 * p.fs)
    p.z0 = e["physics"][:, PHYSICS.index("impedance")].copy()
    p.cv, p.cq, p.cf = (e[f"body/{x}"] for x in ("cv", "cq", "cf"))
    p.body = SimpleNamespace(radiation=e["body/radiation"], velocity_radiation=e["body/velocity_radiation"], side_factors=e["body/side"])
    p.pickups, p.sustainer = (), None
    p.moving, p.place = np.zeros(0, np.int64), np.zeros(0, np.int64)
    p.place_z, p.place_share = np.zeros(0), np.zeros(0)
    p.move_ports, p.move_ports_t, p.move_solve, p.move_mobility = (np.zeros((0, 0)) for _ in range(4))
    p.solve = p.drive = np.zeros((0, 0))
    p.axial, p.axial_law = np.zeros((0, 4), np.int64), np.zeros((0, 4))
    p.string_axes = np.full(count, p.axes)
    p.sideways, p.sideways_law, p.sideways_angle = np.zeros((0, 2), np.int64), np.zeros(0), 0.0
    p.sus, p.sus_weight, p.sus_law = np.zeros((0, 3), np.int64), np.zeros((0, 2, 0)), np.zeros((0, 5))
    p.read_string = p.read_first = p.read_owner = np.zeros(0, np.int64)
    p.read_weight, p.read_law = np.zeros((0, 0)), np.zeros((0, 5))
    p.share, p.bow, p.hair_r, p.hair_k = np.zeros((count, 1)), SimpleNamespace(width=0.0, grain=1.0), 0.0, 0.0
    p.friction, p.friction_step, p.hair, p.heat = np.zeros(2), 1.0, np.zeros(1), np.zeros(3)
    return p


def _bank(e, pickups=()):
    bank = StringBank.__new__(StringBank)
    bank.fs, bank.strings = e["fs"].item(), _strings(e)
    bank.firsts, bank.reach, bank.cents = e["first_stop"].tolist(), e["reach"].tolist(), e["cents"]
    sets, count = len(bank.firsts), len(bank.strings)
    p = bank.live = _prepared(e)
    p.body.ports, p.solve, p.drive, p.pickups = e["body/ports"], e["body/solve"], e["body/drive"], pickups
    p.bow = SimpleNamespace(width=e["bow/width"].item(), grain=e["bow/grain"].item())
    p.hair_r, p.hair_k, p.friction_step = (e[f"bow/{x}"].item() for x in ("hair_damping", "hair_stiffness", "friction_step"))
    p.friction, p.hair, p.heat = (e[f"bow/{x}"] for x in ("friction", "hair", "heat"))
    bank.sets = []
    for k in range(sets):
        q = PreparedStrings.__new__(PreparedStrings)
        q.strings, q.rate, q.torsion = _strings(e, e["set/length"][k]), p.rate, e["set/torsion"][k]
        for name in ROWS:
            setattr(q, name, e[f"set/{name}"][k])
        bank.sets.append(q)
    for name in ROWS:
        setattr(p, name, e[f"set/{name}"][0].copy())
    bank.filters = list(zip(e["set/ap_coef"], e["set/loss"]))
    bank.hair = list(e["set/hair_share"])
    bank.reads = list(zip(e["set/read_first"], e["set/read_weight"], e["set/read_law"]))
    p.ap_coef, p.loss, p.share, p.torsion = (e[f"set/{x}"][0].copy() for x in ("ap_coef", "loss", "hair_share", "torsion"))
    p.read_string, p.read_owner = e["read_string"], e["read_pickup"]
    p.read_first, p.read_weight, p.read_law = (x.copy() for x in bank.reads[0])
    bank.used, bank.tables = [0] * count, []
    for first, size in zip(e["bend/first"], e["bend/count"]):
        bank.tables.append([(e["bend/cents"][a:a + n], e["bend/delay"][a:a + n]) if n else None for a, n in zip(first, size)])
    return bank


def _keyboard(e):
    """(what `LiveBoard` starts from, noise of the keys)."""
    p = _prepared(part(e, "strings"))
    s, n = part(e, "strings"), part(e, "noise")
    for name in (*ROWS, "ap_coef", "loss", "torsion"):
        setattr(p, name, s[name])
    p.axial, p.axial_law = s["axial/row"], s["axial/law"]
    if "sideways/string" in s:           # not in the files of the harpsichord, nor in older ones; `LiveBoard` gives the places
        on = s["sideways/string"]
        p.sideways, p.sideways_law = np.stack([on, np.zeros_like(on)], 1), s["sideways/force"]
        p.sideways_angle = s["sideways/angle"].item()
        p.string_axes[on] = 2
    ports = np.zeros((len(p.cv), 2 * len(p.strings)))
    ports[:, 0::2] = s["body/place_ports"][:, s["body/place"]]
    p.body.ports = ports
    row = {key: k for k, key in enumerate(e["keys/number"].tolist())}

    def shares(kind, key, turn=0):
        both, *each = np.random.default_rng((key, KINDS.index(kind), turn)).standard_normal((3, len(n["frequency"])))
        (a, b), size = n["varied"], n[f"{kind}_size"]
        return n[f"{kind}_fixed"][row[key]] + (a * both + b * np.stack(each)) * (size[row[key]] if size.ndim == 2 else size)

    # Not in the files exported before 2026-12-29: those of every keyboard were alike.
    back = tuple((KINDS[int(kind)], after, size) for kind, after, size in n["back"].tolist()) if "back" in n else PIANO.back
    action = SimpleNamespace(bottom_speed=n["bottom_speed"].item(), back=back)
    return p, SimpleNamespace(fs=p.fs, freq=n["frequency"], rate=n["decay"], shares=shares, action=action)


def _piano(e):
    p, noise = _keyboard(e)
    noise.action.late = PIANO.late
    noise.bottom_delay = lambda speed: ActionNoise.bottom_delay(noise, speed)
    k = part(e, "keys")
    keys = k["number"].tolist()
    groups = {key: tuple(s for s in row if s >= 0) for key, row in zip(keys, k["strings"].tolist())}
    dampers = {key: a if on else None for key, on, a in zip(keys, k["damped"], k["absorption"].tolist())}

    def damper(time, key, down):
        return [] if dampers[key] is None else [Damp(time, s, 0.0, dampers[key] if down else 0.0) for s in groups[key]]

    return SimpleNamespace(prepared=p, noise=noise, settings=SimpleNamespace(noise=e["noise/level"].item()), groups=groups, damper=damper,
                           keys={key: SimpleNamespace(hammer=Hammer(*h)) for key, h in zip(keys, k["hammer"].tolist())})


def _harpsichord(e):
    p, noise = _keyboard(e)
    j = part(e, "jacks")
    quill = PluckProfile("quill", *j["quill"].tolist())
    of_key = {key: [s for s in row if s >= 0] for key, row in zip(e["keys/number"].tolist(), e["keys/strings"].tolist())}

    def brush(i):
        force = j["brush_force"][i].item()
        speed = j["fall_speed"].item() * F_REF / force
        return Pluck(0.0, i, force, np.pi, PluckProfile("quill", *j["quill"][:-1].tolist(), speed))

    return SimpleNamespace(
        prepared=p, noise=noise, settings=SimpleNamespace(noise=e["noise/level"].item()), of_key=of_key, quill=quill, brush=brush,
        jacks=[SimpleNamespace(key=k, force=f, pluck=x) for k, f, x in zip(j["key"].tolist(), j["force"].tolist(), j["place"].tolist())],
        damper=lambda i: Damp(0.0, i, j["damper_resistance"][i].item(), j["damper_absorption"][i].item()),
        falls=lambda key: [(i, j["quill_delay"][i].item(), j["damper_delay"][i].item()) for i in of_key[key]][::-1])


def _hand(e):
    return Hand(_rows(e["hand/fingers"]), bool(e["hand/barre"]), e["hand/share"].item(), _rows(e["hand/thumb"]), e["hand/thumb_from"].item())


def _plucked(e, electric):
    p = part(e, "pluck")
    count = len(p["tuning"])
    return Plucked((None,) * count, tuple(p["tuning"].tolist()), None, tuple(p["force"].tolist()), p["place"].item(),
                   tuple(PluckProfile("", *row) for row in p["profile"].tolist()), p["angle"].item(), p["damping"].item(),
                   "fret" if p["fretted"] else "finger", _hand(p), p["reach"].item(), p["top_reach"].item(), electric=electric,
                   technique="slap" if p["slapped"] else "fingers")


def _electric(e):
    """The coils as the circuit sees them; where they are is already in the arrays of the strings."""
    if "circuit/state" not in e:
        return None
    c = part(e, "circuit")
    pickups = tuple(MagneticPickup(name, (0.1,), **dict(zip(COIL, row))) for name, row in zip(words(c["pickups"]), c["coil"].tolist()))
    levels = tuple(c["levels"].tolist())
    return SimpleNamespace(pickups=pickups, board=None, circuit=Circuit(
        **named(c, KNOBS), selected=tuple(map(bool, c["selected"])), levels=levels if c["blend_pot"] else ()))


def _board(e, plucked):
    b = part(e, "board")
    bank = BoardBank.__new__(BoardBank)
    count = len(plucked.tuning)
    bank.plucked, bank.fs, bank.fretted, bank.reach = plucked, b["fs"].item(), plucked.by == "fret", b["reach"].tolist()
    bank.cents = b["cents"] if "cents" in b else np.zeros((count, max(bank.reach) + 1))
    bank.grids, bank.bodies, bank.coils = {}, [], []
    for i in range(count):
        one = part(b, str(i))
        for k in range(len(b["first_stop"])):
            if f"grid/{k}/cells" in one:
                g = part(one, f"grid/{k}")
                bank.grids[i, k] = dict(n=g["cells"].item(), share=g["share"], cents=g["cents"], lengths=g["lengths"],
                                        **named(g, ("tension", "stiffness", "air", "inner")))
        bank.bodies.append(tuple(one[f"body/{x}"] for x in ("cv", "cq", "cf", "ports")))
        bank.coils.append((one["read_place"], one["read_share"], list(zip(one["read_pickup"].tolist(), one["read_law"].tolist()))))
    # The heights and the frets of each string are computed again by the player of the reference, from these.
    plucked.electric.board = _Heights(b, count)
    return bank


class _Heights(Fingerboard):
    """The fingerboard of the file: one row of heights per string, found by its length."""

    def __init__(self, b, count):
        rows = [b[f"{i}/board"].tolist() for i in range(count)]
        set_ = lambda name, x: object.__setattr__(self, name, x)
        set_("of", {row[0]: (row[3], b[f"{i}/frets"].tolist()) for i, row in enumerate(rows)})
        for name, x in zip(("end", "nut", "relief"), (rows[0][1], rows[0][2], rows[0][4])):
            set_(name, x)
        for name in ("hardness", "friction", "fret_hardness", "fret_height"):
            set_(name, b[name].item())

    def bridge_height(self, length):
        return self.of[length][0]

    def frets(self, length):
        return self.of[length][1]


def _bowed(e):
    s = part(e, "stroke")
    player = Player(strings=(), open=tuple(s["tuning"].tolist()), body=None, force=tuple(s["force"].tolist()), distance=tuple(s["place"].tolist()),
                    landing=tuple(s["landing"].tolist()) or None, least_attack=tuple(s["least_attack"].tolist()) if "least_attack" in s else (),
                    grip=tuple(s["grip"].tolist()) if "grip" in s else (), vibrato_habit=Habit(**dict(zip(HABIT, s["vibrato_habit"].tolist()))),
                    **named(s, [x for x in (*STROKE, "reach", "top_reach") if x in s]))
    return Style(player, _hand(s), 0.0, s["longest"].item())


def restore(entries, muted=False):
    """The `Kit` of the entries of a file. muted: a bowed instrument with the mute on its bridge."""
    e, kind = entries, entries["kind"]
    if muted:
        e = {**e, **part(e, "muted"), "gain": e["gain"] * e["muted/level"]}
    if kind == "piano":
        parts = {"piano": _piano(e)}
    elif kind == "harpsichord":
        parts = {"harpsichord": _harpsichord(e)}
    else:
        electric = _electric(e)
        plucked = _plucked(e, electric)
        pickups = electric.pickups if electric else ()
        if kind == "board":
            strings = _strings(part(e, "board"))
            object.__setattr__(plucked, "strings", tuple(strings))
            parts = {"plucked": plucked, "bank": _board(e, plucked)}
        else:
            parts = {"plucked": plucked, "bank": _bank(part(e, "strings"), pickups)}
            object.__setattr__(plucked, "strings", tuple(parts["bank"].strings))
        if kind == "bowed":
            parts |= {"pizzicato": _bank(part(e, "pizzicato/strings")), "style": _bowed(e)}
    articulations = tuple(x for name in words(e["articulations"]) for x in (BOWED[:2] if name == "arco" else (name,)))     # files of before the two
    return Kit(kind, e["fs"].item(), parts, e["gain"].item(), e["lowest"].item(), e["highest"].item(), articulations,
               words(e["controls"]), e["channels"].item() == 2)


def load(path, muted=False):
    return restore(read(path), muted)


__all__ = ["load", "restore"]
