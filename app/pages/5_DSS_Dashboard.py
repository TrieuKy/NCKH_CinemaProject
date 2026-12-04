"""
app/pages/5_DSS_Dashboard.py
------------------------------
Đề xuất cải thiện (Manager-First UX).

Chỉ MANAGER truy cập.
Tích hợp trực tiếp core.dss.run_dss() — không tự động thực thi quyết định,
giữ nguyên status="PROPOSED" (chỉ đọc), evidence và limitations.
"""

from __future__ import annotations

import html as _html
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
    badge,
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
from app.ui.format import format_date
from app.data_access import CINEMA_MAP, get_db_engine

# ---------------------------------------------------------------------------
setup_page("Đề xuất cải thiện — Cinema Analytics", "💡")

# ---------------------------------------------------------------------------
check_permission(required_role="MANAGER", auto_stop=True)
user = get_current_user()

from app.main import render_sidebar_navigation  # type: ignore
render_sidebar_navigation(user)

# ---------------------------------------------------------------------------
page_header(
    module_name="Đề xuất cải thiện",
    title="Đề xuất cải thiện",
    subtitle="Tổng hợp các điểm cần chú ý và gợi ý hành động dựa trên số liệu thực tế của cụm rạp.",
    eyebrow="QUẢN LÝ RẠP PHIM / ĐỀ XUẤT",
    user=user,
)

# ---------------------------------------------------------------------------
# BỘ LỌC
# ---------------------------------------------------------------------------
with st.container(border=True):
    col_d1, col_d2, col_d3 = st.columns(3)

    with col_d1:
        cinema_opts = ["Tất cả cụm rạp"] + list(CINEMA_MAP.values())
        cinema_sel = st.selectbox("Cụm rạp:", cinema_opts, key="dss_cinema")
        dss_cinema_key = None
        dss_cinema_label = "Tất cả cụm rạp"
        if cinema_sel != "Tất cả cụm rạp":
            dss_cinema_key = next((k for k, v in CINEMA_MAP.items() if v == cinema_sel), None)
            dss_cinema_label = cinema_sel

    with col_d2:
        dss_mode = st.selectbox(
            "Chế độ xem:",
            ["operational", "historical_audit"],
            format_func=lambda x: "Vận hành hiện tại" if x == "operational" else "Xem lại lịch sử",
            key="dss_mode",
        )

    with col_d3:
        today = date.today()
        dss_ref_date = st.date_input(
            "Ngày xem xét:",
            value=today,
            key="dss_ref_date",
            help="Ngày dùng để kiểm tra độ mới của dữ liệu và hiệu lực đề xuất.",
        )

    run_col, _ = st.columns([1, 3])
    with run_col:
        run_dss_btn = st.button("🔄 Cập nhật đề xuất", type="primary", key="run_dss", use_container_width=True)

# ---------------------------------------------------------------------------
# CHẠY ENGINE & SESSION STATE
# ---------------------------------------------------------------------------
current_dss_config = {
    "cinema_key": dss_cinema_key,
    "reference_date": dss_ref_date.isoformat() if hasattr(dss_ref_date, "isoformat") else str(dss_ref_date),
    "mode": dss_mode,
    "owner": user.get("user_id") or user.get("username"),
}

saved_config = st.session_state.get("dss_config")
config_changed = (saved_config is not None) and (saved_config != current_dss_config)

if config_changed and not run_dss_btn:
    st.session_state.pop("dss_decisions", None)
    st.session_state.pop("dss_error", None)
    st.warning("⚠️ Bộ lọc vừa thay đổi. Nhấn **🔄 Cập nhật đề xuất** để xem kết quả mới.")
    st.stop()

if run_dss_btn or ("dss_decisions" not in st.session_state and not config_changed):
    if run_dss_btn:
        st.session_state.pop("dss_decisions", None)
        st.session_state.pop("dss_error", None)

    with st.spinner("Đang tổng hợp các đề xuất cải thiện..."):
        try:
            from core.dss import run_dss  # type: ignore
            eng = get_db_engine()
            decisions = run_dss(
                engine=eng,
                cinema_key=dss_cinema_key,
                reference_date=dss_ref_date,
                mode=dss_mode,
            )
            st.session_state["dss_decisions"] = decisions
            st.session_state["dss_config"] = current_dss_config
            st.session_state["dss_error"] = None
        except Exception:
            st.session_state["dss_decisions"] = []
            st.session_state["dss_config"] = current_dss_config
            st.session_state["dss_error"] = "Không thể tổng hợp đề xuất do lỗi kết nối cơ sở dữ liệu."

decisions = st.session_state.get("dss_decisions", [])
dss_error = st.session_state.get("dss_error")

if dss_error:
    st.error(f"❌ {dss_error}")
    st.stop()

if not decisions:
    empty_state("Hiện chưa có đề xuất nào cho phạm vi bạn đang chọn.", icon="📭")
    st.stop()

# ---------------------------------------------------------------------------
# HELPER PHÂN LOẠI THÂN THIỆN
# ---------------------------------------------------------------------------
def _get_decision_mode(d) -> str:
    if isinstance(d.explanation, dict):
        if "decision_mode" in d.explanation:
            return str(d.explanation["decision_mode"])
        if isinstance(d.explanation.get("freshness"), dict) and "decision_mode" in d.explanation["freshness"]:
            return str(d.explanation["freshness"]["decision_mode"])
    return "OPERATIONAL"

SEV_VI = {
    "CRITICAL": "Rất cao",
    "HIGH": "Cao",
    "MEDIUM": "Trung bình",
    "LOW": "Thấp",
}
SEV_ICON = {
    "CRITICAL": "🔴",
    "HIGH": "🟠",
    "MEDIUM": "🟡",
    "LOW": "🟢",
}
CAT_VI = {
    "KPI": "Hiệu quả kinh doanh",
    "FNB": "Bắp nước & Combo",
    "OCCUPANCY": "Tỷ lệ lấp đầy ghế",
    "FORECAST": "Dự báo lượng khách",
    "RFM": "Chăm sóc hội viên",
    "REVIEW": "Phản hồi khách hàng",
    "ANOMALY": "Kiểm soát giao dịch",
}

total = len(decisions)
by_sev = {s: sum(1 for d in decisions if d.severity == s) for s in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]}
by_cat: dict[str, int] = {}
mode_operational = 0
mode_historical = 0

for d in decisions:
    by_cat[d.category] = by_cat.get(d.category, 0) + 1
    fm = _get_decision_mode(d)
    if fm == "OPERATIONAL":
        mode_operational += 1
    else:
        mode_historical += 1

# ---------------------------------------------------------------------------
# CHỈ SỐ CHÍNH (4 THẺ KPI)
# ---------------------------------------------------------------------------
col_h, col_t = st.columns([4, 1])
with col_h:
    section_header("Tổng hợp đề xuất", icon="🎯")
with col_t:
    info_popover(
        label="Nguyên tắc đề xuất",
        meaning="Mọi đề xuất đều ở trạng thái chờ xem xét (PROPOSED). Hệ thống chỉ gợi ý dựa trên số liệu thực tế và không tự động thay đổi giá vé, lịch chiếu hay gửi ưu đãi.",
        source="Tổng hợp từ dữ liệu bán vé, bắp nước, lấp đầy ghế, hội viên và phản hồi khách hàng.",
        limitation=f"Đang xem xét tại ngày {format_date(dss_ref_date)} cho {dss_cinema_label}.",
    )

c1, c2, c3, c4 = st.columns(4)
with c1:
    kpi_card(title="Tổng số đề xuất", value=total, unit="mục", icon="💡")
with c2:
    kpi_card(title="Cần ưu tiên xử lý", value=by_sev["CRITICAL"] + by_sev["HIGH"], unit="mục", icon="🚩")
with c3:
    kpi_card(title="Theo dữ liệu mới", value=mode_operational, unit="mục", icon="✅")
with c4:
    kpi_card(title="Tham khảo lịch sử", value=mode_historical, unit="mục", icon="📂")

# ---------------------------------------------------------------------------
# HAI BIỂU ĐỒ CHÍNH
# ---------------------------------------------------------------------------
col_sev, col_cat = st.columns(2)
with col_sev:
    with st.container(border=True):
        panel_header("Theo mức độ ưu tiên", "Số lượng đề xuất ở từng mức")
        sev_order = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]
        fig_sev = go.Figure(go.Bar(
            y=[SEV_VI[s] for s in sev_order],
            x=[by_sev[s] for s in sev_order],
            orientation="h",
            marker_color=["#DC2626", "#EA580C", "#CA8A04", "#475569"],
            hovertemplate="%{y}: %{x} đề xuất<extra></extra>",
        ))
        fig_sev.update_yaxes(autorange="reversed")
        apply_chart_theme(fig_sev, height=250, show_legend=False)
        st.plotly_chart(fig_sev, use_container_width=True)

with col_cat:
    with st.container(border=True):
        panel_header("Theo mảng vận hành", "Phân bố đề xuất theo lĩnh vực")
        fig_cat = go.Figure(go.Bar(
            x=[CAT_VI.get(c, c) for c in by_cat.keys()],
            y=list(by_cat.values()),
            marker_color=CHART_PALETTE[0],
            hovertemplate="%{x}: %{y} đề xuất<extra></extra>",
        ))
        apply_chart_theme(fig_cat, height=250, show_legend=False)
        st.plotly_chart(fig_cat, use_container_width=True)

# ---------------------------------------------------------------------------
# ĐIỀU GÌ CẦN CHÚ Ý?
# ---------------------------------------------------------------------------
urgent_count = by_sev["CRITICAL"] + by_sev["HIGH"]
attn = [
    f"Có {urgent_count} đề xuất ở mức ưu tiên Cao / Rất cao cần quản lý xem xét trước.",
]
if mode_historical > 0:
    attn.append(
        f"Có {mode_historical} đề xuất dựa trên dữ liệu cũ (chỉ dùng để tham khảo, không áp dụng ngay cho lịch hiện tại)."
    )
attn.append("Hệ thống không tự động thực thi bất kỳ thay đổi nào — quyết định cuối cùng thuộc về quản lý rạp.")
attention_box(attn, title="Điều gì cần chú ý?", level="warning" if urgent_count > 0 else "info")

# ---------------------------------------------------------------------------
# DANH SÁCH ĐỀ XUẤT CHO QUẢN LÝ
# ---------------------------------------------------------------------------
section_header("Danh sách việc nên xem xét", icon="📋")

col_f1, col_f2 = st.columns(2)
with col_f1:
    sel_sev = st.multiselect(
        "Lọc theo mức độ ưu tiên:",
        ["CRITICAL", "HIGH", "MEDIUM", "LOW"],
        default=["CRITICAL", "HIGH", "MEDIUM", "LOW"],
        format_func=lambda s: SEV_VI.get(s, s),
        key="dss_filter_sev",
    )
with col_f2:
    all_cats = list(by_cat.keys())
    sel_cat = st.multiselect(
        "Lọc theo lĩnh vực:",
        all_cats,
        default=all_cats,
        format_func=lambda c: CAT_VI.get(c, c),
        key="dss_filter_cat",
    )

filtered = [d for d in decisions if d.severity in sel_sev and d.category in sel_cat]
st.caption(f"Đang hiển thị {len(filtered)} / {total} đề xuất.")

for d in filtered:
    d_mode = _get_decision_mode(d)
    is_historical = d_mode != "OPERATIONAL"
    sev_icon = SEV_ICON.get(d.severity, "⚪")
    sev_label = SEV_VI.get(d.severity, d.severity)
    cat_label = CAT_VI.get(d.category, d.category)
    cinema_txt = CINEMA_MAP.get(d.cinema_key, "Toàn hệ thống") if d.cinema_key else "Toàn hệ thống"

    mode_tag = " · [Tham khảo lịch sử]" if is_historical else ""
    with st.expander(f"{sev_icon} {d.title} — {cinema_txt}{mode_tag}", expanded=False):
        st.markdown(
            f"{badge(sev_label, level=sev_label)} &nbsp; "
            f"**Lĩnh vực:** {_html.escape(cat_label)} &nbsp;|&nbsp; "
            f"**Phạm vi:** {_html.escape(cinema_txt)} &nbsp;|&nbsp; "
            f"**Trạng thái:** Chờ quản lý duyệt (`{d.status}`)",
            unsafe_allow_html=True,
        )

        if is_historical:
            st.warning("⚠️ Đề xuất này dựa trên dữ liệu đã cũ, chỉ dùng để tham khảo hoặc rút kinh nghiệm.")

        st.info(f"**Việc nên làm:** {d.recommendation}")

        if isinstance(d.explanation, dict):
            if d.explanation.get("what_happened"):
                st.markdown(f"**Thực trạng ghi nhận:** {d.explanation['what_happened']}")
            if d.explanation.get("why_recommended"):
                st.markdown(f"**Lý do đề xuất:** {d.explanation['why_recommended']}")
            checks = d.explanation.get("manager_checks")
            if isinstance(checks, list) and checks:
                st.markdown("**Quản lý nên kiểm tra thêm:**")
                for c in checks:
                    st.markdown(f"• {c}")

        if d.limitations:
            st.caption("Giới hạn dữ liệu: " + " | ".join(str(x) for x in d.limitations))

# ---------------------------------------------------------------------------
# THÔNG TIN KỸ THUẬT & KIỂM ĐỊNH (THU GỌN)
# ---------------------------------------------------------------------------
with st.expander("🔬 Thông tin kỹ thuật & kiểm định (dành cho nghiên cứu)", expanded=False):
    st.caption("Mọi bản ghi giữ nguyên `status='PROPOSED'` (read-only), kèm `rule_id`, `decision_mode` và bằng chứng gốc.")
    rows = []
    for d in filtered:
        rows.append({
            "decision_id": d.decision_id,
            "rule_id": d.rule_id,
            "cinema_key": d.cinema_key,
            "category": d.category,
            "severity": d.severity,
            "status": d.status,
            "title": d.title,
            "as_of_date": d.as_of_date,
            "source_model": d.source_model,
            "decision_mode": _get_decision_mode(d),
        })
    if rows:
        data_table(pd.DataFrame(rows), download_name="dss_decisions.csv", key="dss_export", max_rows=50)
