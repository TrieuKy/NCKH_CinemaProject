# TASK G.9 — FINAL ACCEPTANCE REPORT

**Date:** 2026-12-07  
**Repository:** `TrieuKy/NCKH_CinemaProject` (`main`)  
**Verified Remote Head SHA:** `8bcc00ebf0a1c3810dc99006975b219705ad4c36`  
**Overall Acceptance Verdict:** **PASS WITH LIMITATIONS** (All backend, DB, pytest, and Git sync checks passed; live Chrome browser screenshot capture and live billable Apify actor execution remain `NOT VERIFIED`).

---

## 1. Git Synchronization & Commit History

Local `main` was 8 commits ahead of `origin/main` (`40609b35ec4c0c83cd850fe090afd8a008aee0b5`). After verifying a clean working tree, checking `git diff --stat`, and scanning for secrets/credentials (only a `monkeypatch.setenv("APIFY_TOKEN", "apify_api_fake_token")` test fixture was present), `main` was fast-forward pushed to `origin/main`:

- `f9d651c` — `feat(daily-report): add daily_manager_report table, validation, form, and tests (G.2)`
- `0b385b2` — `feat(kpi): integrate daily_manager_report with anti-duplication and SQL period aggregation (G.3)`
- `c20be82` — `feat(forecast): add continuous daily-admissions 14-day forecast pipeline and UI guard (G.4)`
- `6dd3c69` — `fix(reviews): fix Apify ActorClient.call run_timeout signature for apify-client 3.6.0 (G.5)`
- `58ee20b` — `feat(dss): structure recommendations around 4 manager questions and prioritize top 5 (G.6)`
- `a33e574` — `feat(ui): redesign manager home cockpit and simplify KPI charts with 30d default & period aggregation (G.7)`
- `ca2a86c` — `test(ui): add Task G AppTest acceptance checks for Home, Daily Report, KPI, and DSS (G.8)`
- `8bcc00e` — `fix(ui): use HTML strong instead of markdown inside notice() in Forecasting page`

Post-push verification confirmed `HEAD` == `origin/main` == `8bcc00ebf0a1c3810dc99006975b219705ad4c36`.

---

## 2. Database Connectivity & Regression Test Suite

- **PostgreSQL (`cinema_dw`, port `5000`):** Connected cleanly; `daily_manager_report` and `daily_manager_report_history` exist (currently `0` rows). `dim_cinema` contains `CN01` (CGV Landmark 81), `CN02` (CGV Vincom Đồng Khởi), `CN03` (CGV Pearl Plaza).
- **Full Pytest Suite:**
  ```powershell
  .\.venv\Scripts\python.exe -m pytest -q
  ```
  Result: **`424 passed, 1653 warnings in 169.61s (0:02:49)`** — exact match with the Task G baseline, zero regressions.

---

## 3. Daily Manager Reports Verification

- **Files inspected:** `sql/08_daily_manager_report.sql`, `sql/08_daily_manager_report_rollback.sql`, `core/daily_report.py`, `app/pages/8_Bao_cao_cuoi_ngay.py`.
- **3-Day Illustrative Calculation (`aggregate_daily_reports` with `THOUSAND_VND` normalization):**
  - Inputs: `01/12` (596, 398, 57306, 18733, 6879, 216), `02/12` (815, 1029, 123189, 35727, 7385, 435), `03/12` (599, 691, 90340, 24625, 7325, 319).
  - Verified aggregate results:
    - **Occupancy:** `9.81%`
    - **SR:** `45.8%`
    - **ATP:** `127.9` k VND (`127,873.0` VND)
    - **SPP:** `37.3` k VND (`37,339.5` VND)
    - **ASP:** `81.5` k VND (`81,530.9` VND)
- **Isolated DB Lifecycle & RBAC Check (cleaned up afterward):**
  - `STAFF` role rejected by both `validate_daily_report_input` and `save_daily_report` (`PermissionError`).
  - `MANAGER` save succeeded (`SAVED`, revision `1`, `bo_net = 57306000` VND).
  - Duplicate save without `confirm_overwrite=True` raised `DuplicateReportError`.
  - Overwrite with `confirm_overwrite=True` and `change_reason` succeeded (`UPDATED`, revision `2`).
  - `get_daily_report_history` recorded both `INSERT` and `UPDATE` with `change_reason`.
  - Test row deleted; `daily_manager_report` and `daily_manager_report_history` confirmed back at `0` rows.

---

## 4. KPI Reconciliation Verification

- Tested `load_daily_kpi` across `DW_ONLY`, `MANAGER_ONLY`, and `COMBINED` modes on an existing DW date (`2026-09-30`, `cinema_key=1`, DW baseline `691` tickets) with an isolated manager report (`admit_actual=450`, `bo_net=50000` k VND) and cache invalidation (`load_daily_kpi.clear()`, `load_kpi_summary.clear()`):
  - `DW_ONLY`: 1 row (`data_source='DW_TRANSACTION'`).
  - `MANAGER_ONLY`: 1 row (`data_source='MANAGER_REPORT'`).
  - `COMBINED`: 1 row (`data_source='MANAGER_REPORT'`, `has_dw_overlap=True`, no double-counting; `capacity=1000`, `concession_transactions=200` preserved).
- Test row deleted and caches cleared after verification.

---

## 5. Continuous Forecasting Verification

- **Real DB (Insufficient-Data Path):** `load_daily_manager_admissions(eng, 1)` + `check_daily_admissions_readiness` returned `INSUFFICIENT_DATA` (`0/28` days), and `update_daily_admissions_forecast` exited cleanly without fabricating predictions.
- **Simulated 30-Day Path (`2026-11-07` to `2026-12-06`):** `check_daily_admissions_readiness` returned `READY` (`30/28` days), and `_train_and_rollout_daily_admissions` produced a 14-day forecast (`2026-12-07` to `2026-12-20`) with validation metrics (`wape=0.0249`, `rmse=14.14`, `mape=0.0253`).
- **Historical Research Pipeline Preserved:** `cinema_dw.forecast_result` retains `1,413` rows (`2026-08-01` to `2026-10-14`) and `cinema_dw.model_metrics` retains `4` distinct models.

---

## 6. Google Maps Integration Verification

- **Installed Package & Signature:** `apify-client 3.6.0` verified; `ApifyClient.actor().call` accepts `run_timeout: timedelta | None` (no `timeout_secs`).
- **Code Inspection (`reviews/crawler.py`, `reviews/sync.py`):**
  - `_call_actor_compat` inspects `actor_client.call` signature and passes `run_timeout=timedelta(seconds=...)`.
  - `verify_place_identity` enforces `"cgv"` + `expected_keywords`.
  - `sanitize_error_message` masks `APIFY_TOKEN` and bearer/token patterns.
  - `check_sync_readiness` validates `is_active`, `google_place_id`, and `APIFY_TOKEN` presence without exposing the token.
- **Live Provider Status:** **`NOT VERIFIED`** (no billable Apify Actor run was executed).

---

## 7. Home, KPI & DSS Evidence Audit

- **Home (`app/main.py`):** No `st.json` calls; displays daily report status, forecast readiness (`forecast_valid`, `forecast_status_label`), and `st.page_link` shortcuts to `pages/8_Bao_cao_cuoi_ngay.py` and `pages/3_Forecasting.py`.
- **KPI (`app/pages/1_KPI_Dashboard.py`):** Defaults to `"30 ngày mới nhất có dữ liệu"`, uses `load_kpi_by_period` for period aggregation, and exposes `source_mode` selector.
- **DSS (`app/pages/5_DSS_Dashboard.py` & PostgreSQL):**
  - Recommendations render the 4 manager sections (`1. Điều gì đã xảy ra?`, `2. Bằng chứng cụ thể:`, `3. Vì sao cần chú ý & nguyên nhân cần kiểm tra?`, `4. Việc nên làm:`).
  - **CN01 Anomaly Audit (`2,150 / 4,464` showtimes = `48.16%`, `2025-10-01` to `2026-09-30`):** Derived from `cinema_dw.vw_anomaly_showtime`, which flags a showtime (`is_anomaly_showtime = True`) whenever `MAX(fact_ticket.is_anomaly) = 1` (any single anomalous ticket in the showtime). Across `fact_ticket`, anomalies consist of `price_zero` (3,149 txns), `revenue_mismatch` (3,020 txns), and `qty_spike` (703 txns) vs `451,932` normal txns.
  - **Research/Mock Data Framing:** `cinema_dw.fact_showtime_summary` contains `11,378` `MOCK` rows and `1` `MANUAL` row. Therefore, all historical DW-based DSS findings reflect **research/simulated data**, not confirmed real-world CGV POS incidents.
  - **Annotation Status:** `ANN_01` reproducibility and `ANN_02` `INDEPENDENCE_UNVERIFIED` status remain preserved.

---

## 8. Browser Screenshot Acceptance Status

- **Status:** **`NOT VERIFIED`** (Blocked on local Chrome remote debugging).
- **Details:** Port `8501` is listening locally, but the `browser` subagent could not attach to Chrome via `chrome_devtools` MCP (`Could not find DevToolsActivePort for chrome at C:\Users\Admin\AppData\Local\Google\Chrome\User Data\DevToolsActivePort`).
- **To complete Section 7:** Ensure Chrome is running with remote debugging enabled (`chrome://inspect/#remote-debugging`), then re-run the browser verification pass to capture the 1440px/1024px screenshots into `docs/screenshots/task_g/`.
