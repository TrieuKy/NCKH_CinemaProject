# STAGE E — FULL-SYSTEM UI/UX & FUNCTIONAL ACCEPTANCE REPORT

## 1. Testing Environment & Version
- **OS / Runtime:** Windows, Python 3.14.6, Streamlit 1.58.0, Plotly 6.8.0, pytest 9.1.1
- **Database:** PostgreSQL `cinema_dw` (read-only DAL via `app/data_access.py`)
- **Browser Verification:** Independent headless Google Chrome (`--headless=new`, CDP) at `1440×900` (Desktop), `1280×800` (Laptop), and `1024×768` (Narrow) on `http://localhost:8501`
- **Automated Regression Suite:** `py -m pytest -q` (run after final Stage E edits)

---

## 2. Verified Screenshots (Real Streamlit Application)
All screenshots were captured directly from the running Streamlit application at `http://localhost:8501` (not from the Figma Make prototype):
- `01_login_1440.png` — Login screen (`1440×900`)
- `02_manager_home_1440.png` — `MANAGER` Home & filter bar (`1440×900`)
- `03_kpi_dashboard_1440.png` — Module 1: KPI Dashboard (`1440×900`)
- `04_rfm_segmentation_1440.png` — Module 2: RFM Segmentation (`1440×900`)
- `05_forecasting_1440.png` — Module 3: Forecasting (`1440×900`)
- `06_review_analytics_1440.png` — Module 4: Review Analytics (`1440×900`)
- `07_dss_dashboard_1440.png` — Module 5: DSS Recommendations (`1440×900`)
- `08_what_if_1440.png` — Module 6: What-If Analysis (`1440×900`)
- `09_nlp_upload_validation_1440.png` — Module 7: `ANN_01` CSV Upload & Validation (`1440×900`)
- `10_nlp_overview_1440.png` — Module 7: NLP Overview (`1440×900`)
- `11_nlp_sentiment_cm_1440.png` — Module 7: Sentiment & Confusion Matrix (`1440×900`)
- `12_nlp_topics_1440.png` — Module 7: Topic Classification (`1440×900`)
- `13_nlp_error_explorer_1440.png` — Module 7: Error Explorer (`1440×900`)
- `14_nlp_overview_1280.png` — Laptop viewport (`1280×800`)
- `15_nlp_overview_1024.png` — Narrow viewport (`1024×768`)

*(Stored in conversation artifact folder `screenshots/`.)*

---

## 3. Seven-Module Acceptance Matrix

| # | Module | Page | Status | Evidence & Notes |
|---|---|---|---|---|
| 1 | KPI Dashboard | `app/pages/1_KPI_Dashboard.py` | **PASS** | PostgreSQL KPIs, date/cinema filters, coverage, occupancy, F&B attach rate, anomaly summary, `03_kpi_dashboard_1440.png`, `tests/test_dashboard_ui.py` |
| 2 | RFM Segmentation | `app/pages/2_RFM_Segmentation.py` | **PASS** | `k=3` K-Means clusters, `last_member_txn_date` vs `calculated_at` distinction, 6 reference segments separated, `04_rfm_segmentation_1440.png`, `tests/test_rfm.py` |
| 3 | Forecasting | `app/pages/3_Forecasting.py` | **PASS** | Historical vs forecast separation, `EXPIRED` / `FC-DATA-GAP` / `VALID` / `PARTIAL` / `STALE_SOURCE` / `SOURCE_UNVERIFIED` guards, `05_forecasting_1440.png`, `tests/test_task10_2_forecast_guards.py` |
| 4 | Review Analytics | `app/pages/4_Review_Analytics.py` | **PASS** | `CN01` (210 reviews) vs `CN02`/`CN03` (`NO DATA`), corrected `ANN_01` warning (`165/165`, `0.7091`, `0.6239`, `0.6228`, `PRELIMINARY_EVALUATION`, `is_official_result = False`), `MANAGER`-only link to NLP Eval, `06_review_analytics_1440.png` |
| 5 | NLP Model Evaluation | `app/pages/7_NLP_Model_Evaluation.py` | **PASS** | 6-col CSV upload, validation, `ANN_01` eval (`165/165`, `0.7091`, `0.6239`, `0.6228`, `48` errors), 6 tabs, Confusion Matrix, Topic metrics, Error Explorer, safe CSV/JSON export, `09`–`15` screenshots, `tests/test_nlp_evaluation_ui.py` |
| 6 | DSS Recommendations | `app/pages/5_DSS_Dashboard.py` | **PASS** | `core.dss.run_dss()`, `status=PROPOSED` read-only, `evidence` & `limitations`, severity/category charts, `07_dss_dashboard_1440.png`, `tests/test_dss.py` |
| 7 | What-If Analysis | `app/pages/6_What_If_Analysis.py` | **PASS** | PostgreSQL baseline, verified `core.what_if` formulas & capacity constraints, baseline vs scenario separation, `08_what_if_1440.png`, `tests/test_what_if.py` |

---

## 4. Business Correctness, Role/Access & Security Checks
- **`ANN_01` Evaluation Engine (`scripts/eval_reviews_nlp.py`):**
  - `165 / 165` valid `DONE` reviews, Sentiment Accuracy `0.7091`, Sentiment Macro-F1 `0.6239`, Topic Micro-F1 `0.6228`, `48` sentiment errors, `PRELIMINARY_EVALUATION`, `is_official_result = False`.
  - Row-level Error Explorer uses `compute_row_level_predictions()`, sharing the exact same prediction & heuristic logic as `_compute_nlp_metrics()`.
- **Authorization & Isolation:**
  - `MANAGER` accesses all 7 modules.
  - `STAFF` is restricted to `4_Review_Analytics.py` (assigned `cinema_key`) and denied server-side on `7_NLP_Model_Evaluation.py` (`check_permission(required_role="MANAGER", auto_stop=True)` verified in `test_staff_denied_on_nlp_evaluation_page`).
- **Security & Safe Rendering:**
  - HTML escaping via `html.escape()` on filenames, validation errors, badges, and KPI delta text.
  - Review text rendered via `st.text()` in the detail viewer (immune to HTML/Markdown injection).
  - CSV exports sanitized via `dataframe_to_safe_csv()` against CSV formula injection.
  - Uploaded CSVs evaluated via `tempfile` with `unlink(missing_ok=True)` and never stored in Git-tracked directories.
  - Unverified cinema scope (`"Chưa xác minh (schema 6 cột không có cinema_key)"`) displayed for uploaded CSVs.

---

## 5. Visual Fidelity & Figma-vs-Streamlit Differences
- **Aligned Elements:** Blue `#2563EB` primary accent, `#F7F9FC` canvas, `#FFFFFF` bordered cards (`rounded-xl`), `Inter` typography, clean icon-free sidebar and KPI cards, breadcrumb + eyebrow + hero title, horizontal underline tabs, and soft-tinted status banners.
- **Intentional Streamlit-Native Differences:**
  1. Interactive Plotly charts replace Figma's static SVG/CSS mock bars and conic-gradient donut.
  2. Native `st.dataframe` + `Review ID` `st.selectbox` + `st.expander` replace Figma's custom HTML table with inline slide-over drawer.
  3. Prototype-only `"Chuyển vai trò"` switcher and unsupported DSS confirmation persistence remain excluded for authentication and read-only integrity.

---

## 6. Known Limitations & Defect Summary
- **Open Critical / High / Medium Defects:** **0** (all visual defects caught during screenshot inspection — `kpi_card` HTML indentation, Plotly `undefined` titles, duplicate Streamlit auto-sidebar navigation, and AI-style decorative UI icons — were fixed and re-verified).
- **Known Scientific / Functional Limitations:**
  - `ANN_01` is a single-annotator preliminary evaluation (`PRELIMINARY_EVALUATION`, `is_official_result = False`); dual-annotator Gold Standard & Cohen's Kappa remain pending.
  - Review ground truth and operational reviews currently cover `CN01` only (`CN02`/`CN03` = `NO DATA`).
  - Browser reload (`F5` / direct URL entry) creates a fresh Streamlit session requiring login (standard Streamlit `session_state` behavior).

---

## 7. Final Acceptance Recommendation
**RECOMMENDATION: ACCEPT (STAGE E — READY FOR FINAL SYSTEM ACCEPTANCE)**

All 7 modules are functionally verified, scientifically accurate, secured with server-side `MANAGER`/`STAFF` access control, visually aligned with the Figma Make design across `1440px`/`1280px`/`1024px` viewports, and backed by passing regression tests and real Streamlit screenshots.
