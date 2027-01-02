"""Write the body, instrument, microphone and ensemble presets of the library from the reference definitions in the code.

Usage: python python/tools/build_presets.py [OUTPUT_DIR]     (default: presets/)
The definitions, with their sources, stay in `resonators/modal_body.py`, `electric/instruments.py`, and in the
players of these tools. tests/test_presets.py checks that the files give back the same objects.
"""
from __future__ import annotations

import sys
from pathlib import Path

from play_midi import STYLES
from pluck_midi import INSTRUMENTS

from vibestrings.exciters.bow import Bow
from vibestrings.instruments.grand_piano import PianoSettings
from vibestrings.instruments.harpsichord import HarpsichordSettings
from vibestrings.ensemble.layout import seats
from vibestrings.presets import bodies, ensembles, instruments, microphones
from vibestrings.presets.library import FACTORY, FOLDERS, text_of, write
from vibestrings.resonators import harpsichord_board as hb
from vibestrings.resonators import modal_body as mb

BODIES = {
    "violin": ("Violin", mb.VIOLIN, "Signature frequencies: Bissinger 2008, averages. Plates and bridge: Woodhouse 2005. Masses and damping follow the bridge mobility of three violins; participations assumed; radiation set on recorded notes (TinySOL, CC BY 4.0; University of Iowa)"),
    "viola": ("Viola", mb.VIOLA, "Main resonances: Johannsson. The rest is the violin enlarged or assumed; modes and radiation set on recorded notes (TinySOL, CC BY 4.0; University of Iowa)"),
    "cello": ("Cello", mb.CELLO, "Mode frequencies: Bynum and Rossing, Zhang and Woodhouse. Bridge: Zhang and Woodhouse. Main mode: Fleischer 2010. Other values assumed; radiation set on recorded notes of several cellos (TinySOL, Good-sounds and MUSERC, CC BY 4.0; University of Iowa)"),
    "contrabass": ("Double bass", mb.CONTRABASS, "Modes: Askenfelt 1982, Brown 2004, then set on recorded notes with the radiation (TinySOL, CC BY 4.0; University of Iowa). Other values assumed"),
    "classical_guitar": ("Classical guitar", mb.GUITAR_BODY, "Low modes: medians of about 40 guitars (Mores 2021). Plate assumed, checked against the band averages of the same guitars"),
    "folk_guitar": ("Folk guitar", mb.FOLK_GUITAR_BODY, "Mode frequencies: Russell, one large flat-top guitar. Main peak after Gore; other values assumed"),
    "solid_guitar": ("Solid guitar", mb.SOLID["guitar"], "Frequencies after Fleischer 2001, rounded; last mode, size and Q assumed. Bridge: Pate et al."),
    "solid_bass": ("Solid bass", mb.SOLID["bass"], "Frequencies after Fleischer 1999, rounded; last mode, size and Q assumed. Bridge: Pate et al."),
    "grand_piano": ("Grand piano soundboard", mb.Soundboard(), "Mode density and loss: Ege, Boutillon and Rebillat. Bridge: Chabassier, Chaigne and Joly. Mobility and balance set on recorded notes of a Yamaha C5 (CC BY 3.0). Place of the microphones assumed"),
    "harpsichord": ("Harpsichord soundboard", hb.HarpsichordBoard(), "Mode density: Fletcher and Beebe. Mobility and balance set on the analysis of recorded notes of a French double harpsichord (VCSL, CC0). Size, bridges, loss and place of the microphones assumed"),
}
SOUNDS = {      # id: name, name in the tools, body, provenance
    "violin": ("Violin", "violin", "violin", "Bowing and plucking set by ear and by measurement on this model"),
    "viola": ("Viola", "viola", "viola", "Bowing and plucking set by ear and by measurement on this model"),
    "cello": ("Cello", "cello", "cello", "Bowing and plucking set by ear and by measurement on this model"),
    "contrabass": ("Double bass", "bass", "contrabass", "Bowing and plucking set by ear and by measurement on this model"),
    "classical_guitar": ("Classical guitar", "guitar", "classical_guitar", "Gestures assumed"),
    "folk_guitar": ("Folk guitar", "folk", "folk_guitar", "Gestures assumed"),
    "electric_single_coils": ("Electric guitar, single coils", "single-coils", "solid_guitar", "Flux law: Novak et al. 2018. Places of the coils: usual ones; other values assumed, docs/ALGORITHMS.md"),
    "electric_humbuckers": ("Electric guitar, humbuckers", "humbuckers", "solid_guitar", "Flux law: Novak et al. 2018. Places of the coils: usual ones; other values assumed, docs/ALGORITHMS.md"),
    "split_coil_bass": ("Electric bass, split coil", "split-bass", "solid_bass", "Flux law: Novak et al. 2018. Places of the coils: measured instruments; other values assumed, docs/ALGORITHMS.md"),
    "two_coil_bass": ("Electric bass, two coils", "two-coil-bass", "solid_bass", "Flux law: Novak et al. 2018. Places of the coils: measured instruments; other values assumed, docs/ALGORITHMS.md"),
    "slap_bass": ("Electric bass, slap", "slap-bass", "solid_bass", "Flux law: Novak et al. 2018. Places of the coils: measured instruments; frets: a usual setting; gestures and other values assumed, docs/ALGORITHMS.md"),
    "fretless_bass": ("Electric bass, fretless", "fretless-bass", "solid_bass", "Flux law: Novak et al. 2018. Places of the coils: measured instruments; fingerboard: a usual low setting; other values assumed, docs/ALGORITHMS.md"),
}


BASSES = {"section": "cello", "semitones": -12}
# Sections: name, instrument, level in dB, sector in degrees, first row in m, doubled section. With the levels,
# the instruments at velocity 90 differ by the sound power of ISO 23591 at forte: violin 89, viola 87, cello 90, double bass 92 dB.
ORCHESTRA = {
    "violin_1": ("First violins", "violin", 0.0, (-90, -50), 2.4, None),
    "violin_2": ("Second violins", "violin", 0.0, (-50, -12), 2.4, None),
    "viola": ("Violas", "viola", -11.5, (-12, 28), 2.4, None),
    "cello": ("Cellos", "cello", -5.0, (28, 85), 2.4, None),
    "bass": ("Double basses", "contrabass", -8.5, (40, 85), 5.6, BASSES),
}
CHAMBER = {
    "violin_1": ("Violin 1", "violin", 0.0, (-90, -60), 1.4, None),
    "violin_2": ("Violin 2", "violin", 0.0, (-45, -15), 1.4, None),
    "viola": ("Viola", "viola", -11.5, (15, 45), 1.4, None),
    "cello": ("Cello", "cello", -5.0, (60, 90), 1.4, None),
}
HALL, SMALL = ("concert_hall", (9.55, 9.0), "hall_ortf"), ("chamber_hall", (6.15, 4.5), "chamber_ortf")
MICROPHONES = { # id: name, array, place (right of the conductor, behind, above the floor), tilt
    "chamber_ortf": ("Chamber, ORTF", "ORTF", (0.0, 2.8, 1.8), 0.0),
    "hall_ortf": ("Hall, ORTF", "ORTF", (0.0, 3.0, 3.0), 0.0),
    "hall_ab": ("Hall, AB", "AB", (0.0, 3.0, 3.0), 0.0),
    "hall_xy": ("Hall, XY", "XY", (0.0, 2.0, 3.0), -15.0),
    "hall_nos": ("Hall, NOS", "NOS", (0.0, 3.0, 3.0), 0.0),
    "hall_blumlein": ("Hall, Blumlein", "Blumlein", (0.0, 2.5, 3.0), 0.0),
    "hall_mid_side": ("Hall, Mid-Side", "Mid-Side", (0.0, 2.5, 3.0), 0.0),
    "hall_decca": ("Hall, Decca tree", "Decca tree", (0.0, 0.8, 3.3), 0.0),
    "hall_decca_spots": ("Hall, Decca tree and a spot on each section", "Decca tree", (0.0, 0.8, 3.3), 0.0),
}
ENSEMBLES = {   # id: name, sections, players, (room, conductor, microphones), synchronization
    "solo_violin": ("Solo violin", {"violin_1": CHAMBER["violin_1"][:3] + ((-15, 15), 1.4, None)}, (1,), SMALL, 0.0),
    "duo": ("Duo, violin and cello", {k: CHAMBER[k] for k in ("violin_1", "cello")}, (1, 1), SMALL, 0.0),
    "string_quartet": ("String quartet", CHAMBER, (1, 1, 1, 1), SMALL, 0.0),
    "chamber_orchestra": ("Chamber orchestra, 24 strings", ORCHESTRA, (8, 6, 4, 4, 2), HALL, 0.4),
    "symphonic_strings": ("Symphonic strings, 46 players", ORCHESTRA, (16, 10, 10, 6, 4), HALL, 0.4),
}


def envelope(type_, id_, name, provenance, parameters, **more):
    return {"schema_version": 1, "type": type_, "id": id_, "name": name, "description": "",
            "provenance": provenance, **more, "parameters": parameters}


def pairs(points):
    return [[a, b] for a, b in points]


def modes(kind, rows):
    out = []
    for row in rows:
        mode = {c.path[0]: v for c, v in zip(bodies.ENTERED[kind], row)}
        if "rocks" in mode:
            mode["rocks"] = bool(mode["rocks"])
        out.append(mode)
    return out


def body_parameters(s):
    if isinstance(s, mb.BowedBody):
        b, ((along, bass), (_, treble)) = s.bridge, s.feet
        plates = {name: dict(thickness_m=t, density_kg_per_m3=d, stiffness_along_pa=m[0], stiffness_across_pa=m[2],
                             stiffness_poisson_pa=m[1], stiffness_twist_pa=m[3])
                  for name, (t, d, m, _) in zip(bodies.PLATES, s.plates)}
        return dict(kind="bowed", length_m=s.length, width_m=s.width, **plates,
                    bridge=dict(mass_kg=b.mass, rocking_stiffness_n_m=float(b.rocking_stiffness),
                                bouncing_stiffness_n_per_m=float(b.bouncing_stiffness), waist_m=b.waist,
                                rocking_q=b.rocking_q, bouncing_q=b.bouncing_q, mute_kg=b.mute,
                                **({"slope_share": b.slope_share} if b.slope_share != 1 else {})),
                    feet=dict(along_m=along, bass_m=bass, treble_m=treble), string_height_m=s.string_height,
                    string_span_m=s.string_span, arch_radius_m=s.arch, bass_bar_share=s.bar, post_share=s.post,
                    plate_from_hz=s.plate_from, damping_from_hz=s.damping_from, max_frequency_hz=s.max_freq,
                    **({"air_to_hz": s.air_to} if s.air_to else {}), **({"loss_factor_per_khz": s.high_loss} if s.high_loss else {}), radiation_trim=pairs(s.radiation_trim), modes=modes("bowed", s.signature), edited_modes=[])
    if isinstance(s, mb.GuitarBody):
        return dict(kind="guitar", length_m=s.length, width_m=s.width, stiffness_along_n_m=s.stiffness[0],
                    stiffness_across_n_m=s.stiffness[1], stiffness_mixed_n_m=s.stiffness[2],
                    surface_mass_kg_per_m2=s.surface_mass, edge_fixity=s.clamp, loss_factor=s.loss[0],
                    loss_factor_per_khz=s.loss[1],
                    bridge=dict(mass_kg=s.bridge_mass, gyration_m=s.bridge_radius, along=s.bridge_place[0],
                                across=s.bridge_place[1], offset_m=s.bridge_offset, motion_share=s.share),
                    string_height_m=s.string_height, string_spacing_m=s.string_spacing, plate_from_hz=s.plate_from,
                    max_frequency_hz=s.max_freq, **({"radiation_trim": pairs(s.radiation_trim)} if s.radiation_trim else {}),
                    modes=modes("guitar", s.modes), edited_modes=[])
    if isinstance(s, mb.SolidBody):
        return dict(kind="solid", length_m=s.length, conductance_s_per_kg=s.conductance, bridge_share=s.bridge,
                    side_share=s.side, modes=modes("solid", s.modes))
    layout = {"layout": "harpsichord"} if isinstance(s, hb.HarpsichordBoard) else {}
    return dict(kind="soundboard", **layout, width_m=s.width, length_m=s.length, wave_m2_per_s=s.wave, mobility=pairs(s.mobility),
                loss=pairs(s.loss), radiation_trim=pairs(s.trim), microphones_m=[list(m) for m in s.microphones],
                edited_modes=[])


def _name(table, value):
    return next(k for k, v in table.items() if v == value)


def instrument_parameters(p, names, style):
    rows = [dict(string=name, open_note=note, detune_cents=0.0, pluck_force_n=force, pluck_with=_name(instruments.PROFILES, profile))
            for name, note, force, profile in zip(names, p.tuning, p.force, p.profile)]
    out = dict(kind="electric" if p.electric else "acoustic", strings=rows,
               left_hand=dict(stop=p.by, hand=_name(instruments.HANDS, p.hand)),
               pluck=dict(from_bridge_m=p.from_bridge, angle_rad=p.angle, damping_n_s_per_m=p.damping, chord_spread_s=p.spread,
                          ring_s=p.ring, reach_semitones=p.reach, top_reach_semitones=p.top_reach))
    if style:
        q = style.player
        distance = q.distance if isinstance(q.distance, tuple) else (q.distance,) * len(rows)
        for row, force, x in zip(rows, q.force, distance):
            row.update(bow_force_n=force, bow_to_bridge_m=x)
        for row, least in zip(rows, q.least_attack):
            if least:
                row["least_attack_s"] = least
        for row, grip in zip(rows, q.grip):
            if grip:
                row["grip"] = grip
        out["bow"] = dict(
            speed_m_per_s=q.speed, attack_s=q.attack, bite=q.bite, lift=q.lift, force_relief=q.high_relief, high_force=q.high_force,
            finger_loss=3.0, damping_n_s_per_m=q.damping, landing=list(q.landing) if q.landing else None, reach_semitones=q.reach,
            top_reach_semitones=q.top_reach, longest_stroke_s=style.stroke, broken_chord_s=style.roll, rehearsals=q.rehearsals,
            vibrato_cents=q.vibrato_cents, vibrato_rate_hz=q.vibrato_rate, vibrato_habit=_name(instruments.HABITS, q.vibrato_habit),
            vibrato_life=q.vibrato_life)
        if q.attack_growth:
            out["bow"]["attack_growth"] = q.attack_growth
        if q.hair_roughness != Bow.roughness:
            out["bow"]["hair_roughness"] = q.hair_roughness
    if p.electric:
        c, b = p.electric.circuit, p.electric.board
        if b:
            out["fingerboard"] = dict(action_m=b.action, relief_m=b.relief, nut_m=b.nut, end_m=b.end, hardness_n_per_m2=b.hardness,
                                      friction=b.friction)
            out["pluck"]["technique"] = p.technique
            if p.by == "fret":
                out["fingerboard"].update(fret_height_m=b.fret_height, fret_hardness_n_per_m=b.fret_hardness)
        out["pickups"] = [dict(
            name=k.name, coils_m=[list(x) if isinstance(x, tuple) else x for x in k.coils], distance_m=k.distance, side_m=k.side,
            aperture_m=k.aperture, polarity=k.polarity, resistance_ohm=k.resistance, inductance_h=k.inductance,
            capacitance_f=k.capacitance, eddy_ohm=k.eddy,
            flux=dict(strength=k.field.strength, length_m=k.field.length, radius_m=k.field.radius)) for k in p.electric.pickups]
        out["circuit"] = dict(
            position=_name(p.electric.positions, c.selected), positions={k: list(v) for k, v in p.electric.positions.items()},
            volume=c.volume, tone=c.tone, volume_pot_ohm=c.volume_pot, tone_pot_ohm=c.tone_pot, tone_capacitor_f=c.tone_capacitor,
            blend_pot_ohm=c.blend_pot, levels=list(c.levels), cable_f=c.cable, amplifier_ohm=c.amplifier)
    return out


def ensemble_parameters(sections, players, scene, together):
    rows = []
    for (id_, (name, instrument, level, (start, stop), first, doubles)), count in zip(sections.items(), players):
        rows.append(dict(id=id_, name=name, instrument=instrument, players=count, level_db=level,
                         seats=dict(from_deg=start, to_deg=stop, first_row_m=first, row_m=1.3, desk_m=1.8 if id_ == "bass" else 1.5,
                                    chair_m=0.9 if id_ == "bass" else 0.7, height_m=1.0)))
        if doubles:
            rows[-1]["doubles"] = doubles
        if count > 1:
            rows[-1]["musicians"] = [dict(player=1, profile="leader")]
    space, conductor, _ = scene
    return dict(room=dict(ensembles.room_values(space), conductor_m=list(conductor)),
                humanization=dict(amount=1.0, synchronization=together, seed=1), sections=rows)


def _add_spots(doc):
    """One over each section of the 46 players, on time with the tree."""
    name, *what = ENSEMBLES["symphonic_strings"]
    scene = ensembles.build(envelope("ensemble", "x", name, "", ensemble_parameters(*what)), None, microphones.build(doc))
    places = seats(scene)
    for s in scene.sections:
        doc["parameters"]["spots"].append(microphones.spot_over(s.name, places[s.id], scene.conductor))
    microphones.align(doc, [p for rows in places.values() for p in rows], scene.conductor)


def documents():
    """Every body, instrument, microphone and ensemble preset."""
    out = [envelope("body", k, name, source, body_parameters(spec)) for k, (name, spec, source) in BODIES.items()]
    for id_, (name, tool, body, source) in SOUNDS.items():
        p = INSTRUMENTS[tool]
        names = [s.id for s in p.strings]
        out.append(envelope("instrument", id_, name, source, instrument_parameters(p, names, STYLES.get(tool)),
                            references={"body": body}))
    s = PianoSettings()
    out.append(envelope(
        "instrument", "grand_piano", "Grand piano",
        "Strings and hammers interpolated from five keys of a Steinway D (Chabassier, Chaigne and Joly); decay and balance set on recorded notes of a Yamaha C5 (CC BY 3.0)",
        dict(kind="piano", piano=dict(a4_hz=s.a4, unison_cents=s.detune, felt_stiffness=s.felt, felt_damping_s_per_m=s.felt_damping,
                                      phantom_wound=s.axial_share[0], phantom_plain=s.axial_share[1], key_noise=s.noise)),
        references={"body": "grand_piano"}))
    s = HarpsichordSettings()
    out.append(envelope(
        "instrument", "harpsichord", "Harpsichord",
        "Strings after the Taskin of 1769 (Di Veroli). Force of the plectra: Pate et al. Decay, balance, noise and place of the lower jacks set on the analysis of recorded notes of a French double harpsichord (VCSL, CC0). Other values assumed, docs/ALGORITHMS.md",
        dict(kind="harpsichord", harpsichord=dict(registration=s.registration, a4_hz=s.a4, temperament=s.temperament, unison_cents=s.unison,
                                                  voicing=s.voicing, action_noise=s.noise)),
        references={"body": "harpsichord"}))
    for id_, (name, array, place, tilt) in MICROPHONES.items():
        out.append(envelope("microphones", id_, name, "Shape of the array: usual one. Place assumed", dict(array=microphones.new_array(array, place, 0.0, tilt), spots=[])))
        if id_.endswith("spots"):
            _add_spots(out[-1])
    for id_, (name, *what) in ENSEMBLES.items():
        out.append(envelope("ensemble", id_, name, "Numbers of players: the specification of VibeStrings, usual ones for the others. Seats and levels assumed", ensemble_parameters(*what),
                            references={"microphones": what[2][2]}))
    return out


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else FACTORY
    for doc in documents():
        write(root / FOLDERS[doc["type"]] / f"{doc['id']}.{doc['type']}.json", text_of(doc))
        print(doc["type"], doc["id"])


if __name__ == "__main__":
    main()
