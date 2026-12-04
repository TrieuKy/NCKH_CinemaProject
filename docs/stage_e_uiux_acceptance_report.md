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

---

## 8. Task E.1 — Final UI/UX Defect Remediation & Visual Acceptance

### 8.1 Defects Identified & Remediated

| ID | Priority | Defect | Root Cause | Remediation |
|---|---|---|---|---|
| **E.1.1** | P2 | Literal Markdown (`**65 ngày**`, `**k=3**`, `` `active_days` ``, etc.) rendered inside HTML notice banners on KPI, RFM, Forecasting, Review Analytics, DSS, and What-If pages. | `notice()` in `app/ui/components.py` wraps content in `<div class="notice-box ...">` via `st.markdown(..., unsafe_allow_html=True)`; CommonMark does not parse Markdown inside raw HTML blocks. | Converted all `notice()` callers across `app/main.py` and `app/pages/1..6` to explicit safe HTML (`<strong>`, `<code>`, `<br>`) with `html.escape()` on all dynamic values, and added `.notice-box code/p/ul` CSS rules in `app/ui/theme.py`. |
| **E.1.2** | P2 | NLP Overview displayed `Người gán nhãn: N/A` even when `annotator_id` was present in the evaluated CSV. | `inspect_annotation_file()` in `scripts/eval_reviews_nlp.py` did not populate `annotator_ids` in `quality_report`. | Updated `inspect_annotation_file()` to collect sorted distinct `annotator_id` values from valid `DONE` rows only (excluding `PENDING` and invalid rows), added `"annotator_ids": []` to `_empty_quality_report()`, and updated `7_NLP_Model_Evaluation.py` to read `annotator_ids` (with fallback to `adjudicator_ids` for Gold Standard). |
| **E.1.3** | P1 | Prior STAFF screenshots only captured unauthenticated state. | Direct URL navigation in Streamlit resets WebSocket `session_state`. | Captured authenticated `STAFF` (`cinema_key=1`, `CN01`) on `4_Review_Analytics.py` (`16_staff_review_analytics_1440.png`) showing `STAFF - CN01` scope, `CN01` (210 reviews) only, no `CN02`/`CN03` leakage, and sidebar hiding all `MANAGER`-only modules. Direct URL `/NLP_Model_Evaluation` (`17_staff_access_denied_1440.png`) triggers fail-closed unauthenticated guard; server-side `check_permission(required_role="MANAGER", auto_stop=True)` denial for authenticated `STAFF` is verified by `AppTest` (`test_staff_denied_on_nlp_evaluation_page`). |
| **E.1.4** | P2 | `14_nlp_overview_1280.png` and `15_nlp_overview_1024.png` previously showed the wrong tab; tab bar behavior at `1024px` needed verification. | Previous capture did not switch back to `Tổng quan` before resizing. | Re-captured actual `Tổng quan` tab at `1280×800` (`14_nlp_overview_1280.png`) and `1024×768` (`15_nlp_overview_1024.png`). At `1024px`, `docScrollW == winW == 1024` (zero page-level horizontal overflow); Streamlit's native horizontal tab scroller (`>`) keeps all 6 tabs reachable. |
| **E.1.5** | P2 | Prior screenshots only captured top-of-page viewports. | Viewport-only screenshots omitted lower charts, tables, and methodology tabs. | Captured full-page screenshots (`captureBeyondViewport=True`) for all 7 modules and all 6 NLP tabs in artifact folder `screenshots/`. |

### 8.2 Verified E.1 Screenshot Inventory (`screenshots/` in Conversation Artifact Directory)
- `02_manager_home_1440.png` — `MANAGER` Home & Quick Access (`1440×900`)
- `03_kpi_dashboard_full_1440.png` — KPI Dashboard full page (`1440×3587`)
- `04_rfm_segmentation_full_1440.png` — RFM Segmentation full page (`1440×3043`)
- `05_forecasting_full_1440.png` — Forecasting full page (`1440×3917`)
- `06_review_analytics_full_1440.png` — Review Analytics full page (`1440×3546`)
- `07_dss_dashboard_full_1440.png` — DSS Recommendations full page (`1440×3378`)
- `08_what_if_full_1440.png` — What-If Analysis full page (`1440×2656`)
- `09_nlp_upload_validation_1440.png` — NLP Upload & Validation (`ANN_01`, `1440×1953`)
- `10_nlp_overview_1440.png` — NLP Overview (`ANN_01`, `1440×1595`)
- `11_nlp_sentiment_cm_1440.png` — NLP Sentiment & Confusion Matrix (`1440×1427`)
- `12_nlp_topics_1440.png` — NLP Topic Classification (`1440×1548`)
- `13_nlp_error_explorer_1440.png` — NLP Error Explorer (`1440×2164`)
- `13b_nlp_methodology_1440.png` — NLP Methodology (`1440×1509`)
- `14_nlp_overview_1280.png` — NLP Overview at `1280×800`
- `15_nlp_overview_1024.png` — NLP Overview at `1024×768`
- `16_staff_review_analytics_1440.png` — Authenticated `STAFF` (`CN01`) on Review Analytics (`1440×3477`)
- `17_staff_access_denied_1440.png` — Direct URL `/NLP_Model_Evaluation` fail-closed guard (`1440×900`)

### 8.3 Scientific & Regression Integrity (Verified Post-E.1)
- `ANN_01` (`data/review_annotation_ann01.csv`): `165/165` valid `DONE` reviews, `annotator_ids = ['ANN_01']`, Sentiment Accuracy `0.7091`, Macro-F1 `0.6239`, Weighted-F1 `0.7176`, Topic Micro-F1 `0.6228`, Macro-F1 `0.5471`, `48` sentiment errors, `PRELIMINARY_EVALUATION`, `is_official_result = False`.
- New regression tests added in `tests/test_eval_reviews_nlp.py` and `tests/test_nlp_evaluation_ui.py` covering `annotator_ids` extraction, `ANN_01` metric preservation, custom annotator UI rendering, and AST + `AppTest` verification of zero raw Markdown in `notice()` banners.
- **E.1 Acceptance Recommendation:** **PASS WITH LIMITATIONS** (all E.1 UI/metadata/screenshot defects resolved; remaining limitations are scientific — single-annotator `ANN_01` preliminary status without Gold Standard/Cohen's Kappa, `CN01`-only review coverage, and Streamlit's session-reset behavior on direct URL entry).
