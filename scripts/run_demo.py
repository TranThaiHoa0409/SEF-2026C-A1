"""Tạo một DB demo có sẵn tình huống (để chụp ảnh) rồi chạy app trên cổng 8001.

Chạy: .venv/Scripts/python scripts/run_demo.py
DB demo (demo.db) và PDF (demo_reports/) tách khỏi bizboard.db, mỗi lần chạy tạo lại từ đầu.

Có sẵn: dashboard của Hoa nhiều widget, snapshot và báo cáo chia sẻ cho nhóm, ghi chú, lịch tuần,
cảnh báo R01, một file bị từ chối, một file được duyệt rồi bị gỡ (có thông báo cho mọi người),
thay đổi thành viên nhóm trong Membership Activity Log.
"""
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["BIZBOARD_DB"] = str(ROOT / "demo.db")
os.environ["BIZBOARD_REPORTS"] = str(ROOT / "demo_reports")


def seed() -> None:
    os.environ["BIZBOARD_NO_SCHEDULER"] = "1"
    Path(os.environ["BIZBOARD_DB"]).unlink(missing_ok=True)
    shutil.rmtree(os.environ["BIZBOARD_REPORTS"], ignore_errors=True)

    from fastapi.testclient import TestClient

    from app import db, notify, reports, scheduler
    from app.main import app

    uploads = ROOT / "data" / "uploads"

    def as_user(c, user_id):
        c.cookies.clear()
        ok(c.post("/api/auth/sample-login", json={"user_id": user_id}))

    def ok(r):
        assert r.status_code == 200, r.text
        return r.json()

    def send(c, name):
        return ok(c.post("/api/files", files={"file": (name, (uploads / name).read_bytes(), "text/csv")}))

    with TestClient(app) as c:
        scheduler.refresh("demo start")          # cảnh báo R01 của Hoa

        # Data Manager: một file bị từ chối, một file duyệt rồi gỡ, một file duyệt và giữ
        as_user(c, "U02")
        send(c, "orders_bad_values.csv")
        f = send(c, "customers_late_signups.csv")
        ok(c.post(f"/api/files/{f['id']}/approve"))
        f = send(c, "orders_corrections_and_late_orders.csv")
        ok(c.post(f"/api/files/{f['id']}/approve"))
        ok(c.post(f"/api/files/{f['id']}/remove"))

        # User Administrator: thay đổi thành viên để có Membership Activity Log
        as_user(c, "U01")
        ok(c.post("/api/groups/G03/members", json={"user_id": "U08"}))
        ok(c.delete("/api/groups/G03/members/U08"))
        ok(c.post("/api/groups/G01/members", json={"user_id": "U06"}))

        # Hoa: dashboard nhiều widget, snapshot chia sẻ cho Sales Team, báo cáo chia sẻ cho Marketing
        as_user(c, "U03")
        ok(c.put("/api/dashboard/selection", json={"widget_ids": [
            "total_revenue.summary", "total_sales.summary", "average_order_value.summary", "new_customers.summary",
            "active_users.summary", "conversion_rate.summary", "total_revenue.chart", "active_users.chart"]}))
        snap = ok(c.post("/api/snapshots"))
        ok(c.post(f"/api/snapshots/{snap['id']}/shares", json={"group_ids": ["G01"]}))
        rep = ok(c.post("/api/reports", json={"kpis": ["Total Sales", "Average Order Value", "Total Revenue",
                                                       "Revenue Growth", "Conversion Rate"], "period_key": "last_7_days"}))
        ok(c.post(f"/api/reports/{rep['id']}/shares", json={"group_ids": ["G02"]}))
        ok(c.post(f"/api/reports/{rep['id']}/notes", json={"body": "Black Friday (27 Nov) doubled our daily revenue."}))
        s = ok(c.post("/api/schedules", json={"kpis": ["Total Revenue", "Total Sales"], "period_key": "last_7_days",
                                              "frequency": "weekly"}))
        reports.run_due_schedules(force_ids=[s["id"]])

        # Yuki và Mai (Marketing) viết ghi chú
        as_user(c, "U06")
        ok(c.post(f"/api/reports/{rep['id']}/notes", json={"body": "The 20 Nov drop matches the payment gateway incident."}))
        as_user(c, "U07")
        ok(c.post(f"/api/reports/{rep['id']}/notes", json={"body": "Conversion stayed near 30% all week."}))

        with db.get_conn() as conn:   # gửi email giả đang chờ
            notify.process_mailbox(conn)

    os.environ.pop("BIZBOARD_NO_SCHEDULER")


if __name__ == "__main__":
    seed()
    import uvicorn
    uvicorn.run("app.main:app", port=int(os.environ.get("PORT", "8001")))
