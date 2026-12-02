"""Nạp dữ liệu mẫu và quản lý file dữ liệu (chỉ Data Manager).

Luồng một file (UC-017, UC-019):
1. Upload: kiểm tra loại file (.csv) và đọc được không (đủ cột, mọi dòng hợp lệ).
   - Không đạt: lưu vào upload history với trạng thái Rejected, không nạp gì.
   - Đạt: lưu tạm với trạng thái Pending (chưa vào history) để Data Manager xem tên, cỡ và toàn bộ nội dung.
2. Approve: chép các dòng vào bảng *_rows, trạng thái Approved, dựng lại dữ liệu live, refresh ngay.
   Reject: trạng thái Rejected. Đóng màn hình không duyệt: xóa bản tạm, không ghi gì.
3. Remove: trạng thái Removed, dựng lại dữ liệu live (dữ liệu của file không còn được tính),
   thông báo cho mọi người dùng. Báo cáo PDF và snapshot đã tạo không đổi.

Dữ liệu live: với mỗi mã (order_id, customer_id, session_id) lấy dòng của file Approved mới nhất,
nên một file sau có thể sửa đơn của file trước; gỡ file sau thì đơn trở lại như cũ.
"""
import csv
import io
import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from . import config

DT = "%Y-%m-%d %H:%M:%S"
SUPPORTED_TYPES = (".csv",)
MAX_ERRORS_SHOWN = 50


class FileError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


# ------------------------------------------------------------------ loại dữ liệu

def _text(required: bool = True):
    def check(v: str) -> tuple[Optional[str], Optional[str]]:
        v = v.strip()
        if required and not v:
            return None, "is blank"
        return v or None, None
    return check


def _number(integer: bool = False, positive: bool = False, allowed: Optional[set] = None):
    def check(v: str):
        v = v.strip()
        if not v:
            return None, "is blank"
        try:
            n = int(v) if integer else float(v)
        except ValueError:
            return None, f"'{v}' is not {'a whole number' if integer else 'a number'}"
        if allowed is not None and n not in allowed:
            return None, f"{v} must be one of {', '.join(map(str, sorted(allowed)))}"
        if n < 0 or (positive and n == 0):
            return None, f"{v} must be {'greater than 0' if positive else '0 or more'}"
        return n, None
    return check


def _datetime(fmt: str, label: str):
    def check(v: str):
        v = v.strip()
        if not v:
            return None, "is blank"
        try:
            t = datetime.strptime(v, fmt)
        except ValueError:
            return None, f"'{v}' is not in {label} format"
        moment = t if fmt == DT else datetime.combine(t.date(), datetime.min.time())
        if moment > config.now():
            return None, f"{v} is in the future"
        return v, None
    return check


def _choice(values: set):
    def check(v: str):
        v = v.strip()
        if v not in values:
            return None, f"'{v}' must be one of {', '.join(sorted(values))}"
        return v, None
    return check


@dataclass(frozen=True)
class Kind:
    name: str             # orders, customers, app_sessions
    key: str
    checks: dict          # cột -> hàm kiểm tra

    @property
    def columns(self) -> list[str]:
        return list(self.checks)


KINDS = {
    "orders": Kind("orders", "order_id", {
        "order_id": _text(), "order_datetime": _datetime(DT, "YYYY-MM-DD HH:MM:SS"), "customer_id": _text(),
        "region": _text(), "city": _text(), "product_category": _text(), "product_name": _text(),
        "sales_channel": _text(), "device": _text(), "payment_method": _text(), "discount_code": _text(False),
        "unit_price": _number(), "quantity": _number(integer=True, positive=True), "discount_amount": _number(),
        "order_value": _number(), "status": _choice({"completed", "cancelled", "refunded"}),
    }),
    "customers": Kind("customers", "customer_id", {
        "customer_id": _text(), "full_name": _text(False), "email": _text(False),
        "signup_date": _datetime("%Y-%m-%d", "YYYY-MM-DD"), "region": _text(), "city": _text(),
        "segment": _text(False), "acquisition_source": _text(False),
    }),
    "app_sessions": Kind("app_sessions", "session_id", {
        "session_id": _text(), "session_datetime": _datetime(DT, "YYYY-MM-DD HH:MM:SS"), "user_id": _text(),
        "platform": _text(False), "duration_seconds": _number(integer=True),
        "pages_viewed": _number(integer=True), "converted": _number(integer=True, allowed={0, 1}),
    }),
}
KIND_LABELS = {"orders": "Orders", "customers": "Customers", "app_sessions": "App sessions"}


# ------------------------------------------------------------------ đọc và kiểm tra file

@dataclass
class Parsed:
    ok: bool
    kind: Optional[Kind] = None
    header: Optional[list] = None
    rows: Optional[list] = None          # list[dict] đã kiểm tra (chỉ khi ok)
    raw_rows: Optional[list] = None      # list[list[str]] để xem trước
    error: Optional[str] = None
    row_errors: Optional[list] = None


def parse(filename: str, content: bytes) -> Parsed:
    """Kiểm tra loại file và đọc toàn bộ. File có bất kỳ dòng lỗi nào bị từ chối cả file."""
    if Path(filename).suffix.lower() not in SUPPORTED_TYPES:
        return Parsed(False, error=f"The file type {Path(filename).suffix or '(none)'} is not supported. "
                                   "Upload a .csv file.")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return Parsed(False, error="The file cannot be read: it is not a UTF-8 CSV file.")
    try:
        table = list(csv.reader(io.StringIO(text)))
    except csv.Error as e:
        return Parsed(False, error=f"The file cannot be read: {e}.")
    table = [r for r in table if any(c.strip() for c in r)]
    if not table:
        return Parsed(False, error="The file cannot be read: it is empty.")
    header = [h.strip() for h in table[0]]
    kind = next((k for k in KINDS.values() if k.key in header), None)
    if kind is None:
        return Parsed(False, header=header, error="The file cannot be read: it has no order_id, customer_id or "
                                                  "session_id column, so the data type is unknown.")
    missing = [c for c in kind.columns if c not in header]
    if missing:
        return Parsed(False, kind=kind, header=header,
                      error=f"The file cannot be read: missing column(s) {', '.join(missing)}.")
    body = table[1:]
    if not body:
        return Parsed(False, kind=kind, header=header, error="The file cannot be read: it has a header row but no data rows.")

    idx = {c: header.index(c) for c in kind.columns}
    rows, errors, seen = [], [], {}
    for line_no, raw in enumerate(body, start=2):
        raw = raw + [""] * (len(header) - len(raw))
        row, reasons = {}, []
        for col, check in kind.checks.items():
            value, err = check(raw[idx[col]])
            if err:
                reasons.append(f"{col} {err}")
            row[col] = value
        key = row.get(kind.key)
        if key:
            if key in seen:
                reasons.append(f"{kind.key} {key} is also on line {seen[key]}")
            else:
                seen[key] = line_no
        if reasons:
            errors.append({"line": line_no, "id": raw[idx[kind.key]].strip(), "reasons": reasons})
        rows.append(row)
    if errors:
        return Parsed(False, kind=kind, header=header, row_errors=errors,
                      error=f"The file cannot be read: {len(errors)} row(s) have invalid values. No data was added.")
    return Parsed(True, kind=kind, header=header, rows=rows, raw_rows=body)


# ------------------------------------------------------------------ dữ liệu live

def rebuild_live(conn: sqlite3.Connection) -> None:
    """Dựng lại orders, customers, app_sessions từ các file đang Approved (file mới nhất thắng)."""
    for kind in KINDS.values():
        cols = ", ".join(kind.columns + ["file_id"])
        conn.execute(f"DELETE FROM {kind.name}")
        conn.execute(
            f"INSERT INTO {kind.name} ({cols}) SELECT {cols} FROM ("
            f" SELECT r.*, ROW_NUMBER() OVER (PARTITION BY r.{kind.key} ORDER BY r.file_id DESC) AS rn"
            f" FROM {kind.name}_rows r JOIN data_files f ON f.id = r.file_id WHERE f.status = 'Approved'"
            f") WHERE rn = 1")


def _insert_rows(conn: sqlite3.Connection, kind: Kind, file_id: int, rows: list[dict]) -> None:
    cols = kind.columns + ["file_id"]
    conn.executemany(f"INSERT INTO {kind.name}_rows ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                     [[r[c] for c in kind.columns] + [file_id] for r in rows])


# ------------------------------------------------------------------ upload, duyệt, gỡ

def _now() -> str:
    return config.now().strftime(DT)


def file_dict(row: sqlite3.Row) -> dict:
    d = {k: row[k] for k in row.keys() if k != "content"}
    d["kind_label"] = KIND_LABELS.get(d["kind"] or "", "Unknown")
    if d.get("error") and d["error"].startswith("{"):
        info = json.loads(d["error"])
        d["error"], d["row_errors"] = info["error"], info["row_errors"]
    return d


def get_file(conn: sqlite3.Connection, file_id: int) -> Optional[dict]:
    row = conn.execute("SELECT f.*, u.name AS uploaded_by_name, r.name AS removed_by_name FROM data_files f"
                       " JOIN users u ON u.id = f.uploaded_by LEFT JOIN users r ON r.id = f.removed_by"
                       " WHERE f.id = ?", (file_id,)).fetchone()
    return file_dict(row) if row else None


def upload(conn: sqlite3.Connection, user_id: str, filename: str, content: bytes) -> dict:
    """Bước 1. File lỗi: Rejected ngay. File tốt: Pending kèm toàn bộ nội dung để xem trước."""
    p = parse(filename, content)
    if not p.ok:
        err = p.error
        if p.row_errors:
            err = json.dumps({"error": p.error, "row_errors": p.row_errors[:MAX_ERRORS_SHOWN]})
        cur = conn.execute("INSERT INTO data_files (filename, kind, size_bytes, uploaded_by, uploaded_at, status,"
                           " error, decided_at) VALUES (?,?,?,?,?, 'Rejected', ?, ?)",
                           (filename, p.kind.name if p.kind else None, len(content), user_id, _now(), err, _now()))
        out = get_file(conn, cur.lastrowid)
        out["row_errors_total"] = len(p.row_errors or [])
        return out
    cur = conn.execute("INSERT INTO data_files (filename, kind, size_bytes, row_count, uploaded_by, uploaded_at,"
                       " status, content) VALUES (?,?,?,?,?,?, 'Pending', ?)",
                       (filename, p.kind.name, len(content), len(p.rows), user_id, _now(),
                        content.decode("utf-8-sig")))
    out = get_file(conn, cur.lastrowid)
    out["header"] = p.header
    out["rows"] = p.raw_rows
    return out


def _pending(conn: sqlite3.Connection, file_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM data_files WHERE id = ?", (file_id,)).fetchone()
    if row is None:
        raise FileError(404, "File not found.")
    if row["status"] != "Pending":
        raise FileError(409, f"This file is already {row['status']}.")
    return row


# Mô phỏng lỗi khi nạp dữ liệu (công cụ demo).
failure = {"approve": False, "remove": False}


def approve(conn: sqlite3.Connection, file_id: int) -> dict:
    """Bước 2. Nạp dữ liệu, Approved, dựng lại dữ liệu live. Refresh do router gọi sau khi commit."""
    row = _pending(conn, file_id)
    p = parse(row["filename"], row["content"].encode("utf-8"))
    if not p.ok:   # ví dụ: giờ đã qua nửa đêm nhưng file vẫn có ngày tương lai
        raise FileError(400, p.error)
    if failure["approve"]:
        raise FileError(500, "The data could not be added (simulated failure). No data was added. Try again.")
    _insert_rows(conn, p.kind, file_id, p.rows)
    conn.execute("UPDATE data_files SET status = 'Approved', decided_at = ?, content = NULL WHERE id = ?",
                 (_now(), file_id))
    rebuild_live(conn)
    return get_file(conn, file_id)


def reject(conn: sqlite3.Connection, file_id: int) -> dict:
    _pending(conn, file_id)
    conn.execute("UPDATE data_files SET status = 'Rejected', decided_at = ?, content = NULL,"
                 " error = 'Rejected by the Data Manager after review.' WHERE id = ?", (_now(), file_id))
    return get_file(conn, file_id)


def discard(conn: sqlite3.Connection, file_id: int) -> None:
    """Đóng màn hình xem trước mà không duyệt: không nạp, không ghi vào history."""
    _pending(conn, file_id)
    conn.execute("DELETE FROM data_files WHERE id = ?", (file_id,))


def remove(conn: sqlite3.Connection, file_id: int, user: dict) -> dict:
    """Gỡ file đã duyệt: dữ liệu của file không còn được tính, file giữ trong history với trạng thái Removed."""
    from . import notify
    f = get_file(conn, file_id)
    if f is None or f["status"] == "Pending":
        raise FileError(404, "File not found.")
    if f["status"] != "Approved":
        raise FileError(409, f"Only approved files can be removed. This file is {f['status']}.")
    if failure["remove"]:
        raise FileError(500, "The file could not be removed (simulated failure). Its status is unchanged and "
                             "no announcement was sent. Try again.")
    conn.execute("UPDATE data_files SET status = 'Removed', removed_by = ?, removed_at = ? WHERE id = ?",
                 (user["id"], _now(), file_id))
    rebuild_live(conn)
    for (uid,) in conn.execute("SELECT id FROM users WHERE status = 'Active'").fetchall():
        notify.notify(conn, uid, "announcement", f"Data file removed: {f['filename']}",
                      f"{user['name']} (Data Manager) removed the data file \"{f['filename']}\". Its data no longer "
                      "counts in dashboards and analytics, so some numbers may change. Reports and snapshots "
                      "created before the removal are unchanged.")
    return get_file(conn, file_id)


def history(conn: sqlite3.Connection, query: str = "") -> list[dict]:
    q = f"%{(query or '').strip().lower()}%"
    rows = conn.execute("SELECT f.*, u.name AS uploaded_by_name, r.name AS removed_by_name FROM data_files f"
                        " JOIN users u ON u.id = f.uploaded_by LEFT JOIN users r ON r.id = f.removed_by"
                        " WHERE f.status != 'Pending' AND LOWER(f.filename) LIKE ?"
                        " ORDER BY f.uploaded_at DESC, f.id DESC", (q,)).fetchall()
    return [file_dict(r) for r in rows]


# ------------------------------------------------------------------ dữ liệu mẫu

def _read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _seed_upload_time(name: str, end: datetime) -> str:
    """File tháng M coi như được duyệt lúc 07:00 ngày 1 tháng sau; file tháng hiện tại 30 phút trước --end."""
    stem = Path(name).stem
    if stem.endswith("01_to_05"):
        return "2026-06-01 06:30:00"
    year, month = int(stem[-7:-3]), int(stem[-2:])
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    at = datetime.combine(nxt, datetime.min.time()).replace(hour=7)
    if at > end:
        at = end.replace(minute=max(end.minute - 30, 0))
    return at.strftime(DT)


def load_seed(conn: sqlite3.Connection) -> None:
    """Nạp tài khoản, nhóm, rule và các file dữ liệu đã duyệt sẵn vào DB trống."""
    conn.executemany("INSERT INTO users VALUES (?,?,?,?,?,?,?)",
                     [(r["user_id"], r["name"], r["email"], r["system_role"], r["status"], r["password_salt"],
                       r["password_hash"]) for r in _read_csv(config.DATA_DIR / "users.csv")])
    conn.executemany("INSERT INTO groups VALUES (?,?)",
                     [(r["group_id"], r["group_name"]) for r in _read_csv(config.DATA_DIR / "groups.csv")])
    conn.executemany("INSERT INTO group_members VALUES (?,?)",
                     [(r["group_id"], r["user_id"]) for r in _read_csv(config.DATA_DIR / "group_members.csv")])
    conn.executemany("INSERT INTO alert_rules (id, user_id, kpi, condition, threshold) VALUES (?,?,?,?,?)",
                     [(r["rule_id"], r["owner_id"], r["kpi"], r["condition"].replace("goes ", ""), float(r["threshold"]))
                      for r in _read_csv(config.DATA_DIR / "alert_rules.csv")])

    info = json.loads((config.DATA_DIR / "dataset.json").read_text(encoding="utf-8"))
    end = datetime.strptime(info["generated_with_end"], "%Y-%m-%d %H:%M")
    manager = conn.execute("SELECT id FROM users WHERE system_role = 'Data Manager' ORDER BY id").fetchone()[0]
    files = sorted(config.SEED_DIR.glob("*.csv"), key=lambda p: (_seed_upload_time(p.name, end), p.name))
    for path in files:
        content = path.read_bytes()
        p = parse(path.name, content)
        if not p.ok:
            raise RuntimeError(f"Seed file {path.name} is invalid: {p.error} {p.row_errors[:3] if p.row_errors else ''}")
        at = _seed_upload_time(path.name, end)
        cur = conn.execute("INSERT INTO data_files (filename, kind, size_bytes, row_count, uploaded_by, uploaded_at,"
                           " status, decided_at) VALUES (?,?,?,?,?,?, 'Approved', ?)",
                           (path.name, p.kind.name, len(content), len(p.rows), manager, at, at))
        _insert_rows(conn, p.kind, cur.lastrowid, p.rows)
    rebuild_live(conn)

