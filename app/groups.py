"""Nhóm, tài khoản và Membership Activity Log (UC-014, UC-015). Chỉ User Administrator thay đổi.

- Tên nhóm 1–50 ký tự, không trùng (không phân biệt hoa thường).
- Thêm thành viên trực tiếp, không cần lời mời; chỉ Business User đang Active.
- Xóa khỏi nhóm: mất quyền xem mục chia sẻ cho nhóm và không viết ghi chú được nữa, ngay lập tức.
- Xóa nhóm: bỏ thành viên và chia sẻ của nhóm; báo cáo và snapshot gốc của người tạo vẫn giữ.
- Vô hiệu hóa tài khoản: kết thúc phiên, chặn đăng nhập, bỏ chia sẻ mọi mục của người đó.
- Thêm vào nhóm, xóa khỏi nhóm, vô hiệu hóa đều ghi vào Membership Activity Log.
"""
import sqlite3
from datetime import date
from typing import Optional

from . import config, shares

MAX_NAME = 50
ACTIONS = {"member_added": "Added to group", "member_removed": "Removed from group",
           "account_deactivated": "Account deactivated"}


class GroupError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _now() -> str:
    return config.now().strftime("%Y-%m-%d %H:%M:%S")


def log(conn: sqlite3.Connection, admin_id: str, action: str, user_id: str,
        group_id: Optional[str] = None, group_name: Optional[str] = None) -> None:
    conn.execute("INSERT INTO membership_log (created_at, admin_id, action, user_id, group_id, group_name)"
                 " VALUES (?,?,?,?,?,?)", (_now(), admin_id, action, user_id, group_id, group_name))


# ------------------------------------------------------------------ nhóm

def get(conn: sqlite3.Connection, group_id: str) -> Optional[dict]:
    row = conn.execute("SELECT group_id, name FROM groups WHERE group_id = ?", (group_id,)).fetchone()
    if row is None:
        return None
    d = dict(row)
    d["members"] = [dict(m) for m in conn.execute(
        "SELECT m.user_id, u.name, u.email, u.status FROM group_members m JOIN users u ON u.id = m.user_id"
        " WHERE m.group_id = ? ORDER BY u.name", (group_id,))]
    d["member_ids"] = [m["user_id"] for m in d["members"]]
    return d


def list_for(conn: sqlite3.Connection, user_id: str) -> list[dict]:
    rows = conn.execute("SELECT g.group_id FROM groups g JOIN group_members m ON m.group_id = g.group_id"
                        " WHERE m.user_id = ? ORDER BY g.name", (user_id,)).fetchall()
    return [get(conn, r[0]) for r in rows]


def list_all(conn: sqlite3.Connection) -> list[dict]:
    return [get(conn, r[0]) for r in conn.execute("SELECT group_id FROM groups ORDER BY name COLLATE NOCASE")]


def _clean_name(conn: sqlite3.Connection, name: str, group_id: Optional[str] = None) -> str:
    name = (name or "").strip()
    if not name:
        raise GroupError(400, "Enter a group name.")
    if len(name) > MAX_NAME:
        raise GroupError(400, f"The group name can be at most {MAX_NAME} characters.")
    clash = conn.execute("SELECT group_id FROM groups WHERE LOWER(name) = LOWER(?) AND group_id != ?",
                         (name, group_id or "")).fetchone()
    if clash:
        raise GroupError(400, f"A group called \"{name}\" already exists. Choose another name.")
    return name


def create(conn: sqlite3.Connection, name: str) -> dict:
    name = _clean_name(conn, name)
    n = conn.execute("SELECT COALESCE(MAX(CAST(SUBSTR(group_id, 2) AS INTEGER)), 0) FROM groups").fetchone()[0]
    gid = f"G{n + 1:02d}"
    conn.execute("INSERT INTO groups (group_id, name) VALUES (?,?)", (gid, name))
    return get(conn, gid)


def rename(conn: sqlite3.Connection, group_id: str, name: str) -> dict:
    name = _clean_name(conn, name, group_id)
    conn.execute("UPDATE groups SET name = ? WHERE group_id = ?", (name, group_id))
    return get(conn, group_id)


def delete(conn: sqlite3.Connection, group_id: str) -> None:
    conn.execute("DELETE FROM shares WHERE group_id = ?", (group_id,))
    conn.execute("DELETE FROM group_members WHERE group_id = ?", (group_id,))
    conn.execute("DELETE FROM groups WHERE group_id = ?", (group_id,))


def search_users(conn: sqlite3.Connection, group_id: str, query: str) -> list[dict]:
    """Business User đang Active, tìm theo tên hoặc email. in_group=True thì nút Add bị tắt."""
    q = f"%{(query or '').strip().lower()}%"
    rows = conn.execute(
        "SELECT id, name, email, EXISTS(SELECT 1 FROM group_members m WHERE m.group_id = ? AND m.user_id = users.id)"
        " AS in_group FROM users WHERE status = 'Active' AND system_role = 'Business User'"
        " AND (LOWER(name) LIKE ? OR LOWER(email) LIKE ?) ORDER BY name LIMIT 20", (group_id, q, q)).fetchall()
    return [dict(r) | {"in_group": bool(r["in_group"])} for r in rows]


def add_member(conn: sqlite3.Connection, admin: dict, group_id: str, user_id: str) -> dict:
    user = conn.execute("SELECT id, name, status, system_role FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None or user["status"] != "Active":
        raise GroupError(400, "Deactivated accounts cannot be added. Choose an active user.")
    if user["system_role"] != "Business User":
        raise GroupError(400, "Only Business Users can be group members.")
    g = get(conn, group_id)
    if user_id in g["member_ids"]:
        raise GroupError(400, f"{user['name']} is already in this group.")
    conn.execute("INSERT INTO group_members VALUES (?,?)", (group_id, user_id))
    log(conn, admin["id"], "member_added", user_id, group_id, g["name"])
    return get(conn, group_id)


def remove_member(conn: sqlite3.Connection, admin: dict, group_id: str, user_id: str) -> dict:
    g = get(conn, group_id)
    if user_id not in g["member_ids"]:
        raise GroupError(400, "This user is not in the group.")
    conn.execute("DELETE FROM group_members WHERE group_id = ? AND user_id = ?", (group_id, user_id))
    log(conn, admin["id"], "member_removed", user_id, group_id, g["name"])
    return get(conn, group_id)


# ------------------------------------------------------------------ tài khoản

def list_accounts(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT id, name, email, system_role, status FROM users ORDER BY name").fetchall()
    return [dict(r) for r in rows]


failure = {"deactivate": False}


def deactivate(conn: sqlite3.Connection, admin: dict, user_id: str) -> dict:
    if user_id == admin["id"]:
        raise GroupError(400, "You cannot deactivate your own account.")
    user = conn.execute("SELECT id, name, status FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        raise GroupError(404, "Account not found.")
    if user["status"] != "Active":
        raise GroupError(400, f"{user['name']} is already deactivated.")
    if failure["deactivate"]:
        raise GroupError(500, "The account could not be deactivated (simulated failure). It is still active.")
    conn.execute("UPDATE users SET status = 'Deactivated' WHERE id = ?", (user_id,))
    conn.execute("DELETE FROM auth_sessions WHERE user_id = ?", (user_id,))     # kết thúc phiên ngay
    shares.stop_all_for_owner(conn, user_id)                                   # bỏ chia sẻ mục của họ
    log(conn, admin["id"], "account_deactivated", user_id)
    return dict(conn.execute("SELECT id, name, email, system_role, status FROM users WHERE id = ?",
                             (user_id,)).fetchone())


def membership_log(conn: sqlite3.Connection, group_id: str = "", user_id: str = "",
                   start: Optional[date] = None, end: Optional[date] = None) -> list[dict]:
    sql = ("SELECT l.*, a.name AS admin_name, u.name AS user_name FROM membership_log l"
           " JOIN users a ON a.id = l.admin_id JOIN users u ON u.id = l.user_id WHERE 1 = 1")
    args: list = []
    if group_id:
        sql += " AND l.group_id = ?"
        args.append(group_id)
    if user_id:
        sql += " AND l.user_id = ?"
        args.append(user_id)
    if start:
        sql += " AND l.created_at >= ?"
        args.append(start.isoformat())
    if end:
        sql += " AND l.created_at < date(?, '+1 day')"
        args.append(end.isoformat())
    rows = conn.execute(sql + " ORDER BY l.created_at, l.id", args).fetchall()   # theo thứ tự thời gian
    return [dict(r) | {"action_label": ACTIONS[r["action"]]} for r in rows]
