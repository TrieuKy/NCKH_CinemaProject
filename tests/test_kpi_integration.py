"""
tests/test_kpi_integration.py
------------------------------
Kiểm thử tích hợp KPI (G.3):
- Không cộng trùng doanh thu khi báo cáo quản lý trùng ngày với dữ liệu giao dịch DW.
- Chọn nguồn dữ liệu: COMBINED / DW_ONLY / MANAGER_ONLY.
- Tổng hợp SQL theo ngày / tuần / tháng / năm.
"""

from __future__ import annotations

from datetime import date
from sqlalchemy import text

from app.data_access import (
    load_daily_kpi,
    load_kpi_by_period,
    load_kpi_summary,
)
from core.daily_report import save_daily_report


def test_kpi_no_double_counting_and_source_modes():
    from etl.db import get_engine

    engine = get_engine()
    overlap_date = date(2026, 9, 30)  # Ngày có dữ liệu MOCK trong vw_daily_kpi
    cinema_key = 1
    manager_user = {"role": "MANAGER", "username": "pytest_kpi_mgr", "user_id": "demo-mgr"}

    # Dọn trước nếu còn dư
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM cinema_dw.daily_manager_report WHERE cinema_key = :c AND report_date = :d"),
            {"c": cinema_key, "d": overlap_date},
        )

    load_kpi_summary.clear()
    load_daily_kpi.clear()
    load_kpi_by_period.clear()

    try:
        # 1. Baseline DW_ONLY trên ngày 2026-09-30
        dw_only = load_kpi_summary(cinema_key, overlap_date, overlap_date, source_mode="DW_ONLY")
        assert dw_only["status"] == "OK"
        assert dw_only["ticket_revenue_clean"] > 0

        # 2. Nhập báo cáo quản lý cho đúng ngày 2026-09-30 với giá trị cố định dễ kiểm chứng
        save_daily_report(
            engine,
            user=manager_user,
            cinema_key=cinema_key,
            report_date=overlap_date,
            admit_target=1000,
            admit_actual=900,
            bo_net=90_000_000,
            co_net=30_000_000,
            capacity=1500,
            concession_transactions=400,
            input_currency_unit="VND",
            today=date(2026, 12, 7),
        )
        load_kpi_summary.clear()
        load_daily_kpi.clear()
        load_kpi_by_period.clear()

        # 3. COMBINED không được cộng trùng (DW + 90tr) mà phải lấy đúng 90tr từ MANAGER_REPORT
        combined = load_kpi_summary(cinema_key, overlap_date, overlap_date, source_mode="COMBINED")
        assert combined["status"] == "OK"
        assert combined["ticket_revenue_clean"] == 90_000_000.0
        assert combined["fnb_revenue_clean"] == 30_000_000.0
        assert combined["ticket_qty_clean"] == 900
        assert combined["manager_report_rows"] == 1
        assert combined["overlap_rows"] == 1

        # 4. DW_ONLY vẫn giữ nguyên số DW gốc
        dw_again = load_kpi_summary(cinema_key, overlap_date, overlap_date, source_mode="DW_ONLY")
        assert dw_again["ticket_revenue_clean"] == dw_only["ticket_revenue_clean"]

        # 5. MANAGER_ONLY chỉ trả về báo cáo quản lý
        mgr_only = load_kpi_summary(cinema_key, overlap_date, overlap_date, source_mode="MANAGER_ONLY")
        assert mgr_only["ticket_revenue_clean"] == 90_000_000.0

        # 6. Tổng hợp theo tháng / năm
        df_month = load_kpi_by_period(None, date(2025, 10, 1), date(2026, 9, 30), granularity="month", source_mode="DW_ONLY")
        assert len(df_month) == 12
        df_year = load_kpi_by_period(None, date(2025, 10, 1), date(2026, 9, 30), granularity="year", source_mode="DW_ONLY")
        assert len(df_year) == 2  # 2025 (Oct-Dec) và 2026 (Jan-Sep)
    finally:
        with engine.begin() as conn:
            conn.execute(
                text("DELETE FROM cinema_dw.daily_manager_report WHERE cinema_key = :c AND report_date = :d"),
                {"c": cinema_key, "d": overlap_date},
            )
        load_kpi_summary.clear()
        load_daily_kpi.clear()
        load_kpi_by_period.clear()
