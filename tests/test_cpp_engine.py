"""The C++ engine of the plug-in: the sound of the Python one from the same file, and what must hold on the thread of the sound."""
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from test_plugin_file import CPP, KINDS, small
from vibestrings.live.engine import Engine
from vibestrings.plugin import container
from vibestrings.plugin.export import entries
from vibestrings.plugin.restore import load

BLOCK = 256


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    """{name: program}, compiled with the usual options, and "checked" ones that stop at a wrong access or an undefined result."""
    if not shutil.which("cmake") or not (shutil.which("c++") or shutil.which("g++") or shutil.which("clang++")):
        pytest.skip("no CMake or no C++ compiler")
    out = tmp_path_factory.mktemp("cpp")

    def build(folder, *options):
        subprocess.run(["cmake", "-S", CPP, "-B", out / folder, *options], check=True, capture_output=True)
        done = subprocess.run(["cmake", "--build", out / folder, "--config", "Release", "-j2"], capture_output=True, text=True)
        assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]

    checked = ("-DCMAKE_BUILD_TYPE=RelWithDebInfo", "-DCMAKE_CXX_FLAGS=-Werror -fsanitize=address,undefined -fno-sanitize-recover=undefined")
    with ThreadPoolExecutor() as pool:
        list(pool.map(lambda a: build(*a), (("fast", "-DCMAKE_BUILD_TYPE=Release"), ("checked", *checked))))
    return lambda name, *a, kind="fast": subprocess.run([out / kind / name, *map(str, a)], capture_output=True, text=True)


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    """Path of the file of a small instrument of each kind, without the noises that chance makes."""
    folder, made = tmp_path_factory.mktemp("files"), {}

    def get(kind, name=None):
        if (kind, name) not in made:
            kit, presets = small(kind, name)
            data = entries(kit, *presets)
            if "noise/level" in data:
                data["noise/level"] = 0.0
            made[kind, name] = folder / f"{name or kind}.vsinst"
            made[kind, name].write_bytes(container.pack(data))
        return made[kind, name]
    return get


def script(kit):
    """[(sample, message)]: every articulation and control, chords, the wheel, the tone, a panic, and notes after it."""
    middle = kit.lowest + 12 if kit.stereo else (kit.lowest + kit.highest) // 2
    out, t = [(0, ("control", "vibrato", 0.0))] if "vibrato" in kit.controls else [], 0
    for name in kit.articulations or ("",):
        out += [(t, ("articulation", name))] * bool(name)
        for note in (kit.lowest + 1, middle, kit.highest - 1):
            out.append((t, ("on", note, 95)))
            t += 8 * BLOCK
        out += [(t, ("off", note)) for note in (kit.lowest + 1, middle, kit.highest - 1)]
        t += 6 * BLOCK
    for name in kit.controls:
        if not name.startswith("vibrato"):
            out += [(t, ("control", name, 0.8)), (t, ("on", middle, 80)), (t + 8 * BLOCK, ("off", middle))]
            t += 12 * BLOCK
            out.append((t, ("control", name, 0.0)))
    out += [(t, ("on", middle, 100)), (t + 6 * BLOCK, ("bend", 0.7)), (t + 12 * BLOCK, ("circuit", {"tone": 0.4})), (t + 18 * BLOCK, ("panic",)),
            (t + 24 * BLOCK, ("on", middle + 1, 100))]
    return out, t + 36 * BLOCK


def in_python(path, events, end):
    engine, block, out, events = Engine(load(path), 48000), np.zeros((BLOCK, 2)), [], list(events)
    for at in range(0, end, BLOCK):
        while events and events[0][0] <= at:
            engine.tell(events.pop(0)[1])
        engine.process(block)
        out.append(block.copy())
    assert not engine.faults, engine.failure
    return np.concatenate(out)


def in_cpp(built, path, events, end, folder, rate=48000, block=BLOCK, kind="fast", threads=2, precise=False):
    lines = [f"{at} tone {m[1]['tone']}" if m[0] == "circuit" else " ".join(map(str, (at, *m))) for at, m in events]
    (folder / "messages.txt").write_text("\n".join([*lines, f"{end} end"]) + "\n")
    run = built("play_instrument", path, folder / "messages.txt", folder / "sound.f64", rate, block, threads, int(precise), kind=kind)
    assert run.returncode == 0, run.stdout + run.stderr
    return np.fromfile(folder / "sound.f64").reshape(-1, 2)


# The loss filter of the C++ strings keeps all its past when the finger moves; that of Python keeps what the new coefficients use. Coils hear it.
CLOSE = {"plucked": 1e-9, "electric": 1e-7, "board": 1e-6, "piano": 1e-9, "harpsichord": 1e-9}


@pytest.mark.parametrize("kind", CLOSE)
def test_same_sound_as_python(kind, built, files, tmp_path):
    path = files(kind)
    events, end = script(load(path))
    wanted, got = in_python(path, events, end), in_cpp(built, path, events, end, tmp_path, precise=True)
    assert got.shape == wanted.shape and np.max(np.abs(wanted)) > 1e-3
    assert np.max(np.abs(got - wanted)) < CLOSE[kind] * np.max(np.abs(wanted))


@pytest.mark.parametrize("kind", ["plucked", "electric", "piano", "harpsichord"])
def test_single_precision_is_not_heard(kind, built, files, tmp_path):
    """The plug-in computes the bodies with floats: the difference is over 90 dB under the notes."""
    path = files(kind)
    events, end = script(load(path))
    exact, light = (in_cpp(built, path, events, end, tmp_path, precise=x) for x in (True, False))
    assert np.any(exact != light)
    assert np.std(exact - light) < 10 ** (-90 / 20) * np.std(exact)


@pytest.mark.parametrize("velocity, close", [(90, 1e-6), (120, 1e-3)])
def test_bow_starts_as_in_python_then_sounds_the_same(built, files, tmp_path, velocity, close):
    """The bow slips and sticks: a difference in the last bit grows until the waves are apart, in Python too. The note stays the same one.
    It grows faster while the bow scratches at the start of a loud note."""
    path, note = files("bowed"), 64
    events, end = [(0, ("control", "vibrato", 0.0)), (0, ("on", note, velocity))], 48000 // BLOCK * BLOCK
    wanted, got = in_python(path, events, end)[:, 0], in_cpp(built, path, events, end, tmp_path, precise=True)[:, 0]
    start = 2400                                       # 50 ms
    assert np.max(np.abs(got - wanted)[:start]) < close * np.max(np.abs(wanted))
    spectra = [np.abs(np.fft.rfft(x[24000:] * np.hanning(len(x) - 24000))) for x in (wanted, got)]
    level = [np.sqrt(np.mean(x[24000:] ** 2)) for x in (wanted, got)]
    assert level[1] == pytest.approx(level[0], rel=0.03)
    f0 = 440 * 2 ** ((note - 69) / 12) * (len(wanted) - 24000) / 48000
    for k in range(1, 9):                              # partials, within 1 dB
        band = slice(int(f0 * k) - 4, int(f0 * k) + 6)
        assert abs(20 * np.log10(np.linalg.norm(spectra[1][band]) / np.linalg.norm(spectra[0][band]))) < 1, k


def test_an_open_string_vibrates_through_the_string_beside_it(built, files, tmp_path):
    """The second partial of the open G rings with the finger at the octave, on the D string. Without vibrato no finger comes."""
    def moved(vibrato):
        x = in_cpp(built, files("bowed"), [(0, ("control", "vibrato", vibrato)), (0, ("on", 55, 90))], 3 * 48000, tmp_path)[:3 * 48000, 0]
        turned = x * np.exp(-2j * np.pi * 2 * 440 * 2 ** ((55 - 69) / 12) * np.arange(len(x)) / 48000)
        return np.std(20 * np.log10(np.abs(np.convolve(turned, np.hanning(2400), "same")[24000:-4800])))

    assert moved(0.5) > max(2.5, 2 * moved(0.0))


def unlike(x, note, start, seconds):
    """Share of the time when three periods do not look like the next ones: the string scratches. One look per 5 ms."""
    period = 48000 / (440 * 2 ** ((note - 69) / 12))
    size, lags = round(3 * period), range(round(0.96 * period), round(1.04 * period) + 1)
    bad = []
    for k in range(int(start * 48000), int((start + seconds) * 48000), 240):
        y = x[k:k + size]
        bad.append(max(y @ z / np.sqrt((y @ y) * (z @ z)) for z in (x[k + lag:k + lag + size] for lag in lags)) < 0.95)
    return np.mean(bad)


@pytest.mark.parametrize("velocity", [60, 90, 127])
def test_the_open_g_of_the_violin_speaks_at_once(built, files, tmp_path, velocity):
    """A bow that reaches its speed as fast as on the E string makes the G string scratch for 0.2 to 0.7 s."""
    x = in_cpp(built, files("bowed"), [(0, ("control", "vibrato", 0.0)), (0, ("on", 55, velocity))], 48000, tmp_path)[:, 0]
    assert unlike(x, 55, 0.2, 0.55) == 0


def test_a_loud_note_catches_the_string(built, files, tmp_path):
    """Open G and D of the violin: from velocity 96 to 127 the first 80 ms come nearer to the level of the held note, in high frequencies above all."""
    def start(note, velocity):
        x = in_cpp(built, files("bowed"), [(0, ("control", "vibrato", 0.0)), (0, ("on", note, velocity))], 48000, tmp_path)[:, 0]
        return [20 * np.log10(np.std(y[:3840]) / np.std(y[26400:45600])) for y in (x, np.diff(x, 3))]

    for note in (55, 62):
        (level, high), (usual, usual_high) = start(note, 127), start(note, 96)
        assert level > usual + 1 and high > usual_high + 2, note


@pytest.mark.parametrize("silence, most", [(0.02, 0.03), (0.1, 0.1)])
def test_a_note_played_again_on_a_ringing_string_speaks_at_once(built, files, tmp_path, silence, most):
    """Low strings of the violin, eight notes in a row: a bow that starts at rest on a string that rings scratches for up to 0.3 s."""
    def one(job):
        note, velocity = job
        place = tmp_path / f"{note}-{velocity}"
        place.mkdir()
        events = [(0, ("control", "vibrato", 0.0))]
        for k in range(8):
            events += [(k * 14400, ("on", note, velocity)), (k * 14400 + 14400 - int(48000 * silence), ("off", note))]
        x = in_cpp(built, files("bowed"), events, 8 * 14400, place)[:, 0]
        return np.mean([unlike(x, note, 0.3 * k + 0.06, 0.16) for k in range(1, 8)])

    files("bowed")
    with ThreadPoolExecutor() as pool:
        assert np.mean(list(pool.map(one, [(n, v) for n in (55, 57, 62, 64) for v in (60, 90, 120)]))) < most


@pytest.mark.parametrize("name, note, most", [("viola", 48, 0.08), ("cello", 36, 0.08), ("contrabass", 28, 0.08)])
def test_the_lowest_string_speaks_soon(built, files, tmp_path, name, note, most):
    """Lowest string of the other bowed instruments, three notes after 0.13 s: with the first settings it scratched for much longer."""
    path = files("bowed", name)

    def one(job):
        step, velocity = job
        place = tmp_path / f"{step}-{velocity}"
        place.mkdir()
        x = in_cpp(built, path, [(0, ("control", "vibrato", 0.0)), (0, ("on", note + step, velocity))], 38400, place)[:, 0]
        return unlike(x, note + step, 0.13, 0.3)

    with ThreadPoolExecutor() as pool:
        assert np.mean(list(pool.map(one, [(k, v) for k in (0, 2, 4) for v in (60, 90, 120)]))) < most


def test_a_held_note_of_the_double_bass_stays_at_its_octave(built, files, tmp_path):
    """Low G sharp: with a light bow at 14 cm from the bridge, the string slips twice per period and its odd partials fall to -25 dB."""
    def odd(velocity):
        place = tmp_path / str(velocity)
        place.mkdir()
        x = in_cpp(built, files("bowed", "contrabass"), [(0, ("control", "vibrato", 0.0)), (0, ("on", 32, velocity))], 86400, place)[28800:86400, 0]
        f0, spectrum = 440 * 2 ** ((32 - 69) / 12) * len(x) / 48000, np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
        power = [spectrum[round(k * f0) - 4:round(k * f0) + 5].max() for k in range(1, 13)]
        return 10 * np.log10(sum(power[0::2]) / sum(power[1::2]))

    assert min(odd(75), odd(105)) > -18


def test_blocks_and_rates_do_not_change_the_sound(built, files, tmp_path):
    """Blocks of any size give the same samples, and another rate the same note. A finger or the wheel is left out: it glides over one block."""
    path = files("electric")
    events = [(0, ("on", 45, 100)), (2048, ("on", 52, 90)), (4096, ("articulation", "palm mute")), (4096, ("on", 57, 90)), (12032, ("off", 45)),
              (16128, ("panic",)), (18176, ("on", 40, 90))]
    end = 24064
    x = in_cpp(built, path, events, end, tmp_path)
    for block in (32, 100, 1024):
        np.testing.assert_allclose(in_cpp(built, path, events, end, tmp_path, block=block)[:end], x[:end], rtol=0, atol=1e-9)
    note = [(0, ("on", 45, 100))]
    level = {rate: np.sqrt(np.mean(in_cpp(built, path, note, rate, tmp_path, rate=rate) ** 2)) for rate in (44100, 48000, 50000, 192000)}
    assert max(level.values()) < 1.01 * min(level.values())


def test_two_threads_do_not_change_the_sound(built, files, tmp_path):
    """The strings over a fingerboard are shared between two threads: whoever computes them, not one bit changes."""
    path = files("board")
    events, end = script(load(path))
    events += [(end + 64 * k, ("on", note, 100)) for k, note in enumerate(range(load(path).lowest, load(path).highest, 5))]      # all the strings at once
    for block in (32, 256):
        one, two = (in_cpp(built, path, events, end + 24000, tmp_path, block=block, threads=n) for n in (1, 2))
        assert np.max(np.abs(one)) > 1e-3
        np.testing.assert_array_equal(one, two)


@pytest.mark.parametrize("kind", KINDS)
def test_nothing_wrong_whatever_is_played(kind, built, files):
    """At random: no memory taken on the thread of the sound, nothing above full scale, no restart, silence after a panic."""
    runs = [("fast", 8, 1, 48000), ("fast", 4, 2, 44100), ("checked", 0.5, 3, 96000)]
    path = files(kind)
    with ThreadPoolExecutor(3) as pool:
        for run in pool.map(lambda a: built("stress", path, *a[1:], kind=a[0]), runs):
            assert run.returncode == 0, run.stdout + run.stderr[-3000:]


def test_instruments_change_while_the_host_plays(built, files):
    paths = [files(kind) for kind in ("bowed", "electric", "piano")]
    with ThreadPoolExecutor(2) as pool:
        for run in pool.map(lambda a: built("player", *a[:2], 2, kind=a[2]), ((paths[0], paths[1], "fast"), (paths[2], paths[1], "checked"))):
            assert run.returncode == 0, run.stdout + run.stderr[-3000:]


def test_cpp_says_why_a_file_cannot_be_played(built, files, tmp_path):
    (tmp_path / "messages.txt").write_text("0 on 60 90\n256 end\n")
    data = container.read(files("plucked"))
    data["kind"] = "theremin"
    (tmp_path / "other.vsinst").write_bytes(container.pack(data))
    (tmp_path / "cut.vsinst").write_bytes(files("plucked").read_bytes()[:-1])
    for name, why in (("other", "newer version"), ("cut", "")):
        run = built("play_instrument", tmp_path / f"{name}.vsinst", tmp_path / "messages.txt", tmp_path / "sound.f64")
        assert run.returncode == 1 and why in run.stderr and run.stderr.strip()
