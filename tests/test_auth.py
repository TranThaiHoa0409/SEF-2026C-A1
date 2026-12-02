"""Đăng nhập, phiên 30 phút, phân quyền theo vai trò (NFR-03, NFR-04)."""
from datetime import timedelta

import pytest

from app import auth, config
from conftest import BAO, DM, EMAILS, HOA, NAM, PASSWORD, UA, login


def test_password_login(client):
    r = client.post("/api/auth/login", json={"email": EMAILS[HOA], "password": PASSWORD})
    assert r.status_code == 200 and r.json()["system_role"] == "Business User"
    assert client.get("/api/auth/me").json()["id"] == HOA


def test_wrong_password(client):
    r = client.post("/api/auth/login", json={"email": EMAILS[HOA], "password": "wrong"})
    assert r.status_code == 401 and "incorrect" in r.json()["detail"]


def test_passwords_are_salted_hashes(conn):
    rows = conn.execute("SELECT password_salt, password_hash FROM users").fetchall()
    assert len({r["password_salt"] for r in rows}) == len(rows)          # salt riêng
    assert len({r["password_hash"] for r in rows}) == len(rows)          # cùng mật khẩu, hash khác
    assert all(PASSWORD not in r["password_hash"] for r in rows)
    assert auth.hash_password(PASSWORD, rows[0]["password_salt"]) == rows[0]["password_hash"]


def test_deactivated_account_cannot_sign_in(client):
    r = client.post("/api/auth/login", json={"email": "nam@bizboard.demo", "password": PASSWORD})
    assert r.status_code == 403
    assert client.post("/api/auth/sample-login", json={"user_id": NAM}).status_code == 403


def test_sign_in_required(client):
    client.cookies.clear()
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/files").status_code == 401


def test_session_ends_after_30_idle_minutes(client, monkeypatch):
    login(client, HOA)
    later = config.now() + timedelta(minutes=31)
    monkeypatch.setattr(auth, "now", lambda: later)
    r = client.get("/api/dashboard")
    assert r.status_code == 401 and "session has ended" in r.json()["detail"]


def test_activity_keeps_session_alive(client, monkeypatch):
    login(client, HOA)
    t = config.now()
    for minutes in (20, 40, 60):
        monkeypatch.setattr(auth, "now", lambda m=minutes: t + timedelta(minutes=m))
        assert client.get("/api/dashboard").status_code == 200


BUSINESS = ["/api/dashboard", "/api/widgets", "/api/reports", "/api/snapshots", "/api/alert-rules",
            "/api/analytics/filters", "/api/my-groups"]
ADMIN = ["/api/groups", "/api/accounts", "/api/membership-log"]
DATA = ["/api/files", "/api/action-log"]


@pytest.mark.parametrize("user,allowed,denied", [
    (HOA, BUSINESS, ADMIN + DATA),
    (UA, ADMIN, BUSINESS + DATA),
    (DM, DATA, BUSINESS + ADMIN),
])
def test_role_screens(client, user, allowed, denied):
    login(client, user)
    for path in allowed:
        assert client.get(path).status_code == 200, path
    for path in denied:
        r = client.get(path)
        assert r.status_code == 403 and r.json()["detail"] == auth.NO_ACCESS, path


def test_everyone_gets_notifications(client):
    for u in (HOA, UA, DM, BAO):
        login(client, u)
        assert client.get("/api/notifications").status_code == 200
