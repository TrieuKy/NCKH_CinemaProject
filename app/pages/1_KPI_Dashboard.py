"""
app/pages/1_KPI_Dashboard.py
-----------------------------
Tổng quan kinh doanh (Manager-First UX).

Chỉ MANAGER truy cập trang này.
Dữ liệu lấy trực tiếp từ PostgreSQL cinema_dw qua Data Access Layer.
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ui.theme import setup_page
from app.ui.auth import check_permission, get_current_user
from app.ui.components import (
    attention_box,
    data_table,
    empty_state,
    info_popover,
    kpi_card,
    notice,
    page_header,
    panel_header,
    section_header,
)
from app.ui.charts import apply_chart_theme, plot_occupancy_heatmap
from app.ui.format import format_currency, format_date, format_percent
from app.data_access import (
    load_anomaly_summary,
    load_daily_kpi,
    load_data_date_range,
    load_fnb_attach_summary,
    load_kpi_by_period,
    load_kpi_coverage_by_cinema,
    load_kpi_summary,
    load_occupancy_summary,
)

# ---------------------------------------------------------------------------
setup_page("Tổng quan kinh doanh — Cinema Analytics", "📊")

# ---------------------------------------------------------------------------
# 1. KIỂM TRA QUYỀN — MANAGER ONLY
# ---------------------------------------------------------------------------
check_permission(required_role="MANAGER", auto_stop=True)
user = get_current_user()

from app.main import CINEMA_MAP, render_sidebar_navigation  # type: ignore
render_sidebar_navigation(user)

# ---------------------------------------------------------------------------
# 2. HEADER
# ---------------------------------------------------------------------------
page_header(
    module_name="Tổng quan kinh doanh",
    title="Tổng quan kinh doanh",
    subtitle="Theo dõi doanh thu, lượng vé bán, tỷ lệ lấp đầy ghế và sức mua bắp nước tại các cụm rạp.",
    eyebrow="QUẢN LÝ RẠP PHIM / TỔNG QUAN",
    user=user,
)

# ---------------------------------------------------------------------------
# 3. PHẠM VI DỮ LIỆU & BỘ LỌC
# ---------------------------------------------------------------------------
min_dt, max_dt = load_data_date_range()
if not max_dt:
    notice("⚠️ Chưa kết nối được cơ sở dữ liệu giao dịch. Vui lòng kiểm tra lại hệ thống.", type="warning")

with st.container(border=True):
    col_q1, col_q2, col_q3, col_q4 = st.columns([1.6, 1.2, 1.0, 1.2])
    ref_end = max_dt or date(2026, 9, 30)
    ref_min = min_dt or date(2025, 10, 1)

    with col_q1:
        preset_opts = [
            "30 ngày mới nhất có dữ liệu",
            "7 ngày mới nhất có dữ liệu",
            "1 năm gần nhất",
            "Tùy chọn...",
        ]
        preset = st.selectbox("Khoảng thời gian:", preset_opts, index=0, key="kpi_preset")
        if preset == "30 ngày mới nhất có dữ liệu":
            end_d = ref_end
            start_d = max(ref_min, end_d - timedelta(days=29))
            default_gran_idx = 0  # Ngày
        elif preset == "7 ngày mới nhất có dữ liệu":
            end_d = ref_end
            start_d = max(ref_min, end_d - timedelta(days=6))
            default_gran_idx = 0  # Ngày
        elif preset == "1 năm gần nhất":
            end_d = ref_end
            start_d = max(ref_min, end_d - timedelta(days=364))
            default_gran_idx = 2  # Tháng (12 cột)
        else:
            cr = st.date_input(
                "Chọn khoảng ngày:",
                value=(max(ref_min, ref_end - timedelta(days=29)), ref_end),
                key="kpi_custom_range",
            )
            if isinstance(cr, (tuple, list)) and len(cr) == 2:
                start_d, end_d = cr
            else:
                start_d = end_d = ref_end
            default_gran_idx = 2 if (end_d - start_d).days > 60 else 0

    with col_q2:
        cinema_opts = ["Tất cả cụm rạp"] + list(CINEMA_MAP.values())
        cinema_sel = st.selectbox("Cụm rạp:", cinema_opts, key="kpi_cinema")
        if cinema_sel == "Tất cả cụm rạp":
            cinema_key = None
            cinema_label = "Tất cả cụm rạp"
        else:
            cinema_key = next((k for k, v in CINEMA_MAP.items() if v == cinema_sel), None)
            cinema_label = cinema_sel

    with col_q3:
        gran_opts = ["Ngày", "Tuần", "Tháng", "Năm"]
        gran_sel = st.selectbox("Tổng hợp theo:", gran_opts, index=default_gran_idx, key="kpi_granularity")
        gran_code = {"Ngày": "day", "Tuần": "week", "Tháng": "month", "Năm": "year"}[gran_sel]

    with col_q4:
        src_opts = [
            "Tất cả (chống cộng trùng)",
            "Chỉ Báo cáo cuối ngày",
            "Chỉ Dữ liệu giao dịch",
        ]
        src_sel = st.selectbox("Nguồn số liệu:", src_opts, index=0, key="kpi_source_mode")
        source_mode = {
            "Tất cả (chống cộng trùng)": "COMBINED",
            "Chỉ Báo cáo cuối ngày": "MANAGER_ONLY",
            "Chỉ Dữ liệu giao dịch": "DW_ONLY",
        }[src_sel]

    date_hint = (
        f"Dữ liệu khả dụng: {format_date(min_dt)} → {format_date(max_dt)}"
        if min_dt and max_dt
        else "Chưa xác định khoảng ngày dữ liệu"
    )
    st.caption(
        f"**Phạm vi đang xem:** {cinema_label} · {format_date(start_d)} → {format_date(end_d)} "
        f"· Tổng hợp theo **{gran_sel}** · ({date_hint})"
    )

# ---------------------------------------------------------------------------
# 4. LOAD DỮ LIỆU
# ---------------------------------------------------------------------------
with st.spinner("Đang tải số liệu kinh doanh..."):
    kpi_summary = load_kpi_summary(cinema_key, start_d, end_d, source_mode=source_mode)
    period_df   = load_kpi_by_period(cinema_key, start_d, end_d, granularity=gran_code, source_mode=source_mode)
    daily_df    = load_daily_kpi(cinema_key, start_d, end_d, source_mode=source_mode)
    occ_df      = load_occupancy_summary(cinema_key, start_d, end_d)
    fnb_df      = load_fnb_attach_summary(cinema_key, start_d, end_d)
    anom_sum    = load_anomaly_summary(cinema_key, start_d, end_d)
    coverage_df = load_kpi_coverage_by_cinema(start_d, end_d)

if kpi_summary.get("status") == "ERROR" or daily_df.attrs.get("db_error"):
    st.error("❌ Không thể tải dữ liệu kinh doanh từ hệ thống. Vui lòng kiểm tra kết nối cơ sở dữ liệu.")
    st.stop()

if kpi_summary.get("status") == "NO_DATA" or kpi_summary.get("data_days", 0) == 0:
    empty_state(
        f"Không có giao dịch trong khoảng {format_date(start_d)} → {format_date(end_d)}.\n"
        f"Dữ liệu hiện có từ {format_date(min_dt)} đến {format_date(max_dt)}.",
        icon="📭",
    )
    st.stop()

# ---------------------------------------------------------------------------
# 5. CHỈ SỐ CHÍNH (TỐI ĐA 5 THẺ KPI)
# ---------------------------------------------------------------------------
ticket_rev = float(kpi_summary.get("ticket_revenue_clean", 0) or 0)
fnb_rev = float(kpi_summary.get("fnb_revenue_clean", 0) or 0)
total_rev = ticket_rev + fnb_rev
ticket_qty = int(kpi_summary.get("ticket_qty_clean", 0) or 0)
atp = kpi_summary.get("atp_clean")

weighted_occ = None
if not occ_df.empty:
    total_qty_clean = occ_df["total_qty_clean"].sum()
    total_cap = occ_df["total_capacity"].sum()
    weighted_occ = total_qty_clean / total_cap if total_cap > 0 else 0

attach_rate = None
if not fnb_df.empty:
    total_ticket_txn = fnb_df["ticket_txn_count"].sum()
    total_fnb_txn = fnb_df["fnb_txn_count"].sum()
    attach_rate = total_fnb_txn / total_ticket_txn if total_ticket_txn > 0 else 0

col_hdr, col_tip = st.columns([4, 1])
with col_hdr:
    section_header("Tình hình kinh doanh chính", icon="🎯")
with col_tip:
    info_popover(
        label="Giải thích chỉ số",
        meaning="Các chỉ số phản ánh doanh thu và lượng vé từ các giao dịch hợp lệ trong khoảng thời gian đã chọn.",
        formula="Tổng doanh thu = Doanh thu vé + Doanh thu bắp nước; Tỷ lệ lấp đầy ghế = Tổng vé bán / Tổng sức chứa các suất chiếu; Tỷ lệ giao dịch mua bắp nước = Số hóa đơn bắp nước / Số hóa đơn vé.",
        source="Dữ liệu bán vé và bắp nước hợp lệ của cụm rạp.",
        limitation=f"Dữ liệu cập nhật đến {format_date(max_dt)}. Tỷ lệ giao dịch mua bắp nước tính theo hóa đơn, không phải % từng cá nhân.",
    )

c1, c2, c3, c4, c5 = st.columns(5)
with c1:
    kpi_card(
        title="Tổng doanh thu",
        value=total_rev,
        compact_currency=True,
        icon="💰",
        help_text="Tổng doanh thu vé và bắp nước từ các giao dịch hợp lệ.",
    )
with c2:
    kpi_card(
        title="Doanh thu vé",
        value=ticket_rev,
        kpi_key="revenue",
        compact_currency=True,
        icon="🎟️",
        help_text="Tổng tiền bán vé hợp lệ trong kỳ.",
    )
with c3:
    kpi_card(
        title="Doanh thu bắp nước",
        value=fnb_rev,
        kpi_key="revenue",
        compact_currency=True,
        icon="🍿",
        help_text="Tổng tiền bán bắp nước hợp lệ trong kỳ.",
    )
with c4:
    kpi_card(
        title="Số vé bán",
        value=ticket_qty,
        kpi_key="tickets",
        unit="vé",
        icon="🎫",
        help_text=f"Giá vé trung bình: {format_currency(atp) if atp else 'N/A'}",
    )
with c5:
    kpi_card(
        title="Tỷ lệ lấp đầy ghế",
        value=weighted_occ,
        kpi_key="occupancy",
        icon="💺",
        help_text="Số vé bán chia cho tổng sức chứa các suất chiếu trong kỳ.",
    )

# ---------------------------------------------------------------------------
# 6. HAI BIỂU ĐỒ KINH DOANH CHÍNH
# ---------------------------------------------------------------------------
col_rev_trend, col_rev_cinema = st.columns([1.65, 1])
with col_rev_trend:
    with st.container(border=True):
        chart_title_map = {
            "day": "Doanh thu theo ngày",
            "week": "Doanh thu theo tuần",
            "month": "Doanh thu theo tháng",
            "year": "Doanh thu theo năm",
        }
        panel_header(
            chart_title_map.get(gran_code, "Doanh thu theo kỳ"),
            "Tách rõ doanh thu vé và doanh thu bắp nước (đã chống cộng trùng)",
        )
        if not period_df.empty and not period_df.attrs.get("db_error"):
            x_vals = period_df["period_date"]
            if gran_code == "month":
                x_vals = pd.to_datetime(period_df["period_date"]).dt.strftime("%m/%Y")
            elif gran_code == "year":
                x_vals = pd.to_datetime(period_df["period_date"]).dt.strftime("%Y")

            fig_rev = go.Figure()
            fig_rev.add_trace(go.Bar(
                x=x_vals,
                y=period_df["ticket_revenue_clean"],
                name="Doanh thu vé",
                marker_color="#2563EB",
                hovertemplate="%{x}<br>Doanh thu vé: %{y:,.0f} đ<extra></extra>",
            ))
            fig_rev.add_trace(go.Bar(
                x=x_vals,
                y=period_df["fnb_revenue_clean"],
                name="Doanh thu bắp nước",
                marker_color="#93C5FD",
                hovertemplate="%{x}<br>Bắp nước: %{y:,.0f} đ<extra></extra>",
            ))
            fig_rev.update_layout(barmode="stack")
            apply_chart_theme(fig_rev, height=360, x_title=gran_sel, y_title="Doanh thu (đ)")
            st.plotly_chart(fig_rev, use_container_width=True)

            peak_idx = period_df["total_revenue_clean"].idxmax()
            peak_row = period_df.loc[peak_idx]
            st.caption(
                f"Nhận xét: Kỳ đạt doanh thu cao nhất là **{format_date(peak_row['period_date'])}** "
                f"với tổng **{format_currency(peak_row['total_revenue_clean'], compact=True)}** "
                f"(vé {format_currency(peak_row['ticket_revenue_clean'], compact=True)}, "
                f"bắp nước {format_currency(peak_row['fnb_revenue_clean'], compact=True)})."
            )
        else:
            empty_state("Không có dữ liệu doanh thu trong khoảng thời gian đã chọn.", icon="📉")

with col_rev_cinema:
    with st.container(border=True):
        panel_header("So sánh doanh thu giữa các rạp", "Tổng doanh thu vé và bắp nước")
        if not daily_df.empty:
            cinema_rev = daily_df.groupby(["cinema_key", "cinema_name"]).agg(
                ticket_rev=("ticket_revenue_clean", "sum"),
                fnb_rev=("fnb_revenue_clean", "sum"),
            ).reset_index()
            cinema_rev["total_rev"] = cinema_rev["ticket_rev"] + cinema_rev["fnb_rev"]
            cinema_rev = cinema_rev.sort_values("total_rev", ascending=True)
            fig_bar = go.Figure()
            fig_bar.add_trace(go.Bar(
                y=cinema_rev["cinema_name"],
                x=cinema_rev["ticket_rev"],
                orientation="h",
                name="Doanh thu vé",
                marker_color="#2563EB",
                hovertemplate="%{y}<br>Vé: %{x:,.0f} đ<extra></extra>",
            ))
            fig_bar.add_trace(go.Bar(
                y=cinema_rev["cinema_name"],
                x=cinema_rev["fnb_rev"],
                orientation="h",
                name="Bắp nước",
                marker_color="#93C5FD",
                hovertemplate="%{y}<br>Bắp nước: %{x:,.0f} đ<extra></extra>",
            ))
            fig_bar.update_layout(barmode="stack")
            apply_chart_theme(fig_bar, height=360, x_title="Doanh thu (đ)", y_title="")
            st.plotly_chart(fig_bar, use_container_width=True)

            best_c = cinema_rev.iloc[-1]
            st.caption(
                f"Nhận xét: **{best_c['cinema_name']}** dẫn đầu với **{format_currency(best_c['total_rev'], compact=True)}**."
            )
        else:
            empty_state("Không có dữ liệu.")

# ---------------------------------------------------------------------------
# 7. ĐIỀU GÌ CẦN CHÚ Ý? & HÀNH ĐỘNG GỢI Ý
# ---------------------------------------------------------------------------
attention_items: list[str] = []
if not daily_df.empty:
    by_cinema = daily_df.groupby("cinema_name", as_index=False).agg(
        t_rev=("ticket_revenue_clean", "sum"),
        f_rev=("fnb_revenue_clean", "sum"),
    )
    by_cinema["tot"] = by_cinema["t_rev"] + by_cinema["f_rev"]
    top_row = by_cinema.sort_values("tot", ascending=False).iloc[0]
    attention_items.append(
        f"Rạp dẫn đầu doanh thu trong kỳ: {top_row['cinema_name']} ({format_currency(top_row['tot'], compact=True)})."
    )

if weighted_occ is not None:
    occ_pct_str = format_percent(weighted_occ, multiply=True)
    if weighted_occ < 0.40:
        attention_items.append(
            f"Tỷ lệ lấp đầy ghế trung bình đạt {occ_pct_str} — còn nhiều ghế trống ở các suất thấp điểm."
        )
    else:
        attention_items.append(f"Tỷ lệ lấp đầy ghế trung bình đạt {occ_pct_str}.")

if attach_rate is not None:
    att_str = format_percent(attach_rate, multiply=True)
    if attach_rate < 0.35:
        attention_items.append(
            f"Tỷ lệ giao dịch mua bắp nước đạt {att_str} (thấp hơn ngưỡng tham chiếu 35%) — nên xem xét ưu đãi combo."
        )
    else:
        attention_items.append(f"Tỷ lệ giao dịch mua bắp nước đạt {att_str} (tính theo tỷ lệ hóa đơn bắp nước / hóa đơn vé).")

anom_status = anom_sum.get("status")
anom_pct = float(anom_sum.get("anomaly_pct", 0) or 0)
if anom_status == "ERROR":
    attention_items.append("Không kiểm tra được dữ liệu suất chiếu bất thường do lỗi truy vấn hệ thống.")
elif anom_status == "OK" and anom_pct >= 30:
    attention_items.append(
        f"Có {anom_pct:.1f}% suất chiếu phát hiện giao dịch bất thường — cần rà soát lại dữ liệu bán vé tại quầy."
    )

attention_box(
    attention_items,
    title="Điều gì cần chú ý?",
    level="warning" if (anom_status == "OK" and anom_pct >= 30) or (attach_rate is not None and attach_rate < 0.35) else "info",
)

# Gợi ý hành động thực tế cho quản lý
with st.container(border=True):
    panel_header("Gợi ý điều hành", "Các bước tiếp theo quản lý có thể xem xét")
    actions: list[str] = []
    if weighted_occ is not None and weighted_occ < 0.45:
        actions.append("• **Tối ưu suất chiếu vắng khách:** Kiểm tra khung giờ có tỷ lệ lấp đầy thấp để điều chỉnh lịch chiếu hoặc áp dụng giá ưu đãi.")
    if attach_rate is not None and attach_rate < 0.40:
        actions.append("• **Thúc đẩy bán kèm bắp nước:** Dùng màn hình Mô phỏng kinh doanh để thử nghiệm gói combo vé + bắp nước trước khi triển khai.")
    if anom_status == "OK" and anom_pct >= 30:
        actions.append("• **Kiểm tra dữ liệu giao dịch:** Phối hợp kế toán/vận hành rà soát các suất có chênh lệch doanh thu hoặc số lượng vé.")
    if not actions:
        actions.append("• **Duy trì vận hành ổn định:** Tiếp tục theo dõi phản hồi khách hàng và đề xuất cải thiện theo từng cụm rạp.")
    for act in actions:
        st.markdown(act)

# ---------------------------------------------------------------------------
# 8. THÔNG TIN KỸ THUẬT & KIỂM ĐỊNH (THU GỌN)
# ---------------------------------------------------------------------------
with st.expander("🔬 Thông tin kỹ thuật & kiểm định (dành cho nghiên cứu)", expanded=False):
    calendar_days = max((end_d - start_d).days + 1, 0)
    active_days = kpi_summary.get("data_days", 0)
    st.caption(
        f"Phạm vi ngày có giao dịch (`active_days`): **{active_days}** ngày / "
        f"**{calendar_days}** ngày lịch. Nguồn: `vw_daily_kpi`, `vw_showtime_occupancy`, `vw_fnb_attach`, `vw_anomaly_showtime`."
    )

    if coverage_df.attrs.get("db_error"):
        st.error("❌ Không thể tải bảng độ phủ theo rạp.")
    elif not coverage_df.empty:
        st.markdown("**Độ phủ ngày có giao dịch theo từng rạp:**")
        st.dataframe(coverage_df, use_container_width=True, hide_index=True)

    col_b1, col_b2 = st.columns(2)
    with col_b1:
        if not daily_df.empty:
            fig_qty = go.Figure()
            for ck, grp in daily_df.groupby("cinema_key"):
                cname = grp["cinema_name"].iloc[0]
                fig_qty.add_trace(go.Bar(
                    x=grp["full_date"],
                    y=grp["ticket_qty_clean"],
                    name=cname,
                ))
            fig_qty.update_layout(barmode="stack")
            apply_chart_theme(fig_qty, title="Số vé ghi nhận hợp lệ theo ngày (quy tắc V1)", height=300, x_title="Ngày", y_title="Vé")
            st.plotly_chart(fig_qty, use_container_width=True)

    with col_b2:
        if not fnb_df.empty:
            fig_fnb = go.Figure()
            for ck, grp in fnb_df.groupby("cinema_key"):
                cname = grp["cinema_name"].iloc[0]
                fig_fnb.add_trace(go.Scatter(
                    x=grp["full_date"],
                    y=grp["attach_rate"],
                    name=cname,
                    mode="lines+markers",
                ))
            fig_fnb.add_hline(y=0.35, line_dash="dash", line_color="#F59E0B", annotation_text="Ngưỡng 35%")
            apply_chart_theme(fig_fnb, title="F&B Attach Rate (Raw: fnb_txn_count / ticket_txn_count)", height=300, x_title="Ngày", y_title="Attach Rate")
            fig_fnb.update_yaxes(tickformat=".0%")
            st.plotly_chart(fig_fnb, use_container_width=True)

    if not occ_df.empty:
        pivot = occ_df.pivot_table(
            index="cinema_name", columns="full_date", values="weighted_occupancy", aggfunc="mean"
        )
        if not pivot.empty:
            fig_hm = plot_occupancy_heatmap(
                pivot,
                x_labels=[format_date(c) for c in pivot.columns],
                y_labels=list(pivot.index),
                title="Weighted Occupancy theo Rạp & Ngày (SUM(qty_clean) / SUM(capacity))",
                height=260,
            )
            st.plotly_chart(fig_hm, use_container_width=True)

    if anom_status == "OK":
        st.markdown(
            f"**Kiểm tra bất thường (`vw_anomaly_showtime`):** "
            f"{anom_sum.get('anomaly_showtimes', 0):,} / {anom_sum.get('total_showtimes', 0):,} suất "
            f"({anom_pct:.1f}%)."
        )

    if not daily_df.empty:
        st.markdown("**Bảng dữ liệu chi tiết theo ngày & Xuất file:**")
        data_table(daily_df, download_name="kpi_daily.csv", key="kpi_daily", max_rows=100)
