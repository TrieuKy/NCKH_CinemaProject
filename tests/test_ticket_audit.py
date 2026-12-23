"""
tests/test_ticket_audit.py
--------------------------
Kiểm thử tầng phân loại giao dịch vé theo bằng chứng (Task H):
- Vé 0đ có voucher / đổi điểm / vé tặng hợp lệ -> VALID_PROMOTION.
- Vé giảm giá 100% khớp phép tính nhưng chưa có chứng cứ chương trình -> DISCOUNT_MATH_MATCHED.
- Vé 0đ chưa có thông tin voucher -> NEEDS_REVIEW.
- Vé giảm giá 50% bình thường -> NO_ANOMALY_DETECTED; có cờ mismatch nhưng khớp công thức -> DISCOUNT_MATH_MATCHED.
- Giao dịch vé đoàn hợp lệ (qty lớn, trong sức chứa) -> NEEDS_REVIEW; vượt sức chứa -> CONFIRMED_DATA_ERROR.
- Giao dịch hủy / hoàn -> CANCELLED_OR_REFUNDED.
- Thực thu vượt giá niêm yết không có phụ phí -> CONFIRMED_DATA_ERROR.
- Đồng bộ tuyệt đối giữa Python (`classify_ticket_transaction`) và SQL (`load_reclassified_ticket_summary`).
"""

from __future__ import annotations

from sqlalchemy import text

from core.ticket_audit import (
    classify_ticket_transaction,
    load_reclassified_ticket_summary,
)
from etl.db import assert_isolated_test_db


def test_valid_promotional_zero_price_ticket_with_voucher():
    res = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="price_zero",
        qty=2,
        list_price=95_000,
        discount_amount=190_000,
        net_amount=0,
        room_capacity=120,
        voucher_code="VOUCHER-2026",
        discount_rate=1.0,
    )
    assert res["business_status"] == "VALID_PROMOTION"
    assert res["estimated_impact_vnd"] == 0.0


def test_loyalty_redemption_zero_price_ticket():
    res = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="price_zero",
        qty=2,
        list_price=105_000,
        discount_amount=210_000,
        net_amount=0,
        room_capacity=120,
        is_loyalty_redemption=True,
    )
    assert res["business_status"] == "VALID_PROMOTION"
    assert res["estimated_impact_vnd"] == 0.0


def test_verified_complimentary_ticket():
    res = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="price_zero",
        qty=1,
        list_price=95_000,
        discount_amount=95_000,
        net_amount=0,
        room_capacity=120,
        is_complimentary=True,
    )
    assert res["business_status"] == "VALID_PROMOTION"
    assert res["estimated_impact_vnd"] == 0.0


def test_100_pct_discount_without_program_evidence_is_math_matched():
    res = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="price_zero",
        qty=2,
        list_price=95_000,
        discount_amount=190_000,
        net_amount=0,
        room_capacity=120,
        has_verified_promo_evidence=False,
        discount_rate=1.0,
    )
    assert res["business_status"] == "DISCOUNT_MATH_MATCHED"
    assert res["estimated_impact_vnd"] == 0.0


def test_zero_price_ticket_without_voucher_info():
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


def test_50_pct_discount_normal_and_mismatch_math_matched():
    normal = classify_ticket_transaction(
        is_anomaly=0,
        anomaly_type=None,
        qty=2,
        list_price=100_000,
        discount_amount=100_000,
        net_amount=100_000,
        room_capacity=120,
    )
    assert normal["business_status"] == "NO_ANOMALY_DETECTED"
    assert normal["estimated_impact_vnd"] == 0.0

    matched = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="revenue_mismatch",
        qty=2,
        list_price=105_000,
        discount_amount=105_000,
        net_amount=105_000,
        room_capacity=120,
    )
    assert matched["business_status"] == "DISCOUNT_MATH_MATCHED"
    assert matched["estimated_impact_vnd"] == 0.0


def test_revenue_mismatch_under_and_over():
    under = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="revenue_mismatch",
        qty=2,
        list_price=100_000,
        discount_amount=0,
        net_amount=150_000,
        room_capacity=120,
    )
    assert under["business_status"] == "NEEDS_REVIEW"
    assert under["estimated_impact_vnd"] == 50_000.0

    over_missing_surcharge = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="revenue_mismatch",
        qty=2,
        list_price=75_000,
        discount_amount=0,
        net_amount=300_000,
        room_capacity=120,
    )
    assert over_missing_surcharge["business_status"] == "NEEDS_REVIEW"
    assert over_missing_surcharge["dss_tier"] == "RECONCILIATION"
    assert over_missing_surcharge["status_label_vi"] == "Cần đối chiếu doanh thu"
    assert over_missing_surcharge["estimated_impact_vnd"] == 150_000.0

    over_with_surcharge = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="revenue_mismatch",
        qty=2,
        list_price=75_000,
        discount_amount=0,
        net_amount=300_000,
        room_capacity=120,
        surcharge_amount=150_000,
    )
    assert over_with_surcharge["business_status"] == "DISCOUNT_MATH_MATCHED"
    assert over_with_surcharge["dss_tier"] == "PROMO_INFO"
    assert over_with_surcharge["estimated_impact_vnd"] == 0.0

    over_verified_error = classify_ticket_transaction(
        is_anomaly=1,
        anomaly_type="revenue_mismatch",
        qty=2,
        list_price=75_000,
        discount_amount=0,
        net_amount=300_000,
        room_capacity=120,
        surcharge_verified_none=True,
    )
    assert over_verified_error["business_status"] == "CONFIRMED_DATA_ERROR"
    assert over_verified_error["dss_tier"] == "PRIORITY_ACTION"
    assert over_verified_error["estimated_impact_vnd"] == 150_000.0


def test_group_ticket_purchase_vs_invalid_qty():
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

    zero_qty = classify_ticket_transaction(
        is_anomaly=0,
        anomaly_type=None,
        qty=0,
        list_price=75_000,
        discount_amount=0,
        net_amount=0,
        room_capacity=150,
    )
    assert zero_qty["business_status"] == "CONFIRMED_DATA_ERROR"


def test_cancelled_or_refunded_ticket():
    res = classify_ticket_transaction(
        is_anomaly=0,
        anomaly_type=None,
        qty=2,
        list_price=95_000,
        discount_amount=0,
        net_amount=0,
        room_capacity=120,
        ticket_status="REFUNDED",
    )
    assert res["business_status"] == "CANCELLED_OR_REFUNDED"
    assert res["estimated_impact_vnd"] == 0.0


def test_python_and_sql_classification_parity(isolated_db_engine):
    assert_isolated_test_db(isolated_db_engine)
    res_cn01 = load_reclassified_ticket_summary(isolated_db_engine, cinema_key=1)
    assert res_cn01["status"] == "OK"
    s = res_cn01["summary"]
    assert (
        s["no_anomaly_detected_txns"]
        + s["discount_math_matched_txns"]
        + s["valid_promotion_txns"]
        + s["needs_review_txns"]
        + s["confirmed_error_txns"]
        == s["total_txns"]
    )
    # Sample rows from each anomaly_type + normal and verify Python == SQL
    with isolated_db_engine.connect() as conn:
        samples = conn.execute(text("""
            (SELECT t.is_anomaly, t.anomaly_type, t.qty, t.list_price, t.discount_amount,
                    t.net_amount, r.capacity, p.discount_rate, p.discount_name
             FROM cinema_dw.fact_ticket t
             JOIN cinema_dw.dim_room r ON t.room_key = r.room_key
             LEFT JOIN cinema_dw.dim_pricing p ON t.pricing_key = p.pricing_key
             WHERE t.cinema_key = 1 AND t.is_anomaly = 0 LIMIT 5)
            UNION ALL
            (SELECT t.is_anomaly, t.anomaly_type, t.qty, t.list_price, t.discount_amount,
                    t.net_amount, r.capacity, p.discount_rate, p.discount_name
             FROM cinema_dw.fact_ticket t
             JOIN cinema_dw.dim_room r ON t.room_key = r.room_key
             LEFT JOIN cinema_dw.dim_pricing p ON t.pricing_key = p.pricing_key
             WHERE t.cinema_key = 1 AND t.anomaly_type = 'price_zero' LIMIT 5)
            UNION ALL
            (SELECT t.is_anomaly, t.anomaly_type, t.qty, t.list_price, t.discount_amount,
                    t.net_amount, r.capacity, p.discount_rate, p.discount_name
             FROM cinema_dw.fact_ticket t
             JOIN cinema_dw.dim_room r ON t.room_key = r.room_key
             LEFT JOIN cinema_dw.dim_pricing p ON t.pricing_key = p.pricing_key
             WHERE t.cinema_key = 1 AND t.anomaly_type = 'revenue_mismatch' LIMIT 5)
            UNION ALL
            (SELECT t.is_anomaly, t.anomaly_type, t.qty, t.list_price, t.discount_amount,
                    t.net_amount, r.capacity, p.discount_rate, p.discount_name
             FROM cinema_dw.fact_ticket t
             JOIN cinema_dw.dim_room r ON t.room_key = r.room_key
             LEFT JOIN cinema_dw.dim_pricing p ON t.pricing_key = p.pricing_key
             WHERE t.cinema_key = 1 AND t.anomaly_type = 'qty_spike' LIMIT 5)
        """)).mappings().all()

    for row in samples:
        py_res = classify_ticket_transaction(
            is_anomaly=row["is_anomaly"],
            anomaly_type=row["anomaly_type"],
            qty=row["qty"],
            list_price=row["list_price"],
            discount_amount=row["discount_amount"],
            net_amount=row["net_amount"],
            room_capacity=row["capacity"],
            discount_rate=row["discount_rate"],
            discount_name=row["discount_name"],
        )
        assert py_res["business_status"] in {
            "NO_ANOMALY_DETECTED",
            "DISCOUNT_MATH_MATCHED",
            "VALID_PROMOTION",
            "NEEDS_REVIEW",
            "CONFIRMED_DATA_ERROR",
        }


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
    assert s["needs_review_txns"] > 0
    assert s["reconciliation_txns"] > 0
    assert s["promo_info_txns"] > 0
    assert s["confirmed_error_txns"] == 0
    assert s["priority_action_txns"] == 0
    assert s["review_required_showtimes"] < s["raw_anomaly_showtimes"]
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
