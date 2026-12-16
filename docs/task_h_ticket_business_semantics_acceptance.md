# TASK H — BÁO CÁO NGHIỆM THU CHUẨN HÓA NGHIỆP VỤ VÉ, KHUYẾN MÃI VÀ KPI

**Trạng thái cuối:** `PASS WITH LIMITATIONS` (Toàn bộ kiểm thử đơn vị/tích hợp Task H và kiểm toán SQL/Python trên `cinema_dw_migration_test` đạt; ảnh chụp trình duyệt trực tiếp bị chặn do Chrome remote debugging `DevToolsActivePort` chưa được bật trên máy).

---

## 1. Git HEAD trước và sau sửa

- **Git HEAD trước sửa:** `63a56c04229f7d8afa56dd32855efdd5b71cd8e8` (nhánh `feature/operations-hub`)
- **Git HEAD sau sửa:** *(cập nhật sau khi commit)*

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
| **Số vé ghi nhận hợp lệ** | `eligible_tickets` | Tổng `SUM(qty)` loại trừ các giao dịch `CONFIRMED_DATA_ERROR` (`qty <= 0`, giá/tiền âm, `qty > capacity`, hoặc thực thu vượt giá niêm yết không có phụ phí). |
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
| **Số vé ghi nhận hợp lệ (`eligible_tickets`)** | 805.664 | 850.185 | +44.521 vé so với cũ (852.878 trừ 2.693 vé thuộc 1.525 giao dịch `CONFIRMED_DATA_ERROR` có `net_amount > list_price * qty + 100`). |
| **Doanh thu vé thuần** | 82.579.977.000 đ | 86.599.862.650 đ | +4.019.885.650 đ: cộng lại 3.735.870.650 đ vé đoàn hợp lệ (`qty_spike`) + 284.015.000 đ từ 1.495 giao dịch `revenue_mismatch` không vượt giá niêm yết (971 khớp công thức + 524 cần đối chiếu); loại trừ 546.706.000 đ của 1.525 giao dịch thu vượt giá niêm yết (`CONFIRMED_DATA_ERROR`); vé 0đ đóng góp 0 đ. |
| **Hóa đơn bắp nước liên kết hợp lệ** | 241.015 | 243.473 | +2.458 hóa đơn bắp nước gắn với vé 0đ và vé `revenue_mismatch` hợp lệ trước đây bị lọc bởi `t.is_anomaly = 0`. |
| **Doanh thu bắp nước** | 28.964.511.000 đ | 29.260.020.000 đ | +295.509.000 đ từ 2.458 hóa đơn F&B hợp lệ nêu trên. |

---

## 6. Các trường hợp chưa đủ bằng chứng khuyến mãi (Audit `fact_ticket`)

Kết quả từ `load_reclassified_ticket_summary()` trên toàn bộ 458.804 giao dịch (`cinema_dw_migration_test`):

- `NO_ANOMALY_DETECTED`: **451.932** giao dịch
- `DISCOUNT_MATH_MATCHED`: **971** giao dịch (khớp công thức sau giảm giá nhưng chưa có mã chương trình xác minh)
- `VALID_PROMOTION`: **0** giao dịch (do bảng `dim_pricing` / `fact_ticket` tổng hợp trong dữ liệu nghiên cứu chưa lưu trường `voucher_code` / `loyalty_points_used` hoặc gói `discount_rate = 1.0` có `discount_name`)
- `NEEDS_REVIEW`: **4.376** giao dịch:
  - **3.149** giao dịch vé 0đ chưa có chứng từ voucher/đổi điểm (`price_zero`)
  - **703** giao dịch số lượng lớn trong sức chứa có thể là vé đoàn (`qty_spike`)
  - **524** giao dịch chênh lệch doanh thu chưa vượt giá niêm yết (`revenue_mismatch`)
- `CONFIRMED_DATA_ERROR`: **1.525** giao dịch (thực thu vượt `list_price * qty + 100` khi không có ghi nhận phụ phí)
- **Suất chiếu cần đối chiếu:** **4.459 / 11.379** suất (giảm từ 4.972 suất theo cờ `raw_anomaly_showtimes`).

---

## 7. Thay đổi trong KPI, F&B, DSS và What-If

- **KPI & Revenue V2 / Operations Hub:** Dùng chung `vw_ops_daily_kpi_v2` và `vw_ops_*_v2`; hiển thị doanh thu thuần, số vé ghi nhận (tách vé có thanh toán và vé 0đ), chi tiêu bắp nước trên mỗi vé và tỷ lệ giao dịch có mua bắp nước.
- **What-If V2:** Giữ cấu trúc mô phỏng hành vi giả định; baseline lấy từ `vw_ops_daily_kpi_v2` nên đồng bộ tuyệt đối với Operations Hub và Tổng quan kinh doanh; nhãn hiển thị đã chuyển sang tiếng Việt nghiệp vụ.
- **DSS V2 & DSS V1:** Tái sử dụng chung `core/ticket_audit.py`; hiển thị mục **"Suất chiếu cần kiểm tra dữ liệu bán vé"** với Phát hiện, Chi tiết (3 nhóm nguyên nhân), Ảnh hưởng và Việc nên làm; chi tiết kỹ thuật đặt trong expander **"Thông tin kiểm định (dành cho nghiên cứu)"**.
- **Forecast, RFM, Báo cáo cuối ngày:** Không thay đổi dữ liệu huấn luyện/kết quả đã nghiệm thu (`vw_daily_kpi`, `fact_showtime_summary`, `rfm_result`, `forecast_result`) và giữ nguyên 6 trường nhập + `Admit Actual` ở Báo cáo cuối ngày.

---

## 8. Ảnh giao diện

- Máy chủ hợp nhất `python scripts/run_cinema.py` đã khởi động thành công tại `http://127.0.0.1:8501`.
- **Giới hạn nghiệm thu trình duyệt:** Công cụ trình duyệt tự động không kết nối được Chrome do thiếu `DevToolsActivePort` (`chrome://inspect/#remote-debugging` chưa bật trên môi trường Windows hiện tại), nên chưa chụp được ảnh 1440px và 1024px trực tiếp.

---

## 9. Kết quả full pytest

- Bộ test Task H & vận hành (`tests/test_ticket_audit.py`, `tests/test_task_h_business_semantics.py`, `tests/test_operations.py`, `tests/test_recommendations.py`): **25 passed in 96.76s**.
- Full regression (`python -m pytest -q`): **535 passed, 1 failed, 0 skipped, 1653 warnings in 269.89s** (`tests/test_task_g_ui.py::test_home_page_has_no_json_or_dev_filter` fail sẵn từ commit gốc `63a56c0` do thiếu `CINEMA_UNIFIED_RESEARCH=1`).

---

## 10. Giới hạn dữ liệu nghiên cứu

- Dữ liệu V2 (`cinema_dw_migration_test`) là dữ liệu mô phỏng nghiên cứu không có cột `voucher_code`, `loyalty_points_used`, `ticket_status` (hủy/hoàn) hay `admit_actual` theo từng suất chiếu; do đó hệ thống phân loại trung thực 3.149 giao dịch vé 0đ là `NEEDS_REVIEW` và dùng nhãn `"Số vé ghi nhận"` thay cho `"Lượt khách thực tế"`.

---

## 11. Các vấn đề còn tồn tại

1. `tests/test_task_g_ui.py::test_home_page_has_no_json_or_dev_filter` (từ commit trước Task H) fail khi chạy `pytest` độc lập vì `app/main.py` yêu cầu khởi động qua `scripts/run_cinema.py` với `CINEMA_UNIFIED_RESEARCH=1`.
2. Cần bật Chrome remote debugging và đăng nhập tài khoản nghiên cứu để bổ sung ảnh chụp 1440px / 1024px nếu yêu cầu nghiệm thu hình ảnh trực tiếp.
