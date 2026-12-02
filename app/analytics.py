"""So sánh một KPI giữa hai kỳ cùng độ dài (UC-008). Mọi giá trị KPI lấy từ app/kpi.py."""
import sqlite3
from datetime import date, timedelta
from typing import Optional

from . import config, kpi

COMPARE_LENGTHS = [7, 30]


def compare_periods(length: int, a_start: date, b_start: date,
                    today: Optional[date] = None) -> tuple[kpi.Period, kpi.Period]:
    """Hai kỳ cùng số ngày từ hai ngày bắt đầu; hệ thống tự tính ngày kết thúc.

    Kỳ trùng nhau (có chung ít nhất một ngày) bị từ chối. Kỳ chạm tới tương lai cũng bị từ chối.
    """
    today = today or config.today()
    if length not in COMPARE_LENGTHS:
        raise ValueError("Choose a duration of 7 days or 30 days.")
    a = kpi.Period(a_start, a_start + timedelta(days=length - 1))
    b = kpi.Period(b_start, b_start + timedelta(days=length - 1))
    for name, p in (("Period A", a), ("Period B", b)):
        if p.end > today:
            raise ValueError(f"{name} would end on {p.end:%d %b %Y}, which is in the future. "
                             "Choose an earlier start date.")
    if a.start <= b.end and b.start <= a.end:
        raise ValueError("The two periods overlap or are the same. Change the start date of one period.")
    return a, b


def compare(conn: sqlite3.Connection, name: str, a: kpi.Period, b: kpi.Period,
            flt: Optional[kpi.Filter] = None) -> dict:
    """Giá trị A, B, chênh lệch B − A và % chênh lệch so với A.

    Kỳ không có dữ liệu: value None ("N/A"), chênh lệch None, không bao giờ là 0.
    A bằng 0: có chênh lệch số, % là None.
    """
    if name not in kpi.KPI_NAMES:
        raise ValueError("Choose a KPI from the list.")
    ra, rb = kpi.compute(conn, name, a, flt), kpi.compute(conn, name, b, flt)
    diff = pct = None
    if ra.value is not None and rb.value is not None:
        diff = rb.value - ra.value
        if ra.unit == "money":
            diff = round(diff, 2)
        pct = None if ra.value == 0 else diff / ra.value
    status = "ok"
    if ra.status == "not_applicable":
        status = "not_applicable"
    elif ra.value is None and rb.value is None:
        status = "no_data"
    elif ra.value is None or rb.value is None:
        status = "partial"
    empty = [lbl for lbl, r, p in (("Period A", ra, a), ("Period B", rb, b)) if r.value is None]
    message = None
    if status == "not_applicable":
        message = ra.message
    elif empty:
        parts = [f"{lbl} ({p.dates_text})" for lbl, r, p in
                 (("Period A", ra, a), ("Period B", rb, b)) if r.value is None]
        message = (f"No {name} data for {' and '.join(parts)}. Filter: {kpi.filter_text(flt)}. "
                   "Values and differences are shown as N/A.")
    return {"kpi": name, "unit": ra.unit, "status": status, "message": message,
            "a": a.to_dict() | {"value": ra.value, "status": ra.status},
            "b": b.to_dict() | {"value": rb.value, "status": rb.status},
            "difference": diff, "percent": pct}
