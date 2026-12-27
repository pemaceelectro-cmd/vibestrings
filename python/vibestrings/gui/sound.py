"""The sound of the editors: computed in another process, then played."""
from __future__ import annotations

import multiprocessing
import os


def _work(pipe):
    """Compute the newest request received; the older ones are dropped."""
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")      # small matrices: threads only cost time
    from ..audition import render
    while True:
        try:
            number, request = pipe.recv()
            while pipe.poll():
                number, request = pipe.recv()
        except (EOFError, OSError):
            return
        try:
            answer = number, render(request), None
        except Exception as error:                          # noqa: BLE001  shown to the person
            answer = number, None, str(error) or type(error).__name__
        try:
            pipe.send(answer)
        except (BrokenPipeError, OSError):
            return


class Worker:
    """One process that renders. The window never waits for it."""

    def __init__(self):
        self.number, self.process, self.pipe = 0, None, None

    def start(self):
        context = multiprocessing.get_context("spawn")
        self.pipe, other = context.Pipe()
        self.process = context.Process(target=_work, args=(other,), daemon=True)
        self.process.start()
        other.close()

    def ask(self, request):
        """Number of the request, given back with its answer."""
        if self.process is None or not self.process.is_alive():
            self.start()
        self.number += 1
        self.pipe.send((self.number, request))
        return self.number

    def answer(self):
        """(sound, error message) of the newest request, or None while it is computed."""
        try:
            while self.pipe is not None and self.pipe.poll():
                number, sound, error = self.pipe.recv()
                if number == self.number:
                    return sound, error
        except (EOFError, OSError):
            self.process = self.pipe = None
            return None, "the computation stopped unexpectedly: try again"
        return None

    def forget(self):
        """The answer of the request being computed is no longer wanted."""
        self.number += 1

    def close(self):
        if self.process is not None and self.process.is_alive():
            self.process.terminate()
            self.process.join(2)
        self.process = None


class Output:
    """The default audio device, through sounddevice."""

    def play(self, sound, fs=48000):
        """None, or why nothing is heard."""
        try:
            import sounddevice
        except (ImportError, OSError):
            return 'no audio output: install it with  pip install -e "python[gui]"'
        try:
            sounddevice.play(sound, fs)
        except Exception as error:                          # noqa: BLE001  PortAudio, device unplugged...
            return f"no audio output: {error}"
        return None

    def stop(self):
        try:
            import sounddevice
            sounddevice.stop()
        except Exception:                                   # noqa: BLE001  nothing was playing
            pass
