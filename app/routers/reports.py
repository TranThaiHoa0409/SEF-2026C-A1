"""Báo cáo PDF, báo cáo định kỳ, chia sẻ báo cáo cho nhóm (UC-011, UC-012)."""
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from .. import auth, db, reports, shares
from .deps import business_user

router = APIRouter(prefix="/api", tags=["reports"])


class ReportBody(BaseModel):
    kpis: list[str] = []
    period_key: str = "last_7_days"
    start: Optional[str] = None
    end: Optional[str] = None
    confirm_partial: bool = False


class ScheduleBody(BaseModel):
    kpis: list[str] = []
    period_key: str = "last_7_days"
    frequency: str = "weekly"


class GroupsBody(BaseModel):
    group_ids: list[str] = []


def _error(e: reports.ReportError) -> JSONResponse:
    return JSONResponse(status_code=e.status, content={"detail": e.message, **e.extra})


def _report(conn, user: dict, report_id: int, action: str) -> dict:
    r = reports.get(conn, report_id)
    auth.require(user, action, r)
    return r


@router.post("/reports")
def create(body: ReportBody, user: dict = Depends(business_user)):
    try:
        with db.get_conn() as conn:
            return reports.generate(conn, user, body.kpis, body.period_key, body.start, body.end, body.confirm_partial)
    except reports.ReportError as e:
        return _error(e)


@router.get("/reports")
def list_reports(user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        return reports.list_for(conn, user["id"])


@router.get("/reports/{report_id}")
def view(report_id: int, user: dict = Depends(auth.current_user)):
    with db.get_conn() as conn:
        r = _report(conn, user, report_id, "view_report")
        r.pop("pdf_path", None)
        r["is_owner"] = r["owner_id"] == user["id"]
        if r["is_owner"]:
            r["shares"] = shares.list_shares(conn, "report", report_id)
            r["my_groups"] = shares.user_groups(conn, user["id"])
        return r


@router.get("/reports/{report_id}/pdf")
def download(report_id: int, user: dict = Depends(auth.current_user)):
    with db.get_conn() as conn:
        r = _report(conn, user, report_id, "view_report")
    if not r["pdf_path"] or not Path(r["pdf_path"]).exists():
        raise HTTPException(404, "The PDF file is missing.")
    return FileResponse(r["pdf_path"], media_type="application/pdf", filename=f"{r['name']}.pdf",
                        content_disposition_type="inline")


@router.delete("/reports/{report_id}")
def delete(report_id: int, user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        _report(conn, user, report_id, "delete_report")
        reports.delete(conn, report_id)
    return {"ok": True}


@router.post("/reports/{report_id}/shares")
def share(report_id: int, body: GroupsBody, user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        r = _report(conn, user, report_id, "share_report")
        try:
            return shares.share(conn, user, r, "report", body.group_ids)
        except shares.ShareError as e:
            raise HTTPException(e.status, e.message)


@router.delete("/reports/{report_id}/shares/{group_id}")
def stop_sharing(report_id: int, group_id: str, user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        _report(conn, user, report_id, "share_report")
        shares.stop(conn, "report", report_id, group_id)
        return shares.list_shares(conn, "report", report_id)


# ------------------------------------------------------------------ lịch

@router.get("/schedules")
def list_schedules(user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        return reports.list_schedules(conn, user["id"])


@router.post("/schedules")
def create_schedule(body: ScheduleBody, user: dict = Depends(business_user)):
    try:
        with db.get_conn() as conn:
            return reports.create_schedule(conn, user["id"], body.kpis, body.period_key, body.frequency)
    except reports.ReportError as e:
        return _error(e)


@router.delete("/schedules/{schedule_id}")
def cancel_schedule(schedule_id: int, user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        s = reports.get_schedule(conn, schedule_id)
        auth.require(user, "manage_schedule", s)
        reports.cancel_schedule(conn, schedule_id)
    return {"ok": True}
