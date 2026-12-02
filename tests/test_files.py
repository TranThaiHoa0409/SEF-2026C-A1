"""Upload, duyệt, lịch sử và gỡ file (UC-017 đến UC-019, NFR-01, NFR-07)."""
from datetime import timedelta

import pytest

from app import config, kpi
from conftest import DM, HOA, UA, answer_key, login, upload

YESTERDAY = config.today() - timedelta(days=1)


def day_totals(client):
    login(client, HOA)
    r = client.get(f"/api/kpis?start={YESTERDAY}&end={YESTERDAY}").json()
    return {k["name"]: k["value"] for k in r["kpis"]}


def test_seed_files_are_approved_in_history(client):
    login(client, DM)
    rows = client.get("/api/files").json()
    assert len(rows) == 22 and {r["status"] for r in rows} == {"Approved"}
    assert rows == sorted(rows, key=lambda r: r["uploaded_at"], reverse=True)        # mới nhất trước
    assert {r["uploaded_by_name"] for r in rows} == {"Minh Pham"}


def test_valid_file_needs_approval_then_changes_dashboard(client):
    before = day_totals(client)
    key = answer_key()[YESTERDAY.isoformat()]
    assert before["Total Sales"] == int(key["total_sales"])
    login(client, DM)
    f = upload(client, "orders_corrections_and_late_orders.csv").json()
    assert f["status"] == "Pending" and f["row_count"] == 15 and f["kind"] == "orders"
    assert f["size_bytes"] > 0 and len(f["rows"]) == 15 and "order_id" in f["header"]      # toàn bộ nội dung
    assert all(r["status"] != "Pending" for r in client.get("/api/files").json())         # chưa vào history
    assert day_totals(client) == before                                                    # chưa duyệt: không đổi

    login(client, DM)
    r = client.post(f"/api/files/{f['id']}/approve").json()
    assert r["status"] == "Approved" and r["refreshed_at"]
    after = day_totals(client)
    assert after["Total Sales"] == before["Total Sales"] + 12 - 3     # 12 đơn mới, 3 đơn sang refunded
    assert after["Total Revenue"] != before["Total Revenue"]


def test_remove_file_reverts_data_and_announces(client):
    before = day_totals(client)
    login(client, DM)
    f = upload(client, "orders_corrections_and_late_orders.csv").json()
    client.post(f"/api/files/{f['id']}/approve")
    login(client, HOA)        # báo cáo tạo khi file còn được tính
    rep = client.post("/api/reports", json={"kpis": ["Total Sales"], "period_key": "custom",
                                            "start": str(YESTERDAY), "end": str(YESTERDAY)}).json()
    snap = client.post("/api/snapshots").json()
    login(client, DM)
    r = client.post(f"/api/files/{f['id']}/remove").json()
    assert r["status"] == "Removed" and r["removed_by"] == DM
    assert day_totals(client) == before                       # dữ liệu file không còn được tính
    # Báo cáo và snapshot đã tạo không đổi
    login(client, HOA)
    assert client.get(f"/api/reports/{rep['id']}").json()["kpis"][0]["value"] == before["Total Sales"] + 9
    assert client.get(f"/api/snapshots/{snap['id']}").json()["data"] is not None
    # Mọi người dùng đang hoạt động đều nhận thông báo nêu tên file
    for u in (HOA, UA, DM):
        login(client, u)
        n = client.get("/api/notifications").json()["items"]
        assert any(x["kind"] == "announcement" and "orders_corrections_and_late_orders.csv" in x["title"] for x in n)
    login(client, DM)
    hist = client.get("/api/files?q=corrections").json()
    assert [h["status"] for h in hist] == ["Removed"]


def test_removing_a_seed_file_removes_its_month(client):
    login(client, DM)
    f = client.get("/api/files?q=orders_2026_12").json()[0]
    client.post(f"/api/files/{f['id']}/remove")
    login(client, HOA)
    r = client.get("/api/kpis?period=today").json()
    assert next(k for k in r["kpis"] if k["name"] == "Total Sales")["status"] == "no_data"


@pytest.mark.parametrize("name,fragment", [
    ("orders_missing_column.csv", "missing column(s) order_value"),
    ("orders_header_only.csv", "no data rows"),
    ("orders_bad_values.csv", "5 row(s) have invalid values"),
    ("orders_future_dates.csv", "row(s) have invalid values"),
    ("orders_duplicate_ids.csv", "1 row(s) have invalid values"),
    ("orders_november.xlsx", "not supported"),
])
def test_bad_files_are_rejected_whole(client, name, fragment):
    before = day_totals(client)
    login(client, DM)
    r = upload(client, name).json()
    assert r["status"] == "Rejected" and fragment in r["error"]
    assert day_totals(client) == before
    login(client, DM)
    assert client.get(f"/api/files?q={name}").json()[0]["status"] == "Rejected"


def test_bad_rows_are_listed(client):
    login(client, DM)
    r = upload(client, "orders_bad_values.csv").json()
    reasons = " ".join(" ".join(e["reasons"]) for e in r["row_errors"])
    for text in ("not in YYYY-MM-DD HH:MM:SS", "quantity -2", "'twelve' is not a number", "customer_id is blank", "'shipped'"):
        assert text in reasons


def test_unreadable_file(client):
    login(client, DM)
    r = upload(client, "broken.csv", b"\xff\xfe\x00 not utf8 \xff").json()
    assert r["status"] == "Rejected" and "cannot be read" in r["error"]


def test_close_without_approving_records_nothing(client):
    login(client, DM)
    n = len(client.get("/api/files").json())
    f = upload(client, "customers_late_signups.csv").json()
    assert client.delete(f"/api/files/{f['id']}/pending").status_code == 200
    assert len(client.get("/api/files").json()) == n


def test_data_manager_can_reject_after_review(client):
    login(client, DM)
    f = upload(client, "customers_late_signups.csv").json()
    r = client.post(f"/api/files/{f['id']}/reject").json()
    assert r["status"] == "Rejected"
    assert client.post(f"/api/files/{f['id']}/approve").status_code == 409


def test_failed_approval_adds_nothing(client, monkeypatch):
    from app import importer
    before = day_totals(client)
    login(client, DM)
    f = upload(client, "orders_corrections_and_late_orders.csv").json()
    monkeypatch.setitem(importer.failure, "approve", True)
    assert client.post(f"/api/files/{f['id']}/approve").status_code == 500
    monkeypatch.setitem(importer.failure, "approve", False)
    assert day_totals(client) == before
    login(client, DM)
    assert client.post(f"/api/files/{f['id']}/approve").status_code == 200      # thử lại được


def test_failed_removal_keeps_status_and_sends_nothing(client, monkeypatch):
    from app import importer
    login(client, DM)
    f = client.get("/api/files?q=orders_2026_11").json()[0]
    monkeypatch.setitem(importer.failure, "remove", True)
    assert client.post(f"/api/files/{f['id']}/remove").status_code == 500
    assert client.get("/api/files?q=orders_2026_11").json()[0]["status"] == "Approved"
    assert not [n for n in client.get("/api/notifications").json()["items"] if n["kind"] == "announcement"]


def test_history_search_and_empty_message_data(client):
    login(client, DM)
    assert client.get("/api/files?q=no-such-file").json() == []
    assert len(client.get("/api/files?q=APP_SESSIONS").json()) == 7


def test_new_customers_file_counts(client):
    login(client, HOA)
    before = client.get(f"/api/kpis?start={YESTERDAY}&end={YESTERDAY}").json()
    login(client, DM)
    f = upload(client, "customers_late_signups.csv").json()
    client.post(f"/api/files/{f['id']}/approve")
    login(client, HOA)
    after = client.get(f"/api/kpis?start={YESTERDAY}&end={YESTERDAY}").json()
    get = lambda r: next(k["value"] for k in r["kpis"] if k["name"] == "New Customers")  # noqa: E731
    assert get(after) == get(before) + 8


def test_filter_values_come_from_approved_data(client, conn):
    login(client, HOA)
    cats = {c["column"]: c["values"] for c in client.get("/api/analytics/filters").json()["categories"]}
    assert "Cold Brew Kit" in cats["product_name"]
    live = {r[0] for r in conn.execute("SELECT DISTINCT region FROM orders")}
    assert set(cats["region"]) >= live
    assert kpi.FILTER_COLUMNS
