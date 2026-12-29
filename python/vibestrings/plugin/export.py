"""From a kit, ready to be played, to the named arrays of the file. docs/PLUGIN_FILE.md says what each of them is.

Only plain numbers go out, under names of their own: the classes of the engine can change without changing the file.
"""
from __future__ import annotations

import copy
import json

import numpy as np

from .. import __version__
from ..exciters.action_noise import KINDS, SHARED
from ..exciters.pluck import F_REF
from ..instruments.fingerboard import RELAXATIONS
from ..instruments.harpsichord import BRUSH, FALL, QUILL, STAGGER
from ..instruments.simulator import StringSimulator
from ..live import rig
from ..live.bank import ROWS, STEP
from ..live.rate import Resampler
from ..notation.render import MUTED_LEVEL, muted_body
from ..presets import instruments
from ..resonators.modal_body import AIR_DENSITY
from .container import write

HOSTS = (44100, 48000, 88200, 96000, 176400, 192000)       # rates of the host whose filters are in the file
PHYSICS = ("length", "f0", "impedance", "tension", "linear_density", "axial_stiffness", "diameter")
PROFILE = ("stiffness", "exponent", "damping", "slip_length", "slip_ratio", "speed")
HABIT = ("rate_spread", "depth_spread", "drift", "depth_memory", "second")
COIL = ("resistance", "inductance", "capacitance", "eddy")
KNOBS = ("volume_pot", "tone_pot", "tone_capacitor", "blend_pot", "cable", "amplifier", "volume", "tone")
STROKE = ("speed", "attack", "vibrato_cents", "vibrato_rate", "vibrato_life", "high_relief", "high_force", "lift", "damping", "bite",
          "harmonic_force", "tremolo_rate", "attack_growth")
EMPTY = -128             # no stop there, in the table of a hand, where -1 is the stop under its position


def under(prefix, entries):
    return {f"{prefix}/{name}": value for name, value in entries.items()}


def reals(x):
    """A value that is sometimes entered as a whole number: its type in the file must not depend on that."""
    return np.asarray(x, float)


def table(rows, names):
    """[row, name] of some attributes."""
    return np.array([[getattr(row, name) for name in names] for row in rows], float).reshape(-1, len(names))


def padded(rows, fill=-1):
    """Rows of integers of unequal lengths, one array."""
    out = np.full((len(rows), max((len(r) for r in rows), default=0)), fill, np.int64)
    for line, row in zip(out, rows):
        line[:len(row)] = row
    return out


def _body(p):
    """Modes of the body, discretized."""
    b = p.body
    return under("body", dict(cv=p.cv, cq=p.cq, cf=p.cf, radiation=b.radiation, velocity_radiation=b.velocity_radiation, side=b.side_factors))


def _muted(kit, body):
    """The body of a bowed instrument with a mute on its bridge, as the strings of the bow and of the finger meet it. The strings stay
    those of the open instrument: their notes are then a few cents away at most."""
    out = {"level": reals(MUTED_LEVEL)}
    for bank, prefix in ((kit.parts["bank"], "strings"), (kit.parts["pizzicato"], "pizzicato/strings")):
        cv, cq, cf = body.discretize(bank.live.fs)
        z = np.repeat(bank.live.z0, 2)
        seen = (body.ports * cf[:, None]).T @ body.ports * z             # as in `PreparedStrings`
        solve = np.linalg.inv(np.eye(len(z)) + seen)
        out |= under(f"{prefix}/body", dict(cv=cv, cq=cq, cf=cf, radiation=body.radiation, velocity_radiation=body.velocity_radiation, side=body.side_factors,
                                            ports=body.ports, solve=solve, drive=2.0 * solve @ seen))
    return under("muted", out)


def _sizes(p):
    """Room that the state needs: samples of a travelling wave, and of the squared speeds of one period."""
    sim = StringSimulator(p)
    return dict(line_size=sim.r1.shape[1], square_size=sim.square.shape[1])


def _bank(bank):
    """`StringBank`: the coefficients of every stop of every string, [set, string, ...]."""
    p, sets, count = bank.live, bank.sets, len(bank.strings)
    if len(p.moving) or len(p.axial) or len(p.sus) or p.first_fast < count:
        raise TypeError("this instrument has parts that the file does not hold")
    first = copy.copy(p)                 # the open strings; the bank itself may be playing, and is only read
    for name in ROWS:
        setattr(first, name, getattr(sets[0], name))
    tables = [t for row in bank.tables for t in row]
    size = np.array([0 if t is None else len(t[0]) for t in tables])
    out = dict(fs=p.fs, axes=p.axes, first_stop=bank.firsts, stops_per_set=STEP, reach=bank.reach, cents=bank.cents,
               name="\n".join(s.id for s in bank.strings),
               physics=table(bank.strings, PHYSICS), **_sizes(first))
    out |= under("set", {name: np.stack([getattr(q, name) for q in sets]) for name in ROWS})
    out |= under("set", dict(ap_coef=np.stack([f[0] for f in bank.filters]), loss=np.stack([f[1] for f in bank.filters]), hair_share=np.stack(bank.hair),
                             torsion=np.stack([q.torsion for q in sets]), length=np.array([[s.length for s in q.strings] for q in sets])))
    out |= under("set", {f"read_{name}": np.stack([r[k] for r in bank.reads]) for k, name in enumerate(("first", "weight", "law"))})
    out |= dict(read_string=p.read_string, read_pickup=p.read_owner)
    out |= under("bend", dict(first=(np.cumsum(size) - size).reshape(len(sets), count), count=size.reshape(len(sets), count),
                              cents=np.concatenate([t[0] for t in tables if t]), delay=np.concatenate([t[1] for t in tables if t])))
    out |= {**_body(p), "body/ports": p.body.ports, "body/solve": p.solve, "body/drive": p.drive}
    out |= under("bow", dict(width=reals(p.bow.width), grain=reals(p.bow.grain), hair_damping=p.hair_r, hair_stiffness=p.hair_k, friction=p.friction,
                             friction_step=p.friction_step, hair=p.hair, heat=p.heat))
    return under("strings", out)


def _keyboard(p):
    """`PreparedStrings` of a keyboard, whose strings are never stopped."""
    ports = p.body.ports
    if p.axes != 1 or np.any(ports[:, 1::2]) or len(p.read_string) or len(p.sus):
        raise TypeError("this instrument has parts that the file does not hold")
    columns, place = np.unique(ports[:, 0::2], axis=1, return_inverse=True)
    out = dict(fs=p.fs, axes=p.axes, first_fast=p.first_fast, name="\n".join(s.id for s in p.strings), physics=table(p.strings, PHYSICS), **_sizes(p))
    out |= {name: getattr(p, name) for name in (*ROWS, "ap_coef", "loss", "torsion")}
    out |= under("axial", dict(row=p.axial, law=p.axial_law))
    if len(p.sideways):
        out |= under("sideways", dict(string=p.sideways[:, 0], force=p.sideways_law, angle=reals(p.sideways_angle)))
    place = place.reshape(-1)
    out |= {**_body(p), "body/place": place, "body/place_ports": columns, "body/place_load": np.bincount(place, p.z0, columns.shape[1])}
    return under("strings", out)


def _noise(noise, level, keys):
    """The part of `ActionNoise` that is always the same; the rest is drawn at each blow."""
    out = dict(level=reals(level), frequency=noise.freq, decay=noise.rate, bottom_speed=reals(noise.action.bottom_speed),
               varied=np.sqrt(0.15) * np.sqrt([SHARED, 1 - SHARED]))
    out["back"] = np.array([[KINDS.index(kind), after, size] for kind, after, size in noise.action.back], float)
    for kind in KINDS[:3 if noise.action.settle else 2]:
        one, sizes = [], np.array([noise.size(kind, key) for key in keys])
        for key, size in zip(keys, sizes):
            both, *each = np.random.default_rng((key, KINDS.index(kind))).standard_normal((3, len(noise.freq)))
            one.append(np.sqrt(0.85) * (np.sqrt(SHARED) * both + np.sqrt(1 - SHARED) * np.stack(each)) * size)
        out |= {f"{kind}_fixed": np.array(one), f"{kind}_size": sizes if np.ptp(sizes, axis=0).any() else sizes[0]}
    return under("noise", out)


def _piano(piano):
    keys = sorted(piano.keys)
    made = [piano.keys[k] for k in keys]
    dampers = [piano.damper(0.0, k, True) for k in keys]
    return {**_keyboard(piano.prepared), **_noise(piano.noise, piano.settings.noise, keys), **under("keys", dict(
        number=keys, strings=padded([piano.groups[k] for k in keys]), hammer=table([k.hammer for k in made], ("mass", "stiffness", "exponent", "damping")),
        damped=[bool(d) for d in dampers], absorption=reals([d[0].absorption if d else 0.0 for d in dampers])))}


def _harpsichord(h):
    keys, jacks = sorted(h.of_key), h.jacks
    falls = {s: times for k in keys for s, *times in h.falls(k)}
    dampers = [h.damper(i) for i in range(len(jacks))]
    return {**_keyboard(h.prepared), **_noise(h.noise, h.settings.noise, keys), **under("keys", dict(
        number=keys, strings=padded([h.of_key[k] for k in keys]), choirs_apart=STAGGER)), **under("jacks", dict(
            key=[j.key for j in jacks], choir="\n".join(j.choir for j in jacks),
            force=reals([j.force for j in jacks]), place=reals([j.pluck for j in jacks]), quill=table([QUILL], PROFILE)[0],
            brush_force=[BRUSH * j.force for j in jacks],
            fall_speed=FALL, quill_delay=[falls[i][0] for i in range(len(jacks))], damper_delay=[falls[i][1] for i in range(len(jacks))],
            damper_resistance=[d.resistance for d in dampers], damper_absorption=[d.absorption for d in dampers]))}


def _hand(hand):
    return under("hand", dict(fingers=padded(hand.fingers, EMPTY), barre=hand.barre, share=reals(hand.share), thumb=padded(hand.thumb, EMPTY),
                              thumb_from=hand.thumb_from))


def _plucked(p):
    """How the instrument is plucked: `Plucked` without its strings."""
    out = dict(tuning=p.tuning, force=reals(p.force), place=reals(p.from_bridge), profile=table(p.profile, PROFILE), angle=reals(p.angle),
               damping=reals(p.damping),
               fretted=p.by == "fret", reach=p.reach, top_reach=p.top_reach, slapped=p.technique == "slap", **_hand(p.hand))
    return under("pluck", out)


def _circuit(kit):
    """Pickups and electronics: the values, and the circuit solved for the rate of the strings with its controls as they are."""
    e = kit.parts["plucked"].electric
    made = kit.electronics()
    c = made.circuit
    return under("circuit", dict(
        pickups="\n".join(k.name for k in e.pickups), coil=table(e.pickups, COIL), **{name: reals(getattr(c, name)) for name in KNOBS},
        selected=c.selected, levels=reals(c.fixed_level), positions="\n".join(e.positions), position_selected=np.array(list(e.positions.values()), bool),
        state=made.ad, input_before=made.b0, input_now=made.b1))


def _board(bank):
    """`BoardBank`: a grid for each string and range of stops, and the fingerboard."""
    e = bank.plucked.electric
    b, count, sets = e.board, len(bank.plucked.strings), 1 + max(k for _, k in bank.grids)
    out = dict(fs=bank.fs, axes=2, reach=bank.reach, cents=bank.cents, first_stop=[0, *(1 + STEP * k for k in range(sets - 1))], stops_per_set=STEP,
               name="\n".join(s.id for s in bank.plucked.strings),
               physics=table(bank.plucked.strings, PHYSICS), keep=np.exp(-2 * np.pi * RELAXATIONS / bank.fs), hardness=reals(b.hardness), friction=reals(b.friction),
               fret_hardness=reals(b.fret_hardness), fret_height=reals(b.fret_height if bank.fretted else 0.0))
    for (i, k), g in bank.grids.items():
        out |= under(f"{i}/grid/{k}", dict(cells=g["n"], **{name: g[name] for name in ("tension", "stiffness", "air", "inner", "share", "cents", "lengths")}))
    for i in range(count):
        s, g = bank.plucked.strings[i], bank.grids[i, 0]
        full = max(s.length, np.interp(0.0, g["cents"], g["lengths"]))
        cv, cq, cf, ports = bank.bodies[i]
        places, shares, laws = bank.coils[i]
        out |= under(str(i), {"board": reals([full, b.end, b.nut, b.bridge_height(full), b.relief]), "frets": np.array(b.frets(full) if bank.fretted else [], float),
                              "body/cv": cv, "body/cq": cq, "body/cf": cf, "body/ports": ports, "read_place": places, "read_share": shares,
                              "read_pickup": np.array([k for k, _ in laws], np.int64), "read_law": np.array([law for _, law in laws], float).reshape(-1, 5)})
    return under("board", out)


def _bowed(style):
    p = style.player
    return under("stroke", dict(
        tuning=p.open, force=reals(p.force), place=np.broadcast_to(np.asarray(p.distance, float), (len(p.open),)), longest=reals(style.stroke),
        landing=reals(() if p.landing is None else p.landing), least_attack=reals(p.least_attack), grip=reals(p.grip), vibrato_habit=table([p.vibrato_habit], HABIT)[0],
        **{name: reals(getattr(p, name)) for name in STROKE}, reach=p.reach, top_reach=p.top_reach, **_hand(style.hand)))


def _resamplers(fs):
    out = {}
    for host in HOSTS:
        r = Resampler(1, fs, host)
        out |= under(str(host), dict(up=r.up, down=r.down, delay=r.delay, **({} if r.same else {"bank": r.bank})))
    return under("resample", out)


def entries(kit, instrument, strings, body):
    """{name: value} of the whole file, for a kit made from these presets."""
    parts = kit.parts
    out = {"id": instrument["id"], "name": instrument["name"], "program": __version__, "engine": rig.engine_version(rig.family(instrument)), "kind": kit.kind,
           "preset": json.dumps({**instrument, "embedded": [*strings.values(), body]}, ensure_ascii=False, allow_nan=False),
           "fs": reals(kit.fs), "gain": reals(kit.gain), "lowest": kit.lowest, "highest": kit.highest, "channels": 2 if kit.stereo else 1,
           "articulations": "\n".join(kit.articulations), "controls": "\n".join(kit.controls), "pressure_factor": AIR_DENSITY / (2 * np.pi),
           "pluck_reference_force": F_REF}
    out |= _resamplers(kit.fs)
    if kit.kind == "piano":
        return out | _piano(parts["piano"])
    if kit.kind == "harpsichord":
        return out | _harpsichord(parts["harpsichord"])
    out |= _plucked(parts["plucked"])
    if kit.kind == "bowed":
        muted = instruments.build(instrument, strings, muted_body(body)).bowed.player.body
        return out | _bank(parts["bank"]) | under("pizzicato", _bank(parts["pizzicato"])) | _bowed(parts["style"]) | _muted(kit, muted)
    out |= _board(parts["bank"]) if kit.kind == "board" else _bank(parts["bank"])
    return out | (_circuit(kit) if parts["plucked"].electric else {})


def export(path, instrument, strings, body, work=map, told=lambda text: None, kit=None):
    """Write the file of a preset; returns its size in bytes. kit: the prepared instrument, if the caller has it."""
    kit = kit or rig.load(instrument, strings, body, work, told)
    told("writing the file")
    return write(path, entries(kit, instrument, strings, body))


__all__ = ["entries", "export"]
