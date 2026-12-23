# TASK H / H.1 — BÁO CÁO NGHIỆM THU CHUẨN HÓA NGHIỆP VỤ VÉ, KHUYẾN MÃI VÀ KPI

**Trạng thái cuối:** `PASS` (Toàn bộ full regression pytest đạt không còn FAIL; logic kiểm toán vé đã tách rõ lỗi cấu trúc có bằng chứng với trường hợp thiếu thông tin phụ phí/khuyến mãi; đã bổ sung ảnh chụp màn hình 1440px và 1024px trên ứng dụng hợp nhất chạy với `cinema_dw_migration_test`).

---

## 1. Git HEAD trước và sau sửa

- **Git HEAD trước sửa (Task H):** `63a56c04229f7d8afa56dd32855efdd5b71cd8e8` (nhánh `feature/operations-hub`)
- **Git HEAD Task H:** `0fa162919818db87cb430b24fde6469a06b1b941`
- **Git HEAD sau sửa (Task H.1):** `0fa162919818db87cb430b24fde6469a06b1b941` + commit Task H.1 trên `feature/operations-hub` (cập nhật ngay khi commit)

---

## 2. Các file thay đổi / bổ sung

| File | Mục đích thay đổi |
|---|---|
| `sql/10_ticket_business_v2.sql` | Tạo bộ view V2 có version (`vw_ops_fnb_line_v2`, `vw_ops_fnb_invoice_v2`, `vw_ops_daily_kpi_v2`, `vw_ops_product_mix_v2`, `vw_ops_combo_mix_v2`, `vw_ops_flavor_analysis_v2`, `vw_ops_addon_analysis_v2`) trên `cinema_dw_migration_test`, giữ nguyên `vw_daily_kpi`, `fact_showtime_summary` và `vw_ops_daily_kpi` cũ để tái lập kết quả nghiên cứu. |
| `scripts/setup_ticket_business_v2.py` | Script triển khai idempotent có `assert_isolated_test_db` (chỉ cho phép chạy trên `cinema_dw_migration_test`). |
| `core/ticket_audit.py` | Chuẩn hóa 6 trạng thái phân loại giao dịch (`NO_ANOMALY_DETECTED`, `DISCOUNT_MATH_MATCHED`, `VALID_PROMOTION`, `NEEDS_REVIEW`, `CONFIRMED_DATA_ERROR`, `CANCELLED_OR_REFUNDED`), đồng bộ 100% logic Python và SQL, bổ sung chi tiết nguyên nhân theo suất chiếu. |
| `core/operations.py` | Hỗ trợ tổng hợp cộng dồn các thành phần mới (`recorded_tickets`, `paid_tickets`, `zero_price_tickets`, `confirmed_error_ticket_txns`, `needs_review_ticket_txns`) mà vẫn tương thích ngược với test cũ. |
| `core/recommendations.py` | Loại bỏ thuật ngữ `"Số vé sạch"` / `"Vé sạch"`, thay bằng `"Số vé ghi nhận"`. |
| `app/unified_config.py` | Bổ sung `vw_ops_daily_kpi_v2`, `vw_ops_fnb_line_v2`, `vw_ops_fnb_invoice_v2` vào `REQUIRED_RELATIONS`. |
| `app/operations_portal_data.py` | Chuyển các truy vấn V2 sang `vw_ops_*_v2` và mở khóa các trường vé ghi nhận/vé có thanh toán/vé 0đ. |
| `app/main.py` | Trang chủ truy vấn `vw_ops_daily_kpi_v2`, hiển thị `"Doanh thu vé thuần"`, `"Doanh thu bắp nước"`, `"Số vé ghi nhận"` (tách rõ vé có thanh toán & vé 0đ), `"Chi tiêu bắp nước / vé"`, `"Tỷ lệ giao dịch có mua bắp nước"`, gắn nhãn `"Dữ liệu mô phỏng nghiên cứu"`. |
| `app/operations_portal.py` | Loại bỏ `"Số vé sạch"`, `"Doanh thu vé sạch"`, `"Doanh thu F&B sạch"`, `"Tổng doanh thu sạch"`, `"hóa đơn combo sạch"`; thay bằng nhãn nghiệp vụ chuẩn. |
| `app/operations_revenue.py` | Chuẩn hóa bảng kết quả What-If V2 sang nhãn tiếng Việt nghiệp vụ, ghi rõ giả định mô phỏng; tích hợp mục `"Suất chiếu cần kiểm tra dữ liệu bán vé"` theo Phase H.6 vào DSS V2 từ `core/ticket_audit.py`. |
| `app/pages/1_KPI_Dashboard.py` | Đổi tiêu đề biểu đồ `"Số vé sạch theo ngày"` thành `"Số vé ghi nhận hợp lệ theo ngày (quy tắc V1)"`. |
| `app/pages/3_Forecasting.py` | Đổi nhãn chuỗi thực tế từ `"Thực tế (ticket_qty_clean)"` thành `"Thực tế (vé ghi nhận chuẩn V1)"`. |
| `app/pages/5_DSS_Dashboard.py` | Đồng bộ khóa thống kê kiểm định trong phần nghiên cứu (`no_anomaly_detected_txns`, `discount_math_matched_txns`, v.v.). |
| `tests/test_ticket_audit.py` | Mở rộng kiểm thử đủ 11 tình huống bắt buộc (vé 0đ có/không voucher, đổi điểm, vé tặng, giảm 100% chưa có mã, giảm 50%, vé đoàn, hủy/hoàn, lệch doanh thu, số lượng sai, đối chiếu Python–SQL). |
| `tests/test_task_h_business_semantics.py` | Kiểm thử tích hợp cho `vw_ops_daily_kpi_v2`, đối soát baseline Operations/Finance/What-If V2, rà soát UI không còn từ khóa cấm và bảo toàn dữ liệu V1. |

---

## 3. Định nghĩa mới của từng chỉ số

| Chỉ số hiển thị | Tên cột kỹ thuật (`vw_ops_daily_kpi_v2`) | Định nghĩa nghiệp vụ |
|---|---|---|
| **Số vé ghi nhận** | `recorded_tickets` | Tổng `SUM(qty)` của mọi giao dịch phát hành có `qty > 0` (bao gồm cả vé có thanh toán và vé 0đ). Không đồng nhất với lượt khách thực tế qua cổng soát vé (`Admit Actual`). |
| **Vé có thanh toán** | `paid_tickets` | Tổng `SUM(qty)` với `qty > 0` và `net_amount > 0`. |
| **Vé 0đ (khuyến mãi / ưu đãi)** | `zero_price_tickets` | Tổng `SUM(qty)` với `qty > 0` và `net_amount = 0`. |
| | `Số vé ghi nhận hợp lệ` | `eligible_tickets` | Tổng `SUM(qty)` loại trừ các giao dịch `CONFIRMED_DATA_ERROR` (`qty <= 0`, giá/tiền âm, `qty > capacity`, hoặc lỗi đã đối soát và xác nhận). Giao dịch thực thu vượt giá niêm yết khi thiếu thông tin phụ phí được giữ ở trạng thái `Cần đối chiếu doanh thu` (`RECONCILIATION`) thay vì kết luận lỗi. |
| **Doanh thu vé thuần** | `net_ticket_revenue` | Tổng `SUM(net_amount)` thực thu của các giao dịch hợp lệ; không cộng doanh thu danh nghĩa của vé 0đ. |
| **Doanh thu bắp nước** | `fnb_revenue_net` | Tổng `SUM(line_amount)` của các dòng F&B không lỗi (`f.is_anomaly = 0, f.qty > 0`) khớp ngữ cảnh với giao dịch vé hợp lệ (bao gồm vé 0đ và vé đoàn hợp lệ). |
| **Giá vé bình quân (ATP)** | `atp` | `net_ticket_revenue / eligible_tickets` |
| **Chi tiêu bắp nước trên mỗi vé** | `fnb_revenue_net / eligible_tickets` | Doanh thu bắp nước / Số vé ghi nhận hợp lệ (tách biệt với chi tiêu trên lượt khách thực tế `Admit Actual`). |
| **Tỷ lệ giao dịch có mua bắp nước** | `attach_rate` | `fnb_invoices / eligible_ticket_txns` (tỷ lệ cấp hóa đơn, không gọi là % khách hàng riêng biệt). |

---

## 4. Quy tắc xử lý vé 0 đồng

- **Không loại bỏ vé 0 đồng** khỏi `Số vé ghi nhận` hay `Số vé ghi nhận hợp lệ` chỉ vì `net_amount = 0`.
- Không cộng giá niêm yết (`list_price * qty`) vào `Doanh thu vé thuần` đối với vé 0 đồng.
- Phân loại 3 mức cho giao dịch vé 0 đồng trong `core/ticket_audit.py`:
  1. `VALID_PROMOTION`: Có chứng từ voucher, đổi điểm thành viên, vé tặng hoặc `dim_pricing.discount_name` + `discount_rate >= 0.9999` khớp phép tính.
  2. `DISCOUNT_MATH_MATCHED`: `discount_amount >= list_price * qty - 100` (khớp phép tính giảm 100%) nhưng nguồn dữ liệu chưa có mã chương trình/voucher xác minh.
  3. `NEEDS_REVIEW`: Vé ghi nhận 0đ nhưng chưa có thông tin giảm giá/voucher/đổi điểm tương ứng.

---

## 5. Số liệu vé và doanh thu trước/sau chuẩn hóa (`cinema_dw_migration_test`)

| Chỉ số | Trước chuẩn hóa (`vw_ops_daily_kpi`) | Sau chuẩn hóa (`vw_ops_daily_kpi_v2`) | Chênh lệch & Giải thích nguyên nhân |
|---|---:|---:|---|
| **Tổng giao dịch vé ghi nhận** | 458.804 | 458.804 | Không đổi (toàn bộ `fact_ticket`). |
| **Số vé ghi nhận (`recorded_tickets`)** | 805.664 (`admits_proxy`, chỉ `is_anomaly=0`) | 852.878 (`847.307` có thanh toán + `5.571` vé 0đ) | +47.214 vé: gồm 5.571 vé 0đ, 36.238 vé đoàn (`qty_spike` trong sức chứa), 5.405 vé thuộc `revenue_mismatch`. |
| **Số vé ghi nhận hợp lệ (`eligible_tickets`)** | 805.664 | 852.878 | +47.214 vé so với cũ (không loại trừ 1.525 giao dịch thực thu vượt giá niêm yết khi thiếu thông tin phụ phí vì chưa đủ bằng chứng lỗi; chuyển sang `Cần đối chiếu doanh thu`). |
| **Doanh thu vé thuần** | 82.579.977.000 đ | 87.146.568.650 đ | +4.566.591.650 đ: cộng lại 3.735.870.650 đ vé đoàn hợp lệ (`qty_spike`) + 284.015.000 đ từ 1.495 giao dịch `revenue_mismatch` không vượt giá niêm yết + 546.706.000 đ từ 1.525 giao dịch thực thu vượt giá niêm yết ở trạng thái `Cần đối chiếu doanh thu`; vé 0đ đóng góp 0 đ. |
| **Hóa đơn bắp nước liên kết hợp lệ** | 241.015 | 244.297 | +3.282 hóa đơn bắp nước gắn với vé 0đ, vé đoàn và giao dịch đang đối chiếu hợp lệ trước đây bị lọc bởi `t.is_anomaly = 0`. |
| **Doanh thu bắp nước** | 28.964.511.000 đ | 29.357.685.000 đ | +393.174.000 đ từ 3.282 hóa đơn F&B hợp lệ nêu trên. |

---

## 6. Phân loại giao dịch & phân tầng cảnh báo DSS (`fact_ticket`)

Kết quả từ `load_reclassified_ticket_summary()` trên toàn bộ 458.804 giao dịch (`cinema_dw_migration_test` / `cinema_dw_test`):

- `NO_ANOMALY_DETECTED`: **451.932** giao dịch
- **Nhóm 1 — Cần xử lý ưu tiên (`PRIORITY_ACTION` / `CONFIRMED_DATA_ERROR`):** **0** giao dịch (0/11.379 suất chiếu) — chỉ gồm sai dữ liệu cấu trúc (`qty <= 0`, giá/tiền âm, `qty > capacity`) hoặc lỗi đã đối soát và xác nhận.
- **Nhóm 2 — Cần đối chiếu (`RECONCILIATION`):** **2.752** giao dịch (**0,60%** tổng giao dịch; **2.409 / 11.379** suất chiếu):
  - **2.049** giao dịch chênh lệch doanh thu (`revenue_mismatch`), gồm **1.525** giao dịch thực thu vượt giá niêm yết khi thiếu thông tin phụ phí (`Cần đối chiếu doanh thu`) và **524** giao dịch chênh lệch khác.
  - **703** giao dịch số lượng lớn trong sức chứa có thể là vé đoàn (`qty_spike`).
- **Nhóm 3 — Thông tin khuyến mãi (`PROMO_INFO`):** **4.120** giao dịch (**0,90%** tổng giao dịch):
  - **3.149** giao dịch vé 0đ chưa có chứng từ voucher/đổi điểm (`price_zero`) — tách khỏi cảnh báo lỗi nghiêm trọng và không tự tạo cảnh báo suất chiếu.
  - **971** giao dịch khớp công thức sau giảm giá nhưng chưa có mã chương trình (`DISCOUNT_MATH_MATCHED`).
  - `VALID_PROMOTION`: **0** giao dịch (do dữ liệu nghiên cứu chưa lưu trường `voucher_code` / `loyalty_points_used`).

---

## 7. Thay đổi trong KPI, F&B, DSS và What-If

- **KPI & Revenue V2 / Operations Hub:** Dùng chung `vw_ops_daily_kpi_v2` và `vw_ops_*_v2`; hiển thị doanh thu thuần, số vé ghi nhận (tách vé có thanh toán và vé 0đ), chi tiêu bắp nước trên mỗi vé và tỷ lệ giao dịch có mua bắp nước.
- **What-If V2:** Giữ cấu trúc mô phỏng hành vi giả định; baseline lấy từ `vw_ops_daily_kpi_v2` nên đồng bộ tuyệt đối với Operations Hub và Tổng quan kinh doanh; nhãn hiển thị đã chuyển sang tiếng Việt nghiệp vụ.
- **DSS V2 & DSS V1:** Tái sử dụng chung `core/ticket_audit.py`; hiển thị mục **"Suất chiếu cần kiểm tra dữ liệu bán vé"** với Phát hiện, Chi tiết (3 nhóm nguyên nhân), Ảnh hưởng và Việc nên làm; chi tiết kỹ thuật đặt trong expander **"Thông tin kiểm định (dành cho nghiên cứu)"**.
- **Forecast, RFM, Báo cáo cuối ngày:** Không thay đổi dữ liệu huấn luyện/kết quả đã nghiệm thu (`vw_daily_kpi`, `fact_showtime_summary`, `rfm_result`, `forecast_result`) và giữ nguyên 6 trường nhập + `Admit Actual` ở Báo cáo cuối ngày.

---

## 8. Ảnh giao diện (Task H.1)

- Máy chủ hợp nhất `python scripts/run_cinema.py` đã khởi động thành công tại `http://127.0.0.1:8501` trên database cô lập `cinema_dw_migration_test`.
- Đã đăng nhập qua form xác thực thật bằng tài khoản tạm trên `cinema_dw_migration_test` (đã xóa ngay sau khi chụp) bằng Chrome độc lập với profile tạm thời và cổng debugging localhost `127.0.0.1:9222`.
- Đã chụp đầy đủ 12 ảnh ở độ phân giải **1440px** và **1024px** trong `docs/screenshots/task_h1/`:
  - `01_home_1440.png`, `01_home_1024.png` (Trang chủ)
  - `02_revenue_v2_1440.png`, `02_revenue_v2_1024.png` (Revenue V2)
  - `03_operations_hub_1440.png`, `03_operations_hub_1024.png` (Operations Hub)
  - `04_dss_v2_1440.png`, `04_dss_v2_1024.png` (DSS V2 — 3 nhóm cảnh báo)
  - `05_what_if_v2_1440.png`, `05_what_if_v2_1024.png` (What-If V2)
  - `06_daily_report_1440.png`, `06_daily_report_1024.png` (Báo cáo cuối ngày)

---

## 9. Kết quả full pytest (Task H.1)

- Bộ test Task H / H.1 (`tests/test_ticket_audit.py`, `tests/test_task_h_business_semantics.py`): **16 passed**.
- Bộ test AppTest & xác thực hợp nhất (`tests/test_task_g_ui.py`): **5 passed**.
- Full regression (`.\.venv\Scripts\python.exe -m pytest -q`): **538 passed, 0 failed, 0 skipped, 1653 warnings in 258.03s (0:04:18)**.

---

## 10. Giới hạn dữ liệu nghiên cứu

- Dữ liệu V2 (`cinema_dw_migration_test`) là dữ liệu mô phỏng nghiên cứu không có cột `voucher_code`, `loyalty_points_used`, `ticket_status` (hủy/hoàn) hay `admit_actual` theo từng suất chiếu; do đó hệ thống phân loại trung thực 3.149 giao dịch vé 0đ là `NEEDS_REVIEW` và dùng nhãn `"Số vé ghi nhận"` thay cho `"Lượt khách thực tế"`.

---

## 11. Các vấn đề còn tồn tại

- Không còn test FAIL trong full regression (538/538 passed).
- Giới hạn dữ liệu nghiên cứu (Mục 10) vẫn giữ nguyên trung thực: chưa có bảng/cột `voucher_code`, `loyalty_points_used`, `surcharge_amount`, `ticket_status` hay `admit_actual` theo từng suất chiếu trong dữ liệu mô phỏng lịch sử, nên các trường hợp thiếu chứng từ được phân tầng ở nhóm **Thông tin khuyến mãi** (`PROMO_INFO`) hoặc **Cần đối chiếu** (`RECONCILIATION`) thay vì khẳng định lỗi.
