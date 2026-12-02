"""Action log chỉ đọc (UC-020, NFR-06): mọi lần xuất PDF và chụp dashboard.

- Bảng action_log có trigger chặn sửa và xóa.
- Chủ sở hữu xóa báo cáo/snapshot: mục bị ẩn khỏi danh sách (deleted_at) nhưng bản sao giữ 30 ngày
  để Data Manager mở từ log. Quá 30 ngày thì bản sao bị xóa hẳn (purged_at), log vẫn giữ.
"""
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from . import config

FMT = "%Y-%m-%d %H:%M:%S"
ACTIONS = {"pdf_export": "PDF export", "dashboard_capture": "Dashboard capture"}


def record(conn: sqlite3.Connection, user_id: str, action: str, item_type: str, item_id: int, item_name: str,
           scheduled: bool = False) -> None:
    conn.execute("INSERT INTO action_log (created_at, user_id, action, item_type, item_id, item_name, scheduled)"
                 " VALUES (?,?,?,?,?,?,?)",
                 (config.now().strftime(FMT), user_id, action, item_type, item_id, item_name, int(scheduled)))


def _item_state(conn: sqlite3.Connection, item_type: str, item_id: int) -> dict:
    table = "reports" if item_type == "report" else "snapshots"
    row = conn.execute(f"SELECT deleted_at, purged_at FROM {table} WHERE id = ?", (item_id,)).fetchone()
    if row is None or row["purged_at"]:
        return {"item_status": "copy_removed", "copy_until": None}
    if row["deleted_at"]:
        until = datetime.strptime(row["deleted_at"], FMT) + timedelta(days=config.DELETED_COPY_DAYS)
        return {"item_status": "deleted_copy", "copy_until": until.strftime(FMT)}
    return {"item_status": "available", "copy_until": None}


def entries(conn: sqlite3.Connection, member: str = "") -> list[dict]:
    q = f"%{(member or '').strip().lower()}%"
    rows = conn.execute("SELECT a.*, u.name AS member_name FROM action_log a JOIN users u ON u.id = a.user_id"
                        " WHERE LOWER(u.name) LIKE ? ORDER BY a.created_at DESC, a.id DESC", (q,)).fetchall()
    out = []
    for r in rows:
        d = dict(r) | {"action_label": ACTIONS[r["action"]], "scheduled": bool(r["scheduled"])}
        out.append(d | _item_state(conn, r["item_type"], r["item_id"]))
    return out


def get(conn: sqlite3.Connection, entry_id: int) -> Optional[dict]:
    row = conn.execute("SELECT a.*, u.name AS member_name FROM action_log a JOIN users u ON u.id = a.user_id"
                       " WHERE a.id = ?", (entry_id,)).fetchone()
    return dict(row) | _item_state(conn, row["item_type"], row["item_id"]) if row else None


def purge_expired(conn: sqlite3.Connection) -> int:
    """Xóa hẳn bản sao đã quá 30 ngày kể từ khi chủ sở hữu xóa. Trả số mục đã xóa."""
    cutoff = (config.now() - timedelta(days=config.DELETED_COPY_DAYS)).strftime(FMT)
    stamp = config.now().strftime(FMT)
    n = 0
    for r in conn.execute("SELECT id, pdf_path FROM reports WHERE deleted_at IS NOT NULL AND purged_at IS NULL"
                          " AND deleted_at <= ?", (cutoff,)).fetchall():
        if r["pdf_path"]:
            Path(r["pdf_path"]).unlink(missing_ok=True)
        conn.execute("UPDATE reports SET purged_at = ?, pdf_path = NULL WHERE id = ?", (stamp, r["id"]))
        conn.execute("DELETE FROM notes WHERE report_id = ?", (r["id"],))
        n += 1
    cur = conn.execute("UPDATE snapshots SET purged_at = ?, data_json = NULL WHERE deleted_at IS NOT NULL"
                       " AND purged_at IS NULL AND deleted_at <= ?", (stamp, cutoff))
    return n + cur.rowcount
