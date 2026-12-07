"""
app/main.py
-----------
Điểm khởi động chính của ứng dụng Streamlit:
- Màn hình đăng nhập bảo mật (bằng cinema_dw.app_user bcrypt).
- Sidebar điều hướng động theo vai trò người dùng (Mục 3.2: STAFF / MANAGER).
- Thanh bộ lọc chuẩn dùng lại (Mục 3.3: Rạp, Khoảng ngày, Nguồn dữ liệu).
- Điều hướng và kết nối với trang Thư viện thành phần (0_Thu_vien_thanh_phan.py).
"""

from __future__ import annotations

import html as _html
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import streamlit as st

# Đảm bảo đường dẫn gốc của dự án có trong sys.path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ui.theme import (
    setup_page,
    COLOR_PRIMARY,
    COLOR_SECONDARY,
    COLOR_TEXT_MAIN,
)
from app.ui.format import (
    format_date,
    format_date_with_weekday,
)
from app.ui.components import (
    badge,
    notice,
    page_header,
    panel_header,
    section_header,
    summary_line,
)
from app.ui.auth import (
    init_session_state,
    login_user,
    logout_user,
    is_authenticated,
    get_current_user,
    authenticate_user,
    authenticate_demo_user,
    is_demo_mode_enabled,
    hash_password,
)

# Danh mục 3 rạp chuẩn của dự án CGV
CINEMA_MAP = {
    1: "CGV Landmark 81",
    2: "CGV Vincom Đồng Khởi",
    3: "CGV Pearl Plaza",
}


# =============================================================================
# 1. THANH BỘ LỌC CHUẨN DÙNG LẠI (MỤC 3.3)
# =============================================================================

def render_standard_filters(
    user_role: str = "MANAGER",
    fixed_cinema_key: int | None = None,
    show_cinema: bool = True,
    show_date: bool = True,
    show_source: bool = True,
    key_prefix: str = "filter_",
) -> dict[str, Any]:
    """
    Thanh bộ lọc chuẩn nghiệp vụ (Mục 3.3):
    - Rạp:
        * Nếu là STAFF (hoặc có fixed_cinema_key): Khóa cứng rạp được phân công, không cho chọn rạp khác.
        * Nếu là MANAGER: Menu thả xuống chọn 'Tất cả cụm rạp' hoặc từng rạp cụ thể.
    - Khoảng ngày:
        * Tùy chọn nhanh: 30 ngày gần nhất, 7 ngày gần nhất, Hôm nay, Tháng này, Quý này, Tùy chọn ngày.
    - Nguồn dữ liệu: Tất cả, MOCK (Mô phỏng), MANUAL (Nhập tay).
    Trả về dict chứa các giá trị lọc đã chọn.
    """
    filters: dict[str, Any] = {}

    with st.container():
        st.markdown(
            """
            <div style="background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; padding:12px 16px; margin-bottom:16px;">
                <span style="font-weight:700; font-size:13px; color:#475569; text-transform:uppercase; letter-spacing:0.5px;">
                    🔍 Bộ lọc dữ liệu chuẩn
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        cols = st.columns(3)

        # 1. Bộ lọc Rạp
        if show_cinema:
            with cols[0]:
                if user_role == "STAFF":
                    if fixed_cinema_key not in CINEMA_MAP:
                        st.error("⛔ Tài khoản STAFF chưa được phân công cụm rạp hợp lệ.")
                        st.stop()
                    cinema_name = CINEMA_MAP[fixed_cinema_key]
                    st.selectbox(
                        "Cụm rạp phân công:",
                        options=[cinema_name],
                        index=0,
                        disabled=True,
                        key=f"{key_prefix}cinema_fixed",
                        help="Tài khoản nhân viên được gán cố định theo rạp làm việc.",
                    )
                    filters["cinema_key"] = fixed_cinema_key
                    filters["cinema_name"] = cinema_name
                else:
                    cinema_options = ["Tất cả cụm rạp"] + list(CINEMA_MAP.values())
                    selected_cinema = st.selectbox(
                        "Cụm rạp:",
                        options=cinema_options,
                        index=0,
                        key=f"{key_prefix}cinema_select",
                    )
                    if selected_cinema == "Tất cả cụm rạp":
                        filters["cinema_key"] = None
                        filters["cinema_name"] = "Tất cả cụm rạp"
                    else:
                        for k, v in CINEMA_MAP.items():
                            if v == selected_cinema:
                                filters["cinema_key"] = k
                                filters["cinema_name"] = v
                                break

        # 2. Bộ lọc Thời gian
        if show_date:
            with cols[1]:
                date_presets = [
                    "30 ngày gần nhất",
                    "7 ngày gần nhất",
                    "Hôm nay",
                    "Tháng này",
                    "Quý này",
                    "Tùy chọn...",
                ]
                preset = st.selectbox(
                    "Khoảng thời gian:",
                    options=date_presets,
                    index=0,
                    key=f"{key_prefix}date_preset",
                )

                today = date.today()
                if preset == "Hôm nay":
                    start_d, end_d = today, today
                elif preset == "7 ngày gần nhất":
                    start_d, end_d = today - timedelta(days=7), today
                elif preset == "30 ngày gần nhất":
                    start_d, end_d = today - timedelta(days=30), today
                elif preset == "Tháng này":
                    start_d, end_d = today.replace(day=1), today
                elif preset == "Quý này":
                    quarter_month = ((today.month - 1) // 3) * 3 + 1
                    start_d, end_d = today.replace(month=quarter_month, day=1), today
                else:
                    # Tùy chọn ngày tùy biến
                    custom_dates = st.date_input(
                        "Chọn ngày bắt đầu - kết thúc:",
                        value=(today - timedelta(days=30), today),
                        key=f"{key_prefix}custom_dates",
                    )
                    if isinstance(custom_dates, (tuple, list)) and len(custom_dates) == 2:
                        start_d, end_d = custom_dates
                    elif isinstance(custom_dates, (tuple, list)) and len(custom_dates) == 1:
                        start_d = end_d = custom_dates[0]
                    else:
                        start_d = end_d = today

                filters["start_date"] = start_d
                filters["end_date"] = end_d
                filters["date_label"] = f"{format_date(start_d)} → {format_date(end_d)}"

        # 3. Bộ lọc Nguồn dữ liệu
        if show_source:
            with cols[2]:
                source_options = ["Tất cả", "MOCK (Mô phỏng)", "MANUAL (Nhập tay)"]
                selected_source = st.selectbox(
                    "Nguồn dữ liệu:",
                    options=source_options,
                    index=0,
                    key=f"{key_prefix}source_select",
                )
                if "MOCK" in selected_source:
                    filters["source"] = "MOCK"
                elif "MANUAL" in selected_source:
                    filters["source"] = "MANUAL"
                else:
                    filters["source"] = None

    return filters


# =============================================================================
# 2. MÀN HÌNH ĐĂNG NHẬP (LOGIN SCREEN)
# =============================================================================

def render_login_screen() -> None:
    """Hiển thị giao diện đăng nhập an toàn theo phong cách Figma Make."""
    col_left, col_center, col_right = st.columns([1, 1.6, 1])

    with col_center:
        st.markdown(
            """
            <div style="text-align:center; margin-top:36px; margin-bottom:24px;">
                <h1 style="color:#0F172A; font-size:24px; font-weight:800; letter-spacing:0.02em; margin:4px 0;">
                    CINEMA ANALYTICS
                </h1>
                <p style="color:#475569; font-size:14px; margin:0;">
                    Nền tảng hỗ trợ quyết định &amp; phân tích vận hành rạp phim
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            with st.form(key="login_form", clear_on_submit=False):
                st.markdown("##### Đăng nhập hệ thống")
                username = st.text_input("Tên đăng nhập:", placeholder="Nhập tài khoản (vd: manager hoặc staff)")
                password = st.text_input("Mật khẩu:", type="password", placeholder="Nhập mật khẩu")

                submitted = st.form_submit_button("Đăng nhập", type="primary", use_container_width=True)

                if submitted:
                    if not username or not password:
                        st.warning("Vui lòng điền đầy đủ tên đăng nhập và mật khẩu.")
                    else:
                        with st.spinner("Đang xác thực tài khoản..."):
                            user = authenticate_user(username, password)

                            # Chế độ DEMO: chỉ bật tường minh khi CINEMA_DEMO_MODE=1
                            # và đọc cấu hình từ bên ngoài repo (không hardcode mật khẩu).
                            if not user and is_demo_mode_enabled():
                                user = authenticate_demo_user(username, password)

                            if user:
                                login_user(user)
                                st.success("Đăng nhập thành công! Đang chuyển hướng...")
                                st.rerun()
                            else:
                                st.error("❌ Tên đăng nhập hoặc mật khẩu không chính xác.")

        # Thông tin hướng dẫn đăng nhập
        if is_demo_mode_enabled():
            st.markdown(
                """
                <div style="margin-top:20px; padding:12px 14px; background:#FFFBEB; border:1px dashed #FDE68A; border-radius:8px; font-size:12px; color:#92400E;">
                    <strong>⚠️ Chế độ DEMO đang bật (CINEMA_DEMO_MODE=1):</strong><br>
                    Tài khoản demo được nạp từ cấu hình bên ngoài repository (<code>CINEMA_DEMO_USERS_JSON</code> hoặc <code>CINEMA_DEMO_CONFIG_PATH</code>).<br>
                    <em>Chế độ demo chỉ dùng cho nghiên cứu — tắt biến môi trường khi vận hành thật.</em>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                """
                <div style="margin-top:20px; padding:12px 14px; background:#F8FAFC; border:1px dashed #CBD5E1; border-radius:8px; font-size:12px; color:#64748B;">
                    <strong>💡 Đăng nhập bằng tài khoản PostgreSQL:</strong><br>
                    Tạo tài khoản bằng lệnh: <code>python etl/create_user.py</code><br>
                    <em>Nếu chưa có cơ sở dữ liệu, liên hệ quản trị viên hệ thống.</em>
                </div>
                """,
                unsafe_allow_html=True,
            )


# =============================================================================
# 3. SIDEBAR ĐIỀU HƯỚNG THEO VAI TRÒ (MỤC 3.2)
# =============================================================================

def render_sidebar_navigation(user: dict[str, Any]) -> None:
    """Hiển thị sidebar thông tin user và cây menu điều hướng theo vai trò (Figma Make shell)."""
    role = user.get("role", "STAFF")
    username = user.get("username", "Người dùng")
    cinema_key = user.get("cinema_key")

    with st.sidebar:
        # Brand header theo Figma Make (clean typography)
        st.markdown(
            """
            <div class="sidebar-brand-box">
                <div>
                    <div class="sidebar-brand-title">CINEMA ANALYTICS</div>
                    <div class="sidebar-brand-sub">Nền tảng hỗ trợ quyết định</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown('<div class="sidebar-section-label">QUẢN LÝ RẠP PHIM</div>', unsafe_allow_html=True)

        # Điều hướng danh mục theo vai trò (Server-side RBAC)
        if role == "STAFF":
            st.page_link("pages/4_Review_Analytics.py", label="Phản hồi khách hàng")
        else:
            st.page_link("pages/8_Bao_cao_cuoi_ngay.py", label="Báo cáo cuối ngày")
            st.page_link("pages/1_KPI_Dashboard.py",    label="Tổng quan kinh doanh")
            st.page_link("pages/2_RFM_Segmentation.py", label="Nhóm khách hàng")
            st.page_link("pages/3_Forecasting.py",      label="Dự báo lượng khách")
            st.page_link("pages/4_Review_Analytics.py", label="Phản hồi khách hàng")
            st.page_link("pages/5_DSS_Dashboard.py",    label="Đề xuất cải thiện")
            st.page_link("pages/6_What_If_Analysis.py", label="Mô phỏng kinh doanh")

            st.markdown('<div class="sidebar-section-label">NGHIÊN CỨU & KIỂM ĐỊNH</div>', unsafe_allow_html=True)
            st.page_link("pages/7_NLP_Model_Evaluation.py", label="Đánh giá mô hình NLP")
            st.page_link("pages/0_Thu_vien_thanh_phan.py", label="Thư viện thành phần")

        # Khối thông tin không gian nghiên cứu
        st.markdown(
            """
            <div class="sidebar-research-card">
                <div style="font-weight:600; font-size:13px; color:#334155;">Không gian nghiên cứu</div>
                <div style="font-size:12px; color:#475569; margin-top:4px; line-height:1.45;">
                    Dữ liệu nội bộ · Chỉ dành cho người dùng được phân quyền.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Thẻ thông tin người dùng & đăng xuất
        cinema_info = (
            f"{CINEMA_MAP.get(cinema_key, f'Rạp ID {cinema_key}')}"
            if role == "STAFF" and cinema_key
            else "Toàn hệ thống (3 cụm rạp)"
        )
        role_badge = (
            badge("MANAGER", level="info") if role == "MANAGER" else badge(f"STAFF · CN0{cinema_key or '?'}", level="info")
        )

        safe_username = _html.escape(str(username))
        safe_cinema_info = _html.escape(str(cinema_info))

        st.markdown(
            f"""
            <div class="sidebar-user-card">
                <div class="sidebar-user-name">{safe_username}</div>
                <div style="margin: 6px 0 4px 0;">{role_badge}</div>
                <div style="font-size:12px; color:#475569; margin-top:4px;">{safe_cinema_info}</div>
                <div style="font-size:11px; color:#94A3B8; margin-top:2px;">Phiên làm việc: 8 giờ</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if st.button("Đăng xuất", type="secondary", use_container_width=True):
            logout_user()
            st.rerun()


# =============================================================================
# 4. TRANG CHÍNH (MAIN HOME PAGE KHI ĐÃ ĐĂNG NHẬP)
# =============================================================================

def render_home_page(user: dict[str, Any]) -> None:
    """Hiển thị bảng điều khiển vận hành cho Quản lý hoặc không gian nhân viên."""
    role = user.get("role", "STAFF")
    username = user.get("username", "")
    cinema_key = user.get("cinema_key")

    render_sidebar_navigation(user)

    page_header(
        module_name="Trang chủ",
        title=f"Xin chào, {username}!",
        subtitle="Bảng điều khiển vận hành hằng ngày của hệ thống rạp chiếu phim.",
        eyebrow="CINEMA ANALYTICS / KHÔNG GIAN VẬN HÀNH",
        user=user,
    )

    if role != "MANAGER":
        notice(
            "Bạn đang ở không gian làm việc dành cho nhân viên rạp. "
            "Chọn mục bên dưới để xem và theo dõi phản hồi khách hàng tại rạp được phân công.",
            type="info",
        )
        st.markdown("#### Truy cập nhanh")
        st.page_link("pages/4_Review_Analytics.py", label="⭐ Phản hồi khách hàng")
        return

    # --- MANAGER OPERATIONAL COCKPIT ---
    from app.data_access import load_operational_overview
    from app.ui.components import kpi_card
    from app.ui.format import format_currency, format_percent
    from core.daily_report import format_metric_value

    col_sel, col_cta = st.columns([2, 1])
    with col_sel:
        cinema_opts = ["Tất cả cụm rạp"] + list(CINEMA_MAP.values())
        selected_cinema = st.selectbox("Xem theo cụm rạp:", options=cinema_opts, key="home_cinema_select")
        sel_ck = None
        if selected_cinema != "Tất cả cụm rạp":
            sel_ck = next((k for k, v in CINEMA_MAP.items() if v == selected_cinema), None)
    with col_cta:
        st.markdown("<div style='padding-top:26px;'></div>", unsafe_allow_html=True)
        st.page_link("pages/8_Bao_cao_cuoi_ngay.py", label="📝 Nhập báo cáo cuối ngày", use_container_width=True)

    ov = load_operational_overview(sel_ck)
    if ov.get("status") == "ERROR":
        notice("⚠️ Chưa kết nối được cơ sở dữ liệu vận hành. Một số chỉ số có thể tạm thời trống.", type="warning")

    latest_d = ov.get("latest_date")
    latest_d_str = format_date(latest_d) if latest_d else "Chưa có dữ liệu"
    source_vi = (
        "Báo cáo cuối ngày của quản lý"
        if ov.get("latest_source") == "MANAGER_REPORT"
        else "Dữ liệu giao dịch hệ thống"
    )

    section_header(
        f"Số liệu mới nhất ({latest_d_str})",
        f"Cụm rạp: {selected_cinema} · Nguồn: {source_vi}",
        icon="📊",
    )

    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        kpi_card("Doanh thu vé", float(ov.get("ticket_revenue") or 0), compact_currency=True, icon="🎟️")
    with k2:
        kpi_card("Doanh thu bắp nước", float(ov.get("fnb_revenue") or 0), compact_currency=True, icon="🍿")
    with k3:
        kpi_card("Lượt khách", int(ov.get("admissions") or 0), unit="lượt", icon="👥")
    with k4:
        occ_val = ov.get("occupancy")
        kpi_card(
            "Tỷ lệ lấp đầy",
            format_metric_value(occ_val, "pct2") if occ_val is not None else "Chưa xác định",
            icon="💺",
        )
    with k5:
        tgt_val = ov.get("target_achievement")
        kpi_card(
            "Đạt mục tiêu",
            format_metric_value(tgt_val, "pct1") if tgt_val is not None else "Chưa xác định",
            icon="🎯",
        )

    section_header("Tình trạng vận hành", icon="🚦")
    s1, s2, s3, s4 = st.columns(4)
    with s1:
        today_ok = ov.get("today_report_submitted", False)
        today_cnt = ov.get("today_reports_count", 0)
        kpi_card(
            "Báo cáo hôm nay",
            f"Đã nhập ({today_cnt})" if today_ok else "Chưa nhập",
            icon="✅" if today_ok else "📝",
        )
    with s2:
        fc_valid = ov.get("forecast_valid", False)
        kpi_card(
            "Dự báo 14 ngày",
            ov.get("forecast_status_label", "Chưa có dự báo"),
            icon="📈" if fc_valid else "⚠️",
        )
    with s3:
        issues_cnt = int(ov.get("issues_count") or 0)
        kpi_card(
            "Vấn đề cần chú ý",
            f"{issues_cnt} suất",
            icon="🚩" if issues_cnt > 0 else "✅",
        )
    with s4:
        rev_sync = ov.get("latest_review_sync")
        rev_str = rev_sync.strftime("%d/%m/%Y %H:%M") if hasattr(rev_sync, "strftime") else (str(rev_sync)[:16] if rev_sync else "Chưa đồng bộ")
        kpi_card("Đánh giá Google Maps", rev_str, icon="⭐")

    section_header("Thao tác nhanh", icon="⚡")
    q1, q2, q3, q4, q5 = st.columns(5)
    with q1:
        st.page_link("pages/8_Bao_cao_cuoi_ngay.py", label="📝 Nhập báo cáo cuối ngày")
    with q2:
        st.page_link("pages/1_KPI_Dashboard.py", label="📊 Xem doanh thu")
    with q3:
        st.page_link("pages/3_Forecasting.py", label="📈 Xem dự báo")
    with q4:
        st.page_link("pages/4_Review_Analytics.py", label="⭐ Xem phản hồi khách hàng")
    with q5:
        st.page_link("pages/5_DSS_Dashboard.py", label="💡 Xem vấn đề cần cải thiện")


# =============================================================================
# 5. ENTRYPOINT CHÍNH CỦA APP
# =============================================================================

def main() -> None:
    setup_page("Cinema Analytics DW — Hệ Thống Phân Tích Rạp Phim", "🎬")
    init_session_state()

    if not is_authenticated():
        render_login_screen()
    else:
        user = get_current_user()
        render_home_page(user)


if __name__ == "__main__":
    main()

