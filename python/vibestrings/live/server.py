"""The process that plays: audio device, MIDI input and instrument, away from the window.

A window that draws would stop the sound for a while if both were in the same process. The two talk through a pipe:
requests are tuples (name, ...), answers are dictionaries.
"""
from __future__ import annotations

import gc
import multiprocessing
import os
import sys
import time
import traceback
from collections import deque

import numpy as np

SIZES = (32, 64, 128, 256, 512, 1024, 2048)
RATES = (44100, 48000, 88200, 96000)
REPORT = 0.1             # s
EXCLUSIVE = ", exclusive)"


def outputs(sd):
    """Output devices: [(number, name with its driver)], the usual one first.

    WASAPI devices come twice. "Exclusive" goes around the mixer of Windows and its delay, and silences the other programs.
    """
    apis = [a["name"] for a in sd.query_hostapis()]
    usual = sd.default.device[1]
    # On Windows, the default of PortAudio is the slowest driver: take the same device under WASAPI.
    for a in sd.query_hostapis():
        if "WASAPI" in a["name"] and a["default_output_device"] >= 0:
            usual = a["default_output_device"]
    found = [(i, f"{' '.join(d['name'].split())} ({apis[d['hostapi']]})") for i, d in enumerate(sd.query_devices()) if d["max_output_channels"] >= 1]
    found = sorted(found, key=lambda x: x[0] != usual)
    if hasattr(sd, "WasapiSettings"):
        found += [(i, name[:-1] + EXCLUSIVE) for i, name in found if "WASAPI" in name]
    return found


def wasapi(sd, name):
    """extra_settings of a stream on the output called `name`."""
    if "WASAPI" not in name or not hasattr(sd, "WasapiSettings"):
        return None
    if name.endswith(EXCLUSIVE):
        return sd.WasapiSettings(exclusive=True)
    try:                                     # Windows then changes the rate itself when the device has another one
        return sd.WasapiSettings(auto_convert=True)
    except TypeError:                        # an older sounddevice
        return None


class Player:
    """The callback of the audio device, and what it reports. Usable without a device: call `fill`."""

    def __init__(self):
        self.engine = None
        self.inbox = deque()                 # (time of perf_counter or None, message)
        self.before = None                   # time of the last block
        self.load = self.top = self.lateness = 0.0
        self.xruns = self.late = self.blocks = 0
        self.peak = 0.0

    def tell(self, message, at=None):
        self.inbox.append((at, message))

    def fill(self, out, now=None):
        """One block, [sample, 2]. Messages of the last block length are placed in this one, all with the same delay."""
        start = time.perf_counter()
        now = start if now is None else now
        engine, n = self.engine, len(out)
        if engine is None:
            self.inbox.clear()
            out[:] = 0.0
            return
        since = now - n / engine.fs
        events = []
        for _ in range(len(self.inbox)):
            at, message = self.inbox.popleft()
            place = 0 if at is None else min(n - 1, max(0, int((at - since) * engine.fs)))
            events.append((place, message))
        engine.process(out, events)
        took = (time.perf_counter() - start) * engine.fs / n
        self.load += 0.1 * (took - self.load)
        self.top = max(self.top, took)
        self.late += took > 1.0
        self.blocks += 1
        self.peak = max(self.peak, float(np.max(np.abs(out))))
        engine.busy(max(took, self.load) if n >= 256 else self.load)


class Server:
    def __init__(self, pipe, sd=None, midi=None):
        from ..acoustics.scene import Room
        from .midi import Input, Mapping
        self.pipe, self.player, self.stream, self.pool = pipe, Player(), None, None
        self.problem = ""
        try:
            if sd is None:
                import sounddevice as sd
        except (ImportError, OSError):
            self.problem = 'no audio output: install it with  pip install -e "python[gui]"'
        self.sd = sd
        self.kit = self.translator = None
        self.made_from = None                # presets of the kit
        self.mapping, self.room = Mapping(), Room(7.0, 9.0, 3.5)
        self.settings = dict(device=None, rate=48000, block=256)
        self.volume, self.wet = 1.0, 0.0
        self.midi = midi or Input(self.heard)
        self.notes = deque(maxlen=32)        # heard on the MIDI input, for the window

    # --- MIDI thread
    def heard(self, status, first, second, at):
        translator = self.translator
        if translator is None:
            return
        for message in translator.feed(status, first, second):
            self.player.tell(message, at)
            if message[0] != "bend":
                self.notes.append(message)

    # --- requests
    def do(self, name, *rest):
        answer = getattr(self, f"do_{name}")(*rest)
        if answer is not None:
            self.send(answer)

    def send(self, answer):
        self.pipe.send(answer)

    def do_devices(self):
        """Look again for audio devices and MIDI inputs. PortAudio only does so when it starts."""
        found = []
        if self.sd is not None:
            if self.stream is None:
                try:
                    self.sd._terminate()
                    self.sd._initialize()
                except Exception:            # noqa: BLE001  keep the list it had
                    pass
            try:
                found = [name for _, name in outputs(self.sd)]
            except Exception as error:       # noqa: BLE001
                self.problem = f"no audio output: {error}"
        return {"what": "devices", "outputs": found, "inputs": self.midi.names(), "problem": self.problem, "midi_problem": self.midi.problem}

    def do_midi(self, name):
        from .midi import MidiError
        try:
            self.midi.open(name)
        except MidiError as error:
            return {"what": "midi", "name": None, "error": str(error)}
        return {"what": "midi", "name": name, "error": ""}

    def do_mapping(self, data):
        from .midi import Mapping
        self.mapping = Mapping.from_dict(data)
        if self.kit:
            self._translate()
            return self._table()
        return None

    def _translate(self):
        from .midi import Translator
        self.translator = Translator(self.mapping, self.kit)

    def _table(self):
        t = self.translator
        controls = {name: self.mapping.controller(t.family, name) for name in (*self.kit.controls, "volume")}
        return {"what": "table", "mapping": self.mapping.as_dict(), "controls": controls, "switches": dict(t.switches)}

    def do_learn(self, kind, name):
        if self.translator:
            if kind is None:
                self.translator.learning = None
            else:
                self.translator.learn(kind, name)

    def do_assign(self, kind, name, number):
        if self.translator:
            self.translator.assign(kind, name, number)
            return self._table()
        return None

    def do_load(self, instrument, strings, body):
        """Prepare an instrument, then play it."""
        from . import rig
        from .engine import warm
        self.close_stream()
        self.player.engine = self.kit = self.translator = None
        told = self._follow(instrument)
        try:
            self.kit = rig.load(instrument, strings, body, self._work, told)
            self.made_from = instrument, strings, body
            self.course.share = None
            told("last checks")
            warm(self.kit, self.settings["rate"], self.room)
        except Exception as error:           # noqa: BLE001  shown to the person
            traceback.print_exc()
            self.kit = None
            return {"what": "loaded", "error": str(error) or type(error).__name__}
        finally:
            self._rest()
        self._translate()
        kit = self.kit
        self.send(self._table())
        self.send({"what": "loaded", "error": "", "id": instrument.get("id"), "kind": kit.kind, "lowest": kit.lowest, "highest": kit.highest,
                   "articulations": kit.articulations, "controls": kit.controls, "electric": kit.electronics() is not None,
                   "tone": kit.electronics().circuit.tone if kit.electronics() else 1.0})
        return self._start()

    def do_export(self, path, instrument, strings, body):
        """Write an instrument for the plug-in. The one that plays is ready; another one is prepared first."""
        from ..plugin.export import export
        ready = self.kit if self.kit and self.made_from == (instrument, strings, body) else None
        try:
            size = export(path, instrument, strings, body, self._work, self._follow(instrument), ready)
        except Exception as error:           # noqa: BLE001  shown to the person
            traceback.print_exc()
            return {"what": "exported", "path": str(path), "error": str(error) or type(error).__name__}
        finally:
            self._rest()
        return {"what": "exported", "path": str(path), "error": "", "size": size}

    def _work(self, job, jobs):
        """`map` on several processes, made when they are needed: most instruments are found on the disk."""
        from . import rig
        if self.pool is None:
            from concurrent.futures import ProcessPoolExecutor
            self.pool = ProcessPoolExecutor(max(1, min(8, (os.cpu_count() or 2) - 1)), multiprocessing.get_context("spawn"))
        jobs = list(jobs)
        return self.course.follow(self.pool.map(job, jobs), len(jobs), job is rig._takes)

    def _follow(self, instrument):
        """Tells the window how far the preparation of an instrument is; returns what `rig` calls with its messages."""
        from ..progress import Preparation
        self.course = Preparation(lambda step: self.send({"what": "progress", "text": str(step), "share": step.share}),
                                  2 if instrument.get("parameters", {}).get("bow") else 1)
        return self.course.told

    def _rest(self):
        if self.pool is not None:
            self.pool.shutdown(cancel_futures=True)
            self.pool = None

    def do_unload(self):
        self.close_stream()
        self.midi.close()
        self.player.engine = self.kit = self.translator = None

    def do_audio(self, device, rate, block):
        """device: a name of `do_devices`, None for the usual one."""
        self.settings = dict(device=device, rate=int(rate), block=int(block))
        return self._start() if self.kit else None

    def _start(self):
        from .engine import Engine
        self.close_stream()
        if self.sd is None:
            return {"what": "audio", "error": self.problem}
        player, rate, block = self.player, self.settings["rate"], self.settings["block"]
        try:
            found = outputs(self.sd)
            if not found:
                raise RuntimeError("no device")
            number, name = next((x for x in found if x[1] == self.settings["device"]), found[0])
            info = self.sd.query_devices(number)
            channels = min(2, info["max_output_channels"])
            engine = Engine(self.kit, rate, self.room)
            engine.volume = engine.reached = self.volume
            engine.wet = engine.wet_reached = self.wet
            stereo = np.zeros((block, 2))

            def callback(out, frames, _time, status):
                if status.output_underflow and player.blocks > 4:
                    player.xruns += 1
                x = stereo if frames == len(stereo) else np.zeros((frames, 2))
                player.fill(x)
                out[:] = x if channels == 2 else x.mean(1, keepdims=True)

            stream = self.sd.OutputStream(samplerate=rate, blocksize=block, device=number, channels=channels, dtype="float32",
                                          latency="low", callback=callback, extra_settings=wasapi(self.sd, name))
            player.engine = engine
            player.xruns = player.late = player.blocks = player.top = 0
            gc.collect()
            gc.freeze()
            stream.start()
        except Exception as error:           # noqa: BLE001  PortAudio, device unplugged...
            player.engine = None
            return {"what": "audio", "error": f"the audio output cannot be opened: {error}"}
        self.stream = stream
        return {"what": "audio", "error": "", "device": name, "rate": int(rate), "block": block,
                "output_latency": float(stream.latency), "latency": float(stream.latency) + block / rate + engine.delay}

    def close_stream(self):
        if self.stream is not None:
            stream, self.stream = self.stream, None
            self.player.tell(("volume", 0.0))
            time.sleep(0.03 + 2 * self.settings["block"] / self.settings["rate"])
            try:
                stream.stop()
                stream.close()
            except Exception:                # noqa: BLE001  the device is gone
                pass

    def do_play(self, *message):
        """A message of `Engine`, from the window."""
        if message[0] == "volume":
            self.volume = message[1]
        elif message[0] == "room":
            self.wet = message[1]
        self.player.tell(message, time.perf_counter())

    def status(self):
        p, e = self.player, self.player.engine
        out = {"what": "status", "playing": self.stream is not None and self.stream.active, "load": p.load, "top": p.top, "xruns": p.xruns,
               "late": p.late, "peak": p.peak, "notes": [self.notes.popleft() for _ in range(len(self.notes))]}
        p.top = p.peak = 0.0
        if e is not None:
            out.update(strings=e.sounding, refused=e.refused, dropped=e.dropped, faults=e.faults, failure=e.failure, bent=e.bent,
                       recent=[e.recent.popleft() for _ in range(len(e.recent))])
        t = self.translator
        if t is not None and t.learned:
            learned, t.learned = t.learned, None
            self.send({**self._table(), "learned": learned})
        return out

    def loop(self):
        """Until the window closes the pipe."""
        next_ = time.perf_counter()
        while True:
            try:
                if self.pipe.poll(max(0.0, next_ - time.perf_counter())):
                    request = self.pipe.recv()
                    if request[0] == "quit":
                        break
                    try:
                        self.do(*request)
                    except (BrokenPipeError, OSError):
                        raise
                    except Exception as error:       # noqa: BLE001  the process must outlive any request
                        traceback.print_exc()
                        self.send({"what": "error", "error": f"{type(error).__name__}: {error}"})
                if time.perf_counter() >= next_:
                    next_ = time.perf_counter() + REPORT
                    if self.kit:
                        self.send(self.status())
            except (EOFError, BrokenPipeError, OSError):
                break
        self.close_stream()
        self.midi.close()
        self._rest()


def _main(pipe):
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")       # also for the processes it starts
    sys.setswitchinterval(0.0005)                            # the audio thread waits less for the others
    _hurry()
    Server(pipe).loop()


def _hurry():
    """A higher priority than the window and the other programs, below the system's own audio."""
    try:
        if sys.platform == "win32":
            import ctypes
            kernel = ctypes.WinDLL("kernel32")
            kernel.GetCurrentProcess.restype = ctypes.c_void_p
            kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x00000080)          # HIGH_PRIORITY_CLASS
        else:
            os.nice(-5)
    except (OSError, AttributeError):
        pass                                 # not allowed: play as we are


class Remote:
    """The server seen from the window. Never waits."""

    def __init__(self):
        self.process = self.pipe = None

    @property
    def running(self):
        return self.process is not None and self.process.is_alive()

    def start(self):
        context = multiprocessing.get_context("spawn")
        self.pipe, other = context.Pipe()
        self.process = context.Process(target=_main, args=(other,))      # not a daemon: it starts processes itself
        self.process.start()
        other.close()

    def ask(self, *request):
        """False if the server is gone."""
        try:
            if not self.running:
                self.start()
            self.pipe.send(request)
            return True
        except (BrokenPipeError, OSError):
            return False

    def answers(self):
        """What came since the last call."""
        out = []
        try:
            while self.pipe is not None and self.pipe.poll():
                out.append(self.pipe.recv())
        except (EOFError, OSError):
            self.process = self.pipe = None
            out.append({"what": "gone"})
        return out

    def close(self):
        if self.process is None:
            return
        try:
            self.pipe.send(("quit",))
        except (BrokenPipeError, OSError):
            pass
        self.process.join(3)
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(2)
        self.process = self.pipe = None


__all__ = ["RATES", "SIZES", "Player", "Remote", "Server", "outputs"]
