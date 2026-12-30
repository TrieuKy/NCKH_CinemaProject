"""
core/ticket_audit.py
--------------------
Tầng phân loại giao dịch vé dựa trên đặc trưng quan sát được (Evidence-based Ticket Audit Layer, Task H.2).

Nguyên tắc khoa học & bảo toàn dữ liệu:
- KHÔNG sửa đổi hay xóa bản ghi gốc trong `cinema_dw.fact_ticket`, cờ `is_anomaly`, `anomaly_type`,
  hoặc kết quả nghiên cứu lịch sử trong `cinema_dw.vw_anomaly_showtime`.
- Phân loại hoàn toàn dựa trên các đặc trưng quan sát được (`qty`, `capacity`, `list_price`,
  `discount_amount`, `net_amount`, `pricing`), KHÔNG phụ thuộc nhãn tổng hợp `is_anomaly` / `anomaly_type`.
- Ngưỡng vé đoàn quan sát được: `GROUP_QTY_THRESHOLD = 10` (`10 <= qty <= room_capacity`).
- Chỉ giữ `is_anomaly` / `anomaly_type` trong hàm đánh giá riêng `evaluate_rules_vs_synthetic_labels`
  để đo Precision / Recall giữa quy tắc quan sát và nhãn tổng hợp.
"""

from __future__ import annotations

from typing import Any, Dict, Optional
import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

GROUP_QTY_THRESHOLD = 10
REVENUE_DIFF_TOLERANCE_VND = 100.0

BUSINESS_STATUSES = (
    "NO_ANOMALY_DETECTED",
    "DISCOUNT_MATH_MATCHED",
    "VALID_PROMOTION",
    "NEEDS_REVIEW",
    "CONFIRMED_DATA_ERROR",
    "CANCELLED_OR_REFUNDED",
)

STATUS_LABELS_VI = {
    "NO_ANOMALY_DETECTED": "Không phát hiện sai lệch",
    "DISCOUNT_MATH_MATCHED": "Giảm giá khớp số liệu",
    "VALID_PROMOTION": "Khuyến mãi đã xác minh",
    "NEEDS_REVIEW": "Cần xác minh",
    "CONFIRMED_DATA_ERROR": "Sai lệch dữ liệu được xác nhận",
    "CANCELLED_OR_REFUNDED": "Vé bị hủy / hoàn",
}

_CANCELLED_STATUSES = frozenset({"cancelled", "canceled", "refunded", "void", "huy", "hoan"})


def classify_ticket_transaction(
    *,
    qty: int,
    list_price: float,
    discount_amount: float,
    net_amount: float,
    room_capacity: Optional[int] = None,
    has_verified_promo_evidence: bool = False,
    discount_rate: Optional[float] = None,
    discount_name: Optional[str] = None,
    promo_code: Optional[str] = None,
    voucher_code: Optional[str] = None,
    is_loyalty_redemption: bool = False,
    is_complimentary: bool = False,
    ticket_status: Optional[str] = None,
    surcharge_amount: Optional[float] = None,
    surcharge_verified_none: bool = False,
    is_audited_error: bool = False,
) -> Dict[str, Any]:
    """
    Phân loại một giao dịch vé chỉ dựa trên đặc trưng quan sát được (`qty`, `room_capacity`,
    `list_price`, `discount_amount`, `net_amount`, thông tin `pricing`/chứng từ), không dùng
    `is_anomaly` hay `anomaly_type`.

    Trả về dict gồm `business_status`, `dss_tier`, `audit_category`, `status_label_vi`,
    `reason_vi`, `estimated_impact_vnd`.
    """
    status_norm = (ticket_status or "").strip().lower()
    if status_norm in _CANCELLED_STATUSES:
        return {
            "business_status": "CANCELLED_OR_REFUNDED",
            "dss_tier": "NORMAL",
            "audit_category": "CANCELLED_OR_REFUNDED",
            "status_label_vi": STATUS_LABELS_VI["CANCELLED_OR_REFUNDED"],
            "reason_vi": "Vé đã bị hủy hoặc hoàn theo trạng thái nguồn.",
            "estimated_impact_vnd": 0.0,
        }

    qty_i = int(qty or 0)
    lp = float(list_price or 0.0)
    disc = float(discount_amount or 0.0)
    net = float(net_amount or 0.0)
    expected_net = lp * qty_i - disc
    diff = abs(net - expected_net)

    # 1. Sai dữ liệu về mặt cấu trúc (miền giá trị hoặc vượt sức chứa phòng)
    if qty_i <= 0 or lp < 0 or net < 0:
        return {
            "business_status": "CONFIRMED_DATA_ERROR",
            "dss_tier": "PRIORITY_ACTION",
            "audit_category": "STRUCTURAL_ERROR",
            "status_label_vi": STATUS_LABELS_VI["CONFIRMED_DATA_ERROR"],
            "reason_vi": "Sai dữ liệu cấu trúc: số lượng hoặc số tiền âm/không hợp lệ.",
            "estimated_impact_vnd": abs(expected_net - net),
        }
    if room_capacity is not None and room_capacity > 0 and qty_i > int(room_capacity):
        return {
            "business_status": "CONFIRMED_DATA_ERROR",
            "dss_tier": "PRIORITY_ACTION",
            "audit_category": "STRUCTURAL_ERROR",
            "status_label_vi": STATUS_LABELS_VI["CONFIRMED_DATA_ERROR"],
            "reason_vi": f"Sai dữ liệu cấu trúc: số lượng vé ({qty_i}) vượt sức chứa phòng ({int(room_capacity)}).",
            "estimated_impact_vnd": max(0.0, lp * qty_i),
        }

    has_program_source = (
        bool(has_verified_promo_evidence)
        or bool(is_loyalty_redemption)
        or bool(is_complimentary)
        or bool((promo_code or "").strip())
        or bool((voucher_code or "").strip())
        or (
            discount_rate is not None
            and float(discount_rate) >= 0.9999
            and disc >= lp * qty_i - REVENUE_DIFF_TOLERANCE_VND
            and bool((discount_name or "").strip())
        )
    )
    full_discount_math = (
        (disc >= lp * qty_i - REVENUE_DIFF_TOLERANCE_VND and lp * qty_i > 0)
        or (
            discount_rate is not None
            and float(discount_rate) >= 0.9999
            and disc >= lp * qty_i - REVENUE_DIFF_TOLERANCE_VND
        )
    )

    # 2. Vé giá 0đ (net_amount = 0 và list_price > 0)
    if net == 0 and lp > 0:
        if has_program_source:
            return {
                "business_status": "VALID_PROMOTION",
                "dss_tier": "PROMO_INFO",
                "audit_category": "VERIFIED_PROMOTION",
                "status_label_vi": STATUS_LABELS_VI["VALID_PROMOTION"],
                "reason_vi": "Vé giá 0đ có chứng từ đổi điểm/voucher/khuyến mãi đã xác minh.",
                "estimated_impact_vnd": 0.0,
            }
        if full_discount_math:
            return {
                "business_status": "DISCOUNT_MATH_MATCHED",
                "dss_tier": "PROMO_INFO",
                "audit_category": "PROMO_INFO_MISSING",
                "status_label_vi": STATUS_LABELS_VI["DISCOUNT_MATH_MATCHED"],
                "reason_vi": "Tiền thực thu 0đ khớp phép tính giảm giá 100%, nhưng chưa xác định nguồn chương trình/voucher.",
                "estimated_impact_vnd": 0.0,
            }
        return {
            "business_status": "NEEDS_REVIEW",
            "dss_tier": "PROMO_INFO",
            "audit_category": "PROMO_INFO_MISSING",
            "status_label_vi": "Thông tin khuyến mãi cần bổ sung",
            "reason_vi": "Vé ghi nhận 0đ; nguồn dữ liệu chưa có chứng từ voucher/đổi điểm (không mặc định là lỗi).",
            "estimated_impact_vnd": max(0.0, expected_net),
        }

    # 3. Lệch doanh thu (ABS(net - (list * qty - discount)) > 100)
    if diff > REVENUE_DIFF_TOLERANCE_VND:
        surcharge = float(surcharge_amount or 0.0)
        diff_with_surcharge = abs(net - (expected_net + surcharge))
        if surcharge_amount is not None and diff_with_surcharge <= REVENUE_DIFF_TOLERANCE_VND:
            if has_program_source:
                return {
                    "business_status": "VALID_PROMOTION",
                    "dss_tier": "PROMO_INFO",
                    "audit_category": "VERIFIED_PROMOTION",
                    "status_label_vi": STATUS_LABELS_VI["VALID_PROMOTION"],
                    "reason_vi": "Doanh thu thực thu khớp phép tính sau giảm giá/phụ phí và có nguồn ưu đãi đã xác minh.",
                    "estimated_impact_vnd": 0.0,
                }
            return {
                "business_status": "DISCOUNT_MATH_MATCHED",
                "dss_tier": "PROMO_INFO",
                "audit_category": "PROMO_INFO_MISSING",
                "status_label_vi": STATUS_LABELS_VI["DISCOUNT_MATH_MATCHED"],
                "reason_vi": "Doanh thu thực thu khớp phép tính sau giảm giá/phụ phí (chưa đối chiếu mã chương trình).",
                "estimated_impact_vnd": 0.0,
            }
        if net > lp * qty_i + REVENUE_DIFF_TOLERANCE_VND:
            if is_audited_error or surcharge_verified_none:
                return {
                    "business_status": "CONFIRMED_DATA_ERROR",
                    "dss_tier": "PRIORITY_ACTION",
                    "audit_category": "CONFIRMED_AUDIT_ERROR",
                    "status_label_vi": STATUS_LABELS_VI["CONFIRMED_DATA_ERROR"],
                    "reason_vi": "Lỗi đã đối soát và xác nhận: thực thu vượt giá niêm yết khi đã xác minh không có phụ phí.",
                    "estimated_impact_vnd": abs(net - expected_net),
                }
            return {
                "business_status": "NEEDS_REVIEW",
                "dss_tier": "RECONCILIATION",
                "audit_category": "CALCULATION_MISMATCH",
                "status_label_vi": "Cần đối chiếu doanh thu",
                "reason_vi": (
                    "Thực thu cao hơn giá niêm yết nhưng thiếu thông tin phụ phí, giá bán theo thời điểm "
                    "hoặc thành phần thu bổ sung — cần đối chiếu doanh thu."
                ),
                "estimated_impact_vnd": abs(net - expected_net),
            }
        return {
            "business_status": "NEEDS_REVIEW",
            "dss_tier": "RECONCILIATION",
            "audit_category": "CALCULATION_MISMATCH",
            "status_label_vi": "Cần đối chiếu doanh thu",
            "reason_vi": "Doanh thu chưa khớp giá sau giảm giá, cần đối chiếu POS/voucher.",
            "estimated_impact_vnd": abs(expected_net - net),
        }

    # 4. Nhóm vé đoàn (qty >= GROUP_QTY_THRESHOLD và <= sức chứa phòng)
    in_capacity = room_capacity is None or room_capacity <= 0 or qty_i <= int(room_capacity)
    if qty_i >= GROUP_QTY_THRESHOLD and in_capacity:
        return {
            "business_status": "NEEDS_REVIEW",
            "dss_tier": "RECONCILIATION",
            "audit_category": "STATISTICAL_FLAG",
            "status_label_vi": "Cần đối chiếu (vé đoàn)",
            "reason_vi": (
                f"Giao dịch số lượng lớn (>= {GROUP_QTY_THRESHOLD} vé, trong sức chứa phòng) "
                "khớp đơn giá, có khả năng là đặt vé đoàn — cần xác minh."
            ),
            "estimated_impact_vnd": max(0.0, net),
        }

    # 5. Không phát hiện sai lệch theo quy tắc quan sát được
    return {
        "business_status": "NO_ANOMALY_DETECTED",
        "dss_tier": "NORMAL",
        "audit_category": "NO_ANOMALY_DETECTED",
        "status_label_vi": STATUS_LABELS_VI["NO_ANOMALY_DETECTED"],
        "reason_vi": "Không phát hiện sai lệch theo quy tắc kiểm tra hiện hành (chưa xác nhận đối soát thủ công).",
        "estimated_impact_vnd": 0.0,
    }


def _build_date_cinema_filter(
    cinema_key: Optional[int],
    start_date: Any,
    end_date: Any,
) -> tuple[str, Dict[str, Any]]:
    clauses = ["1=1"]
    params: Dict[str, Any] = {}
    if cinema_key is not None:
        clauses.append("t.cinema_key = :cinema_key")
        params["cinema_key"] = int(cinema_key)
    if start_date is not None and end_date is not None:
        clauses.append("d.full_date BETWEEN :start_date AND :end_date")
        params["start_date"] = start_date
        params["end_date"] = end_date
    return " AND ".join(clauses), params


def load_reclassified_ticket_summary(
    engine: Engine,
    *,
    cinema_key: Optional[int] = None,
    start_date=None,
    end_date=None,
) -> Dict[str, Any]:
    """
    Thống kê phân loại lại ở mức giao dịch và mức suất chiếu từ `fact_ticket`
    chỉ bằng đặc trưng quan sát được (không dùng `is_anomaly` / `anomaly_type`),
    và KHÔNG làm thay đổi dữ liệu gốc.
    """
    where_sql, params = _build_date_cinema_filter(cinema_key, start_date, end_date)

    # Phân loại bằng SQL tương đương hoàn toàn với `classify_ticket_transaction`
    status_expr = f"""
        CASE
            WHEN t.qty <= 0 OR t.list_price < 0 OR t.net_amount < 0 OR t.qty > r.capacity
                THEN 'CONFIRMED_DATA_ERROR'
            WHEN t.net_amount = 0 AND t.list_price > 0
                THEN CASE
                    WHEN COALESCE(p.discount_rate, 0) >= 0.9999
                         AND t.discount_amount >= (t.list_price * t.qty - {REVENUE_DIFF_TOLERANCE_VND})
                         AND NULLIF(TRIM(COALESCE(p.discount_name, '')), '') IS NOT NULL
                        THEN 'VALID_PROMOTION'
                    WHEN t.list_price * t.qty > 0
                         AND t.discount_amount >= (t.list_price * t.qty - {REVENUE_DIFF_TOLERANCE_VND})
                        THEN 'DISCOUNT_MATH_MATCHED'
                    ELSE 'NEEDS_REVIEW'
                END
            WHEN ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount)) > {REVENUE_DIFF_TOLERANCE_VND}
                THEN 'NEEDS_REVIEW'
            WHEN t.qty >= {GROUP_QTY_THRESHOLD} AND t.qty <= r.capacity
                THEN 'NEEDS_REVIEW'
            ELSE 'NO_ANOMALY_DETECTED'
        END
    """

    tier_expr = f"""
        CASE
            WHEN t.qty <= 0 OR t.list_price < 0 OR t.net_amount < 0 OR t.qty > r.capacity
                THEN 'PRIORITY_ACTION'
            WHEN t.net_amount = 0 AND t.list_price > 0
                THEN 'PROMO_INFO'
            WHEN ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount)) > {REVENUE_DIFF_TOLERANCE_VND}
                THEN 'RECONCILIATION'
            WHEN t.qty >= {GROUP_QTY_THRESHOLD} AND t.qty <= r.capacity
                THEN 'RECONCILIATION'
            ELSE 'NORMAL'
        END
    """

    impact_expr = f"""
        CASE
            WHEN t.qty <= 0 OR t.list_price < 0 OR t.net_amount < 0
                THEN ABS((t.list_price * t.qty - t.discount_amount) - t.net_amount)
            WHEN t.qty > r.capacity
                THEN GREATEST(0, t.list_price * t.qty)
            WHEN t.net_amount = 0 AND t.list_price > 0
                THEN CASE
                    WHEN t.list_price * t.qty > 0
                         AND t.discount_amount >= (t.list_price * t.qty - {REVENUE_DIFF_TOLERANCE_VND})
                        THEN 0
                    ELSE GREATEST(0, t.list_price * t.qty - t.discount_amount)
                END
            WHEN ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount)) > {REVENUE_DIFF_TOLERANCE_VND}
                THEN ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount))
            WHEN t.qty >= {GROUP_QTY_THRESHOLD} AND t.qty <= r.capacity
                THEN GREATEST(0, t.net_amount)
            ELSE 0
        END
    """

    sql_summary = text(f"""
        WITH classified AS (
            SELECT
                t.txn_id,
                t.date_key,
                t.time_key,
                t.cinema_key,
                t.room_key,
                t.movie_key,
                t.net_amount,
                t.list_price,
                t.discount_amount,
                t.qty,
                r.capacity,
                (t.net_amount = 0 AND t.list_price > 0) AS is_zero_price_rule,
                (ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount)) > {REVENUE_DIFF_TOLERANCE_VND}) AS is_rev_diff_rule,
                (t.qty >= {GROUP_QTY_THRESHOLD} AND t.qty <= r.capacity) AS is_group_qty_rule,
                {status_expr} AS business_status,
                {tier_expr} AS dss_tier,
                {impact_expr} AS estimated_impact_vnd
            FROM cinema_dw.fact_ticket t
            JOIN cinema_dw.dim_date d ON t.date_key = d.date_key
            JOIN cinema_dw.dim_room r ON t.room_key = r.room_key
            LEFT JOIN cinema_dw.dim_pricing p ON t.pricing_key = p.pricing_key
            WHERE {where_sql}
        ),
        showtime_agg AS (
            SELECT
                date_key, time_key, cinema_key, room_key, movie_key,
                COUNT(DISTINCT txn_id) AS total_txns,
                COUNT(DISTINCT CASE WHEN business_status = 'NEEDS_REVIEW' THEN txn_id END) AS needs_review_txns,
                COUNT(DISTINCT CASE WHEN business_status = 'CONFIRMED_DATA_ERROR' THEN txn_id END) AS confirmed_error_txns,
                COUNT(DISTINCT CASE WHEN business_status = 'VALID_PROMOTION' THEN txn_id END) AS valid_promotion_txns,
                COUNT(DISTINCT CASE WHEN business_status = 'DISCOUNT_MATH_MATCHED' THEN txn_id END) AS discount_math_matched_txns,
                COUNT(DISTINCT CASE WHEN business_status = 'NO_ANOMALY_DETECTED' THEN txn_id END) AS no_anomaly_detected_txns,
                COUNT(DISTINCT CASE WHEN dss_tier = 'PRIORITY_ACTION' THEN txn_id END) AS priority_action_txns,
                COUNT(DISTINCT CASE WHEN dss_tier = 'RECONCILIATION' THEN txn_id END) AS reconciliation_txns,
                COUNT(DISTINCT CASE WHEN dss_tier = 'PROMO_INFO' AND business_status != 'VALID_PROMOTION' THEN txn_id END) AS promo_info_txns
            FROM classified
            GROUP BY date_key, time_key, cinema_key, room_key, movie_key
        )
        SELECT
            (SELECT COUNT(*) FROM classified) AS total_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'VALID_PROMOTION') AS valid_promotion_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'DISCOUNT_MATH_MATCHED') AS discount_math_matched_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'NEEDS_REVIEW') AS needs_review_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'CONFIRMED_DATA_ERROR') AS confirmed_error_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'NO_ANOMALY_DETECTED') AS no_anomaly_detected_txns,
            (SELECT COUNT(*) FROM classified WHERE dss_tier = 'PRIORITY_ACTION') AS priority_action_txns,
            (SELECT COUNT(*) FROM classified WHERE dss_tier = 'RECONCILIATION') AS reconciliation_txns,
            (SELECT COUNT(*) FROM classified WHERE dss_tier = 'PROMO_INFO' AND business_status != 'VALID_PROMOTION') AS promo_info_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'NEEDS_REVIEW' AND is_zero_price_rule) AS unverified_zero_price_txns,
            (SELECT COUNT(*) FROM classified WHERE dss_tier = 'RECONCILIATION' AND is_rev_diff_rule) AS revenue_diff_txns,
            (SELECT COUNT(*) FROM classified WHERE dss_tier = 'RECONCILIATION' AND is_rev_diff_rule AND net_amount > (list_price * qty + {REVENUE_DIFF_TOLERANCE_VND})) AS revenue_over_list_txns,
            (SELECT COUNT(*) FROM classified WHERE dss_tier = 'RECONCILIATION' AND NOT is_rev_diff_rule AND is_group_qty_rule) AS group_qty_txns,
            (SELECT COALESCE(SUM(estimated_impact_vnd), 0) FROM classified WHERE dss_tier IN ('PRIORITY_ACTION', 'RECONCILIATION')) AS estimated_impact_vnd,
            (SELECT COALESCE(SUM(estimated_impact_vnd), 0) FROM classified WHERE dss_tier = 'PROMO_INFO' AND business_status != 'VALID_PROMOTION') AS promo_notional_vnd,
            COUNT(*) AS total_showtimes,
            COUNT(*) FILTER (WHERE priority_action_txns > 0 OR reconciliation_txns > 0) AS review_required_showtimes,
            COUNT(*) FILTER (WHERE priority_action_txns > 0) AS confirmed_error_showtimes,
            COUNT(*) FILTER (WHERE reconciliation_txns > 0) AS reconciliation_showtimes,
            COUNT(*) FILTER (WHERE promo_info_txns > 0) AS promo_info_showtimes,
            COALESCE(SUM(total_txns) FILTER (WHERE priority_action_txns > 0 OR reconciliation_txns > 0), 0) AS affected_showtime_total_txns
        FROM showtime_agg
    """)

    sql_showtimes = text(f"""
        WITH classified AS (
            SELECT
                t.txn_id,
                t.date_key,
                t.time_key,
                t.cinema_key,
                t.room_key,
                t.movie_key,
                (t.net_amount = 0 AND t.list_price > 0) AS is_zero_price_rule,
                (ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount)) > {REVENUE_DIFF_TOLERANCE_VND}) AS is_rev_diff_rule,
                (t.qty >= {GROUP_QTY_THRESHOLD} AND t.qty <= r.capacity) AS is_group_qty_rule,
                {status_expr} AS business_status,
                {tier_expr} AS dss_tier,
                {impact_expr} AS estimated_impact_vnd
            FROM cinema_dw.fact_ticket t
            JOIN cinema_dw.dim_date d ON t.date_key = d.date_key
            JOIN cinema_dw.dim_room r ON t.room_key = r.room_key
            LEFT JOIN cinema_dw.dim_pricing p ON t.pricing_key = p.pricing_key
            WHERE {where_sql}
        )
        SELECT
            dc.cinema_name,
            d.full_date,
            dm.title AS movie_title,
            tm.time_of_day,
            dr.room_name,
            COUNT(DISTINCT c.txn_id) AS total_txns,
            COUNT(DISTINCT CASE WHEN c.business_status = 'NEEDS_REVIEW' THEN c.txn_id END) AS needs_review_txns,
            COUNT(DISTINCT CASE WHEN c.business_status = 'CONFIRMED_DATA_ERROR' THEN c.txn_id END) AS confirmed_error_txns,
            COUNT(DISTINCT CASE WHEN c.dss_tier = 'RECONCILIATION' THEN c.txn_id END) AS reconciliation_txns,
            COUNT(DISTINCT CASE WHEN c.dss_tier = 'PROMO_INFO' AND c.business_status != 'VALID_PROMOTION' THEN c.txn_id END) AS promo_info_txns,
            COUNT(DISTINCT CASE WHEN c.business_status = 'VALID_PROMOTION' THEN c.txn_id END) AS valid_promotion_txns,
            COUNT(DISTINCT CASE WHEN c.business_status = 'DISCOUNT_MATH_MATCHED' THEN c.txn_id END) AS discount_math_matched_txns,
            COUNT(DISTINCT CASE WHEN c.business_status = 'NEEDS_REVIEW' AND c.is_zero_price_rule THEN c.txn_id END) AS unverified_zero_price_txns,
            COUNT(DISTINCT CASE WHEN c.dss_tier = 'RECONCILIATION' AND c.is_rev_diff_rule THEN c.txn_id END) AS revenue_diff_txns,
            COUNT(DISTINCT CASE WHEN c.dss_tier = 'RECONCILIATION' AND NOT c.is_rev_diff_rule AND c.is_group_qty_rule THEN c.txn_id END) AS group_qty_txns,
            COALESCE(SUM(c.estimated_impact_vnd) FILTER (WHERE c.dss_tier IN ('PRIORITY_ACTION', 'RECONCILIATION')), 0) AS estimated_impact_vnd
        FROM classified c
        JOIN cinema_dw.dim_date d ON c.date_key = d.date_key
        JOIN cinema_dw.dim_time tm ON c.time_key = tm.time_key
        JOIN cinema_dw.dim_cinema dc ON c.cinema_key = dc.cinema_key
        JOIN cinema_dw.dim_room dr ON c.room_key = dr.room_key
        JOIN cinema_dw.dim_movie dm ON c.movie_key = dm.movie_key
        GROUP BY dc.cinema_name, d.full_date, dm.title, tm.time_of_day, dr.room_name
        HAVING COUNT(DISTINCT CASE WHEN c.dss_tier IN ('PRIORITY_ACTION', 'RECONCILIATION') THEN c.txn_id END) > 0
        ORDER BY confirmed_error_txns DESC, estimated_impact_vnd DESC, reconciliation_txns DESC, d.full_date DESC
        LIMIT 100
    """)

    with engine.connect() as conn:
        row = conn.execute(sql_summary, params).mappings().first()
        showtimes_df = pd.read_sql(sql_showtimes, conn, params=params)

    if not showtimes_df.empty:
        showtimes_df["full_date"] = pd.to_datetime(showtimes_df["full_date"]).dt.date
        showtimes_df["severity_level"] = showtimes_df.apply(
            lambda r: (
                "CAO"
                if int(r["confirmed_error_txns"]) >= 1
                else ("TRUNG BÌNH" if int(r["reconciliation_txns"]) >= 2 or float(r["estimated_impact_vnd"]) >= 1_000_000 else "THẤP")
            ),
            axis=1,
        )

    summary = dict(row) if row else {}
    return {
        "status": "OK" if int(summary.get("total_showtimes") or 0) > 0 else "NO_DATA",
        "summary": {
            k: (float(v) if k in ("estimated_impact_vnd", "promo_notional_vnd") else int(v or 0))
            for k, v in summary.items()
        },
        "showtimes": showtimes_df,
    }


def _compute_prf1(tp: int, fp: int, fn: int) -> Dict[str, Any]:
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return {
        "tp": int(tp),
        "fp": int(fp),
        "fn": int(fn),
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
    }


def evaluate_rules_vs_synthetic_labels(
    engine: Engine,
    *,
    cinema_key: Optional[int] = None,
    start_date=None,
    end_date=None,
) -> Dict[str, Any]:
    """
    Hàm đánh giá riêng (offline benchmark) đối chiếu bộ quy tắc quan sát được
    với nhãn tổng hợp (`is_anomaly`, `anomaly_type`) trên `fact_ticket`:
    trả về Precision / Recall / F1 tổng thể và theo từng loại (`price_zero`,
    `revenue_mismatch`, `qty_spike`).
    """
    where_sql, params = _build_date_cinema_filter(cinema_key, start_date, end_date)
    sql = text(f"""
        WITH eval AS (
            SELECT
                (t.is_anomaly = 1) AS lbl_any,
                (t.anomaly_type = 'price_zero') AS lbl_zero,
                (t.anomaly_type = 'revenue_mismatch') AS lbl_rev,
                (t.anomaly_type = 'qty_spike') AS lbl_qty,
                (
                    t.qty <= 0
                    OR t.list_price < 0
                    OR t.net_amount < 0
                    OR t.qty > r.capacity
                    OR (t.net_amount = 0 AND t.list_price > 0)
                    OR ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount)) > {REVENUE_DIFF_TOLERANCE_VND}
                    OR (t.qty >= {GROUP_QTY_THRESHOLD} AND t.qty <= r.capacity)
                ) AS rule_any,
                (t.net_amount = 0 AND t.list_price > 0) AS rule_zero,
                (ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount)) > {REVENUE_DIFF_TOLERANCE_VND}) AS rule_rev,
                (t.qty >= {GROUP_QTY_THRESHOLD} AND t.qty <= r.capacity) AS rule_qty
            FROM cinema_dw.fact_ticket t
            JOIN cinema_dw.dim_date d ON t.date_key = d.date_key
            JOIN cinema_dw.dim_room r ON t.room_key = r.room_key
            WHERE {where_sql}
        )
        SELECT
            COUNT(*) AS total_txns,
            COUNT(*) FILTER (WHERE rule_any AND lbl_any) AS any_tp,
            COUNT(*) FILTER (WHERE rule_any AND NOT lbl_any) AS any_fp,
            COUNT(*) FILTER (WHERE NOT rule_any AND lbl_any) AS any_fn,
            COUNT(*) FILTER (WHERE rule_zero AND lbl_zero) AS zero_tp,
            COUNT(*) FILTER (WHERE rule_zero AND NOT lbl_zero) AS zero_fp,
            COUNT(*) FILTER (WHERE NOT rule_zero AND lbl_zero) AS zero_fn,
            COUNT(*) FILTER (WHERE rule_rev AND lbl_rev) AS rev_tp,
            COUNT(*) FILTER (WHERE rule_rev AND NOT lbl_rev) AS rev_fp,
            COUNT(*) FILTER (WHERE NOT rule_rev AND lbl_rev) AS rev_fn,
            COUNT(*) FILTER (WHERE rule_qty AND lbl_qty) AS qty_tp,
            COUNT(*) FILTER (WHERE rule_qty AND NOT lbl_qty) AS qty_fp,
            COUNT(*) FILTER (WHERE NOT rule_qty AND lbl_qty) AS qty_fn
        FROM eval
    """)

    with engine.connect() as conn:
        row = conn.execute(sql, params).mappings().first()

    if not row or int(row["total_txns"] or 0) == 0:
        return {"status": "NO_DATA", "total_txns": 0, "overall": {}, "by_type": {}}

    return {
        "status": "OK",
        "total_txns": int(row["total_txns"]),
        "overall": _compute_prf1(int(row["any_tp"]), int(row["any_fp"]), int(row["any_fn"])),
        "by_type": {
            "price_zero": _compute_prf1(int(row["zero_tp"]), int(row["zero_fp"]), int(row["zero_fn"])),
            "revenue_mismatch": _compute_prf1(int(row["rev_tp"]), int(row["rev_fp"]), int(row["rev_fn"])),
            "qty_spike": _compute_prf1(int(row["qty_tp"]), int(row["qty_fp"]), int(row["qty_fn"])),
        },
    }
