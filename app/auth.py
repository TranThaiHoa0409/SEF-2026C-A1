"""Đăng nhập, phiên 30 phút, và một hàm kiểm tra quyền dùng chung (NFR-03, NFR-04).

- Đăng nhập bằng email và mật khẩu. Mật khẩu lưu dạng PBKDF2-SHA256 có salt riêng cho từng người.
- Prototype giữ thêm lối vào nhanh bằng tài khoản mẫu (chỉ để demo, không phải yêu cầu của SRS).
- Tài khoản Deactivated không đăng nhập được; phiên đang mở bị kết thúc ngay.
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Cookie, HTTPException

from . import config, db

COOKIE_NAME = "bb_session"
NO_ACCESS = "No access: you do not have permission to view or change this item."
BUSINESS_USER = "Business User"
USER_ADMIN = "User Administrator"
DATA_MANAGER = "Data Manager"
ROLES = (BUSINESS_USER, USER_ADMIN, DATA_MANAGER)
FMT = "%Y-%m-%d %H:%M:%S"
PBKDF2_ROUNDS = 200_000


def now() -> datetime:
    """Giờ cho phiên đăng nhập (test thay bằng giờ giả)."""
    return config.now()


def hash_password(password: str, salt_hex: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), PBKDF2_ROUNDS).hex()


def list_accounts() -> list[dict]:
    """Tài khoản mẫu cho lối vào nhanh (không gồm mật khẩu)."""
    with db.get_conn() as conn:
        rows = conn.execute("SELECT id, name, email, system_role, status FROM users ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def _start_session(conn, user) -> str:
    if user["status"] != "Active":
        raise HTTPException(403, "This account has been deactivated and cannot sign in.")
    token = secrets.token_urlsafe(24)
    conn.execute("INSERT INTO auth_sessions VALUES (?,?,?)", (token, user["id"], now().strftime(FMT)))
    return token


def login_password(email: str, password: str) -> tuple[str, dict]:
    with db.get_conn() as conn:
        user = conn.execute("SELECT * FROM users WHERE LOWER(email) = ?", ((email or "").strip().lower(),)).fetchone()
        ok = user is not None and hmac.compare_digest(
            hash_password(password or "", user["password_salt"]), user["password_hash"])
        if not ok:
            raise HTTPException(401, "The email or password is incorrect.")
        return _start_session(conn, user), _user_dict(user)


def login_sample(user_id: str) -> tuple[str, dict]:
    """Lối vào nhanh bằng tài khoản mẫu, chỉ cho prototype."""
    with db.get_conn() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if user is None:
            raise HTTPException(404, "Account not found.")
        return _start_session(conn, user), _user_dict(user)


def logout(token: Optional[str]) -> None:
    if token:
        with db.get_conn() as conn:
            conn.execute("DELETE FROM auth_sessions WHERE token = ?", (token,))


def _user_dict(row) -> dict:
    return {"id": row["id"], "name": row["name"], "email": row["email"], "system_role": row["system_role"]}


def current_user(bb_session: Optional[str] = Cookie(default=None)) -> dict:
    """Dependency FastAPI: trả user đang đăng nhập hoặc 401."""
    if not bb_session:
        raise HTTPException(401, "Please sign in.")
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT s.last_seen, u.* FROM auth_sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ?",
            (bb_session,),
        ).fetchone()
        if row is None:
            raise HTTPException(401, "Please sign in.")
        idle = now() - datetime.strptime(row["last_seen"], FMT)
        if idle > timedelta(minutes=config.SESSION_TIMEOUT_MINUTES) or row["status"] != "Active":
            conn.execute("DELETE FROM auth_sessions WHERE token = ?", (bb_session,))
            raise HTTPException(401, "Your session has ended. Please sign in again.")
        conn.execute("UPDATE auth_sessions SET last_seen = ? WHERE token = ?", (now().strftime(FMT), bb_session))
    return _user_dict(row)


# ------------------------------------------------------------------ phân quyền

def in_shared_group(conn, item_type: str, item_id: int, user_id: str) -> bool:
    """Mục được chia sẻ cho một nhóm mà người này đang là thành viên."""
    row = conn.execute(
        "SELECT 1 FROM shares s JOIN group_members m ON m.group_id = s.group_id"
        " WHERE s.item_type = ? AND s.item_id = ? AND m.user_id = ?", (item_type, item_id, user_id)).fetchone()
    return row is not None


def _shared(item_type: str, item_id: int, user_id: str) -> bool:
    with db.get_conn() as conn:
        return in_shared_group(conn, item_type, item_id, user_id)


def can(user: dict, action: str, item: Optional[dict] = None) -> bool:
    """Một chỗ duy nhất quyết định quyền."""
    role = user["system_role"]
    business = role == BUSINESS_USER
    # Màn hình theo vai trò
    if action == "business":        # dashboard, analytics, báo cáo, cảnh báo, snapshot
        return business
    if action == "user_admin":      # nhóm, tài khoản, Membership Activity Log
        return role == USER_ADMIN
    if action == "data_manager":    # upload, upload history, action log
        return role == DATA_MANAGER
    if item is None:
        return False
    if action == "view_group":      # item: nhóm có member_ids
        return role == USER_ADMIN or (business and user["id"] in item["member_ids"])
    if action in ("view_snapshot", "view_report"):
        if item.get("deleted_at") or not business:
            return False
        kind = action.removeprefix("view_")
        return item["owner_id"] == user["id"] or _shared(kind, item["id"], user["id"])
    if action == "write_note":      # item: báo cáo
        return can(user, "view_report", item)
    if action in ("edit_note", "delete_note"):   # item: ghi chú có report (dict báo cáo) và author_id
        if not can(user, "view_report", item["report"]):
            return False
        if action == "edit_note":
            return item["author_id"] == user["id"]
        return user["id"] in (item["author_id"], item["report"]["owner_id"])
    if action in ("delete_snapshot", "share_snapshot", "delete_report", "share_report", "manage_schedule"):
        return business and item["owner_id"] == user["id"] and not item.get("deleted_at")
    if action == "manage_rule":
        return business and item["user_id"] == user["id"]
    return False


def require(user: dict, action: str, item: Optional[dict] = None) -> None:
    """Thiếu quyền thì luôn trả 403 với cùng một thông báo."""
    if not can(user, action, item):
        raise HTTPException(403, NO_ACCESS)
