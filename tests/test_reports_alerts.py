"""Báo cáo PDF, lịch, chia sẻ báo cáo, action log, cảnh báo và email (UC-011 đến UC-013, UC-020)."""
from datetime import datetime, timedelta
from pathlib import Path

from app import alerts, config, db, notify, reports, scheduler
from conftest import BAO, DM, HOA, LEN, MAI, PHU, YUKI, login

TODAY = config.today()


def make_report(client, **kw):
    body = {"kpis": ["Total Sales", "Total Revenue"], "period_key": "last_7_days"} | kw
    return client.post("/api/reports", json=body)


def test_generate_report(client):
    login(client, HOA)
    r = make_report(client).json()
    assert r["name"].startswith("Last 7 days report, ")
    assert [k["name"] for k in r["kpis"]] == ["Total Sales", "Total Revenue"]
    assert client.get(f"/api/reports/{r['id']}/pdf").content[:4] == b"%PDF"
    assert client.get("/api/reports").json()["mine"][0]["id"] == r["id"]
    login(client, DM)
    e = client.get("/api/action-log").json()[0]
    assert (e["action"], e["item_type"], e["scheduled"]) == ("pdf_export", "report", False)


def test_report_input_errors(client):
    login(client, HOA)
    assert make_report(client, kpis=[]).status_code == 400
    r = make_report(client, period_key="custom", start=str(TODAY), end=str(TODAY - timedelta(days=2)))
    assert r.status_code == 400 and "Fix the custom range" in r.json()["detail"]


def test_report_with_custom_range(client):
    login(client, HOA)
    r = make_report(client, period_key="custom", start="2026-11-01", end="2026-11-07").json()
    assert r["period"]["label"] == "Custom range" and r["period"]["dates_text"] == "1 to 7 Nov"


def test_no_data_creates_no_report(client):
    login(client, HOA)
    r = make_report(client, period_key="custom", start="2026-03-01", end="2026-03-07")
    assert r.status_code == 422 and "No report was created" in r.json()["detail"]
    assert client.get("/api/reports").json()["mine"] == []


def test_partial_data_needs_confirmation(client):
    login(client, HOA)
    # 1 Jun: chưa có ngày trước để tính Revenue Growth
    body = {"kpis": ["Total Sales", "Revenue Growth"], "period_key": "custom", "start": "2026-06-01", "end": "2026-06-01"}
    r = client.post("/api/reports", json=body)
    assert r.status_code == 409 and r.json()["missing"] == ["Revenue Growth"]
    assert client.get("/api/reports").json()["mine"] == []
    r = client.post("/api/reports", json=body | {"confirm_partial": True}).json()
    assert [k["name"] for k in r["kpis"]] == ["Total Sales"]


def test_pdf_failure_creates_nothing(client, monkeypatch):
    from app import pdf
    login(client, HOA)
    monkeypatch.setitem(pdf.pdf_engine, "failing", True)
    assert make_report(client).status_code == 500
    assert client.get("/api/reports").json()["mine"] == []


def test_schedule_runs_and_notifies(client):
    login(client, HOA)
    s = client.post("/api/schedules", json={"kpis": ["Total Sales"], "period_key": "last_7_days", "frequency": "daily"}).json()
    assert s["next_run"].startswith(str(TODAY + timedelta(days=1)))
    later = datetime.strptime(s["next_run"], "%Y-%m-%d %H:%M:%S") + timedelta(minutes=1)
    done = reports.run_due_schedules(at=later)
    assert done and "report_id" in done[0]
    mine = client.get("/api/reports").json()["mine"]
    assert mine[0]["schedule_id"] == s["id"]
    n = client.get("/api/notifications").json()["items"][0]
    assert n["kind"] == "report" and n["email_status"] == "pending"
    login(client, DM)
    assert client.get("/api/action-log").json()[0]["scheduled"] is True


def test_scheduled_run_without_data_still_notifies(client, monkeypatch):
    login(client, HOA)
    s = client.post("/api/schedules", json={"kpis": ["Total Sales"], "period_key": "today", "frequency": "weekly"}).json()
    with db.get_conn() as conn:     # gỡ dữ liệu tháng 12 để kỳ không có dữ liệu
        conn.execute("UPDATE data_files SET status = 'Removed' WHERE filename LIKE 'orders_2026_12%'")
        from app import importer
        importer.rebuild_live(conn)
    reports.run_due_schedules(force_ids=[s["id"]])
    n = client.get("/api/notifications").json()["items"][0]
    assert "not created" in n["title"] and n["email_status"] == "pending"
    assert client.get("/api/reports").json()["mine"] == []


def test_cancel_schedule_keeps_reports(client):
    login(client, HOA)
    s = client.post("/api/schedules", json={"kpis": ["Total Sales"], "period_key": "last_7_days", "frequency": "weekly"}).json()
    reports.run_due_schedules(force_ids=[s["id"]])
    assert client.delete(f"/api/schedules/{s['id']}").status_code == 200
    assert client.get("/api/schedules").json() == []
    assert len(client.get("/api/reports").json()["mine"]) == 1


def test_scheduled_report_needs_predefined_period(client):
    login(client, HOA)
    r = client.post("/api/schedules", json={"kpis": ["Total Sales"], "period_key": "custom", "frequency": "daily"})
    assert r.status_code == 400


# ------------------------------------------------------------------ chia sẻ báo cáo

def test_share_report_with_group(client):
    login(client, HOA)
    r = make_report(client).json()
    client.post(f"/api/reports/{r['id']}/shares", json={"group_ids": ["G02"]})        # Marketing: Yuki, Mai
    login(client, YUKI)
    assert [x["id"] for x in client.get("/api/reports").json()["shared_with_me"]] == [r["id"]]
    n = client.get("/api/notifications").json()["items"][0]
    assert n["kind"] == "share" and n["email_status"] == "pending"
    assert client.delete(f"/api/reports/{r['id']}").status_code == 403
    assert client.post(f"/api/reports/{r['id']}/shares", json={"group_ids": ["G02"]}).status_code == 403
    login(client, LEN)        # không thuộc Marketing
    assert client.get(f"/api/reports/{r['id']}").status_code == 403


def test_email_failure_keeps_access_and_in_app(client, monkeypatch):
    login(client, HOA)
    r = make_report(client).json()
    client.post(f"/api/reports/{r['id']}/shares", json={"group_ids": ["G02"]})
    monkeypatch.setitem(notify.mail_server, "failing", True)
    t = config.now()
    with db.get_conn() as conn:
        for i in range(4):          # lần đầu + 3 lần thử lại, cách 1 phút
            notify.process_mailbox(conn, at=t + timedelta(minutes=i, seconds=1))
        rows = conn.execute("SELECT status, attempt FROM mailbox").fetchall()
    assert {(r["status"], r["attempt"]) for r in rows} == {("failed", 4)}
    login(client, MAI)
    assert client.get(f"/api/reports/{r['id']}").status_code == 200
    assert client.get("/api/notifications").json()["items"][0]["email_status"] == notify.NOT_DELIVERED


def test_membership_changes_access(client):
    login(client, HOA)
    r = make_report(client).json()
    client.post(f"/api/reports/{r['id']}/shares", json={"group_ids": ["G01"]})    # Sales Team: Len, Phu
    login(client, "U01")
    client.delete("/api/groups/G01/members/U05")              # Phu bị xóa khỏi nhóm
    client.post("/api/groups/G01/members", json={"user_id": BAO})   # Bao vào nhóm sau
    login(client, PHU)
    assert client.get(f"/api/reports/{r['id']}").status_code == 403
    login(client, BAO)
    assert client.get(f"/api/reports/{r['id']}").status_code == 200
    login(client, HOA)
    client.delete(f"/api/reports/{r['id']}/shares/G01")       # dừng chia sẻ
    login(client, BAO)
    assert client.get(f"/api/reports/{r['id']}").status_code == 403


def test_pdf_does_not_change_after_refresh(client):
    login(client, HOA)
    r = make_report(client).json()
    path = Path(config.reports_dir()) / f"report_{r['id']}.pdf"
    before = path.read_bytes()
    scheduler.refresh("test")
    assert path.read_bytes() == before


# ------------------------------------------------------------------ action log, bản sao 30 ngày

def test_deleted_item_copy_for_30_days(client, monkeypatch):
    login(client, HOA)
    r = make_report(client).json()
    client.delete(f"/api/reports/{r['id']}")
    assert client.get(f"/api/reports/{r['id']}").status_code == 403
    login(client, DM)
    e = client.get("/api/action-log").json()[0]
    assert e["item_status"] == "deleted_copy"
    assert client.get(f"/api/action-log/{e['id']}/item").status_code == 200
    assert client.get(f"/api/action-log/{e['id']}/pdf").content[:4] == b"%PDF"
    later = (config.now() + timedelta(days=31)).strftime("%Y-%m-%d %H:%M")
    monkeypatch.setenv("BIZBOARD_NOW", later)
    scheduler.refresh("test")
    login(client, DM)                   # phiên cũ đã hết hạn sau 31 ngày
    r2 = client.get(f"/api/action-log/{e['id']}/item")
    assert r2.status_code == 410 and "no longer available" in r2.json()["detail"]
    assert client.get("/api/action-log").json()[0]["id"] == e["id"]          # log vẫn còn


def test_action_log_is_read_only_and_filterable(client, conn):
    login(client, HOA)
    make_report(client)
    login(client, LEN)
    client.post("/api/snapshots")
    login(client, DM)
    assert [e["member_name"] for e in client.get("/api/action-log?member=len").json()] == ["Len Vo"]
    assert client.get("/api/action-log?member=zzz").json() == []
    import sqlite3
    import pytest
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM action_log")


# ------------------------------------------------------------------ cảnh báo

def test_rule_validation(client):
    login(client, HOA)
    for t in ("", "abc", None):
        r = client.post("/api/alert-rules", json={"kpi": "Total Sales", "condition": "above", "threshold": t})
        assert r.status_code == 400
    r = client.post("/api/alert-rules", json={"kpi": "Total Sales", "condition": "below", "threshold": 50}).json()
    assert r["text"] == "Total Sales goes below 50"


def test_seeded_rules_trigger_once(conn):
    created = alerts.check_rules(conn)
    titles = {conn.execute("SELECT rule_id FROM notifications WHERE id = ?", (n,)).fetchone()[0] for n in created}
    assert "R01" in titles and "R02" not in titles      # R01 vượt ngưỡng, R02 thì không
    assert alerts.check_rules(conn) == []                # vẫn vượt: không tạo lại


def test_alert_resumes_after_back_within(conn):
    alerts.check_rules(conn)
    conn.execute("UPDATE alert_rules SET threshold = 1e9 WHERE id = 'R01'")
    alerts.check_rules(conn)                             # quay về trong ngưỡng
    conn.execute("UPDATE alert_rules SET threshold = 1 WHERE id = 'R01'")
    assert alerts.check_rules(conn)                      # cắt lại: có cảnh báo mới


def test_email_toggle_off_keeps_in_app(client):
    login(client, HOA)
    client.put("/api/notification-settings", json={"email_alerts": False})
    scheduler.refresh("test")
    items = [n for n in client.get("/api/notifications").json()["items"] if n["kind"] == "alert"]
    assert items and items[0]["email_status"].startswith("in-app only")
    with db.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM mailbox WHERE to_user_id = ?", (HOA,)).fetchone()[0] == 0


def test_alert_email_sent_within_a_minute(client):
    scheduler.refresh("test")
    with db.get_conn() as conn:
        notify.process_mailbox(conn, at=config.now() + timedelta(seconds=10))
        row = conn.execute("SELECT status FROM mailbox WHERE to_user_id = ?", (HOA,)).fetchone()
    assert row["status"] == "sent"


def test_deleted_rule_stops_checking(client):
    login(client, HOA)
    scheduler.refresh("test")
    n = len(client.get("/api/notifications").json()["items"])
    client.delete("/api/alert-rules/R01")
    with db.get_conn() as conn:
        conn.execute("UPDATE alert_rules SET is_triggered = 0")
    scheduler.refresh("test")
    items = client.get("/api/notifications").json()["items"]
    assert len(items) == n and all(i["rule_id"] != "R01" or i["id"] for i in items)
    assert [r["id"] for r in client.get("/api/alert-rules").json()] == ["R02"]


def test_cannot_delete_other_users_rule(client):
    login(client, PHU)
    assert client.delete("/api/alert-rules/R01").status_code == 403
