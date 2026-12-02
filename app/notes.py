"""Ghi chú dưới báo cáo (UC-016). File PDF không bao giờ thay đổi; snapshot không có ghi chú.

- Đọc và viết: chủ báo cáo và Business User thuộc nhóm được chia sẻ báo cáo.
- Ghi chú 1–1,000 ký tự, kèm tên tác giả và ngày giờ viết.
- Tác giả sửa (hiện "(edited)" và giờ sửa) hoặc xóa ghi chú của mình; chủ báo cáo xóa được mọi ghi chú.
- User Administrator và Data Manager không sửa, không xóa ghi chú.
- Mất quyền xem báo cáo thì không xem/viết ghi chú nữa; ghi chú cũ vẫn còn.
"""
import sqlite3
from typing import Optional

from . import config

MAX_LENGTH = 1000


class NoteError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _now() -> str:
    return config.now().strftime("%Y-%m-%d %H:%M:%S")


def get(conn: sqlite3.Connection, note_id: int) -> Optional[dict]:
    row = conn.execute("SELECT n.*, u.name AS author_name FROM notes n JOIN users u ON u.id = n.author_id"
                       " WHERE n.id = ?", (note_id,)).fetchone()
    return dict(row) if row else None


def list_for(conn: sqlite3.Connection, report_id: int) -> list[dict]:
    rows = conn.execute("SELECT n.id, n.report_id, n.author_id, u.name AS author_name, n.body, n.created_at,"
                        " n.updated_at FROM notes n JOIN users u ON u.id = n.author_id"
                        " WHERE n.report_id = ? ORDER BY n.created_at, n.id", (report_id,)).fetchall()
    return [dict(r) for r in rows]


def _clean(body: str) -> str:
    body = (body or "").strip()
    if not body:
        raise NoteError(400, "Write something before posting the note.")
    if len(body) > MAX_LENGTH:
        raise NoteError(400, f"A note can be at most {MAX_LENGTH:,} characters (yours has {len(body):,}).")
    return body


def create(conn: sqlite3.Connection, report_id: int, author_id: str, body: str) -> dict:
    cur = conn.execute("INSERT INTO notes (report_id, author_id, body, created_at) VALUES (?,?,?,?)",
                       (report_id, author_id, _clean(body), _now()))
    return get(conn, cur.lastrowid)


def update(conn: sqlite3.Connection, note_id: int, body: str) -> dict:
    conn.execute("UPDATE notes SET body = ?, updated_at = ? WHERE id = ?", (_clean(body), _now(), note_id))
    return get(conn, note_id)


def delete(conn: sqlite3.Connection, note_id: int) -> None:
    conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
