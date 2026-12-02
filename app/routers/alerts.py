"""Rule cảnh báo, danh sách thông báo trong app, công tắc Email alerts (UC-013)."""
from typing import Optional, Union

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import alerts, auth, db, notify
from .deps import business_user

router = APIRouter(prefix="/api", tags=["alerts"])


class RuleBody(BaseModel):
    kpi: str = ""
    condition: str = ""
    threshold: Optional[Union[float, str]] = None


class SettingsBody(BaseModel):
    email_alerts: bool


@router.get("/alert-rules")
def list_rules(user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        return alerts.list_rules(conn, user["id"])


@router.post("/alert-rules")
def create_rule(body: RuleBody, user: dict = Depends(business_user)):
    try:
        with db.get_conn() as conn:
            return alerts.create_rule(conn, user["id"], body.kpi, body.condition, body.threshold)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(500, str(e))


@router.delete("/alert-rules/{rule_id}")
def delete_rule(rule_id: str, user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        auth.require(user, "manage_rule", alerts.get_rule(conn, rule_id))
        alerts.delete_rule(conn, rule_id)
    return {"ok": True}


# Thông báo trong app: mọi vai trò (Data Manager và User Administrator nhận thông báo gỡ file).
@router.get("/notifications")
def notifications(user: dict = Depends(auth.current_user)):
    with db.get_conn() as conn:
        items = notify.list_for(conn, user["id"])
    return {"unread": sum(not n["is_read"] for n in items), "items": items}


@router.post("/notifications/{notification_id}/read")
def mark_read(notification_id: int, user: dict = Depends(auth.current_user)):
    with db.get_conn() as conn:
        if not notify.mark_read(conn, user["id"], notification_id):
            raise HTTPException(403, auth.NO_ACCESS)
    return {"ok": True}


@router.get("/notification-settings")
def get_settings(user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        return notify.get_settings(conn, user["id"])


@router.put("/notification-settings")
def save_settings(body: SettingsBody, user: dict = Depends(business_user)):
    with db.get_conn() as conn:
        return notify.save_settings(conn, user["id"], body.email_alerts)
