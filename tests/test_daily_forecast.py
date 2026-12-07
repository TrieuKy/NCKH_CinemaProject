"""
tests/test_daily_forecast.py
----------------------------
Kiểm thử pipeline dự báo liên tục 14 ngày từ báo cáo hằng ngày (G.4):
- Thiếu dữ liệu (< 28 ngày) -> INSUFFICIENT_DATA, không tạo dự báo giả.
- Dữ liệu quá cũ (> 7 ngày) -> INSUFFICIENT_DATA.
- Đủ dữ liệu (>= 28 ngày, mới) -> UPDATED, sinh 14 ngày metric_type='admissions',
  giữ nguyên metric_type='tickets' của nghiên cứu.
"""

from __future__ import annotations

from datetime import date, timedelta
import math
from sqlalchemy import text

from core.daily_report import save_daily_report
from core.forecast import (
    check_daily_admissions_readiness,
    update_daily_admissions_forecast,
)
import pandas as pd


def test_readiness_rejects_insufficient_and_stale_data():
    today = date(2026, 12, 7)
    df_3 = pd.DataFrame([
        {"target_date": today - timedelta(days=i), "cinema_key": 1, "admissions": 500 + i}
        for i in range(3)
    ])
    r3 = check_daily_admissions_readiness(df_3, reference_date=today)
    assert not r3["ready"]
    assert r3["status"] == "INSUFFICIENT_DATA"
    assert "Chưa đủ dữ liệu cập nhật để tạo dự báo đáng tin cậy" in r3["reason"]

    df_stale = pd.DataFrame([
        {"target_date": today - timedelta(days=30 + i), "cinema_key": 1, "admissions": 500}
        for i in range(30)
    ])
    r_stale = check_daily_admissions_readiness(df_stale, reference_date=today)
    assert not r_stale["ready"]
    assert r_stale["status"] == "STALE_DATA"


def test_update_daily_admissions_forecast_end_to_end(isolated_db_engine):
    from datetime import datetime
    from etl.db import assert_isolated_test_db

    engine = isolated_db_engine
    assert_isolated_test_db(engine)
    cinema_key = 3
    ref_today = date(2026, 12, 7)
    mgr_user = {"role": "MANAGER", "username": "pytest_fc_mgr", "user_id": "demo-mgr"}

    start_d = ref_today - timedelta(days=34)  # 35 ngày liên tục tới ref_today
    test_dates = [start_d + timedelta(days=i) for i in range(35)]
    test_started_at = datetime.now()
    created_report_ids = []

    # Chỉ dọn bản ghi do chính fixture test này tạo từ lần chạy lỗi trước (nếu có)
    with engine.begin() as conn:
        conn.execute(
            text("""
                DELETE FROM cinema_dw.daily_manager_report
                WHERE cinema_key = :ck AND report_date BETWEEN :s AND :e AND entered_by = 'pytest_fc_mgr'
            """),
            {"ck": cinema_key, "s": test_dates[0], "e": test_dates[-1]},
        )

    # Đếm số dòng tickets nghiên cứu và model_metrics hiện có để đảm bảo không bị đụng chạm
    with engine.connect() as conn:
        tickets_before = conn.execute(
            text("SELECT COUNT(*) FROM cinema_dw.forecast_result WHERE metric_type = 'tickets'")
        ).scalar()
        metrics_before = conn.execute(
            text("SELECT COUNT(*) FROM cinema_dw.model_metrics WHERE evaluated_at < :ts"),
            {"ts": test_started_at},
        ).scalar()

    try:
        # 1. Nhập 3 ngày -> phải báo INSUFFICIENT_DATA
        for d in test_dates[:3]:
            r = save_daily_report(
                engine,
                user=mgr_user,
                cinema_key=cinema_key,
                report_date=d,
                admit_target=600,
                admit_actual=550,
                bo_net=55_000_000,
                co_net=18_000_000,
                capacity=1200,
                concession_transactions=240,
                today=ref_today,
            )
            created_report_ids.append(r["report_id"])
        res_short = update_daily_admissions_forecast(engine, cinema_key=cinema_key, reference_date=ref_today)
        assert res_short["status"] == "INSUFFICIENT_DATA"
        assert "Chưa đủ dữ liệu cập nhật để tạo dự báo đáng tin cậy" in res_short["reason"]

        # 2. Nhập đủ 35 ngày
        for idx, d in enumerate(test_dates[3:], start=3):
            admit = int(500 + 120 * (1 if d.weekday() >= 5 else 0) + 30 * math.sin(idx))
            r = save_daily_report(
                engine,
                user=mgr_user,
                cinema_key=cinema_key,
                report_date=d,
                admit_target=600,
                admit_actual=admit,
                bo_net=admit * 95_000,
                co_net=admit * 30_000,
                capacity=1200,
                concession_transactions=int(admit * 0.42),
                today=ref_today,
            )
            created_report_ids.append(r["report_id"])

        res_ok = update_daily_admissions_forecast(engine, cinema_key=cinema_key, reference_date=ref_today)
        assert res_ok["status"] == "UPDATED"
        assert res_ok["metric_type"] == "admissions"
        assert res_ok["forecast_start"] == ref_today + timedelta(days=1)
        assert res_ok["forecast_end"] == ref_today + timedelta(days=14)
        assert "wape" in res_ok["val_metrics"]

        with engine.connect() as conn:
            fc_cnt = conn.execute(
                text("""
                    SELECT COUNT(*) FROM cinema_dw.forecast_result
                    WHERE cinema_key = :ck AND metric_type = 'admissions' AND is_test = FALSE
                """),
                {"ck": cinema_key},
            ).scalar()
            tickets_after = conn.execute(
                text("SELECT COUNT(*) FROM cinema_dw.forecast_result WHERE metric_type = 'tickets'")
            ).scalar()

        assert fc_cnt == 14
        assert tickets_after == tickets_before
    finally:
        with engine.begin() as conn:
            if created_report_ids:
                conn.execute(
                    text("""
                        DELETE FROM cinema_dw.daily_manager_report
                        WHERE report_id = ANY(CAST(:rids AS UUID[])) AND entered_by = 'pytest_fc_mgr'
                    """),
                    {"rids": created_report_ids},
                )
            conn.execute(
                text("""
                    DELETE FROM cinema_dw.forecast_result
                    WHERE cinema_key = :ck AND metric_type = 'admissions' AND created_at >= :ts
                """),
                {"ck": cinema_key, "ts": test_started_at},
            )
            conn.execute(
                text("""
                    DELETE FROM cinema_dw.model_metrics
                    WHERE model_name = 'daily_admissions_xgb' AND evaluated_at >= :ts
                """),
                {"ts": test_started_at},
            )
            metrics_after = conn.execute(
                text("SELECT COUNT(*) FROM cinema_dw.model_metrics WHERE evaluated_at < :ts"),
                {"ts": test_started_at},
            ).scalar()
            assert metrics_after == metrics_before


def test_calendar_aligned_lags_handle_missing_dates_without_zero_fill():
    from core.forecast import _build_daily_admissions_features

    # Tạo chuỗi 20 ngày nhưng bỏ trống ngày thứ 8 (2026-11-08)
    start = date(2026, 11, 1)
    rows = []
    for i in range(20):
        d = start + timedelta(days=i)
        if d == date(2026, 11, 8):
            continue
        rows.append({"target_date": d, "cinema_key": 1, "admissions": 100 + i})

    feat = _build_daily_admissions_features(pd.DataFrame(rows))
    # Ngày 2026-11-15 có lag_7 trỏ đúng vào 2026-11-08 (bị thiếu -> phải là NaN, KHÔNG được là 0 hoặc ngày khác)
    row_nov15 = feat[feat["target_date"] == date(2026, 11, 15)].iloc[0]
    assert pd.isna(row_nov15["lag_7"])
    # Ngày 2026-11-16 có lag_7 trỏ đúng vào 2026-11-09 (100 + 8 = 108)
    row_nov16 = feat[feat["target_date"] == date(2026, 11, 16)].iloc[0]
    assert row_nov16["lag_7"] == 108.0
