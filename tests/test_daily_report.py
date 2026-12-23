"""
tests/test_daily_report.py
--------------------------
Kiểm thử cho chức năng Báo cáo cuối ngày (core/daily_report.py):
1. Công thức 5 chỉ số từ 6 trường nhập.
2. Tổng hợp nhiều ngày với dữ liệu mẫu 3 ngày (01/12, 02/12, 03/12).
3. Chuẩn hóa đơn vị Nghìn đồng -> VND.
4. Chia cho 0 trả về None ("Chưa xác định", không thay bằng 0%).
5. Validation: số âm, ngày tương lai, STAFF bị chặn.
6. DB persistence (PostgreSQL): chống ghi đè âm thầm, cập nhật có lịch sử, và cleanup sạch sau test.
"""

from __future__ import annotations

from datetime import date, timedelta
import pytest
from sqlalchemy import text

from core.daily_report import (
    DuplicateReportError,
    aggregate_daily_reports,
    compute_daily_report_metrics,
    format_metric_value,
    get_daily_report,
    get_daily_report_history,
    normalize_currency_to_vnd,
    save_daily_report,
    validate_daily_report_input,
)


SAMPLE_3_DAYS = [
    {
        "admit_target": 596,
        "admit_actual": 398,
        "bo_net": 57306,
        "co_net": 18733,
        "capacity": 6879,
        "concession_transactions": 216,
    },
    {
        "admit_target": 815,
        "admit_actual": 1029,
        "bo_net": 123189,
        "co_net": 35727,
        "capacity": 7385,
        "concession_transactions": 435,
    },
    {
        "admit_target": 599,
        "admit_actual": 691,
        "bo_net": 90340,
        "co_net": 24625,
        "capacity": 7325,
        "concession_transactions": 319,
    },
]


def test_sample_3_days_aggregation_exact_formulas():
    agg = aggregate_daily_reports(SAMPLE_3_DAYS)
    assert agg["admit_target"] == 2010
    assert agg["admit_actual"] == 2118
    assert agg["bo_net"] == 270835
    assert agg["co_net"] == 79085
    assert agg["capacity"] == 21589
    assert agg["concession_transactions"] == 970

    assert round(agg["occupancy"] * 100, 2) == 9.81
    assert round(agg["sr"] * 100, 1) == 45.8
    assert round(agg["atp"], 1) == 127.9
    assert round(agg["spp"], 1) == 37.3
    assert round(agg["asp"], 1) == 81.5


def test_zero_denominator_returns_none_and_chua_xac_dinh():
    m = compute_daily_report_metrics(
        admit_target=0,
        admit_actual=0,
        bo_net=0,
        co_net=0,
        capacity=0,
        concession_transactions=0,
    )
    assert m["occupancy"] is None
    assert m["sr"] is None
    assert m["atp"] is None
    assert m["spp"] is None
    assert m["asp"] is None
    assert m["target_achievement"] is None
    assert format_metric_value(m["occupancy"], "pct2") == "Chưa xác định"
    assert format_metric_value(m["atp"], "currency_vnd") == "Chưa xác định"


def test_currency_unit_normalization():
    assert normalize_currency_to_vnd(57306, "THOUSAND_VND") == 57_306_000
    assert normalize_currency_to_vnd(57_306_000, "VND") == 57_306_000
    with pytest.raises(ValueError):
        normalize_currency_to_vnd(100, "USD")


def test_validation_blocks_staff_negative_and_future_date():
    today = date(2026, 12, 7)

    ok_staff, errs_staff, _, _ = validate_daily_report_input(
        user_role="STAFF",
        cinema_key=1,
        report_date=today,
        admit_target=100,
        admit_actual=90,
        bo_net=9_000_000,
        co_net=3_000_000,
        capacity=500,
        concession_transactions=40,
        today=today,
    )
    assert not ok_staff
    assert any("MANAGER" in e for e in errs_staff)

    ok_future, errs_future, _, _ = validate_daily_report_input(
        user_role="MANAGER",
        cinema_key=1,
        report_date=today + timedelta(days=1),
        admit_target=100,
        admit_actual=90,
        bo_net=9_000_000,
        co_net=3_000_000,
        capacity=500,
        concession_transactions=40,
        today=today,
    )
    assert not ok_future
    assert any("tương lai" in e for e in errs_future)

    ok_neg, errs_neg, _, _ = validate_daily_report_input(
        user_role="MANAGER",
        cinema_key=1,
        report_date=today,
        admit_target=-1,
        admit_actual=90,
        bo_net=-100,
        co_net=3_000_000,
        capacity=0,
        concession_transactions=40,
        today=today,
    )
    assert not ok_neg
    assert len(errs_neg) >= 3


def test_save_duplicate_and_revision_history_in_postgres(isolated_db_engine):
    from etl.db import assert_isolated_test_db

    engine = isolated_db_engine
    assert_isolated_test_db(engine)
    test_date = date(2024, 1, 15)  # Ngày tách biệt để không ảnh hưởng dữ liệu vận hành
    test_cinema = 1
    manager_user = {"role": "MANAGER", "username": "pytest_mgr", "user_id": "demo-mgr"}
    staff_user = {"role": "STAFF", "username": "pytest_staff", "user_id": "demo-staff"}

    # Chỉ dọn bản ghi do chính fixture test này tạo từ lần chạy lỗi trước (nếu có)
    with engine.begin() as conn:
        conn.execute(
            text("""
                DELETE FROM cinema_dw.daily_manager_report
                WHERE cinema_key = :c AND report_date = :d AND entered_by = 'pytest_mgr'
            """),
            {"c": test_cinema, "d": test_date},
        )

    created_report_id = None
    try:
        # 1. STAFF bị chặn
        with pytest.raises(PermissionError):
            save_daily_report(
                engine,
                user=staff_user,
                cinema_key=test_cinema,
                report_date=test_date,
                admit_target=500,
                admit_actual=400,
                bo_net=40_000_000,
                co_net=12_000_000,
                capacity=1000,
                concession_transactions=180,
                today=date(2026, 12, 7),
            )

        # 2. MANAGER lưu lần 1 (đơn vị nghìn đồng)
        res1 = save_daily_report(
            engine,
            user=manager_user,
            cinema_key=test_cinema,
            report_date=test_date,
            admit_target=596,
            admit_actual=398,
            bo_net=57306,
            co_net=18733,
            capacity=6879,
            concession_transactions=216,
            input_currency_unit="THOUSAND_VND",
            notes="Test insert",
            today=date(2026, 12, 7),
        )
        assert res1["status"] == "SAVED"
        assert res1["revision_no"] == 1
        assert res1["normalized"]["bo_net"] == 57_306_000
        created_report_id = res1["report_id"]

        # 3. Lưu trùng mà không confirm_overwrite -> DuplicateReportError
        with pytest.raises(DuplicateReportError):
            save_daily_report(
                engine,
                user=manager_user,
                cinema_key=test_cinema,
                report_date=test_date,
                admit_target=600,
                admit_actual=410,
                bo_net=58_000_000,
                co_net=19_000_000,
                capacity=6879,
                concession_transactions=220,
                confirm_overwrite=False,
                today=date(2026, 12, 7),
            )

        # 4. Cập nhật có xác nhận -> status='UPDATED', revision_no=2, lịch sử có 2 dòng
        res2 = save_daily_report(
            engine,
            user=manager_user,
            cinema_key=test_cinema,
            report_date=test_date,
            admit_target=600,
            admit_actual=410,
            bo_net=58_000_000,
            co_net=19_000_000,
            capacity=6879,
            concession_transactions=220,
            input_currency_unit="VND",
            confirm_overwrite=True,
            change_reason="Đối soát cuối ca",
            today=date(2026, 12, 7),
        )
        assert res2["status"] == "UPDATED"
        assert res2["revision_no"] == 2

        loaded = get_daily_report(engine, test_cinema, test_date)
        assert loaded is not None
        assert int(loaded["admit_actual"]) == 410
        assert int(loaded["bo_net"]) == 58_000_000

        hist = get_daily_report_history(engine, res2["report_id"])
        assert len(hist) == 2
        assert hist[0]["change_action"] == "UPDATE"
        assert hist[0]["change_reason"] == "Đối soát cuối ca"
        assert hist[1]["change_action"] == "INSERT"
    finally:
        if created_report_id is not None:
            with engine.begin() as conn:
                conn.execute(
                    text("""
                        DELETE FROM cinema_dw.daily_manager_report
                        WHERE report_id = CAST(:rid AS UUID) AND entered_by = 'pytest_mgr'
                    """),
                    {"rid": created_report_id},
                )
