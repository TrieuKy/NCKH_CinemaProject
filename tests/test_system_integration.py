"""
tests/test_system_integration.py
--------------------------------
Task 12 — End-to-End System Integration & Read-Only Validation Tests.

Kiểm chứng tích hợp liên tầng (PostgreSQL DWH -> Views -> ML/DSS/What-If -> Auth/RBAC)
hoàn toàn ở chế độ chỉ đọc (read-only), không ghi/sửa dữ liệu và không huấn luyện lại ML.
"""

from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import text
from streamlit.testing.v1 import AppTest

from app.data_access import enforce_cinema_scope
from app.ui.auth import is_demo_mode_enabled
from core.dss import run_dss
from core.what_if import (
    fetch_baseline_from_db,
    simulate_fnb_attach_rate,
    simulate_ticket_price_change,
    simulate_ticket_volume_change,
)
from etl.db import get_engine


@pytest.fixture(scope="module")
def db_engine():
    """Kết nối PostgreSQL chỉ đọc cho kiểm thử tích hợp Task 12."""
    eng = get_engine()
    try:
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"PostgreSQL không khả dụng: {exc}")
    return eng


# ---------------------------------------------------------------------------
# 1. PostgreSQL Staging <-> Fact <-> Summary <-> Views Reconciliation
# ---------------------------------------------------------------------------

def test_dwh_staging_fact_parity(db_engine):
    with db_engine.connect() as conn:
        stg_t = conn.execute(
            text("SELECT COUNT(*), SUM(qty::int), SUM(paid_amount::numeric) FROM staging.ticket")
        ).fetchone()
        fact_t = conn.execute(
            text("SELECT COUNT(*), SUM(qty), SUM(net_amount) FROM cinema_dw.fact_ticket")
        ).fetchone()
        assert stg_t == fact_t

        stg_f = conn.execute(
            text("SELECT COUNT(*), SUM(line_amount::numeric) FROM staging.fnb")
        ).fetchone()
        fact_f = conn.execute(
            text("SELECT COUNT(*), SUM(line_amount) FROM cinema_dw.fact_fnb")
        ).fetchone()
        assert stg_f == fact_f


def test_dwh_data_quality_invariants(db_engine):
    with db_engine.connect() as conn:
        orphans = conn.execute(text("""
            SELECT COUNT(*) FROM cinema_dw.fact_fnb ff
            WHERE NOT EXISTS (SELECT 1 FROM cinema_dw.fact_ticket ft WHERE ft.txn_id = ff.txn_id)
        """)).scalar()
        assert orphans == 0

        null_fk_t = conn.execute(text("""
            SELECT COUNT(*) FROM cinema_dw.fact_ticket
            WHERE date_key IS NULL OR time_key IS NULL OR cinema_key IS NULL
               OR room_key IS NULL OR movie_key IS NULL OR customer_key IS NULL
               OR pricing_key IS NULL OR channel_key IS NULL
        """)).scalar()
        assert null_fk_t == 0

        cap_breach = conn.execute(text("""
            SELECT COUNT(*) FROM (
                SELECT f.date_key, f.time_key, f.room_key,
                       SUM(CASE WHEN f.is_anomaly = 0 THEN f.qty ELSE 0 END) AS qty_clean,
                       dr.capacity
                FROM cinema_dw.fact_ticket f
                JOIN cinema_dw.dim_room dr ON f.room_key = dr.room_key
                GROUP BY f.date_key, f.time_key, f.room_key, dr.capacity
                HAVING SUM(CASE WHEN f.is_anomaly = 0 THEN f.qty ELSE 0 END) > dr.capacity
            ) t
        """)).scalar()
        assert cap_breach == 0


def test_kpi_cross_layer_reconciliation(db_engine):
    with db_engine.connect() as conn:
        vw_kpi = conn.execute(text("""
            SELECT SUM(ticket_qty_clean), SUM(ticket_revenue_clean), SUM(fnb_revenue_clean)
            FROM cinema_dw.vw_daily_kpi
        """)).fetchone()
        vw_occ = conn.execute(text("""
            SELECT SUM(qty_clean) FROM cinema_dw.vw_showtime_occupancy
        """)).scalar()
        vw_att = conn.execute(text("""
            SELECT SUM(fnb_revenue_clean) FROM cinema_dw.vw_fnb_attach
        """)).scalar()
        sum_show = conn.execute(text("""
            SELECT SUM(tickets_sold_clean), SUM(ticket_revenue_clean)
            FROM cinema_dw.fact_showtime_summary
        """)).fetchone()

        assert vw_kpi[0] == vw_occ == sum_show[0]
        assert vw_kpi[1] == sum_show[1]
        assert vw_kpi[2] == vw_att


# ---------------------------------------------------------------------------
# 2. ML Scientific Governance & Boundaries
# ---------------------------------------------------------------------------

def test_rfm_excludes_guest_accounts(db_engine):
    with db_engine.connect() as conn:
        guest_cnt = conn.execute(text("""
            SELECT COUNT(*) FROM cinema_dw.rfm_result r
            JOIN cinema_dw.dim_customer dc ON r.customer_key = dc.customer_key
            WHERE dc.is_guest = TRUE OR dc.customer_id = 'GUEST'
        """)).scalar()
        assert guest_cnt == 0


def test_forecast_separates_test_and_future(db_engine):
    with db_engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT is_test, MIN(target_date), MAX(target_date)
            FROM cinema_dw.forecast_result
            GROUP BY is_test
        """)).fetchall()
        by_flag = {r[0]: (r[1], r[2]) for r in rows}
        assert True in by_flag and False in by_flag
        assert by_flag[True][1] < by_flag[False][0]


# ---------------------------------------------------------------------------
# 3. DSS & What-If Live Integration
# ---------------------------------------------------------------------------

def test_dss_operational_guards_and_proposed_status(db_engine):
    decisions = run_dss(db_engine, reference_date=date(2026, 12, 1), mode="operational")
    assert len(decisions) > 0
    assert all(d.status == "PROPOSED" for d in decisions)
    fc_rules = {d.rule_id for d in decisions if d.category == "CAPACITY_FORECAST"}
    assert fc_rules == {"FC-DATA-GAP"}


def test_what_if_baseline_matches_views_and_capacity_bounds(db_engine):
    base = fetch_baseline_from_db(db_engine, None, date(2025, 10, 1), date(2026, 9, 30))
    with db_engine.connect() as conn:
        qty_clean = conn.execute(text("SELECT SUM(ticket_qty_clean) FROM cinema_dw.vw_daily_kpi")).scalar()
    assert base.ticket_qty_clean == int(qty_clean)

    sc_a = simulate_ticket_price_change(base, 0.10)
    assert sc_a.validation_status == "VALID"

    sc_b_over = simulate_ticket_volume_change(base, 1.00)
    assert sc_b_over.validation_status == "CAPACITY_EXCEEDED"
    assert sc_b_over.scenario_metrics["unmet_demand_tickets"] > 0

    sc_c = simulate_fnb_attach_rate(base, 0.60)
    assert sc_c.validation_status == "VALID"


# ---------------------------------------------------------------------------
# 4. Security, RBAC & Demo Mode Defaults
# ---------------------------------------------------------------------------

def test_demo_mode_disabled_by_default(monkeypatch):
    monkeypatch.delenv("CINEMA_DEMO_MODE", raising=False)
    assert is_demo_mode_enabled() is False


def test_enforce_cinema_scope_fail_closed():
    assert enforce_cinema_scope("STAFF", 1, None) == 1
    assert enforce_cinema_scope("STAFF", 1, 1) == 1
    with pytest.raises(PermissionError):
        enforce_cinema_scope("STAFF", 1, 2)
    with pytest.raises(PermissionError):
        enforce_cinema_scope("STAFF", None, None)


def test_staff_blocked_from_manager_pages():
    staff_user = {
        "user_id": "staff-1",
        "username": "staff_cn01",
        "role": "STAFF",
        "cinema_key": 1,
        "is_active": True,
    }
    root = Path(__file__).resolve().parents[1]
    for page in ["app/pages/5_DSS_Dashboard.py", "app/pages/6_What_If_Analysis.py"]:
        at = AppTest.from_file(str(root / page), default_timeout=30)
        at.session_state["logged_in"] = True
        at.session_state["user"] = staff_user
        at.session_state["login_time"] = datetime.now()
        at.run()
        assert len(at.exception) == 0
        assert any("MANAGER" in e.value for e in at.error)
