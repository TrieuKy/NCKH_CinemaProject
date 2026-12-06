# TASK F — INDEPENDENT FINAL ACCEPTANCE REPORT (PHASES F.7 & F.8)

**Project:** Cinema Analytics & Decision Support System (`TrieuKy/NCKH_CinemaProject`)  
**Branch:** `main`  
**Audit Date:** 2026-12-06  
**Environment:** Windows, `.venv` (Python 3.14.6), PostgreSQL `cinema_dw` (`localhost:5000`), Streamlit (`localhost:8501`)  

---

## 1. Phase F.8 Corrections Summary

| Area | Defect / Requirement | Resolution | Status |
|---|---|---|---|
| **Crawler Contract A** | `sync.py` called `fetch_reviews_apify(google_place_id=..., expected_keywords=..., limit=...)` | Fixed to `fetch_reviews_apify(cinema_config=cfg, max_reviews=bounded_limit, apify_client=apify_client)` | `PASS` |
| **Crawler Contract B** | `sync.py` read `rows` and `run_id` instead of `reviews` and `apify_run_id` | Fixed to read `reviews`, `apify_run_id`, `dataset_id`, `actor_name`, `status` | `PASS` |
| **Ingest Contract C** | `sync.py` passed unsupported `message=` to `reviews.ingest.ingest()` | Removed unsupported `message=` argument; aligned with `scripts/fetch_reviews.py` | `PASS` |
| **Token Security** | `logger.exception()` ran before token redaction in `sync_cinema_reviews()` | Added `sanitize_error_message()` and switched to `logger.error()` *after* redaction (`caplog`-verified) | `PASS` |
| **`nan` Display Fix** | `04/10/2026` 5-star review rendered literal `"nan"` | Added `normalize_review_text()` + `"Khách hàng chỉ chấm sao, không viết nhận xét."` fallback across UI, filters, and CSV export | `PASS` |
| **Source Link Accuracy** | Cinema-level `maps_url` was labeled `"Mở trên Google Maps"` | Added `build_safe_review_source_link()` using `"Xem rạp trên Google Maps ↗"` for cinema URLs and `"Xem đánh giá gốc ↗"` only for genuine review-level URLs | `PASS` |
| **Sync Consistency** | `PARTIAL` vs `OK` vs `ERROR`, `attempted_at` vs `synced_at`, `last_sync_at` | Separated `attempted_at`/`synced_at`, added `PARTIAL` status, filtered `last_sync_at` to `OK:%`, documented in-process `_SYNC_LOCK` scope | `PASS` |
| **Live Apify Call** | Billable Apify Actor execution | Intentionally not executed without billing authorization (simulated `FakeApifyClient` used at network boundary) | `NOT VERIFIED` |

---

## 2. Phase-by-Phase Functional & Scientific Audit

| Phase | Scope | Status | Key Evidence |
|---|---|---|---|
| **F.1** | Manager-first UX | `PASS` | Business dashboards use clear Vietnamese business labels, compact `ⓘ` popovers, and concise action-oriented summaries. |
| **F.2** | Customer Review Hub | `PASS` | `app/pages/4_Review_Analytics.py` implements 3 tabs (`Đánh giá gốc`, `Tổng hợp ý kiến`, `Việc nên làm`), normalized missing text, accurate source link labels, and safe exports. |
| **F.3 & F.8** | Google Maps Sync (Code, Contracts & Guards) | `PASS` | `sync_cinema_reviews()` -> `fetch_reviews_apify()` -> `ingest()` -> `process_unanalyzed()` verified end-to-end against PostgreSQL using `FakeApifyClient` at the network boundary. |
| **F.3 & F.8** | Google Maps Sync (Live Apify Call) | `NOT VERIFIED` | No live billable Apify Actor call was authorized or executed. |
| **F.4** | Behavioral What-If | `PASS` | `simulate_behavioral_scenario()` preserves behavioral cross-effects, elasticity, capacity guards, and baseline separation. |
| **F.5** | ANN_02 Controlled Integration | `PASS` | `165` aligned records, `24` sentiment disagreements, `87` topic disagreements, `99` unique disagreement cases, `stt=76` Gigamall anomaly, `INDEPENDENCE_UNVERIFIED`, `is_independent_human_verified=False`, `can_promote_to_official_gold_standard=False`. |
| **F.6–F.8** | Acceptance & Regression Tests | `PASS` | Targeted sync/review suite (`31 passed`) and full regression suite (`410 passed, 1653 warnings`) pass on `HEAD`. |

---

## 3. Browser & UI Verification Evidence

- **Browser Captures (`docs/screenshots/task_f/`):** 16 screenshots captured against the live Streamlit (`http://localhost:8501`) + PostgreSQL (`localhost:5000`) stack and committed to `main`:
  - `01_manager_home_1440.png` & `01b_manager_home_1024.png`
  - `02_kpi_dashboard_1440.png`
  - `03_rfm_segmentation_1440.png`
  - `04_forecasting_1440.png`
  - `05a_review_sync_controls_1440.png`, `05b_review_hub_tab1_raw_1440.png`, `05c_review_hub_tab2_summary_1440.png`, `05d_review_hub_tab3_actions_1440.png`
  - `06_dss_dashboard_1440.png`
  - `07a_what_if_inputs_1440.png` & `07b_what_if_results_1440.png`
  - `08a_nlp_eval_top_1440.png` & `08b_nlp_eval_ann02_1440.png`
  - `09_staff_review_hub_1440.png`
  - `10_staff_denied_manager_page_1440.png`
- **Post-F.8 Live-DB AppTest Verification:** `AppTest` against live PostgreSQL `cinema_dw` confirmed `Khách hàng chỉ chấm sao, không viết nhận xét.` renders instead of `nan`, `Xem rạp trên Google Maps ↗` replaces `Mở trên Google Maps ↗`, and no `>nan<` remains.

---

## 4. Remaining Scientific & Operational Limitations

1. **Live Apify Provider Execution (`NOT VERIFIED`):** All sync tests use `FakeApifyClient` / `autospec=True` mocks at the network boundary; real Apify Actor billing/execution was not triggered.
2. **In-Process Sync Lock:** `_SYNC_LOCK` (`threading.Lock`) prevents concurrent syncs within a single Python/Streamlit worker process only; multi-process deployments would require a distributed/DB lock.
3. **ANN_02 Independence:** `ANN_02` remains `INDEPENDENCE_UNVERIFIED` (`is_independent_human_verified=False`, `can_promote_to_official_gold_standard=False`).
4. **Pandas 4.0 Deprecation Warnings:** Non-breaking `Pandas4Warning` notices remain in `core/forecast.py`, `core/rfm.py`, and `tests/test_forecast.py`.

---

## 5. Final Acceptance Recommendation

**Status:** **PASS WITH LIMITATIONS** (**TASK F.8 — GOOGLE MAPS REVIEW SYNC INTEGRATION VERIFIED, READY FOR FINAL ACCEPTANCE**)
