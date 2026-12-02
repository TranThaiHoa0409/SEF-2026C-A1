"""Dashboard: danh mục widget, lựa chọn, bố cục, kỳ (UC-001 đến UC-004)."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import dashboard, db, scheduler
from .deps import business_user

router = APIRouter(prefix="/api", tags=["dashboard"])


class SelectionBody(BaseModel):
    widget_ids: list[str]
    reset: bool = False


class LayoutBody(BaseModel):
    widget_ids: list[str]


class PeriodBody(BaseModel):
    period_key: str
    start: Optional[date] = None
    end: Optional[date] = None


def _run(fn, user: dict, *args):
    try:
        with db.get_conn() as conn:
            return fn(conn, user["id"], *args)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except dashboard.SaveError as e:
        raise HTTPException(500, str(e))


@router.get("/widgets")
def widgets(user: dict = Depends(business_user)):
    return _run(dashboard.catalogue, user)


@router.get("/dashboard")
def get_dashboard(user: dict = Depends(business_user)):
    data = _run(dashboard.build, user)
    data["last_refresh"] = scheduler.last_refresh()
    return data


@router.put("/dashboard/selection")
def save_selection(body: SelectionBody, user: dict = Depends(business_user)):
    return _run(dashboard.save_selection, user, body.widget_ids, body.reset)


@router.put("/dashboard/layout")
def save_layout(body: LayoutBody, user: dict = Depends(business_user)):
    return _run(dashboard.save_layout, user, body.widget_ids)


@router.put("/dashboard/period")
def save_period(body: PeriodBody, user: dict = Depends(business_user)):
    return _run(dashboard.save_period, user, body.period_key, body.start, body.end)
