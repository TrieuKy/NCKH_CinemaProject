"""
app/pages/4_Review_Analytics.py
---------------------------------
Page D — Review Analytics & Service Quality (Task 10, Section 6).

MANAGER + STAFF truy cập.
STAFF chỉ thấy dữ liệu rạp được phân công.

Quy tắc nghiêm ngặt:
- CN01 có review → hiển thị CN01.
- CN02, CN03 chưa có review → hiển thị NO DATA.
- Không dùng review CN01 làm số liệu toàn hệ thống.
- Phân biệt sentiment dự đoán (NLP) với nhãn người gán.
- Không công bố F1 chính thức khi chưa có Human Ground Truth.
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

from app.ui.theme import setup_page, SENTIMENT_COLORS, CHART_PALETTE
from app.ui.auth import check_permission, get_current_user
from app.ui.components import (
    section_header, notice, empty_state, summary_line, kpi_card, data_table,
    page_header, panel_header, badge,
)
from app.ui.charts import apply_chart_theme, plot_sentiment_donut
from app.ui.format import format_date, format_decimal, format_percent
from app.data_access import (
    load_review_summary, load_review_nlp_detail, load_topic_distribution,
    load_review_insights_data, enforce_cinema_scope, CINEMA_MAP,
)

# ---------------------------------------------------------------------------
setup_page("Review Analytics — Phân Tích Đánh Giá", "⭐")

# ---------------------------------------------------------------------------
check_permission(required_role=["MANAGER", "STAFF"], auto_stop=True)
user = get_current_user()
role = user.get("role", "STAFF")
user_cinema_key = user.get("cinema_key")  # None for MANAGER

# FAIL-CLOSED STAFF AUTHORIZATION: từ chối ngay trước khi tải bất kỳ dữ liệu nào
try:
    scoped_cinema_key = enforce_cinema_scope(role, user_cinema_key, user_cinema_key if role == "STAFF" else None)
except (PermissionError, ValueError) as auth_err:
    st.error(f"⛔ Từ chối truy cập dữ liệu: {auth_err}")
    st.stop()

from app.main import render_sidebar_navigation  # type: ignore
render_sidebar_navigation(user)

# ---------------------------------------------------------------------------
page_header(
    module_name="Phân tích đánh giá",
    title="Phân tích đánh giá khách hàng",
    subtitle="Lắng nghe phản hồi khách hàng và tìm cơ hội cải thiện trải nghiệm tại rạp — nguồn: review_raw, review_nlp.",
    eyebrow="CINEMA ANALYTICS / KHÔNG GIAN VẬN HÀNH",
    user=user,
)

# ---------------------------------------------------------------------------
# CẢNH BÁO KHOA HỌC (CẬP NHẬT ĐÚNG TRẠNG THÁI ANN_01 & TÁCH BIỆT NGUỒN)
# ---------------------------------------------------------------------------
session_nlp_eval = st.session_state.get("nlp_eval_result")
if session_nlp_eval and "sentiment" in session_nlp_eval:
    _sess_status = str(session_nlp_eval.get("status", "PRELIMINARY_EVALUATION"))
    _sess_official = bool(session_nlp_eval.get("is_official_result", False))
    _sess_acc = session_nlp_eval["sentiment"].get("accuracy")
    _sess_n = session_nlp_eval.get("n_annotated", 0)
    session_eval_line = (
        f"3. <b>Kết quả đánh giá tải lên trong phiên hiện tại:</b> "
        f"{_sess_n} mẫu hợp lệ, Accuracy = {_sess_acc}, trạng thái <code>{_html.escape(_sess_status)}</code> "
        f"(<code>is_official_result = {_sess_official}</code>)."
    )
else:
    session_eval_line = (
        "3. <b>Kết quả đánh giá trong phiên hiện tại:</b> Chưa có tệp đánh giá mới nào được chạy trong phiên làm việc này."
    )

notice(
    "<b>Lưu ý khoa học (Tách biệt dữ liệu vận hành &amp; kiểm định):</b><br>"
    "1. <b>Dự đoán vận hành (PostgreSQL <code>sentiment_final</code>):</b> Nhãn cảm xúc trên review vận hành là dự đoán của mô hình NLP (không phải mọi review vận hành đều có nhãn tham chiếu từ người gán nhãn).<br>"
    "2. <b>Đánh giá sơ bộ đã ghi nhận (<code>ANN_01</code>):</b> Đã hoàn thành <b>165/165</b> đánh giá văn bản "
    "(Sentiment Accuracy = <b>0.7091</b>, Sentiment Macro-F1 = <b>0.6239</b>, Topic Micro-F1 = <b>0.6228</b>, "
    "trạng thái <code>PRELIMINARY_EVALUATION</code>, <code>is_official_result = False</code>). "
    "Hiện <b>chưa có Gold Standard hai người xác nhận</b> và <b>chưa có chỉ số Cohen's Kappa</b>.<br>"
    f"{session_eval_line}<br>"
    "• Các trường <code>root_causes</code>, <code>quick_win</code>, <code>kpi_target</code> trong insights là template tham chiếu; dữ liệu review hiện chỉ bao phủ <b>CN01 (CGV Landmark 81)</b>.",
    type="warning",
)

# ---------------------------------------------------------------------------
# LOAD TỔNG HỢP REVIEW (DAL giới hạn theo scoped_cinema_key cho STAFF)
# ---------------------------------------------------------------------------
with st.spinner("Đang tải dữ liệu review từ PostgreSQL..."):
    summary_df = load_review_summary(cinema_key=scoped_cinema_key)

if summary_df.attrs.get("db_error"):
    st.error("❌ ERROR / UNAVAILABLE: Không thể tải dữ liệu review từ PostgreSQL.")
    st.stop()

# ---------------------------------------------------------------------------
# HIỂN THỊ THEO RẠP — TÁCH BIỆT RÕ RÀNG
# ---------------------------------------------------------------------------
section_header("Tổng Quan Theo Rạp", icon="🏢")
notice(
    "Dữ liệu review chỉ có tại <strong>CN01 (CGV Landmark 81)</strong>. "
    "CN02 và CN03 chưa có dữ liệu review — hiển thị NO DATA.",
    type="info",
)

all_cinemas = {1: "CGV Landmark 81 (CN01)", 2: "CGV Vincom Đồng Khởi (CN02)", 3: "CGV Pearl Plaza (CN03)"}

# STAFF bị giới hạn rạp (fail-closed)
if role == "STAFF":
    visible_cinemas = {scoped_cinema_key: all_cinemas[scoped_cinema_key]}
    notice(f"🔒 STAFF: Chỉ xem dữ liệu rạp được phân công — {_html.escape(str(all_cinemas[scoped_cinema_key]))}", type="info")
else:
    visible_cinemas = all_cinemas

cols_cinema = st.columns(len(visible_cinemas))
for col, (ck, cname) in zip(cols_cinema, visible_cinemas.items()):
    with col:
        cinema_row = summary_df[summary_df["cinema_key"] == ck] if not summary_df.empty else pd.DataFrame()
        safe_cname = _html.escape(str(cname))
        if cinema_row.empty:
            with st.container(border=True):
                panel_header(cname, "Trạng thái nguồn dữ liệu")
                st.markdown(
                    '<div style="padding:18px;background:#F8FAFC;border:1px dashed #CBD5E1;'
                    'border-radius:10px;text-align:center;">'
                    '<span style="font-size:24px;">📭</span><br>'
                    '<strong style="color:#475569;">NO DATA</strong><br>'
                    '<small style="color:#64748B;">Chưa có review tại rạp này</small>'
                    '</div>',
                    unsafe_allow_html=True,
                )
        else:
            r = cinema_row.iloc[0]
            with st.container(border=True):
                panel_header(cname, f"Cập nhật gần nhất: {format_date(r['latest_review_date']) if r.get('latest_review_date') else 'N/A'}")
                kpi_card(
                    title="Tổng review",
                    value=int(r.get("total_reviews", 0)),
                    unit="đánh giá",
                    icon="💬",
                    help_text="Nguồn: review_raw",
                )
                avg_rating = r.get("avg_rating")
                if avg_rating:
                    kpi_card(
                        title="Điểm đánh giá TB",
                        value=f"{float(avg_rating):.1f} / 5",
                        icon="⭐",
                        help_text="Điểm sao trung bình (không dùng làm nhãn khoa học NLP).",
                    )

st.markdown("---")

# ---------------------------------------------------------------------------
# CHỌN RẠP ĐỂ PHÂN TÍCH CHI TIẾT
# ---------------------------------------------------------------------------
if role == "STAFF":
    selected_cinema_key = scoped_cinema_key
    selected_cinema_name = all_cinemas[scoped_cinema_key]
else:
    sel_opt = st.selectbox("Chọn rạp để xem chi tiết:", list(visible_cinemas.values()), key="rev_cinema_sel")
    req_ck = next((k for k, v in visible_cinemas.items() if v == sel_opt), None)
    selected_cinema_key = enforce_cinema_scope(role, user_cinema_key, req_ck)
    selected_cinema_name = sel_opt

# Kiểm tra có dữ liệu không
has_data = (not summary_df.empty and
            not summary_df[summary_df["cinema_key"] == selected_cinema_key].empty)

if not has_data:
    empty_state(
        f"Rạp {selected_cinema_name} chưa có dữ liệu review.\n"
        "Chỉ có CN01 (CGV Landmark 81) có dữ liệu tại thời điểm này.",
        icon="📭",
    )
    st.stop()

# ---------------------------------------------------------------------------
# LOAD CHI TIẾT
# ---------------------------------------------------------------------------
with st.spinner(f"Đang tải chi tiết review cho {selected_cinema_name}..."):
    nlp_df    = load_review_nlp_detail(selected_cinema_key, limit=200)
    topic_df  = load_topic_distribution(selected_cinema_key)

section_header(f"Phân Tích Chi Tiết — {selected_cinema_name}", icon="🔍")

# ---------------------------------------------------------------------------
# SENTIMENT DISTRIBUTION (CÙNG PHẠM VI DỮ LIỆU VỚI TỔNG REVIEW TRONG summary_df)
# ---------------------------------------------------------------------------
col_sent, col_tbl = st.columns([1, 1])
cinema_summary_row = summary_df[summary_df["cinema_key"] == selected_cinema_key] if not summary_df.empty else pd.DataFrame()
total_reviews_cinema = int(cinema_summary_row.iloc[0].get("total_reviews", 0)) if not cinema_summary_row.empty else 0

with col_sent:
    with st.container(border=True):
        panel_header("Phân bố Sentiment (NLP dự đoán)", f"{total_reviews_cinema:,} reviews — {selected_cinema_name}")
        if not cinema_summary_row.empty:
            r_sum = cinema_summary_row.iloc[0]
            sent_counts = {
                "Tích cực": int(r_sum.get("positive_count", 0) or 0),
                "Trung tính": int(r_sum.get("neutral_count", 0) or 0),
                "Tiêu cực": int(r_sum.get("negative_count", 0) or 0),
            }
            sent_counts = {k: v for k, v in sent_counts.items() if v > 0}
            if sent_counts:
                fig_sent = plot_sentiment_donut(
                    sent_counts,
                    title="",
                    height=330,
                )
                st.plotly_chart(fig_sent, use_container_width=True)
                notice(
                    "Nhãn sentiment trên biểu đồ là dự đoán vận hành từ PostgreSQL (<code>sentiment_final</code>). "
                    "Đánh giá sơ bộ trên <code>ANN_01</code> (165/165 mẫu, <code>PRELIMINARY_EVALUATION</code>, "
                    "<code>is_official_result = False</code>) chưa có Gold Standard hai người xác nhận.",
                    type="warning",
                )
            else:
                empty_state("Không có dữ liệu sentiment NLP.")
        else:
            empty_state("Không có dữ liệu sentiment NLP.")

with col_tbl:
    with st.container(border=True):
        panel_header("Thống kê Sentiment & Chất lượng NLP", "Tách biệt dữ liệu vận hành với đánh giá khoa học")
        if not summary_df.empty:
            s = summary_df[summary_df["cinema_key"] == selected_cinema_key]
            if not s.empty:
                row = s.iloc[0]
                pos = int(row.get("positive_count", 0) or 0)
                neu = int(row.get("neutral_count",  0) or 0)
                neg = int(row.get("negative_count", 0) or 0)
                total = pos + neu + neg or 1
                tbl = pd.DataFrame([
                    {"Nhãn": "Tích cực 😊", "Số lượng": pos, "Tỷ lệ": f"{pos/total:.1%}"},
                    {"Nhãn": "Trung tính 😐", "Số lượng": neu, "Tỷ lệ": f"{neu/total:.1%}"},
                    {"Nhãn": "Tiêu cực 😞", "Số lượng": neg, "Tỷ lệ": f"{neg/total:.1%}"},
                ])
                st.dataframe(tbl, use_container_width=True, hide_index=True)

        st.markdown("---")
        st.markdown(f"{badge('PRELIMINARY_EVALUATION', level='warning')}", unsafe_allow_html=True)
        st.caption("Đánh giá chất lượng mô hình NLP chỉ văn bản tách biệt hoàn toàn với `sentiment_final` vận hành.")
        if role == "MANAGER":
            st.page_link(
                "pages/7_NLP_Model_Evaluation.py",
                label="Xem đánh giá mô hình NLP →",
            )
        else:
            st.info("Chỉ MANAGER được truy cập trang Đánh giá mô hình NLP.")

# ---------------------------------------------------------------------------
# TOPIC DISTRIBUTION
# ---------------------------------------------------------------------------
section_header("Phân Bố Chủ Đề (Topic Mining)", icon="🏷️")
if not topic_df.empty:
    # Tổng hợp theo topic
    topic_agg = topic_df.groupby("topics").agg(
        total=("review_count", "sum"),
        avg_rating=("avg_rating", "mean"),
    ).reset_index().sort_values("total", ascending=False)

    fig_topic = go.Figure(go.Bar(
        x=topic_agg["topics"],
        y=topic_agg["total"],
        marker_color=CHART_PALETTE[2],
        hovertemplate="%{x}<br>%{y} reviews<extra></extra>",
    ))
    apply_chart_theme(fig_topic, title="Số Review Theo Chủ Đề", height=350,
                      x_title="Chủ đề", y_title="Số đánh giá")
    st.plotly_chart(fig_topic, use_container_width=True)

    # Tỷ lệ tiêu cực theo topic
    if "sentiment_final" in topic_df.columns:
        neg_by_topic = topic_df[topic_df["sentiment_final"].astype(str).str.upper() == "NEGATIVE"].groupby("topics").agg(
            neg_count=("review_count", "sum")
        ).reset_index()
        all_by_topic = topic_df.groupby("topics").agg(total=("review_count", "sum")).reset_index()
        neg_rate_df = pd.merge(neg_by_topic, all_by_topic, on="topics")
        neg_rate_df["neg_rate"] = neg_rate_df["neg_count"] / neg_rate_df["total"]
        neg_rate_df = neg_rate_df.sort_values("neg_rate", ascending=False)

        section_header("Tỷ Lệ Review Tiêu Cực Theo Chủ Đề", icon="⚠️")
        fig_neg = go.Figure(go.Bar(
            x=neg_rate_df["topics"],
            y=neg_rate_df["neg_rate"],
            marker_color="#EF4444",
            hovertemplate="%{x}<br>Tỷ lệ tiêu cực: %{y:.1%}<extra></extra>",
        ))
        apply_chart_theme(fig_neg, title="Tỷ Lệ Review Tiêu Cực Theo Chủ Đề", height=350)
        fig_neg.update_yaxes(tickformat=".0%")
        st.plotly_chart(fig_neg, use_container_width=True)
else:
    empty_state("Không có dữ liệu topic distribution.")

# ---------------------------------------------------------------------------
# OPERATIONAL INSIGHTS từ reviews/insights.py
# ---------------------------------------------------------------------------
section_header("Operational Insights", icon="💡")
notice(
    "Insights bên dưới được sinh bởi <code>reviews/insights.py</code> từ kết quả NLP đã lưu. "
    "Các trường <code>root_causes</code>, <code>quick_win</code>, <code>kpi_target</code> là <strong>template tham chiếu</strong>, "
    "không phải kết quả suy luận nguyên nhân của AI.",
    type="info",
)

try:
    from reviews.insights import generate_operational_insights  # type: ignore
    with st.spinner("Đang tải insights từ reviews/insights.py..."):
        rr = load_review_insights_data(selected_cinema_key)
        if rr.attrs.get("db_error"):
            st.error("❌ ERROR / UNAVAILABLE: Không thể tải dữ liệu insights từ cơ sở dữ liệu.")
        elif not rr.empty:
            insights = generate_operational_insights(rr)
            if insights:
                for ins in insights[:5]:  # Giới hạn 5 insights
                    with st.expander(f"💡 {ins.get('title', 'Insight')}", expanded=False):
                        st.markdown(f"**Mức ưu tiên:** {ins.get('priority', 'N/A')}")
                        st.markdown(f"**Chủ đề:** {ins.get('topic', 'N/A')}")
                        st.markdown(f"**Số review:** {ins.get('n', 0)}")
                        if ins.get("negative_rate"):
                            st.markdown(f"**Tỷ lệ tiêu cực:** {ins['negative_rate']:.1%}")
                        if ins.get("avg_rating"):
                            st.markdown(f"**Điểm TB:** {ins['avg_rating']:.1f} ⭐")
            else:
                empty_state("Không đủ dữ liệu để sinh insights (cần ≥ 10 reviews).")
        else:
            empty_state("Không có dữ liệu review để sinh insights.")
except Exception:
    notice("Không thể tải operational insights từ module phân tích.", type="warning")

# ---------------------------------------------------------------------------
# CHI TIẾT REVIEW GỐC (MANAGER chỉ — ghi rõ mẫu giới hạn 200 dòng)
# ---------------------------------------------------------------------------
if role == "MANAGER":
    sample_n = len(nlp_df) if not nlp_df.empty else 0
    with st.expander(
        f"📋 Mẫu dữ liệu review gốc — {selected_cinema_name} (mẫu {sample_n}/{total_reviews_cinema:,} reviews mới nhất)",
        expanded=False,
    ):
        if not nlp_df.empty:
            # Không lộ dữ liệu cá nhân (chỉ hiện review_id, rating, date, sentiment, topics)
            safe_cols = [c for c in [
                "review_id", "cinema_name", "rating", "published_date",
                "sentiment_final", "topics", "sentiment_score"
            ] if c in nlp_df.columns]
            data_table(nlp_df[safe_cols], download_name="reviews_sample.csv", key="review_detail")
            notice(
                f"⚠️ Bảng trên chỉ là <strong>mẫu {sample_n}/{total_reviews_cinema:,} reviews mới nhất</strong> (giới hạn 200 dòng) "
                "và ẩn các thông tin định danh cá nhân (PII).", type="info"
            )
        else:
            empty_state("Không có dữ liệu review chi tiết.")
