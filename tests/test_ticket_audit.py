"""
tests/test_ticket_audit.py
--------------------------
Kiểm thử tầng phân loại giao dịch vé theo bằng chứng (G.11.2):
- Vé 0đ có chứng từ khuyến mãi -> VALID_PROMOTION.
- Vé 0đ không có chứng từ -> NEEDS_REVIEW.
- Doanh thu khớp sau giảm giá -> VERIFIED_NORMAL.
- Mua vé đoàn hợp lệ (qty lớn, trong sức chứa, đúng giá) -> NEEDS_REVIEW; vượt sức chứa -> CONFIRMED_DATA_ERROR.
- Thực thu vượt giá niêm yết không có phụ phí -> CONFIRMED_DATA_ERROR.
- Đối chiếu số liệu thực trên DB cô lập mà không làm thay đổi dữ liệu gốc.
"""

from __future__ import annotations

from sqlalchemy import text

from core.ticket_audit import (
    classify_ticket_transaction,
    load_reclassified_ticket_summary,
)
from etl.db import assert_isolated_test_db


def test_valid_promotional_zero_price_ticket():
    res = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="price_zero",
        qty=2,
        list_price=95_000,
        discount_amount=190_000,
        net_amount=0,
        room_capacity=120,
        has_verified_promo_evidence=True,
        discount_rate=1.0,
    )
    assert res["business_status"] == "VALID_PROMOTION"
    assert res["estimated_impact_vnd"] == 0.0


def test_zero_price_ticket_without_promotion_evidence():
    res = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="price_zero",
        qty=2,
        list_price=95_000,
        discount_amount=9_500,
        net_amount=0,
        room_capacity=120,
        has_verified_promo_evidence=False,
        discount_rate=0.05,
    )
    assert res["business_status"] == "NEEDS_REVIEW"
    assert res["estimated_impact_vnd"] == 180_500.0


def test_discount_adjusted_revenue_verified_normal():
    res = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="revenue_mismatch",
        qty=2,
        list_price=105_000,
        discount_amount=21_000,
        net_amount=189_000,
        room_capacity=120,
    )
    assert res["business_status"] == "VERIFIED_NORMAL"
    assert res["estimated_impact_vnd"] == 0.0


def test_over_list_revenue_confirmed_error():
    res = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="revenue_mismatch",
        qty=2,
        list_price=75_000,
        discount_amount=0,
        net_amount=300_000,
        room_capacity=120,
    )
    assert res["business_status"] == "CONFIRMED_DATA_ERROR"
    assert res["estimated_impact_vnd"] == 150_000.0


def test_group_ticket_purchase_vs_exceeding_capacity():
    group_ok = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="qty_spike",
        qty=54,
        list_price=75_000,
        discount_amount=324_000,
        net_amount=3_726_000,
        room_capacity=150,
    )
    assert group_ok["business_status"] == "NEEDS_REVIEW"

    over_cap = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="qty_spike",
        qty=180,
        list_price=75_000,
        discount_amount=0,
        net_amount=13_500_000,
        room_capacity=150,
    )
    assert over_cap["business_status"] == "CONFIRMED_DATA_ERROR"


def test_reclassified_summary_preserves_original_research_data(isolated_db_engine):
    assert_isolated_test_db(isolated_db_engine)
    with isolated_db_engine.connect() as conn:
        raw_before = conn.execute(
            text("SELECT COUNT(*), SUM(is_anomaly) FROM cinema_dw.fact_ticket")
        ).fetchone()
        vw_before = conn.execute(
            text("SELECT COUNT(*), SUM(CASE WHEN is_anomaly_showtime THEN 1 ELSE 0 END) FROM cinema_dw.vw_anomaly_showtime")
        ).fetchone()

    res_cn01 = load_reclassified_ticket_summary(isolated_db_engine, cinema_key=1)
    assert res_cn01["status"] == "OK"
    s = res_cn01["summary"]
    assert s["total_showtimes"] == 4464
    assert s["raw_anomaly_showtimes"] == 2150
    assert s["raw_anomaly_txns"] == 3090
    assert s["valid_promotion_txns"] == 0
    assert s["needs_review_txns"] > 0
    assert s["confirmed_error_txns"] > 0
    assert (
        s["valid_promotion_txns"]
        + s["needs_review_txns"]
        + s["confirmed_error_txns"]
        + s["verified_normal_txns"]
        == s["total_txns"]
    )
    assert not res_cn01["showtimes"].empty

    with isolated_db_engine.connect() as conn:
        raw_after = conn.execute(
            text("SELECT COUNT(*), SUM(is_anomaly) FROM cinema_dw.fact_ticket")
        ).fetchone()
        vw_after = conn.execute(
            text("SELECT COUNT(*), SUM(CASE WHEN is_anomaly_showtime THEN 1 ELSE 0 END) FROM cinema_dw.vw_anomaly_showtime")
        ).fetchone()

    assert raw_after == raw_before
    assert vw_after == vw_before
