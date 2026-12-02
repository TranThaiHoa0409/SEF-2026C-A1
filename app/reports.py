"""Báo cáo PDF và báo cáo định kỳ (UC-011).

- Báo cáo là bản chụp số liệu lúc tạo: refresh dữ liệu hay gỡ file sau đó không làm đổi PDF.
- Mọi lần xuất PDF (tay hoặc định kỳ) được ghi vào action log.
- Chủ sở hữu xóa báo cáo: ẩn khỏi danh sách, bỏ chia sẻ; bản sao giữ 30 ngày cho Data Manager.
"""
import calendar
import json
import logging
import sqlite3
from datetime import date, datetime, timedelta
from typing import Optional

from . import actionlog, alerts, config, db, kpi, notify, pdf, shares

log = logging.getLogger("bizboard.reports")
FMT = "%Y-%m-%d %H:%M:%S"
FREQUENCIES = {"daily": "Daily", "weekly": "Weekly", "monthly": "Monthly"}
PERIOD_KEYS = kpi.DASHBOARD_PERIODS + ["custom"]


class ReportError(Exception):
    """status: 400 thiếu/sai input, 409 cần xác nhận, 422 không có dữ liệu, 500 lỗi PDF."""

    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


def default_name(period: kpi.Period, generated_at: str) -> str:
    """Tên mặc định từ kỳ và ngày giờ tạo, ví dụ 'Last 7 days report, 2 Dec 2026 09:55'."""
    t = datetime.strptime(generated_at, FMT)
    return f"{period.label} report, {t.day} {t:%b %Y %H:%M}"


def validate(kpis: list[str], period_key: str, start: Optional[str] = None, end: Optional[str] = None) -> kpi.Period:
    if not kpis:
        raise ReportError(400, "Choose at least one KPI.")
    unknown = [k for k in kpis if k not in kpi.KPI_NAMES]
    if unknown:
        raise ReportError(400, f"Unknown KPI: {', '.join(unknown)}")
    if period_key not in PERIOD_KEYS:
        raise ReportError(400, "Choose a period: Today, Last 7 days, Last 30 days, This month or Custom range.")
    if period_key != "custom":
        return kpi.resolve_period(period_key)
    try:
        s, e = date.fromisoformat(start or ""), date.fromisoformat(end or "")
    except ValueError:
        raise ReportError(400, "Choose a start date and an end date for the custom range.")
    try:
        return kpi.custom_period(s, e)
    except ValueError as err:
        raise ReportError(400, f"{err} Fix the custom range.")


def generate(conn: sqlite3.Connection, owner: dict, kpis: list[str], period_key: str, start: Optional[str] = None,
             end: Optional[str] = None, confirm_partial: bool = False, schedule_id: Optional[int] = None) -> dict:
    """Tạo báo cáo. Một số KPI không có dữ liệu: cần xác nhận (confirm_partial)."""
    period = validate(kpis, period_key, start, end)
    results = [kpi.compute(conn, k, period) for k in kpi.KPI_NAMES if k in kpis]   # giữ thứ tự KPI chung
    with_data = [r for r in results if r.status == "ok"]
    missing = [r.name for r in results if r.status != "ok"]
    if not with_data:
        raise ReportError(422, f"None of the selected KPIs have data for {period.label}: {period.dates_text}. "
                               "No report was created.", missing=missing)
    if missing and not confirm_partial:
        raise ReportError(409, f"These KPIs have no data for {period.label}: {period.dates_text}.",
                          missing=missing, period=period.to_dict())

    generated_at = config.now().strftime(FMT)
    name = default_name(period, generated_at)
    period_text = f"{period.label}: {period.dates_text} {period.end.year}"
    cur = conn.execute(
        "INSERT INTO reports (owner_id, name, kpis_json, period_start, period_end, period_label, generated_at,"
        " schedule_id) VALUES (?,?,?,?,?,?,?,?)",
        (owner["id"], name, json.dumps([r.to_dict() for r in with_data]), period.start.isoformat(),
         period.end.isoformat(), period.label, generated_at, schedule_id),
    )
    report_id = cur.lastrowid
    path = config.reports_dir() / f"report_{report_id}.pdf"
    try:
        pdf.build(path, name, period_text, generated_at, owner["name"],
                  [(r.name, alerts.fmt_value(r.value, r.unit)) for r in with_data])
    except Exception as e:  # noqa: BLE001
        log.warning("PDF for report %s failed: %s", report_id, e)
        path.unlink(missing_ok=True)
        conn.execute("DELETE FROM reports WHERE id = ?", (report_id,))
        raise ReportError(500, "The PDF could not be created, so no report was saved. Please try again.")
    conn.execute("UPDATE reports SET pdf_path = ? WHERE id = ?", (str(path), report_id))
    actionlog.record(conn, owner["id"], "pdf_export", "report", report_id, name, scheduled=schedule_id is not None)
    return get(conn, report_id) | {"skipped": missing}


def get(conn: sqlite3.Connection, report_id: int) -> Optional[dict]:
    row = conn.execute("SELECT r.*, u.name AS owner_name FROM reports r JOIN users u ON u.id = r.owner_id"
                       " WHERE r.id = ?", (report_id,)).fetchone()
    if row is None:
        return None
    d = dict(row)
    d["kpis"] = json.loads(d.pop("kpis_json"))
    d["period"] = {"label": d["period_label"], "start": d["period_start"], "end": d["period_end"],
                   "dates_text": kpi.format_range(date.fromisoformat(d["period_start"]),
                                                  date.fromisoformat(d["period_end"]))}
    return d


def delete(conn: sqlite3.Connection, report_id: int) -> None:
    """Ẩn khỏi danh sách và bỏ mọi chia sẻ. PDF giữ 30 ngày cho Data Manager (action log)."""
    shares.stop_all(conn, "report", report_id)
    conn.execute("UPDATE reports SET deleted_at = ? WHERE id = ?", (config.now().strftime(FMT), report_id))


def list_for(conn: sqlite3.Connection, user_id: str) -> dict:
    cols = ("r.id, r.owner_id, u.name AS owner_name, r.name, r.period_label, r.period_start, r.period_end,"
            " r.generated_at, r.schedule_id")
    mine = conn.execute(f"SELECT {cols} FROM reports r JOIN users u ON u.id = r.owner_id"
                        " WHERE r.owner_id = ? AND r.deleted_at IS NULL ORDER BY r.generated_at DESC, r.id DESC",
                        (user_id,)).fetchall()
    shared = conn.execute(
        f"SELECT DISTINCT {cols} FROM reports r JOIN users u ON u.id = r.owner_id"
        " JOIN shares s ON s.item_type = 'report' AND s.item_id = r.id JOIN group_members m ON m.group_id = s.group_id"
        " WHERE m.user_id = ? AND r.owner_id != ? AND r.deleted_at IS NULL ORDER BY r.generated_at DESC, r.id DESC",
        (user_id, user_id)).fetchall()

    def item(row, with_shares: bool) -> dict:
        d = dict(row)
        d["dates_text"] = kpi.format_range(date.fromisoformat(d["period_start"]), date.fromisoformat(d["period_end"]))
        if with_shares:
            d["shared_with"] = [s["group_name"] for s in shares.list_shares(conn, "report", d["id"])]
        return d
    return {"mine": [item(r, True) for r in mine], "shared_with_me": [item(r, False) for r in shared]}


# ------------------------------------------------------------------ lịch định kỳ

def next_run(at: datetime, frequency: str) -> datetime:
    if frequency == "daily":
        return at + timedelta(days=1)
    if frequency == "weekly":
        return at + timedelta(days=7)
    month = at.month % 12 + 1
    year = at.year + (at.month == 12)
    day = min(at.day, calendar.monthrange(year, month)[1])
    return at.replace(year=year, month=month, day=day)


def _schedule_dict(row) -> dict:
    d = dict(row)
    d["kpis"] = json.loads(d.pop("kpis_json"))
    d["period_label"] = kpi.PERIOD_LABELS[d["period_key"]]
    d["frequency_label"] = FREQUENCIES[d["frequency"]]
    return d


def list_schedules(conn: sqlite3.Connection, user_id: str) -> list[dict]:
    rows = conn.execute("SELECT * FROM report_schedules WHERE owner_id = ? ORDER BY id", (user_id,)).fetchall()
    return [_schedule_dict(r) for r in rows]


def get_schedule(conn: sqlite3.Connection, schedule_id: int) -> Optional[dict]:
    row = conn.execute("SELECT * FROM report_schedules WHERE id = ?", (schedule_id,)).fetchone()
    return _schedule_dict(row) if row else None


def create_schedule(conn: sqlite3.Connection, user_id: str, kpis: list[str], period_key: str, frequency: str) -> dict:
    """Báo cáo định kỳ dùng kỳ có sẵn (kỳ tự trượt theo ngày chạy); lần chạy đầu sau một chu kỳ."""
    if period_key == "custom":
        raise ReportError(400, "A scheduled report needs a predefined period, not a custom range.")
    validate(kpis, period_key)
    if frequency not in FREQUENCIES:
        raise ReportError(400, "Choose how often: Daily, Weekly or Monthly.")
    at = config.now().replace(second=0)
    cur = conn.execute("INSERT INTO report_schedules (owner_id, kpis_json, period_key, frequency, created_at, next_run)"
                       " VALUES (?,?,?,?,?,?)", (user_id, json.dumps(kpis), period_key, frequency,
                                                 at.strftime(FMT), next_run(at, frequency).strftime(FMT)))
    return get_schedule(conn, cur.lastrowid)


def cancel_schedule(conn: sqlite3.Connection, schedule_id: int) -> None:
    """Dừng các lần chạy sau; báo cáo đã tạo vẫn giữ."""
    conn.execute("DELETE FROM report_schedules WHERE id = ?", (schedule_id,))


def run_due_schedules(at: Optional[datetime] = None, force_ids: Optional[list[int]] = None) -> list[dict]:
    """Chạy các lịch đến hạn. Có báo cáo hay không, người dùng đều được báo trong app và qua email."""
    at = at or config.now()
    done = []
    with db.get_conn() as conn:
        if force_ids:
            marks = ",".join("?" * len(force_ids))
            due = conn.execute(f"SELECT s.*, u.name AS owner_name FROM report_schedules s JOIN users u ON u.id = s.owner_id"
                               f" WHERE s.id IN ({marks}) ORDER BY s.id", force_ids).fetchall()
        else:
            due = conn.execute("SELECT s.*, u.name AS owner_name FROM report_schedules s JOIN users u ON u.id = s.owner_id"
                               " WHERE s.next_run <= ? AND u.status = 'Active' ORDER BY s.id",
                               (at.strftime(FMT),)).fetchall()
    for s in due:
        owner = {"id": s["owner_id"], "name": s["owner_name"]}
        label = f"{FREQUENCIES[s['frequency']]} report ({kpi.PERIOD_LABELS[s['period_key']]})"
        with db.get_conn() as conn:
            try:
                report = generate(conn, owner, json.loads(s["kpis_json"]), s["period_key"],
                                  confirm_partial=True, schedule_id=s["id"])
                notify.notify(conn, owner["id"], "report", f"Scheduled report ready: {report['name']}",
                              f"Your {label.lower()} for {report['period']['dates_text']} was added to My reports.",
                              email=True, link=f"#/report/{report['id']}")
                result = f"Created {report['name']}"
                done.append({"schedule_id": s["id"], "report_id": report["id"]})
            except ReportError as e:
                notify.notify(conn, owner["id"], "report", f"Scheduled report not created: {label}",
                              f"No report was created this time. {e.message}", email=True, link="#/reports")
                result = f"Not created: {e.message}"
                done.append({"schedule_id": s["id"], "error": e.message})
            nxt = datetime.strptime(s["next_run"], FMT)
            while nxt <= at:
                nxt = next_run(nxt, s["frequency"])
            conn.execute("UPDATE report_schedules SET next_run = ?, last_result = ? WHERE id = ?",
                         (nxt.strftime(FMT), result, s["id"]))
    return done
