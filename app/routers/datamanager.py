"""Màn hình Data Manager: upload và duyệt file, upload history, gỡ file, action log (UC-017 đến UC-020)."""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .. import actionlog, db, importer, reports, scheduler, snapshots
from .deps import data_manager

router = APIRouter(prefix="/api", tags=["data manager"])


def _run(fn):
    try:
        return fn()
    except importer.FileError as e:
        raise HTTPException(e.status, e.message)


# ------------------------------------------------------------------ file dữ liệu

@router.post("/files")
async def upload(file: UploadFile, user: dict = Depends(data_manager)):
    content = await file.read()
    with db.get_conn() as conn:
        return importer.upload(conn, user["id"], file.filename or "upload", content)


@router.post("/files/{file_id}/approve")
def approve(file_id: int, user: dict = Depends(data_manager)):
    with db.get_conn() as conn:
        out = _run(lambda: importer.approve(conn, file_id))
    out["refreshed_at"] = scheduler.refresh(reason=f"file approved: {out['filename']}")
    return out


@router.post("/files/{file_id}/reject")
def reject(file_id: int, user: dict = Depends(data_manager)):
    with db.get_conn() as conn:
        return _run(lambda: importer.reject(conn, file_id))


@router.delete("/files/{file_id}/pending")
def discard(file_id: int, user: dict = Depends(data_manager)):
    with db.get_conn() as conn:
        _run(lambda: importer.discard(conn, file_id))
    return {"ok": True}


@router.post("/files/{file_id}/remove")
def remove(file_id: int, user: dict = Depends(data_manager)):
    with db.get_conn() as conn:
        out = _run(lambda: importer.remove(conn, file_id, user))
    out["refreshed_at"] = scheduler.refresh(reason=f"file removed: {out['filename']}")
    return out


@router.get("/files")
def history(q: str = "", user: dict = Depends(data_manager)):
    with db.get_conn() as conn:
        return importer.history(conn, q)


# ------------------------------------------------------------------ action log

@router.get("/action-log")
def action_log(member: str = "", user: dict = Depends(data_manager)):
    with db.get_conn() as conn:
        return actionlog.entries(conn, member)


def _entry(conn, entry_id: int) -> dict:
    e = actionlog.get(conn, entry_id)
    if e is None:
        raise HTTPException(404, "Log entry not found.")
    if e["item_status"] == "copy_removed":
        raise HTTPException(410, f"The copy of \"{e['item_name']}\" is no longer available: its owner deleted it "
                                 f"more than 30 days ago. The log entry is kept.")
    return e


@router.get("/action-log/{entry_id}/item")
def open_item(entry_id: int, user: dict = Depends(data_manager)):
    """Mở báo cáo hoặc snapshot mà mục log nhắc tới (kể cả bản sao trong 30 ngày sau khi bị xóa)."""
    with db.get_conn() as conn:
        e = _entry(conn, entry_id)
        if e["item_type"] == "snapshot":
            item = snapshots.get(conn, e["item_id"], with_data=True)
        else:
            item = reports.get(conn, e["item_id"])
            item.pop("pdf_path", None)
    return {"entry": e, "item_type": e["item_type"], "item": item}


@router.get("/action-log/{entry_id}/pdf")
def open_pdf(entry_id: int, user: dict = Depends(data_manager)):
    with db.get_conn() as conn:
        e = _entry(conn, entry_id)
        r = reports.get(conn, e["item_id"]) if e["item_type"] == "report" else None
    if not r or not r["pdf_path"] or not Path(r["pdf_path"]).exists():
        raise HTTPException(404, "The PDF file is missing.")
    return FileResponse(r["pdf_path"], media_type="application/pdf", filename=f"{r['name']}.pdf",
                        content_disposition_type="inline")
