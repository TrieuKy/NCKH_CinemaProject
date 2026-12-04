"""
tests/test_what_if_behavioral.py
--------------------------------
Kiểm thử cho Phase F.4 — Behavioral What-If Cross-Effects (core/what_if.py).
"""

from __future__ import annotations

from datetime import date

import pytest

from core.what_if import BaselineMetrics, simulate_behavioral_scenario


def _sample_baseline(capacity: int = 20000) -> BaselineMetrics:
    return BaselineMetrics(
        cinema_key=1,
        cinema_name="CGV Landmark 81 (CN01)",
        start_date=date(2026, 9, 1),
        end_date=date(2026, 9, 30),
        data_days=30,
        max_observed_date=date(2026, 9, 30),
        ticket_revenue_clean=1_000_000_000.0,
        ticket_qty_clean=10_000,
        atp_clean=100_000.0,
        fnb_revenue_clean=300_000_000.0,
        available_showtime_capacity=capacity,
        showtime_count=100,
        showtime_qty_clean=10_000,
        weighted_occupancy=10_000 / capacity if capacity > 0 else None,
        ticket_txn_count=5_000,
        fnb_txn_count=2_000,
        attach_rate=0.40,
        avg_fnb_revenue_per_fnb_txn=150_000.0,
        spp_clean=60_000.0,
    )


def test_behavioral_zero_changes_reproduce_baseline() -> None:
    base = _sample_baseline()
    res = simulate_behavioral_scenario(base)
    assert res.validation_status == "VALID"
    sm = res.scenario_metrics
    assert sm["ticket_revenue_clean"] == pytest.approx(base.ticket_revenue_clean, rel=1e-9)
    assert sm["fnb_revenue_clean"] == pytest.approx(base.fnb_revenue_clean, rel=1e-9)
    assert sm["total_revenue_clean"] == pytest.approx(base.ticket_revenue_clean + base.fnb_revenue_clean, rel=1e-9)
    assert sm["attach_rate"] == pytest.approx(base.attach_rate, rel=1e-9)
    assert sm["ticket_qty_clean"] == base.ticket_qty_clean


def test_behavioral_weights_must_sum_to_one() -> None:
    base = _sample_baseline()
    with pytest.raises(ValueError, match="100%"):
        simulate_behavioral_scenario(
            base,
            weight_always_fnb=0.50,
            weight_never_fnb=0.30,
            weight_price_sensitive=0.30,
        )


def test_behavioral_price_increase_reduces_fnb_and_demand_monotonically() -> None:
    base = _sample_baseline()
    res_low = simulate_behavioral_scenario(
        base,
        price_change_pct=0.10,
        sensitivity_ticket_to_fnb=0.80,
        ticket_demand_elasticity=0.50,
    )
    res_high = simulate_behavioral_scenario(
        base,
        price_change_pct=0.25,
        sensitivity_ticket_to_fnb=0.80,
        ticket_demand_elasticity=0.50,
    )
    assert res_low.scenario_metrics["attach_rate"] <= base.attach_rate
    assert res_high.scenario_metrics["attach_rate"] <= res_low.scenario_metrics["attach_rate"]
    assert 0.0 <= res_high.scenario_metrics["group_c_fnb_prob"] <= 1.0
    assert res_high.scenario_metrics["ticket_qty_clean"] < res_low.scenario_metrics["ticket_qty_clean"]
    assert res_high.scenario_metrics["fnb_revenue_clean"] < base.fnb_revenue_clean
    assert (
        res_high.scenario_metrics["total_revenue_clean"]
        == pytest.approx(
            res_high.scenario_metrics["ticket_revenue_clean"]
            + res_high.scenario_metrics["fnb_revenue_clean"],
            rel=1e-9,
        )
    )


def test_behavioral_capacity_constraint_enforced() -> None:
    base = _sample_baseline(capacity=11_000)
    res = simulate_behavioral_scenario(
        base,
        price_change_pct=-0.10,
        volume_change_pct=0.30,  # 13,000 vé > 11,000 sức chứa
    )
    assert res.validation_status == "CAPACITY_EXCEEDED"
    assert res.scenario_metrics["feasible_ticket_qty"] == 11_000
    assert res.scenario_metrics["unmet_demand_tickets"] == 2_000
    assert res.scenario_metrics["occupancy"] == pytest.approx(1.0)
