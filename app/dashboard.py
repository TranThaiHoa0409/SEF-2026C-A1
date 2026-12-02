"""Danh mục widget và tùy chọn dashboard của từng người (lựa chọn, bố cục, kỳ) – UC-001 đến UC-005."""
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Optional

from . import config, kpi


@dataclass(frozen=True)
class Widget:
    id: str
    kpi: str
    type: str      # summary, chart

    @property
    def name(self) -> str:
        return f"{self.kpi} · {'Summary' if self.type == 'summary' else 'Chart'}"

    @property
    def group(self) -> str:
        return kpi.KPI_BY_NAME[self.kpi].group


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


# Danh mục giống nhau cho mọi người: mỗi KPI có một widget số và một widget biểu đồ.
CATALOGUE: list[Widget] = (
    [Widget(f"{_slug(n)}.summary", n, "summary") for n in kpi.KPI_NAMES]
    + [Widget(f"{_slug(n)}.chart", n, "chart") for n in kpi.KPI_NAMES]
)
# Nhóm theo business metric: Sales, Revenue, Customers, App usage.
GROUP_ORDER = ["Sales", "Revenue", "Customers", "App usage"]
CATALOGUE.sort(key=lambda w: (GROUP_ORDER.index(w.group), kpi.KPI_NAMES.index(w.kpi), w.type != "summary"))
WIDGETS = {w.id: w for w in CATALOGUE}

DEFAULT_WIDGETS = ["total_revenue.summary", "total_sales.summary", "new_customers.summary",
                   "active_users.summary", "total_revenue.chart"]
DEFAULT_PERIOD = "last_7_days"
PERIOD_KEYS = kpi.DASHBOARD_PERIODS + ["custom"]

# Mô phỏng lỗi lưu/tải (công cụ demo) để thấy thông báo lỗi và trạng thái cũ được giữ.
failure = {"save": False, "load": False, "capture": False}


class SaveError(Exception):
    pass


# ------------------------------------------------------------------ tùy chọn

def get_prefs(conn: sqlite3.Connection, user_id: str) -> dict:
    """Tùy chọn đã lưu; người mới nhận bộ mặc định và Last 7 days."""
    row = conn.execute("SELECT * FROM dashboard_prefs WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        return {"widget_ids": list(DEFAULT_WIDGETS), "period_key": DEFAULT_PERIOD,
                "custom_start": None, "custom_end": None}
    return {"widget_ids": json.loads(row["widget_ids_json"]), "period_key": row["period_key"],
            "custom_start": row["custom_start"], "custom_end": row["custom_end"]}


def _save(conn: sqlite3.Connection, user_id: str, prefs: dict) -> dict:
    if failure["save"]:
        raise SaveError("Your changes could not be saved (simulated failure). Your previous dashboard is kept.")
    conn.execute(
        "INSERT INTO dashboard_prefs (user_id, widget_ids_json, period_key, custom_start, custom_end)"
        " VALUES (?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET widget_ids_json = excluded.widget_ids_json,"
        " period_key = excluded.period_key, custom_start = excluded.custom_start, custom_end = excluded.custom_end",
        (user_id, json.dumps(prefs["widget_ids"]), prefs["period_key"], prefs["custom_start"], prefs["custom_end"]),
    )
    return prefs


def _check_ids(ids: list[str]) -> None:
    unknown = [i for i in ids if i not in WIDGETS]
    if unknown:
        raise ValueError(f"Unknown widget(s): {', '.join(unknown)}")
    if len(set(ids)) != len(ids):
        raise ValueError("The same widget cannot be added twice.")


def save_selection(conn: sqlite3.Connection, user_id: str, widget_ids: list[str], reset: bool = False) -> dict:
    """Lưu khi bấm Save. reset=True (đã bấm Reset to default): lấy đúng thứ tự mặc định.

    Ngoài ra widget còn giữ thì giữ vị trí, widget mới thêm vào cuối.
    """
    _check_ids(widget_ids)
    if not widget_ids:
        raise ValueError("Keep at least one widget on your dashboard.")
    prefs = get_prefs(conn, user_id)
    if reset and sorted(widget_ids) == sorted(DEFAULT_WIDGETS):
        prefs["widget_ids"] = list(DEFAULT_WIDGETS)
    else:
        chosen = set(widget_ids)
        kept = [w for w in prefs["widget_ids"] if w in chosen]
        prefs["widget_ids"] = kept + [w for w in widget_ids if w not in kept]
    return _save(conn, user_id, prefs)


def save_layout(conn: sqlite3.Connection, user_id: str, widget_ids: list[str]) -> dict:
    """Lưu thứ tự mới sau mỗi lần kéo thả; phải đúng các widget đang có."""
    _check_ids(widget_ids)
    prefs = get_prefs(conn, user_id)
    if sorted(widget_ids) != sorted(prefs["widget_ids"]):
        raise ValueError("The layout must contain exactly the widgets on your dashboard.")
    prefs["widget_ids"] = widget_ids
    return _save(conn, user_id, prefs)


def period_of(prefs: dict) -> kpi.Period:
    if prefs["period_key"] == "custom":
        return kpi.custom_period(date.fromisoformat(prefs["custom_start"]), date.fromisoformat(prefs["custom_end"]))
    return kpi.resolve_period(prefs["period_key"])


def save_period(conn: sqlite3.Connection, user_id: str, period_key: str,
                start: Optional[date] = None, end: Optional[date] = None) -> dict:
    """Đổi kỳ. Custom range: kiểm tra ngày trước (end trước start hoặc ở tương lai thì báo lỗi)."""
    if period_key not in PERIOD_KEYS:
        raise ValueError(f"Unknown period '{period_key}'")
    prefs = get_prefs(conn, user_id)
    if period_key == "custom":
        if not (start and end):
            raise ValueError("Choose a start date and an end date.")
        if end < start:
            raise ValueError("The end date is before the start date. Fix the dates.")
        if end > config.today():
            raise ValueError("A date is in the future. Fix the dates.")
        prefs.update(period_key="custom", custom_start=start.isoformat(), custom_end=end.isoformat())
    else:
        prefs.update(period_key=period_key)
    if failure["load"]:
        raise SaveError("The KPIs could not load for this period (simulated failure). The previous period is kept.")
    return _save(conn, user_id, prefs)


# ------------------------------------------------------------------ dữ liệu widget

def widget_data(conn: sqlite3.Connection, widget: Widget, period: kpi.Period) -> dict:
    base = {"id": widget.id, "name": widget.name, "kpi": widget.kpi, "type": widget.type,
            "group": widget.group, "unit": kpi.KPI_BY_NAME[widget.kpi].unit}
    if widget.type == "summary":
        r = kpi.compute(conn, widget.kpi, period)
        return base | {"value": r.value, "status": r.status, "message": r.message, "details": r.details}
    s = kpi.series(conn, widget.kpi, period)
    return base | {"status": s["status"], "message": s["message"], "granularity": s["granularity"],
                   "points": s["points"]}


def build(conn: sqlite3.Connection, user_id: str) -> dict:
    """Toàn bộ dữ liệu dashboard của một người theo tùy chọn đã lưu."""
    prefs = get_prefs(conn, user_id)
    period = period_of(prefs)
    widgets = [widget_data(conn, WIDGETS[w], period) for w in prefs["widget_ids"] if w in WIDGETS]
    return {"period": period.to_dict() | {"key": prefs["period_key"]}, "widgets": widgets}


def catalogue(conn: sqlite3.Connection, user_id: str) -> dict:
    """Danh mục cho mọi người, đánh dấu widget đang có trên dashboard."""
    added = set(get_prefs(conn, user_id)["widget_ids"])
    items = [{"id": w.id, "name": w.name, "kpi": w.kpi, "type": w.type, "group": w.group,
              "added": w.id in added} for w in CATALOGUE]
    return {"groups": GROUP_ORDER, "widgets": items, "defaults": DEFAULT_WIDGETS}


def default_snapshot_name(captured_at: str) -> str:
    """Tên mặc định làm từ ngày giờ chụp, ví dụ 'Snapshot 2 Dec 2026, 09:41'."""
    from datetime import datetime
    t = datetime.strptime(captured_at, "%Y-%m-%d %H:%M:%S")
    return f"Snapshot {t.day} {t:%b %Y, %H:%M:%S}"
