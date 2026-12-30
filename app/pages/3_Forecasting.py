"""
app/pages/3_Forecasting.py
---------------------------
Dự báo lượng khách (Manager-First UX).

Chỉ MANAGER truy cập.
Giữ nguyên các lớp bảo vệ khoa học: không trình bày forecast quá hạn là dự báo tương lai,
không ẩn lỗi nguồn/hết hạn sau tooltip, tách biệt kiểm định kỹ thuật trong mục thu gọn.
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

from app.ui.theme import setup_page, COLOR_PRIMARY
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
from app.ui.format import format_date
from app.data_access import (
    CINEMA_MAP,
    analyze_forecast_status,
    load_data_date_range,
    load_expected_cinemas,
    load_forecast_model_metrics,
    load_forecast_results,
    load_historical_tickets,
    prepare_backtest_comparison,
)

# ---------------------------------------------------------------------------
setup_page("Dự báo lượng khách — Cinema Analytics", "📈")

# ---------------------------------------------------------------------------
check_permission(required_role="MANAGER", auto_stop=True)
user = get_current_user()

from app.main import render_sidebar_navigation  # type: ignore
render_sidebar_navigation(user)

# ---------------------------------------------------------------------------
page_header(
    module_name="Dự báo lượng khách",
    title="Dự báo lượng khách",
    subtitle="Theo dõi lượng vé dự kiến trong 14 ngày tới và kiểm tra tính cập nhật của dữ liệu dự báo.",
    eyebrow="QUẢN LÝ RẠP PHIM / DỰ BÁO",
    user=user,
)

# ---------------------------------------------------------------------------
# HELPER VẼ BIỂU ĐỒ
# ---------------------------------------------------------------------------
def _plot_forecast(df: pd.DataFrame, label: str = "Dự báo", technical: bool = False) -> None:
    if df.empty:
        empty_state("Không có dữ liệu để hiển thị.")
        return

    grain_cols = [
        c for c in ["target_date", "cinema_key", "time_slot", "model_name", "is_test", "metric_type"]
        if c in df.columns
    ]
    if grain_cols and df.duplicated(subset=grain_cols).any():
        st.error("❌ Phát hiện dữ liệu dự báo bị trùng lặp. Không thể tổng hợp để vẽ biểu đồ.")
        return

    group_cols = [c for c in ["cinema_key", "model_name"] if c in df.columns]
    groups = df.groupby(group_cols) if group_cols else [(None, df)]

    for _, grp in groups:
        cname = grp["cinema_name"].iloc[0] if "cinema_name" in grp.columns else "Tất cả rạp"
        mname = grp["model_name"].iloc[0] if "model_name" in grp.columns else "model"
        daily_grp = (
            grp.groupby("target_date", as_index=False)
            .agg(
                yhat=("yhat", "sum"),
                yhat_lower=("yhat_lower", "sum"),
                yhat_upper=("yhat_upper", "sum"),
            )
            .sort_values("target_date")
        )
        fig = go.Figure()

        if "yhat_lower" in daily_grp.columns and "yhat_upper" in daily_grp.columns:
            x_band = list(daily_grp["target_date"]) + list(reversed(daily_grp["target_date"].tolist()))
            y_band = list(daily_grp["yhat_upper"]) + list(reversed(daily_grp["yhat_lower"].tolist()))
            fig.add_trace(go.Scatter(
                x=x_band, y=y_band,
                fill="toself", fillcolor="rgba(59,130,246,0.15)",
                line=dict(color="rgba(0,0,0,0)"),
                name="Khoảng dao động ước lượng",
                hoverinfo="skip",
            ))

        trace_name = f"Dự báo ({mname}) — {cname}" if technical else f"Dự báo — {cname}"
        chart_title = f"{label} — {cname} ({mname})" if technical else f"{label} — {cname}"
        fig.add_trace(go.Scatter(
            x=daily_grp["target_date"], y=daily_grp["yhat"],
            name=trace_name, mode="lines+markers",
            line=dict(color=COLOR_PRIMARY),
            hovertemplate="%{x|%d/%m/%Y}<br>Ước tính: %{y:.0f} vé<extra></extra>",
        ))

        apply_chart_theme(fig, title=chart_title, height=340, x_title="Ngày", y_title="Số vé ước tính")
        st.plotly_chart(fig, use_container_width=True)

    if technical:
        display_cols = [c for c in [
            "target_date", "cinema_name", "time_slot", "model_name",
            "metric_type", "is_test", "yhat", "yhat_lower", "yhat_upper", "trained_date"
        ] if c in df.columns]
        data_table(df[display_cols].head(200), download_name=f"forecast_{label}.csv",
                   key=f"fc_tbl_{label[:10]}")


# ---------------------------------------------------------------------------
# BỘ LỌC RẠP
# ---------------------------------------------------------------------------
with st.container(border=True):
    col_f1, _ = st.columns([2, 2])
    with col_f1:
        cinema_opts = ["Tất cả cụm rạp"] + list(CINEMA_MAP.values())
        cinema_sel = st.selectbox("Chọn cụm rạp:", cinema_opts, key="fc_cinema")
        fc_cinema_key = None
        if cinema_sel != "Tất cả cụm rạp":
            fc_cinema_key = next((k for k, v in CINEMA_MAP.items() if v == cinema_sel), None)

# ---------------------------------------------------------------------------
# LOAD DỮ LIỆU
# ---------------------------------------------------------------------------
with st.spinner("Đang tải dữ liệu dự báo..."):
    fc_df = load_forecast_results(fc_cinema_key)
    metrics_df = load_forecast_model_metrics()
    min_dt, max_dt = load_data_date_range()
    expected_cinemas = load_expected_cinemas() if fc_cinema_key is None else None

if fc_df.attrs.get("db_error"):
    st.error("❌ Không thể tải dữ liệu dự báo từ cơ sở dữ liệu.")
    st.stop()

today_ref = date.today()
fc_meta = analyze_forecast_status(
    fc_df,
    reference_date=today_ref,
    last_observed_date=max_dt,
    horizon_days=14,
    expected_cinemas=expected_cinemas,
    selected_cinema_key=fc_cinema_key,
)
fc_status = fc_meta["status"]
future_days_count = fc_meta["future_unique_days"]
obs_display = format_date(fc_meta["last_observed_date"]) if fc_meta["last_observed_date"] else "Chưa có"

# ---------------------------------------------------------------------------
# CẢNH BÁO HIỆU LỰC DỰ BÁO (KHÔNG ẨN SAU TOOLTIP)
# ---------------------------------------------------------------------------
STATUS_MANAGER_LABELS = {
    "VALID": "Sẵn sàng sử dụng",
    "PARTIAL": "Thiếu một số ngày/rạp",
    "EXPIRED": "Đã hết hạn",
    "NO_DATA": "Chưa có dữ liệu",
    "NO_FUTURE_FORECAST": "Chưa có dự báo mới",
    "OUT_OF_HORIZON": "Ngoài khung 14 ngày tới",
    "NO_VALID_HORIZON": "Không có ngày hợp lệ",
    "STALE_SOURCE": "Dữ liệu bán vé đã cũ",
    "SOURCE_UNVERIFIED": "Chưa xác minh dữ liệu nguồn",
}

if fc_status == "VALID":
    notice(
        f"✅ <strong>Dự báo sẵn sàng sử dụng:</strong> Đã có đủ dự báo cho {future_days_count}/14 ngày tới "
        f"({format_date(today_ref)} → {format_date(fc_meta['horizon_end'])}).",
        type="success",
    )
elif fc_status == "EXPIRED":
    notice(
        f"⚠️ <strong>Dự báo đã hết hạn:</strong> Dữ liệu dự báo hiện có chỉ áp dụng đến ngày "
        f"<strong>{format_date(fc_meta['future_max_date']) if fc_meta['future_max_date'] else 'N/A'}</strong> "
        f"(đã qua so với hôm nay {format_date(today_ref)}). Không dùng số liệu cũ này để sắp xếp lịch chiếu sắp tới.",
        type="danger",
    )
elif fc_status in ("STALE_SOURCE", "SOURCE_UNVERIFIED", "OUT_OF_HORIZON", "NO_VALID_HORIZON", "NO_FUTURE_FORECAST", "NO_DATA"):
    notice(
        f"⚠️ <strong>Chưa có dự báo hợp lệ cho 14 ngày tới:</strong> "
        f"{_html.escape(STATUS_MANAGER_LABELS.get(fc_status, fc_status))}. "
        f"Dữ liệu bán vé gần nhất ghi nhận đến ngày <strong>{_html.escape(str(obs_display))}</strong>.",
        type="danger",
    )
elif fc_status == "PARTIAL":
    notice(
        f"⚠️ <strong>Dự báo chưa đầy đủ:</strong> Mới có {future_days_count}/14 ngày tới cho toàn bộ phạm vi rạp đang chọn.",
        type="warning",
    )

# ---------------------------------------------------------------------------
# CHỈ SỐ CHÍNH (4 THẺ KPI)
# ---------------------------------------------------------------------------
col_h, col_t = st.columns([4, 1])
with col_h:
    section_header("Tình trạng dự báo", icon="🎯")
with col_t:
    info_popover(
        label="Giải thích dự báo",
        meaning="Ước lượng số vé bán mỗi ngày cho 14 ngày tiếp theo dựa trên lịch sử bán vé và yếu tố cuối tuần/ngày lễ.",
        formula="Chỉ công nhận là hợp lệ khi dữ liệu bán vé gốc còn mới và đủ cả 14 ngày tới.",
        source="Lịch sử giao dịch bán vé của các cụm rạp.",
        limitation="Khoảng dao động hiển thị trên biểu đồ là ước lượng tham khảo, không phải cam kết chắc chắn.",
    )

c1, c2, c3, c4 = st.columns(4)
with c1:
    kpi_card(title="Trạng thái dự báo", value=STATUS_MANAGER_LABELS.get(fc_status, fc_status), icon="⌁")
with c2:
    kpi_card(title="Ngày dự báo có sẵn", value=future_days_count, unit="ngày", icon="🎯")
with c3:
    kpi_card(
        title="Mốc dự báo xa nhất",
        value=format_date(fc_meta["future_max_date"]) if fc_meta["future_max_date"] else "Chưa có",
        icon="📅",
    )
with c4:
    kpi_card(title="Dữ liệu bán vé gần nhất", value=obs_display, icon="🕒")

# ---------------------------------------------------------------------------
# BIỂU ĐỒ CHÍNH
# ---------------------------------------------------------------------------
# Ưu tiên hiển thị dự báo lượt khách hằng ngày ('admissions') nếu có dữ liệu vận hành mới
admissions_fc = fc_df[fc_df["metric_type"] == "admissions"] if (not fc_df.empty and "metric_type" in fc_df.columns) else pd.DataFrame()
if fc_meta["is_operational_ready"] and not fc_df.empty:
    section_header("Dự báo lượng khách 14 ngày tới", icon="📈")
    target_df = admissions_fc if not admissions_fc.empty else fc_df
    used_models = ", ".join(sorted(target_df["model_name"].dropna().unique().tolist())) if "model_name" in target_df.columns else "N/A"
    if not admissions_fc.empty:
        notice(
            f"<strong>Nguồn dữ liệu:</strong> Lượt khách hằng ngày từ Báo cáo cuối ngày (<code>daily_manager_report</code>) · "
            f"<strong>Mô hình:</strong> <code>{_html.escape(used_models)}</code> · "
            f"<strong>Phạm vi kiểm thử:</strong> Tập giữ lại theo thời gian trên dữ liệu báo cáo gần nhất (chi tiết WAPE/RMSE ở mục Kiểm định bên dưới).",
            type="info",
        )
    else:
        notice(
            f"<strong>Nguồn dữ liệu:</strong> Số vé bán theo khung giờ từ dữ liệu giao dịch (<code>fact_showtime_summary</code>) · "
            f"<strong>Mô hình:</strong> <code>{_html.escape(used_models)}</code> · "
            f"<strong>Phạm vi kiểm thử:</strong> Hậu kiểm chuỗi thời gian trên dữ liệu vé lịch sử.",
            type="info",
        )
    target_col = target_df["target_date"].apply(lambda x: x.date() if isinstance(x, pd.Timestamp) else x)
    valid_fc = target_df[
        (~target_df["is_test"])
        & (target_col > today_ref)
        & (target_col <= fc_meta["horizon_end"])
    ].sort_values("target_date")
    _plot_forecast(valid_fc, label="Dự báo 14 ngày tới", technical=False)
    st.caption(
        "⚠️ **Giới hạn dự báo:** Khoảng dao động (`yhat_lower` – `yhat_upper`) là ước lượng heuristic từ sai số kiểm định, "
        "không phải khoảng tin cậy 95% chuẩn hóa. Mô hình chưa phản ánh các yếu tố đột biến ngoài lịch sử như phim bom tấn mới phát hành, "
        "chương trình khuyến mãi đột xuất, thời tiết hoặc sự kiện cạnh tranh."
    )
else:
    from app.data_access import get_db_engine
    from core.forecast import MIN_DAILY_REPORT_DAYS, check_daily_admissions_readiness, load_daily_manager_admissions

    readiness_msg = "Chưa đủ dữ liệu cập nhật để tạo dự báo đáng tin cậy."
    try:
        if fc_cinema_key is not None:
            adm_df = load_daily_manager_admissions(get_db_engine(), fc_cinema_key)
            r_info = check_daily_admissions_readiness(adm_df, reference_date=today_ref)
            readiness_msg = r_info["reason"]
        else:
            counts = [
                len(load_daily_manager_admissions(get_db_engine(), ck))
                for ck in CINEMA_MAP
            ]
            readiness_msg = (
                f"Chưa đủ dữ liệu cập nhật để tạo dự báo đáng tin cậy "
                f"(Báo cáo cuối ngày hiện có {min(counts)}–{max(counts)}/{MIN_DAILY_REPORT_DAYS} ngày mỗi rạp)."
            )
    except Exception:
        pass

    attention_box(
        [
            readiness_msg,
            f"Dữ liệu giao dịch lịch sử gần nhất chỉ có đến {obs_display}, nên dự báo cũ không còn phản ánh nhu cầu hiện tại.",
            "Vui lòng nhập đầy đủ Báo cáo cuối ngày để hệ thống tự động huấn luyện và cập nhật dự báo 14 ngày tới.",
        ],
        title="Chưa đủ dữ liệu dự báo hiện hành",
        level="warning",
    )
    st.page_link("pages/8_Bao_cao_cuoi_ngay.py", label="📝 Đi tới Báo cáo cuối ngày")

# ---------------------------------------------------------------------------
# THÔNG TIN KỸ THUẬT & KIỂM ĐỊNH (THU GỌN)
# ---------------------------------------------------------------------------
with st.expander("🔬 Thông tin kỹ thuật & kiểm định (dành cho nghiên cứu)", expanded=False):
    st.markdown(
        f"• **Mã trạng thái:** `{fc_status}` (`source_status = {fc_meta.get('source_status', 'UNKNOWN')}`)  \n"
        f"• **Ngày chạy mô hình (`trained_at`):** {format_date(fc_meta['trained_date']) if fc_meta['trained_date'] else 'N/A'}  \n"
        f"• **Độ phủ rạp (`cinema_coverage`):**"
    )
    cov_map = fc_meta.get("cinema_coverage") or {}
    if cov_map:
        cov_rows = []
        for _, info in cov_map.items():
            miss_list = info.get("missing_dates", [])
            miss_str = "Không thiếu" if not miss_list else f"{len(miss_list)} ngày"
            cov_rows.append({
                "Cụm rạp": info["cinema_name"],
                "Ngày hợp lệ": f"{info['valid_days']}/{info['expected_days']}",
                "Ngày thiếu": miss_str,
                "Trạng thái": "✅ Đủ" if info["is_complete"] else "⚠️ Thiếu",
            })
        st.dataframe(pd.DataFrame(cov_rows), use_container_width=True, hide_index=True)

    st.markdown("**Chất lượng dự báo (chi tiết `model_metrics`):**")
    if not metrics_df.empty:
        st.dataframe(metrics_df, use_container_width=True, hide_index=True)
        st.caption("⚠️ Prediction intervals (`yhat_lower`, `yhat_upper`) là khoảng ước lượng heuristic, không phải khoảng tin cậy 95% đã hiệu chuẩn.")
    else:
        st.info("Chưa có dữ liệu `model_metrics`.")

    if not fc_df.empty:
        st.markdown("**Lịch sử & Hậu kiểm (`is_test=False` vs `is_test=True`):**")
        pred_type = st.radio(
            "Loại bản ghi hiển thị:",
            ["Future/Expired Forecasts (is_test=False)", "Test Predictions (is_test=True)"],
            horizontal=True,
            key="fc_hist_type",
        )
        want_test = "is_test=True" in pred_type
        hist_fc_df = fc_df[fc_df["is_test"] == want_test].sort_values("target_date")
        if not hist_fc_df.empty:
            _plot_forecast(hist_fc_df, label="Test_Predictions" if want_test else "Expired_Forecasts", technical=True)

            avail_models = sorted(hist_fc_df["model_name"].dropna().unique().tolist()) if "model_name" in hist_fc_df.columns else []
            model_choices = ["Tất cả mô hình (vẽ riêng từng mô hình)"] + avail_models
            sel_model_opt = st.selectbox("Chọn mô hình hậu kiểm:", model_choices, key="fc_backtest_model")
            sel_model = None if sel_model_opt.startswith("Tất cả") else sel_model_opt
            h_min = hist_fc_df["target_date"].min()
            h_max = hist_fc_df["target_date"].max()
            if h_min and h_max:
                actual_df = load_historical_tickets(fc_cinema_key, h_min, h_max)
                if not actual_df.empty and not actual_df.attrs.get("db_error"):
                    merged, err_msg = prepare_backtest_comparison(
                        hist_fc_df, actual_df, selected_model=sel_model, metric_type="tickets"
                    )
                    if err_msg:
                        st.warning(f"⚠️ {err_msg}")
                    elif not merged.empty:
                        fig_cmp = go.Figure()
                        act_line = merged[["date", "actual_total"]].drop_duplicates().sort_values("date")
                        fig_cmp.add_trace(go.Scatter(
                            x=act_line["date"], y=act_line["actual_total"],
                            name="Thực tế (vé ghi nhận chuẩn V1)", mode="lines+markers",
                            line=dict(color="#10B981", width=2.5),
                        ))
                        for m_name, m_grp in merged.groupby("model_name"):
                            m_grp = m_grp.sort_values("date")
                            fig_cmp.add_trace(go.Scatter(
                                x=m_grp["date"], y=m_grp["yhat_total"],
                                name=f"Dự báo ({m_name})", mode="lines", line=dict(dash="dash"),
                            ))
                        apply_chart_theme(fig_cmp, title="Thực tế vs. Dự báo (Hậu kiểm)", height=320, x_title="Ngày", y_title="Số vé")
                        st.plotly_chart(fig_cmp, use_container_width=True)
