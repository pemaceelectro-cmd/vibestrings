"""MusicXML scores: reading, order of the bars, interpretation, and short renders to a WAV file."""
import wave
import zipfile
from dataclasses import replace
from itertools import pairwise

import numpy as np
import pytest

from vibestrings.calibration.pitch import period_cents
from vibestrings.notation import interpret as reading
from vibestrings.notation import musicxml, pedals, render, wood
from vibestrings.notation.human import bowing_of, humanize
from vibestrings.notation.interpret import Reading, interpret
from vibestrings.notation.musicxml import QUARTER, Bar, ScoreError, unfold
from vibestrings.performance import bowing
from vibestrings.performance.bowed import Note
from vibestrings.presets import instruments
from vibestrings.presets.library import Library

Q = 4                                                    # divisions of the files written here
TIME = "<attributes><divisions>4</divisions><key><fifths>1</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time></attributes>"


def n(name, length=Q, extra="", head="", voice=1, staff=1):
    """A note such as F#4, or a rest."""
    if name == "R":
        pitch = "<rest/>"
    else:
        alter = {"#": "<alter>1</alter>", "b": "<alter>-1</alter>"}.get(name[1:-1], "")
        pitch = f"<pitch><step>{name[0]}</step>{alter}<octave>{name[-1]}</octave></pitch>"
    duration = "" if "grace" in head else f"<duration>{length}</duration>"
    ties = "".join(f'<tie type="{k}"/>' for k in ("stop", "start") if f'<tied type="{k}"/>' in extra)
    notations = f"<notations>{extra}</notations>" if extra else ""
    return f"<note>{head}{pitch}{duration}{ties}<voice>{voice}</voice><type>eighth</type><staff>{staff}</staff>{notations}</note>"


def slur(kind, number=1):
    return f'<slur type="{kind}" number="{number}"/>'


def words(text, sound=""):
    return f"<direction><direction-type><words>{text}</words></direction-type>{sound}</direction>"


def dynamic(name):
    return f"<direction><direction-type><dynamics><{name}/></dynamics></direction-type></direction>"


def written(tmp_path, *parts, name="score.musicxml"):
    """parts: (name, [content of each bar])."""
    listed = "".join(f'<score-part id="P{k}"><part-name>{title}</part-name></score-part>' for k, (title, _) in enumerate(parts))
    body = "".join(f'<part id="P{k}">' + "".join(f'<measure number="{i}">{TIME if i == 1 else ""}{bar}</measure>' for i, bar in enumerate(bars, 1)) + "</part>"
                   for k, (_, bars) in enumerate(parts))
    text = f"<score-partwise><work><work-title>Test</work-title></work><part-list>{listed}</part-list>{body}</score-partwise>"
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def played(tmp_path, *bars, kind="bowed", name="Violin", **kw):
    return interpret(musicxml.read(written(tmp_path, (name, bars))), [1], Reading(**{"expression": 0.0, **kw}), kind)


def ask(path, id_, staves=(1,), place=render.DRY, **kw):
    library = Library(user=path.parent / "none")
    doc = library.load("instrument", id_)
    return render.Request(str(path), staves, doc, *library.parts(doc), Reading(**kw), place)


# --- reading

def test_reads_staves_pitches_and_ties(tmp_path):
    two = n("G4") + n("B4", extra="", head="<chord/>") + n("A4", 3 * Q, '<tied type="start"/>') + "<backup><duration>16</duration></backup>" + n("G2", 16, voice=2, staff=2)
    path = written(tmp_path, ("Piano", [two, n("A4", Q, '<tied type="stop"/>') + n("R", 3 * Q)]), ("Violin", [n("F#5", 16), n("F#5", 16)]))
    score = musicxml.read(path)
    assert [(s.name, s.notes, s.lowest, s.highest) for s in score.staves] == [("Piano, staff 1", 4, 67, 71), ("Piano, staff 2", 1, 43, 43), ("Violin", 2, 78, 78)]
    assert [render.suggest(s) for s in score.staves] == ["grand_piano", "grand_piano", "violin"]
    notes = interpret(score, [1], Reading(expression=0.0), "keys").notes
    assert [(x.pitch, x.on) for x in notes] == [(67, 0), (71, 0), (69, QUARTER)]
    assert notes[2].off > 4.5 * QUARTER                  # tied over the bar


def test_reads_compressed_and_timewise_files(tmp_path):
    path = written(tmp_path, ("Cello", [n("C3", 16)]))
    text = path.read_text()
    with zipfile.ZipFile(tmp_path / "a.mxl", "w") as archive:
        archive.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="in/a.xml"/></rootfiles></container>')
        archive.writestr("in/a.xml", text)
    assert musicxml.read(tmp_path / "a.mxl").staves[0].lowest == 48
    head = text[text.index("<part-list>"):text.index("</part-list>") + 12]
    (tmp_path / "t.xml").write_text(f'<score-timewise>{head}<measure number="7"><part id="P0">{TIME}{n("C3", 16)}</part></measure></score-timewise>')
    score = musicxml.read(tmp_path / "t.xml")
    assert score.bars[0].number == "7" and score.staves[0].notes == 1


@pytest.mark.parametrize("text", ["", "not xml", "<html/>", "<score-partwise><part-list/></score-partwise>",
                                  '<score-partwise><part-list/><part id="a"><measure number="1"/></part></score-partwise>'])
def test_refuses_what_is_not_a_score(tmp_path, text):
    (tmp_path / "x.musicxml").write_text(text)
    with pytest.raises(ScoreError):
        musicxml.read(tmp_path / "x.musicxml")


def test_transposing_instruments_give_the_pitch_heard(tmp_path):
    bass = "<attributes><transpose><chromatic>0</chromatic><octave-change>-1</octave-change></transpose></attributes>"
    assert musicxml.read(written(tmp_path, ("Contrabass", [bass + n("E3", 16)]))).staves[0].lowest == 40


def bars(*marks):
    return [Bar("", **m) for m in marks]


@pytest.mark.parametrize("marks, order", [
    (({}, {"backward": 2}, {}), [0, 1, 0, 1, 2]),
    (({}, {"forward": True}, {"backward": 3}), [0, 1, 2, 1, 2, 1, 2]),
    (({}, {"ending": (1,), "backward": 2}, {"ending": (2,)}, {}), [0, 1, 0, 2, 3]),
    (({}, {"ending": (1, 2), "backward": 2}, {"ending": (3,)}), [0, 1, 0, 1, 0, 2]),
    (({"backward": 2}, {"jumps": {"fine"}}, {}, {"jumps": {"da capo"}}), [0, 0, 1, 2, 3, 0, 1]),
    (({}, {"jumps": {"segno"}}, {"jumps": {"to coda"}}, {"jumps": {"dal segno"}}, {"jumps": {"coda"}}, {}), [0, 1, 2, 3, 1, 2, 4, 5]),
    (({}, {"final": True}, {}, {"jumps": {"da capo"}}, {}), [0, 1, 2, 3, 0, 1, 4]),        # a minuet, its trio, then another movement
])
def test_order_of_the_bars(marks, order):
    assert unfold(bars(*marks)) == order


# --- interpretation

def test_slurs_become_bows(tmp_path):
    p = played(tmp_path, n("G4", extra=slur("start")) + n("A4") + n("B4", extra=slur("stop")) + n("C5"))
    a, b, c, d = p.notes
    assert a.bow == b.bow == c.bow >= 0 and d.bow == -1
    style = Library(user=tmp_path).build(Library(user=tmp_path).load("instrument", "violin")).bowed
    groups = [[bowing.Bowed(**vars(x))] for x in p.notes]
    for g in groups:
        g[0].string = 2
    bowing.schedule(groups, p.seconds, QUARTER, style)
    strokes = [g[0].stroke for g in groups]
    assert strokes[0] == strokes[1] == strokes[2] != strokes[3]


def test_dynamics_and_hairpins(tmp_path):
    wedge = '<direction><direction-type><wedge type="{}"/></direction-type></direction>'
    p = played(tmp_path, dynamic("p") + n("G4") + wedge.format("crescendo") + n("G4") + n("A4") + n("B4") + wedge.format("stop"),
               dynamic("f") + n("C5") + n("C5", extra="<articulations><accent/></articulations>") + dynamic("sfz") + n("D5") + n("E5"))
    v = [x.velocity for x in p.notes]
    assert v[0] == 48 and v[4] == 92 and v[7] == 92
    assert 48 == v[1] < v[2] < v[3] < 92 and v[5] == 106 and v[6] > 92
    assert p.notes[1].swell and p.notes[1].swell[-1][1] > 1.2     # one long bow swells
    assert p.notes[0].strength < 0.5 < p.notes[4].strength


def test_tempo_follows_the_whole_score(tmp_path):
    loud = words("Fast", '<sound tempo="120"/>')
    fermata = n("G4", extra="<fermata/>")
    path = written(tmp_path, ("Violin", [loud + n("G4", 16), n("G4", 12) + fermata, n("A4", 16)]), ("Cello", [n("C3", 16)] * 3))
    score = musicxml.read(path)
    times = [[p.seconds(k * 4 * QUARTER) for k in range(4)] for p in (interpret(score, [s], Reading(expression=0.0)) for s in (1, 2))]
    assert times[0] == times[1]                          # the cello waits for the violin
    steps = np.diff(times[0])
    assert steps[0] == pytest.approx(2.0) and steps[1] > 2.3 and steps[2] == pytest.approx(2.0)
    twice = interpret(score, [1], Reading(expression=0.0, pace=2.0))
    assert twice.seconds(4 * QUARTER) == pytest.approx(1.0)


def test_rallentando_then_a_tempo(tmp_path):
    p = played(tmp_path, words("Allegro") + n("G4", 16), words("rit.") + n("G4", 16), words("a tempo") + n("G4", 16))
    steps = np.diff([p.seconds(k * 4 * QUARTER) for k in range(4)])
    assert steps[1] > 1.1 * steps[0] and steps[2] == pytest.approx(steps[0], rel=1e-6)


def quarters(path, count, **kw):
    """Quarter notes a minute of each bar of 4/4, as played, and the sentence about it."""
    p = interpret(musicxml.read(path), [1], Reading(**{"expression": 0.0, **kw}))
    return [round(240 / x, 1) for x in np.diff([p.seconds(k * 4 * QUARTER) for k in range(count + 1)])], p.tempo


def metronome(inside, sound=""):
    return f"<direction><direction-type><metronome>{inside}</metronome></direction-type>{sound}</direction>"


BAR = n("G4", 16)


@pytest.mark.parametrize("sign, value", [
    (metronome("<beat-unit>quarter</beat-unit><per-minute>72</per-minute>"), 72), (metronome("<beat-unit>quarter</beat-unit><beat-unit-dot/><per-minute>60</per-minute>"), 90),
    (metronome("<beat-unit>half</beat-unit><per-minute>ca. 60</per-minute>"), 120), (metronome("<beat-unit>quarter</beat-unit><per-minute>120-132</per-minute>"), 126),
    (metronome("<beat-unit>quarter</beat-unit><per-minute>72</per-minute>", '<sound tempo="75"/>'), 75), (words("Allegro (♩ = 132)"), 132), (words("♩. = 60"), 90),
    (words("noire = 66"), 66), (words("M.M. = 80"), 80), (words("Vif ( = 144)"), 144), (words("120 bpm"), 120), (words("Allegro"), 128), (words("Très lent"), 46.8),
    (words("Adagio ma non troppo"), 62.1), (words("Allegro ma non troppo"), 119), (words("Nicht schnell"), 100), (words("Tempo di Menuetto"), 116), (words("Maestoso"), 84),
    (words("on the G string"), 100), (words("(3 x)"), 100), ("", 100)])
def test_tempo_written_in_many_ways(tmp_path, sign, value):
    found, told = quarters(written(tmp_path, ("Violin", [sign + BAR, BAR])), 2)
    assert found == [pytest.approx(value, abs=0.1)] * 2
    assert told.startswith(f"tempo: {value:.0f} quarter notes a minute") and ("does not say" in told) == (value == 100 and "Nicht" not in sign)


def test_tempo_changes_in_words(tmp_path):
    bars_ = [words("Allegro", '<sound tempo="120"/>') + BAR, words("più mosso") + BAR, words("un poco meno mosso") + BAR, words("a tempo") + BAR, words("doppio movimento") + BAR, words("Tempo I°") + BAR,
             words("cantabile") + BAR]
    found, told = quarters(written(tmp_path, ("Violin", bars_)), 7)
    assert found == pytest.approx([120, 134.4, 126.1, 126.1, 252.2, 120, 120], abs=0.1)
    assert "then 134 in bar 2, 126 in bar 3, 252 in bar 5, 120 in bar 6" in told


@pytest.mark.parametrize("text, value", [("Allegro", 192), ("Adagio", 58), ("♩. = 60", 90), ("(= 60)", 90)])
def test_slow_words_count_short_beats(tmp_path, text, value):
    time = "<attributes><time><beats>12</beats><beat-type>8</beat-type></time></attributes>"
    p = played(tmp_path, time + words(text) + n("G4", 24))
    assert 240 / p.seconds(4 * QUARTER) == pytest.approx(value, rel=1e-3)


def test_the_beat_keeps_its_length(tmp_path):
    relation = metronome("<beat-unit>quarter</beat-unit><beat-unit>quarter</beat-unit><beat-unit-dot/>")
    swing = metronome("<metronome-note><metronome-type>eighth</metronome-type></metronome-note>" * 2 + "<metronome-relation>equals</metronome-relation>"
                      + "<metronome-note><metronome-type>quarter</metronome-type></metronome-note><metronome-note><metronome-type>eighth</metronome-type></metronome-note>")
    assert quarters(written(tmp_path, ("Violin", [words("♩ = 80") + BAR, relation + BAR, swing + BAR])), 3)[0] == [80, 120, 120]


def test_a_ritardando_lasts_as_long_as_its_dashes(tmp_path):
    def dash(way):
        return f'<direction><direction-type><dashes type="{way}" number="1"/></direction-type></direction>'
    bars_ = [words("♩ = 100") + BAR, words("rit.") + dash("start") + BAR, BAR, BAR, BAR + dash("stop"), BAR]
    found, told = quarters(written(tmp_path, ("Violin", bars_)), 6)
    assert found[0] == found[5] == 100 and 100 > found[1] > found[2] > found[3] > found[4] > 72 and "1 rit. or accel." in told
    slight, much = (quarters(written(tmp_path, ("Violin", [BAR, words(text) + BAR, BAR])), 3)[0][2] for text in ("poco rit.", "molto rit."))
    assert slight > found[4] > much


def test_a_ritardando_of_playback_tempos_ends_a_tempo(tmp_path):
    def heard(value):
        return f'<sound tempo="{value}"/>'
    bars_ = [words("Andante", heard(80)) + BAR, words("rit.", heard(70)) + BAR, heard(60) + BAR, words("a tempo") + BAR, words("rit.", heard(80)) + BAR, BAR, BAR]
    found, _ = quarters(written(tmp_path, ("Violin", bars_)), 7)
    assert found[:4] == [80, 70, 60, 80] and 80 > found[4] > found[5] and found[6] == 80


def test_a_repeat_has_the_tempo_of_the_first_time(tmp_path):
    again = '<barline location="right"><repeat direction="backward"/></barline>'
    assert quarters(written(tmp_path, ("Violin", [words("♩ = 100") + BAR, words("più mosso") + BAR + again, BAR])), 5)[0] == [100, 112, 100, 112, 112]


def test_the_end_slows_down_only_with_expression(tmp_path):
    bars_ = [n("G4", 16)] * 4
    plain, usual = (np.diff([p.seconds(k * 4 * QUARTER) for k in range(5)]) for p in (played(tmp_path, *bars_), played(tmp_path, *bars_, expression=1.0)))
    assert np.ptp(plain) < 1e-9 and usual[3] > 1.05 * usual[0]


def test_articulations_shorten_and_ornaments_bend(tmp_path):
    stac = "<articulations><staccato/></articulations>"
    trill, turn = "<ornaments><trill-mark/></ornaments>", "<ornaments><turn/></ornaments>"
    p = played(tmp_path, n("G4", extra=stac) + n("A4") + n("E4", 8, trill), n("F#4", 8, turn) + n("B4", 8, "<ornaments><trill-mark/><accidental-mark>natural</accidental-mark></ornaments>"))
    a, b, c, d, e = p.notes
    assert a.off - a.on < 0.6 * QUARTER and b.off - b.on == QUARTER
    assert {x for _, x in c.bends} == {0, 2} and len(c.bends) > 8          # F sharp is in the key
    assert [x for _, x in d.bends] == [1, 0, -2, 0]
    assert {x for _, x in e.bends} == {0, 1}                               # C natural


def test_grace_notes_come_before_the_beat(tmp_path):
    grace = '<grace slash="yes"/>'
    p = played(tmp_path, n("G4") + n("B4", head=grace) + n("A4", 12))
    g, b, a = p.notes
    assert g.off == b.on < b.off == a.on == QUARTER
    assert 0.03 < p.seconds(b.off) - p.seconds(b.on) < 0.1
    slow = played(tmp_path, n("G4") + n("B4", head="<grace/>") + n("A4", 12)).notes
    assert slow[1].on == QUARTER and slow[2].on == 1.5 * QUARTER           # an appoggiatura leans on the beat


def test_measured_and_fast_tremolo(tmp_path):
    p = played(tmp_path, words("Largo") + n("G4", 8, '<ornaments><tremolo type="single">1</tremolo></ornaments>') + n("G4", 8, '<ornaments><tremolo type="single">3</tremolo></ornaments>'))
    assert [x.technique for x in p.notes] == [""] * 4 + ["tremolo"]


def test_techniques_are_read_from_the_words(tmp_path):
    p = played(tmp_path, words("pizz.") + n("G4") + words("arco") + n("G4") + words("sul pont.") + n("G4") + words("ord. senza vib.") + n("G4"))
    assert [(x.technique, x.place < 1) for x in p.notes] == [("pizzicato", False), ("", False), ("", True), ("", False)]
    assert played(tmp_path, n("G4", 16), technique="pizzicato").notes[0].technique == "pizzicato"


def test_bars_are_chosen_by_their_numbers(tmp_path):
    p = played(tmp_path, dynamic("ff") + n("G4", 16), n("A4", 16), n("B4", 16), first="2", last="2")
    assert [(x.pitch, x.velocity) for x in p.notes] == [(69, 108)] and p.start == 4 * QUARTER     # still fortissimo
    with pytest.raises(ScoreError, match="no bar 9"):
        played(tmp_path, n("G4", 16), first="9")


def test_a_note_struck_again_is_let_go(tmp_path):
    held = n("G4", 16) + "<backup><duration>8</duration></backup>" + n("G4", 8, voice=2)
    keys = render._keyed(played(tmp_path, held, kind="keys").notes, lambda t: t / QUARTER)
    assert len(keys) == 2 and keys[0][1] < keys[1][0]


def test_every_time_is_in_order(tmp_path):
    line = reading.Line(1.0)
    line.ramp(10, 20, 1.0, 3.0)
    line.step(30, 5.0)
    assert [line(x) for x in (0, 10, 15, 25, 29, 30)] == [1, 1, 2, 3, 3, 5]


# --- sound

def heard(x, start, length, pitch):
    part = x[int((start + 0.35 * length) * 48000):int((start + 0.9 * length) * 48000)]
    return period_cents(part, 48000, 440 * 2 ** ((pitch - 69) / 12))


def test_bowed_staff_is_in_tune_and_starts_on_time(tmp_path):
    path = written(tmp_path, ("Violin", [n("R", 8) + n("A4", 4, slur("start")) + n("B4", 4, slur("stop"))]))
    done = render.render(ask(path, "violin", expression=0.0), workers=2)
    x = done.sound
    begin = render.LEAD + 2 * 0.6
    assert np.max(np.abs(x[:int((begin - 0.02) * 48000)])) < 1e-3 < 0.02 < np.max(np.abs(x[int((begin + 0.1) * 48000):]))
    for start, pitch in ((begin, 69), (begin + 0.6, 71)):
        off, repeats = heard(x, start, 0.6, pitch)
        assert abs(off) < 15 and repeats > 0.6
    assert np.max(np.abs(x)) == pytest.approx(render.PEAK, rel=1e-3)
    render.write(tmp_path / "a.wav", x)
    with wave.open(str(tmp_path / "a.wav")) as file:
        assert (file.getframerate(), file.getsampwidth(), file.getnchannels(), file.getnframes()) == (48000, 3, 1, len(x))
        data = np.frombuffer(file.readframes(len(x)), np.uint8).reshape(-1, 3)
    back = (data[:, 0].astype(np.int32) | data[:, 1].astype(np.int32) << 8 | data[:, 2].astype(np.int8).astype(np.int32) << 16) / (2**23 - 1)
    assert np.max(np.abs(back - x)) < 1e-6


def test_every_technique_of_the_bow_sounds(tmp_path):
    trill = "<ornaments><trill-mark/></ornaments>"
    one = words("pizz.") + n("G4") + n("B4", head="<chord/>") + words("arco sul pont.") + n("A4") + words("ord.") + n("D5", extra="<articulations><spiccato/></articulations>") + n("B4", extra=trill)
    two = n("D5", 4, '<ornaments><tremolo type="single">3</tremolo></ornaments>') + n("D5", 4, "<technical><harmonic><natural/></harmonic></technical>") + \
        n("G4", 4, '<slide type="start"/>') + n("C5", 4, '<slide type="stop"/>')
    done = render.render(ask(written(tmp_path, ("Violin", [one, two])), "violin"), workers=2)
    assert done.notes == 9 and not done.refused
    steps = [np.sqrt(np.mean(done.sound[int((render.LEAD + 0.6 * k) * 48000):][:24000] ** 2)) for k in range(8)]
    assert min(steps) > 0.003


def test_guitar_slurs_are_made_by_the_left_hand(tmp_path):
    bar = n("E4", 4, slur("start")) + n("F#4", 4, slur("stop")) + n("G4", 4, slur("start")) + n("E4", 4, slur("stop"))
    p = played(tmp_path, bar, kind="plucked")
    bound = render._bind(p.notes, set())
    assert [(x.pitch, [b for _, b in x.bends]) for x in bound] == [(64, [2]), (67, [-3])]
    done = render.render(ask(written(tmp_path, ("Guitar", [bar])), "classical_guitar", expression=0.0), workers=2)
    for k, pitch in enumerate((64, 66, 67, 64)):
        off, repeats = heard(done.sound, render.LEAD + 0.6 * k, 0.6, pitch)
        assert abs(off) < 25 and repeats > 0.5


def test_a_slide_that_does_not_fit_the_string_is_plucked_again():
    library = Library()
    p = library.build(library.load("instrument", "folk_guitar")).plucked
    sound = render._note((p, 0, (12, 0, 0, 0, 0, 0), 2.0, 0.8, ((0.4, 5),)))
    for start, pitch in ((0.0, 52), (0.4, 57)):
        off, repeats = heard(sound, start, 0.4, pitch)
        assert abs(off) < 25 and repeats > 0.5


def test_a_staff_out_of_range_moves_by_octaves(tmp_path):
    path = written(tmp_path, ("Flute", [n("C7", 8) + n("D7", 8)]))
    done = render.render(ask(path, "cello"), workers=2)
    assert done.moved < 0 and done.moved % 12 == 0 and not done.refused
    kept = render.render(ask(written(tmp_path, ("Cello", [n("C2", 8) + n("A4", 8)])), "violin", transpose=0), workers=2)
    assert [x.pitch for x in kept.refused] == [36] and kept.notes == 1 and "left out" in kept.report()


@pytest.mark.parametrize("id_", ["grand_piano", "harpsichord"])
def test_keyboards_play_two_staves_and_are_stereo(tmp_path, id_):
    bar = n("G4", 4, "<ornaments><inverted-mordent/></ornaments>") + n("G4") + n("D5", 8) + "<backup><duration>16</duration></backup>" + n("G2", 16, voice=2, staff=2)
    pedal = '<direction><direction-type><pedal type="start"/></direction-type></direction>'
    done = render.render(ask(written(tmp_path, ("Keyboard", [(pedal if id_ == "harpsichord" else "") + bar])), id_, (1, 2)))
    assert done.sound.ndim == 2 and done.notes == 4 and done.remarks == (["pedal"] if id_ == "harpsichord" else [])


def test_room_is_stereo_and_longer(tmp_path):
    path = written(tmp_path, ("Guitar", [n("E4", 8) + n("R", 8)]))
    dry, wet = (render.render(ask(path, "classical_guitar", place=p), workers=2) for p in (render.DRY, "chamber_hall"))
    assert dry.sound.ndim == 1 and wet.sound.shape[1] == 2 and wet.seconds > dry.seconds


def test_unknown_staff_is_refused(tmp_path):
    with pytest.raises(ScoreError, match="staves from 1 to 1"):
        interpret(musicxml.read(written(tmp_path, ("Violin", [n("G4", 16)]))), [3])


def test_passages_are_not_cut_inside_a_slur(tmp_path):
    p = played(tmp_path, n("G4", 16, slur("start")), n("A4", 16, slur("stop")), n("B4", 16), n("C5", 16))
    groups = [[bowing.Bowed(**vars(x))] for x in p.notes]
    parts = bowing.cut(groups, p.bar, 100)
    assert [len(x) for x in parts] == [2, 1, 1] and all(a[-1].off <= b[0].on for a, b in pairwise(parts))


# --- the wood of the bow, and the mute

def test_the_staff_asks_for_the_wood_and_the_mute(tmp_path):
    bar = words("con sord.") + n("G4") + words("col legno battuto") + n("G4") + words("col legno tratto") + n("G4") + words("arco, senza sordino") + n("G4")
    p = played(tmp_path, bar)
    assert [(x.technique, x.mute) for x in p.notes] == [("", True), ("col legno", True), ("col legno tratto", True), ("", False)]
    assert all(x.mute for x in played(tmp_path, bar, mute=True).notes) and not any(x.mute for x in played(tmp_path, bar, mute=False).notes)
    sign = '<direction><direction-type><string-mute type="{}"/></direction-type></direction>'
    p = played(tmp_path, sign.format("on") + n("G4", 8) + sign.format("off") + n("G4", 8), technique="col legno")
    assert [(x.technique, x.mute) for x in p.notes] == [("col legno", True), ("col legno", False)]
    assert not played(tmp_path, bar, kind="plucked").notes[0].mute
    with pytest.raises(ScoreError):
        Reading(technique="spoon")


@pytest.mark.parametrize("id_, technique, softer", [("violin", "col legno", 6), ("cello", "col legno tratto", 3)])
def test_the_wood_is_in_tune_and_softer_than_the_bow(tmp_path, id_, technique, softer):
    library = Library()
    doc = library.load("instrument", id_)
    player = library.build(doc).bowed.player
    bowed = player.phrase([Note(player.open[1] + 5, 2)], 0.5)
    x = wood.render((player, technique, 1, (0, 5, 0, 0), 1.0, 1.0, ((0.5, 2),)))
    for start, pitch in ((0.0, player.open[1] + 5), (0.5, player.open[1] + 7)):
        off, repeats = heard(x, start, 0.5, pitch)
        assert abs(off) < 20 and repeats > 0.5
    level = [20 * np.log10(np.sqrt(np.mean(y[4800:43200] ** 2))) for y in (bowed, x)]
    assert level[0] - level[1] > softer


def test_the_mute_darkens_the_violin(tmp_path):
    path = written(tmp_path, ("Violin", [n("A4", 16)]))
    share, level = [], []
    for mute in (False, True):
        x = render.render(ask(path, "violin", mute=mute), workers=1).sound[24000:90000]
        assert abs(period_cents(x, 48000, 440.0)[0]) < 10
        level.append(20 * np.log10(np.sqrt(np.mean(x**2))))
        power, f = np.abs(np.fft.rfft(x)) ** 2, np.fft.rfftfreq(len(x), 1 / 48000)
        share.append(power[(f > 2000) & (f < 6000)].sum() / power.sum())
    assert share[1] < 0.5 * share[0] and level[0] - level[1] > 4
    done = render.render(ask(written(tmp_path, ("Violin", [n("A4", 8) + words("con sord.") + n("A4", 8)])), "violin", expression=0.0), workers=1)
    assert done.ways == {"with the mute": 1} and "1 with the mute" in done.report()
    assert done.notes == 2 and not done.remarks and 0.85 < np.max(np.abs(done.sound)) < 0.9
    first, second = (np.sqrt(np.mean(done.sound[int((render.LEAD + t) * 48000):][:48000] ** 2)) for t in (0.1, 1.3))
    assert 20 * np.log10(first / second) > 4


# --- pizzicato and col legno, as programs and people write them

@pytest.mark.parametrize("text, technique", [
    ("pizz.", "pizzicato"), ("Pizzicato", "pizzicato"), ("pizzicatto", "pizzicato"), ("piz.", "pizzicato"), ("(pizz.)", "pizzicato"), ("arco pizz.", "pizzicato"),
    ("col legno", "col legno"), ("con legno", "col legno"), ("Con Legno", "col legno"), ("legno", "col legno"), ("col legno batt.", "col legno"), ("c.l.", "col legno"),
    ("c. l. battuto", "col legno"), ("col l.", "col legno"), ("mit dem Holz", "col legno"), ("con legno tratto", "col legno tratto"), ("c.l.t.", "col legno tratto"),
    ("col legno gestrichen", "col legno tratto"),
    ("arco", ""), ("coll'arco", ""), ("pizz. - arco", ""), ("senza legno", ""), ("non pizz.", ""), ("legato", None), ("al tallone", None), ("cl. solo", None), ("poco rit.", None)])
def test_words_for_the_techniques(text, technique):
    assert reading.technique_of(reading.plain(text)) == technique


@pytest.mark.parametrize("text, mute", [
    ("con sordino", True), ("con sord.", True), ("Con Sordini", True), ("con sordina", True), ("col sordino", True), ("sord.", True), ("avec sourdine", True), ("mettez la sourdine", True),
    ("mit Dämpfer", True), ("muted", True), ("senza sordino", False), ("senza sord.", False), ("via sordini", False), ("ôtez la sourdine", False), ("ohne Dämpfer", False),
    ("mute off", False)])
def test_words_for_the_mute(tmp_path, text, mute):
    before = words("senza sord." if mute else "con sord.")
    assert [x.mute for x in played(tmp_path, before + n("G4", 8) + words(text) + n("G4", 8)).notes] == [not mute, mute]


def test_techniques_told_by_other_signs_than_words(tmp_path):
    def ways(*bars, **kw):
        return [x.technique for x in played(tmp_path, *bars, **kw).notes]
    hint = '<sound pizzicato="{}"/>'
    split = "<direction><direction-type><words>con </words><words>legno</words></direction-type></direction>"
    # The wood comes with "no pizzicato" for playback: it stays wood, until the bow is asked for.
    assert ways(words("pizz.", hint.format("yes")) + n("G4", 8) + words("col legno", hint.format("no")) + n("G4", 8), split + n("G4", 8) + words("", hint.format("no")) + n("G4", 8)) == \
        ["pizzicato", "col legno", "col legno", ""]
    assert ways(hint.format("yes") + n("G4", 8) + hint.format("no") + n("G4", 8)) == ["pizzicato", ""]
    assert ways(hint.format("no") + n("G4", 16), technique="col legno") == ["col legno"]
    program = '<sound><midi-instrument id="P0-I1"><midi-program>{}</midi-program></midi-instrument></sound>'
    assert ways(program.format(46) + n("G4", 8) + program.format(41) + n("G4", 8)) == ["pizzicato", ""]
    assert ways(n("G4", 8).replace("<note", '<note pizzicato="yes"', 1) + n("G4", 8)) == ["pizzicato", ""]
    assert ways(n("G4", 8, "<technical><other-technical>con legno</other-technical></technical>") + n("G4", 8)) == ["col legno", ""]
    assert ways(n("G4", 16), name="Violins pizz.") == ["pizzicato"]
    assert ways(words("con legno") + n("G4", 16), n("G4", 16), first="2") == ["col legno"]        # asked for before the first bar chosen


def test_notes_given_to_a_pizzicato_instrument(tmp_path):
    path = written(tmp_path, ("Violin", [n("G4", 8).replace("<duration>8</duration>", '<duration>8</duration><instrument id="B"/>') +
                                         n("G4", 8).replace("<duration>8</duration>", '<duration>8</duration><instrument id="A"/>')]))
    listed = "".join(f'<score-instrument id="{i}"><instrument-name>{name}</instrument-name></score-instrument>' for i, name in (("A", "Violin"), ("B", "Violin pizz.")))
    programs = "".join(f'<midi-instrument id="{i}"><midi-program>{p}</midi-program></midi-instrument>' for i, p in (("A", 41), ("B", 46)))
    path.write_text(path.read_text().replace("</part-name>", f"</part-name>{listed}{programs}"))
    assert [x.technique for x in interpret(musicxml.read(path), [1], Reading()).notes] == ["pizzicato", ""]


# --- speed
class Counting:
    """A pool that computes at once, and counts."""

    def __init__(self):
        self.jobs = []

    def map(self, work, jobs, chunksize=1):
        for job in jobs:
            self.jobs.append(job)
            yield work(job)


def test_two_plucked_notes_alike_are_computed_once():
    pool = Counting()
    assert list(render._once(pool, lambda j: j[0] * 10, [(1, "a"), (2, "b"), (1, "a"), (1, "c"), (2, "b")], 1)) == [10, 20, 10, 10, 20]
    assert pool.jobs == [(1, "a"), (2, "b"), (1, "c")]
    assert render._rounded(0.5049, ((0.1004, 2),)) == (pytest.approx(0.5), ((0.1, 2),)) and render._rounded(0.01, ())[0] == 0.05


def test_a_keyboard_is_cut_only_where_nothing_is_held():
    presses = [render.Press(0.1 + k, 0.1 + k + (3.0 if k == 13 else 0.9), 40, 1.0) for k in range(40)]
    parts = render.scenes(presses)
    assert [round(a, 2) for *_, a in parts] == [0.0, 12.05, 24.05, 36.05]
    assert sum(len(p) for p, *_ in parts) == 40 and parts[1][0][0].start == pytest.approx(0.05, abs=1e-4)
    held = render.scenes(presses, [(5.0, render.SUSTAIN, 127), (20.5, render.SUSTAIN, 0)])
    assert [round(a, 2) for *_, a in held] == [0.0, 21.05, 33.05] and len(held[0][1]) == 2 and not held[1][1]


def test_a_passage_in_tune_is_not_played_again(monkeypatch):
    takes, off = [], [12.0, 12.0]
    monkeypatch.setattr(bowing, "gestures", lambda style, notes, fixes, seed: takes.append(list(fixes)))
    monkeypatch.setattr(bowing, "tuning_errors", lambda player, x, notes: np.array(off) - takes[-1])

    class Style:
        class player:
            play = staticmethod(lambda events, end: np.zeros(10))
    notes = [bowing.Bowed(0, 1, pitch, 0, 80, string=0) for pitch in (60, 62)]
    for k, m in enumerate(notes):
        m.start, m.end, m.release = k, k + 1, 0
    copies = [[replace(m) for m in notes] for _ in range(2)]
    assert list(bowing.play_part((Style, copies[0], 0.0, 0))[3]) == [12, 12] and len(takes) == 2
    takes.clear()
    assert list(bowing.play_part((Style, copies[1], 0.0, 0, {(0, 60): 10.0, (0, 62): 9.0}))[3]) == [10, 9] and len(takes) == 1


def test_scouts_have_the_notes_that_come_back():
    class M:
        def __init__(self, pitch):
            self.string, self.pitch = 0, pitch
    parts = [[M(p) for p in part] for part in ((1,), (1, 2, 3), (2, 3), (9,), (1, 4), (4,))]
    assert bowing.scouts(parts) == [1, 4]


# --- humanization

def human(tmp_path, amount, kind="bowed", staves=(1,), bars=4, seed=1):
    out = played(tmp_path, *[n("G4", 2) * 6 + n("B4", 4) + n("D5", 4, head="<chord/>")] * bars, kind=kind)
    humanize(out, amount, kind, staves, seed)
    return out


def test_no_humanization_changes_nothing(tmp_path):
    before, after = human(tmp_path, 0.0), played(tmp_path, *[n("G4", 2) * 6 + n("B4", 4) + n("D5", 4, head="<chord/>")] * 4)
    assert before.notes == after.notes and before.seconds is before.strict
    assert Reading().human == 0.0


@pytest.mark.parametrize("amount", [0.5, 2.0])
def test_humanized_notes_stay_near_the_score(tmp_path, amount):
    out, score = human(tmp_path, amount, bars=20), human(tmp_path, 0.0, bars=20)
    ticks = sorted({x.on for x in out.notes})
    late = np.array([out.seconds(t) - out.strict(t) for t in ticks])
    assert 0.004 * amount < np.std(late) < 0.03 * amount and np.max(np.abs(late)) < 0.045 * amount
    assert abs(np.mean(late[-20:])) < 0.02 * amount                      # it does not run away from the other staves
    assert all(b > a for a, b in pairwise(out.seconds(t) for t in ticks))
    db = 20 * np.log10([a.strength / b.strength for a, b in zip(out.notes, score.notes)])
    assert 0.3 * amount < np.std(db) < 2 * amount
    assert 2 * amount < np.std([x.cents for x in out.notes]) < 8 * amount


def test_a_humanized_staff_is_always_the_same_and_unlike_another(tmp_path):
    a, b, other = human(tmp_path, 1.0), human(tmp_path, 1.0), human(tmp_path, 1.0, staves=(2,))
    assert a.notes == b.notes and a.notes != other.notes
    tick = a.notes[4].on
    assert a.seconds(tick) == b.seconds(tick) != other.seconds(tick)


def test_another_seed_is_another_player(tmp_path):
    """On the same staff, for two violins that play the same notes: their times, their instruments and their gestures."""
    a, b = human(tmp_path, 1.0), human(tmp_path, 1.0, seed=2)
    assert a.notes != b.notes and a.seconds(a.notes[4].on) != b.seconds(b.notes[4].on)
    library = Library(user=tmp_path / "none")
    doc = library.load("instrument", "violin")
    usual = instruments.build(doc, *library.parts(doc)).bowed
    players = [bowing_of(usual, 1.0, staves, seed) for staves, seed in (((1,), 1), ((1,), 1), ((1,), 2), ((2,), 1))]
    vibratos = [style.player.vibrato_rate for style, _ in players]
    assert vibratos[0] == vibratos[1] and players[0][1] == players[1][1]
    assert len(set(vibratos)) == len({gestures for _, gestures in players}) == 3
    exact, gestures = bowing_of(usual, 0.0, (1,), 2)
    assert exact is usual and gestures == players[2][1]                  # exact notes, but nobody has the hand of the next one


def test_only_bows_leave_the_pitch_and_only_keys_split_a_chord(tmp_path):
    for kind in ("bowed", "plucked", "keys"):
        notes = human(tmp_path, 1.0, kind).notes
        assert any(x.cents for x in notes) == (kind == "bowed")
        assert any(x.late for x in notes) == (kind == "keys")
        assert all(0 <= x.late < 0.02 for x in notes)


def test_humanized_plucked_notes_are_still_computed_once(tmp_path):
    assert len({x.velocity for x in human(tmp_path, 1.0, "plucked", bars=20).notes if x.pitch == 67}) <= 3 * 4       # 4: the levels of the score


def test_a_humanized_violin_plays_the_pitch_it_means(tmp_path):
    path = written(tmp_path, ("Violin", [n("A4", 8) + n("C5", 8), n("B4", 16)]))
    request = ask(path, "violin", human=1.0)
    out = interpret(musicxml.read(path), [1], request.reading, "bowed")
    humanize(out, 1.0, "bowed", (1,))
    x = render.render(request, workers=2).sound
    for k in out.notes:
        if k.pitch != 69:                                # an open string cannot move
            start = out.seconds(k.on) + render.LEAD
            assert abs(heard(x, start, out.seconds(k.off) - out.seconds(k.on), k.pitch)[0] - k.cents) < 8


# --- pedals

def pedal(kind):
    return f'<direction><direction-type><pedal type="{kind}"/></direction-type></direction>'


HARMONY = n("C3", 8) + n("G3", 8)


def feet(tmp_path, *bars, **kw):
    """[(quarter notes, pedal, down)], the time of a press taken back to the notes that it follows."""
    out = played(tmp_path, *bars, kind="keys", name="Piano", **kw)
    onsets = sorted({x.on for x in out.notes} | {out.start})
    return [(max((t for t in onsets if t <= at), default=at) / QUARTER if down else at / QUARTER, name, down) for at, name, down in out.pedals], out


def test_the_foot_presses_after_the_notes_and_lifts_with_the_next(tmp_path):
    found, out = feet(tmp_path, pedal("start") + n("C3", 8) + pedal("change") + n("G3", 8), n("C3", 8) + pedal("stop") + n("G3", 8))
    assert found == [(0, "sustain", True), (2, "sustain", False), (2, "sustain", True), (6, "sustain", False)]
    assert out.seconds(out.pedals[0][0]) == pytest.approx(pedals.AFTER, abs=0.01)
    short, out = feet(tmp_path, pedal("start") + n("C3", 1) + n("R", 7) + pedal("stop") + n("R", 8))
    assert out.pedals[0][0] < out.notes[0].off                          # a short bass note is caught


def test_a_stop_and_a_start_together_are_a_change(tmp_path):
    expected = feet(tmp_path, pedal("start") + n("C3", 8) + pedal("change") + n("G3", 8))[0]
    assert feet(tmp_path, pedal("start") + n("C3", 8) + pedal("stop") + pedal("start") + n("G3", 8))[0] == expected
    assert feet(tmp_path, pedal("start") + n("C3", 8) + pedal("start") + n("G3", 8))[0] == expected
    assert feet(tmp_path, words("Ped.") + n("C3", 8) + words("Ped.") + n("G3", 8))[0] == expected


def test_a_pedal_begun_before_the_first_bar_chosen_is_down(tmp_path):
    found, out = feet(tmp_path, pedal("start") + HARMONY, HARMONY + pedal("stop"), HARMONY, first="2")
    assert [(name, down) for _, name, down in found] == [("sustain", True), ("sustain", False)] and out.pedals[0][0] >= out.start


def test_pedals_only_given_for_playback(tmp_path):
    def hint(**kw):
        return "<sound " + " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in kw.items()) + "/>"
    found, _ = feet(tmp_path, hint(damper_pedal="yes") + n("C3", 8) + hint(damper_pedal="20") + n("G3", 8), hint(soft_pedal="yes") + HARMONY)
    assert found == [(0, "sustain", True), (2, "sustain", False), (4, "una corda", True)]
    # The printed signs win.
    assert feet(tmp_path, pedal("start") + n("C3", 8) + hint(damper_pedal="no") + n("G3", 8))[0] == [(0, "sustain", True)]


@pytest.mark.parametrize("text, meant", [("con Ped.", "free"), ("sempre con pedale", "free"), ("mit Pedal", "free"), ("Ped. simile", "free"), ("avec pédale", "free"),
                                         ("senza Ped.", "never"), ("ohne Pedal", "never"), ("Ped.", "start"), ("*", "stop"), ("\ue650", "start"), ("con brio", None), ("pedante", None)])
def test_words_for_the_pedal(text, meant):
    assert pedals.understand(text) == ([] if meant is None else [("sustain", meant)])


def test_con_pedale_follows_the_harmony(tmp_path):
    bar = n("C3", 4) + n("E3", 4) + n("G3", 4) + n("B3", 4)
    found, _ = feet(tmp_path, words("con Ped.") + n("C3", 4) + n("C4", 4) + n("C3", 4) + n("C4", 4), bar, words("senza Ped.") + bar)
    assert [at for at, _, down in found if down] == [0, 4, 5, 6, 7] and found[-1] == (8, "sustain", False)


def test_una_corda_and_the_middle_pedal(tmp_path):
    found, _ = feet(tmp_path, words("una corda") + pedal("sostenuto") + HARMONY, words("tre corde") + pedal("stop") + HARMONY)
    assert sorted(found) == [(0, "sostenuto", True), (0, "una corda", True), (4, "sostenuto", False), (4, "una corda", False)]
    assert played(tmp_path, words("una corda") + HARMONY).pedals == []         # on a violin it is something else


def test_a_jump_lifts_the_pedal(tmp_path):
    again = '<barline location="right"><repeat direction="backward"/></barline>'
    found, _ = feet(tmp_path, n("C3", 8) + pedal("start") + n("G3", 8) + again, HARMONY)
    assert [(at, down) for at, _, down in found] == [(2, True), (4, False), (6, True)]


def test_the_soft_pedal_goes_on_in_the_next_passage():
    presses = [render.Press(0.1 + k, 1.0 + k, 40, 1.0) for k in range(30)]
    parts = render.scenes(presses, [(5.0, render.UNA_CORDA, 127), (20.0, render.UNA_CORDA, 0)])
    assert [moves for _, moves, _ in parts][1][0] == (0.0, render.UNA_CORDA, 127) and not parts[2][1]


def test_the_pedal_lets_the_piano_ring(tmp_path):
    bar = n("C3", 2) + n("R", 14)
    dry, wet = (render.render(ask(written(tmp_path, ("Piano", [sign + bar, n("C6", 4) + n("R", 12)])), "grand_piano"), workers=2) for sign in ("", pedal("start")))
    level = [np.sqrt(np.mean(x.sound[int(1.2 * render.FS):int(2.0 * render.FS)] ** 2)) for x in (dry, wet)]
    assert level[1] > 20 * level[0]
    assert dry.pedals == {} and wet.pedals == {"sustain": 1} and "pedal: sustain 1 times down" in wet.report()
