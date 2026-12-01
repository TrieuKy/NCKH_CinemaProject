# TASK 12 — FINAL SYSTEM VALIDATION & RESEARCH READINESS REPORT

**Dự án:** Hệ thống phân tích hành vi khách hàng và hỗ trợ quyết định vận hành rạp chiếu phim (`TrieuKy/NCKH_CinemaProject`)  
**Baseline Commit:** `a1258675182c3226947f1cb6da59c157fcc1251d` (Task 11.1)  
**Ngày thẩm định:** `2026-12-01`  
**Quyết định nghiệm thu:** **`TASK 12 — READY FOR REVIEW`**  
- `TECHNICAL_READINESS`: **`READY (377/377 pytest PASS; PostgreSQL & Streamlit AppTest đã kiểm chứng)`**  
- `SCIENTIFIC_READINESS`: **`PENDING_HUMAN_ANNOTATION (Task 8 NLP Official Evaluation chưa có Human Ground Truth)`**

---

## 1. Executive Summary

Hệ thống đã được thẩm định toàn diện trên 8 tầng (Repository, PostgreSQL DWH, ETL/Data Quality, KPI Reconciliation, ML Models, DSS Engine, What-If Engine, Streamlit UI & Security).

- **Tính toàn vẹn dữ liệu & KPI:** 100% khớp số liệu giữa `staging` ↔ `fact` ↔ `summary` ↔ Data Mart views (`805,664` vé sạch, `82,579,977,000` VNĐ doanh thu vé sạch, `32,202,975,000` VNĐ doanh thu F&B sạch) qua 3 rạp `CN01`, `CN02`, `CN03` (`2025-10-01` → `2026-09-30`).
- **Khoa học dữ liệu (ML):**
  - **RFM K-Means:** Huấn luyện thuần túy trên 4 đặc trưng `(R, F, M, Tenure)` cho `14,489` hội viên (`0` GUEST), tối ưu `k=3` theo Silhouette (`0.4319`), không rò rỉ `data/latent_labels.csv`.
  - **Forecast:** Tách rõ `is_test=True` (`2026-08-01..2026-09-30`, XGBoost `WAPE=0.1136`) và `is_test=False` (`2026-10-01..2026-10-14`). Tại `2026-12-01`, toàn bộ forecast đã `EXPIRED` và bị chặn sử dụng trong DSS/What-If.
  - **NLP (Task 8):** `NOT YET EVALUABLE` — đang chờ hoàn thành gán nhãn `165` review tiếng Việt từ `ANN_01`/`ANN_02`/`ADJ_01` (`BLOCKED_BY_HUMAN_ANNOTATION`).
- **DSS & What-If:** Mọi khuyến nghị DSS giữ `status='PROPOSED'`, tự động gắn `[DỮ LIỆU QUÁ HẠN]` và `FC-DATA-GAP` khi dữ liệu quá hạn tại `2026-12-01`. What-If tách bạch `Potential Revenue` vs `Capacity-Constrained Revenue` và không tuyên bố quan hệ nhân quả.
- **UI & Bảo mật:** `AppTest` xác nhận cả 6 trang Dashboard (`1..6`) render không lỗi trên PostgreSQL thật; `STAFF` bị chặn ở các trang `MANAGER`; `CINEMA_DEMO_MODE` mặc định tắt (`False`).

---

## 2. System Architecture

Kiến trúc thực tế đang vận hành:

`CSV Sources (data/) → Staging (staging.ticket, staging.fnb) → Star Schema (cinema_dw.fact_*, dim_*) → Summary & Data Mart Views (vw_daily_kpi, vw_showtime_occupancy, vw_fnb_attach, vw_anomaly_showtime) → Analytics/ML (core/rfm.py, core/forecast.py, reviews/nlp.py) → DSS & What-If (core/dss.py, core/what_if.py) → Streamlit UI (app/main.py, app/pages/1..6)`

*(Lưu ý tài liệu cũ: [data_lineage.md](file:///d:/Learning%20HUTECH/Nghiên%20Cứu%20Kho%20Học/CINEMA_PROJECT/docs/data_lineage.md#L160-L163) vẫn ghi nhận Dashboard ở trạng thái "dự kiến Task 9–10", cần hiểu rằng các trang `1..6` hiện đã triển khai đầy đủ).*

---

## 3. Requirement Traceability Matrix (UC01–UC09)

| Use Case (UML) | Mô tả nghiệp vụ | Source File | Database Source | Test Evidence | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **UC01** | Xem KPI vận hành | `app/pages/1_KPI_Dashboard.py`, `app/data_access.py` | `vw_daily_kpi`, `vw_showtime_occupancy` | `test_dashboard_ui.py`, `test_system_integration.py`, `AppTest` | `IMPLEMENTED_AND_TESTED` |
| **UC02** | Xem phân khúc khách hàng | `core/rfm.py`, `app/pages/2_RFM_Segmentation.py` | `rfm_result`, `rfm_cluster_profile`, `model_metrics` | `test_rfm.py`, `test_system_integration.py`, `AppTest` | `IMPLEMENTED_AND_TESTED` |
| **UC03** | Phân tích hành vi combo / F&B | `app/pages/1_KPI_Dashboard.py`, `app/data_access.py` | `vw_fnb_attach`, `fact_fnb`, `dim_product` | `test_dashboard_ui.py`, `test_system_integration.py` | `IMPLEMENTED_AND_TESTED` |
| **UC04** | Xem dự báo vé và doanh thu | `core/forecast.py`, `app/pages/3_Forecasting.py` | `forecast_result`, `model_metrics` | `test_forecast.py`, `test_task10_2_forecast_guards.py`, `AppTest` | `IMPLEMENTED_AND_TESTED` *(chỉ dự báo vé; chưa có dự báo doanh thu riêng)* |
| **UC05** | Xem & xác nhận cảnh báo bất thường | `app/pages/1_KPI_Dashboard.py`, `core/dss.py` | `vw_anomaly_showtime`, `anomaly_alerts` (`0` rows) | `test_dss.py`, `test_dashboard_ui.py` | `PARTIALLY_IMPLEMENTED` *(hiển thị & cảnh báo qua view/DSS đã có; quy trình ghi nhận xác nhận xuống `anomaly_alerts` chưa có UI)* |
| **UC06** | Nhận đề xuất vận hành (DSS) | `core/dss.py`, `app/pages/5_DSS_Dashboard.py` | `vw_*`, `rfm_*`, `forecast_result`, `review_*` | `test_dss.py`, `test_system_integration.py`, `AppTest` | `IMPLEMENTED_AND_TESTED` |
| **UC07** | Chạy mô phỏng What-If | `core/what_if.py`, `app/pages/6_What_If_Analysis.py` | `vw_daily_kpi`, `vw_showtime_occupancy`, `vw_fnb_attach` | `test_what_if.py`, `test_system_integration.py`, `AppTest` | `IMPLEMENTED_AND_TESTED` |
| **UC08** | Nhận báo cáo tự động | — (chưa có scheduler/email/report engine) | `recommendation` (`0` rows) | — | `NOT_IMPLEMENTED` *(ngoài phạm vi Task 12; chỉ có xuất CSV thủ công trên UI)* |
| **UC09** | Theo dõi ETL và log đối soát | `etl/reconcile.py`, `scripts/run_etl.py` | `cinema_dw.etl_log` (`643` rows) | `test_etl_hardening.py`, `test_ingest.py` | `PARTIALLY_IMPLEMENTED` *(có đầy đủ ở tầng ETL/DB; chưa có trang UI riêng cho ETL log)* |

**Bổ sung ngoài UML UC01–UC09:** `app/pages/4_Review_Analytics.py` + `reviews/` (NLP đánh giá Google Maps) đã triển khai và kiểm thử kỹ thuật, nhưng đang chờ Human Annotation (Task 8).

---

## 4. Database & ETL Validation

Kiểm định chỉ đọc trên **PostgreSQL 18.3** (`localhost:5000/cinema_dw`):

| Hạng mục kiểm tra | Kết quả thực tế | Trạng thái |
| :--- | :--- | :--- |
| `staging.ticket` vs `fact_ticket` (rows / qty / amount) | `458,804` rows / `852,878` vé / `87,146,568,650` VNĐ (khớp 100%) | **PASS** |
| `staging.fnb` vs `fact_fnb` (rows / amount) | `355,417` rows / `32,482,932,000` VNĐ (khớp 100%) | **PASS** |
| Khoảng thời gian & độ phủ rạp | `2025-10-01` → `2026-09-30`; đủ 3 rạp `CN01`, `CN02`, `CN03` | **PASS** |
| Trùng khóa (`txn_id`, `fnb_line_id`) | `0` trùng lặp | **PASS** |
| F&B mồ côi (`staging` & `fact`) | `0` dòng | **PASS** |
| Khóa ngoại `NULL` (`fact_ticket`, `fact_fnb`) | `0` dòng | **PASS** |
| Vượt sức chứa khi `is_anomaly = 0` | `0` suất chiếu | **PASS** |

---

## 5. KPI Reconciliation

Đối chiếu liên tầng toàn kỳ (`2025-10-01` → `2026-09-30`):

| Chỉ số | Phân loại | `fact_*` | `vw_daily_kpi` / `vw_*` | `fact_showtime_summary` / `fact_daily_cinema_summary` | Khớp |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `ticket_qty_clean` | Clean (`is_anomaly=0`) | `805,664` | `805,664` | `805,664` (`fact_showtime_summary`) | **100%** |
| `ticket_revenue_clean` | Clean (`is_anomaly=0`) | `82,579,977,000` | `82,579,977,000` | `82,579,977,000` (`fact_showtime_summary`) | **100%** |
| `fnb_revenue_clean` | Clean (`is_anomaly=0`) | `32,202,975,000` | `32,202,975,000` (`vw_daily_kpi` & `vw_fnb_attach`) | — (`fact_daily_cinema_summary` lưu Raw `32,482,932,000`) | **100%** |
| `atp_clean` | Clean | `102,499.28` VNĐ | `102,499.28` VNĐ | — | **100%** |
| `weighted_occupancy` | Clean | `805,664 / 1,391,295` | `0.579075` (`57.91%`) | — | **100%** |
| `attach_rate` | Raw | `229,593 / 458,804` | `0.500416` (`50.04%`) | `229,593 / 458,804` (`fact_daily_cinema_summary`) | **100%** |
| `spp_clean` | Hybrid | `32,202,975,000 / 458,804` | `70,188.96` VNĐ | — | **100%** |

---

## 6. RFM Evaluation

- **Đối tượng & Feature Space:** `14,489` hội viên (`0` GUEST, `is_anomaly=0`), học thuần túy từ `(recency_days, frequency, monetary, tenure)` qua `log1p + StandardScaler`. `data/latent_labels.csv` **không** tham gia huấn luyện.
- **Kết quả trong PostgreSQL (`calculated_at = 2026-11-19`):**
  - `k=3` đạt Silhouette cao nhất `0.4319` (so với `k=4: 0.3369`, `k=5: 0.3624`, `k=6: 0.3582`).
  - Phân bố 3 cụm: `VIP` (`3,013` — `20.8%`), `Trung thành` (`9,622` — `66.4%`), `Có nguy cơ rời bỏ` (`1,854` — `12.8%`).
- **Giới hạn:** Phân cụm `k=3` khác 6 nhóm nghiệp vụ kỳ vọng (đã được DSS cảnh báo qua rule `RFM-K-MISMATCH`). Chưa có thử nghiệm A/B ngoài thực tế để chứng minh giá trị kinh doanh của chiến dịch giữ chân.

---

## 7. Forecast Evaluation

- **Phân chia thời gian:** Train `<= 2026-07-31`, Test `2026-08-01..2026-09-30` (`is_test=True`, `429` dòng/mô hình cho `3` rạp), Future `2026-10-01..2026-10-14` (`is_test=False`, `126` dòng XGBoost, `3` rạp).
- **Metrics trên Test (`model_metrics`, `evaluated_at = 2026-11-25`):**
  - `baseline`: `WAPE=0.1969`, `MAE=61.31`, `RMSE=101.95`
  - `prophet`: `WAPE=0.1394`, `MAE=43.41`, `RMSE=73.98`
  - `xgboost`: `WAPE=0.1136`, `MAE=35.37`, `RMSE=50.55`, `Bias=+5.01`
- **Freshness & Guards:** Tại `2026-12-01`, toàn bộ dự báo đều `EXPIRED` (`target_date <= 2026-10-14 < 2026-12-01`). Giao diện & DSS chặn đánh dấu Operational Ready. Khoảng dự báo là heuristic, không tuyên bố calibrated prediction intervals.

---

## 8. NLP Evaluation Status (Task 8)

- **Trạng thái chính thức:** **`NOT YET EVALUABLE`** (`BLOCKED_BY_HUMAN_ANNOTATION`).
- **Dữ liệu trong DB:** `review_raw` có `210` review (`165` có văn bản), **chỉ phủ duy nhất `CN01` (CGV Landmark 81)**; `CN02` và `CN03` chưa có dữ liệu review.
- **Công cụ gán nhãn:** Đã xuất `data/review_annotation_ann01.csv`, `data/review_annotation_ann02.csv`, `data/review_ground_truth_template.csv` (`165` dòng, `PENDING`), không rò rỉ rating/model predictions.
- **Tuyệt đối không công bố F1 / Accuracy / Cohen's Kappa chính thức** cho tới khi hoàn thành gán nhãn người.

---

## 9. DSS Validation

Kiểm chứng trực tiếp `core.dss.run_dss()` trên PostgreSQL:
- **Operational Mode (`reference_date=2026-12-01`):** Sinh `13` quyết định, toàn bộ có `status='PROPOSED'`. Rule `FC-DATA-GAP` kích hoạt cho cả 3 rạp (`CN01`, `CN02`, `CN03`) vì dự báo đã hết hạn; các rule RFM và Review tự động gắn tiền tố `[DỮ LIỆU QUÁ HẠN]`.
- **Historical Audit Mode (`reference_date=2026-09-30`):** Sinh `13` quyết định có tiền tố `[LỊCH SỬ / AUDIT]`, `status='PROPOSED'`, kích hoạt `FC-DEMAND-SURGE` cho kỳ `2026-10-01..2026-10-14`.
- Không tự thực thi hành động; mỗi `Decision` có đủ `evidence`, `explanation`, `limitations`.

---

## 10. What-If Validation

Kiểm chứng `core.what_if` trên baseline `2025-10-01..2026-09-30` (tất cả rạp, `fingerprint=e6f26bc16ab95950`):
- **Scenario A (+10% giá vé):** `Scenario ATP = 112,749.20`, `Scenario Ticket Rev = 90,837,974,700` VNĐ (`+10%`), `validation_status='VALID'`.
- **Scenario B (+100% lượng vé):** `Potential Ticket Qty = 1,611,328` > `Aggregate Capacity Upper Bound = 1,391,295` → `validation_status='CAPACITY_EXCEEDED'`, tách `unmet_demand_tickets = 220,033` và giới hạn `capacity_constrained_revenue` theo `1,391,295` ghế.
- **Scenario C (60% Attach Rate):** `validation_status='VALID'`, tính trên `avg_fnb_revenue_per_fnb_txn` (Hybrid).
- Không dùng forecast hết hạn, không ước lượng độ co giãn cầu, không tính profit/ROI giả.

---

## 11. Streamlit/UI Validation

Kiểm thử bằng `Streamlit AppTest` trên PostgreSQL thật (stub `st.page_link` cho chạy độc lập từng trang):
- Toàn bộ 6 trang (`1_KPI_Dashboard.py` .. `6_What_If_Analysis.py`) render với `exc=0`, `errors=0` dưới vai trò `MANAGER`.
- Trang `4_Review_Analytics.py` render với `exc=0`, `errors=0` dưới vai trò `STAFF` (`CN01`).
- **Giới hạn kiểm thử UI:** Chưa thực hiện kiểm thử tương tác trực quan trên trình duyệt Chrome (Playwright/Selenium); toàn bộ bằng chứng UI dựa trên `Streamlit AppTest` và unit tests.

---

## 12. Authentication & Security Review

- `CINEMA_DEMO_MODE` mặc định tắt (`is_demo_mode_enabled() == False`). Không hardcode mật khẩu trong source code.
- `app/pages/1, 2, 3, 5, 6` đều có `check_permission(required_role="MANAGER", auto_stop=True)` — `AppTest` xác nhận `STAFF` bị chặn ngay lập tức.
- `enforce_cinema_scope()` hoạt động theo nguyên tắc fail-closed: `STAFF` không thể truy vấn rạp khác hoặc thiếu `cinema_key`.
- Toàn bộ SQL trong `app/data_access.py` dùng `sqlalchemy.text()` với bound parameters, không có SQL injection qua bộ lọc.
- **Lưu ý vận hành DB:** Bảng `cinema_dw.app_user` hiện chỉ có 1 tài khoản `test_user` (`role=STAFF`, `cinema_key=NULL`); trước khi demo thực tế cần seed tài khoản `MANAGER` và `STAFF` có `cinema_key` hợp lệ qua `etl/create_user.py`.

---

## 13. Performance & Reliability

Đo trực tiếp trên máy local (`Windows`, `Python 3.14`, `PostgreSQL 18.3` port `5000`, `805,664` vé sạch):

| Trang Streamlit (`MANAGER`) | Cold Run (s) | Warm Rerun (s) | Hệ số tăng tốc |
| :--- | :---: | :---: | :---: |
| `1_KPI_Dashboard.py` | `4.41s` | `0.68s` | `6.5x` |
| `2_RFM_Segmentation.py` | `0.26s` | `0.15s` | `1.7x` |
| `3_Forecasting.py` | `0.38s` | `0.30s` | `1.3x` |
| `4_Review_Analytics.py` | `0.40s` | `0.29s` | `1.4x` |
| `5_DSS_Dashboard.py` | `6.37s` | `0.20s` | `31.8x` |
| `6_What_If_Analysis.py` | `1.73s` | `0.07s` | `24.7x` |

Không có huấn luyện ML hay ghi `fact_*` trong quá trình render Dashboard.

---

## 14. Known Limitations

1. **Dữ liệu giao dịch mô phỏng:** Toàn bộ `fact_ticket`/`fact_fnb` là mock data (`SEED=42`, `2025-10-01..2026-09-30`).
2. **Độ phủ Review:** Chỉ có `210` review (`165` có văn bản) tại `CN01`; chưa có dữ liệu cho `CN02`, `CN03`.
3. **NLP Official Metrics:** Chưa có Human Ground Truth nên chưa có Precision/Recall/F1 chính thức.
4. **UC05 & UC08 & UC09:** `anomaly_alerts` (`0` rows) và `recommendation` (`0` rows) chưa có luồng ghi nhận xác nhận từ UI; UC08 (báo cáo tự động) chưa triển khai; UC09 chưa có UI riêng cho `etl_log`.
5. **What-If & Forecast:** What-If là mô phỏng số học có điều kiện (không mô hình hóa độ co giãn giá); Forecast đã `EXPIRED` tại `2026-12-01`.

---

## 15. Open Issues & Blockers

- **Scientific Blocker (Task 8):** `BLOCKED_BY_HUMAN_ANNOTATION` — cần `ANN_01`, `ANN_02`, `ADJ_01` hoàn thành gán nhãn `165` review trong `data/review_annotation_ann01.csv` & `ann02.csv`.
- **Operational Setup Note:** `cinema_dw.app_user` hiện chỉ có `test_user` (`STAFF`, `cinema_key=NULL`); cần tạo user `MANAGER` và `STAFF` hợp lệ khi triển khai demo.
- **Uncommitted Task 8 Working Tree:** `scripts/eval_reviews_nlp.py`, `tests/test_eval_reviews_nlp.py`, `docs/task8_nlp_evaluation_report.md` đang ở working tree chưa commit của Task 8 — được giữ nguyên vẹn, không gộp vào commit Task 12.

---

## 16. Acceptance Evidence

- Toàn bộ suite kiểm thử trước bổ sung Task 12: **`367 passed, 18 warnings`** (`python -m pytest -q`).
- Bộ kiểm thử tích hợp Task 12 (`tests/test_system_integration.py`): kiểm chứng trực tiếp PostgreSQL DWH, KPI reconciliation, RFM/Forecast boundaries, DSS operational guards, What-If capacity bounds, và Auth/RBAC.

---

## 17. Final Readiness Assessment

- **`TECHNICAL_READINESS`: READY** — Kiến trúc, ETL, Data Warehouse, KPI, ML pipelines, DSS, What-If và Streamlit Dashboard hoạt động ổn định, nhất quán và được kiểm thử tự động trên PostgreSQL thật.
- **`SCIENTIFIC_READINESS`: PENDING HUMAN ANNOTATION (Task 8)** — Không công bố chỉ số đánh giá NLP chính thức cho đến khi có Gold Standard do con người gán nhãn.
- **Kết luận Task 12:** **`TASK 12 — READY FOR REVIEW`**.
