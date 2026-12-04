"""
app/pages/1_KPI_Dashboard.py
-----------------------------
Page A — Executive Overview & KPI Dashboard (Task 10, Section 3).

Chỉ MANAGER truy cập trang này.
Dữ liệu lấy trực tiếp từ PostgreSQL cinema_dw qua Data Access Layer.
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ui.theme import setup_page, COLOR_PRIMARY, COLOR_SECONDARY
from app.ui.auth import check_permission, get_current_user
from app.ui.components import (
    kpi_card, section_header, notice, empty_state, summary_line, badge, data_table,
    page_header, panel_header,
)
from app.ui.charts import apply_chart_theme, plot_occupancy_heatmap
from app.ui.format import format_currency, format_percent, format_decimal, format_date
from app.data_access import (
    load_daily_kpi, load_kpi_summary, load_kpi_coverage_by_cinema,
    load_occupancy_summary, load_fnb_attach_summary, load_anomaly_summary,
    load_data_date_range,
)

# ---------------------------------------------------------------------------
setup_page("KPI Dashboard — Tổng Quan Vận Hành", "📊")

# ---------------------------------------------------------------------------
# 1. KIỂM TRA QUYỀN — MANAGER ONLY
# ---------------------------------------------------------------------------
check_permission(required_role="MANAGER", auto_stop=True)
user = get_current_user()

# ---------------------------------------------------------------------------
# 2. SIDEBAR NAVIGATION
# ---------------------------------------------------------------------------
from app.main import render_sidebar_navigation, render_standard_filters, CINEMA_MAP  # type: ignore
render_sidebar_navigation(user)

# ---------------------------------------------------------------------------
# 3. HEADER (FIGMA MAKE)
# ---------------------------------------------------------------------------
page_header(
    module_name="Tổng quan KPI",
    title="Tổng quan hiệu quả vận hành",
    subtitle="Theo dõi bức tranh kinh doanh, so sánh rạp và nhận diện tín hiệu vận hành — nguồn: PostgreSQL cinema_dw.",
    eyebrow="CINEMA ANALYTICS / KHÔNG GIAN VẬN HÀNH",
    user=user,
)

# ---------------------------------------------------------------------------
# 4. NGÀY DỮ LIỆU THỰC TẾ
# ---------------------------------------------------------------------------
min_dt, max_dt = load_data_date_range()
if max_dt:
    notice(
        f"📅 Dữ liệu giao dịch có trong hệ thống từ <strong>{format_date(min_dt)}</strong> "
        f"đến <strong>{format_date(max_dt)}</strong>. "
        "Nếu chọn khoảng ngày ngoài phạm vi này sẽ không có dữ liệu.",
        type="info",
    )
else:
    notice("⚠️ Không thể xác định phạm vi dữ liệu — PostgreSQL chưa kết nối.", type="warning")

# ---------------------------------------------------------------------------
# 5. BỘ LỌC CHUẨN
# ---------------------------------------------------------------------------
with st.container(border=True):
    panel_header("Bộ lọc phạm vi", "Lọc theo khoảng thời gian và cụm rạp (dữ liệu thực PostgreSQL)")
    col_q1, col_q2 = st.columns([2, 1])
    with col_q1:
        # Quick presets tương thích với dữ liệu thực
        if max_dt:
            preset_opts = [
                "Toàn bộ dữ liệu",
                "Kỳ dữ liệu mới nhất (tháng 9/2026)",
                "Quý 3/2026",
                "Tùy chọn...",
            ]
            preset = st.selectbox("Khoảng thời gian nhanh:", preset_opts, key="kpi_preset")
            if preset == "Toàn bộ dữ liệu":
                start_d, end_d = min_dt or date(2026, 1, 1), max_dt or date(2026, 9, 30)
            elif "tháng 9" in preset:
                start_d, end_d = date(2026, 9, 1), date(2026, 9, 30)
            elif "Quý 3" in preset:
                start_d, end_d = date(2026, 7, 1), date(2026, 9, 30)
            else:
                cr = st.date_input(
                    "Chọn khoảng ngày:",
                    value=(date(2026, 9, 1), date(2026, 9, 30)),
                    key="kpi_custom_range",
                )
                if isinstance(cr, (tuple, list)) and len(cr) == 2:
                    start_d, end_d = cr
                else:
                    start_d = end_d = date(2026, 9, 30)
        else:
            start_d, end_d = date(2026, 9, 1), date(2026, 9, 30)
            st.warning("Không thể tải ngày dữ liệu — dùng mặc định tháng 9/2026.")

    with col_q2:
        cinema_opts = ["Tất cả cụm rạp"] + list(CINEMA_MAP.values())
        cinema_sel = st.selectbox("Cụm rạp:", cinema_opts, key="kpi_cinema")
        if cinema_sel == "Tất cả cụm rạp":
            cinema_key = None
            cinema_label = "Tất cả cụm rạp"
        else:
            cinema_key = next((k for k, v in CINEMA_MAP.items() if v == cinema_sel), None)
            cinema_label = cinema_sel

    st.caption(f"**Áp dụng bộ lọc:** {cinema_label} | {format_date(start_d)} → {format_date(end_d)}")

# ---------------------------------------------------------------------------
# 6. LOAD DỮ LIỆU
# ---------------------------------------------------------------------------
with st.spinner("Đang tải dữ liệu KPI từ PostgreSQL..."):
    kpi_summary = load_kpi_summary(cinema_key, start_d, end_d)
    daily_df    = load_daily_kpi(cinema_key, start_d, end_d)
    occ_df      = load_occupancy_summary(cinema_key, start_d, end_d)
    fnb_df      = load_fnb_attach_summary(cinema_key, start_d, end_d)
    anom_sum    = load_anomaly_summary(cinema_key, start_d, end_d)
    coverage_df = load_kpi_coverage_by_cinema(start_d, end_d)

# Kiểm tra lỗi SQL trước khi kiểm tra empty state
if kpi_summary.get("status") == "ERROR" or daily_df.attrs.get("db_error"):
    st.error("❌ ERROR / UNAVAILABLE: Không thể tải dữ liệu KPI từ PostgreSQL. Vui lòng kiểm tra kết nối hoặc log hệ thống.")
    st.stop()

# Kiểm tra empty state
if kpi_summary.get("status") == "NO_DATA" or kpi_summary.get("data_days", 0) == 0:
    empty_state(
        f"Không có dữ liệu trong khoảng {format_date(start_d)} → {format_date(end_d)}.\n"
        f"Dữ liệu có sẵn từ {format_date(min_dt)} đến {format_date(max_dt)}.",
        icon="📭",
    )
    st.stop()

# ---------------------------------------------------------------------------
# 7. KPI CARDS
# ---------------------------------------------------------------------------
calendar_days = max((end_d - start_d).days + 1, 0)
active_days = kpi_summary.get("data_days", 0)
section_header("Chỉ Số KPI Tổng Hợp", icon="🎯")
summary_line([
    ("Số ngày có giao dịch", f"{active_days} ngày"),
    ("Số ngày lịch trong khoảng", f"{calendar_days} ngày"),
    ("Khoảng lọc", f"{format_date(start_d)} → {format_date(end_d)}"),
    ("Rạp", cinema_label),
])

with st.expander("🔎 Đối chiếu phạm vi & độ phủ ngày có giao dịch theo từng rạp", expanded=False):
    st.caption(
        "Phân biệt rõ **số ngày có giao dịch** (`active_days`) với **số ngày lịch trong khoảng** (`calendar_days`). "
        "Không kết luận mất dữ liệu chỉ dựa trên số ngày có giao dịch."
    )
    if coverage_df.attrs.get("db_error"):
        st.error("❌ ERROR / UNAVAILABLE: Không thể tải bảng độ phủ theo rạp.")
    elif not coverage_df.empty:
        st.dataframe(coverage_df, use_container_width=True, hide_index=True)

c1, c2, c3, c4 = st.columns(4)
with c1:
    total_rev = kpi_summary.get("ticket_revenue_clean", 0) + kpi_summary.get("fnb_revenue_clean", 0)
    kpi_card(
        title="Tổng doanh thu (Vé + F&B)",
        value=total_rev,
        compact_currency=True,
        icon="💰",
        help_text="Ticket Revenue Clean + F&B Revenue Clean. Không tổng hợp từ bảng khác để tránh double counting.",
    )
with c2:
    kpi_card(
        title="Doanh thu vé (Clean)",
        value=kpi_summary.get("ticket_revenue_clean", 0),
        kpi_key="revenue",
        compact_currency=True,
        icon="🎟️",
        help_text="SUM(ticket_revenue_clean) — chỉ bao gồm giao dịch không bất thường (is_anomaly=0).",
    )
with c3:
    kpi_card(
        title="Doanh thu F&B (Clean)",
        value=kpi_summary.get("fnb_revenue_clean", 0),
        kpi_key="revenue",
        compact_currency=True,
        icon="🍿",
        help_text="SUM(fnb_revenue_clean) — doanh thu bắp nước sạch (is_anomaly=0).",
    )
with c4:
    kpi_card(
        title="Tổng vé sạch",
        value=kpi_summary.get("ticket_qty_clean", 0),
        kpi_key="tickets",
        unit="vé",
        icon="🎫",
        help_text="SUM(ticket_qty_clean) — số vé không bất thường.",
    )

c5, c6, c7, c8 = st.columns(4)
with c5:
    atp = kpi_summary.get("atp_clean")
    kpi_card(
        title="Giá vé trung bình (ATP Clean)",
        value=atp,
        kpi_key="atp",
        icon="💳",
        help_text="ticket_revenue_clean / ticket_qty_clean. Chỉ trên dữ liệu Clean.",
    )
with c6:
    # Weighted occupancy từ occ_df
    if not occ_df.empty:
        total_qty_clean  = occ_df["total_qty_clean"].sum()
        total_cap        = occ_df["total_capacity"].sum()
        weighted_occ = total_qty_clean / total_cap if total_cap > 0 else 0
        kpi_card(
            title="Weighted Occupancy",
            value=weighted_occ,
            kpi_key="occupancy",
            icon="💺",
            help_text=(
                "SUM(qty_clean) / SUM(capacity) — gia quyền theo sức chứa phòng. "
                "Denominator là tổng capacity của tất cả suất chiếu, không phải số phòng."
            ),
        )
    else:
        kpi_card(title="Weighted Occupancy", value=None, unit="%", icon="💺")
with c7:
    # Attach rate tổng hợp từ fnb_df
    if not fnb_df.empty:
        total_ticket_txn = fnb_df["ticket_txn_count"].sum()
        total_fnb_txn    = fnb_df["fnb_txn_count"].sum()
        attach_rate = total_fnb_txn / total_ticket_txn if total_ticket_txn > 0 else 0
        kpi_card(
            title="F&B Attach Rate (Raw)",
            value=attach_rate,
            kpi_key="fnb_attach_rate",
            icon="🛒",
            help_text=(
                "Attach Rate = fnb_txn_count / ticket_txn_count. Nhóm Raw — phân mẫu số là tổng giao dịch vé, "
                "không lọc is_anomaly (theo KPI Dictionary: Attach Rate thuộc nhóm Raw)."
            ),
        )
    else:
        kpi_card(title="F&B Attach Rate", value=None, unit="%", icon="🛒")
with c8:
    anom_status = anom_sum.get("status")
    if anom_status == "ERROR":
        kpi_card(
            title="Tỷ lệ suất bất thường",
            value="UNAVAILABLE",
            kpi_key="anomaly_count",
            icon="⚠️",
            help_text="Lỗi truy vấn vw_anomaly_showtime — không thay thế bằng 0.",
        )
    elif anom_status == "NO_DATA":
        kpi_card(
            title="Tỷ lệ suất bất thường",
            value=None,
            kpi_key="anomaly_count",
            unit="%",
            icon="⚠️",
            help_text="Không có suất chiếu trong khoảng lọc.",
        )
    else:
        anom_pct = anom_sum.get("anomaly_pct", 0) or 0
        kpi_card(
            title="Tỷ lệ suất bất thường",
            value=anom_pct / 100,
            kpi_key="anomaly_count",
            unit="%",
            icon="⚠️",
            help_text=(
                f"Suất có giao dịch bất thường / Tổng suất = "
                f"{anom_sum.get('anomaly_showtimes', 0):,}/{anom_sum.get('total_showtimes', 0):,}. "
                "Nguồn: vw_anomaly_showtime."
            ),
            reverse_delta_color=True,
        )

# ---------------------------------------------------------------------------
# 9. BIỂU ĐỒ DOANH THU THEO NGÀY & DOANH THU THEO RẠP (2:1)
# ---------------------------------------------------------------------------
col_rev_trend, col_rev_cinema = st.columns([1.65, 1])
with col_rev_trend:
    with st.container(border=True):
        panel_header("Xu hướng doanh thu theo ngày", "Doanh thu vé và F&B sạch (đồng)")
        if not daily_df.empty:
            fig_rev = go.Figure()
            for ck, grp in daily_df.groupby("cinema_key"):
                cname = grp["cinema_name"].iloc[0]
                fig_rev.add_trace(go.Scatter(
                    x=grp["full_date"],
                    y=grp["ticket_revenue_clean"],
                    name=f"Vé — {cname}",
                    mode="lines+markers",
                    hovertemplate="%{x|%d/%m/%Y}<br>Doanh thu vé: %{y:,.0f} đ<extra></extra>",
                ))
                fig_rev.add_trace(go.Scatter(
                    x=grp["full_date"],
                    y=grp["fnb_revenue_clean"],
                    name=f"F&B — {cname}",
                    mode="lines",
                    line=dict(dash="dot"),
                    hovertemplate="%{x|%d/%m/%Y}<br>Doanh thu F&B: %{y:,.0f} đ<extra></extra>",
                ))
            apply_chart_theme(fig_rev, height=360, x_title="Ngày", y_title="Doanh thu (đ)")
            st.plotly_chart(fig_rev, use_container_width=True)
        else:
            empty_state("Không có dữ liệu doanh thu theo ngày.", icon="📉")

with col_rev_cinema:
    with st.container(border=True):
        panel_header("Cơ cấu doanh thu theo rạp", "Tổng doanh thu Vé + F&B (đồng)")
        if not daily_df.empty:
            cinema_rev = daily_df.groupby(["cinema_key", "cinema_name"]).agg(
                ticket_rev=("ticket_revenue_clean", "sum"),
                fnb_rev=("fnb_revenue_clean", "sum"),
            ).reset_index()
            fig_bar = go.Figure()
            fig_bar.add_trace(go.Bar(
                x=cinema_rev["cinema_name"],
                y=cinema_rev["ticket_rev"],
                name="Doanh thu vé",
                marker_color="#2563EB",
                hovertemplate="%{x}<br>Vé: %{y:,.0f} đ<extra></extra>",
            ))
            fig_bar.add_trace(go.Bar(
                x=cinema_rev["cinema_name"],
                y=cinema_rev["fnb_rev"],
                name="Doanh thu F&B",
                marker_color="#A5B4FC",
                hovertemplate="%{x}<br>F&B: %{y:,.0f} đ<extra></extra>",
            ))
            fig_bar.update_layout(barmode="stack")
            apply_chart_theme(fig_bar, height=360)
            st.plotly_chart(fig_bar, use_container_width=True)
        else:
            empty_state("Không có dữ liệu.")

# ---------------------------------------------------------------------------
# 10. XU HƯỚNG SỐ VÉ & F&B ATTACH RATE
# ---------------------------------------------------------------------------
col_b1, col_b2 = st.columns(2)
with col_b1:
    with st.container(border=True):
        panel_header("Xu hướng số vé sạch theo ngày", "Đơn vị: vé (is_anomaly=0)")
        if not daily_df.empty:
            fig_qty = go.Figure()
            for ck, grp in daily_df.groupby("cinema_key"):
                cname = grp["cinema_name"].iloc[0]
                fig_qty.add_trace(go.Bar(
                    x=grp["full_date"],
                    y=grp["ticket_qty_clean"],
                    name=cname,
                    hovertemplate="%{x|%d/%m/%Y}<br>Số vé: %{y:,.0f}<extra></extra>",
                ))
            fig_qty.update_layout(barmode="stack")
            apply_chart_theme(fig_qty, height=340, x_title="Ngày", y_title="Vé")
            st.plotly_chart(fig_qty, use_container_width=True)
        else:
            empty_state("Không có dữ liệu số vé.")

with col_b2:
    with st.container(border=True):
        panel_header("Xu hướng F&B Attach Rate", "Nhóm Raw: fnb_txn_count / ticket_txn_count")
        if not fnb_df.empty:
            fig_fnb = go.Figure()
            for ck, grp in fnb_df.groupby("cinema_key"):
                cname = grp["cinema_name"].iloc[0]
                fig_fnb.add_trace(go.Scatter(
                    x=grp["full_date"],
                    y=grp["attach_rate"],
                    name=cname,
                    mode="lines+markers",
                    hovertemplate="%{x|%d/%m/%Y}<br>Attach Rate: %{y:.1%}<extra></extra>",
                ))
            fig_fnb.add_hline(y=0.35, line_dash="dash", line_color="#F59E0B",
                              annotation_text="Ngưỡng 35% (KPI-FNB-DROP MEDIUM)")
            apply_chart_theme(fig_fnb, height=340, x_title="Ngày", y_title="Attach Rate")
            fig_fnb.update_yaxes(tickformat=".0%")
            st.plotly_chart(fig_fnb, use_container_width=True)
            st.caption("📌 Nguồn: vw_fnb_attach (nhóm Raw — không lọc is_anomaly).")
        else:
            empty_state("Không có dữ liệu F&B Attach Rate.")

# ---------------------------------------------------------------------------
# 11. OCCUPANCY HEATMAP
# ---------------------------------------------------------------------------
with st.container(border=True):
    panel_header("Weighted Occupancy theo Rạp & Ngày", "SUM(qty_clean) / SUM(capacity)")
    if not occ_df.empty:
        pivot = occ_df.pivot_table(
            index="cinema_name", columns="full_date", values="weighted_occupancy", aggfunc="mean"
        )
        if not pivot.empty:
            x_labs = [format_date(c) for c in pivot.columns]
            fig_hm = plot_occupancy_heatmap(
                pivot,
                x_labels=x_labs,
                y_labels=list(pivot.index),
                title="",
                height=290,
            )
            st.plotly_chart(fig_hm, use_container_width=True)
            st.caption(
                "⚠️ Denominator là tổng capacity tất cả suất chiếu — không phải số phòng hoặc số ghế đơn lẻ."
            )
        else:
            empty_state("Không đủ dữ liệu để vẽ heatmap.")
    else:
        empty_state("Không có dữ liệu occupancy.")

# ---------------------------------------------------------------------------
# 12. THỐNG KÊ DỮ LIỆU BẤT THƯỜNG
# ---------------------------------------------------------------------------
with st.container(border=True):
    panel_header("Thống kê dữ liệu bất thường", "Phát hiện bởi ETL pipeline (is_anomaly=1) · Nguồn: vw_anomaly_showtime")
    if anom_sum.get("status") == "ERROR":
        st.error("❌ ERROR / UNAVAILABLE: Không thể truy vấn thống kê bất thường từ `vw_anomaly_showtime`.")
    elif anom_sum.get("status") == "OK":
        col_a1, col_a2, col_a3 = st.columns(3)
        with col_a1:
            kpi_card("Tổng suất chiếu", f"{anom_sum.get('total_showtimes', 0):,}", icon="🎬")
        with col_a2:
            kpi_card("Suất có bất thường", f"{anom_sum.get('anomaly_showtimes', 0):,}", icon="🚩")
        with col_a3:
            kpi_card("Tỷ lệ bất thường", f"{format_percent((anom_sum.get('anomaly_pct', 0) or 0) / 100)}", icon="📊")

        if (anom_sum.get("anomaly_pct") or 0) >= 30:
            notice(
                f"⚠️ Tỷ lệ suất bất thường {anom_sum['anomaly_pct']:.1f}% ≥ 30% — "
                "ngưỡng rule KPI-ANOM-HIGH. Cần kiểm toán dữ liệu giao dịch.",
                type="warning",
            )
        notice(
            "KPI Clean đã loại trừ các giao dịch bất thường (is_anomaly=1). Nguồn: vw_anomaly_showtime.",
            type="info",
        )
    else:
        empty_state("Không có dữ liệu suất chiếu bất thường trong khoảng đã chọn.")

# ---------------------------------------------------------------------------
# 13. DOWNLOAD DỮ LIỆU
# ---------------------------------------------------------------------------
with st.container(border=True):
    panel_header("Bảng dữ liệu KPI theo ngày & Xuất CSV/Excel", "Dữ liệu sạch theo phạm vi lọc hiện tại")
    if not daily_df.empty:
        data_table(daily_df, download_name="kpi_daily.csv", key="kpi_daily", max_rows=100)
    else:
        empty_state("Không có dữ liệu để xuất.")
