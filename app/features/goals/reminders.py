"""Goals: reminder and evening-warning texts. Plain strings; the Telegram adapter sends them."""
from __future__ import annotations

import math

from app.features.goals.tools import PaceOut


def pace_warning(p: PaceOut) -> str | None:
    """Plain-text warning with 2 options, or None when the goal is fine (silence = on track)."""
    if p.status == "overdue":
        return (f"⚠️ {p.title}: đã quá hạn {p.deadline:%d/%m}, còn {p.units_left}/{p.total_units} phần.\n"
                f"Phương án: (1) dời deadline, (2) bỏ bớt phần ít quan trọng.")
    if p.status != "behind":
        return None
    need = math.ceil(p.required_per_day * 10) / 10
    can_finish = math.floor(p.current_per_day * p.days_left)
    hours = ""
    if p.units_done and p.minutes_logged:
        per_unit = p.minutes_logged / p.units_done
        hours = f" (~{need * per_unit / 60:.1f} giờ/ngày)"
    return (f"⚠️ {p.title}: đang chậm {p.behind_by:.1f} phần, còn {p.days_left} ngày, còn {p.units_left} phần.\n"
            f"Cần {need} phần/ngày{hours}, hiện đang {p.current_per_day:.1f} phần/ngày.\n"
            f"Phương án: (1) tăng lên {need} phần/ngày, "
            f"(2) giữ tốc độ hiện tại và bỏ bớt {max(p.units_left - can_finish, 0)} phần.")
