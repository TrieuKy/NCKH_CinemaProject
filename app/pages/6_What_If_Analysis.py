"""
app/pages/6_What_If_Analysis.py
--------------------------------
Mô phỏng kinh doanh — Behavioral What-If (Manager-First UX).

Chỉ MANAGER truy cập.
Tích hợp core/what_if.py (simulate_behavioral_scenario) — chỉ đọc PostgreSQL,
không ghi dữ liệu, phân biệt rõ giả định mô phỏng với dự báo chắc chắn.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from typing import Optional

import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ui.theme import setup_page
from app.ui.auth import check_permission, get_current_user
from app.ui.components import (
    attention_box,
    empty_state,
    info_popover,
    kpi_card,
    notice,
    page_header,
    panel_header,
    section_header,
)
from app.ui.charts import apply_chart_theme
from app.ui.format import format_currency, format_date, format_percent
from app.data_access import (
    CINEMA_MAP,
    enforce_cinema_scope,
    load_data_date_range,
    load_what_if_baseline,
)
from core.what_if import BaselineMetrics, simulate_behavioral_scenario

# ---------------------------------------------------------------------------
setup_page("Mô phỏng kinh doanh — Cinema Analytics", "🎛️")

# ---------------------------------------------------------------------------
check_permission(required_role="MANAGER", auto_stop=True)
user = get_current_user() or {}

from app.main import render_sidebar_navigation  # type: ignore
render_sidebar_navigation(user)

# Cô lập session state theo user
current_owner = str(user.get("user_id") or user.get("username") or "")
if st.session_state.get("whatif_owner") != current_owner:
    for k in list(st.session_state.keys()):
        if isinstance(k, str) and k.startswith("whatif_"):
            del st.session_state[k]
    st.session_state["whatif_owner"] = current_owner

# ---------------------------------------------------------------------------
page_header(
    module_name="Mô phỏng kinh doanh",
    title="Mô phỏng kinh doanh",
    subtitle="Thử nghiệm trước các phương án điều chỉnh giá vé, ưu đãi bắp nước và xem tác động chéo đến tổng doanh thu.",
    eyebrow="QUẢN LÝ RẠP PHIM / MÔ PHỎNG",
    user=user,
)

# ---------------------------------------------------------------------------
# 1. CHỌN DỮ LIỆU NỀN
# ---------------------------------------------------------------------------
min_dt, max_dt = load_data_date_range()

with st.container(border=True):
    col_f1, col_f2 = st.columns([1, 2])
    with col_f1:
        cinema_options = ["Tất cả cụm rạp"] + list(CINEMA_MAP.values())
        cinema_sel = st.selectbox("Cụm rạp:", cinema_options, key="whatif_cinema_sel")
        requested_ck: Optional[int] = None
        if cinema_sel != "Tất cả cụm rạp":
            requested_ck = next((k for k, v in CINEMA_MAP.items() if v == cinema_sel), None)
        try:
            cinema_key = enforce_cinema_scope(user.get("role", "STAFF"), user.get("cinema_key"), requested_ck)
        except (PermissionError, ValueError) as exc:
            st.error(f"⛔ {exc}")
            st.stop()

    with col_f2:
        if min_dt and max_dt:
            preset = st.selectbox(
                "Kỳ dữ liệu làm mốc so sánh:",
                ["Kỳ dữ liệu mới nhất (tháng 9/2026)", "Quý 3/2026", "Toàn bộ dữ liệu"],
                key="whatif_preset",
            )
            if "tháng 9" in preset:
                start_d, end_d = date(2026, 9, 1), date(2026, 9, 30)
            elif "Quý 3" in preset:
                start_d, end_d = date(2026, 7, 1), date(2026, 9, 30)
            else:
                start_d, end_d = min_dt, max_dt
        else:
            start_d, end_d = date(2026, 9, 1), date(2026, 9, 30)

    st.caption(f"Mốc so sánh: **{cinema_sel}** · {format_date(start_d)} → {format_date(end_d)}")

with st.spinner("Đang tải số liệu làm mốc so sánh..."):
    base_res = load_what_if_baseline(cinema_key, start_d, end_d)

if base_res.get("status") in ("ERROR", "INVALID"):
    st.error(f"❌ {base_res.get('error', 'Không thể tải dữ liệu nền.')}")
    st.stop()

baseline: Optional[BaselineMetrics] = base_res.get("baseline")
if base_res.get("status") == "NO_DATA" or baseline is None:
    empty_state("Không có dữ liệu giao dịch trong kỳ đã chọn để mô phỏng.", icon="📭")
    st.stop()

# ---------------------------------------------------------------------------
# 2. MỐC SO SÁNH LỊCH SỬ
# ---------------------------------------------------------------------------
base_total = baseline.ticket_revenue_clean + baseline.fnb_revenue_clean
c_b1, c_b2, c_b3, c_b4 = st.columns(4)
with c_b1:
    kpi_card("Doanh thu vé (mốc)", baseline.ticket_revenue_clean, compact_currency=True, icon="🎟️")
with c_b2:
    kpi_card("Doanh thu bắp nước (mốc)", baseline.fnb_revenue_clean, compact_currency=True, icon="🍿")
with c_b3:
    kpi_card("Tổng doanh thu (mốc)", base_total, compact_currency=True, icon="💰")
with c_b4:
    kpi_card(
        "Tỷ lệ giao dịch mua bắp nước",
        baseline.attach_rate,
        kpi_key="fnb_attach_rate",
        icon="🛒",
    )

# ---------------------------------------------------------------------------
# 3. CHỌN KỊCH BẢN MẪU & THAM SỐ ĐƠN GIẢN
# ---------------------------------------------------------------------------
PRESET_SCENARIOS = {
    "1. Giảm nhẹ giá vé để thu hút khách": {
        "price_pct": -10,
        "vol_pct": 12,
        "fnb_boost_pp": 3,
        "fnb_disc_pct": 0,
        "sens_fnb": 0.6,
        "elast_tkt": 0.4,
    },
    "2. Giữ nguyên giá vé, ưu đãi combo bắp nước": {
        "price_pct": 0,
        "vol_pct": 4,
        "fnb_boost_pp": 12,
        "fnb_disc_pct": 10,
        "sens_fnb": 0.6,
        "elast_tkt": 0.0,
    },
    "3. Tăng giá vé và xem rủi ro giảm sức mua": {
        "price_pct": 15,
        "vol_pct": 0,
        "fnb_boost_pp": 0,
        "fnb_disc_pct": 0,
        "sens_fnb": 0.8,
        "elast_tkt": 0.6,
    },
    "Tùy chỉnh thông số": {
        "price_pct": 0,
        "vol_pct": 0,
        "fnb_boost_pp": 0,
        "fnb_disc_pct": 0,
        "sens_fnb": 0.6,
        "elast_tkt": 0.4,
    },
}

col_h, col_t = st.columns([4, 1])
with col_h:
    section_header("Thiết lập kịch bản mô phỏng", icon="🎛️")
with col_t:
    info_popover(
        label="Về mô hình hành vi",
        meaning="Kịch bản chia giả định thành 3 nhóm: Thường mua bắp nước, Không mua bắp nước, và Cân nhắc theo tổng chi phí. Khi giá vé tăng, nhóm cân nhắc có thể giảm mua bắp nước.",
        source="Số liệu bán vé & bắp nước lịch sử kết hợp giả định do quản lý chọn.",
        limitation="Đây là kết quả mô phỏng theo giả định, không phải dự báo chắc chắn.",
    )

with st.container(border=True):
    selected_preset = st.radio(
        "Chọn nhanh kịch bản gợi ý:",
        list(PRESET_SCENARIOS.keys()),
        horizontal=True,
        key="whatif_behavioral_preset",
    )
    cfg = PRESET_SCENARIOS[selected_preset]

    col_s1, col_s2, col_s3 = st.columns(3)
    with col_s1:
        price_pct = st.slider(
            "Thay đổi giá vé (%):",
            min_value=-30,
            max_value=50,
            value=int(cfg["price_pct"]),
            step=5,
            key=f"wif_price_{selected_preset[:3]}",
        )
    with col_s2:
        vol_pct = st.slider(
            "Thay đổi lượng khách kỳ vọng (%):",
            min_value=-40,
            max_value=60,
            value=int(cfg["vol_pct"]),
            step=2,
            key=f"wif_vol_{selected_preset[:3]}",
        )
    with col_s3:
        fnb_boost_pp = st.slider(
            "Ưu đãi kích cầu bắp nước (điểm %):",
            min_value=-15,
            max_value=30,
            value=int(cfg["fnb_boost_pp"]),
            step=1,
            key=f"wif_boost_{selected_preset[:3]}",
        )

    # Cài đặt độ nhạy nâng cao ẩn mặc định
    with st.expander("⚙️ Cài đặt độ nhạy hành vi (nâng cao)", expanded=False):
        st.caption(
            "Tỷ trọng 3 nhóm giả định phải cộng lại bằng 100%. "
            "Mặc định: 25% Thường mua · 35% Không mua · 40% Cân nhắc theo tổng chi phí."
        )
        col_a1, col_a2, col_a3 = st.columns(3)
        with col_a1:
            w_always = st.slider("Nhóm A — Thường mua bắp nước (%):", 0, 100, 25, 5, key="wif_wa")
        with col_a2:
            w_never = st.slider("Nhóm B — Không mua bắp nước (%):", 0, 100 - w_always, min(35, 100 - w_always), 5, key="wif_wb")
        with col_a3:
            w_sens = 100 - w_always - w_never
            st.metric("Nhóm C — Cân nhắc chi phí (%):", f"{w_sens}%")

        col_e1, col_e2, col_e3 = st.columns(3)
        with col_e1:
            sens_fnb = st.slider(
                "Độ nhạy giảm bắp nước khi vé tăng:",
                min_value=0.0,
                max_value=2.0,
                value=float(cfg["sens_fnb"]),
                step=0.1,
                key=f"wif_sens_{selected_preset[:3]}",
            )
        with col_e2:
            elast_tkt = st.slider(
                "Độ nhạy giảm lượng vé khi vé tăng:",
                min_value=0.0,
                max_value=2.0,
                value=float(cfg["elast_tkt"]),
                step=0.1,
                key=f"wif_elast_{selected_preset[:3]}",
            )
        with col_e3:
            fnb_disc_pct = st.slider(
                "Mức giảm giá combo bắp nước (%):",
                min_value=0,
                max_value=30,
                value=int(cfg["fnb_disc_pct"]),
                step=5,
                key=f"wif_disc_{selected_preset[:3]}",
            )

# ---------------------------------------------------------------------------
# 4. CHẠY MÔ PHỎNG
# ---------------------------------------------------------------------------
res = simulate_behavioral_scenario(
    baseline=baseline,
    price_change_pct=price_pct / 100.0,
    volume_change_pct=vol_pct / 100.0,
    fnb_promo_discount_pct=fnb_disc_pct / 100.0,
    fnb_attach_boost_pp=fnb_boost_pp / 100.0,
    weight_always_fnb=w_always / 100.0,
    weight_never_fnb=w_never / 100.0,
    weight_price_sensitive=w_sens / 100.0,
    sensitivity_ticket_to_fnb=sens_fnb,
    ticket_demand_elasticity=elast_tkt,
    scenario_name=selected_preset,
)

if res.validation_status == "INSUFFICIENT_DATA":
    empty_state("Dữ liệu nền không đủ để chạy mô phỏng.")
    st.stop()

sm = res.scenario_metrics
ad = res.absolute_deltas
pd_deltas = res.percentage_deltas

# ---------------------------------------------------------------------------
# 5. HIỂN THỊ KẾT QUẢ CHO QUẢN LÝ
# ---------------------------------------------------------------------------
section_header("Kết quả ước tính theo kịch bản", icon="📊")
notice(
    "Đây là kết quả mô phỏng theo giả định, không phải dự báo chắc chắn.",
    type="info",
)

k1, k2, k3, k4 = st.columns(4)
with k1:
    kpi_card(
        title="Doanh thu vé ước tính",
        value=sm["ticket_revenue_clean"],
        delta=pd_deltas.get("ticket_revenue_delta_pct"),
        compact_currency=True,
        icon="🎟️",
    )
with k2:
    kpi_card(
        title="Doanh thu bắp nước ước tính",
        value=sm["fnb_revenue_clean"],
        delta=pd_deltas.get("fnb_revenue_delta_pct"),
        compact_currency=True,
        icon="🍿",
    )
with k3:
    kpi_card(
        title="Tổng doanh thu ước tính",
        value=sm["total_revenue_clean"],
        delta=pd_deltas.get("total_revenue_delta_pct"),
        compact_currency=True,
        icon="💰",
    )
with k4:
    kpi_card(
        title="Tỷ lệ giao dịch mua bắp nước",
        value=sm["attach_rate"],
        delta_text=f"Thay đổi {ad['attach_rate_delta_pp']:+.1f} điểm %",
        unit="%",
        icon="🛒",
    )

# Biểu đồ so sánh Baseline vs Kịch bản
with st.container(border=True):
    panel_header("So sánh với mốc lịch sử", "Tách riêng doanh thu vé và doanh thu bắp nước")
    fig_cmp = go.Figure()
    fig_cmp.add_trace(go.Bar(
        x=["Mốc lịch sử", "Kịch bản mô phỏng"],
        y=[baseline.ticket_revenue_clean, sm["ticket_revenue_clean"]],
        name="Doanh thu vé",
        marker_color="#2563EB",
    ))
    fig_cmp.add_trace(go.Bar(
        x=["Mốc lịch sử", "Kịch bản mô phỏng"],
        y=[baseline.fnb_revenue_clean, sm["fnb_revenue_clean"]],
        name="Doanh thu bắp nước",
        marker_color="#10B981",
    ))
    fig_cmp.update_layout(barmode="stack")
    apply_chart_theme(fig_cmp, height=340, y_title="Doanh thu (đ)")
    st.plotly_chart(fig_cmp, use_container_width=True)

# Diễn giải đánh đổi & rủi ro sức chứa
attn_items = [
    sm["tradeoff_summary"],
    f"Chênh lệch tổng doanh thu ước tính: {format_currency(ad['total_revenue_delta'], compact=True)} so với mốc lịch sử.",
]
if sm.get("unmet_demand_tickets", 0) > 0:
    attn_items.append(
        f"⚠️ Rủi ro quá tải phòng chiếu: nhu cầu vượt sức chứa hiện tại khoảng {sm['unmet_demand_tickets']:,} vé."
    )
if sm.get("occupancy") is not None:
    attn_items.append(f"Tỷ lệ lấp đầy ghế ước tính: {format_percent(sm['occupancy'], multiply=True)}.")

attention_box(
    attn_items,
    title="Điều gì cần chú ý?",
    level="warning" if sm.get("unmet_demand_tickets", 0) > 0 or ad["fnb_revenue_delta"] < 0 else "info",
)

# ---------------------------------------------------------------------------
# 6. THÔNG TIN KỸ THUẬT & KIỂM ĐỊNH (THU GỌN)
# ---------------------------------------------------------------------------
with st.expander("🔬 Thông tin kỹ thuật & kiểm định (dành cho nghiên cứu)", expanded=False):
    st.markdown(
        f"• **Scenario ID:** `{res.scenario_id}` · **Baseline Fingerprint:** `{res.baseline_fingerprint}`  \n"
        f"• **Phân loại:** `{res.data_classification}` · **Trạng thái sức chứa:** `{res.operational_feasibility_status}`"
    )
    st.markdown("**Giả định mô hình:**")
    for a in res.assumptions:
        st.markdown(f"- {a}")
    st.markdown("**Giới hạn:**")
    for lim in res.limitations:
        st.markdown(f"- {lim}")
