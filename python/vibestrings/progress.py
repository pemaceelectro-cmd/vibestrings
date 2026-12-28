"""How far a long computation is: a sentence for the person, with the share that is done when it is known."""
from __future__ import annotations


class Step(str):
    """A message, and `share` from 0 to 1. It is a string for all that only shows text, and can be sent to another process."""

    def __new__(cls, text, share=None):
        self = super().__new__(cls, text)
        self.share = None if share is None else min(1.0, max(0.0, float(share)))
        return self


class Course:
    """Turns the steps of several stages into one share that never goes back. say: takes a `Step`. size: of all the stages, such as notes."""

    def __init__(self, say, size):
        self.say, self.size, self.done = say, max(size, 1), 0.0

    def stage(self, size):
        """Starts a stage: a function that takes a text and the share of this stage."""
        begin = self.done
        self.done += size
        return lambda text, share=0.0: self.say(Step(text, (begin + size * share) / self.size or None))


class Preparation:
    """Share of the preparation of an instrument (`live.rig.prepare`), from the work that it asks for: for each neck, its strings, then at most
    five takes to put them in tune, shorter and shorter. A stage that is not needed is jumped over. Shares: times measured on a violin and a guitar."""

    STRINGS, TAKES = 0.35, (0.27, 0.23, 0.08, 0.04, 0.03)

    def __init__(self, say, necks=1):
        # A bowed instrument is prepared twice: for the fingers, then for the bow, which takes twice as long.
        self.say, self.necks = say, [(0.0, 1.0)] if necks == 1 else [(0.0, 0.33), (0.33, 0.67)]
        self.neck, self.take, self.text, self.share = -1, 0, "", None

    def told(self, text):
        self.text = text
        self.say(Step(text, self.share))

    def follow(self, results, count, tuning):
        """The results of a stage of `count` computations, as they come."""
        if tuning:
            self.take += 1
        else:
            self.neck, self.take = self.neck + 1, 0
        begin, size = self.necks[min(max(self.neck, 0), len(self.necks) - 1)]
        k = min(self.take, len(self.TAKES))
        start = self.STRINGS + sum(self.TAKES[:k - 1]) if k else 0.0
        length = self.TAKES[k - 1] if k else self.STRINGS
        for done, result in enumerate(results, 1):
            self.share = begin + size * (start + length * done / count)
            self.told(self.text)
            yield result


def shown(text):
    """For a terminal: the text, after its percentage if it has one."""
    share = getattr(text, "share", None)
    return text if share is None else f"{100 * share:3.0f} %  {text}"


__all__ = ["Course", "Preparation", "Step", "shown"]
