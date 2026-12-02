# SEF-2026C-A1: BizBoard prototype

Prototype web app cho Assignment 1 (SRS & UML), làm theo bản SRS nộp cuối `ISYS3416_A1_SGS_Group3_Team5.docx` (16 user story, UC-001 đến UC-020, FR-001 đến FR-079, NFR-01 đến NFR-07). Dùng để kiểm chứng yêu cầu và lấy ảnh minh họa, không phải sản phẩm thật. Dữ liệu mẫu GreenLeaf Coffee nằm trong `data/` (xem `data/README.md`).

## Cài đặt (Windows)

Cần Python 3.11 trở lên.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
```

Nếu Windows chặn file `_pydantic_core.pyd` ("An Application Control policy has blocked this file"), giữ đúng phiên bản pydantic trong `requirements.txt`. Dùng `python -m pip`, không gọi `pip.exe` trực tiếp.

## Chạy

```bash
.venv/Scripts/python -m uvicorn app.main:app --port 8000
```

Mở http://localhost:8000 và đăng nhập bằng email và mật khẩu `BizBoard@2026` (ví dụ `hoa@bizboard.demo`), hoặc mở "Prototype only: sign in with a sample account" để bấm chọn tài khoản. Lần chạy đầu tạo `bizboard.db` từ `data/`; xóa file này (và thư mục `reports/`) để làm lại từ đầu.

"Hôm nay" là giờ thật của máy. Dữ liệu mẫu dừng ở 2 Dec 2026 09:53; muốn Today/Last 7 days có dữ liệu vào ngày khác thì sinh lại dữ liệu (`scripts/generate_data.py`, xem `data/README.md`) rồi xóa `bizboard.db`. Có thể cố định giờ bằng biến môi trường `BIZBOARD_NOW="2026-12-02 09:53"`.

Bản demo có sẵn tình huống (báo cáo và snapshot chia sẻ, ghi chú, cảnh báo, file bị từ chối, file bị gỡ, log thành viên) chạy trên cổng 8001 với DB riêng `demo.db`:

```bash
.venv/Scripts/python scripts/run_demo.py
```

## Vai trò và màn hình

| Vai trò | Tài khoản mẫu | Màn hình |
| --- | --- | --- |
| Business User | Hoa, Len, Phu, Yuki, Mai, Bao | Dashboard (widget, kéo thả, kỳ và Custom range, chụp snapshot), Analytics (trend, so sánh hai kỳ, bộ lọc, drill-down), Reports (PDF, lịch, chia sẻ cho nhóm, ghi chú), Snapshots, Alerts, My groups, Notifications, Profile (bật/tắt email cảnh báo) |
| User Administrator | Linh | Groups (tạo, đổi tên, xóa, thêm/xóa thành viên), Accounts (vô hiệu hóa), Membership log |
| Data Manager | Minh | Upload (xem trước, Approve/Reject), Upload history (tìm, Remove), Action log (mở PDF/snapshot, bản sao 30 ngày) |

"Demo tools" (mọi vai trò, không thuộc SRS): chạy refresh, gửi email giả, chạy báo cáo định kỳ ngay, mô phỏng lỗi (Email Service, PDF, lưu dashboard, tải kỳ, chụp, truy xuất analytics, lưu rule, nạp/gỡ file, vô hiệu hóa) để thấy các luồng lỗi trong use case.

## Kiểm thử

```bash
.venv/Scripts/python -m pytest
```

288 test. Test cố định giờ ở thời điểm dữ liệu dừng (`data/dataset.json`) và đối chiếu từng ngày với `kpi_daily_answer_key.csv`.

## Tài liệu

- `data/README.md`: dữ liệu, tài khoản, cách tính KPI, tình huống và con số đối chiếu, file mẫu để upload.
- `docs/` (`NFR_review.md`, `SRS_notes.md`, `screenshots/`) là của **bản prototype trước** (vai trò System Administrator, dữ liệu v2), chưa cập nhật theo SRS cuối.
