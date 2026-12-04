"""
app/pages/7_NLP_Model_Evaluation.py
-----------------------------------
Module 5 (Stage C) — Đánh giá mô hình NLP trên tập Human Ground Truth.

Quyền truy cập:
- Chỉ MANAGER được phép truy cập (fail-closed server-side check).
- STAFF bị từ chối ngay cả khi truy cập trực tiếp qua URL.

Quy tắc khoa học & bảo mật:
- Tái sử dụng hoàn toàn engine đánh giá trong scripts/eval_reviews_nlp.py.
- Tách biệt hoàn toàn đánh giá NLP chỉ-văn-bản (sentiment_from_text, extract_topics)
  khỏi sentiment_final (có sử dụng rating) trong vận hành.
- Giữ nguyên PRELIMINARY_EVALUATION và is_official_result = False cho tập 1 annotator (ANN_01).
- Không tự tạo hoặc tự nâng cấp Gold Standard.
- Không lưu file tải lên vào thư mục được Git theo dõi; không cache dữ liệu nhạy cảm.
- Chống CSV formula injection khi xuất file.
"""

from __future__ import annotations

import html as _html
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ui.theme import setup_page
from app.ui.auth import check_permission, get_current_user
from app.ui.components import (
    badge,
    dataframe_to_safe_csv,
    empty_state,
    kpi_card,
    notice,
    page_header,
    panel_header,
    summary_line,
)
from app.ui.charts import (
    plot_confusion_matrix,
    plot_horizontal_bars,
    plot_per_class_metrics,
    plot_sentiment_donut,
)
from reviews.nlp import DEFAULT_MODEL_VERSION, is_underthesea_active
from scripts.eval_reviews_nlp import (
    ALL_TOPICS,
    SENTIMENT_LABELS,
    STATUS_FINAL_EVALUATED,
    STATUS_INVALID_ANNOTATIONS,
    STATUS_NOT_YET_EVALUABLE,
    STATUS_PRELIMINARY,
    STATUS_PROVENANCE_UNVERIFIED,
    compare_ann01_ann02_controlled,
    evaluate_ground_truth,
    inspect_annotation_file,
    inspect_gold_standard_file,
)

# ---------------------------------------------------------------------------
# 1. CẤU HÌNH TRANG & PHÂN QUYỀN NGHIÊM NGẶT (MANAGER ONLY)
# ---------------------------------------------------------------------------
setup_page("Đánh giá mô hình NLP — Cinema Analytics", "◈")
check_permission(required_role="MANAGER", auto_stop=True)
user = get_current_user()

from app.main import render_sidebar_navigation  # type: ignore

render_sidebar_navigation(user)

# ---------------------------------------------------------------------------
# 2. HELPER CHẠY VALIDATION & EVALUATION AN TOÀN VỚI TEMPFILE
# ---------------------------------------------------------------------------
HEURISTIC_FILTER_OPTIONS = [
    "Phủ định",
    "Văn bản ngắn (<15 ký tự)",
    "Không có dấu tiếng Việt",
    "Nhiều chủ đề",
    "Khác",
]


def _validate_uploaded_csv(file_bytes: bytes, mode: str) -> dict[str, Any]:
    """Kiểm định file CSV tải lên qua scripts/eval_reviews_nlp.py bằng tempfile an toàn."""
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp:
            tmp.write(file_bytes)
            tmp_path = Path(tmp.name)

        if mode == "gold":
            df, report = inspect_gold_standard_file(tmp_path)
        else:
            df, report = inspect_annotation_file(tmp_path)
        return {"ok": True, "df": df, "report": report, "error": None}
    except Exception as exc:
        return {"ok": False, "df": None, "report": None, "error": str(exc)}
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass


def _evaluate_uploaded_csv(file_bytes: bytes, mode: str) -> dict[str, Any]:
    """Chạy đánh giá NLP thực tế từ scripts/eval_reviews_nlp.py bằng tempfile an toàn."""
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp:
            tmp.write(file_bytes)
            tmp_path = Path(tmp.name)

        if mode == "gold":
            return evaluate_ground_truth(gold_standard_path=tmp_path)
        return evaluate_ground_truth(csv_path=tmp_path)
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass


def _build_template_csv() -> bytes:
    """Sinh file mẫu cấu trúc 6 cột chuẩn của dự án."""
    sample_df = pd.DataFrame(
        [
            {
                "review_id": "VD_01",
                "review_text": "Phòng chiếu sạch sẽ, âm thanh ổn nhưng chờ lấy bắp hơi lâu.",
                "human_sentiment": "NEUTRAL",
                "human_topics": "Phòng chiếu & Âm thanh;Hàng chờ & Bắp nước",
                "annotator_id": "ANN_01",
                "annotation_status": "DONE",
            },
            {
                "review_id": "VD_02",
                "review_text": "Nhân viên thân thiện, nhiệt tình, rất hài lòng.",
                "human_sentiment": "POSITIVE",
                "human_topics": "Thái độ phục vụ",
                "annotator_id": "ANN_01",
                "annotation_status": "DONE",
            },
        ]
    )
    return dataframe_to_safe_csv(sample_df)


def _build_summary_export_csv(result: dict[str, Any], filename: str) -> bytes:
    """Xuất tóm tắt các chỉ số đánh giá ra CSV an toàn."""
    sent = result.get("sentiment", {})
    topics = result.get("topics", {})
    rows = [
        ("source_file", filename),
        ("status", result.get("status", "")),
        ("is_official_result", str(result.get("is_official_result", False))),
        ("model_version", DEFAULT_MODEL_VERSION),
        ("n_total", str(result.get("n_total", 0))),
        ("n_annotated", str(result.get("n_annotated", 0))),
        ("sentiment_accuracy", str(sent.get("accuracy", ""))),
        ("sentiment_macro_f1", str(sent.get("macro_f1", ""))),
        ("sentiment_weighted_f1", str(sent.get("weighted_f1", ""))),
        ("topic_micro_f1", str(topics.get("micro_f1", ""))),
        ("topic_macro_f1", str(topics.get("macro_f1", ""))),
    ]
    export_df = pd.DataFrame(rows, columns=["metric", "value"])
    return dataframe_to_safe_csv(export_df)


# ---------------------------------------------------------------------------
# 3. HEADER & THANH BỐI CẢNH KHOA HỌC
# ---------------------------------------------------------------------------
page_header(
    module_name="Đánh giá mô hình NLP",
    title="Đánh giá mô hình NLP",
    subtitle="Theo dõi chất lượng phân tích cảm xúc và phân loại chủ đề từ đánh giá khách hàng (chỉ văn bản, không dùng rating).",
    eyebrow="KIỂM ĐỊNH & CHẤT LƯỢNG MÔ HÌNH",
    user=user,
)

eval_result: dict[str, Any] | None = st.session_state.get("nlp_eval_result")
eval_filename: str = st.session_state.get("nlp_eval_filename", "")
eval_timestamp: str = st.session_state.get("nlp_eval_timestamp", "")

# Action bar trên cùng
act_left, act_right = st.columns([3, 1.5])
with act_left:
    if eval_result and eval_result.get("status"):
        status_val = str(eval_result["status"])
        is_official = bool(eval_result.get("is_official_result", False))
        badge_lvl = "success" if is_official else "warning"
        safe_fn = _html.escape(eval_filename)
        fn_part = f" · Tệp: <b>{safe_fn}</b> ({_html.escape(eval_timestamp)})" if eval_filename else ""
        st.markdown(
            f"{badge(status_val, level=badge_lvl)} "
            f"&nbsp;<code>is_official_result = {is_official}</code>"
            + fn_part,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"{badge('CHƯA CÓ KẾT QUẢ ĐÁNH GIÁ', level='secondary')} &nbsp;<code>is_official_result = False</code>",
            unsafe_allow_html=True,
        )

with act_right:
    if eval_result and "sentiment" in eval_result:
        st.download_button(
            label="↓ Xuất tóm tắt CSV",
            data=_build_summary_export_csv(eval_result, eval_filename or "uploaded.csv"),
            file_name=f"nlp_eval_summary_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv",
            use_container_width=True,
        )

# Banner cảnh báo khoa học
if eval_result and eval_result.get("is_official_result"):
    safe_fn = _html.escape(eval_filename)
    notice(
        f"<b>FINAL_EVALUATED · is_official_result = True.</b> Kết quả trên tệp Gold Standard đã được xác nhận ({safe_fn}). "
        "Lưu ý: tệp tải lên qua UI không tự xác minh quy trình gán nhãn độc lập bên ngoài.",
        type="success",
    )
elif eval_result and eval_result.get("status") == STATUS_PRELIMINARY:
    notice(
        "<b>Đánh giá sơ bộ (PRELIMINARY_EVALUATION · is_official_result = False):</b> "
        "Dựa trên nhãn tham chiếu của một người gán nhãn (ví dụ ANN_01) hoặc chưa qua xác nhận Gold Standard hai người. "
        "Không công bố như kết quả chính thức.",
        type="warning",
    )
else:
    notice(
        "<b>Tách biệt khoa học:</b> Trang này đánh giá <code>sentiment_from_text</code> và <code>extract_topics</code> "
        "chỉ trên văn bản đánh giá (không dùng số sao hay <code>sentiment_final</code> vận hành). "
        "Hãy tải lên tệp CSV gán nhãn ở tab <b>Dữ liệu &amp; đánh giá</b>.",
        type="info",
    )

# Thanh phạm vi (Nguồn dữ liệu + Phạm vi rạp + Mô hình thực tế)
with st.container(border=True):
    sc1, sc2, sc3 = st.columns([1.4, 1, 1])
    with sc1:
        if eval_filename:
            scope_display = "Chưa xác minh (schema 6 cột không có cinema_key)"
            src_display = f"Tệp tải lên: {_html.escape(eval_filename)}"
        else:
            scope_display = "Chưa tải dữ liệu (phạm vi nghiên cứu ghi nhận: CN01)"
            src_display = "Chưa có tệp trong phiên"
        st.markdown(
            f"<div style='padding-top:6px;'><span style='font-size:12px; color:#64748B;'>Phạm vi rạp &amp; Nguồn dữ liệu</span><br>"
            f"<b style='color:#0F172A;'>{scope_display}</b><br>"
            f"<span style='font-size:12px; color:#475569;'>{src_display}</span></div>",
            unsafe_allow_html=True,
        )
    with sc2:
        uts_text = "underthesea đang bật" if is_underthesea_active() else "fallback từ điển"
        st.markdown(
            f"<div style='padding-top:6px;'><span style='font-size:12px; color:#64748B;'>Mô hình runtime</span><br>"
            f"<code>{DEFAULT_MODEL_VERSION}</code> <span style='font-size:12px; color:#475569;'>({uts_text})</span></div>",
            unsafe_allow_html=True,
        )
    with sc3:
        st.markdown(
            "<div style='padding-top:6px;'><span style='font-size:12px; color:#64748B;'>Phạm vi đánh giá</span><br>"
            "<b style='color:#0F172A;'>NLP chỉ văn bản (Text-only)</b><br>"
            "<span style='font-size:12px; color:#475569;'>CN01 ghi nhận · CN02/CN03: NO DATA</span></div>",
            unsafe_allow_html=True,
        )

has_metrics = bool(eval_result and "sentiment" in eval_result and "topics" in eval_result)

# ---------------------------------------------------------------------------
# 4. 6 TABS NGHIỆP VỤ CHÍNH (FIGMA MAKE)
# ---------------------------------------------------------------------------
n_errors = (
    eval_result.get("error_analysis", {}).get("total_sentiment_errors", 0)
    if has_metrics and eval_result
    else 0
)
err_tab_label = f"Phân tích lỗi ({n_errors})" if has_metrics else "Phân tích lỗi"

tab_overview, tab_sentiment, tab_topics, tab_errors, tab_upload, tab_method = st.tabs(
    [
        "Tổng quan",
        "Đánh giá cảm xúc",
        "Phân loại chủ đề",
        err_tab_label,
        "Dữ liệu & đánh giá",
        "Phương pháp",
    ]
)

def _render_no_eval_empty_state() -> None:
    empty_state(
        "Chưa có kết quả đánh giá hợp lệ trong phiên làm việc. "
        "Vui lòng mở tab 'Dữ liệu & đánh giá', tải lên tệp CSV gán nhãn (ví dụ ANN_01) và nhấn 'Chạy đánh giá NLP'.",
        icon="🧪",
    )

# ---- TAB 1: TỔNG QUAN ----
with tab_overview:
    if not has_metrics:
        _render_no_eval_empty_state()
    else:
        assert eval_result is not None
        qr = eval_result.get("quality_report", {})
        sent = eval_result["sentiment"]
        topics = eval_result["topics"]
        row_preds: list[dict[str, Any]] = eval_result.get("row_predictions", [])
        n_correct = sum(1 for r in row_preds if r.get("is_correct"))
        n_eval = len(row_preds) or int(eval_result.get("n_annotated", 0))
        qr2 = eval_result.get("annotator2_quality_report") or {}
        raw_ann_ids = (
            list(qr.get("annotator_ids") or [])
            + list(qr2.get("annotator_ids") or [])
        )
        if not raw_ann_ids:
            raw_ann_ids = list(
                eval_result.get("adjudicator_ids")
                or qr.get("adjudicator_ids")
                or []
            )
        dedup_ann_ids = list(dict.fromkeys(str(x) for x in raw_ann_ids if x))
        annotators = ", ".join(dedup_ann_ids) if dedup_ann_ids else "N/A"

        summary_line(
            [
                ("Tổng số dòng", f"{eval_result.get('n_total', 0):,}"),
                ("Hợp lệ (DONE)", f"{eval_result.get('n_annotated', 0):,}"),
                ("Chờ gán nhãn (PENDING)", f"{qr.get('n_pending', 0):,}"),
                ("Người gán nhãn", annotators),
                ("Trạng thái", eval_result.get("status", "")),
            ]
        )

        k1, k2, k3, k4, k5, k6 = st.columns(6)
        with k1:
            kpi_card("Độ chính xác cảm xúc", f"{sent['accuracy'] * 100:.2f}%", delta_text="Sentiment Accuracy", icon="◎")
        with k2:
            kpi_card("F1 vĩ mô cảm xúc", f"{sent['macro_f1']:.4f}", delta_text="Sentiment Macro-F1", icon="◈")
        with k3:
            kpi_card("F1 có trọng số", f"{sent['weighted_f1']:.4f}", delta_text="Weighted-F1", icon="▥")
        with k4:
            kpi_card("F1 vi mô chủ đề", f"{topics['micro_f1']:.4f}", delta_text="Topic Micro-F1", icon="⌘")
        with k5:
            kpi_card("F1 vĩ mô chủ đề", f"{topics['macro_f1']:.4f}", delta_text="Topic Macro-F1", icon="▤")
        with k6:
            kpi_card("Dự đoán chính xác", f"{n_correct} / {n_eval}", delta_text="Đúng nhãn cảm xúc", icon="✓")

        c_left, c_mid, c_right = st.columns([1.3, 1.1, 0.9])
        with c_left:
            with st.container(border=True):
                panel_header("Hiệu suất phân tích cảm xúc", "Precision, Recall, F1 theo từng nhãn")
                per_cls = sent["per_class"]
                fig_s = plot_per_class_metrics(
                    labels=SENTIMENT_LABELS,
                    precision=[per_cls[lbl]["precision"] for lbl in SENTIMENT_LABELS],
                    recall=[per_cls[lbl]["recall"] for lbl in SENTIMENT_LABELS],
                    f1=[per_cls[lbl]["f1"] for lbl in SENTIMENT_LABELS],
                    height=310,
                )
                st.plotly_chart(fig_s, use_container_width=True)

        with c_mid:
            with st.container(border=True):
                panel_header("Hiệu suất phân loại chủ đề", "F1-score · Phân loại đa nhãn")
                per_lbl = topics["per_label"]
                sorted_topics = sorted(ALL_TOPICS, key=lambda t: per_lbl[t]["f1"], reverse=True)
                fig_t = plot_horizontal_bars(
                    labels=sorted_topics,
                    values=[per_lbl[t]["f1"] for t in sorted_topics],
                    height=310,
                    x_title="F1-score",
                )
                st.plotly_chart(fig_t, use_container_width=True)

        with c_right:
            with st.container(border=True):
                panel_header("Phân bố nhãn tham chiếu", f"{n_eval} đánh giá hợp lệ")
                per_cls = sent["per_class"]
                counts_vi = {
                    "Tích cực": per_cls["POSITIVE"]["support"],
                    "Trung tính": per_cls["NEUTRAL"]["support"],
                    "Tiêu cực": per_cls["NEGATIVE"]["support"],
                }
                fig_d = plot_sentiment_donut(counts_vi, title="", height=310)
                st.plotly_chart(fig_d, use_container_width=True)

        # Điểm nhấn chẩn đoán động theo kết quả thực tế
        weakest_lbl = min(SENTIMENT_LABELS, key=lambda lbl: sent["per_class"][lbl]["f1"])
        weakest_f1 = sent["per_class"][weakest_lbl]["f1"]
        weakest_sup = sent["per_class"][weakest_lbl]["support"]
        notice(
            f"<b>Nhóm cần cải thiện: {weakest_lbl}</b> — F1-score đạt <b>{weakest_f1:.4f}</b> "
            f"(trên {weakest_sup} mẫu tham chiếu). Chuyển sang tab <b>Phân tích lỗi</b> để kiểm tra từng bản ghi.",
            type="info",
        )

# ---- TAB 2: ĐÁNH GIÁ CẢM XÚC ----
with tab_sentiment:
    if not has_metrics:
        _render_no_eval_empty_state()
    else:
        assert eval_result is not None
        sent = eval_result["sentiment"]
        col_cm, col_perf = st.columns([1.05, 1.0])

        with col_cm:
            with st.container(border=True):
                panel_header("Ma trận nhầm lẫn (Confusion Matrix)", "Hàng: nhãn thực tế · Cột: nhãn dự đoán")
                normalize_cm = st.toggle("Hiển thị tỷ lệ (%) theo nhãn thực tế", value=False, key="nlp_cm_pct")
                fig_cm = plot_confusion_matrix(
                    cm=sent["confusion_matrix"],
                    labels=sent["labels"],
                    normalize_rows=normalize_cm,
                    height=340,
                )
                st.plotly_chart(fig_cm, use_container_width=True)

        with col_perf:
            with st.container(border=True):
                panel_header("Hiệu suất theo từng nhãn", "Precision, Recall, F1-score và Support")
                per_cls = sent["per_class"]
                fig_cls = plot_per_class_metrics(
                    labels=SENTIMENT_LABELS,
                    precision=[per_cls[lbl]["precision"] for lbl in SENTIMENT_LABELS],
                    recall=[per_cls[lbl]["recall"] for lbl in SENTIMENT_LABELS],
                    f1=[per_cls[lbl]["f1"] for lbl in SENTIMENT_LABELS],
                    height=260,
                )
                st.plotly_chart(fig_cls, use_container_width=True)

                cls_df = pd.DataFrame(
                    [
                        {
                            "Nhãn": lbl,
                            "Precision": per_cls[lbl]["precision"],
                            "Recall": per_cls[lbl]["recall"],
                            "F1-score": per_cls[lbl]["f1"],
                            "Support": per_cls[lbl]["support"],
                            "Tỷ lệ (%)": per_cls[lbl]["coverage_pct"],
                        }
                        for lbl in SENTIMENT_LABELS
                    ]
                )
                st.dataframe(cls_df, use_container_width=True, hide_index=True)

# ---- TAB 3: PHÂN LOẠI CHỦ ĐỀ ----
with tab_topics:
    if not has_metrics:
        _render_no_eval_empty_state()
    else:
        assert eval_result is not None
        topics = eval_result["topics"]
        per_lbl = topics["per_label"]

        tc1, tc2, tc3 = st.columns(3)
        with tc1:
            kpi_card("Topic Micro-F1", f"{topics['micro_f1']:.4f}", delta_text="Tổng hợp toàn bộ nhãn", icon="⌘")
        with tc2:
            kpi_card("Topic Macro-F1", f"{topics['macro_f1']:.4f}", delta_text="Trung bình đều 6 chủ đề", icon="▤")
        with tc3:
            kpi_card("Số chủ đề hỗ trợ", str(len(ALL_TOPICS)), delta_text="Phân loại đa nhãn", icon="🏷️")

        col_tb1, col_tb2 = st.columns([1, 1.2])
        with col_tb1:
            with st.container(border=True):
                panel_header("F1-score theo chủ đề", "Tính trực tiếp từ extract_topics()")
                sorted_topics = sorted(ALL_TOPICS, key=lambda t: per_lbl[t]["f1"], reverse=True)
                fig_t2 = plot_horizontal_bars(
                    labels=sorted_topics,
                    values=[per_lbl[t]["f1"] for t in sorted_topics],
                    height=340,
                    x_title="F1-score",
                )
                st.plotly_chart(fig_t2, use_container_width=True)

        with col_tb2:
            with st.container(border=True):
                panel_header("Bảng chỉ số chi tiết đa nhãn", "Precision, Recall, F1 và Support theo từng chủ đề")
                topic_df = pd.DataFrame(
                    [
                        {
                            "Chủ đề": t,
                            "Precision": per_lbl[t]["precision"],
                            "Recall": per_lbl[t]["recall"],
                            "F1-score": per_lbl[t]["f1"],
                            "Support": per_lbl[t]["support"],
                            "Độ phủ (%)": per_lbl[t]["coverage_pct"],
                        }
                        for t in ALL_TOPICS
                    ]
                ).sort_values("F1-score", ascending=False)
                st.dataframe(topic_df, use_container_width=True, hide_index=True)

        notice(
            "Đây là bài toán <b>phân loại đa nhãn</b>: một đánh giá có thể mang nhiều chủ đề, "
            "do đó tổng Support các chủ đề có thể lớn hơn số lượng đánh giá.",
            type="info",
        )

# ---- TAB 4: PHÂN TÍCH LỖI (ROW-LEVEL EXPLORER) ----
with tab_errors:
    if not has_metrics:
        _render_no_eval_empty_state()
    else:
        assert eval_result is not None
        row_preds = eval_result.get("row_predictions", [])
        err_summary = eval_result.get("error_analysis", {})
        n_total_eval = len(row_preds)
        n_err = int(err_summary.get("total_sentiment_errors", 0))
        n_ok = n_total_eval - n_err

        summary_line(
            [
                ("Đánh giá hợp lệ", f"{n_total_eval:,}"),
                ("Dự đoán đúng", f"{n_ok:,}"),
                ("Dự đoán sai", f"{n_err:,}"),
                ("Phủ định (trong lỗi)", f"{err_summary.get('negation_errors', 0):,}"),
                ("Văn bản ngắn <15", f"{err_summary.get('short_text_errors_lt15', 0):,}"),
                ("Không dấu TV", f"{err_summary.get('non_viet_accent_errors', 0):,}"),
                ("Nhiều chủ đề", f"{err_summary.get('multi_topic_errors', 0):,}"),
            ]
        )

        with st.container(border=True):
            panel_header("Bộ lọc trình khám phá dự đoán", "Hỗ trợ lọc cả dự đoán sai và dự đoán đúng")
            f1, f2, f3 = st.columns(3)
            with f1:
                search_query = st.text_input("Tìm nội dung đánh giá", placeholder="Nhập từ khóa hoặc review_id...", key="nlp_err_q")
                filter_actual = st.selectbox("Nhãn thực tế", ["Tất cả"] + SENTIMENT_LABELS, key="nlp_err_actual")
            with f2:
                filter_pred = st.selectbox("Nhãn dự đoán", ["Tất cả"] + SENTIMENT_LABELS, key="nlp_err_pred")
                filter_outcome = st.selectbox(
                    "Kết quả dự đoán",
                    ["Sai (Incorrect)", "Tất cả", "Đúng (Correct)"],
                    index=0,
                    key="nlp_err_outcome",
                )
            with f3:
                filter_topic = st.selectbox("Chủ đề tham chiếu", ["Tất cả"] + ALL_TOPICS, key="nlp_err_topic")
                filter_flag = st.selectbox("Nhóm heuristic", ["Tất cả"] + HEURISTIC_FILTER_OPTIONS, key="nlp_err_flag")

        # Lọc chính xác từng dòng
        filtered_rows = []
        q_lower = search_query.strip().lower()
        for r in row_preds:
            if q_lower and q_lower not in r["review_text"].lower() and q_lower not in r["review_id"].lower():
                continue
            if filter_actual != "Tất cả" and r["human_sentiment"] != filter_actual:
                continue
            if filter_pred != "Tất cả" and r["pred_sentiment"] != filter_pred:
                continue
            if filter_outcome == "Sai (Incorrect)" and r["is_correct"]:
                continue
            if filter_outcome == "Đúng (Correct)" and not r["is_correct"]:
                continue
            if filter_topic != "Tất cả" and filter_topic not in r["human_topics"]:
                continue
            if filter_flag != "Tất cả" and filter_flag not in r["heuristic_flags"]:
                continue
            filtered_rows.append(r)

        with st.container(border=True):
            h_left, h_right = st.columns([3, 1.2])
            with h_left:
                panel_header(f"Danh sách bản ghi phù hợp ({len(filtered_rows):,} dòng)", "Dữ liệu thực từ tệp đánh giá hiện tại")
            with h_right:
                if filtered_rows:
                    export_err_df = pd.DataFrame(
                        [
                            {
                                "review_id": r["review_id"],
                                "review_text": r["review_text"],
                                "human_sentiment": r["human_sentiment"],
                                "pred_sentiment": r["pred_sentiment"],
                                "ket_qua": "Đúng" if r["is_correct"] else "Sai",
                                "human_topics": "; ".join(r["human_topics"]),
                                "pred_topics": "; ".join(r["pred_topics"]),
                                "heuristic_flags": "; ".join(r["heuristic_flags"]),
                            }
                            for r in filtered_rows
                        ]
                    )
                    st.download_button(
                        label="↓ Xuất danh sách CSV",
                        data=dataframe_to_safe_csv(export_err_df),
                        file_name=f"nlp_predictions_filtered_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                        mime="text/csv",
                        use_container_width=True,
                    )

            if not filtered_rows:
                empty_state("Không có bản ghi nào phù hợp với bộ lọc hiện tại.", icon="🔍")
            else:
                table_df = pd.DataFrame(
                    [
                        {
                            "Review ID": r["review_id"],
                            "Nội dung đánh giá": r["review_text"],
                            "Nhãn thực tế": r["human_sentiment"],
                            "NLP dự đoán": r["pred_sentiment"],
                            "Kết quả": "Đúng" if r["is_correct"] else "Sai",
                            "Chủ đề tham chiếu": "; ".join(r["human_topics"]),
                            "Chủ đề dự đoán": "; ".join(r["pred_topics"]),
                            "Heuristic": "; ".join(r["heuristic_flags"]),
                        }
                        for r in filtered_rows
                    ]
                )
                st.dataframe(table_df, use_container_width=True, hide_index=True)

                # Chi tiết 1 bản ghi (Drawer equivalent)
                selected_rid = st.selectbox(
                    "Xem chi tiết bản ghi theo Review ID",
                    options=[r["review_id"] for r in filtered_rows],
                    key="nlp_detail_rid",
                )
                detail_rec = next((r for r in filtered_rows if r["review_id"] == selected_rid), None)
                if detail_rec:
                    with st.expander(f"Chi tiết đánh giá: {detail_rec['review_id']}", expanded=True):
                        st.caption("Nội dung đánh giá (hiển thị nguyên văn an toàn)")
                        st.text(detail_rec["review_text"])
                        dc1, dc2, dc3 = st.columns(3)
                        with dc1:
                            st.caption("Nhãn tham chiếu (Human)")
                            st.markdown(badge(detail_rec["human_sentiment"], level="secondary"), unsafe_allow_html=True)
                        with dc2:
                            st.caption("Dự đoán NLP (Text-only)")
                            lvl = "success" if detail_rec["is_correct"] else "warning"
                            st.markdown(badge(detail_rec["pred_sentiment"], level=lvl), unsafe_allow_html=True)
                        with dc3:
                            st.caption("Cờ heuristic quan sát")
                            st.text(", ".join(detail_rec["heuristic_flags"]))
                        st.text(f"Chủ đề tham chiếu: {', '.join(detail_rec['human_topics'])}")
                        st.text(f"Chủ đề dự đoán: {', '.join(detail_rec['pred_topics'])}")
                        st.caption(
                            "Lưu ý: Cờ heuristic chỉ là dấu hiệu quan sát, không phải nguyên nhân lỗi đã chứng minh. "
                            "Không thể chỉnh sửa nhãn tham chiếu tại giao diện này."
                        )

# ---- TAB 5: DỮ LIỆU & ĐÁNH GIÁ ----
with tab_upload:
    col_u1, col_u2 = st.columns([1.6, 1])
    with col_u1:
        with st.container(border=True):
            panel_header("1. Chọn chế độ đánh giá", "Trạng thái khoa học phụ thuộc quy trình xác nhận nhãn")
            eval_mode_label = st.radio(
                "Chế độ tệp đầu vào",
                options=[
                    "Một người gán nhãn (PRELIMINARY_EVALUATION)",
                    "Gold Standard đã xác nhận (FINAL_EVALUATED)",
                ],
                index=0,
                key="nlp_eval_mode_radio",
            )
            eval_mode = "gold" if "Gold Standard" in eval_mode_label else "single"
            if eval_mode == "gold":
                notice(
                    "Chế độ Gold Standard yêu cầu tệp có đủ cột phân xử (<code>ann1_*</code>, <code>ann2_*</code>, "
                    "<code>final_*</code>, <code>adjudication_status</code>, <code>gold_standard_status='CONFIRMED'</code>). "
                    "Việc tải lên tệp hợp lệ về cấu trúc không tự xác minh quy trình gán nhãn độc lập bên ngoài.",
                    type="warning",
                )

        with st.container(border=True):
            panel_header(
                "2. Tải tệp nhãn tham chiếu (CSV)",
                "Hỗ trợ UTF-8 / UTF-8 BOM và văn bản nhiều dòng. Không lưu tệp lên máy chủ hay Git.",
            )
            st.download_button(
                label="↓ Tải mẫu cấu trúc CSV chuẩn (6 cột)",
                data=_build_template_csv(),
                file_name="mau_nhan_tham_chieu_6cot.csv",
                mime="text/csv",
            )
            uploaded_file = st.file_uploader(
                "Chọn tệp CSV (ví dụ: review_annotation_ann01.csv)",
                type=["csv"],
                key="nlp_csv_uploader",
            )

        validation_res: dict[str, Any] | None = None
        if uploaded_file is not None:
            file_bytes = uploaded_file.getvalue()
            validation_res = _validate_uploaded_csv(file_bytes, eval_mode)

            with st.container(border=True):
                panel_header("3. Kiểm tra dữ liệu đầu vào", f"Tệp: {uploaded_file.name}")
                if not validation_res["ok"]:
                    notice(f"<b>Tệp không hợp lệ:</b> {_html.escape(str(validation_res['error']))}", type="danger")
                else:
                    rep = validation_res["report"]
                    df_prev: pd.DataFrame = validation_res["df"]
                    has_row_errs = len(rep.get("invalid_rows", [])) > 0
                    st.markdown(
                        badge(
                            "Có dòng lỗi cần sửa" if has_row_errs else "Cấu trúc hợp lệ",
                            level="warning" if has_row_errs else "info",
                        ),
                        unsafe_allow_html=True,
                    )
                    summary_line(
                        [
                            ("Tổng dòng", f"{rep.get('n_total', 0):,}"),
                            ("Hợp lệ (DONE)", f"{rep.get('n_valid_done', 0):,}"),
                            ("Đang chờ (PENDING)", f"{rep.get('n_pending', 0):,}"),
                            ("Thiếu nhãn", f"{rep.get('n_missing_labels', 0):,}"),
                            ("Sai định dạng", f"{rep.get('n_invalid_format', 0):,}"),
                        ]
                    )
                    if has_row_errs:
                        err_df = pd.DataFrame(rep["invalid_rows"])
                        st.dataframe(err_df.head(20), use_container_width=True, hide_index=True)
                    preview_cols = [c for c in df_prev.columns if not c.endswith("_list") and c != "is_valid_done"]
                    st.dataframe(df_prev[preview_cols].head(10), use_container_width=True, hide_index=True)

    with col_u2:
        with st.container(border=True):
            panel_header("4. Chạy đánh giá NLP", "Sử dụng trực tiếp scripts/eval_reviews_nlp.py")
            st.caption(
                "Hệ thống chạy sentiment_from_text() và extract_topics() trên các dòng DONE hợp lệ. "
                "Tệp chỉ được xử lý tạm trong phiên hiện tại."
            )
            can_run = (
                uploaded_file is not None
                and validation_res is not None
                and validation_res["ok"]
                and len(validation_res["report"].get("invalid_rows", [])) == 0
                and validation_res["report"].get("n_valid_done", 0) > 0
            )
            if st.button("Chạy đánh giá NLP", type="primary", disabled=not can_run, use_container_width=True):
                with st.spinner("Đang chạy đánh giá mô hình NLP..."):
                    res = _evaluate_uploaded_csv(uploaded_file.getvalue(), eval_mode)
                    st.session_state["nlp_eval_result"] = res
                    st.session_state["nlp_eval_filename"] = uploaded_file.name
                    st.session_state["nlp_eval_timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                st.success("Đã hoàn tất đánh giá NLP! Chuyển sang các tab Tổng quan / Cảm xúc / Chủ đề / Lỗi để xem.")
                st.rerun()

        if eval_result and "sentiment" in eval_result:
            with st.container(border=True):
                panel_header("5. Xuất báo cáo đánh giá", "JSON đầy đủ hoặc CSV tóm tắt")
                json_bytes = json.dumps(
                    {k: v for k, v in eval_result.items() if k != "row_predictions"},
                    ensure_ascii=False,
                    indent=2,
                ).encode("utf-8")
                st.download_button(
                    label="↓ Tải báo cáo JSON",
                    data=json_bytes,
                    file_name=f"nlp_eval_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                    mime="application/json",
                    use_container_width=True,
                )

# ---- TAB 6: PHƯƠNG PHÁP ----
with tab_method:
    m1, m2 = st.columns(2)
    with m1:
        with st.container(border=True):
            panel_header("Trạng thái đánh giá hiện tại", "Quy tắc công bố khoa học")
            cur_status = eval_result.get("status", STATUS_NOT_YET_EVALUABLE) if eval_result else STATUS_NOT_YET_EVALUABLE
            cur_official = bool(eval_result.get("is_official_result", False)) if eval_result else False
            st.markdown(
                f"{badge(str(cur_status), level='success' if cur_official else 'warning')} "
                f"&nbsp;<code>is_official_result = {cur_official}</code>",
                unsafe_allow_html=True,
            )
            st.markdown(
                "- Một người gán nhãn (ví dụ `ANN_01`) luôn giữ trạng thái `PRELIMINARY_EVALUATION`.\n"
                "- Chỉ đánh giá trên `review_text` (`sentiment_from_text` & `extract_topics`).\n"
                "- Không sử dụng điểm sao (`rating`) hay `sentiment_final` để suy ra nhãn khoa học.\n"
                "- `FINAL_EVALUATED` chỉ hợp lệ khi có Gold Standard xác nhận đầy đủ."
            )

        with st.container(border=True):
            panel_header("Chi tiết mô hình runtime", "Cấu hình đang chạy thực tế")
            st.markdown(
                f"- **Phiên bản mô hình:** `{DEFAULT_MODEL_VERSION}`\n"
                f"- **underthesea:** `{'Đang hoạt động' if is_underthesea_active() else 'Không có (dùng từ điển)'}`\n"
                "- **Phân tích cảm xúc:** Từ điển tiếng Việt + quy tắc phủ định/intensifier + underthesea\n"
                "- **Phân loại chủ đề:** Đa nhãn dựa trên từ khóa (6 chủ đề)"
            )

    with m2:
        with st.container(border=True):
            panel_header("Phạm vi dữ liệu đánh giá", "Bảo toàn quy tắc độ phủ")
            cov_df = pd.DataFrame(
                [
                    {"Chi nhánh": "CGV Landmark 81 (CN01)", "Trạng thái": "Có nguồn đánh giá văn bản"},
                    {"Chi nhánh": "CGV Vincom Đồng Khởi (CN02)", "Trạng thái": "NO DATA"},
                    {"Chi nhánh": "CGV Pearl Plaza (CN03)", "Trạng thái": "NO DATA"},
                ]
            )
            st.dataframe(cov_df, use_container_width=True, hide_index=True)

        with st.container(border=True):
            panel_header("Giới hạn khoa học", "Những điểm cần lưu ý khi diễn giải")
            st.markdown(
                "- Nếu mới chỉ có 1 người gán nhãn (`ANN_01`), chưa có chỉ số đồng thuận Cohen's Kappa.\n"
                "- Tập dữ liệu mẫu hiện tại chỉ thuộc một cụm rạp (`CN01`), chưa chứng minh khả năng khái quát liên rạp.\n"
                "- Văn bản đánh giá thực tế có thể không dấu hoặc pha trộn ngoại ngữ.\n"
                "- Các cờ heuristic trong trình khám phá lỗi chỉ là dấu hiệu quan sát, không phải nguyên nhân đã chứng minh."
            )

    st.markdown("---")
    with st.container(border=True):
        panel_header(
            "Đối chiếu có kiểm soát ANN_01 vs ANN_02",
            "Kiểm định nguồn gốc (Provenance) và danh sách 99 trường hợp cần rà soát thủ công",
        )
        ann1_path = ROOT / "data" / "review_annotation_ann01.csv"
        ann2_path = ROOT / "data" / "review_annotation_ann02.csv"
        if ann1_path.exists() and ann2_path.exists():
            cmp_res = compare_ann01_ann02_controlled(ann1_path, ann2_path, provenance_verified=False)
            desc = cmp_res["descriptive_agreement"]
            st.markdown(
                f"{badge(cmp_res['provenance_status'], level='warning')} &nbsp; "
                f"<code>can_promote_to_official_gold_standard = {cmp_res['can_promote_to_official_gold_standard']}</code>",
                unsafe_allow_html=True,
            )
            notice(
                "<strong>Cảnh báo toàn vẹn khoa học:</strong> Tài liệu hướng dẫn của <code>ANN_02</code> ghi nhận "
                "<em>\"AI hỗ trợ gán nhãn; không phải bộ nhãn độc lập do người thực hiện\"</em>. "
                "Do đó, không tự tạo Gold Standard và không công bố Cohen's Kappa liên người gán nhãn cho đến khi có xác minh độc lập.",
                type="warning",
            )
            c_m1, c_m2, c_m3, c_m4 = st.columns(4)
            c_m1.metric("Khớp ID & Văn bản", f"{cmp_res['n_aligned']}/165")
            c_m2.metric("Trùng Sentiment (mô tả)", f"{desc['sentiment_agree']}/165")
            c_m3.metric("Trùng Bộ chủ đề (mô tả)", f"{desc['topic_set_agree']}/165")
            c_m4.metric("Ca bất đồng cần rà soát", f"{desc['distinct_disagreement_cases']}")

            if cmp_res["cinema_source_flags"]:
                for fl in cmp_res["cinema_source_flags"]:
                    st.warning(
                        f"🚩 **Cờ nguồn rạp (STT {fl['stt']}):** `{fl['review_id']}` — {fl['flag_reason']}"
                    )

            dis_df = cmp_res["disagreements_df"]
            if not dis_df.empty:
                with st.expander(f"Xem {len(dis_df)} trường hợp bất đồng cần rà soát", expanded=False):
                    st.dataframe(dis_df.head(50), use_container_width=True, hide_index=True)
                    dis_csv = dataframe_to_safe_csv(dis_df)
                    st.download_button(
                        "↓ Tải danh sách 99 ca bất đồng (CSV an toàn)",
                        data=dis_csv,
                        file_name="ann01_ann02_disagreements_for_review.csv",
                        mime="text/csv",
                        key="dl_ann02_disagreements",
                    )
        else:
            st.info("Chưa tìm thấy đồng thời `data/review_annotation_ann01.csv` và `data/review_annotation_ann02.csv`.")
