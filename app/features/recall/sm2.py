"""SM-2 spaced repetition (Wozniak, 1987). Pure function, no DB, no clock.

grade 0-5: < 3 = forgotten (start over tomorrow), 3 = hard, 4 = good, 5 = easy.
"""
from __future__ import annotations

from dataclasses import dataclass

MIN_EASE = 1.3

# Telegram / web buttons → SM-2 grades
GRADES = {"again": 1, "hard": 3, "good": 4, "easy": 5}


@dataclass(frozen=True)
class Schedule:
    ease: float
    interval_days: int
    repetitions: int


def review(s: Schedule, grade: int) -> Schedule:
    if not 0 <= grade <= 5:
        raise ValueError("grade must be 0..5")
    ease = max(MIN_EASE, s.ease + 0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02))
    if grade < 3:
        return Schedule(ease=ease, interval_days=1, repetitions=0)
    reps = s.repetitions + 1
    interval = 1 if reps == 1 else 6 if reps == 2 else round(s.interval_days * ease)
    return Schedule(ease=ease, interval_days=interval, repetitions=reps)
