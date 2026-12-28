"""What surrounds the strings in the plug-in: the players of an ensemble and the room, as a host hears them in an offline render."""
import numpy as np
import pytest

from test_cpp_engine import built, files, in_cpp  # noqa: F401

HALL, ROOM_LEVEL, ARRAY, BACK, HEIGHT, ANGLE, DISTANCE, PLAYERS, DIFFERENCES, TOGETHER = range(14, 24)          # adapters/Assignments.h
VARIATION = 25
STILL = [(0, "controller", 77, 0)]


def scene(built, path, messages, end, folder, rate=48000, block=256, kind="fast"):  # noqa: F811
    """messages: (sample, words of tools/play_scene.cpp). Without round robin, unless they ask for it."""
    messages = [(0, "set", VARIATION, 0), *messages]
    (folder / "scene.txt").write_text("\n".join(" ".join(map(str, m)) for m in [*messages, (end, "end")]) + "\n")
    run = built("play_scene", path, folder / "scene.txt", folder / "scene.f64", rate, block, kind=kind)
    assert run.returncode == 0, run.stdout + run.stderr[-3000:]
    return np.fromfile(folder / "scene.f64").reshape(-1, 2)


def level(x):
    return 10 * np.log10(np.mean(np.square(x)) + 1e-30)


def start(x):
    return np.argmax(np.abs(x) > 1e-3 * np.max(np.abs(x)))


@pytest.mark.parametrize("kind, note", [("bowed", 62), ("electric", 45), ("piano", 60)])
def test_one_player_without_a_room_is_the_instrument(built, files, tmp_path, kind, note):  # noqa: F811
    """Not one bit changes for the sessions made before there were rooms."""
    path = files(kind)
    controls = {"bowed": [("vibrato", 0.0), ("vibrato rate", 0.5), ("bow place", 0.5)], "electric": [("vibrato", 0.0), ("vibrato rate", 0.5)]}.get(kind, [])
    wanted = in_cpp(built, path, [*((0, ("control", *c)) for c in controls), (0, ("on", note, 90))], 24000, tmp_path)[:24000]
    np.testing.assert_array_equal(scene(built, path, [(0, "on", note, 90)], 24000, tmp_path), wanted)


def test_players_without_differences_are_the_same_player(built, files, tmp_path):  # noqa: F811
    """Their bodies are solved again for each: the start of the bow must stay what it was."""
    def play(*settings):
        return scene(built, files("bowed"), [*((0, "set", *s) for s in settings), (0, "on", 62, 90)], 2400, tmp_path).sum(1)

    one, two = play(), play((PLAYERS, 2), (DIFFERENCES, 0), (TOGETHER, 1))
    share = (one @ two) / (one @ one)
    assert np.max(np.abs(two - share * one)) < 2e-3 * np.max(np.abs(two))


def test_players_differ_but_play_together(built, files, tmp_path):  # noqa: F811
    """Six violins: nobody before the key, wider than one, as loud as one, and in tune."""
    note, end = 73, 144000
    one = scene(built, files("bowed"), [*STILL, (0, "on", note, 90)], end, tmp_path)
    many = scene(built, files("bowed"), [*STILL, (0, "set", PLAYERS, 6), (0, "on", note, 90)], end, tmp_path)
    assert start(one[:, 0]) - 64 <= start(many.sum(1)) < start(one[:, 0]) + 2400
    assert np.array_equal(one[:, 0], one[:, 1])
    left, right = many[48000:].T
    assert np.corrcoef(left, right)[0, 1] < 0.95

    def tune(x):                                       # cents: middle and width of the fundamental
        f0, power = 440 * 2 ** ((note - 69) / 12), np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
        cents = 1200 * np.log2(np.maximum(np.arange(len(power)) * 48000 / len(x), 1) / f0)
        near = np.abs(cents) < 40
        cents, power = cents[near], power[near] / power[near].sum()
        return cents @ power, np.sqrt((cents - cents @ power) ** 2 @ power)

    (middle, width), (centre, spread) = tune(one[48000:, 0]), tune(left + right)
    assert abs(centre - middle) < 8 and width + 1 < spread < 12


def test_the_room_surrounds_the_sound(built, files, tmp_path):  # noqa: F811
    """About 5 dB less than without it, for its peaks; a tail as long as the hall is large; nothing but the direct sound when the room is turned down."""
    stops = [(0, "on", 64, 90), (0, "on", 69, 90), (24000, "off", 64), (24000, "off", 69)]
    dry = scene(built, files("bowed"), [*STILL, *stops], 96000, tmp_path)
    tails = []
    for hall in (1, 2, 3, 4):
        wet = scene(built, files("bowed"), [*STILL, (0, "set", HALL, hall), *stops], 96000, tmp_path)
        assert abs(level(wet[4800:24000]) - level(dry[4800:24000]) + 5) < 5, hall
        tails.append(level(wet[60000:72000]))
    assert tails == sorted(tails) and tails[0] < tails[3] - 20
    wet = scene(built, files("bowed"), [*STILL, (0, "set", HALL, 4), (0, "set", ROOM_LEVEL, -40), *stops], 96000, tmp_path)
    a, b = dry[2000:20000, 0], wet[:, 0]
    lag = np.argmax(np.correlate(b[2000:22000], a, "valid"))
    piece = b[2000 + lag:2000 + lag + len(a)]
    assert abs(a @ piece) / np.sqrt((a @ a) * (piece @ piece)) > 0.98


def test_a_seat_on_the_left_is_heard_on_the_left(built, files, tmp_path):  # noqa: F811
    side = {a: scene(built, files("bowed"), [*STILL, (0, "set", HALL, 2), (0, "set", ROOM_LEVEL, -40), (0, "set", ANGLE, a), (0, "on", 69, 90)], 48000, tmp_path)
            for a in (-60, 60)}
    for angle, x in side.items():
        assert np.sign(level(x[24000:, 1]) - level(x[24000:, 0])) == np.sign(angle)


def test_the_scene_moves_without_a_click(built, files, tmp_path):  # noqa: F811
    """A held note while every setting of the room changes: no step in the wave that the note does not have by itself."""
    def sharp(x):
        d = np.abs(np.diff(x, 3, axis=0)).max(1)
        return d

    base = [*STILL, (0, "set", HALL, 2), (0, "on", 57, 80)]
    moves = [(48000, "set", ANGLE, 50), (60000, "set", ARRAY, 0), (72000, "set", BACK, 8), (84000, "set", HALL, 4), (96000, "set", HALL, 0), (108000, "set", HALL, 3),
             (108500, "set", HEIGHT, 6), (109000, "set", DISTANCE, 7), (109500, "set", ROOM_LEVEL, 3)]
    still, moved = scene(built, files("bowed"), base, 132000, tmp_path), scene(built, files("bowed"), [*base, *moves], 132000, tmp_path)
    assert np.all(np.isfinite(moved)) and np.max(np.abs(moved)) <= 1
    assert sharp(moved)[48000:].max() < 2.5 * max(sharp(still)[48000:].max(), sharp(moved)[24000:48000].max())
