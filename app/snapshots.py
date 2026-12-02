"""Snapshot dashboard (UC-005, UC-006): chụp, danh sách, xem, xóa, chia sẻ cho nhóm.

- Snapshot lưu widget đang chọn, kỳ với ngày cụ thể, giờ chụp; tên mặc định từ ngày giờ chụp, không đổi tên được.
- Số liệu lưu sẵn trong snapshot nên không đổi khi dữ liệu refresh hoặc khi file bị gỡ.
- Không có ghi chú trên snapshot.
"""
import json
import sqlite3
from typing import Optional

from . import actionlog, config, dashboard, shares

COLS = "s.id, s.owner_id, u.name AS owner_name, s.name, s.period_start, s.period_end, s.captured_at, s.deleted_at"


class CaptureError(Exception):
    pass


def capture(conn: sqlite3.Connection, user: dict) -> dict:
    if dashboard.failure["capture"]:
        raise CaptureError("The dashboard could not be captured (simulated failure). No snapshot was saved.")
    data = dashboard.build(conn, user["id"])
    captured_at = config.now().strftime("%Y-%m-%d %H:%M:%S")
    name = dashboard.default_snapshot_name(captured_at)
    data["captured_at"] = captured_at
    cur = conn.execute("INSERT INTO snapshots (owner_id, name, period_start, period_end, captured_at, data_json)"
                       " VALUES (?,?,?,?,?,?)",
                       (user["id"], name, data["period"]["start"], data["period"]["end"], captured_at, json.dumps(data)))
    actionlog.record(conn, user["id"], "dashboard_capture", "snapshot", cur.lastrowid, name)
    return get(conn, cur.lastrowid)


def get(conn: sqlite3.Connection, snapshot_id: int, with_data: bool = False) -> Optional[dict]:
    row = conn.execute(f"SELECT {COLS}, s.data_json FROM snapshots s JOIN users u ON u.id = s.owner_id"
                       " WHERE s.id = ?", (snapshot_id,)).fetchone()
    if row is None:
        return None
    d = dict(row)
    raw = d.pop("data_json")
    data = json.loads(raw) if raw else None
    if data:
        d["period"] = data["period"]
    if with_data:
        d["data"] = data
    return d


def list_for(conn: sqlite3.Connection, user_id: str) -> dict:
    mine = conn.execute(f"SELECT s.id FROM snapshots s JOIN users u ON u.id = s.owner_id"
                        " WHERE s.owner_id = ? AND s.deleted_at IS NULL ORDER BY s.captured_at DESC, s.id DESC",
                        (user_id,)).fetchall()
    shared = conn.execute(
        "SELECT DISTINCT s.id, s.captured_at FROM snapshots s JOIN shares sh ON sh.item_type = 'snapshot' AND sh.item_id = s.id"
        " JOIN group_members m ON m.group_id = sh.group_id"
        " WHERE m.user_id = ? AND s.owner_id != ? AND s.deleted_at IS NULL ORDER BY s.captured_at DESC, s.id DESC",
        (user_id, user_id)).fetchall()
    out_mine = []
    for r in mine:
        s = get(conn, r["id"])
        s["shared_with"] = [x["group_name"] for x in shares.list_shares(conn, "snapshot", r["id"])]
        out_mine.append(s)
    return {"mine": out_mine, "shared_with_me": [get(conn, r["id"]) for r in shared]}


def delete(conn: sqlite3.Connection, snapshot_id: int) -> None:
    """Ẩn khỏi danh sách và bỏ mọi chia sẻ; bản sao giữ 30 ngày cho Data Manager (action log)."""
    shares.stop_all(conn, "snapshot", snapshot_id)
    conn.execute("UPDATE snapshots SET deleted_at = ? WHERE id = ?",
                 (config.now().strftime("%Y-%m-%d %H:%M:%S"), snapshot_id))
