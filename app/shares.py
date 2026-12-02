"""Chia sẻ báo cáo và snapshot cho cả nhóm (UC-006, UC-012).

- Chỉ chủ sở hữu được chia sẻ, chỉ cho nhóm mà chủ sở hữu đang thuộc, không chia sẻ cho cá nhân.
- Người nhận chỉ xem: không sửa, xóa hay chia sẻ lại.
- Quyền xem đi theo thành viên hiện tại: người vào nhóm sau thấy mục, người bị xóa khỏi nhóm mất quyền.
- Người nhận báo cáo được thông báo trong app và qua email; email lỗi thì quyền và thông báo trong app vẫn giữ.
"""
import sqlite3

from . import config, notify

ITEM_TYPES = ("report", "snapshot")


class ShareError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def user_groups(conn: sqlite3.Connection, user_id: str) -> list[dict]:
    rows = conn.execute("SELECT g.group_id, g.name FROM groups g JOIN group_members m ON m.group_id = g.group_id"
                        " WHERE m.user_id = ? ORDER BY g.name", (user_id,)).fetchall()
    return [dict(r) for r in rows]


def list_shares(conn: sqlite3.Connection, item_type: str, item_id: int) -> list[dict]:
    rows = conn.execute("SELECT s.id, s.group_id, g.name AS group_name, s.created_at FROM shares s"
                        " JOIN groups g ON g.group_id = s.group_id WHERE s.item_type = ? AND s.item_id = ?"
                        " ORDER BY g.name", (item_type, item_id)).fetchall()
    return [dict(r) for r in rows]


def share(conn: sqlite3.Connection, owner: dict, item: dict, item_type: str, group_ids: list[str]) -> list[dict]:
    """Chia sẻ một mục cho một hoặc nhiều nhóm. owner đã được kiểm tra là chủ sở hữu."""
    mine = {g["group_id"]: g["name"] for g in user_groups(conn, owner["id"])}
    if not mine:
        raise ShareError(400, "Sharing is unavailable because you do not belong to any group.")
    if not group_ids:
        raise ShareError(400, "Choose at least one group.")
    bad = [g for g in group_ids if g not in mine]
    if bad:
        raise ShareError(403, "No access: you can only share with groups you belong to.")
    stamp = config.now().strftime("%Y-%m-%d %H:%M:%S")
    for gid in group_ids:
        cur = conn.execute("INSERT OR IGNORE INTO shares (item_type, item_id, group_id, created_at) VALUES (?,?,?,?)",
                           (item_type, item["id"], gid, stamp))
        if cur.rowcount == 0:
            continue    # đã chia sẻ cho nhóm này
        recipients = [r[0] for r in conn.execute(
            "SELECT m.user_id FROM group_members m JOIN users u ON u.id = m.user_id"
            " WHERE m.group_id = ? AND m.user_id != ? AND u.status = 'Active'", (gid, owner["id"]))]
        what = "report" if item_type == "report" else "dashboard snapshot"
        link = f"#/report/{item['id']}" if item_type == "report" else f"#/snapshot/{item['id']}"
        for uid in recipients:
            notify.notify(conn, uid, "share", f"{owner['name']} shared a {what} with {mine[gid]}",
                          f"{owner['name']} shared the {what} \"{item['name']}\" with the group {mine[gid]}. "
                          "Open it from Shared with me. You can view it but not change it.",
                          email=item_type == "report", link=link)
    return list_shares(conn, item_type, item["id"])


def stop(conn: sqlite3.Connection, item_type: str, item_id: int, group_id: str) -> None:
    conn.execute("DELETE FROM shares WHERE item_type = ? AND item_id = ? AND group_id = ?",
                 (item_type, item_id, group_id))


def stop_all(conn: sqlite3.Connection, item_type: str, item_id: int) -> None:
    conn.execute("DELETE FROM shares WHERE item_type = ? AND item_id = ?", (item_type, item_id))


def stop_all_for_owner(conn: sqlite3.Connection, owner_id: str) -> None:
    """Khi tài khoản bị vô hiệu hóa: bỏ chia sẻ mọi báo cáo và snapshot của người đó."""
    conn.execute("DELETE FROM shares WHERE (item_type = 'report' AND item_id IN (SELECT id FROM reports WHERE owner_id = ?))"
                 " OR (item_type = 'snapshot' AND item_id IN (SELECT id FROM snapshots WHERE owner_id = ?))",
                 (owner_id, owner_id))
