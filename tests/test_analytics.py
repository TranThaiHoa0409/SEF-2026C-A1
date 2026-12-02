"""Trend, so sánh hai kỳ, bộ lọc, drill-down (UC-007 đến UC-010)."""
from datetime import timedelta

import pytest

from app import config
from app.routers import analytics as analytics_router
from conftest import HOA, answer_key, login

TODAY = config.today()
KEY = answer_key()


def test_trend_labels_kpi_period_and_filter(client):
    login(client, HOA)
    t = client.get("/api/analytics/trend?kpi=Total%20Revenue&period=last_30_days&filter=region:North").json()
    assert t["name"] == "Total Revenue" and t["period"]["label"] == "Last 30 days"
    assert t["filter"]["label"] == "Region: North" and len(t["points"]) == 30
    assert [p["key"] for p in t["periods"]] == ["today", "last_7_days", "last_30_days", "this_month", "last_3_months"]


def test_trend_no_data_with_filter(client):
    login(client, HOA)
    t = client.get("/api/analytics/trend?kpi=Total%20Sales&period=last_3_months&filter=product_name:Cold%20Brew%20Kit").json()
    assert t["status"] == "ok"      # có dữ liệu từ 15 Nov
    old = client.get("/api/analytics/compare?kpi=Total%20Sales&length=7&a_start=2026-10-01&b_start=2026-10-10"
                     "&filter=product_name:Cold%20Brew%20Kit").json()
    assert old["status"] == "no_data" and old["a"]["value"] is None and old["difference"] is None
    assert "Product name: Cold Brew Kit" in old["message"] and "N/A" in old["message"]


def test_failed_retrieval_is_an_error_not_no_data(client, monkeypatch):
    login(client, HOA)
    monkeypatch.setitem(analytics_router.failure, "retrieval", True)
    r = client.get("/api/analytics/trend?kpi=Total%20Sales&period=today")
    assert r.status_code == 503 and "Retry" in r.json()["detail"]


def test_compare_two_equal_periods(client):
    login(client, HOA)
    a, b = TODAY - timedelta(days=14), TODAY - timedelta(days=7)
    r = client.get(f"/api/analytics/compare?kpi=Total%20Sales&length=7&a_start={a}&b_start={b}").json()
    days = lambda s: [(s + timedelta(days=i)).isoformat() for i in range(7)]  # noqa: E731
    va = sum(int(KEY[d]["total_sales"]) for d in days(a))
    vb = sum(int(KEY[d]["total_sales"]) for d in days(b))
    assert (r["a"]["value"], r["b"]["value"]) == (va, vb)
    assert r["a"]["end"] == str(a + timedelta(days=6)) and r["a"]["days"] == r["b"]["days"] == 7
    assert r["difference"] == vb - va and r["percent"] == pytest.approx((vb - va) / va)


@pytest.mark.parametrize("length", [1, 14])
def test_only_7_or_30_days(client, length):
    login(client, HOA)
    r = client.get(f"/api/analytics/compare?kpi=Total%20Sales&length={length}&a_start=2026-10-01&b_start=2026-11-01")
    assert r.status_code == 400


def test_overlap_rejected(client):
    login(client, HOA)
    r = client.get("/api/analytics/compare?kpi=Total%20Sales&length=7&a_start=2026-11-01&b_start=2026-11-07")
    assert r.status_code == 400 and "overlap" in r.json()["detail"]
    r = client.get("/api/analytics/compare?kpi=Total%20Sales&length=7&a_start=2026-11-01&b_start=2026-11-01")
    assert r.status_code == 400


def test_one_empty_period_is_na_not_zero(client):
    login(client, HOA)
    r = client.get("/api/analytics/compare?kpi=Total%20Revenue&length=30&a_start=2026-04-01&b_start=2026-10-01").json()
    assert r["status"] == "partial" and r["a"]["value"] is None and r["b"]["value"] > 0
    assert r["difference"] is None and r["percent"] is None and "Period A" in r["message"]


def test_drilldown_matches_point_and_keeps_filter(client):
    login(client, HOA)
    t = client.get("/api/analytics/trend?kpi=Total%20Sales&period=last_7_days&filter=region:South").json()
    p = t["points"][0]
    d = client.get(f"/api/analytics/drilldown?kpi=Total%20Sales&start={p['start']}&end={p['end']}&filter=region:South").json()
    assert d["value"] == p["value"]
    assert {r["region"] for r in d["rows"]} == {"South"}
    assert sum(r["status"] == "completed" for r in d["rows"]) == p["value"]
    assert all(r["source_file"].startswith("orders_") for r in d["rows"])


def test_drilldown_hour_point(client):
    login(client, HOA)
    t = client.get("/api/analytics/trend?kpi=Active%20Users&period=today").json()
    p = next(p for p in t["points"] if p["value"])
    d = client.get(f"/api/analytics/drilldown?kpi=Active%20Users&start={p['start']}&end={p['end']}").json()
    assert len({r["user_id"] for r in d["rows"]}) == p["value"]


def test_drilldown_no_records(client):
    login(client, HOA)
    d = client.get("/api/analytics/drilldown?kpi=Total%20Sales&start=2026-01-01%2000:00:00&end=2026-01-02%2000:00:00").json()
    assert d["status"] == "no_data" and "Filter: None" in d["message"]
