"""Công cụ demo (không thuộc SRS): hộp thư giả, mô phỏng lỗi, chạy refresh/báo cáo định kỳ ngay.

Mọi người đã đăng nhập đều mở được để chụp ảnh các luồng lỗi. Không dùng cho sản phẩm thật.
"""
import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .. import alerts, auth, dashboard, db, groups, importer, notify, pdf, reports, scheduler
from . import analytics as analytics_router

router = APIRouter(prefix="/api/dev", tags=["demo tools"])

SWITCHES = {
    "email": (notify.mail_server, "failing", "Email Service is down"),
    "pdf": (pdf.pdf_engine, "failing", "PDF engine fails"),
    "dashboard_save": (dashboard.failure, "save", "Saving dashboard selection/layout fails"),
    "dashboard_load": (dashboard.failure, "load", "Loading KPIs for a new period fails"),
    "capture": (dashboard.failure, "capture", "Capturing a snapshot fails"),
    "retrieval": (analytics_router.failure, "retrieval", "Analytics retrieval fails"),
    "rule_save": (alerts.failure, "save", "Saving an alert rule fails"),
    "file_approve": (importer.failure, "approve", "Adding an approved file's data fails"),
    "file_remove": (importer.failure, "remove", "Removing a file fails"),
    "deactivate": (groups.failure, "deactivate", "Deactivating an account fails"),
}


class Toggle(BaseModel):
    on: bool


def _state() -> dict:
    return {k: {"label": label, "on": bool(d[key])} for k, (d, key, label) in SWITCHES.items()}


@router.get("/state")
def state(user: dict = Depends(auth.current_user)):
    with db.get_conn() as conn:
        rows = conn.execute("SELECT * FROM mailbox ORDER BY id DESC LIMIT 40").fetchall()
    return {"switches": _state(), "last_refresh": scheduler.last_refresh(),
            "mailbox": [dict(r) | {"attempts": json.loads(r["attempts_json"])} for r in rows]}


@router.put("/switches/{name}")
def switch(name: str, body: Toggle, user: dict = Depends(auth.current_user)):
    d, key, _ = SWITCHES[name]
    d[key] = body.on
    return _state()


@router.post("/refresh")
def refresh(user: dict = Depends(auth.current_user)):
    return {"refreshed_at": scheduler.refresh(reason="demo: manual refresh")}


@router.post("/send-mail")
def send_mail(user: dict = Depends(auth.current_user)):
    with db.get_conn() as conn:
        return {"processed": notify.process_mailbox(conn)}


@router.post("/run-my-schedules")
def run_my_schedules(user: dict = Depends(auth.current_user)):
    """Chạy ngay mọi báo cáo định kỳ của người đang đăng nhập (như thể đã đến giờ)."""
    with db.get_conn() as conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM report_schedules WHERE owner_id = ?", (user["id"],))]
    return {"runs": reports.run_due_schedules(force_ids=ids) if ids else []}
