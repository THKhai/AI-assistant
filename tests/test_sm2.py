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


def test_hard_is_half_of_good_and_still_grows():
    # owner 2026-12-27: hard clearly shorter than good from the second answer on
    s1 = review(NEW, 4)                                   # 1 day
    assert review(s1, 3).interval_days == 3 and review(s1, 4).interval_days == 6
    s2 = review(s1, 4)                                    # 6 days, ease 2.5
    assert review(s2, 4).interval_days == 15 and review(s2, 3).interval_days == 8
    small = Schedule(ease=1.3, interval_days=2, repetitions=3)
    assert review(small, 3).interval_days == 3            # never shorter than last interval + 1


def test_ease_is_rounded_to_two_decimals():
    assert review(Schedule(ease=2.36, interval_days=6, repetitions=2), 3).ease == 2.22


def test_half_rounds_up_like_the_web_labels():
    # QC 2026-12-27: Python's banker's rounding stored 8 where the web label (Math.round) showed 9
    assert review(Schedule(ease=2.8, interval_days=6, repetitions=2), 3).interval_days == 9
    assert review(Schedule(ease=2.75, interval_days=6, repetitions=2), 4).interval_days == 17


def test_python_and_web_schedules_agree():
    """Run frontend/src/app/features/recall/sm2.ts's rule in node over a grid and compare with review()."""
    import json
    import shutil
    import subprocess
    from pathlib import Path
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    ts = (Path(__file__).resolve().parents[1] / "frontend/src/app/features/recall/sm2.ts").read_text(encoding="utf-8")
    body = ts[ts.index("export function nextInterval"):ts.index("export const days")]
    js = body.replace("export function nextInterval(c: Pick<Card, 'ease' | 'interval_days' | 'repetitions'>, grade: number): number",
                      "function nextInterval(c, grade)")
    cases = [(e / 100, i, r, g) for e in range(130, 351, 7) for i in range(0, 40, 3) for r in range(0, 5) for g in (1, 3, 4, 5)]
    script = js + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map(([e,i,r,g]) => nextInterval({{ease:e,interval_days:i,repetitions:r}}, g))));"
    web = json.loads(subprocess.run([node], input=script, capture_output=True, text=True, check=True).stdout)
    py = [review(Schedule(e, i, r), g).interval_days for e, i, r, g in cases]
    diff = [(c, w, p) for c, w, p in zip(cases, web, py) if w != p]
    assert diff == [], diff[:5]
