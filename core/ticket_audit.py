"""
core/ticket_audit.py
--------------------
Tầng phân loại giao dịch vé dựa trên bằng chứng (Evidence-based Ticket Audit Layer, Task H).

Nguyên tắc khoa học & bảo toàn dữ liệu:
- KHÔNG sửa đổi hay xóa bản ghi gốc trong `cinema_dw.fact_ticket`, cờ `is_anomaly`, `anomaly_type`,
  hoặc kết quả nghiên cứu lịch sử trong `cinema_dw.vw_anomaly_showtime`.
- Phân tách rõ 6 trạng thái nghiệp vụ:
  - `NO_ANOMALY_DETECTED`: Không phát hiện sai lệch theo bộ quy tắc kiểm tra hiện hành
    (chưa chắc đã được đối soát thủ công).
  - `DISCOUNT_MATH_MATCHED`: Tiền thực thu khớp phép tính sau giảm giá, nhưng chưa đủ chứng từ
    xác minh nguồn chương trình/voucher.
  - `VALID_PROMOTION`: Khuyến mãi đã xác minh (có voucher, đổi điểm, vé tặng hoặc mã ưu đãi
    được đối chiếu).
  - `NEEDS_REVIEW`: Cần xác minh (vé 0đ chưa có chứng từ, chênh lệch doanh thu chưa rõ nguyên nhân,
    hoặc giao dịch số lượng lớn có khả năng là vé đoàn).
  - `CONFIRMED_DATA_ERROR`: Sai lệch dữ liệu được xác nhận bằng bằng chứng rõ ràng (tiền âm,
    số lượng <= 0, vượt sức chứa phòng, hoặc thực thu vượt giá niêm yết không có phụ phí).
  - `CANCELLED_OR_REFUNDED`: Vé bị hủy / hoàn theo trạng thái nguồn.
"""

from __future__ import annotations

from typing import Any, Dict, Optional
import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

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
    is_anomaly: int | bool,
    anomaly_type: Optional[str],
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
    Phân loại một giao dịch vé theo bằng chứng định lượng, không suy diễn lỗi từ ngưỡng thống kê đơn thuần.
    Phân tách rõ: sai dữ liệu cấu trúc, sai lệch phép tính (cần đối chiếu doanh thu),
    cờ cảnh báo thống kê, thông tin khuyến mãi thiếu chứng từ, và lỗi đã đối soát và xác nhận.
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
    anom_flag = bool(int(is_anomaly or 0))
    anom_t = (anomaly_type or "").strip().lower()

    # 1. Sai dữ liệu về mặt cấu trúc (có bằng chứng rõ ràng về miền giá trị hoặc vượt sức chứa phòng)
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

    # 2. Giao dịch không bị gắn cờ bất thường gốc
    if not anom_flag and not anom_t:
        return {
            "business_status": "NO_ANOMALY_DETECTED",
            "dss_tier": "NORMAL",
            "audit_category": "NO_ANOMALY_DETECTED",
            "status_label_vi": STATUS_LABELS_VI["NO_ANOMALY_DETECTED"],
            "reason_vi": "Không phát hiện sai lệch theo quy tắc kiểm tra hiện hành (chưa xác nhận đối soát thủ công).",
            "estimated_impact_vnd": 0.0,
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
            and disc >= lp * qty_i - 100
            and bool((discount_name or "").strip())
        )
    )
    full_discount_math = (
        (disc >= lp * qty_i - 100 and lp * qty_i > 0)
        or (discount_rate is not None and float(discount_rate) >= 0.9999 and disc >= lp * qty_i - 100)
    )

    # 3. Vé giá 0đ (price_zero) — tách khỏi cảnh báo lỗi nghiêm trọng
    if anom_t == "price_zero" or (net == 0 and lp > 0):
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

    # 4. Chênh lệch doanh thu (revenue_mismatch)
    if anom_t == "revenue_mismatch":
        surcharge = float(surcharge_amount or 0.0)
        diff_with_surcharge = abs(net - (expected_net + surcharge))
        if diff <= 100.0 or (surcharge_amount is not None and diff_with_surcharge <= 100.0):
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
                "reason_vi": "Doanh thu thực thu khớp phép tính sau giảm giá (chưa đối chiếu mã chương trình).",
                "estimated_impact_vnd": 0.0,
            }
        if net > lp * qty_i + 100.0:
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

    # 5. Số lượng vé cao bất thường (qty_spike) — cờ cảnh báo thống kê, không suy diễn lỗi
    if anom_t == "qty_spike":
        if diff <= 100.0:
            return {
                "business_status": "NEEDS_REVIEW",
                "dss_tier": "RECONCILIATION",
                "audit_category": "STATISTICAL_FLAG",
                "status_label_vi": "Cần đối chiếu (cờ thống kê)",
                "reason_vi": "Giao dịch số lượng lớn khớp đơn giá, có khả năng là đặt vé đoàn — cần xác minh.",
                "estimated_impact_vnd": max(0.0, net),
            }
        return {
            "business_status": "NEEDS_REVIEW",
            "dss_tier": "RECONCILIATION",
            "audit_category": "CALCULATION_MISMATCH",
            "status_label_vi": "Cần đối chiếu doanh thu",
            "reason_vi": "Giao dịch số lượng lớn kèm chênh lệch doanh thu — cần kiểm tra POS.",
            "estimated_impact_vnd": abs(expected_net - net),
        }

    # Mặc định thận trọng cho cờ kiểm soát khác
    return {
        "business_status": "NEEDS_REVIEW",
        "dss_tier": "RECONCILIATION",
        "audit_category": "STATISTICAL_FLAG",
        "status_label_vi": STATUS_LABELS_VI["NEEDS_REVIEW"],
        "reason_vi": "Giao dịch có cờ kiểm soát cần đối chiếu POS.",
        "estimated_impact_vnd": abs(expected_net - net),
    }


def load_reclassified_ticket_summary(
    engine: Engine,
    *,
    cinema_key: Optional[int] = None,
    start_date=None,
    end_date=None,
) -> Dict[str, Any]:
    """
    Thống kê phân loại lại ở mức giao dịch và mức suất chiếu từ `fact_ticket`
    mà KHÔNG làm thay đổi dữ liệu gốc.
    """
    clauses = ["1=1"]
    params: Dict[str, Any] = {}
    if cinema_key is not None:
        clauses.append("t.cinema_key = :cinema_key")
        params["cinema_key"] = int(cinema_key)
    if start_date is not None and end_date is not None:
        clauses.append("d.full_date BETWEEN :start_date AND :end_date")
        params["start_date"] = start_date
        params["end_date"] = end_date
    where_sql = " AND ".join(clauses)

    # Phân loại bằng SQL tương đương hoàn toàn với `classify_ticket_transaction`
    status_expr = """
        CASE
            WHEN t.qty <= 0 OR t.list_price < 0 OR t.net_amount < 0 OR t.qty > r.capacity
                THEN 'CONFIRMED_DATA_ERROR'
            WHEN t.is_anomaly = 0 AND (t.anomaly_type IS NULL OR t.anomaly_type = '')
                THEN 'NO_ANOMALY_DETECTED'
            WHEN t.anomaly_type = 'price_zero' OR (t.net_amount = 0 AND t.list_price > 0)
                THEN CASE
                    WHEN COALESCE(p.discount_rate, 0) >= 0.9999
                         AND t.discount_amount >= (t.list_price * t.qty - 100)
                         AND NULLIF(TRIM(COALESCE(p.discount_name, '')), '') IS NOT NULL
                        THEN 'VALID_PROMOTION'
                    WHEN (t.list_price * t.qty > 0 AND t.discount_amount >= (t.list_price * t.qty - 100))
                        THEN 'DISCOUNT_MATH_MATCHED'
                    ELSE 'NEEDS_REVIEW'
                END
            WHEN t.anomaly_type = 'revenue_mismatch'
                THEN CASE
                    WHEN ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount)) <= 100
                        THEN 'DISCOUNT_MATH_MATCHED'
                    ELSE 'NEEDS_REVIEW'
                END
            WHEN t.anomaly_type = 'qty_spike'
                THEN 'NEEDS_REVIEW'
            ELSE 'NEEDS_REVIEW'
        END
    """

    tier_expr = """
        CASE
            WHEN t.qty <= 0 OR t.list_price < 0 OR t.net_amount < 0 OR t.qty > r.capacity
                THEN 'PRIORITY_ACTION'
            WHEN t.is_anomaly = 0 AND (t.anomaly_type IS NULL OR t.anomaly_type = '')
                THEN 'NORMAL'
            WHEN t.anomaly_type = 'price_zero' OR (t.net_amount = 0 AND t.list_price > 0)
                THEN 'PROMO_INFO'
            WHEN t.anomaly_type = 'revenue_mismatch'
                 AND ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount)) <= 100
                THEN 'PROMO_INFO'
            ELSE 'RECONCILIATION'
        END
    """

    impact_expr = """
        CASE
            WHEN t.qty <= 0 OR t.list_price < 0 OR t.net_amount < 0
                THEN ABS((t.list_price * t.qty - t.discount_amount) - t.net_amount)
            WHEN t.qty > r.capacity
                THEN GREATEST(0, t.list_price * t.qty)
            WHEN t.is_anomaly = 0 AND (t.anomaly_type IS NULL OR t.anomaly_type = '')
                THEN 0
            WHEN t.anomaly_type = 'price_zero' OR (t.net_amount = 0 AND t.list_price > 0)
                THEN CASE
                    WHEN (t.list_price * t.qty > 0 AND t.discount_amount >= (t.list_price * t.qty - 100))
                        THEN 0
                    ELSE GREATEST(0, t.list_price * t.qty - t.discount_amount)
                END
            WHEN t.anomaly_type = 'revenue_mismatch'
                THEN CASE
                    WHEN ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount)) <= 100 THEN 0
                    ELSE ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount))
                END
            WHEN t.anomaly_type = 'qty_spike'
                THEN CASE
                    WHEN ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount)) <= 100
                        THEN GREATEST(0, t.net_amount)
                    ELSE ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount))
                END
            ELSE ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount))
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
                t.is_anomaly,
                t.anomaly_type,
                t.net_amount,
                t.list_price,
                t.qty,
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
                COUNT(DISTINCT CASE WHEN is_anomaly = 1 THEN txn_id END) AS raw_anom_txns,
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
            (SELECT COUNT(*) FROM classified WHERE is_anomaly = 1) AS raw_anomaly_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'VALID_PROMOTION') AS valid_promotion_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'DISCOUNT_MATH_MATCHED') AS discount_math_matched_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'NEEDS_REVIEW') AS needs_review_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'CONFIRMED_DATA_ERROR') AS confirmed_error_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'NO_ANOMALY_DETECTED') AS no_anomaly_detected_txns,
            (SELECT COUNT(*) FROM classified WHERE dss_tier = 'PRIORITY_ACTION') AS priority_action_txns,
            (SELECT COUNT(*) FROM classified WHERE dss_tier = 'RECONCILIATION') AS reconciliation_txns,
            (SELECT COUNT(*) FROM classified WHERE dss_tier = 'PROMO_INFO' AND business_status != 'VALID_PROMOTION') AS promo_info_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'NEEDS_REVIEW' AND anomaly_type = 'price_zero') AS unverified_zero_price_txns,
            (SELECT COUNT(*) FROM classified WHERE dss_tier = 'RECONCILIATION' AND anomaly_type = 'revenue_mismatch') AS revenue_diff_txns,
            (SELECT COUNT(*) FROM classified WHERE dss_tier = 'RECONCILIATION' AND anomaly_type = 'revenue_mismatch' AND net_amount > (list_price * qty + 100)) AS revenue_over_list_txns,
            (SELECT COUNT(*) FROM classified WHERE dss_tier = 'RECONCILIATION' AND anomaly_type = 'qty_spike') AS group_qty_txns,
            (SELECT COALESCE(SUM(estimated_impact_vnd), 0) FROM classified WHERE dss_tier IN ('PRIORITY_ACTION', 'RECONCILIATION')) AS estimated_impact_vnd,
            (SELECT COALESCE(SUM(estimated_impact_vnd), 0) FROM classified WHERE dss_tier = 'PROMO_INFO' AND business_status != 'VALID_PROMOTION') AS promo_notional_vnd,
            COUNT(*) AS total_showtimes,
            COUNT(*) FILTER (WHERE raw_anom_txns > 0) AS raw_anomaly_showtimes,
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
                t.anomaly_type,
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
            COUNT(DISTINCT CASE WHEN c.business_status = 'NEEDS_REVIEW' AND c.anomaly_type = 'price_zero' THEN c.txn_id END) AS unverified_zero_price_txns,
            COUNT(DISTINCT CASE WHEN c.dss_tier = 'RECONCILIATION' AND c.anomaly_type = 'revenue_mismatch' THEN c.txn_id END) AS revenue_diff_txns,
            COUNT(DISTINCT CASE WHEN c.dss_tier = 'RECONCILIATION' AND c.anomaly_type = 'qty_spike' THEN c.txn_id END) AS group_qty_txns,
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
