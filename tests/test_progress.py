"""How far a computation is."""
import pickle

import pytest

from vibestrings.progress import Course, Preparation, Step, shown


def test_a_step_is_a_text_that_travels():
    step = pickle.loads(pickle.dumps(Step("3 of 4", 0.75)))
    assert step == "3 of 4" and step.share == 0.75 and shown(step) == " 75 %  3 of 4"
    assert Step("wait").share is None and shown(Step("wait")) == shown("wait") == "wait"


def test_stages_follow_one_another():
    said = []
    course = Course(said.append, 10)
    first, second = course.stage(4), course.stage(6)
    first("start")
    first("half", 0.5)
    second("start")
    second("end", 1.0)
    assert [s.share for s in said] == [None, pytest.approx(0.2), pytest.approx(0.4), pytest.approx(1.0)]


@pytest.mark.parametrize("necks", [1, 2])
def test_the_preparation_of_an_instrument_only_goes_forward(necks):
    said = []
    course = Preparation(said.append, necks)
    course.told("soundboard")
    for _ in range(necks):
        assert list(course.follow(iter("abcd"), 4, False)) == list("abcd")
        for take in range(5):
            course.told(f"take {take + 1}")
            list(course.follow(iter("ab"), 2, True))
    shares = [s.share for s in said if s.share is not None]
    assert said[0].share is None and shares == sorted(shares) and 0 < shares[0] and shares[-1] == pytest.approx(1.0)
