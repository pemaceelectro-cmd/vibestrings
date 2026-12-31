"""The editors, driven like a person would. Needs a display: `xvfb-run python -m pytest tests/test_gui.py`."""
import copy
import json
import wave

import numpy as np
import pytest

tk = pytest.importorskip("tkinter")

from vibestrings import audition  # noqa: E402
from vibestrings.acoustics.scene import ROOMS  # noqa: E402
from vibestrings.ensemble.layout import seats  # noqa: E402
from vibestrings.gui import editor as editor_module  # noqa: E402
from vibestrings.gui import play_tab as play_tab_module  # noqa: E402
from vibestrings.gui import score_tab as score_tab_module  # noqa: E402
from vibestrings.gui import widgets  # noqa: E402
from vibestrings.gui.app import App  # noqa: E402
from vibestrings.gui.history import History  # noqa: E402
from vibestrings.gui.sound import Worker  # noqa: E402
from vibestrings.gui.theme import ZOOMS  # noqa: E402
from vibestrings.notation.render import Result  # noqa: E402
from vibestrings.presets import bodies, fields, instruments, strings  # noqa: E402
from vibestrings.presets.library import Library  # noqa: E402


class FakeWorker:
    def __init__(self):
        self.requests, self.result = [], None

    def ask(self, request):
        self.requests.append(request)

    def answer(self):
        return self.result

    def forget(self):
        pass

    def close(self):
        pass


class FakeOutput:
    def __init__(self):
        self.played = []

    def play(self, sound):
        self.played.append(sound)

    def stop(self):
        pass


class FakeRemote:
    """The process that plays, for an instrument with two articulations."""

    def __init__(self):
        self.asked, self.pending, self.closed = [], [], False

    def ask(self, *request):
        self.asked.append(request)
        return True

    def answers(self):
        out, self.pending = self.pending, []
        return out

    def close(self):
        self.closed = True

    def ready(self, kind="bowed", controls=("dynamics", "vibrato", "sustain")):
        table = {"what": "table", "mapping": {"channel": 0, "bend": 2.0, "controls": {}, "switches": {}},
                 "controls": {**dict.fromkeys(controls, 1), "volume": 7}, "switches": {"arco legato": 48, "pizzicato": 49}}
        self.pending += [table, {"what": "loaded", "error": "", "id": "violin", "kind": kind, "lowest": 55, "highest": 103, "electric": False,
                                 "articulations": ("arco legato", "pizzicato"), "controls": controls, "tone": 1.0},
                         {"what": "audio", "error": "", "device": "Speakers", "rate": 48000, "block": 256, "output_latency": 0.01, "latency": 0.016}]

    def last(self, name):
        return [r for r in self.asked if r[0] == name][-1]


@pytest.fixture
def app(tmp_path, monkeypatch):
    def unexpected(*a, **k):
        raise AssertionError("a dialog was opened")
    monkeypatch.setattr(editor_module.simpledialog, "askstring", unexpected)
    for name in ("askyesnocancel", "askyesno", "showerror"):
        monkeypatch.setattr(editor_module.messagebox, name, unexpected)
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    problems = []
    root.report_callback_exception = lambda *error: problems.append(error)
    app = App(root, Library(user=tmp_path / "presets"), FakeWorker(), FakeOutput(), zoom=100, remote=FakeRemote())
    root.geometry("800x600")
    settle(app)
    yield app
    try:
        root.destroy()
    except tk.TclError:                              # closed by the test
        pass
    assert not problems, problems


def settle(app):
    """Let the delayed drawings happen."""
    done = []
    app.root.after(editor_module.DELAY + 40, lambda: done.append(1))
    while not done:
        app.root.update()
    app.root.update()


def turn(app, k, id_=None):
    app.book.select(k)
    editor = app.editors[k]
    if id_:
        editor.open(app.library.load(editor.type, id_))
    settle(app)
    return editor


def row(form, *path):
    return next(r for f, r in form.rows.items() if f.path == path)


def type_in(form, path, text):
    r = row(form, *path)
    r.form.current = r                                      # as the focus does, which needs a window manager
    r.var.set(text)
    return r.commit()


# --- history, without a window

def test_history_undoes_redoes_and_merges_a_slider():
    h = History({"a": 0})
    for k in range(1, 5):
        h.change("a", {"a": k}, merge="a")
    assert h.doc == {"a": 4} and h.undo() == "a" and h.doc == {"a": 0}
    assert h.redo() == "a" and h.doc == {"a": 4} and h.redo() is None
    h.mark_saved()
    h.change("a", {"a": 5}, merge="a")
    assert h.dirty and h.undo() == "a" and not h.dirty              # the saved state is a step of its own
    h.undo()
    h.change("b", {"a": 9})
    assert h.dirty and h.undo() and h.dirty                        # the saved state is gone
    assert not h.change("same", {"a": 0})


def test_history_states_do_not_share_anything():
    doc = {"a": [1]}
    h = History(doc)
    doc["a"].append(2)
    changed = copy.deepcopy(h.doc)
    changed["a"].append(3)
    h.change("x", changed)
    changed["a"].append(4)
    assert h.doc == {"a": [1, 3]}
    h.undo()
    assert h.doc == {"a": [1]}


# --- values

def every_field(lib):
    for type_, module in (("string", strings), ("body", bodies), ("instrument", instruments)):
        for entry in lib.list(type_):
            doc = lib.load(type_, entry.id)
            for _, group in module.fields(doc):
                for field in group:
                    yield field, fields.get(doc["parameters"], field.path)


def test_every_value_can_be_typed_back_and_has_a_slider_place(tmp_path):
    count = 0
    for field, value in every_field(Library(user=tmp_path)):
        if value is None or field.kind in ("choice", "flag"):
            continue
        back = widgets.understood(field, widgets.written(field, value))
        if field.kind == "text":
            assert back == value
            continue
        assert back == pytest.approx(value, rel=1e-5, abs=1e-12)
        if np.isfinite(field.high):
            assert widgets.at_fraction(field, widgets.fraction(field, value)) == pytest.approx(value, rel=0.02, abs=0.51 if field.kind == "whole" else 1e-9)
            for end, limit in ((0, field.low), (100, field.high)):
                assert widgets.at_fraction(field, end) == pytest.approx(limit, rel=0.01, abs=1e-12)
                assert widgets.understood(field, widgets.written(field, limit)) == pytest.approx(limit, rel=1e-5, abs=1e-12)
        count += 1
    assert count > 800


def test_a_comma_is_a_decimal_point_and_nonsense_is_refused():
    f = strings.COMMON[0]
    assert widgets.understood(f, " 328,5 ") == pytest.approx(0.3285)
    for text in ("", "abc", "nan", "inf", "1e9", "-3"):
        with pytest.raises(fields.PresetError):
            widgets.understood(f, text)


@pytest.mark.parametrize("text, midi", [("A4", 69), ("c-1", 0), ("F#3", 54), ("Bb2", 46), ("60", 60)])
def test_note_names(text, midi):
    assert audition.note_number(text) == midi
    assert audition.note_number(audition.note_name(midi)) == midi


# --- the window

def test_typing_undo_redo_and_the_derived_values(app):
    e = turn(app, 0, "violin_g3")
    tension = e.string.tension
    assert type_in(e.form, ("length_m",), "340")
    settle(app)
    assert e.doc["parameters"]["length_m"] == pytest.approx(0.34) and e.string.tension > tension
    app.undo()
    assert e.doc["parameters"]["length_m"] == 0.328 and row(e.form, "length_m").var.get() == "328"
    assert e.string.tension == tension
    app.redo()
    assert e.doc["parameters"]["length_m"] == pytest.approx(0.34)


def test_a_refused_value_changes_nothing_and_says_why(app):
    e = turn(app, 0, "violin_g3")
    before = copy.deepcopy(e.doc)
    assert not type_in(e.form, ("length_m",), "9999")
    assert "outside" in app.status.cget("text") and e.doc == before and e.history.at == 0
    assert not e.save()                                     # the wrong text is still in the entry
    row(e.form, "length_m").commit(leaving=True)
    assert row(e.form, "length_m").var.get() == "328"


def test_a_slider_drag_is_one_step(app):
    e = turn(app, 1, "violin")
    r = row(e.form, "length_m")
    r.form.new_gesture()
    for x in (12, 14, 16, 18):
        r._slid(str(x))
    settle(app)
    assert e.history.at == 1 and e.doc["parameters"]["length_m"] != 0.321
    app.undo()
    assert e.doc == app.library.load("body", "violin")


def test_a_factory_preset_is_saved_as_a_copy_and_then_in_place(app, monkeypatch):
    e = turn(app, 0, "violin_g3")
    type_in(e.form, ("length_m",), "330")
    monkeypatch.setattr(editor_module.simpledialog, "askstring", lambda *a, **k: k["initialvalue"])
    assert e.save() and e.doc["id"] == "violin_g3_mine" and not e.history.dirty
    type_in(e.form, ("length_m",), "331")
    assert e.history.dirty and e.save()
    again = Library(user=app.library.user)
    assert again.load("string", "violin_g3_mine") == e.doc
    assert again.load("string", "violin_g3")["parameters"]["length_m"] == 0.328
    # At once in the list of the instruments
    other = turn(app, 2, "violin")
    choice = row(other.row, "string")
    assert "violin_g3_mine" in choice.field.choices
    choice.form.changed(choice.field, "violin_g3_mine")
    assert other.strings[0].length == pytest.approx(0.331)


def test_leaving_unsaved_changes_asks(app, monkeypatch):
    e = turn(app, 0, "violin_g3")
    type_in(e.form, ("length_m",), "330")
    asked = []
    monkeypatch.setattr(editor_module.messagebox, "askyesnocancel", lambda *a, **k: asked.append(1))
    e.menu.current(3)
    e._chosen(None)
    assert asked and e.doc["id"] == "violin_g3" and e.history.dirty
    app.close()                                             # cancelled too: the window stays
    assert app.root.winfo_exists() and len(asked) == 2


@pytest.mark.parametrize("id_", ["violin", "classical_guitar", "grand_piano", "harpsichord"])
def test_an_edited_mode_stays_when_the_size_changes(app, id_):
    e = turn(app, 1, id_)
    key, values, _ = e.computed[5]
    e.selected = "computed", key
    e._mode_form()
    settle(app)
    assert type_in(e.mode, ("frequency_hz",), f"{values[0] * 1.02:.6g}")
    assert type_in(e.mode, ("q",), "88")
    settle(app)
    assert e.items[e.tree.selection()[0]] == ("computed", key)
    assert type_in(e.form, ("length_m",), f"{e.doc['parameters']['length_m'] * e.form.rows[row(e.form, 'length_m').field].field.scale * 0.9:.6g}")
    settle(app)
    now, edited = next((v, x) for k, v, x in e.computed if k == key)
    assert edited and now[0] == pytest.approx(values[0] * 1.02, rel=1e-5) and now[1] == 88
    e._release()
    settle(app)
    assert not any(x for *_, x in e.computed) and e.doc["parameters"]["edited_modes"] == []
    for _ in range(4):
        app.undo()
    settle(app)
    assert e.doc == app.library.load("body", id_)


def test_modes_are_added_and_deleted(app):
    e = turn(app, 1, "violin")
    e._add()
    settle(app)
    assert len(e.doc["parameters"]["modes"]) == 6 and e.selected == ("entered", 5)
    e._remove()
    settle(app)
    assert e.doc == app.library.load("body", "violin")


def test_windings_and_plain_strings(app):
    e = turn(app, 0, "bass_e1")
    e._add()
    assert len(e.doc["parameters"]["construction"]["windings"]) == 3
    e._remove(), e._remove(), e._remove()
    assert len(e.doc["parameters"]["construction"]["windings"]) == 1 and "at least one" in app.status.cget("text")
    e = turn(app, 0, "nylon_g3")
    tension = e.string.tension
    e._solid("steel")
    assert e.string.tension / tension == pytest.approx(7850 / 1070, rel=0.02)


def test_strings_of_an_instrument(app):
    e = turn(app, 2, "classical_guitar")
    assert type_in(e.row, ("open_note",), "D2")
    assert e.doc["parameters"]["strings"][0]["open_note"] == 38
    low = e.strings[0].tension
    app.undo()
    assert e.strings[0].tension / low == pytest.approx(2 ** (4 / 12), rel=0.01)
    assert not type_in(e.row, ("open_note",), "C5")          # above the next string
    e._add()
    assert len(e.strings) == 7 and e.selected == 6
    e._remove()
    assert len(e.strings) == 6
    e = turn(app, 2, "split_coil_bass")
    e._add()
    assert len(e.strings) == 4 and "one coil per string" in app.status.cget("text")


def test_slap_shows_the_frets_and_can_be_undone(app):
    e = turn(app, 2, "two_coil_bass")
    titles = lambda: [title for title, _ in e.form.groups]
    assert "Fingerboard" not in titles()
    technique = row(e.form, "pluck", "technique")
    technique.entry.current(1)
    technique._chosen(None)
    assert e.doc["parameters"]["pluck"]["technique"] == "slap" and "Fingerboard" in titles()
    assert type_in(e.form, ("fingerboard", "fret_height_m"), "1")
    app.undo()
    app.undo()
    assert "Fingerboard" not in titles() and not e.history.dirty


@pytest.mark.parametrize("zoom", [100, ZOOMS[-1]])
def test_everything_can_be_reached_at_800_by_600(app, zoom):
    """Bars are inside the window without overlap, and the rest is inside scrolled frames."""
    app.set_zoom(zoom)
    for k in range(5):
        turn(app, k)
        assert (app.root.winfo_width(), app.root.winfo_height()) == (800, 600)
        for bar in (app.tools, app.listen):
            boxes = [(c.winfo_x(), c.winfo_y(), c.winfo_x() + c.winfo_width(), c.winfo_y() + c.winfo_height()) for c in bar.winfo_children()]
            assert all(0 <= a and c <= bar.winfo_width() and d <= bar.winfo_height() for a, _, c, d in boxes)
            for i, p in enumerate(boxes):
                assert all(p[2] <= q[0] or q[2] <= p[0] or p[3] <= q[1] or q[3] <= p[1] for q in boxes[i + 1:])
        book, listen = app.book, app.listen
        assert book.winfo_y() + book.winfo_height() <= listen.winfo_y() and app.status.winfo_y() + app.status.winfo_height() <= 600
        for pane in app.editors[k].panes.panes():
            frame = app.root.nametowidget(pane)
            assert frame.winfo_height() >= 60
            region = [float(v) for v in frame.canvas.cget("scrollregion").split()]
            assert region[2] >= frame.inside.winfo_reqwidth() and region[3] >= frame.inside.winfo_reqheight()


def test_every_preset_opens(app):
    for k, type_ in enumerate(("string", "body", "instrument", "ensemble", "microphones")):
        for entry in app.library.list(type_):
            editor = turn(app, k, entry.id)
            assert not editor.history.dirty
            assert app.status.cget("text") == ""


def test_files_given_to_someone_and_opened(app, tmp_path):
    e = turn(app, 2, "cello")
    assert e.write_file(tmp_path / "x.instrument.json")
    assert json.loads((tmp_path / "x.instrument.json").read_text(encoding="utf-8"))["embedded"][0]["type"] == "string"
    assert e.load_file(tmp_path / "x.instrument.json") and e.doc == app.library.load("instrument", "cello")
    (tmp_path / "bad.instrument.json").write_text("[]")
    assert not e.load_file(tmp_path / "bad.instrument.json") and "Cannot open" in app.status.cget("text")


# --- listening

def test_unsaved_changes_are_heard(app):
    e = turn(app, 0, "violin_g3")
    type_in(e.form, ("length_m",), "300")
    app.gestures[1].invoke()
    app.play("note")
    request = app.worker.requests[-1]
    assert request.strings["violin_g3"]["parameters"]["length_m"] == pytest.approx(0.3) and request.string == 0
    e = turn(app, 1, "violin")
    type_in(e.form, ("length_m",), "300")
    app.play("phrase")
    assert app.worker.requests[-1].body["parameters"]["length_m"] == pytest.approx(0.3)
    assert app.worker.requests[-1].gesture == "pluck"


def test_the_bow_comes_back_after_a_plucked_instrument(app):
    turn(app, 2, "violin")
    assert app.gesture.get() == "bow"
    turn(app, 2, "classical_guitar")
    assert app.gesture.get() == "pluck" and app.gestures[0].instate(["disabled"])
    turn(app, 2, "violin")
    assert app.gesture.get() == "bow"


def test_two_sounds_are_compared(app):
    turn(app, 0)
    for k in (1, 2):
        app.worker.result = np.full(4, k), None
        app.play("note")
        settle(app)
    app.previous()
    app.previous()
    assert [int(x[0]) for x in app.output.played] == [1, 2, 1, 2]
    app.worker.result = None, "no luck"
    app.play("note")
    settle(app)
    assert app.status.cget("text") == "No luck" and len(app.output.played) == 4


def test_a_string_without_instrument_takes_the_nearest_place(app):
    e = turn(app, 0, "gut_a3")
    request = e.request(app.host_id(), what="note", gesture="pluck")
    assert request.instrument["parameters"]["strings"][request.string]["string"] == "gut_a3"
    instruments.build(request.instrument, request.strings, request.body)


def test_the_worker_answers_the_newest_request(app):
    import time
    e = turn(app, 0, "violin_g3")
    worker = Worker()
    try:
        worker.ask(e.request("violin", what="note", note=200, gesture="pluck"))
        worker.ask(e.request("violin", what="note", gesture="pluck"))
        end = time.monotonic() + 90
        while (answer := worker.answer()) is None and time.monotonic() < end:
            time.sleep(0.05)
    finally:
        worker.close()
    sound, error = answer
    assert error is None and sound.dtype == np.float32 and np.max(np.abs(sound)) == pytest.approx(audition.PEAK)


# --- ensembles and microphones

class At:
    """A place on a plan, for the mouse."""

    def __init__(self, plan, x, y):
        self.x, self.y = plan.at(x, y)


def drag(app, plan, start, end):
    plan._press(At(plan, *start))
    for part in (0.3, 0.6, 1.0):
        plan._drag(At(plan, *(a + part * (b - a) for a, b in zip(start, end))))
        app.root.update()
    plan._release(None)


def test_a_player_is_moved_on_the_plan(app):
    e = turn(app, 3, "string_quartet")
    x, y, z = seats(e.scene)["viola"][0]
    drag(app, e.plan, (x, y), (x + 1, y - 0.5))
    assert seats(e.scene)["viola"][0] == pytest.approx((x + 1, y - 0.5, z), abs=0.03)
    assert e.section == 2 and type_in(e.player, ("seat_m", 2), "1.6") and seats(e.scene)["viola"][0][2] == 1.6
    app.undo()
    app.undo()                                       # the whole drag is one step
    assert not e.history.dirty and seats(e.scene)["viola"][0] == (x, y, z)
    app.redo()
    e.usual.invoke()
    assert "musicians" not in e.sections[2] or not e.sections[2]["musicians"]
    before = e.doc
    drag(app, e.plan, (x, y), (0.1, y))              # through the wall: it stays where it still fitted
    assert "does not fit" in app.status.cget("text").lower() and app.library.scene(e.doc) and before["id"] == e.doc["id"]


def test_sections_are_added_changed_and_removed(app):
    e = turn(app, 3, "chamber_orchestra")
    type_in(e.row, ("players",), "5")
    type_in(e.row, ("id",), "first")
    e.tree.selection_set("3")
    settle(app)
    type_in(e.row, ("id",), "low")
    assert e.sections[4]["doubles"]["section"] == "low" and e.scene.players == 21
    e.add.invoke()
    assert len(e.sections) == 6 and e.sections[5]["id"] == "low_2" and e.section == 5
    doubles = row(e.row, "doubles", "section")
    doubles.entry.current(1)
    doubles._chosen(None)
    assert e.sections[5]["doubles"] == {"section": "first", "semitones": 0} and row(e.row, "doubles", "semitones")
    e.section, e.rank = 0, None
    e.refresh()
    e.remove.invoke()
    assert "doubles" not in e.sections[4] and [s["id"] for s in e.sections][:2] == ["violin_2", "viola"]


def test_the_room_can_be_changed(app):
    e = turn(app, 3, "string_quartet")
    size = row(e.form, "room", "size_m", 2)
    assert type_in(e.form, ("room", "size_m", 2), "6") and e.scene.room.height == 6.0
    type_in(e.form, ("room", "size_m", 0), "2")
    assert "fit" in app.status.cget("text") and e.scene.room.width == 12.3 and size.value == 6
    space = row(e.form, "room", "space")
    space.entry.current(2)
    space._chosen(None)
    assert e.scene.room == ROOMS["concert_hall"]


def test_microphones_are_moved_turned_and_mixed(app):
    e = turn(app, 4, "hall_decca")
    turn(app, 3, "symphonic_strings")
    turn(app, 4)
    assert e.scene.players == 46 and not e.problem
    x, y = e.scene.conductor
    drag(app, e.plan, (x, y + 0.8), (x + 1, y + 2))
    assert e.array["position_m"] == pytest.approx([1.0, 2.0, 3.3], abs=0.05)
    next(b for b in e.buttons.winfo_children() if "each" in b.cget("text")).invoke()
    assert [s["name"] for s in e.spots] == [s.name for s in e.scene.sections] and all(0 < s["delay_s"] < 0.03 for s in e.spots)
    e.tree.selection_set("4")
    settle(app)
    assert e.selected == 4 and type_in(e.row, ("gain_db",), "-3") and e.spots[1]["gain_db"] == -3
    mark = next(m for m in e.plan.marks if m.key == 1)
    u, v = e.plan._handle(mark)
    e.plan._press(type("E", (), {"x": u, "y": v}))
    a = e.plan.at(mark.x, mark.y)
    e.plan._drag(type("E", (), {"x": a[0] + 50, "y": a[1]}))
    e.plan._release(None)
    assert e.spots[1]["yaw_deg"] == 90
    kind = row(e.form, "array", "kind")
    kind.entry.current(6)
    kind._chosen(None)
    assert e.array["kind"] == "Mid-Side" and len(e.array["channels"]) == 2 and len(e.spots) == 5 and row(e.form, "array", "width")
    assert e.remove.instate(["!disabled"])
    e.remove.invoke()
    assert len(e.spots) == 4


def test_an_ensemble_is_heard_through_the_microphones_on_the_screen(app):
    turn(app, 3, "string_quartet")
    e = turn(app, 4, "hall_xy")
    type_in(e.form, ("array", "gain_db"), "-2")
    app.play("phrase")
    r = app.worker.requests[-1]
    assert r.ensemble["id"] == "string_quartet" and r.microphones["parameters"]["array"]["gain_db"] == -2 and set(r.instruments) == {"violin", "viola", "cello"}
    e.app.host.current(app.host_ids.index("symphonic_strings"))
    app.host.event_generate("<<ComboboxSelected>>")
    settle(app)
    assert e.scene.players == 46
    q = turn(app, 3)
    app.host.current(app.host_ids.index("cello"))
    app.play("note")
    assert app.worker.requests[-1].section == "cello" and app.worker.requests[-1].microphones["id"] == q.doc["references"]["microphones"]


def test_microphones_outside_of_the_room_are_told(app):
    turn(app, 3, "string_quartet")
    e = turn(app, 4, "chamber_ortf")
    assert type_in(e.form, ("array", "position_m", 2), "12")
    assert "do not fit" in e.problem
    app.play("phrase")
    assert not app.worker.requests and "do not fit" in app.status.cget("text")


def test_an_ensemble_being_computed_can_be_stopped(app):
    import time
    from pathlib import Path
    e = turn(app, 3, "duo")
    worker = Worker()
    try:
        worker.ask(e.request(None, what="note"))
        end = time.monotonic() + 60
        while worker.answer() is None and not worker.news and time.monotonic() < end:
            time.sleep(0.02)
        assert "2 musicians" in worker.news
        process, folder = worker.process, Path(worker.folder)
        worker.forget()
        assert not process.is_alive() and not folder.exists() and worker.answer() is None
    finally:
        worker.close()


# --- live playing

@pytest.fixture
def live(app):
    """The « Play » tab with an instrument that plays."""
    app.book.select(app.live)
    settle(app)
    app.live.remote.pending.append({"what": "devices", "outputs": ["Speakers (WASAPI)", "Speakers (MME)"], "inputs": ["Keys"], "problem": "", "midi_problem": ""})
    settle(app)
    app.live.toggle()
    app.live.remote.ready()
    settle(app)
    return app.live


def test_play_tab_starts_the_instrument_as_it_is_shown(app, live):
    remote = live.remote
    assert remote.asked[0] == ("devices",) and live.input.get() == "Keys"
    names = [r[0] for r in remote.asked]
    assert names.index("audio") < names.index("load") and remote.last("load")[1]["id"] == app.editors[2].doc["id"]
    assert remote.last("midi") == ("midi", "Keys") and live.start.cget("text") == "■ Stop"
    app.editors[2].edit("name", lambda doc: doc.update(name="Changed"))
    settle(app)
    assert live.start.cget("text") == "▶ Play the changes"
    app.undo()
    live.toggle()
    assert remote.asked[-1] == ("unload",) and live.start.cget("text") == "▶ Start"


def test_play_tab_fits_a_small_window(app, live):
    app.root.update()
    for widget in (live.start, live.keys, live.meter, live.block):
        assert widget.winfo_ismapped() and widget.winfo_rootx() + widget.winfo_width() <= app.root.winfo_rootx() + app.root.winfo_width() + 1
        assert widget.winfo_rooty() + widget.winfo_height() <= app.root.winfo_rooty() + app.root.winfo_height() + 1
    app.set_zoom(150)
    settle(app)
    app.set_zoom(100)


def test_virtual_keyboard(app, live):
    keys, remote = live.keys, live.remote
    assert (keys.low, keys.high) == (48, 103)
    box = keys.coords(keys.items[69])
    x, soft, loud = (box[0] + box[2]) / 2, 0.70 * box[3], 0.98 * box[3]
    assert keys.note_at(x, loud)[0] == 69 and keys.note_at(x, loud)[1] > keys.note_at(x, soft)[1]
    keys.event_generate("<ButtonPress-1>", x=int(x), y=int(loud))
    assert remote.last("play")[1:3] == ("on", 69) and 69 in keys.down
    other = keys.coords(keys.items[71])
    keys.event_generate("<B1-Motion>", x=int((other[0] + other[2]) / 2), y=int(loud))
    assert [r[1:3] for r in remote.asked[-2:]] == [("on", 71), ("off", 69)]
    keys.event_generate("<ButtonRelease-1>")
    assert remote.last("play")[1:] == ("off", 71) and not keys.down
    live.press(49, 90)                               # a silent key
    assert remote.last("play")[1:] == ("articulation", "pizzicato") and live.articulation.get() == "pizzicato"


class Key:
    state = 0

    def __init__(self, widget, keysym):
        self.widget, self.keysym = widget, keysym


def test_keys_of_the_computer(app, live):
    remote = live.remote
    live.octave = 4
    live._key_down(Key(live, "a"))
    live._key_down(Key(live, "a"))                   # the system repeats it
    assert [r for r in remote.asked if r[:2] == ("play", "on")] == [("play", "on", 60, 90)]
    live._key_up(Key(live, "a"))
    live._key_down(Key(live, "a"))                   # as X11 repeats it
    settle(app)
    assert not [r for r in remote.asked if r[:2] == ("play", "off")]
    live._key_up(Key(live, "a"))
    settle(app)
    assert remote.last("play") == ("play", "off", 60)
    live._key_down(Key(live, "Prior"))
    live._key_down(Key(live, "q"))                   # the same key on a French keyboard
    assert remote.last("play")[2] == 72
    app.stop()
    assert remote.last("play") == ("play", "panic") and not live.typed
    count = len(remote.asked)
    live._key_down(Key(live.rows["control", "volume"][1], "a"))          # typing in an entry plays nothing
    app.book.select(0)
    settle(app)
    live._key_down(Key(app.editors[0], "a"))
    assert not [r for r in remote.asked[count:] if r[:2] == ("play", "on")]


def test_controls_learn_and_typed_controllers(app, live):
    remote = live.remote
    slider, entry, learn = live.rows["control", "dynamics"]
    slider.set(0.9)
    assert remote.last("play") == ("play", "control", "dynamics", 0.9)
    learn.invoke()
    assert remote.asked[-1] == ("learn", "control", "dynamics") and learn.cget("text") == "Waiting…"
    learn.invoke()
    assert remote.asked[-1] == ("learn", None, "dynamics")
    entry.delete(0, "end")
    entry.insert(0, "11")
    live._typed("control", "dynamics")
    assert remote.asked[-1] == ("assign", "control", "dynamics", 11)
    entry.delete(0, "end")
    entry.insert(0, "200")
    live._typed("control", "dynamics")
    assert remote.asked[-1] == ("assign", "control", "dynamics", 11) and "0 to 119" in app.status.cget("text")
    remote.pending.append({"what": "status", "playing": True, "load": 0.3, "top": 0.5, "xruns": 2, "late": 0, "peak": 0.1, "strings": 4, "refused": 1,
                           "dropped": 0, "faults": 0, "failure": "", "bent": 0, "recent": [("refused", 30)],
                           "notes": [("control", "dynamics", 0.2), ("on", 69, 80), ("articulation", "pizzicato")]})
    count = len(remote.asked)
    live._poll()
    assert slider.get() == pytest.approx(0.2) and len(remote.asked) == count        # moved by the keyboard: not sent back
    assert 69 in live.keys.down and live.articulation.get() == "pizzicato"
    assert "Delay 16 ms" in live.meter.cget("text") and "Dropouts 2" in live.meter.cget("text")
    assert "not played" in app.status.cget("text")


def test_live_settings_are_kept(app, live, tmp_path):
    live.device.set("Speakers (MME)")
    live.block.set("128")
    live.channel.current(3)
    live._mapping()
    app.close()
    kept = json.loads((tmp_path / "preferences.json").read_text(encoding="utf-8"))["live"]
    assert (kept["device"], kept["block"], kept["input"], kept["mapping"]["channel"]) == ("Speakers (MME)", 128, "Keys", 3)
    assert live.remote.closed
    again = App(tk.Tk(), app.library, FakeWorker(), FakeOutput(), remote=FakeRemote())
    assert again.live.block.get() == "128" and again.live.mapping.channel == 3
    again.close()


def test_export_to_the_plugin(app, live, monkeypatch, tmp_path):
    asked, path = [], str(tmp_path / "mine.vsinst")
    monkeypatch.setattr(play_tab_module.filedialog, "asksaveasfilename", lambda **kw: asked.append(kw) or path)
    monkeypatch.setattr(play_tab_module, "FOLDER", tmp_path / "instruments")
    remote, doc = live.remote, app.editors[2].doc
    live.export.invoke()
    assert asked[0]["initialdir"] == tmp_path / "instruments" and (tmp_path / "instruments").is_dir()
    assert asked[0]["initialfile"] == doc["id"] + ".vsinst"
    assert remote.last("export") == ("export", path, doc, *app.library.parts(doc)) and live.loaded is not None      # it goes on playing
    assert live.export.instate(["disabled"]) and live.start.instate(["disabled"])
    remote.pending.append({"what": "exported", "path": path, "error": "", "size": 560000})
    settle(app)
    assert live.export.instate(["!disabled"]) and live.start.instate(["!disabled"]) and "0.6 MB" in app.status.cget("text")
    app.editors[2].edit("name", lambda doc: doc.update(name="Changed"))
    settle(app)
    live.export.invoke()                             # not the one that plays: it is prepared in silence
    assert remote.asked[-2:-1] == [("unload",)] and remote.last("export")[2]["name"] == "Changed" and live.loaded is None
    remote.pending.append({"what": "exported", "path": path, "error": "no room on the disk"})
    settle(app)
    assert "no room on the disk" in app.status.cget("text") and not live.exporting
    monkeypatch.setattr(play_tab_module.filedialog, "asksaveasfilename", lambda **kw: "")
    count = len(remote.asked)
    live.export.invoke()
    assert not any(r[0] == "export" for r in remote.asked[count:]) and not live.exporting


def test_play_tab_says_what_went_wrong(app, live):
    live.remote.pending += [{"what": "audio", "error": "the audio output cannot be opened: busy"}]
    settle(app)
    assert "busy" in app.status.cget("text") and live.meter.cget("text") == "No sound"
    live.remote.pending += [{"what": "gone"}]
    settle(app)
    assert live.loaded is None and live.start.cget("text") == "▶ Start"


MUSIC = """<score-partwise version="4.0"><work><work-title>Two staves</work-title></work>
<part-list><score-part id="P1"><part-name>Cello</part-name></score-part><score-part id="P2"><part-name>Piano</part-name></score-part></part-list>
<part id="P1"><measure number="1"><attributes><divisions>1</divisions></attributes>
<note><pitch><step>C</step><octave>3</octave></pitch><duration>4</duration></note></measure></part>
<part id="P2"><measure number="1"><attributes><divisions>1</divisions><staves>2</staves></attributes>
<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><staff>1</staff></note><backup><duration>4</duration></backup>
<note><pitch><step>C</step><octave>2</octave></pitch><duration>4</duration><staff>2</staff></note></measure></part></score-partwise>"""


@pytest.fixture
def score(app, tmp_path, monkeypatch):
    path = tmp_path / "two.musicxml"
    path.write_text(MUSIC, encoding="utf-8")
    monkeypatch.setattr(score_tab_module.filedialog, "askopenfilename", lambda **kw: str(path))
    app.score.worker = FakeWorker()                  # its own, apart from the one of the editors
    app.book.select(app.score)
    settle(app)
    assert app.score.wav.instate(["disabled"])
    app.score.open_button.invoke()
    settle(app)
    return app.score


def test_score_tab_proposes_the_instrument_of_the_staff(app, score):
    assert len(score.tree.get_children()) == 3 and score.chosen() == (1,) and score._instrument() == "cello"
    score.tree.selection_set("2", "3")
    settle(app)
    request = score.request()
    assert request.staves == (2, 3) and score._instrument() == "grand_piano" and request.instrument["id"] == "grand_piano"
    score._choose_instrument("harpsichord")
    score.instrument.event_generate("<<ComboboxSelected>>")
    settle(app)
    score.tree.selection_set("1")
    settle(app)
    assert score._instrument() == "harpsichord"      # chosen by hand: it stays


def test_score_tab_writes_a_24_bit_file(app, score, monkeypatch, tmp_path):
    asked, path = [], tmp_path / "out.wav"
    monkeypatch.setattr(score_tab_module.filedialog, "asksaveasfilename", lambda **kw: asked.append(kw) or str(path))
    score.first.insert(0, "1")
    score.speed.delete(0, "end")
    score.speed.insert(0, "90,5")
    assert score.human.get() == "50"
    score.human.delete(0, "end")
    score.human.insert(0, "80")
    score.way.set("Col legno, struck")
    score.mute.set("On")
    score.wav.invoke()
    assert asked[0]["initialfile"] == "two_01_cello.wav" and score.wav.instate(["disabled"])
    reading = score.worker.requests[0].reading
    assert (reading.first, reading.last, reading.transpose, reading.pace) == ("1", None, None, 0.905)
    assert (reading.technique, reading.mute, reading.human, reading.seed) == ("col legno", True, 0.8, 1)
    score.worker.result = Result(np.zeros(4800, np.float32), 1), None
    settle(app)
    with wave.open(str(path)) as f:
        assert (f.getframerate(), f.getsampwidth(), f.getnchannels()) == (48000, 3, 1)
    assert "out.wav" in app.status.cget("text") and score.wav.instate(["!disabled"])
    score.listen.invoke()                            # the same: it is not computed again
    assert len(score.worker.requests) == 1 and len(app.output.played) == 1


def test_a_bar_shows_how_far_the_work_is(app, score):
    from vibestrings.progress import Step
    assert not app.bar.winfo_manager()
    score.listen.invoke()
    assert app.bar.winfo_manager() and str(app.bar.cget("mode")) == "indeterminate"
    score.worker.news = Step("Passage 2 of 5 played", 0.4)
    settle(app)
    assert str(app.bar.cget("mode")) == "determinate" and app.bar.cget("value") == pytest.approx(40) and app.percent.cget("text") == "40 %"
    assert app.status.cget("text") == "Passage 2 of 5 played…"
    app.stop()
    assert not app.bar.winfo_manager() and not app.percent.winfo_manager()
    app.live.wanted = "x"                            # an instrument being prepared
    app.live._on_progress({"what": "progress", "text": "strings, 1 of 6", "share": 0.1})
    assert app.bar.cget("value") == pytest.approx(10) and "strings, 1 of 6" in app.status.cget("text")
    app.live.wanted = None
    app.error("No room")
    assert not app.bar.winfo_manager()
    app.live._on_progress({"what": "progress", "text": "late", "share": 0.2})
    assert app.status.cget("text") == "No room"


def test_score_tab_says_what_went_wrong(app, score, monkeypatch, tmp_path):
    score.speed.delete(0, "end")
    score.speed.insert(0, "fast")
    score.listen.invoke()
    assert "Speed" in app.status.cget("text") and not score.worker.requests
    score.speed.delete(0, "end")
    score.listen.invoke()
    score.worker.result = None, "bar 99 is not in the score"
    settle(app)
    assert "99 is not in the score" in app.status.cget("text") and score.listen.instate(["!disabled"])
    score.worker.result = None
    score.listen.invoke()
    app.stop()
    assert score.asked is None and score.listen.instate(["!disabled"])
    bad = tmp_path / "bad.xml"
    bad.write_text("<html/>")
    score.load(str(bad))
    assert "bad.xml" in app.status.cget("text") and score.score.title == "Two staves"
