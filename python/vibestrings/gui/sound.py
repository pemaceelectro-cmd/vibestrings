"""The sound of the editors: computed in another process, then played."""
from __future__ import annotations

import atexit
import multiprocessing
import os
import shutil
import tempfile


def _work(pipe, folder):
    """Compute the newest request received; the older ones are dropped."""
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")      # small matrices: threads only cost time
    from ..audition import PEAK, render
    from ..ensemble.listen import EnsembleRequest, Listener, to_level
    from ..ensemble.render import leave_with_parent
    from ..notation import render as score
    leave_with_parent()
    listener = Listener(folder)
    while True:
        try:
            number, request = pipe.recv()
            while pipe.poll():
                number, request = pipe.recv()
        except (EOFError, OSError):
            return
        try:
            if isinstance(request, EnsembleRequest):
                sound = to_level(listener.render(request, lambda text: pipe.send((number, None, None, text))), PEAK)
            elif isinstance(request, score.Request):
                sound = score.render(request, lambda text: pipe.send((number, None, None, text)))
            else:
                sound = render(request)
            answer = number, sound, None, None
        except Exception as error:                          # noqa: BLE001  shown to the person
            answer = number, None, str(error) or type(error).__name__, None
        try:
            pipe.send(answer)
        except (BrokenPipeError, OSError):
            return


class Worker:
    """One process that renders. The window never waits for it."""

    def __init__(self):
        self.number, self.process, self.pipe, self.news, self.busy, self.folder = 0, None, None, "", False, None

    def start(self):
        self.close()                         # what is left of one that stopped by itself
        context = multiprocessing.get_context("spawn")
        self.pipe, other = context.Pipe()
        self.folder = tempfile.mkdtemp(prefix="vibestrings_")
        self.process = context.Process(target=_work, args=(other, self.folder))        # not a daemon: it has processes of its own
        self.process.start()
        other.close()
        atexit.unregister(self.close)
        atexit.register(self.close)          # else a program that ends badly would wait for it for ever

    def ask(self, request):
        """Number of the request, given back with its answer."""
        if self.process is None or not self.process.is_alive():
            self.start()
        self.number, self.news = self.number + 1, ""
        self.pipe.send((self.number, request))
        self.busy = hasattr(request, "ensemble") or hasattr(request, "staves")
        return self.number

    def answer(self):
        """(sound, error message) of the newest request, or None while it is computed: `news` then says where it is."""
        try:
            while self.pipe is not None and self.pipe.poll():
                number, sound, error, news = self.pipe.recv()
                if number == self.number and news is None:
                    self.busy = False
                    return sound, error
                if number == self.number:
                    self.news = news
        except (EOFError, OSError):
            self.process = self.pipe = None
            return None, "the computation stopped unexpectedly: try again"
        return None

    def forget(self):
        """The answer of the request being computed is no longer wanted. An ensemble would keep the processors for long: it is stopped."""
        self.number += 1
        if self.busy:
            self.close(wait=0)

    def close(self, wait=0.5):
        """An idle process leaves by itself and tidies up; a busy one is stopped."""
        if self.pipe is not None:
            self.pipe.close()
        if self.process is not None and self.process.is_alive():
            self.process.join(wait)
            if self.process.is_alive():
                self.process.terminate()
                self.process.join(2)
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)
        self.process, self.pipe, self.folder, self.busy = None, None, None, False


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
