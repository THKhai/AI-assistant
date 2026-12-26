"""K3: SM-2 is pure: pin the schedule with fixed inputs."""
import pytest

from app.features.recall.sm2 import MIN_EASE, Schedule, review

NEW = Schedule(ease=2.5, interval_days=0, repetitions=0)


def test_good_answers_grow_1_6_then_times_ease():
    s1 = review(NEW, 4)
    s2 = review(s1, 4)
    s3 = review(s2, 4)
    assert (s1.interval_days, s2.interval_days, s3.interval_days) == (1, 6, 15)
    assert s3.ease == pytest.approx(2.5)        # grade 4 keeps ease


def test_easy_raises_ease_hard_lowers_it():
    assert review(NEW, 5).ease == pytest.approx(2.6)
    assert review(NEW, 3).ease == pytest.approx(2.36)


def test_forgetting_resets_and_ease_has_a_floor():
    s = Schedule(ease=1.35, interval_days=40, repetitions=6)
    r = review(s, 1)
    assert (r.interval_days, r.repetitions, r.ease) == (0, 0, MIN_EASE)   # 0 = again in AGAIN_MINUTES


def test_bad_grade_rejected():
    with pytest.raises(ValueError):
        review(NEW, 6)


def test_first_answer_spreads_by_grade():
    # owner 2026-12-26: again 10 min, hard/good 1 day, easy 4 days on the first answer
    assert [review(NEW, g).interval_days for g in (1, 3, 4, 5)] == [0, 1, 1, 4]
    assert review(review(NEW, 5), 4).interval_days == 6
