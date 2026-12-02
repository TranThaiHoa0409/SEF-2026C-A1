"""Nhóm, tài khoản, Membership Activity Log (UC-014, UC-015) và ghi chú (UC-016)."""
from app import config
from conftest import BAO, DM, HOA, LEN, MAI, NAM, PHU, UA, YUKI, login


def test_create_and_rename_unique_names(client):
    login(client, UA)
    g = client.post("/api/groups", json={"name": "Finance"}).json()
    assert client.post("/api/groups", json={"name": "finance"}).status_code == 400        # trùng, không phân biệt hoa thường
    assert client.post("/api/groups", json={"name": "  "}).status_code == 400
    assert client.post("/api/groups", json={"name": "x" * 51}).status_code == 400
    assert client.post("/api/groups", json={"name": "x" * 50}).status_code == 200
    assert client.put(f"/api/groups/{g['group_id']}", json={"name": "SALES TEAM"}).status_code == 400
    assert client.put(f"/api/groups/{g['group_id']}", json={"name": "Finance Team"}).json()["name"] == "Finance Team"


def test_add_only_active_business_users(client):
    login(client, UA)
    found = client.get("/api/groups/G01/candidates?q=a").json()
    assert NAM not in [u["id"] for u in found] and UA not in [u["id"] for u in found]
    assert next(u for u in found if u["id"] == LEN)["in_group"] is True
    assert client.post("/api/groups/G01/members", json={"user_id": NAM}).status_code == 400
    assert client.post("/api/groups/G01/members", json={"user_id": DM}).status_code == 400
    assert client.post("/api/groups/G01/members", json={"user_id": LEN}).status_code == 400
    assert client.post("/api/groups/G01/members", json={"user_id": BAO}).status_code == 200


def test_business_user_sees_only_own_groups(client):
    login(client, BAO)
    assert client.get("/api/my-groups").json() == []
    assert client.get("/api/groups/G01").status_code == 403
    login(client, PHU)
    assert [g["name"] for g in client.get("/api/my-groups").json()] == ["Sales Team"]
    assert client.get("/api/groups/G01").status_code == 200
    assert client.post("/api/groups", json={"name": "Mine"}).status_code == 403
    assert client.post("/api/groups/G01/members", json={"user_id": BAO}).status_code == 403


def test_user_admin_cannot_touch_files_or_data_manager(client):
    login(client, HOA)
    r = client.post("/api/reports", json={"kpis": ["Total Sales"], "period_key": "last_7_days"}).json()
    login(client, UA)
    assert client.get(f"/api/reports/{r['id']}").status_code == 403
    assert client.delete(f"/api/reports/{r['id']}").status_code == 403
    assert client.get("/api/files").status_code == 403


def test_delete_group_keeps_reports(client):
    login(client, HOA)
    r = client.post("/api/reports", json={"kpis": ["Total Sales"], "period_key": "last_7_days"}).json()
    client.post(f"/api/reports/{r['id']}/shares", json={"group_ids": ["G01"]})
    login(client, UA)
    client.delete("/api/groups/G01")
    login(client, LEN)
    assert client.get(f"/api/reports/{r['id']}").status_code == 403
    login(client, HOA)
    assert client.get(f"/api/reports/{r['id']}").json()["shares"] == []


def test_deactivate_ends_session_unshares_and_logs(client):
    from fastapi.testclient import TestClient
    from app.main import app
    login(client, HOA)
    r = client.post("/api/reports", json={"kpis": ["Total Sales"], "period_key": "last_7_days"}).json()
    client.post(f"/api/reports/{r['id']}/shares", json={"group_ids": ["G01"]})
    with TestClient(app) as admin:
        login(admin, UA)
        assert admin.post(f"/api/accounts/{UA}/deactivate").status_code == 400          # không tự vô hiệu hóa
        assert admin.post(f"/api/accounts/{HOA}/deactivate").json()["status"] == "Deactivated"
        assert admin.post(f"/api/accounts/{HOA}/deactivate").status_code == 400         # đã vô hiệu hóa
        log = admin.get(f"/api/membership-log?user_id={HOA}").json()
        assert log[-1]["action"] == "account_deactivated" and log[-1]["admin_name"] == "Linh Tran"
    assert client.get("/api/dashboard").status_code == 401                                 # phiên kết thúc ngay
    login(client, LEN)
    assert client.get(f"/api/reports/{r['id']}").status_code == 403                        # đã bỏ chia sẻ


def test_membership_log_filters(client):
    login(client, UA)
    client.post("/api/groups/G02/members", json={"user_id": BAO})
    client.delete("/api/groups/G01/members/U05")
    all_ = client.get("/api/membership-log").json()
    assert [e["action"] for e in all_] == ["member_added", "member_removed"]       # theo thứ tự thời gian
    assert len(client.get("/api/membership-log?group_id=G01").json()) == 1
    assert len(client.get(f"/api/membership-log?user_id={BAO}").json()) == 1
    today = config.today().isoformat()
    assert len(client.get(f"/api/membership-log?start={today}&end={today}").json()) == 2
    assert client.get("/api/membership-log?start=2026-01-01&end=2026-01-31").json() == []


# ------------------------------------------------------------------ ghi chú

def shared_report(client):
    login(client, HOA)
    r = client.post("/api/reports", json={"kpis": ["Total Sales"], "period_key": "last_7_days"}).json()
    client.post(f"/api/reports/{r['id']}/shares", json={"group_ids": ["G02"]})     # Yuki, Mai
    return r["id"]


def test_notes_rules(client):
    rid = shared_report(client)
    login(client, YUKI)
    n = client.post(f"/api/reports/{rid}/notes", json={"body": "Revenue looks strong."}).json()
    assert n["author_name"] == "Yuki Sato" and n["created_at"]
    assert client.post(f"/api/reports/{rid}/notes", json={"body": ""}).status_code == 400
    assert client.post(f"/api/reports/{rid}/notes", json={"body": "x" * 1001}).status_code == 400
    assert client.post(f"/api/reports/{rid}/notes", json={"body": "x" * 1000}).status_code == 200
    e = client.put(f"/api/reports/{rid}/notes/{n['id']}", json={"body": "Edited"}).json()
    assert e["updated_at"]
    login(client, MAI)
    assert client.put(f"/api/reports/{rid}/notes/{n['id']}", json={"body": "hack"}).status_code == 403
    assert client.delete(f"/api/reports/{rid}/notes/{n['id']}").status_code == 403
    login(client, HOA)                   # chủ báo cáo xóa được mọi ghi chú
    assert client.delete(f"/api/reports/{rid}/notes/{n['id']}").status_code == 200


def test_admins_cannot_read_or_change_notes(client):
    rid = shared_report(client)
    login(client, YUKI)
    n = client.post(f"/api/reports/{rid}/notes", json={"body": "Hi"}).json()
    for u in (UA, DM):
        login(client, u)
        assert client.get(f"/api/reports/{rid}/notes").status_code == 403
        assert client.delete(f"/api/reports/{rid}/notes/{n['id']}").status_code == 403


def test_removed_member_loses_notes_but_notes_stay(client):
    rid = shared_report(client)
    login(client, YUKI)
    client.post(f"/api/reports/{rid}/notes", json={"body": "My note"})
    login(client, UA)
    client.delete(f"/api/groups/G02/members/{YUKI}")
    login(client, YUKI)
    assert client.get(f"/api/reports/{rid}/notes").status_code == 403
    assert client.post(f"/api/reports/{rid}/notes", json={"body": "again"}).status_code == 403
    login(client, HOA)
    assert [x["body"] for x in client.get(f"/api/reports/{rid}/notes").json()["items"]] == ["My note"]


def test_snapshots_have_no_notes(client):
    login(client, HOA)
    s = client.post("/api/snapshots").json()
    assert client.get(f"/api/reports/{s['id'] + 1000}/notes").status_code == 403
