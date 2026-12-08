"""
core/ticket_audit.py
--------------------
Tầng phân loại giao dịch vé dựa trên bằng chứng (Evidence-based Ticket Audit Layer, G.11.2).

Nguyên tắc khoa học & bảo toàn dữ liệu:
- KHÔNG sửa đổi hay xóa bản ghi gốc trong `cinema_dw.fact_ticket`, cờ `is_anomaly`, `anomaly_type`,
  hoặc kết quả nghiên cứu lịch sử trong `cinema_dw.vw_anomaly_showtime`.
- Phân tách rõ 4 trạng thái nghiệp vụ:
  - `VALID_PROMOTION`: Vé giá 0đ hoặc giảm giá có bằng chứng khuyến mãi / đổi điểm / voucher hợp lệ.
  - `NEEDS_REVIEW`: Cần xác minh thêm (vé 0đ chưa có chứng từ đổi điểm, chênh lệch giảm doanh thu chưa rõ lý do,
    hoặc giao dịch số lượng lớn có thể là mua vé đoàn).
  - `CONFIRMED_DATA_ERROR`: Lỗi dữ liệu xác định (tiền âm, số lượng <= 0, vượt sức chứa phòng,
    hoặc thực thu vượt giá niêm yết không có phụ phí).
  - `VERIFIED_NORMAL`: Giao dịch bình thường hoặc khớp công thức `list_price * qty - discount_amount`.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional
import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

BUSINESS_STATUSES = (
    "VALID_PROMOTION",
    "NEEDS_REVIEW",
    "CONFIRMED_DATA_ERROR",
    "VERIFIED_NORMAL",
)

STATUS_LABELS_VI = {
    "VALID_PROMOTION": "Khuyến mãi / đổi điểm hợp lệ",
    "NEEDS_REVIEW": "Cần kiểm tra xác minh",
    "CONFIRMED_DATA_ERROR": "Lỗi dữ liệu xác nhận",
    "VERIFIED_NORMAL": "Bình thường đã xác minh",
}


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
) -> Dict[str, Any]:
    """
    Phân loại một giao dịch vé theo bằng chứng định lượng, không suy diễn tự động.
    Trả về dict gồm `business_status`, `reason_vi`, `estimated_impact_vnd`.
    """
    qty_i = int(qty or 0)
    lp = float(list_price or 0.0)
    disc = float(discount_amount or 0.0)
    net = float(net_amount or 0.0)
    expected_net = lp * qty_i - disc
    diff = abs(net - expected_net)
    anom_flag = bool(int(is_anomaly or 0))
    anom_t = (anomaly_type or "").strip().lower()

    # 1. Lỗi cứng về miền giá trị hoặc vượt sức chứa phòng
    if qty_i <= 0 or lp < 0 or net < 0:
        return {
            "business_status": "CONFIRMED_DATA_ERROR",
            "reason_vi": "Số lượng hoặc số tiền âm/không hợp lệ.",
            "estimated_impact_vnd": abs(expected_net - net),
        }
    if room_capacity is not None and room_capacity > 0 and qty_i > int(room_capacity):
        return {
            "business_status": "CONFIRMED_DATA_ERROR",
            "reason_vi": f"Số lượng vé ({qty_i}) vượt sức chứa phòng ({int(room_capacity)}).",
            "estimated_impact_vnd": max(0.0, lp * qty_i),
        }

    # 2. Giao dịch không bị gắn cờ bất thường gốc
    if not anom_flag and not anom_t:
        return {
            "business_status": "VERIFIED_NORMAL",
            "reason_vi": "Giao dịch bình thường theo dữ liệu gốc.",
            "estimated_impact_vnd": 0.0,
        }

    # 3. Vé giá 0đ (price_zero)
    if anom_t == "price_zero" or (net == 0 and lp > 0):
        promo_verified = bool(has_verified_promo_evidence) or (
            discount_rate is not None and float(discount_rate) >= 0.9999 and disc >= lp * qty_i - 100
        )
        if promo_verified:
            return {
                "business_status": "VALID_PROMOTION",
                "reason_vi": "Vé giá 0đ có chứng từ đổi điểm/voucher/khuyến mãi hợp lệ.",
                "estimated_impact_vnd": 0.0,
            }
        return {
            "business_status": "NEEDS_REVIEW",
            "reason_vi": "Giá vé bằng 0đ nhưng nguồn dữ liệu chưa có chứng từ voucher/đổi điểm xác minh.",
            "estimated_impact_vnd": max(0.0, expected_net),
        }

    # 4. Chênh lệch doanh thu (revenue_mismatch)
    if anom_t == "revenue_mismatch":
        if diff <= 100.0:
            return {
                "business_status": "VERIFIED_NORMAL",
                "reason_vi": "Doanh thu thực thu khớp sau khi tính giảm giá hợp lệ.",
                "estimated_impact_vnd": 0.0,
            }
        if net > lp * qty_i + 100.0:
            return {
                "business_status": "CONFIRMED_DATA_ERROR",
                "reason_vi": "Thực thu vượt giá niêm yết khi không có ghi nhận phụ phí.",
                "estimated_impact_vnd": abs(net - expected_net),
            }
        return {
            "business_status": "NEEDS_REVIEW",
            "reason_vi": "Doanh thu thấp hơn giá sau giảm giá, cần đối chiếu POS/voucher.",
            "estimated_impact_vnd": abs(expected_net - net),
        }

    # 5. Số lượng vé cao bất thường (qty_spike)
    if anom_t == "qty_spike":
        if diff <= 100.0:
            return {
                "business_status": "NEEDS_REVIEW",
                "reason_vi": "Giao dịch số lượng lớn khớp đơn giá, có thể là đặt vé đoàn — cần xác nhận.",
                "estimated_impact_vnd": max(0.0, net),
            }
        return {
            "business_status": "NEEDS_REVIEW",
            "reason_vi": "Giao dịch số lượng lớn kèm chênh lệch doanh thu — cần kiểm tra POS.",
            "estimated_impact_vnd": abs(expected_net - net),
        }

    # Mặc định thận trọng cho cờ bất thường khác
    return {
        "business_status": "NEEDS_REVIEW",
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
                THEN 'VERIFIED_NORMAL'
            WHEN t.anomaly_type = 'price_zero' OR (t.net_amount = 0 AND t.list_price > 0)
                THEN CASE
                    WHEN COALESCE(p.discount_rate, 0) >= 0.9999
                         AND t.discount_amount >= (t.list_price * t.qty - 100)
                        THEN 'VALID_PROMOTION'
                    ELSE 'NEEDS_REVIEW'
                END
            WHEN t.anomaly_type = 'revenue_mismatch'
                THEN CASE
                    WHEN ABS(t.net_amount - (t.list_price * t.qty - t.discount_amount)) <= 100
                        THEN 'VERIFIED_NORMAL'
                    WHEN t.net_amount > (t.list_price * t.qty + 100)
                        THEN 'CONFIRMED_DATA_ERROR'
                    ELSE 'NEEDS_REVIEW'
                END
            WHEN t.anomaly_type = 'qty_spike'
                THEN 'NEEDS_REVIEW'
            ELSE 'NEEDS_REVIEW'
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
                    WHEN COALESCE(p.discount_rate, 0) >= 0.9999
                         AND t.discount_amount >= (t.list_price * t.qty - 100)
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
                {status_expr} AS business_status,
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
                COUNT(DISTINCT CASE WHEN business_status = 'VERIFIED_NORMAL' THEN txn_id END) AS verified_normal_txns
            FROM classified
            GROUP BY date_key, time_key, cinema_key, room_key, movie_key
        )
        SELECT
            (SELECT COUNT(*) FROM classified) AS total_txns,
            (SELECT COUNT(*) FROM classified WHERE is_anomaly = 1) AS raw_anomaly_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'VALID_PROMOTION') AS valid_promotion_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'NEEDS_REVIEW') AS needs_review_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'CONFIRMED_DATA_ERROR') AS confirmed_error_txns,
            (SELECT COUNT(*) FROM classified WHERE business_status = 'VERIFIED_NORMAL') AS verified_normal_txns,
            (SELECT COALESCE(SUM(estimated_impact_vnd), 0) FROM classified WHERE business_status IN ('NEEDS_REVIEW', 'CONFIRMED_DATA_ERROR')) AS estimated_impact_vnd,
            COUNT(*) AS total_showtimes,
            COUNT(*) FILTER (WHERE raw_anom_txns > 0) AS raw_anomaly_showtimes,
            COUNT(*) FILTER (WHERE needs_review_txns > 0 OR confirmed_error_txns > 0) AS review_required_showtimes,
            COUNT(*) FILTER (WHERE confirmed_error_txns > 0) AS confirmed_error_showtimes,
            COALESCE(SUM(total_txns) FILTER (WHERE needs_review_txns > 0 OR confirmed_error_txns > 0), 0) AS affected_showtime_total_txns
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
                {status_expr} AS business_status,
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
            COUNT(DISTINCT CASE WHEN c.business_status = 'VALID_PROMOTION' THEN c.txn_id END) AS valid_promotion_txns,
            COALESCE(SUM(c.estimated_impact_vnd) FILTER (WHERE c.business_status IN ('NEEDS_REVIEW', 'CONFIRMED_DATA_ERROR')), 0) AS estimated_impact_vnd
        FROM classified c
        JOIN cinema_dw.dim_date d ON c.date_key = d.date_key
        JOIN cinema_dw.dim_time tm ON c.time_key = tm.time_key
        JOIN cinema_dw.dim_cinema dc ON c.cinema_key = dc.cinema_key
        JOIN cinema_dw.dim_room dr ON c.room_key = dr.room_key
        JOIN cinema_dw.dim_movie dm ON c.movie_key = dm.movie_key
        GROUP BY dc.cinema_name, d.full_date, dm.title, tm.time_of_day, dr.room_name
        HAVING COUNT(DISTINCT CASE WHEN c.business_status IN ('NEEDS_REVIEW', 'CONFIRMED_DATA_ERROR') THEN c.txn_id END) > 0
        ORDER BY confirmed_error_txns DESC, estimated_impact_vnd DESC, needs_review_txns DESC, d.full_date DESC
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
                if int(r["confirmed_error_txns"]) >= 2 or float(r["estimated_impact_vnd"]) >= 1_000_000
                else ("TRUNG BÌNH" if int(r["confirmed_error_txns"]) == 1 or int(r["needs_review_txns"]) >= 2 else "THẤP")
            ),
            axis=1,
        )

    summary = dict(row) if row else {}
    return {
        "status": "OK" if int(summary.get("total_showtimes") or 0) > 0 else "NO_DATA",
        "summary": {k: (float(v) if k == "estimated_impact_vnd" else int(v or 0)) for k, v in summary.items()},
        "showtimes": showtimes_df,
    }
