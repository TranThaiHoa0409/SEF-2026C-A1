# BizBoard sample dataset (v3): GreenLeaf Coffee, dữ liệu bịa

Dataset **giả lập** cho prototype BizBoard theo bản SRS nộp cuối (`ISYS3416_A1_SGS_Group3_Team5.docx`). Tên khách và email đều bịa (`@example.com`).

**Công ty giả định:** GreenLeaf Coffee, cửa hàng cà phê online ở Việt Nam (hạt cà phê, dụng cụ pha, đồ lưu niệm, gói subscription). Đơn vị tiền: USD.
**Khoảng thời gian:** 1 Jun 2026 đến 2 Dec 2026 09:53 (thời điểm sinh dữ liệu). App dùng **giờ thật của máy** làm "hôm nay".

Toàn bộ thư mục này do `scripts/generate_data.py` sinh ra (seed cố định, cùng `--end` thì cùng dữ liệu):

```bash
.venv/Scripts/python scripts/generate_data.py --end "2026-12-02 09:53"   # đúng bộ hiện tại
.venv/Scripts/python scripts/generate_data.py                            # sinh lại tới giờ hiện tại
```

Chạy lại không có `--end` khi muốn "Today" và "Last 7 days" có dữ liệu vào một ngày sau (ví dụ hôm demo), rồi xóa `bizboard.db` để app nạp lại.

## 1. Các file

| File | Nội dung |
| --- | --- |
| `seed/orders_2026_MM.csv` (7 file) | Đơn hàng theo tháng, tổng 15,620 đơn |
| `seed/customers_2026_01_to_05.csv`, `seed/customers_2026_MM.csv` (8 file) | Khách hàng, tổng 8,763 (3,000 khách đăng ký trước tháng 6) |
| `seed/app_sessions_2026_MM.csv` (7 file) | Phiên dùng app, tổng 56,665 |
| `uploads/` (8 file) | File mẫu để thử màn hình upload của Data Manager (mục 5) |
| `users.csv` | 9 tài khoản, 3 vai trò; mật khẩu lưu dạng PBKDF2-SHA256 có salt riêng |
| `groups.csv`, `group_members.csv` | 3 nhóm và thành viên |
| `alert_rules.csv` | 3 rule mẫu |
| `kpi_daily_answer_key.csv` | KPI từng ngày tính độc lập với app. **Chỉ dùng trong test**, không phải nguồn dữ liệu của app |
| `dataset.json` | Thời điểm `--end`, mật khẩu demo, tóm tắt số dòng |

**22 file trong `seed/` được coi là đã được Data Manager (Minh Pham) duyệt sẵn**: lần đầu chạy, app nạp chúng vào upload history với trạng thái Approved (file tháng M "được duyệt" lúc 07:00 ngày 1 tháng sau). Nhờ vậy mỗi dòng dữ liệu đều thuộc một file, và Remove một file là loại đúng dữ liệu của file đó (UC-019).

Cột của từng loại giữ như v2: `orders` (order_id, order_datetime, customer_id, region, city, product_category, product_name, sales_channel, device, payment_method, discount_code, unit_price, quantity, discount_amount, order_value, status), `customers` (customer_id, full_name, email, signup_date, region, city, segment, acquisition_source), `app_sessions` (session_id, session_datetime, user_id = customer_id, platform, duration_seconds, pages_viewed, converted).

## 2. Tài khoản

Mật khẩu demo chung: **`BizBoard@2026`**. Màn đăng nhập còn có lối vào nhanh bằng tài khoản mẫu (chỉ trong prototype).

| ID | Tên | Email | Vai trò | Trạng thái | Nhóm |
| --- | --- | --- | --- | --- | --- |
| U01 | Linh Tran | linh.admin@bizboard.demo | User Administrator | Active | |
| U02 | Minh Pham | minh.data@bizboard.demo | Data Manager | Active | |
| U03 | Hoa Nguyen | hoa@bizboard.demo | Business User | Active | Sales Team, Marketing |
| U04 | Len Vo | len@bizboard.demo | Business User | Active | Sales Team, Regional Managers |
| U05 | Phu Le | phu@bizboard.demo | Business User | Active | Sales Team |
| U06 | Yuki Sato | yuki@bizboard.demo | Business User | Active | Marketing |
| U07 | Mai Do | mai@bizboard.demo | Business User | Active | Marketing, Regional Managers |
| U08 | Bao Ho | bao@bizboard.demo | Business User | Active | không nhóm nào (để thấy "sharing is unavailable") |
| U09 | Nam Bui | nam@bizboard.demo | Business User | Deactivated | (không đăng nhập được) |

## 3. 8 KPI

Chỉ đơn `completed` được tính. Đơn `cancelled`, `refunded` vẫn hiện trong drill-down (cột status).

| KPI | Cách tính trong một kỳ |
| --- | --- |
| Total Sales | Số đơn completed (đếm đơn, không đếm món) |
| Average Order Value | Total Revenue ÷ Total Sales |
| Total Revenue | Tổng order_value của đơn completed |
| Revenue Growth | (Revenue kỳ này − kỳ liền trước cùng độ dài) ÷ kỳ liền trước |
| New Customers | Số khách có signup_date trong kỳ |
| Customer Retention Rate | Trong số khách mua ở kỳ liền trước cùng độ dài, tỉ lệ mua lại trong kỳ này |
| Active Users | Số user_id khác nhau có session trong kỳ |
| Conversion Rate | Số user có session converted = 1 ÷ Active Users |

Trend: Today theo giờ, Last 7 days / Last 30 days / This month theo ngày, Last 3 months (13 tuần, kết thúc hôm qua) theo tuần. Revenue Growth và Retention của một điểm so với khoảng liền trước cùng độ dài.

## 4. Tình huống có sẵn trong dữ liệu

| Ngày | Chuyện gì | Dùng để thấy |
| --- | --- | --- |
| 20 Nov | Cổng thanh toán lỗi: 45 đơn, chỉ 29 completed, $827.37; conversion 20.5% | Cảnh báo "goes below", drill-down nhiều đơn cancelled |
| 27 to 28 Nov | Black Friday: 27 Nov 165 đơn completed, $5,351.00 | Đỉnh trên trend |
| từ 15 Nov | Sản phẩm mới Cold Brew Kit | Lọc Product name: Cold Brew Kit cho kỳ trước 15 Nov ra no-data |
| trước 1 Jun | Không có đơn hàng | So sánh kỳ A tháng 4 với kỳ B tháng 10: kỳ A hiện N/A |

Các con số đối chiếu (giờ cố định 2 Dec 2026 09:53):

| Kỳ | Ngày | Total Sales | Total Revenue | Khác |
| --- | --- | --- | --- | --- |
| Today | 2 Dec (tới 09:53) | 17 | $688.02 | 78 Active Users |
| Last 7 days | 25 Nov to 1 Dec | 750 | $23,576.49 | AOV $31.44, 239 New Customers, 2,298 Active Users, Conversion 34.4%, Revenue Growth +49.7% |
| Last 30 days | 2 Nov to 1 Dec | 2,609 | $75,051.93 | |
| Last 3 months | 2 Sep to 1 Dec | 7,471 | $207,663.01 | 13 điểm theo tuần |
| Hôm qua | 1 Dec | 80 | $2,241.20 | Rule R01 (Hoa, Total Revenue goes above $2,020) bị cắt; R02 (goes below $1,340) thì không |

## 5. File mẫu để thử upload (`uploads/`)

Quy tắc (theo SRS và quyết định của nhóm): chỉ nhận `.csv`; file thiếu cột, rỗng, hay có **bất kỳ** dòng lỗi nào bị **từ chối cả file** (Rejected), báo rõ dòng nào lỗi, không nạp gì. File hợp lệ phải được Data Manager xem (tên, cỡ, toàn bộ nội dung) và bấm Approve thì dữ liệu mới vào hệ thống và refresh ngay. Mã trùng với dữ liệu đã có thì bản trong file mới thay bản cũ; Remove file thì bản cũ trở lại.

| File | Kết quả |
| --- | --- |
| `orders_corrections_and_late_orders.csv` | Hợp lệ. 12 đơn mới ngày 1 Dec và 3 đơn ngày 1 Dec đổi sang refunded. Approve: ngày 1 Dec từ 80 đơn $2,241.20 thành 89 đơn $2,457.45. Remove: trở lại như cũ |
| `customers_late_signups.csv` | Hợp lệ. 8 khách đăng ký 1 Dec (New Customers ngày 1 Dec +8) |
| `orders_missing_column.csv` | Rejected: thiếu cột order_value |
| `orders_header_only.csv` | Rejected: chỉ có dòng tiêu đề |
| `orders_bad_values.csv` | Rejected: 5 dòng lỗi (ngày sai định dạng, quantity âm, giá trị chữ, customer_id trống, status lạ) |
| `orders_future_dates.csv` | Rejected: ngày đặt ở tương lai |
| `orders_duplicate_ids.csv` | Rejected: một order_id lặp trong file |
| `orders_november.xlsx` | Rejected: loại file không hỗ trợ |
