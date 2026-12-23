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
from app.data_access import CINEMA_MAP, get_db_engine, load_ticket_audit_summary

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
# KIỂM TRA DỮ LIỆU BÁN VÉ THEO BẰNG CHỨNG (3 NHÓM)
# ---------------------------------------------------------------------------
section_header("Kiểm tra dữ liệu bán vé theo bằng chứng", icon="🔎")
audit_res = load_ticket_audit_summary(dss_cinema_key)
if audit_res.get("status") == "OK":
    asym = audit_res.get("summary", {})
    total_txns = int(asym.get("total_txns") or 0)
    total_showtimes = int(asym.get("total_showtimes") or 0)
    x_showtimes = int(asym.get("review_required_showtimes") or 0)
    priority_txns = int(asym.get("priority_action_txns") or 0)
    reconcil_txns = int(asym.get("reconciliation_txns") or 0)
    promo_txns = int(asym.get("promo_info_txns") or 0)
    valid_promo = int(asym.get("valid_promotion_txns") or 0)
    action_txns = priority_txns + reconcil_txns
    action_txn_rate = (action_txns / total_txns * 100.0) if total_txns else 0.0
    showtime_rate = (x_showtimes / total_showtimes * 100.0) if total_showtimes else 0.0
    impact_vnd = float(asym.get("estimated_impact_vnd") or 0.0)

    t1, t2, t3 = st.columns(3)
    with t1:
        with st.container(border=True):
            st.markdown("**1. Cần xử lý ưu tiên**")
            st.markdown(f"**{priority_txns:,} / {total_txns:,}** giao dịch ({(priority_txns / total_txns * 100.0) if total_txns else 0.0:.2f}%)")
            st.caption(
                f"Suất chiếu: **{int(asym.get('confirmed_error_showtimes') or 0):,} / {total_showtimes:,}**. "
                "Chỉ gồm sai dữ liệu cấu trúc hoặc lỗi đã đối soát và xác nhận."
            )
    with t2:
        with st.container(border=True):
            st.markdown("**2. Cần đối chiếu**")
            st.markdown(f"**{reconcil_txns:,} / {total_txns:,}** giao dịch ({(reconcil_txns / total_txns * 100.0) if total_txns else 0.0:.2f}%)")
            st.caption(
                f"Suất chiếu: **{int(asym.get('reconciliation_showtimes') or 0):,} / {total_showtimes:,}**. "
                f"Chênh lệch doanh thu (kể cả vượt giá niêm yết thiếu phụ phí): **{int(asym.get('revenue_diff_txns') or 0):,}**; "
                f"số lượng lớn (vé đoàn): **{int(asym.get('group_qty_txns') or 0):,}**. "
                f"Giá trị đối chiếu: **{impact_vnd:,.0f} đ**."
            )
    with t3:
        with st.container(border=True):
            st.markdown("**3. Thông tin khuyến mãi**")
            st.markdown(f"**{promo_txns:,} / {total_txns:,}** giao dịch ({(promo_txns / total_txns * 100.0) if total_txns else 0.0:.2f}%)")
            st.caption(
                f"Đã xác minh: **{valid_promo:,}**; khớp giảm 100%: **{int(asym.get('discount_math_matched_txns') or 0):,}**; "
                f"vé 0đ thiếu chứng từ: **{int(asym.get('unverified_zero_price_txns') or 0):,}**. Không mặc định là lỗi."
            )

    st.caption(
        f"Tỷ lệ giao dịch cần đối chiếu/xử lý: **{action_txn_rate:.2f}%** ({action_txns:,}/{total_txns:,} giao dịch) "
        f"| Suất chiếu liên quan: **{showtime_rate:.2f}%** ({x_showtimes:,}/{total_showtimes:,} suất)."
    )

    showtime_df = audit_res.get("showtimes")
    if isinstance(showtime_df, pd.DataFrame) and not showtime_df.empty:
        with st.expander("📋 Chi tiết suất chiếu cần xử lý / đối chiếu (ưu tiên theo mức độ ảnh hưởng)", expanded=False):
            disp_df = showtime_df.rename(columns={
                "cinema_name": "Rạp",
                "full_date": "Ngày chiếu",
                "movie_title": "Phim",
                "time_of_day": "Giờ chiếu",
                "room_name": "Phòng chiếu",
                "total_txns": "Tổng giao dịch",
                "reconciliation_txns": "Cần đối chiếu",
                "confirmed_error_txns": "Lỗi xác nhận",
                "valid_promotion_txns": "KM hợp lệ",
                "estimated_impact_vnd": "Giá trị ảnh hưởng (VND)",
                "severity_level": "Mức ưu tiên",
            })
            data_table(disp_df, download_name="suat_chieu_can_kiem_tra.csv", key="dss_audit_showtimes", max_rows=30)
elif audit_res.get("status") == "ERROR":
    st.warning("⚠️ Không thể tải chi tiết kiểm tra dữ liệu bán vé từ cơ sở dữ liệu.")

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
# Sắp xếp ưu tiên: CRITICAL -> HIGH -> MEDIUM -> LOW, ưu tiên dữ liệu vận hành mới trước
sev_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
filtered.sort(key=lambda d: (0 if _get_decision_mode(d) == "OPERATIONAL" else 1, sev_rank.get(d.severity, 9)))

st.caption(f"Đang hiển thị {len(filtered)} / {total} đề xuất (ưu tiên hiển thị 5 vấn đề quan trọng nhất trước).")


def _format_evidence_bullets(d) -> list[str]:
    """Trích xuất bằng chứng định lượng dễ hiểu cho quản lý từ d.evidence."""
    bullets: list[str] = []
    ev_list = d.evidence if isinstance(d.evidence, list) else []
    for ev in ev_list:
        if not isinstance(ev, dict):
            continue
        if "anomaly_showtimes" in ev and "total_showtimes" in ev:
            bullets.append(
                f"Số suất chiếu có dấu hiệu bất thường: **{int(ev['anomaly_showtimes']):,} / {int(ev['total_showtimes']):,} suất** "
                f"({float(ev.get('value') or 0):.1f}%)."
            )
        elif "negative_count" in ev and "mentions_n" in ev:
            bullets.append(
                f"Chủ đề **{ev.get('topic', '')}**: **{int(ev['negative_count']):,} / {int(ev['mentions_n']):,} lượt nhắc** "
                f"mang sắc thái tiêu cực ({float(ev.get('pct_negative') or 0):.1f}%), điểm sao TB {ev.get('avg_rating', 'N/A')}."
            )
        elif "customer_count" in ev and "pct_customers" in ev:
            bullets.append(
                f"Nhóm **{ev.get('cluster_name', '')}**: **{int(ev['customer_count']):,} hội viên** "
                f"({float(ev['pct_customers']):.1f}%), chi tiêu TB {float(ev.get('avg_monetary') or 0):,.0f} đ."
            )
        elif "expired_rows" in ev:
            bullets.append(
                f"Khoảng dự báo cũ: **{ev.get('expired_target_range', 'N/A')}** ({int(ev['expired_rows'])} dòng), "
                f"dữ liệu gốc gần nhất đến **{ev.get('observed_last_date', 'N/A')}**."
            )
        elif "actual_k" in ev:
            bullets.append(
                f"Phân khúc hiện chia **{ev.get('actual_k')} nhóm** ({', '.join(ev.get('present_clusters', []))})."
            )
        fresh = ev.get("freshness")
        if isinstance(fresh, dict) and fresh.get("source_as_of_date"):
            bullets.append(
                f"Mốc dữ liệu cập nhật: **{fresh['source_as_of_date']}** "
                f"(cách ngày xem xét {fresh.get('age_days', '?')} ngày)."
            )
    return bullets


def _clean_manager_title(d) -> str:
    """Loại bỏ tiền tố kỹ thuật như [DỮ LIỆU QUÁ HẠN] khỏi tiêu đề quản lý."""
    t = str(d.title or "")
    t = t.replace("[DỮ LIỆU QUÁ HẠN] ", "").replace("[DỮ LIỆU QUÁ HẠN]", "")
    return t.strip()


def _render_dss_card(d, expanded_default: bool = False) -> None:
    d_mode = _get_decision_mode(d)
    is_historical = d_mode != "OPERATIONAL"
    sev_icon = SEV_ICON.get(d.severity, "⚪")
    sev_label = SEV_VI.get(d.severity, d.severity)
    cat_label = CAT_VI.get(d.category, d.category)
    cinema_txt = CINEMA_MAP.get(d.cinema_key, "Toàn hệ thống") if d.cinema_key else "Toàn hệ thống"
    clean_title = _clean_manager_title(d)

    mode_tag = " · [Tham khảo lịch sử]" if is_historical else ""
    with st.expander(f"{sev_icon} {clean_title} — {cinema_txt}{mode_tag}", expanded=expanded_default):
        st.markdown(
            f"{badge(sev_label, level=sev_label)} &nbsp; "
            f"**Lĩnh vực:** {_html.escape(cat_label)} &nbsp;|&nbsp; "
            f"**Phạm vi:** {_html.escape(cinema_txt)} &nbsp;|&nbsp; "
            f"**Trạng thái:** Chờ quản lý duyệt (`{d.status}`)",
            unsafe_allow_html=True,
        )

        if is_historical:
            st.warning("⚠️ Đề xuất này dựa trên dữ liệu đã cũ, chỉ dùng để tham khảo hoặc rút kinh nghiệm.")

        # 1. Điều gì đã xảy ra?
        what_happened = (
            d.explanation.get("what_happened")
            if isinstance(d.explanation, dict) and d.explanation.get("what_happened")
            else clean_title
        )
        # Làm mềm thuật ngữ kỹ thuật nếu có trong câu mô tả
        what_happened = (
            str(what_happened)
            .replace("ghi nhận cờ is_anomaly_showtime=TRUE", "được hệ thống đánh dấu có dấu hiệu bất thường")
            .replace("target_date <= reference_date", "đã qua ngày hiện tại")
        )
        st.markdown(f"**1. Điều gì đã xảy ra?**  \n{what_happened}")

        # 2. Bằng chứng cụ thể là gì?
        ev_bullets = _format_evidence_bullets(d)
        if ev_bullets:
            st.markdown("**2. Bằng chứng cụ thể:**")
            for b in ev_bullets:
                st.markdown(f"• {b}")

        # 3. Nguyên nhân cần kiểm tra / Vì sao cần chú ý?
        why_txt = (
            d.explanation.get("why_recommended")
            if isinstance(d.explanation, dict) and d.explanation.get("why_recommended")
            else "Cần đối chiếu số liệu thực tế tại rạp để xác định nguyên nhân cụ thể."
        )
        st.markdown(f"**3. Vì sao cần chú ý & nguyên nhân cần kiểm tra?**  \n{why_txt}")

        # 4. Người quản lý nên làm gì?
        st.info(f"**4. Việc nên làm:** {d.recommendation}")
        if isinstance(d.explanation, dict):
            checks = d.explanation.get("manager_checks")
            if isinstance(checks, list) and checks:
                st.markdown("**Các bước kiểm tra gợi ý:**")
                for c in checks:
                    st.markdown(f"• {c}")

        if d.limitations:
            st.caption("Giới hạn dữ liệu: " + " | ".join(str(x) for x in d.limitations))


top_items = filtered[:5]
rest_items = filtered[5:]

for idx, d in enumerate(top_items):
    _render_dss_card(d, expanded_default=(idx == 0))

if rest_items:
    with st.expander(f"📂 Xem thêm {len(rest_items)} đề xuất khác", expanded=False):
        for d in rest_items:
            _render_dss_card(d, expanded_default=False)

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
    if audit_res.get("status") == "OK":
        asym = audit_res.get("summary", {})
        st.markdown("**Đối chiếu phân loại giao dịch vé (Gốc nghiên cứu vs. Tầng kiểm tra G.11.2):**")
        st.json({
            "raw_anomaly_txns": asym.get("raw_anomaly_txns", 0),
            "raw_anomaly_showtimes": asym.get("raw_anomaly_showtimes", 0),
            "no_anomaly_detected_txns": asym.get("no_anomaly_detected_txns", 0),
            "discount_math_matched_txns": asym.get("discount_math_matched_txns", 0),
            "valid_promotion_txns": asym.get("valid_promotion_txns", 0),
            "needs_review_txns": asym.get("needs_review_txns", 0),
            "confirmed_error_txns": asym.get("confirmed_error_txns", 0),
            "review_required_showtimes": asym.get("review_required_showtimes", 0),
            "raw_definitions": "price_zero, revenue_mismatch, qty_spike (is_anomaly=1 trên fact_ticket / vw_anomaly_showtime)",
        })
