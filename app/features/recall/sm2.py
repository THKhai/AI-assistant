"""SM-2 spaced repetition (Wozniak, 1987). Pure function, no DB, no clock.

grade 0-5: < 3 = forgotten, 3 = hard, 4 = good, 5 = easy.
Owner's tweaks (2026-12-26), so a low grade comes back sooner than a high one from the first answer:
- forgotten: interval 0 = again later today (the caller schedules AGAIN_MINUTES), not tomorrow
- easy on a card's first successful answer: 4 days instead of 1
- hard from the second answer on: half of what good would give, but at least 1 day past the last
  interval (plain SM-2 gave hard 6 = good 6, then 14 vs 16)
- ease is stored rounded to 2 decimals (no 2.3200000000000003)
"""
from __future__ import annotations

import math
from dataclasses import dataclass

MIN_EASE = 1.3
AGAIN_MINUTES = 10     # interval 0 → ask again this many minutes later
FIRST_EASY_DAYS = 4

# Telegram / web buttons → SM-2 grades
GRADES = {"again": 1, "hard": 3, "good": 4, "easy": 5}


def _round(x: float) -> int:
    """Half up, exactly like JS Math.round: the web labels in recall/sm2.ts must show what is stored.
    Python's round() is banker's rounding (round(8.5) == 8), which made labels 1 day off (QC 2026-12-27)."""
    return math.floor(x + 0.5)


@dataclass(frozen=True)
class Schedule:
    ease: float
    interval_days: int
    repetitions: int


def review(s: Schedule, grade: int) -> Schedule:
    if not 0 <= grade <= 5:
        raise ValueError("grade must be 0..5")
    ease = _round(max(MIN_EASE, s.ease + 0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02)) * 100) / 100
    if grade < 3:
        return Schedule(ease=ease, interval_days=0, repetitions=0)
    reps = s.repetitions + 1
    if reps == 1:
        interval = FIRST_EASY_DAYS if grade == 5 else 1
    elif grade == 3:                                  # good keeps ease, so good's interval uses s.ease
        good = 6 if reps == 2 else _round(s.interval_days * s.ease)
        interval = max(s.interval_days + 1, _round(good / 2))
    else:
        interval = 6 if reps == 2 else _round(s.interval_days * ease)
    return Schedule(ease=ease, interval_days=interval, repetitions=reps)
