"""
app/pages/4_Review_Analytics.py
---------------------------------
Phản hồi khách hàng — Google Maps Review Hub (Manager-First UX).

MANAGER + STAFF truy cập.
STAFF chỉ thấy dữ liệu rạp được phân công (fail-closed).
MANAGER có thêm chức năng đồng bộ đánh giá từ Google Maps có kiểm soát.
"""

from __future__ import annotations

import html as _html
import sys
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
from app.ui.format import format_date, format_percent
from app.data_access import (
    enforce_cinema_scope,
    get_db_engine,
    load_review_insights_data,
    load_review_nlp_detail,
    load_review_summary,
    load_review_sync_status,
    load_reviews_hub_data,
    load_topic_distribution,
)
from reviews.insights import analyze_topic_breakdown, generate_operational_insights
from reviews.sync import (
    DEFAULT_SYNC_LIMIT,
    MAX_UI_SYNC_LIMIT,
    MISSING_REVIEW_TEXT_FALLBACK,
    build_safe_review_source_link,
    check_sync_readiness,
    filter_reviews_df,
    normalize_review_text,
    sync_cinema_reviews,
)

# ---------------------------------------------------------------------------
setup_page("Phản hồi khách hàng — Cinema Analytics", "⭐")

# ---------------------------------------------------------------------------
check_permission(required_role=["MANAGER", "STAFF"], auto_stop=True)
user = get_current_user()
role = str(user.get("role", "STAFF")).upper()
user_cinema_key = user.get("cinema_key")

try:
    scoped_cinema_key = enforce_cinema_scope(
        role, user_cinema_key, user_cinema_key if role == "STAFF" else None
    )
except (PermissionError, ValueError) as auth_err:
    st.error(f"⛔ Từ chối truy cập dữ liệu: {auth_err}")
    st.stop()

from app.main import render_sidebar_navigation  # type: ignore
render_sidebar_navigation(user)

# ---------------------------------------------------------------------------
page_header(
    module_name="Phản hồi khách hàng",
    title="Phản hồi khách hàng",
    subtitle="Đọc đánh giá thực tế từ Google Maps, nắm bắt điều khách khen/chê và xem việc nên làm.",
    eyebrow="QUẢN LÝ RẠP PHIM / PHẢN HỒI",
    user=user,
)

# ---------------------------------------------------------------------------
# LOAD DỮ LIỆU TỔNG HỢP & TRẠNG THÁI ĐỒNG BỘ
# ---------------------------------------------------------------------------
with st.spinner("Đang tải dữ liệu phản hồi khách hàng..."):
    summary_df = load_review_summary(cinema_key=scoped_cinema_key)
    sync_df = load_review_sync_status(cinema_key=scoped_cinema_key)

if summary_df.attrs.get("db_error"):
    st.error("❌ Không thể tải dữ liệu phản hồi khách hàng từ cơ sở dữ liệu.")
    st.stop()

all_cinemas = {
    1: "CGV Landmark 81 (CN01)",
    2: "CGV Vincom Đồng Khởi (CN02)",
    3: "CGV Pearl Plaza (CN03)",
}
visible_cinemas = (
    {scoped_cinema_key: all_cinemas[scoped_cinema_key]}
    if role == "STAFF"
    else all_cinemas
)

if role == "STAFF":
    notice(
        f"🔒 Bạn đang xem phản hồi của rạp được phân công: <strong>{_html.escape(all_cinemas[scoped_cinema_key])}</strong>.",
        type="info",
    )

# ---------------------------------------------------------------------------
# TỔNG QUAN THEO RẠP
# ---------------------------------------------------------------------------
sync_by_cinema = (
    {int(sr["cinema_key"]): sr for _, sr in sync_df.iterrows()}
    if not sync_df.empty and "cinema_key" in sync_df.columns
    else {}
)
cols_cinema = st.columns(len(visible_cinemas))
for col, (ck, cname) in zip(cols_cinema, visible_cinemas.items()):
    with col:
        cinema_row = summary_df[summary_df["cinema_key"] == ck] if not summary_df.empty else pd.DataFrame()
        sr = sync_by_cinema.get(ck)
        sync_at = (
            sr["last_sync_at"].strftime("%d/%m/%Y %H:%M")
            if sr is not None and pd.notna(sr.get("last_sync_at"))
            else "Chưa từng đồng bộ (dữ liệu nạp sẵn)"
        )
        source_active = bool(sr is not None and sr.get("is_active"))
        source_label = "Google Maps (đã bật)" if source_active else "Google Maps (chưa cấu hình đồng bộ)"
        if cinema_row.empty:
            with st.container(border=True):
                panel_header(cname, "Trạng thái: Chưa có dữ liệu")
                st.caption(f"Nguồn: {source_label} · Đồng bộ: {sync_at}")
                st.markdown(
                    '<div style="padding:16px;background:#F8FAFC;border:1px dashed #CBD5E1;'
                    'border-radius:10px;text-align:center;">'
                    '<strong style="color:#475569;">CHƯA CÓ DỮ LIỆU</strong><br>'
                    '<small style="color:#64748B;">Chưa có đánh giá Google Maps tại rạp này</small>'
                    '</div>',
                    unsafe_allow_html=True,
                )
        else:
            r = cinema_row.iloc[0]
            with st.container(border=True):
                latest_dt = format_date(r["latest_review_date"]) if r.get("latest_review_date") else "N/A"
                total_rev = int(r.get("total_reviews", 0))
                proc_rev = int(sr.get("processed_reviews") or 0) if sr is not None else 0
                panel_header(cname, f"Trạng thái: Đang hoạt động · Đánh giá mới nhất: {latest_dt}")
                kpi_card(title="Tổng đánh giá", value=total_rev, unit="đánh giá", icon="💬")
                avg_rating = r.get("avg_rating")
                if avg_rating is not None and pd.notna(avg_rating):
                    kpi_card(title="Điểm sao trung bình", value=f"{float(avg_rating):.1f} / 5", icon="⭐")
                st.caption(
                    f"Nguồn: **{source_label}** · Đồng bộ gần nhất: **{sync_at}** · "
                    f"Đã phân tích NLP: **{proc_rev:,}/{total_rev:,}**"
                )

# ---------------------------------------------------------------------------
# CẬP NHẬT ĐÁNH GIÁ TỪ GOOGLE MAPS (MANAGER-ONLY)
# ---------------------------------------------------------------------------
if role == "MANAGER":
    with st.expander("🔄 Cập nhật đánh giá từ Google Maps (dành cho Quản lý)", expanded=False):
        if not sync_df.empty:
            st.markdown("**Trạng thái đồng bộ hiện tại theo từng rạp:**")
            sync_disp = []
            for _, sr in sync_df.iterrows():
                sync_disp.append({
                    "Cụm rạp": sr["cinema_name"],
                    "Kích hoạt nguồn": "✅ Có" if sr["is_active"] else "⛔ Chưa bật",
                    "Đã lưu": f"{int(sr['stored_reviews'] or 0):,}",
                    "Đã phân tích": f"{int(sr['processed_reviews'] or 0):,}/{int(sr['stored_reviews'] or 0):,}",
                    "Ngày đánh giá mới nhất": format_date(sr["latest_review_date"]) if pd.notna(sr["latest_review_date"]) else "Chưa có",
                    "Lần đồng bộ gần nhất": sr["last_sync_at"].strftime("%d/%m/%Y %H:%M") if pd.notna(sr["last_sync_at"]) else "Chưa từng đồng bộ",
                    "Mới / Trùng / Bỏ qua (lần cuối)": (
                        f"{int(sr['last_rows_new'] or 0)} / {int(sr['last_rows_dup'] or 0)} / {int(sr['last_rows_skipped'] or 0)}"
                        if pd.notna(sr["last_rows_new"]) else "—"
                    ),
                })
            st.dataframe(pd.DataFrame(sync_disp), use_container_width=True, hide_index=True)

        col_sy1, col_sy2 = st.columns([2, 1])
        with col_sy1:
            sync_cinema_name = st.selectbox(
                "Chọn rạp cần cập nhật đánh giá:",
                list(all_cinemas.values()),
                key="sync_cinema_select",
            )
            sync_ck = next(k for k, v in all_cinemas.items() if v == sync_cinema_name)
        with col_sy2:
            sync_limit = st.number_input(
                "Số đánh giá tối đa mỗi lần lấy:",
                min_value=10,
                max_value=MAX_UI_SYNC_LIMIT,
                value=DEFAULT_SYNC_LIMIT,
                step=10,
                key="sync_limit_input",
                help="Giới hạn số đánh giá mới nhất để kiểm soát chi phí gọi API.",
            )

        eng = get_db_engine()
        readiness = check_sync_readiness(eng, sync_ck, limit=int(sync_limit))
        if readiness["ready"]:
            st.info(
                f"Sẵn sàng đồng bộ cho **{readiness['cinema_name']}** "
                f"(Place ID: `{readiness['google_place_id']}` · giới hạn {readiness['limit']} đánh giá mới nhất). "
                "Tác vụ sẽ gọi Apify Actor và có thể phát sinh chi phí API theo gói của bạn."
            )
            confirm_sync = st.checkbox(
                "Tôi xác nhận muốn cập nhật đánh giá từ Google Maps (đã hiểu chi phí API và thời gian xử lý).",
                key="confirm_gmaps_sync",
            )
            if st.button(
                "Cập nhật đánh giá từ Google Maps",
                type="primary",
                disabled=not confirm_sync,
                key="btn_gmaps_sync",
            ):
                with st.spinner("Đang lấy đánh giá mới nhất, chống trùng lặp và phân tích nội dung..."):
                    res = sync_cinema_reviews(
                        engine=eng,
                        cinema_key=sync_ck,
                        limit=int(sync_limit),
                        confirmed=confirm_sync,
                        user_role=role,
                    )
                if res["status"] in ("OK", "PARTIAL"):
                    load_review_summary.clear()
                    load_review_nlp_detail.clear()
                    load_topic_distribution.clear()
                    load_review_insights_data.clear()
                    load_reviews_hub_data.clear()
                    load_review_sync_status.clear()
                if res["status"] == "OK":
                    st.success(
                        f"✅ {res['message']} | Lấy về: {res['rows_fetched']} | "
                        f"Mới: {res['rows_new']} | Trùng: {res['rows_dup']} | "
                        f"Bỏ qua: {res['rows_skipped']} | Đã phân tích NLP: {res['nlp_processed']}"
                    )
                elif res["status"] == "PARTIAL":
                    st.warning(
                        f"⚠️ {res['message']} | Lấy về: {res['rows_fetched']} | "
                        f"Mới: {res['rows_new']} | Trùng: {res['rows_dup']} | "
                        f"Bỏ qua: {res['rows_skipped']} | Đã phân tích NLP: {res['nlp_processed']}"
                    )
                else:
                    st.error(f"❌ {res['message']}")
        else:
            st.warning(f"⚠️ Không thể đồng bộ cho rạp này: {readiness['reason']}")

st.markdown("---")

# ---------------------------------------------------------------------------
# CHỌN RẠP ĐỂ XEM CHI TIẾT
# ---------------------------------------------------------------------------
if role == "STAFF":
    selected_cinema_key = scoped_cinema_key
    selected_cinema_name = all_cinemas[scoped_cinema_key]
else:
    sel_opt = st.selectbox("Chọn rạp để xem chi tiết:", list(visible_cinemas.values()), key="rev_cinema_sel")
    req_ck = next((k for k, v in visible_cinemas.items() if v == sel_opt), None)
    selected_cinema_key = enforce_cinema_scope(role, user_cinema_key, req_ck)
    selected_cinema_name = sel_opt

has_data = (
    not summary_df.empty
    and not summary_df[summary_df["cinema_key"] == selected_cinema_key].empty
)
if not has_data:
    empty_state(
        f"Rạp {selected_cinema_name} hiện chưa có dữ liệu đánh giá Google Maps.",
        icon="📭",
    )
    st.stop()

# ---------------------------------------------------------------------------
# TẢI DỮ LIỆU CHI TIẾT CHO RẠP ĐANG CHỌN
# ---------------------------------------------------------------------------
with st.spinner(f"Đang tải phản hồi khách hàng của {selected_cinema_name}..."):
    hub_df = load_reviews_hub_data(selected_cinema_key, limit=1000)
    insights_raw_df = load_review_insights_data(selected_cinema_key)

if hub_df.attrs.get("db_error"):
    st.error("❌ Không thể tải danh sách đánh giá chi tiết từ cơ sở dữ liệu.")
    st.stop()

cinema_sum_row = summary_df[summary_df["cinema_key"] == selected_cinema_key].iloc[0]
total_reviews_cinema = int(cinema_sum_row.get("total_reviews", 0) or 0)
earliest_dt = format_date(cinema_sum_row.get("earliest_review_date")) if cinema_sum_row.get("earliest_review_date") else "N/A"
latest_dt = format_date(cinema_sum_row.get("latest_review_date")) if cinema_sum_row.get("latest_review_date") else "N/A"

SENT_VI = {
    "POSITIVE": "Tích cực",
    "NEUTRAL": "Trung tính",
    "NEGATIVE": "Tiêu cực",
}
SENT_BADGE_LEVEL = {
    "POSITIVE": "success",
    "NEUTRAL": "warning",
    "NEGATIVE": "danger",
}

# ---------------------------------------------------------------------------
# 3 TABS CHÍNH CỦA GOOGLE MAPS REVIEW HUB
# ---------------------------------------------------------------------------
tab_raw, tab_summary, tab_actions = st.tabs([
    "📝 Đánh giá gốc",
    "📊 Tổng hợp ý kiến",
    "✅ Việc nên làm",
])

# ===========================================================================
# TAB 1 — ĐÁNH GIÁ GỐC
# ===========================================================================
with tab_raw:
    section_header(f"Đánh giá thực tế từ Google Maps — {selected_cinema_name}", icon="📝")
    st.caption(f"Hiển thị nội dung gốc khách hàng viết trên Google Maps (khoảng thời gian: {earliest_dt} → {latest_dt}).")

    with st.container(border=True):
        c_f1, c_f2, c_f3 = st.columns([2, 1, 1])
        with c_f1:
            search_kw = st.text_input(
                "Tìm trong nội dung đánh giá:",
                placeholder="Ví dụ: bắp nước, máy lạnh, nhân viên, ghế...",
                key="rev_search_text",
            )
        with c_f2:
            sort_choice = st.selectbox(
                "Sắp xếp:",
                ["Mới nhất trước", "Cũ nhất trước"],
                key="rev_sort_order",
            )
            sort_order = "newest" if "Mới" in sort_choice else "oldest"
        with c_f3:
            pub_series = pd.to_datetime(hub_df["published_date"], errors="coerce").dropna()
            min_pub = pub_series.min().date() if not pub_series.empty else None
            max_pub = pub_series.max().date() if not pub_series.empty else None
            if min_pub and max_pub:
                date_filter = st.date_input(
                    "Khoảng ngày đăng:",
                    value=(min_pub, max_pub),
                    min_value=min_pub,
                    max_value=max_pub,
                    key="rev_date_range",
                )
                if isinstance(date_filter, (tuple, list)) and len(date_filter) == 2:
                    f_start, f_end = date_filter
                else:
                    f_start = f_end = min_pub
            else:
                f_start = f_end = None

        c_f4, c_f5, c_f6 = st.columns(3)
        with c_f4:
            sel_stars = st.multiselect(
                "Số sao:",
                [5, 4, 3, 2, 1],
                default=[],
                format_func=lambda s: f"{s} sao",
                key="rev_star_filter",
            )
        with c_f5:
            sel_sents = st.multiselect(
                "Mức độ hài lòng (tự động):",
                ["POSITIVE", "NEUTRAL", "NEGATIVE"],
                default=[],
                format_func=lambda s: SENT_VI.get(s, s),
                key="rev_sent_filter",
            )
        with c_f6:
            all_topic_opts = [
                "Hàng chờ & Bắp nước",
                "Giá cả & Vé",
                "Phòng chiếu & Âm thanh",
                "Thái độ phục vụ",
                "Vệ sinh",
                "Khác",
            ]
            sel_topics = st.multiselect(
                "Chủ đề khách nhắc đến:",
                all_topic_opts,
                default=[],
                key="rev_topic_filter",
            )

    filtered_df = filter_reviews_df(
        hub_df,
        search_text=search_kw,
        cinema_key=selected_cinema_key,
        start_date=f_start,
        end_date=f_end,
        star_ratings=sel_stars,
        sentiments=sel_sents,
        topics=sel_topics,
        sort_order=sort_order,
    )

    st.caption(f"Tìm thấy **{len(filtered_df):,}** đánh giá phù hợp (trong {len(hub_df):,} đánh giá tải gần nhất).")

    if filtered_df.empty:
        empty_state("Không có đánh giá nào khớp với bộ lọc hiện tại.", icon="🔍")
    else:
        max_cards = st.selectbox("Số đánh giá hiển thị:", [20, 50, 100], index=0, key="rev_page_size")
        for _, row in filtered_df.head(int(max_cards)).iterrows():
            rating_val = row.get("rating")
            star_txt = f"{int(round(float(rating_val)))} ★" if pd.notna(rating_val) else "Chưa chấm sao"
            pub_txt = format_date(row["published_date"]) if pd.notna(row.get("published_date")) else "N/A"
            sent_raw = str(row.get("sentiment_final") or "").upper()
            sent_vi = SENT_VI.get(sent_raw, "Chưa phân tích")
            sent_lvl = SENT_BADGE_LEVEL.get(sent_raw, "secondary")
            proc_txt = "Đã phân tích" if bool(row.get("is_processed")) else "Chờ xử lý"
            topics_txt = str(row.get("topics_str") or "Khác")
            raw_text = normalize_review_text(row.get("review_text"))
            display_text = (
                _html.escape(raw_text)
                if raw_text
                else f"<em>{MISSING_REVIEW_TEXT_FALLBACK}</em>"
            )
            source_link = build_safe_review_source_link(
                review_url=row.get("review_url"),
                cinema_maps_url=row.get("maps_url"),
            )

            with st.container(border=True):
                top_l, top_r = st.columns([3, 1])
                with top_l:
                    st.markdown(
                        f"**{_html.escape(str(row.get('cinema_name', selected_cinema_name)))}** · "
                        f"📅 {pub_txt} · ⭐ **{star_txt}** &nbsp; "
                        f"{badge(sent_vi, level=sent_lvl, size='small')}",
                        unsafe_allow_html=True,
                    )
                with top_r:
                    if source_link:
                        link_label, safe_url = source_link
                        st.markdown(f"[{link_label}]({safe_url})")

                st.markdown(
                    f'<div style="margin:6px 0 8px 0; color:#1E293B; line-height:1.55;">{display_text}</div>',
                    unsafe_allow_html=True,
                )
                st.caption(f"Chủ đề: {topics_txt} · Trạng thái: {proc_txt}")

        with st.expander("📥 Xuất danh sách đánh giá đã lọc (CSV / Excel)", expanded=False):
            export_cols = [c for c in [
                "cinema_name", "published_date", "rating", "review_text",
                "sentiment_final", "topics_str", "is_processed",
            ] if c in filtered_df.columns]
            export_df = filtered_df[export_cols].copy()
            if "review_text" in export_df.columns:
                export_df["review_text"] = export_df["review_text"].apply(normalize_review_text)
            data_table(export_df, download_name="danh_gia_google_maps.csv", key="rev_raw_export", max_rows=200)

# ===========================================================================
# TAB 2 — TỔNG HỢP Ý KIẾN
# ===========================================================================
with tab_summary:
    col_sh, col_st = st.columns([4, 1])
    with col_sh:
        section_header(f"Tổng hợp ý kiến khách hàng — {selected_cinema_name}", icon="📊")
    with col_st:
        info_popover(
            label="Cách tổng hợp",
            meaning="Hệ thống đọc nội dung đánh giá để ước tính mức độ hài lòng và phân loại chủ đề khách nhắc đến.",
            source=f"Dữ liệu Google Maps từ {earliest_dt} đến {latest_dt}.",
            limitation="Mức độ hài lòng do hệ thống tự ước tính để hỗ trợ đọc nhanh, không thay thế việc kiểm định thủ công của con người.",
        )

    st.caption(f"Phạm vi dữ liệu thực tế: **{earliest_dt} → {latest_dt}** · Tổng cộng **{total_reviews_cinema:,}** đánh giá.")

    pos = int(cinema_sum_row.get("positive_count", 0) or 0)
    neu = int(cinema_sum_row.get("neutral_count", 0) or 0)
    neg = int(cinema_sum_row.get("negative_count", 0) or 0)
    tot_sent = max(pos + neu + neg, 1)
    avg_star = cinema_sum_row.get("avg_rating")

    k1, k2, k3 = st.columns(3)
    with k1:
        kpi_card(title="Tổng đánh giá", value=total_reviews_cinema, unit="đánh giá", icon="💬")
    with k2:
        kpi_card(
            title="Điểm sao trung bình",
            value=f"{float(avg_star):.1f} / 5" if pd.notna(avg_star) else "N/A",
            icon="⭐",
        )
    with k3:
        kpi_card(title="Tỷ lệ hài lòng (ước tính)", value=pos / tot_sent, unit="%", icon="😊")

    # Biểu đồ 1: Mức độ hài lòng (thanh ngang dễ đọc thay cho biểu đồ tròn)
    # Biểu đồ 2: Chủ đề khách nhắc nhiều nhất (Tích cực vs Tiêu cực)
    col_c1, col_c2 = st.columns(2)
    with col_c1:
        with st.container(border=True):
            panel_header("Phân bố mức độ hài lòng", "Ước tính tự động trên toàn bộ đánh giá của rạp")
            sent_df = pd.DataFrame([
                {"Nhãn": "Tích cực", "Số lượng": pos, "Màu": "#10B981"},
                {"Nhãn": "Trung tính", "Số lượng": neu, "Màu": "#F59E0B"},
                {"Nhãn": "Tiêu cực", "Số lượng": neg, "Màu": "#EF4444"},
            ])
            fig_sent = go.Figure(go.Bar(
                y=sent_df["Nhãn"],
                x=sent_df["Số lượng"],
                orientation="h",
                marker_color=sent_df["Màu"],
                text=[f"{v:,} ({v / tot_sent:.1%})" for v in sent_df["Số lượng"]],
                textposition="auto",
                hovertemplate="%{y}: %{x:,} đánh giá<extra></extra>",
            ))
            fig_sent.update_yaxes(autorange="reversed")
            apply_chart_theme(fig_sent, height=300, show_legend=False, x_title="Số đánh giá")
            st.plotly_chart(fig_sent, use_container_width=True)

    with col_c2:
        with st.container(border=True):
            panel_header("Chủ đề khách nhắc đến nhiều nhất", "So sánh phản hồi tích cực và tiêu cực theo chủ đề")
            breakdown_df = analyze_topic_breakdown(insights_raw_df) if not insights_raw_df.empty else pd.DataFrame()
            if not breakdown_df.empty:
                bd_sorted = breakdown_df[breakdown_df["n"] > 0].sort_values("n", ascending=True)
                if not bd_sorted.empty:
                    fig_top = go.Figure()
                    fig_top.add_trace(go.Bar(
                        y=bd_sorted["topic"],
                        x=bd_sorted["positive_count"],
                        name="Tích cực",
                        orientation="h",
                        marker_color="#10B981",
                    ))
                    fig_top.add_trace(go.Bar(
                        y=bd_sorted["topic"],
                        x=bd_sorted["neutral_count"],
                        name="Trung tính",
                        orientation="h",
                        marker_color="#F59E0B",
                    ))
                    fig_top.add_trace(go.Bar(
                        y=bd_sorted["topic"],
                        x=bd_sorted["negative_count"],
                        name="Tiêu cực",
                        orientation="h",
                        marker_color="#EF4444",
                    ))
                    fig_top.update_layout(barmode="stack")
                    apply_chart_theme(fig_top, height=300, x_title="Số lượt nhắc")
                    st.plotly_chart(fig_top, use_container_width=True)
                else:
                    empty_state("Chưa có chủ đề nổi bật.")
            else:
                empty_state("Chưa có dữ liệu phân loại chủ đề.")

    # Xu hướng theo tháng
    with st.container(border=True):
        panel_header("Xu hướng đánh giá gần đây ra sao?", "Số lượng đánh giá và điểm sao trung bình theo tháng")
        if not hub_df.empty and "published_date" in hub_df.columns:
            tr_df = hub_df.copy()
            tr_df["month"] = pd.to_datetime(tr_df["published_date"], errors="coerce").dt.to_period("M").astype(str)
            tr_df = tr_df[tr_df["month"] != "NaT"]
            if not tr_df.empty:
                monthly = tr_df.groupby("month", as_index=False).agg(
                    count=("review_id", "count"),
                    avg_star=("rating", "mean"),
                ).sort_values("month").tail(12)
                fig_trend = go.Figure()
                fig_trend.add_trace(go.Bar(
                    x=monthly["month"],
                    y=monthly["count"],
                    name="Số đánh giá",
                    marker_color=CHART_PALETTE[0],
                ))
                apply_chart_theme(fig_trend, height=280, x_title="Tháng", y_title="Số đánh giá")
                st.plotly_chart(fig_trend, use_container_width=True)
            else:
                empty_state("Không đủ dữ liệu ngày để vẽ xu hướng.")

    # Trả lời nhanh 3 câu hỏi cho quản lý kèm trích dẫn thật
    col_q1, col_q2 = st.columns(2)
    with col_q1:
        with st.container(border=True):
            panel_header("Khách đang hài lòng điều gì?", "Các chủ đề có nhiều phản hồi tích cực")
            if not breakdown_df.empty and not breakdown_df[breakdown_df["positive_count"] > 0].empty:
                top_pos = breakdown_df.sort_values("positive_count", ascending=False).head(3)
                for _, pr in top_pos.iterrows():
                    if int(pr["positive_count"]) > 0:
                        st.markdown(f"• **{pr['topic']}**: {int(pr['positive_count'])} lượt khen (trên {int(pr['n'])} lượt nhắc).")
                pos_samples = hub_df[
                    (hub_df["sentiment_final"].astype(str).str.upper() == "POSITIVE")
                    & (hub_df["review_text"].apply(normalize_review_text).str.len() > 15)
                ].head(2)
                for _, sr in pos_samples.iterrows():
                    st.caption(f"💬 \"{normalize_review_text(sr['review_text'])[:160]}...\" ({format_date(sr['published_date'])})")
            else:
                st.caption("Chưa có đủ phản hồi tích cực có nội dung chữ.")

    with col_q2:
        with st.container(border=True):
            panel_header("Khách đang phàn nàn điều gì?", "Các vấn đề xuất hiện nhiều phản hồi tiêu cực")
            if not breakdown_df.empty and not breakdown_df[breakdown_df["negative_count"] > 0].empty:
                top_neg = breakdown_df.sort_values("negative_count", ascending=False).head(3)
                for _, nr in top_neg.iterrows():
                    if int(nr["negative_count"]) > 0:
                        st.markdown(
                            f"• **{nr['topic']}**: {int(nr['negative_count'])} lượt phàn nàn "
                            f"({nr['pct_negative']:.1f}% trong chủ đề này)."
                        )
                neg_samples = hub_df[
                    (hub_df["sentiment_final"].astype(str).str.upper() == "NEGATIVE")
                    & (hub_df["review_text"].apply(normalize_review_text).str.len() > 15)
                ].head(2)
                for _, sr in neg_samples.iterrows():
                    st.caption(f"💬 \"{normalize_review_text(sr['review_text'])[:160]}...\" ({format_date(sr['published_date'])})")
            else:
                st.caption("Chưa ghi nhận phàn nàn nổi bật.")

# ===========================================================================
# TAB 3 — VIỆC NÊN LÀM
# ===========================================================================
with tab_actions:
    section_header(f"Việc nên làm dựa trên phản hồi — {selected_cinema_name}", icon="✅")
    notice(
        "Mọi gợi ý bên dưới được tổng hợp từ số lượng đánh giá thực tế tại rạp (trạng thái <code>PROPOSED</code> — chỉ gợi ý, "
        "không tự động thay đổi quy trình vận hành).",
        type="info",
    )

    if insights_raw_df.attrs.get("db_error"):
        st.error("❌ Không thể tải dữ liệu phân tích hành động.")
    elif insights_raw_df.empty:
        empty_state("Chưa có dữ liệu đánh giá để gợi ý hành động.")
    else:
        insights = generate_operational_insights(insights_raw_df)
        if not insights:
            empty_state("Cần tối thiểu 10 đánh giá để tổng hợp gợi ý hành động.")
        else:
            improve_list = [i for i in insights if i["priority"] in ("KHẨN CẤP", "ƯU TIÊN CAO", "TRUNG BÌNH")]
            keep_list = [i for i in insights if i["priority"] == "DUY TRÌ"]

            PRIORITY_VI = {
                "KHẨN CẤP": "Rất cao",
                "ƯU TIÊN CAO": "Cao",
                "TRUNG BÌNH": "Trung bình",
                "DUY TRÌ": "Thấp",
            }

            st.markdown("### 🔧 CẦN CẢI THIỆN")
            if not improve_list:
                st.success("Hiện chưa có chủ đề nào vượt ngưỡng cảnh báo cần cải thiện gấp.")
            else:
                for ins in improve_list:
                    topic = ins["topic"]
                    p_vi = PRIORITY_VI.get(ins["priority"], "Trung bình")
                    with st.container(border=True):
                        st.markdown(
                            f"**{ins['icon']} Cải thiện: {_html.escape(topic)}** &nbsp; "
                            f"{badge(p_vi, level=p_vi)}",
                            unsafe_allow_html=True,
                        )
                        st.markdown(
                            f"**Lý do:** Ghi nhận **{ins['negative_count']}** đánh giá tiêu cực "
                            f"trên tổng số **{ins['n']}** lượt nhắc về chủ đề này ({ins['pct_negative']:.1f}%)."
                        )
                        st.markdown(f"**Bước tiếp theo gợi ý:** {ins['quick_win']}")

                        # Trích dẫn đánh giá thực tế liên quan đến chủ đề
                        rel_reviews = hub_df[
                            (hub_df["topics_str"].fillna("").str.contains(topic, regex=False))
                            & (hub_df["sentiment_final"].astype(str).str.upper() == "NEGATIVE")
                            & (hub_df["review_text"].apply(normalize_review_text).str.len() > 10)
                        ].head(2)
                        if not rel_reviews.empty:
                            with st.expander(f"Xem đánh giá gốc minh họa ({len(rel_reviews)} mẫu)", expanded=False):
                                for _, r_ex in rel_reviews.iterrows():
                                    st.markdown(f"- *\"{normalize_review_text(r_ex['review_text'])[:220]}\"* ({format_date(r_ex['published_date'])})")

            st.markdown("### 🌟 NÊN DUY TRÌ")
            if not keep_list:
                st.caption("Chưa có chủ đề nào đạt nhóm duy trì.")
            else:
                for ins in keep_list:
                    topic = ins["topic"]
                    with st.container(border=True):
                        st.markdown(
                            f"**{ins['icon']} Duy trì điểm mạnh: {_html.escape(topic)}** &nbsp; "
                            f"{badge('Tích cực', level='success')}",
                            unsafe_allow_html=True,
                        )
                        st.markdown(
                            f"**Ghi nhận:** Có **{ins['n']}** lượt khách nhắc đến chủ đề này, "
                            f"tỷ lệ phàn nàn thấp ({ins['pct_negative']:.1f}%)"
                            + (f", điểm trung bình {ins['avg_rating']:.1f}/5 sao." if ins.get("avg_rating") else ".")
                        )
                        rel_pos = hub_df[
                            (hub_df["topics_str"].fillna("").str.contains(topic, regex=False))
                            & (hub_df["sentiment_final"].astype(str).str.upper() == "POSITIVE")
                            & (hub_df["review_text"].apply(normalize_review_text).str.len() > 10)
                        ].head(2)
                        if not rel_pos.empty:
                            with st.expander(f"Xem phản hồi khen ngợi ({len(rel_pos)} mẫu)", expanded=False):
                                for _, r_ex in rel_pos.iterrows():
                                    st.markdown(f"- *\"{normalize_review_text(r_ex['review_text'])[:220]}\"* ({format_date(r_ex['published_date'])})")

# ---------------------------------------------------------------------------
# THÔNG TIN KỸ THUẬT & KIỂM ĐỊNH KHOA HỌC (THU GỌN)
# ---------------------------------------------------------------------------
with st.expander("🔬 Thông tin kỹ thuật & kiểm định khoa học (dành cho nghiên cứu)", expanded=False):
    session_nlp_eval = st.session_state.get("nlp_eval_result")
    if session_nlp_eval and "sentiment" in session_nlp_eval:
        _sess_status = str(session_nlp_eval.get("status", "PRELIMINARY_EVALUATION"))
        _sess_official = bool(session_nlp_eval.get("is_official_result", False))
        _sess_acc = session_nlp_eval["sentiment"].get("accuracy")
        _sess_n = session_nlp_eval.get("n_annotated", 0)
        session_eval_line = (
            f"3. **Kết quả đánh giá tải lên trong phiên hiện tại:** "
            f"{_sess_n} mẫu hợp lệ, Accuracy = {_sess_acc}, trạng thái `{_sess_status}` "
            f"(`is_official_result = {_sess_official}`)."
        )
    else:
        session_eval_line = (
            "3. **Kết quả đánh giá trong phiên hiện tại:** Chưa có tệp đánh giá mới nào được chạy trong phiên làm việc này."
        )

    st.markdown(
        "**Lưu ý khoa học (Tách biệt dữ liệu vận hành & kiểm định):**\n"
        "1. **Dự đoán vận hành (`sentiment_final`):** Nhãn cảm xúc trên review vận hành là dự đoán của mô hình NLP (không phải mọi review vận hành đều có nhãn tham chiếu từ người gán nhãn).\n"
        "2. **Đánh giá sơ bộ đã ghi nhận (`ANN_01`):** Đã hoàn thành **165/165** đánh giá văn bản "
        "(Sentiment Accuracy = **0.7091**, Sentiment Macro-F1 = **0.6239**, Topic Micro-F1 = **0.6228**, "
        "trạng thái `PRELIMINARY_EVALUATION`, `is_official_result = False`). "
        "Hiện **chưa có Gold Standard hai người xác nhận độc lập** và **chưa công bố Cohen's Kappa chính thức**.\n"
        f"{session_eval_line}"
    )

    if role == "MANAGER":
        st.page_link("pages/7_NLP_Model_Evaluation.py", label="Mở trang Đánh giá mô hình NLP (Nghiên cứu) →")
    else:
        st.info("Chỉ MANAGER được truy cập trang Đánh giá mô hình NLP.")
