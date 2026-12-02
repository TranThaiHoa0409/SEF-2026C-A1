"""Dashboard, kỳ, snapshot và chia sẻ snapshot (UC-001 đến UC-006)."""
from datetime import timedelta

from app import config, dashboard
from conftest import BAO, DM, HOA, LEN, MAI, PHU, YUKI, login

TODAY = config.today()


def test_new_user_gets_defaults_on_last_7_days(client):
    login(client, HOA)
    d = client.get("/api/dashboard").json()
    assert d["period"]["key"] == "last_7_days"
    assert [w["id"] for w in d["widgets"]] == dashboard.DEFAULT_WIDGETS
    assert d["period"]["start"] == str(TODAY - timedelta(days=7))


def test_catalogue_groups_and_ticks(client):
    login(client, HOA)
    c = client.get("/api/widgets").json()
    assert c["groups"] == ["Sales", "Revenue", "Customers", "App usage"]
    assert len(c["widgets"]) == 16
    assert {w["id"] for w in c["widgets"] if w["added"]} == set(dashboard.DEFAULT_WIDGETS)


def test_save_selection_keeps_positions_and_needs_one_widget(client):
    login(client, HOA)
    ids = ["total_sales.summary", "conversion_rate.chart", "total_revenue.summary"]
    r = client.put("/api/dashboard/selection", json={"widget_ids": ids})
    assert r.json()["widget_ids"] == ["total_revenue.summary", "total_sales.summary", "conversion_rate.chart"]
    assert client.put("/api/dashboard/selection", json={"widget_ids": []}).status_code == 400


def test_reset_to_default_is_saved_only_with_save(client):
    login(client, HOA)
    client.put("/api/dashboard/selection", json={"widget_ids": ["active_users.chart"]})
    r = client.put("/api/dashboard/selection", json={"widget_ids": list(reversed(dashboard.DEFAULT_WIDGETS)), "reset": True})
    assert r.json()["widget_ids"] == dashboard.DEFAULT_WIDGETS          # thứ tự mặc định


def test_layout_autosave(client):
    login(client, HOA)
    new = list(reversed(dashboard.DEFAULT_WIDGETS))
    assert client.put("/api/dashboard/layout", json={"widget_ids": new}).status_code == 200
    assert [w["id"] for w in client.get("/api/dashboard").json()["widgets"]] == new
    assert client.put("/api/dashboard/layout", json={"widget_ids": new[:2]}).status_code == 400


def test_failed_save_keeps_previous(client, monkeypatch):
    login(client, HOA)
    monkeypatch.setitem(dashboard.failure, "save", True)
    r = client.put("/api/dashboard/selection", json={"widget_ids": ["active_users.chart"]})
    assert r.status_code == 500 and "previous" in r.json()["detail"]
    monkeypatch.setitem(dashboard.failure, "save", False)
    assert [w["id"] for w in client.get("/api/dashboard").json()["widgets"]] == dashboard.DEFAULT_WIDGETS


def test_period_and_custom_range_are_saved(client):
    login(client, HOA)
    client.put("/api/dashboard/period", json={"period_key": "this_month"})
    assert client.get("/api/dashboard").json()["period"]["key"] == "this_month"
    start, end = TODAY - timedelta(days=20), TODAY - timedelta(days=10)
    r = client.put("/api/dashboard/period", json={"period_key": "custom", "start": str(start), "end": str(end)})
    assert r.status_code == 200
    p = client.get("/api/dashboard").json()["period"]
    assert (p["key"], p["start"], p["end"], p["days"]) == ("custom", str(start), str(end), 11)


def test_invalid_custom_range_keeps_period(client):
    login(client, HOA)
    bad = [(TODAY - timedelta(days=3), TODAY - timedelta(days=5)), (TODAY, TODAY + timedelta(days=1))]
    for s, e in bad:
        r = client.put("/api/dashboard/period", json={"period_key": "custom", "start": str(s), "end": str(e)})
        assert r.status_code == 400 and "Fix the dates" in r.json()["detail"]
    assert client.get("/api/dashboard").json()["period"]["key"] == "last_7_days"


def test_failed_period_load_keeps_previous(client, monkeypatch):
    login(client, HOA)
    monkeypatch.setitem(dashboard.failure, "load", True)
    assert client.put("/api/dashboard/period", json={"period_key": "today"}).status_code == 500
    monkeypatch.setitem(dashboard.failure, "load", False)
    assert client.get("/api/dashboard").json()["period"]["key"] == "last_7_days"


def test_widget_without_data_shows_message(client):
    login(client, HOA)
    s, e = "2026-01-01", "2026-01-31"
    client.put("/api/dashboard/period", json={"period_key": "custom", "start": s, "end": e})
    w = next(w for w in client.get("/api/dashboard").json()["widgets"] if w["kpi"] == "Total Revenue")
    assert w["status"] == "no_data" and "1 to 31 Jan" in w["message"]


# ------------------------------------------------------------------ snapshot

def test_capture_snapshot(client):
    login(client, HOA)
    s = client.post("/api/snapshots").json()
    assert s["name"].startswith("Snapshot ") and s["captured_at"]
    v = client.get(f"/api/snapshots/{s['id']}").json()
    assert [w["id"] for w in v["data"]["widgets"]] == dashboard.DEFAULT_WIDGETS
    assert v["data"]["period"]["dates_text"]
    assert client.get("/api/snapshots").json()["mine"][0]["id"] == s["id"]
    login(client, DM)
    log = client.get("/api/action-log").json()[0]
    assert log["action"] == "dashboard_capture" and log["member_name"] == "Hoa Nguyen"


def test_failed_capture_saves_nothing(client, monkeypatch):
    login(client, HOA)
    monkeypatch.setitem(dashboard.failure, "capture", True)
    assert client.post("/api/snapshots").status_code == 500
    assert client.get("/api/snapshots").json()["mine"] == []


def test_share_snapshot_with_own_groups_only(client):
    login(client, HOA)        # Hoa: Sales Team (G01) và Marketing (G02)
    s = client.post("/api/snapshots").json()
    assert client.post(f"/api/snapshots/{s['id']}/shares", json={"group_ids": ["G03"]}).status_code == 403
    r = client.post(f"/api/snapshots/{s['id']}/shares", json={"group_ids": ["G01"]})
    assert [x["group_name"] for x in r.json()] == ["Sales Team"]
    login(client, PHU)        # thành viên Sales Team
    shared = client.get("/api/snapshots").json()["shared_with_me"]
    assert [x["id"] for x in shared] == [s["id"]]
    v = client.get(f"/api/snapshots/{s['id']}").json()
    assert v["is_owner"] is False and "shares" not in v
    assert client.delete(f"/api/snapshots/{s['id']}").status_code == 403           # không xóa
    assert client.post(f"/api/snapshots/{s['id']}/shares", json={"group_ids": ["G01"]}).status_code == 403   # không chia sẻ lại
    login(client, YUKI)       # Marketing: không thấy
    assert client.get(f"/api/snapshots/{s['id']}").status_code == 403


def test_no_group_means_sharing_unavailable(client):
    login(client, BAO)
    s = client.post("/api/snapshots").json()
    v = client.get(f"/api/snapshots/{s['id']}").json()
    assert v["my_groups"] == []
    r = client.post(f"/api/snapshots/{s['id']}/shares", json={"group_ids": ["G01"]})
    assert r.status_code == 400 and "unavailable" in r.json()["detail"]


def test_stop_sharing_and_delete_remove_access(client):
    login(client, HOA)
    s = client.post("/api/snapshots").json()
    client.post(f"/api/snapshots/{s['id']}/shares", json={"group_ids": ["G01", "G02"]})
    client.delete(f"/api/snapshots/{s['id']}/shares/G02")
    login(client, MAI)
    assert client.get(f"/api/snapshots/{s['id']}").status_code == 403
    login(client, LEN)
    assert client.get(f"/api/snapshots/{s['id']}").status_code == 200
    login(client, HOA)
    client.delete(f"/api/snapshots/{s['id']}")
    login(client, LEN)
    assert client.get(f"/api/snapshots/{s['id']}").status_code == 403
    assert client.get("/api/snapshots").json()["shared_with_me"] == []
