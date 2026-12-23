"""
tests/test_task_h_business_semantics.py
----------------------------------------
Kiểm thử tích hợp cho Task H:
- Định nghĩa vé, khuyến mãi 0đ, doanh thu vé thuần và F&B trên vw_ops_daily_kpi_v2.
- Không cộng doanh thu danh nghĩa của vé 0đ, không loại sai vé khuyến mãi hợp lệ, không cộng trùng.
- What-If V2 và Operations Hub dùng chung baseline từ vw_ops_daily_kpi_v2.
- Giao diện quản lý không còn thuật ngữ "Số vé sạch", "Doanh thu vé sạch", "Vé bẩn", "VERIFIED_NORMAL".
- Bảo toàn dữ liệu gốc và cô lập database test (cinema_dw_migration_test).
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from dotenv import load_dotenv
import sqlalchemy as sa
from sqlalchemy import text

from app.operations_portal_access import PortalUser
from app.operations_portal_data import load_finance, load_operations
from app.operations_revenue import make_baseline
from core.what_if import simulate_behavioral_scenario
from etl.db import assert_isolated_test_db

ROOT = Path(__file__).resolve().parents[1]


def _manager_user() -> PortalUser:
    return PortalUser(user_id="1", username="manager_test", role="MANAGER", cinema_key=None)


def _v2_engine():
    load_dotenv(override=False)
    url = sa.URL.create(
        "postgresql+psycopg2",
        username=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", "123"),
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5000")),
        database="cinema_dw_migration_test",
    )
    return sa.create_engine(url)


def test_v2_kpi_view_semantics_and_no_double_counting():
    v2_engine = _v2_engine()
    try:
        with v2_engine.connect() as conn:
            row = conn.execute(text("""
                SELECT
                    SUM(recorded_ticket_txns) AS recorded_txns,
                    SUM(recorded_tickets) AS recorded_tickets,
                    SUM(paid_tickets) AS paid_tickets,
                    SUM(zero_price_tickets) AS zero_price_tickets,
                    SUM(eligible_tickets) AS eligible_tickets,
                    SUM(net_ticket_revenue) AS net_ticket_revenue,
                    SUM(confirmed_error_ticket_txns) AS confirmed_error_txns,
                    SUM(fnb_invoices) AS fnb_invoices,
                    SUM(fnb_revenue_net) AS fnb_revenue_net
                FROM cinema_dw.vw_ops_daily_kpi_v2
            """)).mappings().first()
            raw = conn.execute(text("""
                SELECT
                    COUNT(*) AS total_txns,
                    SUM(qty) AS total_qty,
                    SUM(CASE WHEN net_amount > 0 THEN qty ELSE 0 END) AS paid_qty,
                    SUM(CASE WHEN net_amount = 0 THEN qty ELSE 0 END) AS zero_qty,
                    SUM(net_amount) AS raw_net_rev
                FROM cinema_dw.fact_ticket
            """)).mappings().first()
    finally:
        v2_engine.dispose()

    # Không cộng trùng, không mất vé 0đ
    assert int(row["recorded_txns"]) == int(raw["total_txns"])
    assert int(row["recorded_tickets"]) == int(raw["total_qty"])
    assert int(row["paid_tickets"]) + int(row["zero_price_tickets"]) == int(row["recorded_tickets"])
    assert int(row["zero_price_tickets"]) == int(raw["zero_qty"]) > 0
    # Không cộng doanh thu danh nghĩa của vé 0đ; giao dịch thực thu vượt giá niêm yết khi thiếu phụ phí
    # được giữ ở trạng thái Cần đối chiếu doanh thu (không loại khỏi eligible_tickets khi chưa xác minh lỗi)
    assert float(row["net_ticket_revenue"]) == float(raw["raw_net_rev"])
    assert int(row["eligible_tickets"]) == int(row["recorded_tickets"])
    assert int(row["confirmed_error_txns"]) == 0
    assert int(row["fnb_invoices"]) > 241_015  # bao gồm cả F&B gắn với vé 0đ / vé đoàn


def test_operations_finance_and_whatif_v2_share_same_baseline():
    v2_engine = _v2_engine()
    try:
        user = _manager_user()
        end_d = date(2026, 9, 30)
        ops = load_operations(v2_engine, user, 1, end_d, 7)
        fin = load_finance(v2_engine, user, 1, end_d, 7)
    finally:
        v2_engine.dispose()

    assert ops["current"]["admits_proxy"] == fin["current"]["admits_proxy"]
    assert ops["current"]["spp_proxy"] == fin["current"]["spp_proxy"]
    assert ops["current"]["attach_rate"] == fin["current"]["attach_rate"]
    assert fin["current"]["recorded_tickets"] >= fin["current"]["admits_proxy"]

    baseline = make_baseline(fin, 1)
    assert baseline.ticket_qty_clean == int(fin["current"]["admits_proxy"])
    assert baseline.ticket_revenue_clean == float(fin["current"]["ticket_revenue_clean"])

    res = simulate_behavioral_scenario(baseline, price_change_pct=0.0, volume_change_pct=0.0)
    assert res.scenario_metrics["ticket_revenue_clean"] == baseline.ticket_revenue_clean


def test_ui_files_free_of_forbidden_clean_ticket_terms():
    files_to_check = [
        ROOT / "app" / "main.py",
        ROOT / "app" / "operations_portal.py",
        ROOT / "app" / "operations_revenue.py",
        ROOT / "app" / "pages" / "1_KPI_Dashboard.py",
        ROOT / "core" / "recommendations.py",
    ]
    forbidden = ("Số vé sạch", "Doanh thu vé sạch", "Doanh thu F&B sạch", "Tổng doanh thu sạch", "Vé bẩn", "VERIFIED_NORMAL")
    for path in files_to_check:
        content = path.read_text(encoding="utf-8")
        for term in forbidden:
            assert term not in content, f"Found forbidden term {term!r} in {path}"


def test_v1_scientific_tables_and_views_untouched(isolated_db_engine):
    assert_isolated_test_db(isolated_db_engine)
    with isolated_db_engine.connect() as conn:
        v1_kpi = conn.execute(text("SELECT SUM(ticket_qty_clean), SUM(ticket_revenue_clean) FROM cinema_dw.vw_daily_kpi")).fetchone()
        show_sum = conn.execute(text("SELECT SUM(tickets_sold_clean), SUM(ticket_revenue_clean) FROM cinema_dw.fact_showtime_summary")).fetchone()
        rfm_cnt = conn.execute(text("SELECT COUNT(*) FROM cinema_dw.rfm_result")).scalar()
        fc_cnt = conn.execute(text("SELECT COUNT(*) FROM cinema_dw.forecast_result")).scalar()
    assert v1_kpi == show_sum
    assert int(v1_kpi[0]) == 805_664
    assert int(rfm_cnt) > 0
    assert int(fc_cnt) > 0


def test_dss_tiering_and_kpi_audit_consistency():
    from core.ticket_audit import load_reclassified_ticket_summary
    v2_engine = _v2_engine()
    try:
        assert_isolated_test_db(v2_engine)
        audit = load_reclassified_ticket_summary(v2_engine)
        assert audit["status"] == "OK"
        s = audit["summary"]
        assert s["priority_action_txns"] == s["confirmed_error_txns"] == 0
        assert s["reconciliation_txns"] == s["revenue_diff_txns"] + s["group_qty_txns"]
        assert s["promo_info_txns"] == s["unverified_zero_price_txns"] + s["discount_math_matched_txns"]
        # Vé 0đ chưa có chứng từ không tạo cảnh báo cấp suất chiếu trong review_required_showtimes
        assert s["review_required_showtimes"] <= s["reconciliation_showtimes"] + s["confirmed_error_showtimes"]
        assert s["review_required_showtimes"] < s["raw_anomaly_showtimes"]

        with v2_engine.connect() as conn:
            kpi_v2 = conn.execute(text("""
                SELECT
                    SUM(confirmed_error_ticket_txns) AS conf_err,
                    SUM(ticket_anomaly_transactions) AS rev_txns,
                    SUM(eligible_tickets) AS eligible_tickets
                FROM cinema_dw.vw_ops_daily_kpi_v2
            """)).mappings().first()
        assert int(kpi_v2["conf_err"]) == s["confirmed_error_txns"]
        assert int(kpi_v2["rev_txns"]) == s["priority_action_txns"] + s["reconciliation_txns"]
    finally:
        v2_engine.dispose()
