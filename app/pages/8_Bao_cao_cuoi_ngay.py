"""
app/pages/8_Bao_cao_cuoi_ngay.py
---------------------------------
Báo cáo cuối ngày (Daily Manager Report).

Chỉ MANAGER truy cập và lưu dữ liệu.
Tính tự động 5 chỉ số vận hành từ 6 trường nhập, kiểm tra hợp lệ,
lưu an toàn vào cinema_dw.daily_manager_report (có lịch sử chỉnh sửa),
làm mới cache KPI và kích hoạt kiểm tra/cập nhật dự báo 14 ngày.
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ui.theme import setup_page
from app.ui.auth import check_permission, get_current_user
from app.ui.components import (
    badge,
    data_table,
    kpi_card,
    notice,
    page_header,
    section_header,
)
from app.ui.format import format_date
from app.data_access import get_db_engine
from core.daily_report import (
    DuplicateReportError,
    aggregate_daily_reports,
    check_dw_overlap_for_date,
    compute_daily_report_metrics,
    format_metric_value,
    get_daily_report,
    get_daily_report_history,
    list_daily_reports,
    normalize_currency_to_vnd,
    save_daily_report,
    validate_daily_report_input,
)

# ---------------------------------------------------------------------------
setup_page("Báo cáo cuối ngày — Cinema Analytics", "📝")

# ---------------------------------------------------------------------------
# 1. KIỂM TRA QUYỀN — MANAGER ONLY
# ---------------------------------------------------------------------------
check_permission(required_role="MANAGER", auto_stop=True)
user = get_current_user()

from app.main import CINEMA_MAP, render_sidebar_navigation  # type: ignore
render_sidebar_navigation(user)

page_header(
    module_name="Báo cáo cuối ngày",
    title="Báo cáo cuối ngày",
    subtitle="Nhập 6 chỉ số vận hành cuối ngày của rạp để cập nhật KPI và dự báo lượng khách.",
    eyebrow="VẬN HÀNH HẰNG NGÀY / BÁO CÁO QUẢN LÝ",
    user=user,
)

engine = get_db_engine()

# ---------------------------------------------------------------------------
# 2. CHỌN RẠP, NGÀY VÀ TRẠNG THÁI BÁO CÁO
# ---------------------------------------------------------------------------
section_header("1. Thông tin rạp và ngày báo cáo", "Mỗi rạp chỉ có một báo cáo hiện hành cho mỗi ngày kinh doanh.")

col_top1, col_top2, col_top3 = st.columns([2, 1.5, 1.5])
with col_top1:
    cinema_options = list(CINEMA_MAP.items())
    selected_cinema_pair = st.selectbox(
        "Chọn rạp:",
        options=cinema_options,
        format_func=lambda x: f"{x[1]} (CN0{x[0]})",
        key="dr_cinema_select",
    )
    cinema_key = int(selected_cinema_pair[0])

with col_top2:
    report_date = st.date_input(
        "Ngày báo cáo:",
        value=date.today(),
        max_value=date.today(),
        key="dr_report_date",
    )

existing_report = None
try:
    existing_report = get_daily_report(engine, cinema_key, report_date)
except Exception as exc:
    notice(f"Không thể kiểm tra báo cáo hiện có trong PostgreSQL: {exc}", type="warning")

with col_top3:
    if existing_report is None:
        status_label = "Chưa nhập"
        status_badge = badge("Chưa nhập", level="warning")
    elif existing_report.get("status") == "UPDATED":
        rev_no = existing_report.get("revision_no", 1)
        status_label = f"Đã sửa (lần {rev_no})"
        status_badge = badge(status_label, level="info")
    else:
        status_label = "Đã lưu"
        status_badge = badge("Đã lưu", level="success")

    st.markdown(
        f"""
        <div style="padding-top: 24px;">
            <span style="font-size:13px; color:#475569; font-weight:600;">Trạng thái báo cáo: </span>
            {status_badge}
        </div>
        """,
        unsafe_allow_html=True,
    )

if existing_report:
    notice(
        f"Đã có báo cáo cho {CINEMA_MAP[cinema_key]} ngày {format_date(report_date)} "
        f"(người nhập: {existing_report.get('entered_by')}, phiên bản #{existing_report.get('revision_no')}). "
        "Nếu lưu mới sẽ ghi nhận một phiên bản chỉnh sửa trong lịch sử.",
        type="info",
    )

# Kiểm tra đối soát dữ liệu DW cùng rạp/ngày
dw_overlap = {"has_dw_overlap": False, "dw_tickets": 0, "dw_bo_net": 0, "dw_co_net": 0}
try:
    dw_overlap = check_dw_overlap_for_date(engine, cinema_key, report_date)
except Exception:
    pass

if dw_overlap["has_dw_overlap"]:
    notice(
        f"Lưu ý đối soát: Kho dữ liệu giao dịch đã có số liệu cho rạp này ngày {format_date(report_date)} "
        f"({dw_overlap['dw_tickets']:,} vé, doanh thu vé {dw_overlap['dw_bo_net']:,.0f} đ, bắp nước {dw_overlap['dw_co_net']:,.0f} đ). "
        "Hệ thống sẽ tách nguồn để không cộng trùng doanh thu.",
        type="warning",
    )

# ---------------------------------------------------------------------------
# 3. NHẬP 6 CHỈ SỐ VẬN HÀNH
# ---------------------------------------------------------------------------
section_header("2. Nhập 6 chỉ số cuối ngày", "Hệ thống tự động tính 5 tỷ lệ vận hành từ 6 số liệu gốc.")

unit_choice = st.radio(
    "Đơn vị nhập doanh thu vé thuần & bắp nước thuần:",
    options=["VND", "THOUSAND_VND"],
    format_func=lambda u: "VNĐ (đồng nguyên, ví dụ 57.306.000)" if u == "VND" else "Nghìn đồng (× 1.000 VNĐ, ví dụ 57.306)",
    horizontal=True,
    key="dr_unit_choice",
)

# Giá trị mặc định (nếu đã có báo cáo thì nạp sẵn theo đơn vị đang chọn)
def _default_val(field: str, fallback: int) -> int:
    if not existing_report:
        return fallback
    raw = existing_report.get(field)
    if raw is None:
        return fallback
    val = int(float(raw))
    if field in ("bo_net", "co_net") and unit_choice == "THOUSAND_VND":
        return int(round(val / 1000.0))
    return val

# Dùng key gắn với cinema_key + report_date + unit_choice để tự đồng bộ khi đổi rạp/ngày/đơn vị
state_suffix = f"{cinema_key}_{report_date.isoformat()}_{unit_choice}"
unit_short = "đ" if unit_choice == "VND" else "nghìn đ"

c1, c2, c3 = st.columns(3)
with c1:
    admit_target = st.number_input(
        "Lượt khách mục tiêu",
        min_value=0,
        step=1,
        value=_default_val("admit_target", 0),
        help="Số lượt khách kế hoạch trong ngày (Admit Target).",
        key=f"dr_target_{state_suffix}",
    )
    bo_net = st.number_input(
        f"Doanh thu vé thuần ({unit_short})",
        min_value=0,
        step=1000 if unit_choice == "VND" else 1,
        value=_default_val("bo_net", 0),
        help="Tổng doanh thu bán vé thuần sau giảm giá/thuế theo báo cáo POS (BO Net).",
        key=f"dr_bo_{state_suffix}",
    )

with c2:
    admit_actual = st.number_input(
        "Lượt khách thực tế",
        min_value=0,
        step=1,
        value=_default_val("admit_actual", 0),
        help="Tổng lượt khách thực tế vào rạp trong ngày (Admit Actual).",
        key=f"dr_actual_{state_suffix}",
    )
    co_net = st.number_input(
        f"Doanh thu bắp nước thuần ({unit_short})",
        min_value=0,
        step=1000 if unit_choice == "VND" else 1,
        value=_default_val("co_net", 0),
        help="Tổng doanh thu bắp nước thuần trong ngày (CO Net).",
        key=f"dr_co_{state_suffix}",
    )

with c3:
    capacity = st.number_input(
        "Tổng sức chứa",
        min_value=1,
        step=1,
        value=max(1, _default_val("capacity", 1000)),
        help="Tổng số ghế của tất cả các suất chiếu trong ngày (Capacity).",
        key=f"dr_cap_{state_suffix}",
    )
    concession_transactions = st.number_input(
        "Số giao dịch bắp nước",
        min_value=0,
        step=1,
        value=_default_val("concession_transactions", 0),
        help="Tổng số hóa đơn/giao dịch bắp nước trong ngày (Con Trans Actual).",
        key=f"dr_con_{state_suffix}",
    )

notes = st.text_area(
    "Ghi chú vận hành (không bắt buộc):",
    value=(existing_report.get("notes") or "") if existing_report else "",
    placeholder="Ví dụ: Cuối tuần có phim bom tấn ra mắt, phòng 2 bảo trì suất sáng...",
    key=f"dr_notes_{cinema_key}_{report_date.isoformat()}",
)

change_reason = ""
if existing_report:
    change_reason = st.text_input(
        "Lý do chỉnh sửa báo cáo:",
        placeholder="Ví dụ: Điều chỉnh số liệu đối soát cuối ca tối",
        key=f"dr_reason_{cinema_key}_{report_date.isoformat()}",
    )

# ---------------------------------------------------------------------------
# 4. BẢN XEM TRƯỚC & 5 CHỈ SỐ TỰ ĐỘNG
# ---------------------------------------------------------------------------
section_header("3. Xem trước chỉ số tự động & kiểm tra hợp lệ")

is_valid, val_errors, val_warnings, norm_preview = validate_daily_report_input(
    user_role=user.get("role", ""),
    cinema_key=cinema_key,
    report_date=report_date,
    admit_target=int(admit_target),
    admit_actual=int(admit_actual),
    bo_net=float(bo_net),
    co_net=float(co_net),
    capacity=int(capacity),
    concession_transactions=int(concession_transactions),
    input_currency_unit=unit_choice,
)

bo_vnd_preview = normalize_currency_to_vnd(float(bo_net), unit_choice)
co_vnd_preview = normalize_currency_to_vnd(float(co_net), unit_choice)

metrics = compute_daily_report_metrics(
    admit_target=int(admit_target),
    admit_actual=int(admit_actual),
    bo_net=bo_vnd_preview,
    co_net=co_vnd_preview,
    capacity=int(capacity),
    concession_transactions=int(concession_transactions),
)

m1, m2, m3, m4, m5 = st.columns(5)
with m1:
    kpi_card("Tỷ lệ lấp đầy ghế", format_metric_value(metrics["occupancy"], "pct2"), "Khách thực tế / Sức chứa")
with m2:
    kpi_card("Tỷ lệ GD bắp nước", format_metric_value(metrics["sr"], "pct1"), "GD bắp nước / Lượt khách")
with m3:
    kpi_card("Giá vé bình quân", format_metric_value(metrics["atp"], "currency_vnd"), "DT vé / Lượt khách")
with m4:
    kpi_card("DT bắp nước / lượt", format_metric_value(metrics["spp"], "currency_vnd"), "DT bắp nước / Lượt khách")
with m5:
    kpi_card("Giá trị GD bắp nước", format_metric_value(metrics["asp"], "currency_vnd"), "DT bắp nước / GD")

st.caption(
    f"Quy đổi chuẩn lưu kho: Doanh thu vé = **{bo_vnd_preview:,.0f} VNĐ** · "
    f"Doanh thu bắp nước = **{co_vnd_preview:,.0f} VNĐ** · "
    f"Hoàn thành mục tiêu = **{format_metric_value(metrics['target_achievement'], 'pct1')}**"
)

for err in val_errors:
    notice(err, type="error")
for warn in val_warnings:
    notice(warn, type="warning")

# Xác nhận trước khi lưu
confirm_save = st.checkbox(
    "Tôi đã kiểm tra bản xem trước và xác nhận lưu báo cáo này.",
    value=False,
    key="dr_confirm_save",
)

confirm_overwrite = True
if existing_report:
    confirm_overwrite = st.checkbox(
        f"Xác nhận cập nhật đè lên báo cáo hiện có (phiên bản #{existing_report.get('revision_no')}) và ghi vào lịch sử.",
        value=False,
        key="dr_confirm_overwrite",
    )

save_clicked = st.button(
    "Lưu báo cáo và cập nhật dự báo",
    type="primary",
    disabled=(not is_valid or not confirm_save or (existing_report is not None and not confirm_overwrite)),
)

if save_clicked:
    try:
        res = save_daily_report(
            engine,
            user=user,
            cinema_key=cinema_key,
            report_date=report_date,
            admit_target=int(admit_target),
            admit_actual=int(admit_actual),
            bo_net=float(bo_net),
            co_net=float(co_net),
            capacity=int(capacity),
            concession_transactions=int(concession_transactions),
            input_currency_unit=unit_choice,
            notes=notes,
            confirm_overwrite=confirm_overwrite,
            change_reason=change_reason,
        )
        # Làm mới cache KPI liên quan
        st.cache_data.clear()

        notice(
            f"✅ Đã lưu báo cáo thành công (mã: {res['report_id'][:8]}…, trạng thái: {res['status']}, phiên bản #{res['revision_no']}).",
            type="success",
        )

        # Kiểm tra / cập nhật dự báo 14 ngày từ dữ liệu hằng ngày
        try:
            from core.forecast import update_daily_admissions_forecast  # type: ignore

            fc_res = update_daily_admissions_forecast(engine, cinema_key=cinema_key)
            if fc_res.get("status") == "UPDATED":
                notice(
                    f"📈 Đã cập nhật dự báo 14 ngày ({fc_res.get('forecast_start')} → {fc_res.get('forecast_end')}) "
                    f"bằng mô hình {fc_res.get('model_name')}.",
                    type="success",
                )
            elif fc_res.get("status") == "INSUFFICIENT_DATA":
                notice(
                    f"ℹ️ Chưa đủ dữ liệu cập nhật để tạo dự báo đáng tin cậy ({fc_res.get('reason')}).",
                    type="info",
                )
            else:
                notice(
                    f"⚠️ Đã lưu báo cáo nhưng cập nhật dự báo chưa hoàn tất: {fc_res.get('reason')}",
                    type="warning",
                )
        except ImportError:
            notice(
                "ℹ️ Báo cáo đã lưu. Quy trình dự báo liên tục sẽ chạy khi module dự báo hằng ngày được kích hoạt.",
                type="info",
            )
        except Exception as fc_exc:
            notice(
                f"⚠️ Báo cáo đã được lưu an toàn, nhưng bước cập nhật dự báo gặp lỗi: {fc_exc}. "
                "Dữ liệu dự báo cũ vẫn được giữ nguyên.",
                type="warning",
            )

    except (PermissionError, DuplicateReportError, ValueError) as exc:
        notice(f"Không thể lưu báo cáo: {exc}", type="error")
    except Exception as exc:
        notice(f"Lỗi hệ thống khi lưu báo cáo: {exc}", type="error")

# ---------------------------------------------------------------------------
# 5. DANH SÁCH BÁO CÁO ĐÃ LƯU & LỊCH SỬ CHỈNH SỬA
# ---------------------------------------------------------------------------
section_header("4. Báo cáo đã lưu gần đây & tổng hợp nhiều ngày")

try:
    df_reports = list_daily_reports(engine, cinema_key=None, limit=30)
    if df_reports.empty:
        notice("Chưa có báo cáo cuối ngày nào được lưu trong hệ thống.", type="info")
    else:
        agg = aggregate_daily_reports(df_reports.to_dict("records"))
        st.markdown(
            f"**Tổng hợp {agg['days_count']} bản ghi gần nhất:** "
            f"Khách thực tế **{agg['admit_actual']:,}** / Mục tiêu **{agg['admit_target']:,}** · "
            f"Lấp đầy **{format_metric_value(agg['occupancy'], 'pct2')}** · "
            f"%SR **{format_metric_value(agg['sr'], 'pct1')}** · "
            f"ATP **{format_metric_value(agg['atp'], 'currency_vnd')}** · "
            f"SPP **{format_metric_value(agg['spp'], 'currency_vnd')}** · "
            f"ASP **{format_metric_value(agg['asp'], 'currency_vnd')}**"
        )

        disp = df_reports.copy()
        disp["Tỷ lệ lấp đầy"] = disp.apply(
            lambda r: format_metric_value(
                compute_daily_report_metrics(
                    admit_target=int(r["admit_target"]),
                    admit_actual=int(r["admit_actual"]),
                    bo_net=float(r["bo_net"]),
                    co_net=float(r["co_net"]),
                    capacity=int(r["capacity"]),
                    concession_transactions=int(r["concession_transactions"]),
                )["occupancy"],
                "pct2",
            ),
            axis=1,
        )
        disp = disp[[
            "report_date", "cinema_name", "admit_target", "admit_actual",
            "bo_net", "co_net", "capacity", "concession_transactions",
            "Tỷ lệ lấp đầy", "status", "revision_no", "entered_by",
        ]].rename(columns={
            "report_date": "Ngày",
            "cinema_name": "Rạp",
            "admit_target": "Mục tiêu",
            "admit_actual": "Thực tế",
            "bo_net": "DT vé (VND)",
            "co_net": "DT bắp nước (VND)",
            "capacity": "Sức chứa",
            "concession_transactions": "GD bắp nước",
            "status": "Trạng thái",
            "revision_no": "Phiên bản",
            "entered_by": "Người nhập",
        })
        data_table(disp, key="dr_recent_table")

        if existing_report:
            with st.expander("Xem lịch sử chỉnh sửa của báo cáo đang chọn"):
                hist = get_daily_report_history(engine, existing_report["report_id"])
                if hist:
                    data_table(pd.DataFrame(hist), key="dr_history_table")
                else:
                    st.caption("Chưa có lịch sử chỉnh sửa.")
except Exception as exc:
    notice(f"Không thể tải danh sách báo cáo: {exc}", type="warning")
