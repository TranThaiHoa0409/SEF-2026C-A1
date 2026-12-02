"""Thông báo trong app và email giả (bảng mailbox).

- Thông báo trong app luôn được lưu, không tắt được.
- Email cảnh báo chỉ gửi khi người nhận bật Email alerts; email chia sẻ và báo cáo định kỳ luôn gửi.
- Lần gửi đầu trong vòng 1 phút; lỗi thì thử lại 3 lần, cách nhau 1 phút, dừng khi thành công.
- Thử hết mà vẫn lỗi: ghi log và đánh dấu "email not delivered".
"""
import json
import logging
import sqlite3
from datetime import datetime, timedelta
from typing import Optional

from . import config

log = logging.getLogger("bizboard.mail")
FMT = "%Y-%m-%d %H:%M:%S"
NOT_DELIVERED = "email not delivered"

# Mô phỏng Email Service lỗi (công cụ demo).
mail_server = {"failing": False}


def now() -> datetime:
    return config.now()


# ------------------------------------------------------------------ cài đặt

def get_settings(conn: sqlite3.Connection, user_id: str) -> dict:
    row = conn.execute("SELECT email_alerts FROM notification_settings WHERE user_id = ?", (user_id,)).fetchone()
    email = conn.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()["email"]
    return {"email_alerts": bool(row["email_alerts"]) if row else True, "email": email}


def save_settings(conn: sqlite3.Connection, user_id: str, email_alerts: bool) -> dict:
    conn.execute(
        "INSERT INTO notification_settings (user_id, email_alerts) VALUES (?,?)"
        " ON CONFLICT(user_id) DO UPDATE SET email_alerts = excluded.email_alerts",
        (user_id, int(email_alerts)),
    )
    return get_settings(conn, user_id)


# ------------------------------------------------------------------ tạo thông báo

def notify(conn: sqlite3.Connection, user_id: str, kind: str, title: str, body: str,
           email: bool = False, link: Optional[str] = None, rule_id: Optional[str] = None) -> int:
    """Lưu thông báo trong app (luôn có). email=True: gửi thêm email qua Email Service giả.

    Cảnh báo (kind alert) chỉ gửi email khi người nhận bật Email alerts trong hồ sơ; tắt thì không gửi,
    không thử lại, thông báo trong app vẫn có.
    """
    created = now().strftime(FMT)
    email_status = None
    to_email = None
    if email or kind == "alert":
        s = get_settings(conn, user_id)
        if kind == "alert" and not s["email_alerts"]:
            email_status = "in-app only (email alerts turned off)"
        else:
            email_status = "pending"
            to_email = s["email"]
    cur = conn.execute(
        "INSERT INTO notifications (user_id, kind, title, body, rule_id, link, created_at, email_status)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (user_id, kind, title, body, rule_id, link, created, email_status),
    )
    nid = cur.lastrowid
    if to_email:
        conn.execute(
            "INSERT INTO mailbox (notification_id, to_user_id, to_email, subject, body, status, queued_at,"
            " next_attempt_at) VALUES (?,?,?,?,?, 'pending', ?, ?)",
            (nid, user_id, to_email, f"BizBoard: {title}", body, created, created),
        )
    return nid


def list_for(conn: sqlite3.Connection, user_id: str) -> list[dict]:
    """Chưa đọc lên trước, mới nhất lên trước."""
    rows = conn.execute("SELECT * FROM notifications WHERE user_id = ? ORDER BY is_read, created_at DESC, id DESC",
                        (user_id,)).fetchall()
    return [dict(r) | {"is_read": bool(r["is_read"])} for r in rows]


def mark_read(conn: sqlite3.Connection, user_id: str, notification_id: int) -> bool:
    cur = conn.execute("UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
                       (notification_id, user_id))
    return cur.rowcount == 1


# ------------------------------------------------------------------ gửi email giả

def _send(row: sqlite3.Row) -> None:
    """Máy chủ mail giả: lỗi khi đang mô phỏng lỗi."""
    if mail_server["failing"]:
        raise ConnectionError("Mail server is not responding (simulated).")


def process_mailbox(conn: sqlite3.Connection, at: Optional[datetime] = None) -> int:
    """Gửi các email đến lượt. Trả số email đã xử lý."""
    at = at or now()
    due = conn.execute("SELECT * FROM mailbox WHERE status = 'pending' AND next_attempt_at <= ? ORDER BY id",
                       (at.strftime(FMT),)).fetchall()
    for row in due:
        attempt = row["attempt"] + 1
        attempts = json.loads(row["attempts_json"])
        try:
            _send(row)
        except Exception as e:  # noqa: BLE001 - mọi lỗi gửi đều được thử lại
            attempts.append({"at": at.strftime(FMT), "ok": False, "error": str(e)})
            if attempt > config.MAIL_RETRIES:   # lần đầu + 3 lần thử lại đều lỗi
                conn.execute("UPDATE mailbox SET attempt = ?, status = 'failed', attempts_json = ? WHERE id = ?",
                             (attempt, json.dumps(attempts), row["id"]))
                conn.execute("UPDATE notifications SET email_status = ? WHERE id = ?",
                             (NOT_DELIVERED, row["notification_id"]))
                conn.execute("INSERT INTO system_log (created_at, event, detail) VALUES (?,?,?)",
                             (at.strftime(FMT), "email_failed", f"mailbox {row['id']} to {row['to_email']}"))
                log.warning("Email %s to %s not delivered after %s attempts", row["id"], row["to_email"], attempt)
            else:
                nxt = at + timedelta(seconds=config.MAIL_RETRY_SECONDS)
                conn.execute("UPDATE mailbox SET attempt = ?, next_attempt_at = ?, attempts_json = ? WHERE id = ?",
                             (attempt, nxt.strftime(FMT), json.dumps(attempts), row["id"]))
            continue
        attempts.append({"at": at.strftime(FMT), "ok": True})
        conn.execute("UPDATE mailbox SET attempt = ?, status = 'sent', sent_at = ?, attempts_json = ? WHERE id = ?",
                     (attempt, at.strftime(FMT), json.dumps(attempts), row["id"]))
        conn.execute("UPDATE notifications SET email_status = 'sent' WHERE id = ?", (row["notification_id"],))
    return len(due)
