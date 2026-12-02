"""Module KPI đối chiếu với đáp án tính độc lập (kpi_daily_answer_key.csv)."""
from datetime import date, timedelta

import pytest

from app import config, kpi
from conftest import answer_key

KEY = answer_key()
TODAY = config.today()


def test_today_comes_from_the_clock():
    assert TODAY.isoformat() == max(KEY)          # dữ liệu mẫu dừng ở "hôm nay"


@pytest.mark.parametrize("day", sorted(KEY))
def test_every_day_matches_answer_key(conn, day):
    row = KEY[day]
    p = kpi.Period(date.fromisoformat(day), date.fromisoformat(day))
    sales = kpi.compute(conn, "Total Sales", p)
    if int(row["total_sales"]):
        assert sales.value == int(row["total_sales"])
        assert kpi.compute(conn, "Total Revenue", p).value == pytest.approx(float(row["total_revenue"]), abs=0.005)
        assert kpi.compute(conn, "Average Order Value", p).value == pytest.approx(float(row["average_order_value"]), abs=0.006)
    if row["revenue_growth"]:
        assert kpi.compute(conn, "Revenue Growth", p).value == pytest.approx(float(row["revenue_growth"]), abs=1e-6)
    if row["customer_retention_rate"]:
        assert kpi.compute(conn, "Customer Retention Rate", p).value == pytest.approx(float(row["customer_retention_rate"]), abs=1e-6)
    nc = kpi.compute(conn, "New Customers", p)
    assert (nc.value or 0) == int(row["new_customers"])
    assert kpi.compute(conn, "Active Users", p).value == int(row["active_users"])
    assert kpi.compute(conn, "Conversion Rate", p).value == pytest.approx(float(row["conversion_rate"]), abs=1e-6)


def test_last_7_days_is_the_7_full_days_before_today(conn):
    p = kpi.resolve_period("last_7_days")
    assert (p.start, p.end) == (TODAY - timedelta(days=7), TODAY - timedelta(days=1))
    days = [(p.start + timedelta(days=i)).isoformat() for i in range(7)]
    assert kpi.compute(conn, "Total Sales", p).value == sum(int(KEY[d]["total_sales"]) for d in days)
    assert kpi.compute(conn, "Total Revenue", p).value == pytest.approx(sum(float(KEY[d]["total_revenue"]) for d in days), abs=0.01)
    assert kpi.compute(conn, "New Customers", p).value == sum(int(KEY[d]["new_customers"]) for d in days)


def test_total_sales_counts_completed_orders_not_items(conn):
    p = kpi.resolve_period("last_30_days")
    span = (p.start.isoformat(), (p.end + timedelta(days=1)).isoformat())
    completed, items, all_orders = conn.execute(
        "SELECT SUM(status = 'completed'), SUM(CASE WHEN status = 'completed' THEN quantity END), COUNT(*)"
        " FROM orders WHERE order_datetime >= ? AND order_datetime < ?", span).fetchone()
    assert kpi.compute(conn, "Total Sales", p).value == completed
    assert completed < all_orders and completed < items


def test_periods():
    assert kpi.resolve_period("today").days == 1
    assert kpi.resolve_period("last_30_days").days == 30
    assert kpi.resolve_period("this_month").start == TODAY.replace(day=1)
    p = kpi.resolve_period("last_3_months")
    assert p.days == 91 and p.end == TODAY - timedelta(days=1)
    with pytest.raises(ValueError):
        kpi.custom_period(TODAY, TODAY - timedelta(days=1))
    with pytest.raises(ValueError):
        kpi.custom_period(TODAY, TODAY + timedelta(days=1))


def test_no_data_names_kpi_period_and_filter(conn):
    p = kpi.Period(date(2026, 1, 1), date(2026, 1, 7))
    r = kpi.compute(conn, "Total Revenue", p)
    assert r.value is None and r.status == "no_data"
    assert "Total Revenue" in r.message and "1 to 7 Jan" in r.message and "Filter: None" in r.message
    flt = kpi.Filter("product_name", "Cold Brew Kit")      # chỉ bán từ 15 Nov
    r = kpi.compute(conn, "Total Sales", kpi.Period(date(2026, 10, 1), date(2026, 10, 7)), flt)
    assert r.status == "no_data" and "Product name: Cold Brew Kit" in r.message


def test_filter_that_does_not_apply_is_reported_not_guessed(conn):
    r = kpi.compute(conn, "Active Users", kpi.resolve_period("last_7_days"), kpi.Filter("payment_method", "Card"))
    assert r.status == "not_applicable" and r.value is None


def test_filter_changes_values_consistently(conn):
    p = kpi.resolve_period("last_30_days")
    total = kpi.compute(conn, "Total Sales", p).value
    by_region = sum(kpi.compute(conn, "Total Sales", p, kpi.Filter("region", r)).value
                    for r in ("North", "Central", "South"))
    assert by_region == total


@pytest.mark.parametrize("key,gran,points", [("today", "hour", 24), ("last_7_days", "day", 7),
                                             ("last_30_days", "day", 30), ("last_3_months", "week", 13)])
def test_trend_granularity(conn, key, gran, points):
    s = kpi.series(conn, "Total Revenue", kpi.resolve_period(key))
    assert s["granularity"] == gran and len(s["points"]) == points


def test_every_kpi_has_a_trend(conn):
    for name in kpi.KPI_NAMES:
        s = kpi.series(conn, name, kpi.resolve_period("last_7_days"))
        assert s["status"] == "ok", name


def test_trend_point_equals_daily_value(conn):
    s = kpi.series(conn, "Total Sales", kpi.resolve_period("last_7_days"))
    for p in s["points"]:
        assert p["value"] == int(KEY[p["start"][:10]]["total_sales"])
