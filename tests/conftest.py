import json
import os
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["BIZBOARD_NO_SCHEDULER"] = "1"
# Giờ cố định = thời điểm dữ liệu mẫu dừng, để số liệu không đổi theo ngày chạy test.
INFO = json.loads((ROOT / "data" / "dataset.json").read_text(encoding="utf-8"))
NOW = INFO["generated_with_end"]
os.environ["BIZBOARD_NOW"] = NOW

from app import config, db  # noqa: E402

UA, DM, HOA, LEN, PHU, YUKI, MAI, BAO, NAM = "U01", "U02", "U03", "U04", "U05", "U06", "U07", "U08", "U09"
EMAILS = {UA: "linh.admin@bizboard.demo", DM: "minh.data@bizboard.demo", HOA: "hoa@bizboard.demo"}
PASSWORD = INFO["demo_password"]
DATA = config.DATA_DIR
UPLOADS = DATA / "uploads"


@pytest.fixture(scope="session")
def seeded_db(tmp_path_factory) -> Path:
    """Nạp dữ liệu mẫu một lần, mỗi test chép ra bản riêng."""
    path = tmp_path_factory.mktemp("seed") / "seed.db"
    os.environ["BIZBOARD_DB"] = str(path)
    db.init_db()
    return path


@pytest.fixture(autouse=True)
def fresh_db(seeded_db, tmp_path, monkeypatch):
    path = tmp_path / "bizboard.db"
    shutil.copy(seeded_db, path)
    monkeypatch.setenv("BIZBOARD_DB", str(path))
    monkeypatch.setenv("BIZBOARD_REPORTS", str(tmp_path / "reports"))
    monkeypatch.setenv("BIZBOARD_NOW", NOW)
    from app import alerts, dashboard, groups, importer, notify, pdf
    from app.routers import analytics
    for d in (notify.mail_server, pdf.pdf_engine):
        monkeypatch.setitem(d, "failing", False)
    for d in (dashboard.failure, importer.failure, alerts.failure, groups.failure, analytics.failure):
        for k in d:
            monkeypatch.setitem(d, k, False)
    return path


@pytest.fixture
def conn(fresh_db):
    c = db.connect()
    yield c
    c.close()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c


def login(client, user_id: str) -> dict:
    """Lối vào nhanh bằng tài khoản mẫu (đăng nhập mật khẩu có test riêng)."""
    client.cookies.clear()
    r = client.post("/api/auth/sample-login", json={"user_id": user_id})
    assert r.status_code == 200, r.text
    return r.json()


def upload(client, name: str, content: bytes = None):
    data = content if content is not None else (UPLOADS / name).read_bytes()
    return client.post("/api/files", files={"file": (name, data, "text/csv")})


def answer_key() -> dict:
    import csv
    with open(DATA / "kpi_daily_answer_key.csv", encoding="utf-8") as f:
        return {r["date"]: r for r in csv.DictReader(f)}
