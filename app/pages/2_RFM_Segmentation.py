"""
app/pages/2_RFM_Segmentation.py
--------------------------------
Nhóm khách hàng (Manager-First UX).

Chỉ MANAGER truy cập.
Dữ liệu: rfm_result, rfm_cluster_profile, model_metrics.
Giữ nguyên phân biệt k=3 thực tế với 6 nhóm nghiệp vụ tham chiếu trong phần nghiên cứu.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ui.theme import setup_page, CHART_PALETTE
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
from app.ui.charts import apply_chart_theme
from app.ui.format import format_currency, format_date, format_decimal, format_percent
from app.data_access import (
    load_rfm_cluster_profile,
    load_rfm_dates,
    load_rfm_distribution,
    load_rfm_model_metrics,
)

# ---------------------------------------------------------------------------
setup_page("Nhóm khách hàng — Cinema Analytics", "👥")

# ---------------------------------------------------------------------------
check_permission(required_role="MANAGER", auto_stop=True)
user = get_current_user()

from app.main import render_sidebar_navigation  # type: ignore
render_sidebar_navigation(user)

# ---------------------------------------------------------------------------
page_header(
    module_name="Nhóm khách hàng",
    title="Nhóm khách hàng",
    subtitle="Hiểu thói quen quay lại và mức chi tiêu của hội viên để xây dựng ưu đãi phù hợp.",
    eyebrow="QUẢN LÝ RẠP PHIM / KHÁCH HÀNG",
    user=user,
)

# ---------------------------------------------------------------------------
# LOAD DỮ LIỆU
# ---------------------------------------------------------------------------
with st.spinner("Đang tải dữ liệu nhóm khách hàng..."):
    profile_df = load_rfm_cluster_profile()
    dist_df = load_rfm_distribution()
    metrics_df = load_rfm_model_metrics()
    rfm_dates = load_rfm_dates()

if dist_df.attrs.get("db_error") or profile_df.attrs.get("db_error"):
    st.error("❌ Không thể tải dữ liệu nhóm khách hàng từ cơ sở dữ liệu.")
    st.stop()

if dist_df.empty and profile_df.empty:
    empty_state("Chưa có dữ liệu phân nhóm khách hàng trong hệ thống.", icon="📭")
    st.stop()

calc_date = rfm_dates.get("calculated_at")
last_txn_date = rfm_dates.get("last_member_txn_date")

# Cảnh báo độ mới dữ liệu — không ẩn sau tooltip
if last_txn_date or calc_date:
    today = date.today()
    ref_freshness = last_txn_date or calc_date
    age_days = (today - ref_freshness).days
    if age_days > 30:
        notice(
            f"⚠️ <strong>Dữ liệu giao dịch hội viên đã cũ ({age_days} ngày):</strong> "
            f"Giao dịch hội viên gần nhất ghi nhận vào ngày <strong>{format_date(last_txn_date) if last_txn_date else 'N/A'}</strong>. "
            "Cần cập nhật dữ liệu bán vé mới trước khi chạy chiến dịch chăm sóc khách hàng.",
            type="warning",
        )
else:
    notice("⚠️ Không xác định được ngày giao dịch hội viên gần nhất.", type="warning")

# ---------------------------------------------------------------------------
# CHỈ SỐ CHÍNH (3 THẺ KPI)
# ---------------------------------------------------------------------------
total_members = int(dist_df["member_count"].sum()) if not dist_df.empty else 0
actual_k = len(dist_df) if not dist_df.empty else 0

col_h, col_t = st.columns([4, 1])
with col_h:
    section_header("Tổng quan hội viên", icon="📊")
with col_t:
    info_popover(
        label="Giải thích nhóm khách hàng",
        meaning="Hội viên được tự động gom thành các nhóm có hành vi mua vé tương đồng dựa trên: số ngày kể từ lần mua gần nhất, số lần mua và tổng chi tiêu.",
        formula="Phân nhóm dựa trên dữ liệu giao dịch của khách hàng có thẻ thành viên (loại trừ khách vãng lai).",
        source="Dữ liệu giao dịch hội viên trong hệ thống.",
        limitation=f"Dữ liệu giao dịch hội viên đến ngày {format_date(last_txn_date) if last_txn_date else 'N/A'}. Hiện hệ thống đang chia thành {actual_k} nhóm thực tế.",
    )

c1, c2, c3 = st.columns(3)
with c1:
    kpi_card(title="Tổng hội viên", value=total_members, unit="hội viên", icon="👥")
with c2:
    kpi_card(title="Số nhóm hiện có", value=actual_k, unit="nhóm", icon="◈")
with c3:
    kpi_card(
        title="Giao dịch hội viên gần nhất",
        value=format_date(last_txn_date) if last_txn_date else "N/A",
        icon="📅",
    )

# Đặt tên hiển thị thân thiện theo hành vi từ rfm_cluster_profile
_CLUSTER_NAME_MAP: dict[int, str] = {}
if not profile_df.empty and {"cluster_id", "cluster_name"}.issubset(profile_df.columns):
    for _, pr in profile_df.iterrows():
        cid_val = pr.get("cluster_id")
        cname_val = str(pr.get("cluster_name") or "").strip()
        if pd.notna(cid_val) and cname_val:
            _CLUSTER_NAME_MAP[int(cid_val)] = cname_val

_SEGMENT_DESCRIPTIONS = {
    "VIP": "Mua vé gần đây, tần suất cao và chi tiêu lớn nhất; tỷ lệ mua combo cao.",
    "Trung thành": "Quay lại đều đặn với tần suất và mức chi tiêu ổn định.",
    "Tiềm năng": "Mới phát sinh giao dịch hoặc chi tiêu trung bình, có dư địa tăng tần suất.",
    "Mới": "Hội viên mới gia nhập, số lần mua còn ít.",
    "Có nguy cơ rời bỏ": "Lâu chưa quay lại rạp hoặc tần suất giảm rõ rệt so với nhóm tích cực.",
    "Ngủ đông": "Đã rất lâu không phát sinh giao dịch, tần suất và chi tiêu thấp.",
}


def _cluster_label(cid_raw: object, fallback_name: object = None) -> str:
    if pd.notna(cid_raw):
        cid_int = int(float(cid_raw))
        if cid_int in _CLUSTER_NAME_MAP:
            return _CLUSTER_NAME_MAP[cid_int]
        if fallback_name and str(fallback_name).strip():
            return str(fallback_name).strip()
        return f"Nhóm {cid_int}"
    return "Chưa phân nhóm"


def _friendly_group_name(row: pd.Series) -> str:
    return _cluster_label(row.get("cluster_id"), row.get("cluster_name"))


def _describe_group(name: str, row: pd.Series) -> str:
    if name in _SEGMENT_DESCRIPTIONS:
        return _SEGMENT_DESCRIPTIONS[name]
    rec = format_decimal(row.get("avg_recency", 0), 1)
    freq = format_decimal(row.get("avg_frequency", 0), 1)
    mon = format_currency(row.get("avg_monetary", 0), compact=True)
    return f"Trung bình {rec} ngày chưa quay lại, {freq} lần mua, chi tiêu {mon}."

# ---------------------------------------------------------------------------
# HAI BIỂU ĐỒ CHÍNH
# ---------------------------------------------------------------------------
if not dist_df.empty:
    dist_sorted = dist_df.sort_values("member_count", ascending=False).copy()
    dist_sorted["group_label"] = dist_sorted.apply(_friendly_group_name, axis=1)

    col_bar, col_spend = st.columns(2)
    with col_bar:
        with st.container(border=True):
            panel_header("Số lượng hội viên theo nhóm", "Xếp hạng từ nhóm đông nhất")
            fig_bar = go.Figure(go.Bar(
                y=dist_sorted["group_label"],
                x=dist_sorted["member_count"],
                orientation="h",
                marker_color=CHART_PALETTE[0],
                text=[f"{int(v):,} ({v / max(total_members, 1):.1%})" for v in dist_sorted["member_count"]],
                textposition="auto",
                hovertemplate="%{y}: %{x:,} hội viên<extra></extra>",
            ))
            fig_bar.update_yaxes(autorange="reversed")
            apply_chart_theme(fig_bar, height=340, x_title="Số hội viên", show_legend=False)
            st.plotly_chart(fig_bar, use_container_width=True)

    with col_spend:
        with st.container(border=True):
            panel_header("Chi tiêu trung bình theo nhóm", "Tổng chi tiêu bình quân của mỗi hội viên")
            fig_mon = go.Figure(go.Bar(
                x=dist_sorted["group_label"],
                y=dist_sorted["avg_monetary"],
                marker_color=CHART_PALETTE[1],
                text=[format_currency(v, compact=True) for v in dist_sorted["avg_monetary"]],
                textposition="auto",
                hovertemplate="%{x}<br>Chi tiêu TB: %{y:,.0f} đ<extra></extra>",
            ))
            apply_chart_theme(fig_mon, height=340, y_title="Chi tiêu TB (đ)", show_legend=False)
            st.plotly_chart(fig_mon, use_container_width=True)

# ---------------------------------------------------------------------------
# BẢNG TÓM TẮT DỄ HIỂU + ĐIỀU GÌ CẦN CHÚ Ý?
# ---------------------------------------------------------------------------
if not dist_df.empty:
    with st.container(border=True):
        panel_header("Đặc điểm từng nhóm khách hàng", "Tóm tắt tần suất mua, mức chi tiêu và thời gian quay lại")
        tbl = dist_df.copy()
        tbl["Nhóm khách hàng"] = tbl.apply(_friendly_group_name, axis=1)
        tbl["Đặc điểm hành vi"] = tbl.apply(lambda r: _describe_group(r["Nhóm khách hàng"], r), axis=1)
        tbl["Số hội viên"] = tbl["member_count"].apply(lambda x: f"{int(x):,}")
        tbl["Tỷ trọng"] = tbl["member_count"].apply(lambda x: f"{int(x) / max(total_members, 1):.1%}")
        tbl["Số ngày từ lần mua cuối (TB)"] = tbl["avg_recency"].apply(lambda x: f"{format_decimal(x, 1)} ngày")
        tbl["Số lần mua (TB)"] = tbl["avg_frequency"].apply(lambda x: f"{format_decimal(x, 1)} lần")
        tbl["Chi tiêu TB"] = tbl["avg_monetary"].apply(lambda x: format_currency(x, compact=True))
        st.dataframe(
            tbl[["Nhóm khách hàng", "Đặc điểm hành vi", "Số hội viên", "Tỷ trọng", "Số ngày từ lần mua cuối (TB)", "Số lần mua (TB)", "Chi tiêu TB"]],
            use_container_width=True,
            hide_index=True,
        )

    largest = dist_df.sort_values("member_count", ascending=False).iloc[0]
    highest_spend = dist_df.sort_values("avg_monetary", ascending=False).iloc[0]
    highest_recency = dist_df.sort_values("avg_recency", ascending=False).iloc[0]
    largest_name = _friendly_group_name(largest)
    highest_spend_name = _friendly_group_name(highest_spend)
    highest_recency_name = _friendly_group_name(highest_recency)

    attention_items = [
        f"Nhóm đông nhất là **{largest_name}** với {int(largest['member_count']):,} hội viên ({int(largest['member_count']) / max(total_members, 1):.1%}).",
        f"Nhóm chi tiêu cao nhất là **{highest_spend_name}** (trung bình {format_currency(highest_spend['avg_monetary'], compact=True)}/hội viên).",
        f"Nhóm lâu chưa quay lại nhất là **{highest_recency_name}** (trung bình {format_decimal(highest_recency['avg_recency'], 1)} ngày kể từ lần mua gần nhất).",
    ]
    attention_box(attention_items, title="Điều gì cần chú ý?", level="info")

    with st.container(border=True):
        panel_header("Gợi ý hành động cho quản lý", "Các hướng chăm sóc phù hợp theo từng nhóm")
        st.markdown(f"• **Giữ chân nhóm chi tiêu cao ({highest_spend_name}):** Ưu tiên quyền lợi thành viên, đặt vé sớm hoặc tặng combo bắp nước dịp sinh nhật.")
        st.markdown(f"• **Kích thích quay lại ({highest_recency_name}):** Gửi thông báo phim mới sắp chiếu hoặc ưu đãi vé vào các ngày giữa tuần.")
        st.markdown("• **Chuyển đổi nhóm phổ thông:** Khuyến khích nâng hạng thành viên khi mua kèm combo bắp nước.")

# ---------------------------------------------------------------------------
# THÔNG TIN KỸ THUẬT & KIỂM ĐỊNH (THU GỌN)
# ---------------------------------------------------------------------------
with st.expander("🔬 Thông tin kỹ thuật & kiểm định (dành cho nghiên cứu)", expanded=False):
    st.markdown(
        f"• **Mô hình thực tế:** K-Means chọn **k={actual_k}** theo Silhouette Score (nguồn: `rfm_result`, `rfm_cluster_profile`).  \n"
        f"• **Ngày chạy mô hình (`calculated_at`):** {format_date(calc_date) if calc_date else 'N/A'}  \n"
        f"• **Ngày giao dịch hội viên cuối (`last_member_txn_date`):** {format_date(last_txn_date) if last_txn_date else 'N/A'}"
    )
    notice(
        "<strong>Lưu ý khoa học:</strong> Hệ thống có tài liệu tham chiếu 6 nhóm nghiệp vụ (VIP, Trung thành, Tiềm năng, Mới, Thụ động, Có nguy cơ rời bỏ), "
        "nhưng đây chỉ là <strong>thiết kế tham chiếu</strong> — không phải kết quả mô hình K-Means. Kết quả thực tế của mô hình là k=3 cụm.",
        type="warning",
    )

    if not dist_df.empty:
        categories = ["Recency (ngày)", "Frequency (lần)", "Monetary (triệu đ)"]
        fig_radar = go.Figure()
        for idx, (_, row) in enumerate(dist_df.iterrows()):
            r_val = float(row.get("avg_recency", 0) or 0)
            f_val = float(row.get("avg_frequency", 0) or 0)
            m_val = float(row.get("avg_monetary", 0) or 0) / 1_000_000
            fig_radar.add_trace(go.Scatterpolar(
                r=[r_val, f_val, m_val],
                theta=categories,
                fill="toself",
                name=_friendly_group_name(row),
                line=dict(color=CHART_PALETTE[idx % len(CHART_PALETTE)]),
            ))
        apply_chart_theme(fig_radar, title="RFM Radar Profile (k=3)", height=320)
        fig_radar.update_layout(polar=dict(radialaxis=dict(visible=True)))
        st.plotly_chart(fig_radar, use_container_width=True)

    if not profile_df.empty:
        st.markdown("**Bảng `rfm_cluster_profile` chi tiết:**")
        data_table(profile_df, download_name="rfm_cluster_profile.csv", key="rfm_profile")

    if not metrics_df.empty:
        st.markdown("**Model Metrics (`model_metrics`):**")
        st.dataframe(metrics_df, use_container_width=True, hide_index=True)
