"""Body presets: `.body.json`. Four kinds: bowed, guitar, solid and soundboard.

Low modes are entered, often after measurements; the others are computed from the size and the wood of
the plates. A computed mode that is changed by hand goes to `edited_modes`: it keeps its values when
the rest of the body is computed again.
"""
from __future__ import annotations

from dataclasses import replace

from ..resonators import harpsichord_board as hb
from ..resonators import modal_body as mb
from .fields import Field, PresetError, check_fields, check_value, get

KINDS = ("bowed", "guitar", "solid", "soundboard")
KIND_NAMES = {"bowed": "Violin family", "guitar": "Flat-top guitar", "solid": "Solid body and neck",
              "soundboard": "Soundboard"}
# Orthotropic plate constants of `modal_body`, Pa, and kg/m^3.
WOODS = {"spruce": mb.SPRUCE, "maple": mb.MAPLE}
PLATES = ("top", "back")

FREQUENCY = Field(("frequency_hz",), "Frequency", "Hz", 10.0, 20000.0, log=True)
QUALITY = Field(("q",), "Q", "", 1.0, 1000.0, log=True, help="Higher rings longer.")
MASS = Field(("mass_kg",), "Modal mass", "g", 1e-4, 100.0, 1e3, log=True, help="Lighter is louder and pulls the strings more.")


def _signed(key, label, unit="", size=10.0, scale=1.0, help=""):
    return Field((key,), label, unit, -size, size, scale, help=help)


RADIATION = _signed("radiation_m2", "Radiation", "cm²", 10.0, 1e4, "Sound made by the mode. The sign sets how it adds to its neighbours.")
# Columns of the mode tables: entered modes, then computed ones. Same order as the tuples of `modal_body`.
ENTERED = {
    "bowed": (FREQUENCY, QUALITY, MASS, _signed("bass_foot", "Bass foot", "%", 5.0, 100.0, "Motion under the bass foot of the bridge."),
              _signed("treble_foot", "Treble foot", "%", 5.0, 100.0), RADIATION),
    "guitar": (FREQUENCY, QUALITY, Field(("peak_mobility_s_per_kg",), "Peak mobility", "s/kg", 1e-5, 10.0, log=True,
                                         help="Motion of the bridge at the resonance."),
               Field(("radiation_m2",), "Radiation", "cm²", -10.0, 10.0, 1e4, optional=True,
                     help="Empty for the air mode: it then balances the others at low frequencies."),
               Field(("rocks",), "Rocks the bridge", kind="flag")),
    "solid": (FREQUENCY, QUALITY),
    "soundboard": (),
}
COMPUTED = {
    "bowed": (*ENTERED["bowed"], _signed("radiation_late_m2", "Late radiation", "cm²", 10.0, 1e4, "Part that sounds a quarter period late.")),
    "guitar": (FREQUENCY, QUALITY, MASS, _signed("lift", "Lift", "%", 5.0, 100.0, "Up and down motion of the bridge."),
               _signed("turn_per_m", "Rocking", "1/m", 1000.0), RADIATION),
    "solid": (),
    "soundboard": (FREQUENCY, QUALITY, MASS, Field(("radiation_m2",), "Radiation", "cm²", 0.0, 100.0, 1e4)),
}


def _curve_points(p, key, value, low, high):
    """((Hz, value), ...) of a curve, checked."""
    points = get(p, (key,))
    if not isinstance(points, list) or len(points) < 2:
        raise PresetError(f"{key}: at least two points are needed")
    x, y = Field((), f"{key} frequency", "Hz", 0.0, 1e5), Field((), f"{key} {value}", "", low, high)
    out = []
    for point in points:
        if not isinstance(point, list) or len(point) != 2:
            raise PresetError(f"{key}: each point is [Hz, {value}]")
        out.append((check_value(x, point[0]), check_value(y, point[1])))
    if any(a[0] >= b[0] for a, b in zip(out, out[1:])):
        raise PresetError(f"{key}: frequencies must increase")
    return tuple(out)


def _plate_fields(name, title):
    return (title, (
        Field((name, "thickness_m"), "Thickness", "mm", 5e-4, 0.03, 1e3),
        Field((name, "density_kg_per_m3"), "Density", "kg/m³", 100.0, 1500.0),
        Field((name, "stiffness_along_pa"), "Stiffness along the grain", "MPa", 1e6, 1e10, 1e-6, log=True),
        Field((name, "stiffness_across_pa"), "Stiffness across", "MPa", 1e6, 1e10, 1e-6, log=True),
        Field((name, "stiffness_poisson_pa"), "Poisson coupling", "MPa", 0.0, 1e10, 1e-6),
        Field((name, "stiffness_twist_pa"), "Twisting stiffness", "MPa", 1e6, 1e10, 1e-6, log=True)))


GROUPS = {
    "bowed": (
        ("Size", (Field(("length_m",), "Plate length", "mm", 0.1, 3.0, 1e3, help="Effective plate, along the grain. Moves the computed modes."),
                  Field(("width_m",), "Plate width", "mm", 0.05, 2.0, 1e3))),
        _plate_fields("top", "Top plate"), _plate_fields("back", "Back plate"),
        ("Bridge", (
            Field(("bridge", "mass_kg"), "Mass", "g", 1e-4, 1.0, 1e3, log=True),
            Field(("bridge", "rocking_stiffness_n_m"), "Rocking stiffness", "N m/rad", 1.0, 1e7, log=True),
            Field(("bridge", "bouncing_stiffness_n_per_m"), "Bouncing stiffness", "MN/m", 1e3, 1e10, 1e-6, log=True),
            Field(("bridge", "mute_kg"), "Mute", "g", 0.0, 0.5, 1e3, help="Mass clamped on top of the bridge."),
            Field(("bridge", "waist_m"), "Waist to strings", "mm", 1e-3, 0.5, 1e3),
            Field(("bridge", "rocking_q"), "Rocking Q", "", 0.5, 200.0), Field(("bridge", "bouncing_q"), "Bouncing Q", "", 0.5, 200.0),
            Field(("bridge", "slope_share"), "Bouncing under the bow", "%", 0.0, 1.0, 100.0, optional=True,
                  help="Share of the bouncing that a bow reaches on the outer strings, where the bridge slopes. 100 % when empty."))),
        ("Strings on the bridge", (
            Field(("string_height_m",), "Height above the feet", "mm", 5e-3, 0.5, 1e3),
            Field(("string_span_m",), "Lowest to highest string", "mm", 0.0, 0.3, 1e3),
            Field(("arch_radius_m",), "Radius of the arch", "mm", 0.01, 5.0, 1e3))),
        ("Feet of the bridge", (
            Field(("feet", "along_m"), "Place along", "mm", 0.0, 3.0, 1e3), Field(("feet", "bass_m"), "Bass foot across", "mm", 0.0, 2.0, 1e3),
            Field(("feet", "treble_m"), "Treble foot across", "mm", 0.0, 2.0, 1e3),
            Field(("bass_bar_share",), "Motion left by the bass bar", "%", 0.0, 1.0, 100.0),
            Field(("post_share",), "Motion left by the soundpost", "%", 0.0, 1.0, 100.0))),
        ("Computed modes", (
            Field(("plate_from_hz",), "From", "Hz", 50.0, 5000.0), Field(("max_frequency_hz",), "Up to", "Hz", 500.0, 16000.0),
            Field(("air_to_hz",), "A few more up to", "Hz", 500.0, 20000.0, optional=True, help="Sparse modes for the highest frequencies."),
            Field(("damping_from_hz",), "Q is 32 at", "Hz", 20.0, 5000.0),
            Field(("loss_factor_per_khz",), "Loss added per kHz", "%", 0.0, 0.1, 100.0, optional=True, help="Damps the high modes. Without it they ring like metal.")))),
    "guitar": (
        ("Size", (Field(("length_m",), "Plate length", "mm", 0.05, 2.0, 1e3, help="Effective plate, along the grain. Moves the computed modes."),
                  Field(("width_m",), "Plate width", "mm", 0.05, 2.0, 1e3))),
        ("Wood and braces", (
            Field(("stiffness_along_n_m",), "Stiffness along the grain", "N m", 0.5, 1000.0, log=True),
            Field(("stiffness_across_n_m",), "Stiffness across", "N m", 0.5, 1000.0, log=True),
            Field(("stiffness_mixed_n_m",), "Mixed stiffness", "N m", 0.0, 1000.0),
            Field(("surface_mass_kg_per_m2",), "Mass per area", "kg/m²", 0.3, 20.0, log=True),
            Field(("edge_fixity",), "Fixity of the edges", "%", 0.0, 0.5, 200.0, help="0 % supported, 100 % clamped."),
            Field(("loss_factor",), "Loss factor", "%", 1e-3, 0.5, 100.0), Field(("loss_factor_per_khz",), "Loss added per kHz", "%", 0.0, 0.1, 100.0))),
        ("Bridge", (
            Field(("bridge", "mass_kg"), "Mass", "g", 0.0, 0.3, 1e3), Field(("bridge", "gyration_m"), "Radius of gyration", "mm", 0.0, 0.2, 1e3),
            Field(("bridge", "along"), "Place along", "%", 0.02, 0.98, 100.0), Field(("bridge", "across"), "Place across", "%", 0.02, 0.98, 100.0),
            Field(("bridge", "offset_m"), "Shift across", "mm", -0.1, 0.1, 1e3),
            Field(("bridge", "motion_share"), "Motion left by the braces", "%", 0.01, 1.0, 100.0))),
        ("Strings on the bridge", (
            Field(("string_height_m",), "Height above the plate", "mm", 0.0, 0.1, 1e3), Field(("string_spacing_m",), "Spacing", "mm", 0.0, 0.05, 1e3))),
        ("Computed modes", (Field(("plate_from_hz",), "From", "Hz", 50.0, 5000.0), Field(("max_frequency_hz",), "Up to", "Hz", 500.0, 16000.0)))),
    "solid": (
        ("Beam of the neck and body", (
            Field(("length_m",), "Length", "m", 0.3, 3.0, help="Sets where the neck moves, so which notes are dead."),
            Field(("conductance_s_per_kg",), "Highest conductance", "s/kg", 1e-5, 1.0, log=True, help="Higher takes more energy from the strings."),
            Field(("bridge_share",), "Bridge against neck", "%", 0.0, 1.0, 100.0), Field(("side_share",), "Motion along the plate", "%", 0.0, 1.0, 100.0))),),
    "soundboard": (
        ("Board", (Field(("width_m",), "Width", "m", 0.4, 3.0, help="Moves the computed modes; the bridges keep their relative place."),
                   Field(("length_m",), "Length", "m", 0.4, 4.0),
                   Field(("wave_m2_per_s",), "Stiffness to mass", "m²/s", 1.0, 200.0, log=True, help="Square root of the bending stiffness over the mass per area.")),),
        ("Microphones", tuple(Field(("microphones_m", i, j), f"{side} {axis}", "m", -5.0 if j < 2 else 0.02, 5.0)
                              for i, side in enumerate(("Left", "Right")) for j, axis in enumerate(("across", "along", "height"))))),
}
CURVES = {"bowed": (("radiation_trim", "dB", -60.0, 60.0),), "guitar": (("radiation_trim", "dB", -60.0, 60.0),), "solid": (),
          "soundboard": (("mobility", "s/kg", 1e-7, 1.0), ("loss", "loss factor", 1e-4, 1.0), ("radiation_trim", "dB", -100.0, 60.0))}


def kind_of(doc):
    kind = get(doc, ("parameters", "kind"))
    if kind not in KINDS:
        raise PresetError(f"unknown kind of body: {kind}")
    return kind


def fields(doc):
    """[(title, fields)] of a body preset."""
    return GROUPS[kind_of(doc)]


def mode_key(kind, mode):
    """Identity of a computed mode: its half waves, which stay when the size changes."""
    try:
        if kind == "bowed":
            return PLATES.index(mode["plate"]), mode["m"], mode["n"]
        if kind == "guitar":
            return mode["m"], mode["n"]
        return mode["area"], mode["m"], mode["n"]
    except (KeyError, ValueError) as error:
        raise PresetError(f"an edited mode does not say which one it is: {error}") from error


def key_fields(kind, key):
    """The same, as written in the file."""
    if kind == "bowed":
        return {"plate": PLATES[key[0]], "m": key[1], "n": key[2]}
    if kind == "guitar":
        return {"m": key[0], "n": key[1]}
    return {"area": key[0], "m": key[1], "n": key[2]}


def _entered(kind, p):
    columns = ENTERED[kind]
    out = []
    for i, mode in enumerate(p.get("modes", ())):
        try:
            check_fields(columns, mode)
        except PresetError as error:
            raise PresetError(f"mode {i + 1}, {error}") from None
        values = tuple(mode.get(c.path[0]) for c in columns)
        out.append(tuple(int(v) if isinstance(v, bool) else v for v in values))
    return tuple(out)


def _edits(kind, p):
    out = {}
    for mode in p.get("edited_modes", ()):
        check_fields(COMPUTED[kind], mode)
        out[mode_key(kind, mode)] = tuple(float(mode[c.path[0]]) for c in COMPUTED[kind])
    return tuple(out.items())


def spec_of(doc):
    """The specification of the body for `modal_body`: BowedBody, GuitarBody, SolidBody, Soundboard or HarpsichordBoard."""
    try:
        kind, p = kind_of(doc), doc["parameters"]
        for _, group in fields(doc):
            check_fields(group, p)
        curves = {c[0]: _curve_points(p, *c) for c in CURVES[kind] if kind != "guitar" or c[0] in p}       # a guitar may have none
        modes, edits = _entered(kind, p), _edits(kind, p)
        return {"bowed": _bowed, "guitar": _guitar, "solid": _solid, "soundboard": _soundboard}[kind](p, modes, edits, curves)
    except (KeyError, TypeError, AttributeError) as error:
        raise PresetError(f"this body is not complete: {error}") from error


def _bowed(p, modes, edits, curves):
    b, feet = p["bridge"], p["feet"]
    if not modes:
        raise PresetError("this body needs at least one entered mode")
    if not (0 < feet["along_m"] < p["length_m"] and 0 < feet["bass_m"] < feet["treble_m"] < p["width_m"]):
        raise PresetError("the feet of the bridge must stand on the plate, the bass foot first")
    if p["string_span_m"] > 1.8 * p["arch_radius_m"]:
        raise PresetError("the strings are too far apart for this arch")
    bridge = mb.Bridge(b["mass_kg"], b["rocking_stiffness_n_m"], b["bouncing_stiffness_n_per_m"], b["waist_m"],
                       b["rocking_q"], b["bouncing_q"], b["mute_kg"],
                       slope_share=1.0 if b.get("slope_share") is None else b["slope_share"])
    plates = tuple((q["thickness_m"], q["density_kg_per_m3"],
                    (q["stiffness_along_pa"], q["stiffness_poisson_pa"], q["stiffness_across_pa"], q["stiffness_twist_pa"]),
                    name == "top") for name, q in ((name, p[name]) for name in PLATES))
    return mb.BowedBody(
        length=p["length_m"], width=p["width_m"],
        feet=((feet["along_m"], feet["bass_m"]), (feet["along_m"], feet["treble_m"])),
        string_height=p["string_height_m"], string_span=p["string_span_m"], arch=p["arch_radius_m"], bridge=bridge,
        signature=modes, plates=plates, plate_from=p["plate_from_hz"], damping_from=p["damping_from_hz"],
        radiation_trim=curves["radiation_trim"], bar=p["bass_bar_share"], post=p["post_share"],
        max_freq=p["max_frequency_hz"], edits=edits, air_to=p.get("air_to_hz") or 0.0,
        high_loss=p.get("loss_factor_per_khz") or 0.0)


def _guitar(p, modes, edits, curves):
    b = p["bridge"]
    if not modes:
        raise PresetError("this body needs at least one entered mode")
    if sum(m[3] is None for m in modes) > 1:
        raise PresetError("only one mode, the air mode, can have an empty radiation")
    return mb.GuitarBody(
        modes=modes, length=p["length_m"], width=p["width_m"],
        stiffness=(p["stiffness_along_n_m"], p["stiffness_across_n_m"], p["stiffness_mixed_n_m"]),
        surface_mass=p["surface_mass_kg_per_m2"], clamp=p["edge_fixity"], bridge_place=(b["along"], b["across"]),
        bridge_offset=b["offset_m"], bridge_mass=b["mass_kg"], bridge_radius=b["gyration_m"], share=b["motion_share"],
        string_height=p["string_height_m"], string_spacing=p["string_spacing_m"],
        loss=(p["loss_factor"], p["loss_factor_per_khz"]), plate_from=p["plate_from_hz"], max_freq=p["max_frequency_hz"],
        edits=edits, radiation_trim=curves.get("radiation_trim", ()))


def _solid(p, modes, edits, curves):
    if not modes:
        raise PresetError("this body needs at least one mode")
    return mb.SolidBody(modes, p["conductance_s_per_kg"], p["length_m"], p["bridge_share"], p["side_share"])


LAYOUTS = {"piano": mb.Soundboard, "harpsichord": hb.HarpsichordBoard}      # whose bridges are on a soundboard


def layout_of(doc):
    """The keyboard instrument that a soundboard is made for. A file that does not say is for a piano."""
    layout = get(doc, ("parameters", "layout"), "piano")
    if layout not in LAYOUTS:
        raise PresetError(f"unknown soundboard: {layout}")
    return layout


def _soundboard(p, modes, edits, curves):
    return LAYOUTS[layout_of({"parameters": p})](p["width_m"], p["length_m"], p["wave_m2_per_s"], curves["mobility"], curves["loss"],
                         curves["radiation_trim"], tuple(map(tuple, p["microphones_m"])), edits=edits)


def build(doc, strings=4):
    """`ModalBody` under `strings` strings (a count; for a solid body, their lengths; for a soundboard, their keys)."""
    spec = spec_of(doc)
    try:
        if isinstance(spec, mb.BowedBody):
            return mb.bowed_body(spec, strings)
        if isinstance(spec, mb.GuitarBody):
            return mb.guitar_body(spec, strings)
        if isinstance(spec, mb.SolidBody):
            return mb.solid_body(spec, strings)
        return hb.board_body(spec, strings)
    except (ValueError, ArithmeticError, IndexError) as error:       # such as a plate with no mode in range
        raise PresetError(f"this body cannot be computed: {error}") from error


def computed_modes(doc):
    """[(key, values, edited)] of the computed modes, lowest first, without the bridge and the strings.

    values follow COMPUTED[kind].
    """
    spec = spec_of(doc)
    if isinstance(spec, mb.SolidBody):
        return []
    if isinstance(spec, mb.BowedBody):
        keys, rows = mb.bowed_plate_modes(replace(spec, signature=()))
    elif isinstance(spec, mb.GuitarBody):
        keys, rows = mb.guitar_plate_modes(spec)
    else:
        keys, rows = hb.board_modes(spec)
    edited = {k for k, _ in spec.edits}
    return sorted(((k, tuple(float(x) for x in row), k in edited) for k, row in zip(keys, rows)), key=lambda m: m[1][0])


def edit_mode(doc, key, values):
    """Give a computed mode values of its own, in place."""
    kind, p = kind_of(doc), doc["parameters"]
    mode = {**key_fields(kind, key), **{c.path[0]: float(v) for c, v in zip(COMPUTED[kind], values)}}
    check_fields(COMPUTED[kind], mode)
    release_mode(doc, key)
    p.setdefault("edited_modes", []).append(mode)


def release_mode(doc, key):
    """Back to the computed values, in place."""
    kind, p = kind_of(doc), doc["parameters"]
    p["edited_modes"] = [m for m in p.get("edited_modes", ()) if mode_key(kind, m) != tuple(key)]


def resize(doc, path, value):
    """Change the length or width of the plate, in place. The bridge of a bowed instrument keeps its place
    on the plate and the distance between its feet."""
    p = doc["parameters"]
    old, p[path[0]] = p[path[0]], value
    if kind_of(doc) == "bowed":
        feet, ratio = p["feet"], value / old
        if path[0] == "length_m":
            feet["along_m"] *= ratio
        else:
            move = 0.5 * (feet["bass_m"] + feet["treble_m"]) * (ratio - 1)
            feet["bass_m"] += move
            feet["treble_m"] += move
