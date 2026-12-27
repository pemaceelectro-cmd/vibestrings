"""Can this computer play live? Load of the audio callback for each instrument, then, with --device, what the audio device says.

    python python/tools/live_benchmark.py                             # all instruments, no sound
    python python/tools/live_benchmark.py violin grand_piano --block 128 --device
"""
import argparse
import multiprocessing
import os
import random
import time
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np  # noqa: E402

from vibestrings.acoustics.scene import Room  # noqa: E402
from vibestrings.live import rig  # noqa: E402
from vibestrings.live.engine import Engine, warm  # noqa: E402
from vibestrings.live.server import SIZES, Player, outputs, wasapi  # noqa: E402
from vibestrings.presets.library import Library  # noqa: E402

FS = 48000


def busy_player(kit, every=0.25):
    """Function that sends, block after block, chords all over the instrument: more than most music asks for."""
    rng, state = random.Random(2), dict(time=0.0, next=0.0, down=[])
    size = 2 if kit.kind == "bowed" else 4

    def step(player, seconds):
        if state["time"] >= state["next"]:
            for note in state["down"]:
                player.tell(("off", note))
            root = rng.randint(kit.lowest, max(kit.lowest, kit.highest - 16))
            state["down"] = [root, root + 7, root + 12, root + 16][:size]
            for note in state["down"]:
                player.tell(("on", note, rng.randint(50, 120)))
            state["next"] += every
        state["time"] += seconds
    return step


def measure(kit, block, seconds, room):
    player = Player()
    player.engine = Engine(kit, FS, room)
    player.tell(("room", 0.5))
    if kit.stereo:
        player.tell(("control", "sustain", 1.0))
    step, out, took, most = busy_player(kit), np.zeros((block, 2)), [], 0
    for _ in range(int(seconds * FS / block)):
        step(player, block / FS)
        start = time.perf_counter()
        player.fill(out)
        took.append((time.perf_counter() - start) * FS / block)
        most = max(most, player.engine.sounding)
    return player, np.array(took), most


def listen(kit, block, seconds, room, wanted):
    """The same through an output device, at a low level."""
    import sounddevice as sd
    found = outputs(sd)
    number, name = next((x for x in found if x[1] == wanted), found[0])
    player, step = Player(), busy_player(kit)
    player.engine = Engine(kit, FS, room)
    player.tell(("volume", 0.05))

    def callback(out, frames, _time, status):
        player.xruns += bool(status.output_underflow)
        step(player, frames / FS)
        x = np.zeros((frames, 2))
        player.fill(x)
        out[:] = x

    with sd.OutputStream(samplerate=FS, blocksize=block, device=number, channels=2, dtype="float32", latency="low", callback=callback,
                         extra_settings=wasapi(sd, name)) as stream:
        sd.sleep(int(1000 * seconds))
        total = stream.latency + block / FS + player.engine.delay
        return (f"{name}: {1000 * total:.1f} ms from a key to the output ({1000 * stream.latency:.1f} announced by the device), "
                f"{player.xruns} dropouts in {seconds:.0f} s")


def main():
    library = Library()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("instruments", nargs="*", default=[e.id for e in library.list("instrument")])
    parser.add_argument("--block", type=int, choices=SIZES, default=256)
    parser.add_argument("--seconds", type=float, default=5.0)
    parser.add_argument("--device", action="store_true", help="also play through the audio device")
    parser.add_argument("--output", help="name of the audio device, as in the list of the Play tab; default: the usual one")
    a = parser.parse_args()
    room = Room(7.0, 9.0, 3.5)
    print(f"{a.block} samples at {FS} Hz: {1000 * a.block / FS:.1f} ms. Load: time of computation over time of sound.")
    print(f"{'':24}{'ready in':>9}{'mean':>7}{'99 %':>7}{'worst':>7}{'late':>6}{'strings':>9}{'cut':>5}")
    with ProcessPoolExecutor(max(1, min(8, (os.cpu_count() or 2) - 1)), multiprocessing.get_context("spawn")) as pool:
        for name in a.instruments:
            doc, start = library.load("instrument", name), time.perf_counter()
            kit = rig.load(doc, *library.parts(doc), pool.map)
            ready = time.perf_counter() - start
            warm(kit, FS, room)
            player, took, most = measure(kit, a.block, a.seconds, room)
            print(f"{name:24}{ready:8.1f}s{took.mean():7.2f}{np.percentile(took, 99):7.2f}{took.max():7.2f}{np.sum(took > 1):6d}{most:9d}"
                  f"{player.engine.dropped:5d}{'  FAULT ' + player.engine.failure if player.engine.faults else ''}", flush=True)
            if a.device:
                print("    " + listen(kit, a.block, a.seconds, room, a.output), flush=True)


if __name__ == "__main__":
    main()
