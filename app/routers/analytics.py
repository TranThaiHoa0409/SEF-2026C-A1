"""Analytics: trend, so sánh hai kỳ, bộ lọc, drill-down (UC-007 đến UC-010)."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import analytics, db, kpi
from .deps import business_user

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

# Mô phỏng lỗi truy xuất (công cụ demo) để thấy thông báo lỗi có Retry, khác với no-data.
failure = {"retrieval": False}


def _check_failure() -> None:
    if failure["retrieval"]:
        raise HTTPException(503, "The data could not be retrieved (simulated failure). Your selection is kept. "
                                 "Use Retry to try again.")


def _filter(text: Optional[str]) -> Optional[kpi.Filter]:
    try:
        return kpi.parse_filter(text)
    except ValueError as e:
        raise HTTPException(400, str(e))


def _filter_dict(flt: Optional[kpi.Filter]) -> Optional[dict]:
    return {"column": flt.column, "value": flt.value, "label": flt.label} if flt else None


@router.get("/filters")
def filters(user: dict = Depends(business_user)):
    """Chỉ các danh mục và giá trị có trong dữ liệu đang được duyệt."""
    with db.get_conn() as conn:
        return {"categories": [c for c in kpi.filter_values(conn) if c["values"]]}


@router.get("/trend")
def trend(kpi_name: str = Query(alias="kpi"), period: str = "last_7_days", filter: Optional[str] = None,
          user: dict = Depends(business_user)):
    if period not in kpi.TREND_PERIODS:
        raise HTTPException(400, f"Unknown period '{period}'")
    if kpi_name not in kpi.KPI_NAMES:
        raise HTTPException(400, f"Choose one of: {', '.join(kpi.KPI_NAMES)}")
    flt = _filter(filter)
    _check_failure()
    p = kpi.resolve_period(period)
    with db.get_conn() as conn:
        s = kpi.series(conn, kpi_name, p, flt)
        total = kpi.compute(conn, kpi_name, p, flt)
    return s | {"period": p.to_dict(), "filter": _filter_dict(flt), "total": total.value,
                "kpis": kpi.KPI_NAMES,
                "periods": [{"key": k, "label": kpi.PERIOD_LABELS[k]} for k in kpi.TREND_PERIODS]}


@router.get("/compare")
def compare(length: int, a_start: date, b_start: date, kpi_name: str = Query(alias="kpi"),
            filter: Optional[str] = None, user: dict = Depends(business_user)):
    flt = _filter(filter)
    try:
        a, b = analytics.compare_periods(length, a_start, b_start)
    except ValueError as e:
        raise HTTPException(400, str(e))
    _check_failure()
    try:
        with db.get_conn() as conn:
            result = analytics.compare(conn, kpi_name, a, b, flt)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return result | {"length": length, "filter": _filter_dict(flt)}


@router.get("/drilldown")
def drilldown(start: str, end: str, kpi_name: str = Query(alias="kpi"), filter: Optional[str] = None,
              user: dict = Depends(business_user)):
    flt = _filter(filter)
    _check_failure()
    try:
        lo, hi = kpi.parse_span(start, end)
        with db.get_conn() as conn:
            out = kpi.records(conn, kpi_name, lo, hi, flt)
            names = {r["id"]: r["filename"] for r in conn.execute("SELECT id, filename FROM data_files")}
    except ValueError as e:
        raise HTTPException(400, str(e))
    for r in out["rows"]:
        r["source_file"] = names.get(r.pop("file_id", None), "")
    return out | {"filter": _filter_dict(flt)}
