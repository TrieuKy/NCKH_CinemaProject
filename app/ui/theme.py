"""
app/ui/theme.py
---------------
Định nghĩa bảng màu chuẩn (Mục 2.1), CSS dùng chung, và hàm cấu hình trang Streamlit.
"""

from __future__ import annotations
import streamlit as st

# =============================================================================
# 1. BẢNG MÃ MÀU CHUẨN (MỤC 2.1)
# =============================================================================

# Màu chủ đạo (Brand / Primary — Figma Make Blue Palette)
COLOR_PRIMARY = "#2563EB"        # Blue 600
COLOR_PRIMARY_DARK = "#1D4ED8"   # Blue 700
COLOR_PRIMARY_LIGHT = "#EFF6FF"  # Blue 50

# Màu phụ & Nền trung tính (Neutrals)
COLOR_SECONDARY = "#1E293B"      # Slate 800
COLOR_SECONDARY_LIGHT = "#334155"# Slate 700
COLOR_BG_MAIN = "#F7F9FC"        # Nền trang chính Figma
COLOR_BG_SECONDARY = "#F8FAFC"   # Nền khối / phụ (Slate 50)
COLOR_BG_CARD = "#FFFFFF"        # Nền thẻ KPI / Card
COLOR_BORDER = "#E2E8F0"         # Viền nhẹ (Slate 200)

# Màu chữ (Typography)
COLOR_TEXT_MAIN = "#334155"      # Văn bản chính (Slate 700)
COLOR_TEXT_MUTED = "#475569"     # Văn bản thứ cấp (Slate 600)
COLOR_TEXT_LIGHT = "#94A3B8"     # Chú thích mờ (Slate 400)
COLOR_TEXT_WHITE = "#FFFFFF"

# Màu trạng thái (Status / Alerts)
COLOR_SUCCESS = "#10B981"        # Xanh lá (Green 500)
COLOR_SUCCESS_BG = "#ECFDF5"
COLOR_SUCCESS_BORDER = "#A7F3D0"

COLOR_WARNING = "#F59E0B"        # Cam vàng (Amber 500)
COLOR_WARNING_BG = "#FFFBEB"
COLOR_WARNING_BORDER = "#FDE68A"

COLOR_DANGER = "#EF4444"         # Đỏ cảnh báo (Red 500)
COLOR_DANGER_BG = "#FEF2F2"
COLOR_DANGER_BORDER = "#FECACA"

COLOR_INFO = "#3B82F6"           # Xanh dương (Blue 500)
COLOR_INFO_BG = "#EFF6FF"
COLOR_INFO_BORDER = "#BFDBFE"

# 4 Mức độ ưu tiên (Priority Levels)
PRIORITY_COLORS = {
    "Rất cao": {"bg": "#FEF2F2", "text": "#DC2626", "border": "#FCA5A5"},
    "Cao":     {"bg": "#FFF7ED", "text": "#EA580C", "border": "#FDBA74"},
    "Trung bình": {"bg": "#FEFCE8", "text": "#CA8A04", "border": "#FDE047"},
    "Thấp":    {"bg": "#F1F5F9", "text": "#475569", "border": "#CBD5E1"},
}

# Màu cảm xúc đánh giá (Sentiment)
SENTIMENT_COLORS = {
    "Tích cực": "#10B981",   # Green
    "Trung tính": "#F59E0B", # Amber
    "Tiêu cực": "#EF4444",   # Red
}

# Nguồn dữ liệu (Data Source)
DATA_SOURCE_COLORS = {
    "MOCK":   {"bg": "#EEF2FF", "text": "#4F46E5", "border": "#C7D2FE"},
    "MANUAL": {"bg": "#FFF7ED", "text": "#C2410C", "border": "#FFEDD5"},
    "SYSTEM": {"bg": "#ECFDF5", "text": "#047857", "border": "#A7F3D0"},
}

# Bảng màu phân loại cho đồ thị (Figma Blue / Sky / Indigo / Amber / Emerald)
CHART_PALETTE = [
    "#2563EB",  # Blue 600
    "#60A5FA",  # Sky 400
    "#A5B4FC",  # Indigo 300
    "#F59E0B",  # Amber 500
    "#10B981",  # Emerald 500
    "#8B5CF6",  # Violet 500
    "#EC4899",  # Pink 500
    "#64748B",  # Slate 500
]

# Thang màu Heatmap tỷ lệ lấp đầy
HEATMAP_COLORSCALE = [
    [0.0, "#F1F5F9"],  # 0% - Trắng ngà / xám nhạt
    [0.2, "#DBEAFE"],  # 20% - Xanh rất nhạt
    [0.5, "#60A5FA"],  # 50% - Xanh lam vừa
    [0.8, "#2563EB"],  # 80% - Xanh dương đậm
    [1.0, "#1E3A8A"],  # 100% - Xanh biển sâu (chật kín chỗ)
]

# =============================================================================
# 2. CSS TÙY BIẾN GỌN GÀNG (CUSTOM CSS)
# =============================================================================

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

/* Font chữ và nền tổng thể (Figma Make Light Analytics) */
html, body, .stApp {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    color: #334155;
    -webkit-font-smoothing: antialiased;
}
.stApp {
    background-color: #F7F9FC;
}

/* Sidebar */
[data-testid="stSidebar"] {
    background-color: #FFFFFF;
    border-right: 1px solid #E2E8F0;
}
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"] {
    border-radius: 8px;
    padding: 0.45rem 0.75rem;
    margin-bottom: 2px;
    transition: background-color 0.15s ease, color 0.15s ease;
}
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"]:hover {
    background-color: #F8FAFC;
}
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"][aria-current="page"] {
    background-color: #EFF6FF;
    color: #1D4ED8;
    font-weight: 600;
}

/* Container có viền (st.container(border=True)) theo kiểu Card Figma */
[data-testid="stVerticalBlockBorderWrapper"] {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0 !important;
    border-radius: 12px !important;
}

/* Tabs thanh ngang Figma */
[data-baseweb="tab-list"] {
    gap: 20px;
    border-bottom: 1px solid #E2E8F0;
}
[data-baseweb="tab"] {
    font-weight: 500;
    color: #64748B;
    padding-bottom: 10px;
}
[data-baseweb="tab"][aria-selected="true"] {
    color: #2563EB;
    font-weight: 600;
}

/* Page Breadcrumb & Hero Header */
.page-breadcrumb {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 16px;
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    margin-bottom: 18px;
    font-size: 13px;
    color: #475569;
}
.page-breadcrumb-path {
    display: flex;
    align-items: center;
    gap: 8px;
}
.page-breadcrumb-current {
    font-weight: 600;
    color: #0F172A;
}
.page-eyebrow {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #2563EB;
    margin-bottom: 6px;
}
.page-eyebrow-dot {
    width: 6px;
    height: 6px;
    border-radius: 9999px;
    background-color: #2563EB;
    display: inline-block;
}
.page-hero-title {
    font-size: 28px;
    font-weight: 700;
    color: #0F172A;
    letter-spacing: -0.02em;
    line-height: 1.2;
    margin: 0;
}
.page-hero-subtitle {
    font-size: 14px;
    color: #475569;
    margin-top: 6px;
    margin-bottom: 18px;
    line-height: 1.5;
}

/* Panel Header (bên trong Card) */
.panel-header-box {
    margin-bottom: 12px;
}
.panel-header-title {
    font-size: 16px;
    font-weight: 600;
    color: #0F172A;
    margin: 0;
}
.panel-header-sub {
    font-size: 13px;
    color: #64748B;
    margin-top: 2px;
}

/* Thẻ KPI Card */
.kpi-card {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 16px 18px;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
    transition: border-color 0.2s ease, box-shadow 0.2s ease;
    margin-bottom: 12px;
}
.kpi-card:hover {
    border-color: #CBD5E1;
    box-shadow: 0 4px 12px rgba(15, 23, 42, 0.06);
}
.kpi-card-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 10px;
}
.kpi-icon-badge {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 32px;
    height: 32px;
    border-radius: 8px;
    background: #EFF6FF;
    color: #2563EB;
    font-size: 16px;
}
.kpi-title {
    font-size: 13px;
    font-weight: 500;
    color: #475569;
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 6px;
}
.kpi-value {
    font-size: 26px;
    font-weight: 700;
    color: #0F172A;
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.02em;
    line-height: 1.2;
    margin-bottom: 6px;
}
.kpi-delta {
    font-size: 12px;
    font-weight: 600;
    display: inline-flex;
    align-items: center;
    gap: 4px;
}
.delta-up { color: #10B981; }
.delta-down { color: #EF4444; }
.delta-flat { color: #64748B; }

/* Badge (Huy hiệu) */
.custom-badge {
    display: inline-flex;
    align-items: center;
    padding: 3px 10px;
    border-radius: 9999px;
    font-size: 12px;
    font-weight: 600;
    line-height: 1.2;
}

/* Khung thông báo (Notice) */
.notice-box {
    padding: 12px 16px;
    border-radius: 12px;
    font-size: 14px;
    line-height: 1.5;
    margin: 8px 0 16px 0;
    border: 1px solid;
}
.notice-info {
    background-color: #EFF6FF;
    border-color: #DBEAFE;
    color: #1E3A8A;
}
.notice-success {
    background-color: #ECFDF5;
    border-color: #A7F3D0;
    color: #065F46;
}
.notice-warning {
    background-color: #FFFBEB;
    border-color: #FDE68A;
    color: #78350F;
}
.notice-danger {
    background-color: #FEF2F2;
    border-color: #FECACA;
    color: #991B1B;
}
.notice-box code {
    background-color: rgba(15, 23, 42, 0.07);
    padding: 1px 5px;
    border-radius: 4px;
    font-size: 0.88em;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
.notice-box p {
    margin: 0 0 6px 0;
}
.notice-box p:last-child {
    margin-bottom: 0;
}
.notice-box ul {
    margin: 4px 0 6px 18px;
    padding: 0;
}
.notice-box ul:last-child {
    margin-bottom: 0;
}

/* Tiêu đề phân mục */
.section-header-box {
    margin: 18px 0 12px 0;
    padding-bottom: 8px;
    border-bottom: 1px solid #E2E8F0;
}
.section-title {
    font-size: 18px;
    font-weight: 700;
    color: #0F172A;
    margin: 0;
    display: flex;
    align-items: center;
    gap: 8px;
}
.section-subtitle {
    font-size: 13px;
    color: #475569;
    margin-top: 3px;
}

/* Dòng tóm tắt */
.summary-strip {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    padding: 10px 16px;
    display: flex;
    flex-wrap: wrap;
    gap: 20px;
    align-items: center;
    margin-bottom: 14px;
}
.summary-item {
    font-size: 13px;
    color: #475569;
}
.summary-item strong {
    color: #0F172A;
    font-weight: 700;
    margin-left: 4px;
}

/* Trạng thái trống */
.empty-box {
    text-align: center;
    padding: 40px 20px;
    background: #FFFFFF;
    border: 1px dashed #CBD5E1;
    border-radius: 12px;
    margin: 16px 0;
}
.empty-box-icon {
    font-size: 36px;
    margin-bottom: 8px;
}
.empty-box-text {
    font-size: 14px;
    color: #475569;
}

/* Sidebar brand, research & profile cards */
.sidebar-brand-box {
    display: flex;
    align-items: center;
    gap: 12px;
    padding-bottom: 14px;
    border-bottom: 1px solid #E2E8F0;
    margin-bottom: 14px;
}
.sidebar-brand-icon {
    width: 38px;
    height: 38px;
    border-radius: 10px;
    background: #2563EB;
    color: #FFFFFF;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 18px;
    flex-shrink: 0;
}
.sidebar-brand-title {
    font-size: 14px;
    font-weight: 800;
    letter-spacing: 0.03em;
    color: #0F172A;
    line-height: 1.2;
}
.sidebar-brand-sub {
    font-size: 12px;
    color: #64748B;
    margin-top: 2px;
}
.sidebar-section-label {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #64748B;
    margin: 10px 0 6px 0;
}
.sidebar-research-card {
    background: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    padding: 12px;
    margin-top: 14px;
    margin-bottom: 12px;
}
.sidebar-user-card {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    padding: 12px;
    margin-bottom: 10px;
}
.sidebar-user-name {
    font-weight: 700;
    font-size: 14px;
    color: #0F172A;
}
.sidebar-user-role {
    font-size: 12px;
    color: #64748B;
    margin-top: 2px;
}
</style>
"""

# =============================================================================
# 3. HÀM CẤU HÌNH TRANG (PAGE SETUP)
# =============================================================================

def setup_page(
    page_title: str = "Hệ Thống Phân Tích Rạp Phim",
    page_icon: str = "🎬",
    layout: str = "wide",
    initial_sidebar_state: str = "expanded"
) -> None:
    """
    Cấu hình tiêu đề trang, biểu tượng và inject CSS chung.
    An toàn khi gọi nhiều lần trong session.
    """
    try:
        st.set_page_config(
            page_title=page_title,
            page_icon=page_icon,
            layout=layout,
            initial_sidebar_state=initial_sidebar_state
        )
    except Exception:
        # Nếu đã gọi st.set_page_config trước đó thì bỏ qua lỗi
        pass

    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

