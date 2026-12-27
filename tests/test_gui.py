"""The editors, driven like a person would. Needs a display: `xvfb-run python -m pytest tests/test_gui.py`."""
import copy
import json

import numpy as np
import pytest

tk = pytest.importorskip("tkinter")

from vibestrings import audition  # noqa: E402
from vibestrings.gui import editor as editor_module  # noqa: E402
from vibestrings.gui import widgets  # noqa: E402
from vibestrings.gui.app import App  # noqa: E402
from vibestrings.gui.history import History  # noqa: E402
from vibestrings.gui.sound import Worker  # noqa: E402
from vibestrings.gui.theme import ZOOMS  # noqa: E402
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
    app = App(root, Library(user=tmp_path / "presets"), FakeWorker(), FakeOutput(), zoom=100)
    root.geometry("800x600")
    settle(app)
    yield app
    root.destroy()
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
    for k in range(3):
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
    for k, type_ in enumerate(("string", "body", "instrument")):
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
