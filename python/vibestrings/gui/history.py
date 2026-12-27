"""Undo and redo: a list of immutable copies of the preset. No Tkinter here."""
from __future__ import annotations

import copy
import time

LIMIT = 300
MERGE = 1.0              # s, changes of the same value closer than this are one step


class History:
    def __init__(self, doc):
        self.steps, self.at = [("", copy.deepcopy(doc))], 0
        self.saved, self._last = 0, (None, 0.0)

    @property
    def doc(self):
        """The current state. Not to be modified: use `change`."""
        return self.steps[self.at][1]

    @property
    def dirty(self):
        return self.saved != self.at

    def change(self, label, doc, merge=None):
        """Add a state. merge: name of the value being moved; its successive states make one step."""
        if doc == self.doc:
            return False
        now = time.monotonic()
        joined = (merge is not None and self._last[0] == merge and now - self._last[1] < MERGE
                  and self.at == len(self.steps) - 1 and self.at > 0 and self.saved != self.at)
        if joined:
            self.steps[self.at] = (label, copy.deepcopy(doc))
        else:
            if self.saved is not None and self.saved > self.at:
                self.saved = None                       # the saved state is lost with the steps after this one
            del self.steps[self.at + 1:]
            self.steps.append((label, copy.deepcopy(doc)))
            self.at += 1
            if len(self.steps) > LIMIT:
                del self.steps[0]
                self.at -= 1
                self.saved = None if self.saved is None or self.saved == 0 else self.saved - 1
        self._last = merge, now
        return True

    def undo(self):
        """Label of the step undone, or None."""
        self._last = None, 0.0
        if self.at == 0:
            return None
        self.at -= 1
        return self.steps[self.at + 1][0]

    def redo(self):
        self._last = None, 0.0
        if self.at + 1 == len(self.steps):
            return None
        self.at += 1
        return self.steps[self.at][0]

    def mark_saved(self, doc=None):
        """The current state is on disk. doc: what was written, if its name changed."""
        if doc is not None:
            self.steps[self.at] = (self.steps[self.at][0], copy.deepcopy(doc))
        self.saved, self._last = self.at, (None, 0.0)
