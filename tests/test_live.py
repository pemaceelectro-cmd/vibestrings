"""Live playing: strings, hands, keyboards and engine, without a device nor a window."""
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from vibestrings.calibration.pitch import heard_cents, partial_frequency, period_cents
from vibestrings.dsp import string_kernel
from vibestrings.exciters.pluck import Pluck
from vibestrings.instruments.grand_piano import Piano, Press, hammer_speed
from vibestrings.instruments.harpsichord import Harpsichord
from vibestrings.instruments.simulator import PreparedStrings, StringSimulator
from vibestrings.live import rig, server
from vibestrings.live.bank import LiveStrings, Neck, StringBank
from vibestrings.live.boards import BoardBank, LiveBoardStrings
from vibestrings.live.engine import KNEE, Engine
from vibestrings.live.hand import FRESH, LiveHand
from vibestrings.live.keyboards import LiveHarpsichord, LivePiano
from vibestrings.live.midi import Input, Mapping, MidiError, Translator, usual_switches
from vibestrings.live.rate import Resampler
from vibestrings.live.strings import LiveBowed, LivePlucked
from vibestrings.live.sway import Sway
from vibestrings.performance import fingering, vibrato
from vibestrings.performance.one_note import by_ear, render_note
from vibestrings.presets.library import Library

FS = 48000


def hertz(note):
    return 440 * 2 ** ((note - 69) / 12)


def made(name):
    library = Library()
    return library.build(library.load("instrument", name))


def bands(x, fs, edges=(150, 300, 600, 1200, 2400, 4800, 9600)):
    power = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / fs)
    return np.array([10 * np.log10(power[(f >= a) & (f < b)].sum() + 1e-30) for a, b in zip(edges, edges[1:])])


@pytest.fixture(scope="module")
def guitar():
    """The three highest strings of the classical guitar, up to the fifth fret."""
    p = made("classical_guitar").plucked
    keep = slice(3, 6)
    body = replace(p.body, ports=p.body.ports[:, 6:12]) if hasattr(p.body, "ports") else p.body
    p = replace(p, strings=p.strings[keep], tuning=p.tuning[keep], force=p.force[keep], profile=p.profile[keep], body=body, reach=5, top_reach=5)
    return rig.Kit("plucked", FS, {"plucked": p, "bank": rig._plucked_bank(p, FS, map, lambda text: None)}, lowest=p.tuning[0],
                   highest=p.tuning[-1] + 5, articulations=LivePlucked.articulations, controls=LivePlucked.controls)


@pytest.fixture(scope="module")
def violin():
    """The violin in first position, with the correction of the finger."""
    m = made("violin")
    player = replace(m.bowed.player, reach=5, top_reach=5)
    p = replace(m.plucked, reach=5, top_reach=5)
    kit = rig.Kit("bowed", 96000, {
        "plucked": p, "style": replace(m.bowed, player=player), "pizzicato": rig._plucked_bank(p, FS * 2, map, lambda text: None),
        "bank": rig._bowed_bank(player, map, lambda text: None)}, lowest=55, highest=81, articulations=LiveBowed.articulations,
        controls=LiveBowed.controls)
    kit.gain = rig.LEVEL / rig._tune(kit, map, lambda text: None)
    return kit


# --- change of rate

@pytest.mark.parametrize("fs_in, fs_out", [(96000, 48000), (48000, 44100), (96000, 44100), (48000, 96000), (48000, 48000)])
def test_change_of_rate_keeps_a_sine_whatever_the_blocks(fs_in, fs_out):
    outs = []
    for sizes in ((512,), (64, 100, 37)):
        rate, at, out = Resampler(1, fs_in, fs_out), 0, []
        for k in range(40):
            n = sizes[k % len(sizes)]
            need = rate.need(n)
            out.append(rate.give(np.sin(2 * np.pi * 1000 * (at + np.arange(need)) / fs_in)[None], n)[0])
            at += need
        outs.append(np.concatenate(out))
    n = min(map(len, outs))
    np.testing.assert_allclose(outs[0][:n], outs[1][:n], atol=1e-12)
    x, skip = outs[0], 200
    goal = np.sin(2 * np.pi * 1000 * (np.arange(len(x)) / fs_out - rate.delay))
    assert np.max(np.abs(x[skip:] - goal[skip:])) < 1e-3
    assert rate.delay < 0.6e-3


def test_change_of_rate_removes_what_the_device_cannot_play():
    rate = Resampler(1, 96000, 48000)
    x = np.sin(2 * np.pi * 30000 * np.arange(rate.need(4096)) / 96000)
    assert np.max(np.abs(rate.give(x[None], 4096)[0, 200:])) < 1e-3


# --- strings ready for any note

def test_every_stop_is_in_tune(guitar):
    p, bank = guitar.parts["plucked"], guitar.parts["bank"]
    for i in range(3):
        for stop in range(6):
            strings = LiveStrings(bank)
            strings.jump(i, stop)
            strings.pluck(i, 0.5 * p.force[i], p.angle, p.profile[i])
            x = np.concatenate([strings.run(512)[0] for _ in range(56)])[4800:]
            f0 = hertz(p.tuning[i] + stop)
            # In tune by ear: on the mean of the first partials, as in the offline render.
            pitches = [1200 * np.log2(partial_frequency(x, FS, k * f0) / (k * f0)) for k in (1, 2, 3)]
            assert abs(np.mean(pitches)) < 6, (i, stop, pitches)


def test_live_pluck_sounds_like_the_slow_pull_but_at_once(guitar):
    p, i = guitar.parts["plucked"], 1
    strings = LiveStrings(guitar.parts["bank"])
    strings.jump(i, 3)
    strings.pluck(i, p.force[i], p.angle, p.profile[i])
    live = np.concatenate([strings.run(512)[0] for _ in range(70)])
    stopped = list(p.strings)
    stopped[i] = stopped[i].stopped(stopped[i].f0 * 2 ** (3 / 12), by=p.by)
    offsets = by_ear(stopped, p.body, int(p.angle > 0.8), fs=FS)
    offline = StringSimulator(PreparedStrings(stopped, FS, p.body, [p.from_bridge / s.length for s in stopped], tuning_cents=offsets,
                                              tuning_axis=int(p.angle > 0.8)))
    slow, _ = offline.render(int(0.85 * FS), [Pluck(0.0, i, p.force[i], p.angle, p.profile[i])])
    start = lambda x: np.argmax(np.abs(x) > 0.3 * np.max(np.abs(x)))
    a, b = start(live), start(slow)
    assert a / FS < 0.007 and b / FS > 0.015
    n = int(0.6 * FS)
    level = bands(slow[b:b + n], FS)
    assert np.all(np.abs(bands(live[a:a + n], FS) - level)[level > level.max() - 45] < 3)


def test_the_finger_keeps_the_vibration_when_it_moves(guitar):
    """From one set of filters to another, as in a slur: the energy stays, and the pitch is the new one."""
    p, i = guitar.parts["plucked"], 2
    strings = LiveStrings(guitar.parts["bank"])
    strings.jump(i, 0)
    strings.pluck(i, p.force[i], p.angle, p.profile[i])
    for _ in range(20):
        strings.run(256)
    before = strings.sim.square_sum[i]
    strings.stop(i, 4)
    x = np.concatenate([strings.run(256)[0] for _ in range(4)])
    assert 0.1 * before < strings.sim.square_sum[i] < 1.5 * before
    x = np.concatenate([x, *(strings.run(256)[0] for _ in range(96))])
    assert np.max(np.abs(np.diff(x))) < np.max(np.abs(x))
    assert abs(1200 * np.log2(partial_frequency(x[4800:], FS, hertz(p.tuning[i] + 4)) / hertz(p.tuning[i] + 4))) < 12


def test_bank_refuses_no_note_silently():
    """A string too short for a set at this rate lowers `reach`: the bank says it."""
    p = made("violin").plucked
    neck = Neck(tuple(p.strings), 32000.0, p.body, (p.from_bridge,) * 4, (1, 1, 1, 27), "finger", 1, harmonics=False)
    bank = StringBank(neck)
    assert 4 < bank.reach[3] < 27 and bank.set_of(3, bank.reach[3]) < len(bank.sets)


# --- hands

def neck(tuning=(40, 45, 50, 55, 59, 64), hand=fingering.GUITAR):
    return fingering.Neck(tuning, hand, 12, 19, skip=0.0)


def test_hand_plays_chords_and_never_steals_a_string():
    hand = LiveHand(neck())
    assert [hand.place(n) for n in (40, 47, 52, 56, 59, 64)] == [0, 1, 2, 3, 4, 5]
    assert hand.place(67) is None and len(hand.held) == 6
    hand.leave(5)
    assert hand.place(67) == 5
    assert LiveHand(neck()).place(39) is None


def test_hand_makes_room_in_a_chord():
    hand = LiveHand(neck())
    hand.take(5, 64)                                 # E4 on its open string, then a note that only this string has
    assert hand.place(80) is None
    assert hand.exchange(80, [5]) == (5, 4)
    assert hand.exchange(80, []) is None


def test_vibrato_grows_then_stays_irregular_and_behind_a_fret_only_rises():
    finger = Sway(vibrato.VIOLIN, 5.5, 20.0, seed=1)
    finger.start()
    x = np.array([finger.step(0.004) for _ in range(1500)])
    assert np.max(np.abs(x[:12])) < 2 and 12 < np.max(np.abs(x[200:])) < 60
    swings = np.sum(np.diff(np.sign(x[250:] - np.mean(x[250:]))) != 0) / 2 / 5.0
    assert 4.5 < swings < 6.8
    assert np.mean(x[250:]) < 0                      # mostly below the note
    fret = Sway(vibrato.FRETTED, 5.0, 15.0, upward=True, seed=1)
    assert min(fret.step(0.004) for _ in range(1500)) >= 0


def test_plucked_articulations(guitar):
    clock = rig.Clock(guitar)
    voice = clock.voice
    voice.note_on(64, 90)
    open_ = clock.run(0.5)[0]
    voice.note_off(64)
    clock.run(0.4)
    voice.articulation = "palm mute"
    voice.note_on(64, 90)
    muted = clock.run(0.5)[0]
    assert np.std(muted[-4800:]) < 0.3 * np.std(open_[-4800:])
    voice.note_off(64)
    clock.run(0.4)
    voice.articulation = "harmonic"
    voice.note_on(76, 90)
    x = clock.run(0.6)[0][9600:]
    assert abs(period_cents(x, FS, hertz(76))[0]) < 15
    voice.note_off(76)
    clock.run(0.4)
    voice.articulation = "legato"
    voice.note_on(65, 90)
    clock.run(0.3)
    string = voice.where[65]
    voice.note_on(67, 90)
    x = clock.run(0.5)[0][4800:]
    assert voice.where[67] == string and abs(period_cents(x, FS, hertz(67))[0]) < 15
    voice.note_off(67)                               # back to the key still held
    x = clock.run(0.5)[0][4800:]
    assert abs(period_cents(x, FS, hertz(65))[0]) < 15 and voice.hand.held[string].pitch == 65


def test_a_harmonic_without_a_node_in_reach_is_refused(guitar):
    clock = rig.Clock(guitar)
    strings = clock.voice.strings
    assert strings.can_touch(2, 0, 2) and not strings.can_touch(2, 0, 4, nearest=strings.length(2, 0))


def test_plucked_refuses_what_no_string_can_play_and_pedal_holds(guitar):
    clock = rig.Clock(guitar)
    voice = clock.voice
    for note in (55, 59, 64):
        voice.note_on(note, 80)
    clock.run(2 * FRESH)
    voice.note_on(57, 80)
    assert voice.refused == 1 and sorted(voice.where) == [55, 59, 64]
    voice.control("sustain", 1.0)
    voice.note_off(64)
    held = clock.run(0.5)[0]
    assert voice.strings.sim.damper_target[2] == 0 and np.std(held[-2400:]) > 0
    voice.control("sustain", 0.0)
    assert voice.strings.sim.damper_target[2] > 0
    voice.panic()
    clock.run(1.0)
    assert not voice.where and np.max(np.abs(clock.run(0.1))) < 1e-3


def test_pitch_wheel(guitar):
    clock = rig.Clock(guitar)
    clock.voice.note_on(62, 80)
    clock.run(0.2)
    clock.voice.bend(2)
    clock.run(0.05)
    assert abs(period_cents(clock.run(0.5)[0], FS, hertz(64))[0]) < 8


# --- bow

def test_bow_is_in_tune_and_vibrates(violin):
    for note in (57, 64, 71, 78):
        clock = rig.Clock(violin)
        clock.voice.note_on(note, 80)
        x = clock.run(1.0)[0][int(0.35 * violin.fs):]
        off, clean = period_cents(x, violin.fs, hertz(note))
        assert abs(off) < 15 and clean > 0.6, note
        assert np.ptp(clock.voice.strings.swayed) > 0


def test_an_open_string_vibrates_through_the_string_beside_it(violin):
    clock = rig.Clock(violin)
    voice = clock.voice
    voice.note_on(55, 90)                            # G: the octave is on the D string
    clock.run(0.05)
    assert voice.strings.stop_at[1] == 0             # a short note is left alone
    clock.run(0.55)
    assert list(voice.under) == [0] and voice.strings.stop_at[1] == 5 and voice.strings.sway[1] != 0 and voice.strings.sway[0] == 0
    voice.note_on(57, 90)                            # slurred: the finger is on the G string now
    clock.run(0.2)
    assert voice.beside == [None] * 4 and voice.strings.sway[1] == 0
    voice.panic()
    voice.note_on(76, 90)                            # E: no higher string, the same pitch on the A string
    clock.run(0.2)
    if voice.strings.reach[2] >= 7:
        assert voice.strings.stop_at[2] == 7
    voice.panic()
    clock.run(0.2)
    voice.articulation = "arco sustain"
    voice.note_on(55, 90)                            # both strings are taken
    voice.note_on(62, 90)
    clock.run(0.3)
    assert sorted(voice.under) == [0, 1] and voice.strings.stop_at[1] == 0


def test_without_vibrato_no_finger_comes_beside_an_open_string(violin):
    clock = rig.Clock(violin)
    clock.voice.control("vibrato", 0.0)
    clock.voice.note_on(55, 90)
    clock.run(0.3)
    assert not clock.voice.strings.stop_at.any()
    clock.voice.control("vibrato", 0.5)              # the finger comes during the note
    clock.run(0.05)
    assert clock.voice.strings.stop_at[1] == 5


def test_detached_notes_turn_the_bow_and_overlapping_ones_do_not(violin):
    clock = rig.Clock(violin)
    voice = clock.voice
    voice.note_on(69, 80)
    clock.run(0.3)
    first = voice.direction
    voice.note_on(71, 80)                            # slurred
    voice.note_off(69)
    x = clock.run(0.5)[0][int(0.2 * violin.fs):]
    assert voice.direction == first and list(voice.under) == [2] and abs(period_cents(x, violin.fs, hertz(71))[0]) < 15
    voice.note_off(71)
    clock.run(voice.BRIDGE + 0.01)                   # the bow waits a little for a next note
    assert not voice.under
    clock.run(0.05)
    voice.note_on(71, 80)
    assert voice.direction == first                  # the string still moves with the last stroke
    voice.note_off(71)
    clock.run(0.3)
    voice.note_on(71, 80)
    assert voice.direction == -first
    clock.run(violin.parts["style"].stroke + 0.2)   # the bow has an end
    assert voice.direction == first


def test_arco_legato_is_one_line(violin):
    clock = rig.Clock(violin)
    voice = clock.voice
    line = lambda: [voice.player.open[s] + voice.strings.stop_at[s] for s in voice.under]
    for note in (62, 69, 66):                        # a chord keeps its top
        voice.note_on(note, 80)
    assert line() == [69] and voice.refused == 0
    clock.run(0.3)
    direction = voice.direction
    for note in (62, 66):
        voice.note_off(note)
    voice.note_off(69)
    clock.run(0.03)                                  # a silence that the bow does not hear
    voice.note_on(71, 80)
    assert line() == [71] and voice.direction == direction
    clock.run(0.2)
    voice.note_off(71)
    voice.note_on(71, 80)                            # the same key again: only the bow can tell
    assert line() == [71] and voice.taken[2] == voice.now()
    direction = voice.direction
    clock.run(0.7 * violin.parts["style"].stroke)    # a long phrase turns with a note
    voice.note_on(72, 80)
    voice.note_off(71)
    assert line() == [72] and voice.direction == -direction
    voice.note_off(72)
    assert voice.under
    clock.run(0.1)
    assert not voice.under and not voice.held


def test_arco_sustain_detaches_each_note_and_holds_two(violin):
    clock = rig.Clock(violin)
    voice = clock.voice
    voice.articulation = "arco sustain"
    voice.note_on(69, 80)
    clock.run(0.3)
    direction = voice.direction
    voice.note_off(69)
    assert not voice.under                           # at once
    voice.note_on(71, 80)
    clock.run(0.3)
    voice.note_off(71)
    clock.run(0.3)
    voice.note_on(62, 80)
    assert voice.direction == -direction
    clock.run(0.2)
    voice.note_on(69, 80)                            # later than the first, and with it
    assert sorted(voice.under) == [1, 2] and voice.direction == -direction
    clock.run(0.2)
    voice.note_on(76, 80)                            # the bow leaves the oldest
    assert sorted(voice.under) == [2, 3] and voice.refused == 0
    for note in (62, 69, 76):
        voice.note_off(note)
    assert not voice.under and not voice.held


def test_a_slur_does_not_go_back_to_a_key_that_the_pedal_held(violin):
    clock = rig.Clock(violin)
    voice = clock.voice
    voice.control("sustain", 1.0)
    for note in (69, 71):
        voice.note_on(note, 80)
        clock.run(0.2)
        voice.note_off(note)
    voice.note_on(72, 80)
    voice.control("sustain", 0.0)
    voice.note_off(72)
    clock.run(0.1)
    assert not voice.under and not voice.held


def test_a_stopped_string_is_free_again_for_the_next_note(violin):
    """The hand that stops the string, after a panic or when the bow leaves it, must not stay on it."""
    clock = rig.Clock(violin)
    levels = []
    for _ in range(3):
        clock.voice.note_on(64, 90)
        x = clock.run(0.6)[0]
        levels.append(np.sqrt(np.mean(x[len(x) // 2:] ** 2)))
        clock.voice.panic()
        clock.run(0.5)
    assert min(levels) > 0.7 * max(levels)


def test_double_stops_are_neighbours_and_a_third_note_is_refused(violin):
    clock = rig.Clock(violin)
    voice = clock.voice
    voice.articulation = "arco sustain"
    voice.note_on(62, 80)
    voice.note_on(69, 80)
    assert sorted(voice.under) == [1, 2] and voice.refused == 0
    voice.note_on(76, 80)
    assert voice.refused == 1 and sorted(voice.under) == [1, 2]
    clock.run(0.3)
    voice.note_off(62)
    assert list(voice.under) == [2]


def test_bow_that_starts_beyond_the_room_of_a_high_note():
    """The bow comes from its usual place to that of the highest stops: until then no hair is within reach of these short loops."""
    share = np.zeros(21)
    first, last = string_kernel.spread_hair(share, -9.0, 1.5, 4, 6, 0, 21)
    assert (first, last) == (6, 7) and share[6] == 1.0 and share.sum() == 1.0
    first, last = string_kernel.spread_hair(share, 9.0, 1.5, 4, 6, first, last)
    assert (first, last) == (16, 17) and share[16] == 1.0 and share.sum() == 1.0


def test_dynamics_go_through_the_bow_not_through_a_gain(violin):
    """More bow force and speed: louder, and brighter."""
    levels = []
    for value in (0.1, 0.9):
        clock = rig.Clock(violin)
        clock.voice.control("dynamics", value)
        clock.voice.note_on(64, 80)
        clock.run(0.4)
        force = np.max(clock.voice.strings.force[1])
        x = clock.run(0.8)[0]
        levels.append((force, bands(x, violin.fs)))
    assert levels[1][0] > 1.5 * levels[0][0]
    gain = levels[1][1] - levels[0][1]
    assert gain[1] > 3 and np.ptp(gain) > 2


def test_velocity_sets_the_attack_once_the_dynamics_control_moves(violin):
    speeds = []
    for velocity in (20, 120):
        clock = rig.Clock(violin)
        clock.voice.control("dynamics", 0.5)
        clock.voice.note_on(71, velocity)
        clock.run(0.03)
        early = clock.voice.strings.speed[2, -1]
        clock.run(0.5)
        speeds.append((abs(early), abs(clock.voice.strings.speed[2, -1])))
    assert speeds[1][0] > 1.1 * speeds[0][0] and abs(speeds[1][1] / speeds[0][1] - 1) < 0.02


@pytest.mark.parametrize("name", ["pizzicato", "spiccato", "tremolo", "sul ponticello", "sul tasto", "harmonic"])
def test_bowed_articulations_sound(violin, name):
    clock = rig.Clock(violin)
    clock.voice.articulation = name
    note = 74 if name == "harmonic" else 71
    clock.voice.note_on(note, 90)
    x = clock.run(0.6)[0]
    assert np.isfinite(x).all() and np.std(x) * violin.gain > 0.003 and clock.voice.refused == 0
    if name != "tremolo":
        part = x[int(0.12 * violin.fs):]
        assert abs(period_cents(part, violin.fs, hertz(note))[0]) < 30
    clock.voice.panic()
    clock.run(1.2)
    assert np.max(np.abs(clock.run(0.1))) * violin.gain < 0.003


# --- keyboards

@pytest.fixture(scope="module")
def piano():
    return Piano((28, 40, 52), settings=made("grand_piano").piano)


def keyboard(kind, instrument):
    kit = rig.Kit(kind, FS, {kind: instrument}, lowest=21 if kind == "piano" else 29, highest=108 if kind == "piano" else 89, stereo=True)
    clock = rig.Clock(kit, 256)
    clock.voice.noise.level = 0.0
    return clock


def test_live_piano_is_the_offline_one(piano):
    """The strings at rest are damping instead of being solved: the sound hardly changes."""
    clock = keyboard("piano", piano)
    clock.voice.note_on(60, 80)
    live = clock.run(0.8)[0]
    offline = piano.render([Press(0.0, 2.0, 40, hammer_speed(80))], seconds=0.8, stereo=True, noise=0)[:, 0]
    n = min(len(live), len(offline))
    assert np.std(live[:n] - offline[:n]) < 0.2 * np.std(offline[:n])
    assert clock.voice.sounding == len(piano.groups[40])


def test_piano_strings_stop_being_computed(piano):
    clock = keyboard("piano", piano)
    voice = clock.voice
    voice.note_on(72, 60)
    clock.run(0.2)
    voice.note_off(72)
    clock.run(2.0)
    assert voice.sounding == 0
    assert np.max(np.abs(clock.run(0.1))) < 1e-3


def test_piano_pedals(piano):
    clock = keyboard("piano", piano)
    voice = clock.voice
    voice.control("sustain", 1.0)
    voice.note_on(60, 80)
    voice.note_off(60)
    level = np.std(clock.run(0.5)[0][-4800:])
    voice.control("sustain", 0.0)
    clock.run(0.6)
    assert np.std(clock.run(0.1)[0]) < 0.1 * level
    voice.note_on(48, 80)
    voice.control("sostenuto", 1.0)
    voice.note_on(60, 80)
    voice.note_off(48)
    voice.note_off(60)
    clock.run(1.0)
    first, last = piano.groups[28][0], piano.groups[40][0]
    assert voice.board.level(first) > 10 * voice.board.level(last)


def test_a_machine_too_slow_gets_fewer_strings(piano):
    clock = keyboard("piano", piano)
    voice = clock.voice
    voice.control("sustain", 1.0)
    for note in (48, 60, 72):
        voice.note_on(note, 80)
        voice.note_off(note)
    clock.run(0.2)
    voice.limit = 3
    clock.run(1.0)
    assert voice.dropped >= 1 and voice.sounding <= 5
    voice.limit = voice.most
    for _ in range(200):
        voice.busy(1.2)
    assert voice.limit == 16
    for _ in range(200):
        voice.busy(0.2)
    assert voice.limit > 100


def test_live_harpsichord_plucks_each_choir_in_turn():
    clock = keyboard("harpsichord", Harpsichord((20, 32), made("harpsichord").harpsichord))
    voice = clock.voice
    voice.note_on(60, 80)
    x = clock.run(0.5)[0]
    assert isinstance(voice, LiveHarpsichord) and voice.sounding == 2
    assert abs(period_cents(x[4800:], FS, hertz(60))[0]) < 5
    voice.note_on(50, 80)                            # not prepared here: refused, and said
    assert voice.refused == 1
    voice.note_off(60)
    clock.run(1.5)
    assert voice.sounding == 0
    assert not isinstance(voice, LivePiano)


# --- strings over a fingerboard

@pytest.fixture(scope="module")
def fretless():
    p = replace(made("fretless_bass").plucked, reach=8, top_reach=8)
    return BoardBank(p, 96000)


def test_live_fretless_is_the_offline_one(fretless, monkeypatch):
    from vibestrings.instruments import fingerboard
    monkeypatch.setattr(fingerboard, "OVERSAMPLING", 1)
    p = fretless.plucked
    strings = LiveBoardStrings(fretless, threads=1)
    strings.jump(2, 5)
    strings.pluck(2, p.force[2], p.angle, p.profile[2])
    live = np.concatenate([strings.run(512)[1] for _ in range(130)], 1).sum(0)
    offline = render_note((p, 2, (0, 0, 5, 0), p.force[2], 9.0, ()))[:, :int(0.8 * 96000)].sum(0)
    start = lambda x: np.argmax(np.abs(x) > 0.3 * np.max(np.abs(x)))
    a, b, n = start(live), start(offline), int(0.5 * 96000)
    level = bands(offline[b:b + n], 96000)
    assert a / 96000 < 0.004
    assert np.all(np.abs(bands(live[a:a + n], 96000) - level)[level > level.max() - 40] < 4)


def test_board_strings_keep_sounding_when_the_grid_changes(fretless):
    p = fretless.plucked
    strings = LiveBoardStrings(fretless, threads=2)
    strings.jump(1, 0)
    strings.jump(3, 0)
    for i in (1, 3):
        strings.pluck(i, p.force[i], p.angle, p.profile[i])
    for _ in range(30):
        strings.run(256)
    strings.stop(1, 7)
    x = np.concatenate([strings.run(256)[1] for _ in range(200)], 1).sum(0)
    assert np.isfinite(x).all() and strings.sounding == 2
    strings.damp(1, 5.0)
    strings.damp(3, 5.0)
    for _ in range(1500):
        strings.run(256)
        if strings.silent:
            break
    assert strings.silent
    strings.close()


def test_slap(fretless):
    p = replace(fretless.plucked, technique="slap")
    kit = rig.Kit("board", 96000, {"plucked": p, "bank": fretless}, lowest=28, highest=51)
    clock = rig.Clock(kit)
    clock.voice.note_on(28, 100)                     # the thumb, then a pulled string
    clock.voice.note_on(45, 100)
    assert len(clock.voice.where) == 2
    x = clock.run(0.3).sum(0)
    assert np.isfinite(x).all() and np.max(np.abs(x[:480])) > 0
    assert all(one.contacts[1] > 0 for one in (clock.voice.strings.strings[i] for i in clock.voice.where.values()))


# --- engine

def play(engine, block, seconds, events):
    """events: {time in s: message}."""
    out, at, events = [], 0, sorted((int(round(t * engine.fs)), m) for t, m in events.items())
    while at < seconds * engine.fs:
        x = np.zeros((block, 2))
        engine.process(x, [(t - at, m) for t, m in events if at <= t < at + block])
        out.append(x)
        at += block
    return np.concatenate(out)


def test_notes_start_where_they_are_asked_whatever_the_block(guitar):
    guitar.gain = 1.0
    asked, found = 0.05317, []
    for block in (32, 256, 2048):
        engine = Engine(guitar)
        x = play(engine, block, 0.3, {asked: ("on", 64, 90)})
        assert np.max(np.abs(x[:int(asked * FS)])) < 1e-12
        found.append(np.argmax(np.abs(x[:, 0]) > 0.05 * np.max(np.abs(x))))
    assert np.ptp(found) <= 16 and 0 < found[0] / FS - asked < 0.005


def test_output_stays_within_full_scale(guitar):
    engine = Engine(guitar)
    engine.tell(("volume", 1e4))
    x = play(engine, 256, 0.3, {0.01: ("on", 64, 127)})
    assert KNEE < np.max(np.abs(x)) <= 1.0 and engine.bent > 0


def test_a_fault_gives_silence_then_the_instrument_again(guitar):
    engine = Engine(guitar)
    engine.tell(("control", "sustain", 1.0))
    engine.tell(("articulation", "palm mute"))
    play(engine, 256, 0.1, {0.01: ("on", 64, 90)})
    engine.voice.strings.sim.r1[:] = np.nan
    x = play(engine, 256, 0.1, {})
    assert engine.faults == 1 and np.isfinite(x).all() and not x.any()
    assert engine.voice.pedal and engine.voice.articulation == "palm mute"
    assert play(engine, 256, 0.1, {0.01: ("on", 64, 90)}).any()


def test_room_adds_a_tail_on_both_sides(guitar):
    from vibestrings.acoustics.scene import Room
    engine = Engine(guitar, room=Room(7.0, 9.0, 3.5))
    dry = play(engine, 256, 0.2, {0.0: ("on", 64, 90)})
    assert np.array_equal(dry[:, 0], dry[:, 1])
    engine.tell(("room", 1.0))
    wet = play(engine, 256, 0.3, {0.0: ("on", 64, 90)})
    assert np.std(wet[:, 0] - wet[:, 1]) > 0


def test_electric_instrument_goes_through_its_circuit(fretless):
    kit = rig.Kit("board", 96000, {"plucked": fretless.plucked, "bank": fretless}, lowest=28, highest=51)
    bright, dark = Engine(kit), Engine(kit)
    dark.tell(("circuit", {"tone": 0.0}))
    a, b = (play(e, 256, 0.4, {0.02: ("on", 33, 100)})[:, 0] for e in (bright, dark))
    assert (bands(b, FS) - bands(a, FS))[-1] < -6
    assert abs((bands(b, FS) - bands(a, FS))[0]) < 3


# --- MIDI

class FakePorts:
    def __init__(self, *names):
        self.found, self.open_, self.heard = list(names), None, None

    def names(self):
        return self.found

    def open(self, index, heard):
        self.open_, self.heard = index, heard

    def close(self):
        self.open_ = None


def test_one_input_at_a_time():
    ports = FakePorts("Keys", "Keys", "Pads")
    found = Input(lambda *a: None, ports)
    assert found.names() == ["Keys", "Keys (2)", "Pads"]
    found.open("Keys (2)")
    assert ports.open_ == 1
    found.open("Pads")
    assert ports.open_ == 2 and found.name == "Pads"
    with pytest.raises(MidiError):
        found.open("Gone")
    assert ports.open_ is None and found.name is None


def test_meaning_of_the_messages(violin):
    t = Translator(Mapping(channel=2), violin)
    assert t.feed(0x91, 69, 100) == [("on", 69, 100)] and t.feed(0x90, 69, 100) == []
    assert t.feed(0x91, 69, 0) == [("off", 69)] == t.feed(0x81, 69, 64)
    assert t.feed(0xE1, 0, 64) == [("bend", 0.0)] and t.feed(0xE1, 127, 127) == [("bend", 2.0)] and t.feed(0xE1, 0, 0) == [("bend", -2.0)]
    assert t.feed(0xB1, 1, 127) == [("control", "dynamics", 1.0)] and t.feed(0xB1, 7, 100) == [("volume", 1.0)]
    assert t.feed(0xB1, 123, 0) == [("panic",)] and t.feed(0xB1, 3, 5) == []
    assert t.feed(0xD1, 50, 0) == [] and t.feed(0xF8) == [] and t.feed(0xA1, 60, 40) == []


def test_silent_keys_choose_the_articulation(violin):
    keys = usual_switches(violin)
    assert max(keys.values()) < violin.lowest and len(set(keys.values())) == len(violin.articulations)
    t = Translator(Mapping(), violin)
    assert t.feed(0x90, keys["tremolo"], 90) == [("articulation", "tremolo")] and t.feed(0x80, keys["tremolo"], 0) == []


def test_learn(violin):
    t = Translator(Mapping(), violin)
    t.learn("control", "bow place")
    assert t.feed(0x90, 69, 90) == [("on", 69, 90)]                  # a note is not a controller
    assert t.feed(0xB0, 1, 30) == [] and t.learned == ("control", "bow place", 1)
    assert t.feed(0xB0, 1, 127) == [("control", "bow place", 1.0)]   # the dynamics lost it
    t.learn("switch", "pizzicato")
    assert t.feed(0x90, 30, 90) == [] and t.feed(0x90, 30, 90) == [("articulation", "pizzicato")]
    again = Translator(Mapping.from_dict(t.mapping.as_dict()), violin)
    assert again.of_controller == t.of_controller and again.of_note == t.of_note


def test_damaged_mapping_is_left_out():
    m = Mapping.from_dict({"channel": 99, "bend": "x", "controls": {"bowed": {"dynamics": 300, "sustain": 65}, "organ": {}, "plucked": 3},
                           "switches": []})
    assert (m.channel, m.bend, m.controls, m.switches) == (0, 2.0, {"bowed": {"sustain": 65}}, {})
    assert Mapping.from_dict(None) == Mapping()


# --- the process that plays

def test_midi_messages_keep_their_spacing_in_the_next_block(guitar):
    """A message waits one block, whenever it comes: the rhythm is not rounded to the blocks."""
    player, n = server.Player(), 480
    player.engine = Engine(guitar)
    out = np.zeros((n, 2))
    player.fill(out, now=10.0)
    player.tell(("on", 64, 100), at=10.004)
    player.fill(out, now=10.010)
    start = np.argmax(np.abs(out[:, 0]) > 0)
    assert abs(start - 0.004 * FS) <= 16
    assert player.blocks == 2 and player.load > 0


class FakeStream:
    def __init__(self, **kw):
        self.kw, self.active, self.latency = kw, False, 0.01

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def close(self):
        pass


class FakeSound:
    """sounddevice, without a device."""

    class default:
        device = (0, 0)

    def __init__(self):
        self.streams = []

    def _terminate(self):
        pass

    _initialize = _terminate

    def WasapiSettings(self, **kw):
        return kw

    def query_hostapis(self):
        return [{"name": "MME", "default_output_device": 0}, {"name": "Windows WASAPI", "default_output_device": 1}]

    def query_devices(self, number=None):
        found = [{"name": "Speakers\r\n", "hostapi": 0, "max_output_channels": 2}, {"name": "Speakers", "hostapi": 1, "max_output_channels": 2},
                 {"name": "Microphone", "hostapi": 1, "max_output_channels": 0}]
        return found if number is None else found[number]

    def OutputStream(self, **kw):
        self.streams.append(FakeStream(**kw))
        return self.streams[-1]


class FakePipe:
    def __init__(self):
        self.sent = []

    def send(self, answer):
        self.sent.append(answer)

    def last(self, what):
        return [a for a in self.sent if a["what"] == what][-1]


def test_server_from_the_preset_to_the_sound(guitar, monkeypatch):
    monkeypatch.setattr(rig, "load", lambda *a: guitar)
    pipe, sound, ports = FakePipe(), FakeSound(), FakePorts("Keys")
    s = server.Server(pipe, sound, None)
    s.midi = Input(s.heard, ports)
    s.do("devices")
    assert pipe.last("devices")["outputs"] == ["Speakers (Windows WASAPI)", "Speakers (MME)", "Speakers (Windows WASAPI, exclusive)"]
    assert pipe.last("devices")["inputs"] == ["Keys"]
    s.do("audio", None, 48000, 128)
    s.do("load", {"id": "x"}, {}, {})
    s.do("midi", "Keys")
    assert pipe.last("loaded")["error"] == "" and pipe.last("audio")["error"] == ""
    assert pipe.last("audio")["latency"] == pytest.approx(0.01 + 128 / 48000 + s.player.engine.delay)
    stream = sound.streams[-1]
    status = type("Status", (), {"output_underflow": False})()
    out = np.zeros((128, 2), np.float32)

    def blocks(n):
        heard = []
        for _ in range(n):
            stream.kw["callback"](out, 128, None, status)
            heard.append(out.copy())
        return np.concatenate(heard)

    assert stream.kw["device"] == 1 and stream.kw["extra_settings"] == {"auto_convert": True}
    assert not blocks(4).any()
    ports.heard(0x90, 64, 100, server.time.perf_counter())
    assert np.max(np.abs(blocks(40))) > 0
    s.do("learn", "control", "vibrato")
    ports.heard(0xB0, 20, 100, server.time.perf_counter())
    seen = s.status()
    assert seen["playing"] and seen["notes"][0] == ("on", 64, 100) and seen["strings"] > 0
    assert pipe.last("table")["learned"] == ("control", "vibrato", 20) and pipe.last("table")["controls"]["vibrato"] == 20
    status.output_underflow = True
    blocks(10)
    assert s.status()["xruns"] > 0
    for name, number, settings in (("Speakers (Windows WASAPI, exclusive)", 1, {"exclusive": True}), ("Speakers (MME)", 0, None)):
        s.do("audio", name, 48000, 64)
        assert not stream.active and pipe.last("audio")["device"] == name
        stream = sound.streams[-1]
        assert stream.kw["device"] == number and stream.kw["extra_settings"] == settings
    s.do("audio", None, 48000, 128)
    stream = sound.streams[-1]
    s.do("unload")
    assert not stream.active and ports.open_ is None and s.player.engine is None
    assert not blocks(1).any()


def test_server_says_what_went_wrong(monkeypatch):
    def fail(*a):
        raise ValueError("no room for this string")
    monkeypatch.setattr(rig, "load", fail)
    pipe = FakePipe()
    s = server.Server(pipe, FakeSound(), Input(lambda *a: None, FakePorts()))
    s.do("load", {}, {}, {})
    assert pipe.last("loaded")["error"] == "no room for this string" and s.kit is None


def test_pitch_heard_is_that_of_the_loudest_partials():
    t, partials = np.arange(24000) / FS, 220 * np.arange(1, 5)
    moved = 2 ** (np.array([30.0, 0.0, 0.0, -5.0]) / 1200)
    for sizes in ((1, 1, 0, 0), (0.1, 1, 1, 0), (0, 0, 0, 1)):
        x = np.array(sizes) @ np.sin(2 * np.pi * (partials * moved)[:, None] * t)
        assert heard_cents(x, FS, partials) == pytest.approx(np.dot(sizes, [30.0, 0.0, 0.0, -5.0]) / sum(sizes), abs=0.3)


@pytest.mark.parametrize("name", ["folk_guitar", "fretless_bass"])
def test_every_stop_is_put_in_tune_by_ear(name):
    """The pegs and the finger make up for what the bridge and the pluck do to the notes."""
    library = Library()
    doc = library.load("instrument", name)
    p = replace(rig.presets.build(doc, *library.parts(doc)).plucked, reach=2, top_reach=2)
    if name == "fretless_bass":
        kit = rig.Kit("board", 96000, {"plucked": p, "bank": BoardBank(p, 96000)})
    else:
        bank = rig._plucked_bank(p, FS, map, lambda text: None)
        kit = rig.Kit("plucked", bank.fs, {"plucked": p, "bank": bank})
    stops = [(s, stop) for s in range(len(p.strings)) for stop in range(3)]
    before = [abs(rig.take(kit, *at)[0]) for at in stops]
    assert rig._tune(kit, map, lambda text: None) > 0
    after = [abs(rig.take(kit, *at)[0]) for at in stops]
    assert np.median(after) < rig.IN_TUNE < np.max(before)
    assert np.mean(np.array(after) < 1) > 0.85
    assert np.max(np.abs(kit.parts["bank"].cents)) < rig.FARTHEST


def test_kits_are_kept_and_made_again_when_the_preset_changes(tmp_path, monkeypatch):
    monkeypatch.setenv("VIBESTRINGS_HOME", str(tmp_path))
    calls = Counter()

    def prepare(*a):
        calls["n"] += 1
        return rig.Kit("plucked", FS, {})
    monkeypatch.setattr(rig, "prepare", prepare)
    monkeypatch.setattr(rig.presets, "build", lambda *a: None)
    def doc(a):
        return {"a": a, "parameters": {"kind": "acoustic"}}
    for a in (1, 1, 2):
        rig.load(doc(a), {}, {})
    assert calls["n"] == 2
    for path in rig.folder().glob("*.kit"):
        path.write_bytes(b"damaged")
    assert rig.load(doc(1), {}, {}).kind == "plucked" and calls["n"] == 3


def test_a_change_of_code_only_concerns_the_instruments_that_run_it():
    files = {f"{name}/{path.stem}" for name in rig.CHANGES for path in (rig.PACKAGE / name).glob("*.py")}
    for path in rig.PRIVATE:
        assert path in files or path.endswith("/*") and any(f.startswith(path[:-1]) for f in files), path
    assert rig.concerns("model/piano", "piano") and not rig.concerns("model/piano", "bowed")
    assert all(rig.concerns("dsp/string_kernel", x) for x in ("piano", "harpsichord", "bowed", "plucked"))
    kinds = {e.id: rig.family(Library().load("instrument", e.id)) for e in Library().list("instrument")}
    assert kinds["grand_piano"] == "piano" and kinds["harpsichord"] == "harpsichord" and kinds["cello"] == "bowed"
    assert kinds["slap_bass"] == kinds["folk_guitar"] == "plucked"


@pytest.mark.parametrize("name", ["grand_piano", "harpsichord", "violin", "classical_guitar", "two_coil_bass", "slap_bass"])
def test_no_family_runs_the_files_that_are_not_its_own(name, monkeypatch):
    library, ran = Library(), set()
    doc = library.load("instrument", name)
    parts = library.parts(doc)
    monkeypatch.setattr(rig, "Piano", lambda keys, **kw: Piano((40, 52), **kw))
    monkeypatch.setattr(rig, "Harpsichord", lambda keys, settings: Harpsichord((20, 32), settings))
    monkeypatch.setattr(rig, "_loudness", lambda kit: rig.Clock(kit).run(0.1).std() or 1.0)

    def watch(frame, event, _):
        if event == "call":
            ran.add(frame.f_code.co_filename)
    before = sys.getprofile()
    sys.setprofile(watch)
    try:
        made = rig.presets.build(doc, *parts)
        if made.plucked:
            made = replace(made, plucked=replace(made.plucked, reach=1, top_reach=1))
        if made.bowed:
            made = replace(made, bowed=replace(made.bowed, player=replace(made.bowed.player, reach=1, top_reach=1)))
        rig.prepare(made)
    finally:
        sys.setprofile(before)
    ran = {Path(f).relative_to(rig.PACKAGE).with_suffix("").as_posix() for f in ran if f.startswith(str(rig.PACKAGE))}
    assert "live/rig" in ran
    assert not [f for f in ran if f.split("/")[0] in rig.CHANGES and not rig.concerns(f, rig.family(doc))]


def test_the_hand_carries_its_vibrato_across_a_slur(violin):
    clock = rig.Clock(violin)
    voice = clock.voice
    voice.note_on(71, 80)
    clock.run(0.8)
    s, = voice.under
    assert voice.sways[s].share == 1
    voice.note_on(73, 80)
    assert voice.sways[s].share >= 0.5
    clock.run(0.4)
    assert voice.sways[s].share == 1
    voice.note_off(71)
    voice.note_off(73)
    clock.run(0.3)
    voice.note_on(71, 80)                            # a new bow: the hand waits, then begins
    assert voice.sways[next(iter(voice.under))].share == 0
