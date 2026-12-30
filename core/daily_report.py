"""
core/daily_report.py
--------------------
Nghiệp vụ Báo cáo cuối ngày của Quản lý rạp (Daily Manager Report):
- Tính 5 chỉ số vận hành từ 6 trường nhập (trả về None khi mẫu số = 0).
- Tổng hợp nhiều ngày (không cộng trung bình tỷ lệ, tính từ tổng tử/mẫu).
- Chuẩn hóa đơn vị tiền tệ về VND (hỗ trợ nhập VNĐ hoặc Nghìn đồng).
- Kiểm tra hợp lệ & cảnh báo bất thường trước khi lưu.
- Lưu PostgreSQL an toàn (transaction, chống ghi đè âm thầm, lưu lịch sử chỉnh sửa).
- Đối soát với dữ liệu giao dịch DW (chống cộng trùng doanh thu).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Iterable, Optional

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine


VALID_CURRENCY_UNITS = ("VND", "THOUSAND_VND")


class DuplicateReportError(ValueError):
    """Báo hiệu đã tồn tại báo cáo cho (rạp, ngày) và chưa có xác nhận cập nhật."""


def safe_divide(numerator: float | int, denominator: float | int) -> Optional[float]:
    """Chia an toàn; trả về None nếu mẫu số <= 0 (không thay bằng 0%)."""
    if denominator is None or denominator <= 0:
        return None
    if numerator is None:
        return None
    return float(numerator) / float(denominator)


def normalize_currency_to_vnd(amount: float | int, unit: str = "VND") -> int:
    """Chuẩn hóa số tiền nhập vào về đơn vị VND nguyên."""
    unit_norm = str(unit or "VND").strip().upper()
    if unit_norm not in VALID_CURRENCY_UNITS:
        raise ValueError(f"Đơn vị tiền không hợp lệ: {unit}. Chỉ hỗ trợ {VALID_CURRENCY_UNITS}.")
    val = float(amount)
    if unit_norm == "THOUSAND_VND":
        return int(round(val * 1000.0))
    return int(round(val))


def compute_daily_report_metrics(
    *,
    admit_target: int,
    admit_actual: int,
    bo_net: float | int,
    co_net: float | int,
    capacity: int,
    concession_transactions: int,
) -> dict[str, Optional[float]]:
    """
    Tính 5 chỉ số chính + tỷ lệ đạt mục tiêu từ 6 trường nhập.
    Trả về None nếu mẫu số bằng 0.
    - occupancy = admit_actual / capacity
    - sr = concession_transactions / admit_actual
    - atp = bo_net / admit_actual
    - spp = co_net / admit_actual
    - asp = co_net / concession_transactions
    - target_achievement = admit_actual / admit_target
    """
    return {
        "occupancy": safe_divide(admit_actual, capacity),
        "sr": safe_divide(concession_transactions, admit_actual),
        "atp": safe_divide(bo_net, admit_actual),
        "spp": safe_divide(co_net, admit_actual),
        "asp": safe_divide(co_net, concession_transactions),
        "target_achievement": safe_divide(admit_actual, admit_target),
    }


def aggregate_daily_reports(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """
    Tổng hợp nhiều ngày báo cáo theo đúng công thức kế toán:
    cộng tử số và mẫu số trước, rồi mới tính 5 tỷ lệ.
    """
    total_target = 0
    total_actual = 0
    total_bo = 0.0
    total_co = 0.0
    total_cap = 0
    total_con_trans = 0
    days_count = 0

    for row in rows:
        days_count += 1
        total_target += int(row.get("admit_target") or 0)
        total_actual += int(row.get("admit_actual") or 0)
        total_bo += float(row.get("bo_net") or 0)
        total_co += float(row.get("co_net") or 0)
        total_cap += int(row.get("capacity") or 0)
        total_con_trans += int(row.get("concession_transactions") or 0)

    metrics = compute_daily_report_metrics(
        admit_target=total_target,
        admit_actual=total_actual,
        bo_net=total_bo,
        co_net=total_co,
        capacity=total_cap,
        concession_transactions=total_con_trans,
    )
    return {
        "days_count": days_count,
        "admit_target": total_target,
        "admit_actual": total_actual,
        "bo_net": total_bo,
        "co_net": total_co,
        "capacity": total_cap,
        "concession_transactions": total_con_trans,
        **metrics,
    }


def format_metric_value(value: Optional[float], kind: str) -> str:
    """Định dạng chỉ số để hiển thị tiếng Việt; None -> 'Chưa xác định'."""
    if value is None:
        return "Chưa xác định"
    if kind == "pct2":
        return f"{value * 100:,.2f}%".replace(".", ",")
    if kind == "pct1":
        return f"{value * 100:,.1f}%".replace(".", ",")
    if kind == "currency_vnd":
        return f"{value:,.0f} đ".replace(",", ".")
    if kind == "currency_k":
        return f"{value:,.1f} nghìn đ".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{value:,.2f}"


def _is_int_like(val: Any) -> bool:
    if isinstance(val, bool):
        return False
    if isinstance(val, int):
        return True
    if isinstance(val, float):
        return val.is_integer()
    return False


def validate_daily_report_input(
    *,
    user_role: str,
    cinema_key: Optional[int],
    report_date: date,
    admit_target: Any,
    admit_actual: Any,
    bo_net: Any,
    co_net: Any,
    capacity: Any,
    concession_transactions: Any,
    input_currency_unit: str = "VND",
    today: Optional[date] = None,
) -> tuple[bool, list[str], list[str], dict[str, Any]]:
    """
    Kiểm tra hợp lệ toàn diện trước khi lưu báo cáo cuối ngày.
    Trả về: (is_valid, errors, warnings, normalized_dict)
    """
    errors: list[str] = []
    warnings: list[str] = []
    ref_today = today or date.today()

    role_norm = str(user_role or "").strip().upper()
    if role_norm != "MANAGER":
        errors.append("Chỉ tài khoản Quản lý (MANAGER) mới có quyền lưu báo cáo cuối ngày.")

    if cinema_key is None or int(cinema_key) not in (1, 2, 3):
        errors.append("Vui lòng chọn cụm rạp hợp lệ (CN01, CN02, CN03).")

    if report_date is None:
        errors.append("Vui lòng chọn ngày báo cáo.")
    elif report_date > ref_today:
        errors.append(f"Không thể lưu báo cáo cho ngày tương lai ({report_date.strftime('%d/%m/%Y')}).")

    unit_norm = str(input_currency_unit or "VND").strip().upper()
    if unit_norm not in VALID_CURRENCY_UNITS:
        errors.append("Đơn vị tiền tệ phải là 'VND' hoặc 'THOUSAND_VND'.")

    # Kiểm tra kiểu số nguyên và giá trị không âm
    int_fields = {
        "Lượt khách mục tiêu (admit_target)": admit_target,
        "Lượt khách thực tế (admit_actual)": admit_actual,
        "Tổng sức chứa (capacity)": capacity,
        "Số giao dịch bắp nước (concession_transactions)": concession_transactions,
    }
    for label, val in int_fields.items():
        if val is None or not _is_int_like(val):
            errors.append(f"{label} phải là số nguyên.")
        elif int(val) < 0:
            errors.append(f"{label} không được là số âm.")

    if _is_int_like(capacity) and int(capacity) <= 0:
        errors.append("Tổng sức chứa (capacity) phải lớn hơn 0.")

    for label, val in [("Doanh thu vé thuần (bo_net)", bo_net), ("Doanh thu bắp nước thuần (co_net)", co_net)]:
        if val is None or isinstance(val, bool):
            errors.append(f"{label} phải là số hợp lệ.")
        else:
            try:
                if float(val) < 0:
                    errors.append(f"{label} không được là số âm.")
            except (TypeError, ValueError):
                errors.append(f"{label} phải là số hợp lệ.")

    if errors:
        return False, errors, warnings, {}

    bo_vnd = normalize_currency_to_vnd(float(bo_net), unit_norm)
    co_vnd = normalize_currency_to_vnd(float(co_net), unit_norm)
    target_i = int(admit_target)
    actual_i = int(admit_actual)
    cap_i = int(capacity)
    con_i = int(concession_transactions)

    # Cảnh báo nghiệp vụ & đơn vị tiền
    if actual_i > cap_i:
        occ_pct = actual_i / cap_i * 100.0
        warnings.append(
            f"Lượt khách thực tế ({actual_i:,}) vượt tổng sức chứa ({cap_i:,}) — tỷ lệ lấp đầy {occ_pct:.1f}%. "
            "Vui lòng kiểm tra lại nếu đây là suất chiếu bổ sung."
        )

    if actual_i > 0 and con_i > actual_i:
        warnings.append(
            f"Số giao dịch bắp nước ({con_i:,}) lớn hơn lượt khách thực tế ({actual_i:,}) — %SR > 100%."
        )

    if actual_i > 0 and bo_vnd > 0:
        atp_vnd = bo_vnd / actual_i
        if unit_norm == "VND" and atp_vnd < 10_000:
            warnings.append(
                f"Giá vé bình quân chỉ {atp_vnd:,.0f} đ/khách (< 10.000 đ). "
                "Kiểm tra xem bạn có đang nhập theo đơn vị 'Nghìn đồng' nhưng chọn nhầm 'VNĐ' không."
            )
        elif unit_norm == "THOUSAND_VND" and atp_vnd > 1_000_000:
            warnings.append(
                f"Giá vé bình quân quy đổi đạt {atp_vnd:,.0f} đ/khách (> 1.000.000 đ). "
                "Kiểm tra xem bạn có đang nhập theo đơn vị 'VNĐ' nhưng chọn nhầm 'Nghìn đồng' không."
            )

    if actual_i == 0 and (bo_vnd > 0 or co_vnd > 0):
        warnings.append("Lượt khách thực tế bằng 0 nhưng doanh thu > 0; các chỉ số ATP/SPP/%SR sẽ hiển thị 'Chưa xác định'.")

    normalized = {
        "cinema_key": int(cinema_key),
        "report_date": report_date,
        "admit_target": target_i,
        "admit_actual": actual_i,
        "bo_net": bo_vnd,
        "co_net": co_vnd,
        "capacity": cap_i,
        "concession_transactions": con_i,
        "input_currency_unit": unit_norm,
    }
    return True, errors, warnings, normalized


def get_daily_report(
    engine: Engine,
    cinema_key: int,
    report_date: date,
) -> Optional[dict[str, Any]]:
    """Lấy báo cáo hiện hành cho (cinema_key, report_date), hoặc None nếu chưa nhập."""
    sql = text("""
        SELECT report_id, cinema_key, report_date,
               admit_target, admit_actual, bo_net, co_net, capacity, concession_transactions,
               input_currency_unit, notes, entered_by, status, revision_no,
               created_at, updated_at
        FROM cinema_dw.daily_manager_report
        WHERE cinema_key = :cinema_key AND report_date = :report_date
    """)
    with engine.connect() as conn:
        row = conn.execute(sql, {"cinema_key": int(cinema_key), "report_date": report_date}).mappings().first()
        return dict(row) if row else None


def get_daily_report_history(engine: Engine, report_id: Any) -> list[dict[str, Any]]:
    """Lấy lịch sử các lần lưu/chỉnh sửa của một báo cáo."""
    sql = text("""
        SELECT history_id, report_id, cinema_key, report_date, revision_no,
               admit_target, admit_actual, bo_net, co_net, capacity, concession_transactions,
               input_currency_unit, notes, change_action, change_reason, changed_by, changed_at
        FROM cinema_dw.daily_manager_report_history
        WHERE report_id = :report_id
        ORDER BY revision_no DESC, history_id DESC
    """)
    with engine.connect() as conn:
        rows = conn.execute(sql, {"report_id": str(report_id)}).mappings().all()
        return [dict(r) for r in rows]


def list_daily_reports(
    engine: Engine,
    cinema_key: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    limit: int = 100,
) -> pd.DataFrame:
    """Truy vấn danh sách báo cáo cuối ngày đã lưu."""
    clauses = ["1=1"]
    params: dict[str, Any] = {"limit": int(limit)}
    if cinema_key is not None:
        clauses.append("r.cinema_key = :cinema_key")
        params["cinema_key"] = int(cinema_key)
    if start_date is not None:
        clauses.append("r.report_date >= :start_date")
        params["start_date"] = start_date
    if end_date is not None:
        clauses.append("r.report_date <= :end_date")
        params["end_date"] = end_date

    where_sql = " AND ".join(clauses)
    sql = text(f"""
        SELECT r.report_id, r.cinema_key, c.cinema_name, r.report_date,
               r.admit_target, r.admit_actual, r.bo_net, r.co_net,
               r.capacity, r.concession_transactions,
               r.input_currency_unit, r.notes, r.entered_by,
               r.status, r.revision_no, r.updated_at
        FROM cinema_dw.daily_manager_report r
        JOIN cinema_dw.dim_cinema c ON r.cinema_key = c.cinema_key
        WHERE {where_sql}
        ORDER BY r.report_date DESC, r.cinema_key ASC
        LIMIT :limit
    """)
    with engine.connect() as conn:
        return pd.read_sql(sql, conn, params=params)


def check_dw_overlap_for_date(
    engine: Engine,
    cinema_key: int,
    report_date: date,
) -> dict[str, Any]:
    """
    Kiểm tra xem đã có dữ liệu giao dịch DW (vw_daily_kpi) cho cùng (rạp, ngày) hay chưa
    để đối soát sai lệch và tránh cộng trùng doanh thu.
    """
    sql = text("""
        SELECT COALESCE(SUM(ticket_qty_clean), 0) AS dw_tickets,
               COALESCE(SUM(ticket_revenue_clean), 0) AS dw_bo_net,
               COALESCE(SUM(fnb_revenue_clean), 0) AS dw_co_net
        FROM cinema_dw.vw_daily_kpi
        WHERE cinema_key = :cinema_key AND full_date = :report_date
    """)
    with engine.connect() as conn:
        row = conn.execute(sql, {"cinema_key": int(cinema_key), "report_date": report_date}).mappings().first()
    if not row:
        return {"has_dw_overlap": False, "dw_tickets": 0, "dw_bo_net": 0, "dw_co_net": 0}
    dw_tickets = int(row["dw_tickets"] or 0)
    dw_bo = float(row["dw_bo_net"] or 0)
    dw_co = float(row["dw_co_net"] or 0)
    return {
        "has_dw_overlap": (dw_tickets > 0 or dw_bo > 0 or dw_co > 0),
        "dw_tickets": dw_tickets,
        "dw_bo_net": dw_bo,
        "dw_co_net": dw_co,
    }


def save_daily_report(
    engine: Engine,
    *,
    user: dict[str, Any],
    cinema_key: int,
    report_date: date,
    admit_target: Any,
    admit_actual: Any,
    bo_net: Any,
    co_net: Any,
    capacity: Any,
    concession_transactions: Any,
    input_currency_unit: str = "VND",
    notes: Optional[str] = None,
    confirm_overwrite: bool = False,
    change_reason: Optional[str] = None,
    today: Optional[date] = None,
) -> dict[str, Any]:
    """
    Lưu báo cáo cuối ngày vào PostgreSQL trong transaction an toàn.
    - Chặn STAFF (PermissionError).
    - Chặn ghi đè âm thầm nếu đã có báo cáo và confirm_overwrite=False (DuplicateReportError).
    - Ghi đầy đủ lịch sử vào daily_manager_report_history.
    - Trả về thông tin bản ghi đã commit + kết quả đối soát DW.
    """
    user_role = str((user or {}).get("role") or "").strip().upper()
    if user_role != "MANAGER":
        raise PermissionError("Chỉ tài khoản MANAGER mới có quyền lưu báo cáo cuối ngày.")

    is_valid, errors, warnings, norm = validate_daily_report_input(
        user_role=user_role,
        cinema_key=cinema_key,
        report_date=report_date,
        admit_target=admit_target,
        admit_actual=admit_actual,
        bo_net=bo_net,
        co_net=co_net,
        capacity=capacity,
        concession_transactions=concession_transactions,
        input_currency_unit=input_currency_unit,
        today=today,
    )
    if not is_valid:
        raise ValueError("; ".join(errors))

    entered_by = str((user or {}).get("username") or "manager").strip() or "manager"
    raw_uid = (user or {}).get("user_id")
    entered_by_uid = str(raw_uid) if raw_uid and not str(raw_uid).startswith("demo-") else None
    clean_notes = (notes or "").strip() or None
    clean_reason = (change_reason or "").strip() or None

    with engine.begin() as conn:
        existing = conn.execute(
            text("""
                SELECT report_id, revision_no
                FROM cinema_dw.daily_manager_report
                WHERE cinema_key = :cinema_key AND report_date = :report_date
                FOR UPDATE
            """),
            {"cinema_key": norm["cinema_key"], "report_date": norm["report_date"]},
        ).mappings().first()

        if existing:
            if not confirm_overwrite:
                raise DuplicateReportError(
                    f"Đã tồn tại báo cáo cho rạp {norm['cinema_key']} ngày {norm['report_date'].strftime('%d/%m/%Y')} "
                    f"(phiên bản #{existing['revision_no']}). Cần xác nhận cập nhật."
                )
            new_rev = int(existing["revision_no"]) + 1
            report_id = existing["report_id"]
            conn.execute(
                text("""
                    UPDATE cinema_dw.daily_manager_report
                    SET admit_target = :admit_target,
                        admit_actual = :admit_actual,
                        bo_net = :bo_net,
                        co_net = :co_net,
                        capacity = :capacity,
                        concession_transactions = :concession_transactions,
                        input_currency_unit = :input_currency_unit,
                        notes = :notes,
                        entered_by = :entered_by,
                        entered_by_user_id = CAST(:entered_by_uid AS UUID),
                        status = 'UPDATED',
                        revision_no = :revision_no,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE report_id = :report_id
                """),
                {
                    **norm,
                    "notes": clean_notes,
                    "entered_by": entered_by,
                    "entered_by_uid": entered_by_uid,
                    "revision_no": new_rev,
                    "report_id": report_id,
                },
            )
            action = "UPDATE"
            status_out = "UPDATED"
        else:
            new_rev = 1
            report_id = conn.execute(
                text("""
                    INSERT INTO cinema_dw.daily_manager_report (
                        cinema_key, report_date,
                        admit_target, admit_actual, bo_net, co_net, capacity, concession_transactions,
                        input_currency_unit, notes, entered_by, entered_by_user_id,
                        status, revision_no
                    ) VALUES (
                        :cinema_key, :report_date,
                        :admit_target, :admit_actual, :bo_net, :co_net, :capacity, :concession_transactions,
                        :input_currency_unit, :notes, :entered_by, CAST(:entered_by_uid AS UUID),
                        'SAVED', 1
                    )
                    RETURNING report_id
                """),
                {
                    **norm,
                    "notes": clean_notes,
                    "entered_by": entered_by,
                    "entered_by_uid": entered_by_uid,
                },
            ).scalar_one()
            action = "INSERT"
            status_out = "SAVED"

        conn.execute(
            text("""
                INSERT INTO cinema_dw.daily_manager_report_history (
                    report_id, cinema_key, report_date, revision_no,
                    admit_target, admit_actual, bo_net, co_net, capacity, concession_transactions,
                    input_currency_unit, notes, change_action, change_reason, changed_by
                ) VALUES (
                    :report_id, :cinema_key, :report_date, :revision_no,
                    :admit_target, :admit_actual, :bo_net, :co_net, :capacity, :concession_transactions,
                    :input_currency_unit, :notes, :change_action, :change_reason, :changed_by
                )
            """),
            {
                **norm,
                "report_id": report_id,
                "revision_no": new_rev,
                "notes": clean_notes,
                "change_action": action,
                "change_reason": clean_reason,
                "changed_by": entered_by,
            },
        )

    # Kiểm tra bản ghi đã commit & đối soát DW
    committed = get_daily_report(engine, norm["cinema_key"], norm["report_date"])
    if committed is None:
        raise RuntimeError("Lưu báo cáo không thành công: không tìm thấy bản ghi sau khi commit.")

    overlap = check_dw_overlap_for_date(engine, norm["cinema_key"], norm["report_date"])
    metrics = compute_daily_report_metrics(
        admit_target=norm["admit_target"],
        admit_actual=norm["admit_actual"],
        bo_net=norm["bo_net"],
        co_net=norm["co_net"],
        capacity=norm["capacity"],
        concession_transactions=norm["concession_transactions"],
    )

    return {
        "report_id": str(committed["report_id"]),
        "status": status_out,
        "revision_no": new_rev,
        "normalized": norm,
        "metrics": metrics,
        "warnings": warnings,
        "dw_overlap": overlap,
    }


def reconcile_report_with_recorded_revenue(
    engine: Engine,
    cinema_key: int,
    report_date: date,
    *,
    bo_net_vnd: float,
    co_net_vnd: float,
    admit_actual: int,
    tolerance_pct: float = 0.05,
) -> dict[str, Any]:
    """
    Đối chiếu số liệu nhập ở Báo cáo cuối ngày với doanh thu giao dịch đã ghi nhận
    (ưu tiên vw_ops_daily_kpi_v2, fallback vw_daily_kpi) cho cùng (cinema_key, report_date).
    """
    row = None
    source_view = None
    with engine.connect() as conn:
        for view_name, sql_str in (
            (
                "vw_ops_daily_kpi_v2",
                """
                SELECT COALESCE(SUM(ticket_revenue_clean), 0) AS rec_bo,
                       COALESCE(SUM(fnb_revenue_clean), 0) AS rec_co,
                       COALESCE(SUM(admits_proxy), 0) AS rec_admits
                FROM cinema_dw.vw_ops_daily_kpi_v2 v
                JOIN cinema_dw.dim_date d USING(date_key)
                WHERE v.cinema_key = :ck AND d.full_date = :dt
                """,
            ),
            (
                "vw_daily_kpi",
                """
                SELECT COALESCE(SUM(ticket_revenue), 0) AS rec_bo,
                       COALESCE(SUM(fnb_revenue), 0) AS rec_co,
                       COALESCE(SUM(tickets_sold), 0) AS rec_admits
                FROM cinema_dw.vw_daily_kpi
                WHERE cinema_key = :ck AND full_date = :dt
                """,
            ),
        ):
            try:
                res = conn.execute(text(sql_str), {"ck": int(cinema_key), "dt": report_date}).mappings().first()
                if res and (float(res["rec_bo"] or 0) > 0 or float(res["rec_co"] or 0) > 0 or int(res["rec_admits"] or 0) > 0):
                    row = res
                    source_view = view_name
                    break
            except Exception:
                continue

    if row is None:
        return {"has_recorded": False, "warnings": []}

    rec_bo = float(row["rec_bo"] or 0)
    rec_co = float(row["rec_co"] or 0)
    rec_admits = int(row["rec_admits"] or 0)
    warnings: list[str] = []

    def _check_diff(label: str, entered: float, recorded: float, is_money: bool = True) -> None:
        if recorded <= 0:
            return
        diff_pct = abs(entered - recorded) / recorded
        if diff_pct > tolerance_pct:
            e_str = f"{entered:,.0f} đ" if is_money else f"{int(entered):,}"
            r_str = f"{recorded:,.0f} đ" if is_money else f"{int(recorded):,}"
            warnings.append(
                f"{label} nhập ({e_str}) lệch {diff_pct * 100:.1f}% so với dữ liệu giao dịch ghi nhận ({r_str})."
            )

    _check_diff("Doanh thu vé thuần", float(bo_net_vnd), rec_bo, is_money=True)
    _check_diff("Doanh thu bắp nước thuần", float(co_net_vnd), rec_co, is_money=True)
    _check_diff("Lượt khách thực tế", float(admit_actual), float(rec_admits), is_money=False)

    return {
        "has_recorded": True,
        "source_view": source_view,
        "recorded_bo": rec_bo,
        "recorded_co": rec_co,
        "recorded_admits": rec_admits,
        "warnings": warnings,
    }
