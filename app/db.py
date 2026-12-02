"""Kết nối SQLite và tạo bảng."""
import sqlite3
from contextlib import contextmanager

from . import config

# Cột dữ liệu kinh doanh. Mỗi loại có bảng *_rows (mọi dòng của mọi file, kèm file_id) và bảng
# live (orders, customers, app_sessions) chỉ gồm dữ liệu của file đang Approved. Bảng live được
# dựng lại mỗi khi một file được duyệt hoặc bị gỡ (importer.rebuild_live).
_ORDERS = """
    order_id TEXT NOT NULL,
    order_datetime TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    region TEXT NOT NULL,
    city TEXT NOT NULL,
    product_category TEXT NOT NULL,
    product_name TEXT NOT NULL,
    sales_channel TEXT NOT NULL,
    device TEXT NOT NULL,
    payment_method TEXT NOT NULL,
    discount_code TEXT,
    unit_price REAL NOT NULL,
    quantity INTEGER NOT NULL,
    discount_amount REAL NOT NULL,
    order_value REAL NOT NULL,
    status TEXT NOT NULL,
    file_id INTEGER NOT NULL"""
_CUSTOMERS = """
    customer_id TEXT NOT NULL,
    full_name TEXT,
    email TEXT,
    signup_date TEXT NOT NULL,
    region TEXT NOT NULL,
    city TEXT NOT NULL,
    segment TEXT,
    acquisition_source TEXT,
    file_id INTEGER NOT NULL"""
_SESSIONS = """
    session_id TEXT NOT NULL,
    session_datetime TEXT NOT NULL,
    user_id TEXT NOT NULL,
    platform TEXT,
    duration_seconds INTEGER,
    pages_viewed INTEGER,
    converted INTEGER NOT NULL,
    file_id INTEGER NOT NULL"""

SCHEMA = f"""
-- File dữ liệu do Data Manager upload. status: Pending (đang chờ duyệt, chưa vào lịch sử),
-- Approved, Rejected, Removed.
CREATE TABLE IF NOT EXISTS data_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    kind TEXT,
    size_bytes INTEGER NOT NULL,
    row_count INTEGER NOT NULL DEFAULT 0,
    uploaded_by TEXT NOT NULL REFERENCES users(id),
    uploaded_at TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    content TEXT,
    decided_at TEXT,
    removed_by TEXT REFERENCES users(id),
    removed_at TEXT
);

CREATE TABLE IF NOT EXISTS orders_rows ({_ORDERS}, PRIMARY KEY (file_id, order_id));
CREATE TABLE IF NOT EXISTS customers_rows ({_CUSTOMERS}, PRIMARY KEY (file_id, customer_id));
CREATE TABLE IF NOT EXISTS app_sessions_rows ({_SESSIONS}, PRIMARY KEY (file_id, session_id));

CREATE TABLE IF NOT EXISTS orders ({_ORDERS}, PRIMARY KEY (order_id));
CREATE INDEX IF NOT EXISTS ix_orders_dt ON orders(order_datetime);
CREATE INDEX IF NOT EXISTS ix_orders_customer ON orders(customer_id);
CREATE TABLE IF NOT EXISTS customers ({_CUSTOMERS}, PRIMARY KEY (customer_id));
CREATE INDEX IF NOT EXISTS ix_customers_signup ON customers(signup_date);
CREATE TABLE IF NOT EXISTS app_sessions ({_SESSIONS}, PRIMARY KEY (session_id));
CREATE INDEX IF NOT EXISTS ix_sessions_dt ON app_sessions(session_datetime);

-- Tài khoản. Mật khẩu lưu dạng PBKDF2-SHA256 có salt riêng. status: Active, Deactivated.
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    system_role TEXT NOT NULL,
    status TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS groups (
    group_id TEXT PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_groups_name ON groups(name COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS group_members (
    group_id TEXT NOT NULL REFERENCES groups(group_id),
    user_id TEXT NOT NULL REFERENCES users(id),
    PRIMARY KEY (group_id, user_id)
);
-- Membership Activity Log: thêm vào nhóm, xóa khỏi nhóm, vô hiệu hóa tài khoản.
CREATE TABLE IF NOT EXISTS membership_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    admin_id TEXT NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id),
    group_id TEXT,
    group_name TEXT
);

-- Phiên đăng nhập (hết sau 30 phút không hoạt động)
CREATE TABLE IF NOT EXISTS auth_sessions (
    token TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    last_seen TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS refresh_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    refreshed_at TEXT NOT NULL,
    reason TEXT NOT NULL
);

-- Dashboard: widget đang chọn (theo thứ tự bố cục) và kỳ cuối cùng (kể cả ngày của Custom range).
CREATE TABLE IF NOT EXISTS dashboard_prefs (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    widget_ids_json TEXT NOT NULL,
    period_key TEXT NOT NULL,
    custom_start TEXT,
    custom_end TEXT
);
-- Snapshot và báo cáo: deleted_at khi chủ sở hữu xóa (bản sao giữ 30 ngày cho Data Manager),
-- purged_at khi bản sao đã bị xóa hẳn.
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    data_json TEXT,
    deleted_at TEXT,
    purged_at TEXT
);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    kpis_json TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    period_label TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    pdf_path TEXT,
    schedule_id INTEGER,
    deleted_at TEXT,
    purged_at TEXT
);
CREATE TABLE IF NOT EXISTS report_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id TEXT NOT NULL REFERENCES users(id),
    kpis_json TEXT NOT NULL,
    period_key TEXT NOT NULL,
    frequency TEXT NOT NULL,
    created_at TEXT NOT NULL,
    next_run TEXT NOT NULL,
    last_result TEXT
);
-- Chia sẻ chỉ cho cả nhóm. Quyền xem đi theo thành viên hiện tại của nhóm.
CREATE TABLE IF NOT EXISTS shares (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_type TEXT NOT NULL,
    item_id INTEGER NOT NULL,
    group_id TEXT NOT NULL REFERENCES groups(group_id),
    created_at TEXT NOT NULL,
    UNIQUE (item_type, item_id, group_id)
);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id INTEGER NOT NULL REFERENCES reports(id),
    author_id TEXT NOT NULL REFERENCES users(id),
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT
);
-- Action log (chỉ đọc): mọi lần xuất PDF (tay hoặc định kỳ) và mọi lần chụp dashboard.
CREATE TABLE IF NOT EXISTS action_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    item_type TEXT NOT NULL,
    item_id INTEGER NOT NULL,
    item_name TEXT NOT NULL,
    scheduled INTEGER NOT NULL DEFAULT 0
);
CREATE TRIGGER IF NOT EXISTS action_log_no_update BEFORE UPDATE ON action_log
BEGIN SELECT RAISE(ABORT, 'The action log is read-only.'); END;
CREATE TRIGGER IF NOT EXISTS action_log_no_delete BEFORE DELETE ON action_log
BEGIN SELECT RAISE(ABORT, 'The action log is read-only.'); END;

-- Cảnh báo và thông báo
CREATE TABLE IF NOT EXISTS alert_rules (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    kpi TEXT NOT NULL,
    condition TEXT NOT NULL,
    threshold REAL NOT NULL,
    is_triggered INTEGER NOT NULL DEFAULT 0
);
-- kind: alert, share, report (báo cáo định kỳ), announcement (file bị gỡ).
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    rule_id TEXT,
    link TEXT,
    created_at TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    email_status TEXT
);
CREATE TABLE IF NOT EXISTS notification_settings (
    user_id TEXT PRIMARY KEY REFERENCES users(id),
    email_alerts INTEGER NOT NULL DEFAULT 1
);
-- Hộp thư giả thay cho Email Service thật.
CREATE TABLE IF NOT EXISTS mailbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    notification_id INTEGER REFERENCES notifications(id),
    to_user_id TEXT NOT NULL REFERENCES users(id),
    to_email TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    attempt INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    queued_at TEXT NOT NULL,
    next_attempt_at TEXT NOT NULL,
    attempts_json TEXT NOT NULL DEFAULT '[]',
    sent_at TEXT
);
CREATE TABLE IF NOT EXISTS system_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    event TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.db_path(), check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def get_conn():
    """Mở kết nối, commit khi xong, rollback khi lỗi."""
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Tạo bảng và nạp dữ liệu mẫu nếu DB còn trống."""
    from . import importer

    with get_conn() as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(users)")]
        if cols and "password_hash" not in cols:
            raise RuntimeError(f"{config.db_path()} was made by the old version. Delete it and start again.")
        conn.executescript(SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            importer.load_seed(conn)
