"""Sinh bộ dữ liệu mẫu GreenLeaf Coffee cho BizBoard (dữ liệu bịa, có seed cố định).

Chạy:  .venv/Scripts/python scripts/generate_data.py [--end "YYYY-MM-DD HH:MM"]

--end là thời điểm dữ liệu dừng (mặc định: bây giờ). Dữ liệu chạy từ 1 Jun 2026 đến --end.
Cùng --end thì luôn ra cùng một bộ dữ liệu.

Kết quả trong data/:
- seed/        các file đã được Data Manager duyệt sẵn (mỗi tháng một file cho orders,
               customers, app_sessions). App nạp chúng vào upload history với trạng thái Approved.
- uploads/     file mẫu để thử màn hình upload: 2 file hợp lệ, 6 file bị từ chối.
- users.csv, groups.csv, group_members.csv, alert_rules.csv
- kpi_daily_answer_key.csv   KPI từng ngày, tính độc lập với app (chỉ dùng trong test).
- dataset.json               thời điểm --end và các con số tóm tắt.
"""
import argparse
import csv
import hashlib
import json
import random
import shutil
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
START = date(2026, 6, 1)
SEED = 2026
DEMO_PASSWORD = "BizBoard@2026"
DT = "%Y-%m-%d %H:%M:%S"

ORDER_COLUMNS = ["order_id", "order_datetime", "customer_id", "region", "city", "product_category",
                 "product_name", "sales_channel", "device", "payment_method", "discount_code",
                 "unit_price", "quantity", "discount_amount", "order_value", "status"]
CUSTOMER_COLUMNS = ["customer_id", "full_name", "email", "signup_date", "region", "city", "segment",
                    "acquisition_source"]
SESSION_COLUMNS = ["session_id", "session_datetime", "user_id", "platform", "duration_seconds",
                   "pages_viewed", "converted"]

CITIES = {"North": ["Ha Noi", "Hai Phong", "Ha Long"],
          "Central": ["Da Nang", "Hue", "Nha Trang"],
          "South": ["Ho Chi Minh City", "Can Tho", "Vung Tau"]}
REGION_WEIGHTS = {"North": 0.36, "Central": 0.22, "South": 0.42}
# (tên, nhóm, giá, trọng số). Cold Brew Kit chỉ bán từ 15 Nov (để có tình huống no-data khi lọc).
PRODUCTS = [
    ("Arabica Beans 500g", "Coffee Beans", 14.50, 18), ("Robusta Beans 500g", "Coffee Beans", 11.90, 16),
    ("Single Origin Da Lat 250g", "Coffee Beans", 16.80, 9), ("Espresso Blend 1kg", "Coffee Beans", 24.00, 10),
    ("Moka Pot", "Equipment", 47.19, 4), ("Phin Filter Set", "Equipment", 9.90, 9),
    ("Hand Grinder", "Equipment", 38.50, 4), ("Pour-over Kettle", "Equipment", 42.00, 3),
    ("Ceramic Mug", "Merchandise", 8.50, 6), ("Tote Bag", "Merchandise", 6.90, 4),
    ("Monthly Beans Box", "Subscription", 30.94, 7), ("Quarterly Gift Box", "Subscription", 79.00, 2),
    ("Cold Brew Kit", "Equipment", 29.90, 6),
]
COLD_BREW_LAUNCH = date(2026, 11, 15)
CHANNELS = [("Website", 0.45), ("Mobile Web", 0.35), ("Marketplace", 0.20)]
DEVICES = [("Mobile", 0.58), ("Desktop", 0.34), ("Tablet", 0.08)]
PAYMENTS = [("Card", 0.38), ("E-wallet", 0.30), ("Bank transfer", 0.17), ("Cash on delivery", 0.15)]
DISCOUNTS = [("", 0.78), ("WELCOME", 0.08), ("COFFEE10", 0.09), ("FREESHIP", 0.05)]
SEGMENTS = [("Consumer", 0.86), ("Business", 0.14)]
SOURCES = [("Organic", 0.34), ("Facebook Ads", 0.22), ("Google Ads", 0.18), ("Referral", 0.14), ("Email", 0.12)]
PLATFORMS = [("Android", 0.42), ("iOS", 0.31), ("Web", 0.27)]
# Trọng số theo giờ trong ngày (0h..23h): sáng và tối đông khách.
HOUR_WEIGHTS = [1, 0.5, 0.3, 0.2, 0.2, 0.4, 1.2, 2.5, 3.5, 4.2, 4.0, 3.6, 3.4, 3.0, 2.8, 2.9,
                3.1, 3.3, 3.8, 4.4, 4.6, 4.0, 2.8, 1.6]

FIRST = ["An", "Binh", "Chi", "Dung", "Giang", "Ha", "Hai", "Hanh", "Hieu", "Hoa", "Huong", "Khanh", "Lan",
         "Linh", "Long", "Mai", "Minh", "My", "Nam", "Ngoc", "Nhung", "Phuong", "Quan", "Quynh", "Son",
         "Tam", "Thao", "Thu", "Trang", "Trung", "Tuan", "Van", "Viet", "Vy", "Yen"]
MIDDLE = ["Van", "Thi", "Minh", "Ngoc", "Thanh", "Duc", "Hoang", "Gia", "Bao", "Anh"]
LAST = ["Nguyen", "Tran", "Le", "Pham", "Hoang", "Phan", "Vu", "Vo", "Dang", "Bui", "Do", "Ho", "Ngo", "Duong"]

# Ngày đặc biệt: hệ số số đơn. 20 Nov sự cố thanh toán (doanh thu tụt), 27-28 Nov Black Friday.
SPECIAL_DAYS = {date(2026, 9, 2): 1.35, date(2026, 11, 20): 0.45, date(2026, 11, 27): 1.9,
                date(2026, 11, 28): 1.6}


def pick(rng: random.Random, pairs):
    return rng.choices([p[0] for p in pairs], weights=[p[1] for p in pairs])[0]


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)


def hash_password(password: str, salt_hex: str) -> str:
    """PBKDF2-HMAC-SHA256, 200,000 vòng (giống app/auth.py)."""
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), 200_000).hex()


def random_time(rng: random.Random, day: date, limit: datetime) -> datetime | None:
    hour = rng.choices(range(24), weights=HOUR_WEIGHTS)[0]
    t = datetime.combine(day, datetime.min.time()) + timedelta(hours=hour, seconds=rng.randrange(3600))
    return t if t <= limit else None


# ------------------------------------------------------------------ sinh dữ liệu

def generate(end: datetime):
    rng = random.Random(SEED)
    end_day = end.date()
    days = [START + timedelta(days=i) for i in range((end_day - START).days + 1)]
    day_fraction = lambda d: 1.0 if d < end_day else (end.hour * 60 + end.minute) / 1440  # noqa: E731

    # Khách hàng: 3,000 khách đăng ký trước tháng 6, sau đó mỗi ngày có khách mới.
    customers: list[dict] = []

    def new_customer(signup: date) -> dict:
        n = len(customers) + 1
        region = pick(rng, list(REGION_WEIGHTS.items()))
        first, middle, last = rng.choice(FIRST), rng.choice(MIDDLE), rng.choice(LAST)
        c = {"customer_id": f"C{n:05d}", "full_name": f"{last} {middle} {first}",
             "email": f"{last}.{middle}.{first}.{n}@example.com".lower(), "signup_date": signup.isoformat(),
             "region": region, "city": rng.choice(CITIES[region]), "segment": pick(rng, SEGMENTS),
             "acquisition_source": pick(rng, SOURCES)}
        customers.append(c)
        return c

    for _ in range(3000):
        new_customer(date(2026, 1, 1) + timedelta(days=rng.randrange(151)))
    customers.sort(key=lambda c: c["signup_date"])
    for i, c in enumerate(customers, start=1):   # đánh số lại theo ngày đăng ký
        c["customer_id"] = f"C{i:05d}"
        c["email"] = c["email"].rsplit(".", 2)[0] + f".{i}@example.com"
    base_customers = len(customers)

    orders: list[dict] = []
    sessions: list[dict] = []
    loyal: list[dict] = []          # khách đã mua, hay quay lại
    for d in days:
        frac = day_fraction(d)
        weekday = d.weekday()
        growth = 1 + 0.25 * (d - START).days / 180
        weekend = 1.18 if weekday >= 5 else 1.0
        special = SPECIAL_DAYS.get(d, 1.0)

        # khách mới trong ngày (Black Friday có thêm khách)
        n_new = int(rng.gauss(28, 5) * growth * (1.5 if special > 1.4 else 1.0) * frac)
        for _ in range(max(n_new, 0)):
            new_customer(d)
        pool = customers[: len(customers)]

        # đơn hàng
        n_orders = max(int(rng.gauss(72, 8) * growth * weekend * special), 0)
        limit = end if d == end_day else datetime.combine(d, datetime.max.time())
        for _ in range(n_orders):
            t = random_time(rng, d, limit)
            if t is None:
                continue
            if loyal and rng.random() < 0.42:
                cust = rng.choice(loyal)
            else:
                cust = rng.choice(pool)
                loyal.append(cust)
            available = [p for p in PRODUCTS if p[0] != "Cold Brew Kit" or d >= COLD_BREW_LAUNCH]
            name, cat, price, _ = rng.choices(available, weights=[p[3] for p in available])[0]
            qty = rng.choices([1, 2, 3, 4], weights=[70, 20, 7, 3])[0]
            code = pick(rng, DISCOUNTS)
            gross = round(price * qty, 2)
            disc = round(gross * {"": 0, "WELCOME": 0.15, "COFFEE10": 0.10, "FREESHIP": 0.05}[code], 2)
            status = "completed"
            r = rng.random()
            # 20 Nov: cổng thanh toán lỗi, nhiều đơn bị hủy
            cancel_rate = 0.35 if d == date(2026, 11, 20) else 0.055
            if r < cancel_rate:
                status = "cancelled"
            elif r < cancel_rate + 0.04:
                status = "refunded"
            orders.append({
                "order_id": "", "order_datetime": t.strftime(DT), "customer_id": cust["customer_id"],
                "region": cust["region"], "city": cust["city"], "product_category": cat, "product_name": name,
                "sales_channel": pick(rng, CHANNELS), "device": pick(rng, DEVICES),
                "payment_method": pick(rng, PAYMENTS), "discount_code": code, "unit_price": f"{price:.2f}",
                "quantity": qty, "discount_amount": f"{disc:.2f}", "order_value": f"{gross - disc:.2f}",
                "status": status,
            })

        # phiên dùng app
        n_sessions = max(int(rng.gauss(260, 20) * growth * weekend * min(special, 1.4)), 0)
        for _ in range(n_sessions):
            t = random_time(rng, d, limit)
            if t is None:
                continue
            cust = rng.choice(loyal) if loyal and rng.random() < 0.5 else rng.choice(pool)
            sessions.append({
                "session_id": "", "session_datetime": t.strftime(DT), "user_id": cust["customer_id"],
                "platform": pick(rng, PLATFORMS), "duration_seconds": int(rng.gauss(300, 110)),
                "pages_viewed": max(1, int(rng.gauss(7, 3))),
                "converted": 1 if rng.random() < (0.22 if d == date(2026, 11, 20) else 0.30) else 0,
            })

    orders.sort(key=lambda o: o["order_datetime"])
    for i, o in enumerate(orders, start=1):
        o["order_id"] = f"O{i:06d}"
    sessions.sort(key=lambda s: s["session_datetime"])
    for i, s in enumerate(sessions, start=1):
        s["session_id"] = f"S{i:06d}"
        s["duration_seconds"] = max(20, s["duration_seconds"])
    return customers, base_customers, orders, sessions


# ------------------------------------------------------------------ file upload mẫu

def sample_uploads(orders: list[dict], customers: list[dict], end: datetime) -> dict[str, str]:
    """File mẫu cho màn hình upload. Trả {tên file: mô tả}."""
    rng = random.Random(SEED + 1)
    up = DATA / "uploads"
    up.mkdir(parents=True, exist_ok=True)
    yesterday = end.date() - timedelta(days=1)
    ystr = yesterday.isoformat()
    last_id = int(orders[-1]["order_id"][1:])
    desc = {}

    # 1. Hợp lệ: 12 đơn mới hôm qua + 3 đơn hôm qua đổi sang refunded (ghi đè theo order_id).
    y_orders = [o for o in orders if o["order_datetime"].startswith(ystr) and o["status"] == "completed"]
    changed = [dict(o, status="refunded") for o in y_orders[:3]]
    new = []
    template = y_orders[3:15]
    for i, o in enumerate(template, start=1):
        t = datetime.strptime(o["order_datetime"], DT) + timedelta(minutes=7)
        if t.date() != yesterday:
            t = t - timedelta(minutes=14)
        new.append(dict(o, order_id=f"O{last_id + i:06d}", order_datetime=t.strftime(DT), status="completed"))
    write_csv(up / "orders_corrections_and_late_orders.csv", ORDER_COLUMNS, changed + new)
    desc["orders_corrections_and_late_orders.csv"] = (
        f"Valid. 12 new orders on {ystr} and 3 orders of {ystr} changed to refunded. "
        "Approve it to see the dashboard change; remove it to go back.")

    # 2. Hợp lệ: khách mới đăng ký hôm qua.
    nid = len(customers)
    new_c = []
    for i in range(8):
        c = dict(rng.choice(customers))
        c.update(customer_id=f"C{nid + i + 1:05d}", signup_date=ystr,
                 email=f"late.signup.{nid + i + 1}@example.com")
        new_c.append(c)
    write_csv(up / "customers_late_signups.csv", CUSTOMER_COLUMNS, new_c)
    desc["customers_late_signups.csv"] = f"Valid. 8 customers who signed up on {ystr}."

    base = [dict(o) for o in orders[-20:-10]]
    # 3. Thiếu cột order_value -> từ chối.
    write_csv(up / "orders_missing_column.csv", [c for c in ORDER_COLUMNS if c != "order_value"],
              [{k: v for k, v in o.items() if k != "order_value"} for o in base])
    desc["orders_missing_column.csv"] = "Rejected: the order_value column is missing."
    # 4. Chỉ có dòng tiêu đề -> từ chối.
    write_csv(up / "orders_header_only.csv", ORDER_COLUMNS, [])
    desc["orders_header_only.csv"] = "Rejected: header row only, no data rows."
    # 5. Giá trị sai -> từ chối cả file, liệt kê dòng lỗi.
    bad = [dict(o) for o in base]
    bad[1]["order_datetime"] = "31/10/2026 10:15"
    bad[3]["quantity"] = "-2"
    bad[4]["order_value"] = "twelve"
    bad[6]["customer_id"] = ""
    bad[8]["status"] = "shipped"
    write_csv(up / "orders_bad_values.csv", ORDER_COLUMNS, bad)
    desc["orders_bad_values.csv"] = "Rejected: 5 rows with a wrong date, negative quantity, text value, blank ID, unknown status."
    # 6. Ngày ở tương lai -> từ chối.
    fut = [dict(o) for o in base[:5]]
    for i, o in enumerate(fut):
        o["order_datetime"] = (end + timedelta(days=3 + i)).strftime("%Y-%m-%d 10:00:00")
    write_csv(up / "orders_future_dates.csv", ORDER_COLUMNS, fut)
    desc["orders_future_dates.csv"] = "Rejected: order dates are in the future."
    # 7. order_id lặp trong cùng file -> từ chối.
    dup = [dict(o) for o in base[:6]] + [dict(base[0], quantity="2")]
    write_csv(up / "orders_duplicate_ids.csv", ORDER_COLUMNS, dup)
    desc["orders_duplicate_ids.csv"] = f"Rejected: order_id {base[0]['order_id']} appears twice."
    # 8. Sai loại file -> từ chối.
    (up / "orders_november.xlsx").write_bytes(b"PK\x03\x04 this is not a CSV file")
    desc["orders_november.xlsx"] = "Rejected: file type not supported (only .csv)."
    return desc


# ------------------------------------------------------------------ đáp án KPI theo ngày

def answer_key(orders, customers, sessions, end: datetime) -> list[dict]:
    """Tính độc lập với app: chỉ đơn completed; Total Sales đếm số đơn."""
    by_day = defaultdict(lambda: {"orders_all": 0, "sales": 0, "revenue": 0.0, "buyers": set()})
    for o in orders:
        d = o["order_datetime"][:10]
        by_day[d]["orders_all"] += 1
        if o["status"] == "completed":
            by_day[d]["sales"] += 1
            by_day[d]["revenue"] += float(o["order_value"])
            by_day[d]["buyers"].add(o["customer_id"])
    signups = defaultdict(int)
    for c in customers:
        signups[c["signup_date"]] += 1
    users = defaultdict(set)
    conv = defaultdict(set)
    for s in sessions:
        d = s["session_datetime"][:10]
        users[d].add(s["user_id"])
        if s["converted"] == 1:
            conv[d].add(s["user_id"])
    rows = []
    d = START
    while d <= end.date():
        k = d.isoformat()
        prev = (d - timedelta(days=1)).isoformat()
        b = by_day[k]
        p = by_day.get(prev)
        rev = round(b["revenue"], 2)
        prev_rev = round(p["revenue"], 2) if p and p["sales"] else None
        rows.append({
            "date": k, "orders_all": b["orders_all"], "total_sales": b["sales"], "total_revenue": f"{rev:.2f}",
            "average_order_value": f"{rev / b['sales']:.2f}" if b["sales"] else "",
            "revenue_growth": f"{(rev - prev_rev) / prev_rev:.6f}" if b["sales"] and prev_rev else "",
            "new_customers": signups.get(k, 0),
            "customer_retention_rate": (f"{len(p['buyers'] & b['buyers']) / len(p['buyers']):.6f}"
                                        if p and p["buyers"] and b["buyers"] else ""),
            "active_users": len(users[k]),
            "conversion_rate": f"{len(conv[k]) / len(users[k]):.6f}" if users[k] else "",
        })
        d += timedelta(days=1)
    return rows


# ------------------------------------------------------------------ chương trình chính

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--end", help='Data ends at this time, "YYYY-MM-DD HH:MM" (default: now)')
    args = ap.parse_args()
    end = datetime.strptime(args.end, "%Y-%m-%d %H:%M") if args.end else datetime.now().replace(second=0, microsecond=0)
    if end.date() <= START + timedelta(days=100):
        sys.exit("--end must be at least 100 days after 1 Jun 2026 so Last 3 months has data.")

    customers, base_count, orders, sessions = generate(end)

    for sub in ("seed", "uploads"):
        shutil.rmtree(DATA / sub, ignore_errors=True)
    seed = DATA / "seed"
    # Khách trước tháng 6 nằm trong một file riêng; sau đó mỗi tháng một file.
    write_csv(seed / "customers_2026_01_to_05.csv", CUSTOMER_COLUMNS, customers[:base_count])
    months = sorted({o["order_datetime"][:7] for o in orders})
    for m in months:
        tag = m.replace("-", "_")
        write_csv(seed / f"customers_{tag}.csv", CUSTOMER_COLUMNS,
                  [c for c in customers[base_count:] if c["signup_date"][:7] == m])
        write_csv(seed / f"orders_{tag}.csv", ORDER_COLUMNS, [o for o in orders if o["order_datetime"][:7] == m])
        write_csv(seed / f"app_sessions_{tag}.csv", SESSION_COLUMNS,
                  [s for s in sessions if s["session_datetime"][:7] == m])

    uploads = sample_uploads(orders, customers, end)

    # Tài khoản: mật khẩu demo chung, lưu dạng PBKDF2 có salt riêng cho từng người.
    accounts = [
        ("U01", "Linh Tran", "linh.admin@bizboard.demo", "User Administrator", True),
        ("U02", "Minh Pham", "minh.data@bizboard.demo", "Data Manager", True),
        ("U03", "Hoa Nguyen", "hoa@bizboard.demo", "Business User", True),
        ("U04", "Len Vo", "len@bizboard.demo", "Business User", True),
        ("U05", "Phu Le", "phu@bizboard.demo", "Business User", True),
        ("U06", "Yuki Sato", "yuki@bizboard.demo", "Business User", True),
        ("U07", "Mai Do", "mai@bizboard.demo", "Business User", True),
        ("U08", "Bao Ho", "bao@bizboard.demo", "Business User", True),
        ("U09", "Nam Bui", "nam@bizboard.demo", "Business User", False),
    ]
    rng = random.Random(SEED + 2)
    users = []
    for uid, name, email, role, active in accounts:
        salt = "%032x" % rng.getrandbits(128)
        users.append({"user_id": uid, "name": name, "email": email, "system_role": role,
                      "status": "Active" if active else "Deactivated",
                      "password_salt": salt, "password_hash": hash_password(DEMO_PASSWORD, salt)})
    write_csv(DATA / "users.csv", list(users[0].keys()), users)
    write_csv(DATA / "groups.csv", ["group_id", "group_name"], [
        {"group_id": "G01", "group_name": "Sales Team"}, {"group_id": "G02", "group_name": "Marketing"},
        {"group_id": "G03", "group_name": "Regional Managers"}])
    write_csv(DATA / "group_members.csv", ["group_id", "user_id"], [
        {"group_id": g, "user_id": u} for g, u in
        [("G01", "U03"), ("G01", "U04"), ("G01", "U05"), ("G02", "U03"), ("G02", "U06"), ("G02", "U07"),
         ("G03", "U04"), ("G03", "U07")]])

    key = answer_key(orders, customers, sessions, end)
    write_csv(DATA / "kpi_daily_answer_key.csv", list(key[0].keys()), key)

    # Rule mẫu: ngưỡng đặt quanh giá trị của hôm qua để thấy một rule bị cắt và một rule không.
    yesterday = next(r for r in key if r["date"] == (end.date() - timedelta(days=1)).isoformat())
    y_rev = float(yesterday["total_revenue"])
    rules = [
        {"rule_id": "R01", "owner_id": "U03", "kpi": "Total Revenue", "condition": "goes above",
         "threshold": f"{round(y_rev * 0.9, -1):.0f}"},
        {"rule_id": "R02", "owner_id": "U03", "kpi": "Total Revenue", "condition": "goes below",
         "threshold": f"{round(y_rev * 0.6, -1):.0f}"},
        {"rule_id": "R03", "owner_id": "U04", "kpi": "Conversion Rate", "condition": "goes below",
         "threshold": "0.25"},
    ]
    write_csv(DATA / "alert_rules.csv", list(rules[0].keys()), rules)

    info = {"generated_with_end": end.strftime("%Y-%m-%d %H:%M"), "start": START.isoformat(),
            "demo_password": DEMO_PASSWORD, "orders": len(orders), "customers": len(customers),
            "app_sessions": len(sessions), "seed_files": sorted(p.name for p in seed.iterdir()),
            "upload_samples": uploads}
    (DATA / "dataset.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in info.items() if k not in ("seed_files", "upload_samples")}, indent=2))
    print(f"{len(info['seed_files'])} seed files, {len(uploads)} upload samples")


if __name__ == "__main__":
    main()
