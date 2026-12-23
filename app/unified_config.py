"""Routing and isolated research runtime; no Streamlit dependency."""
from __future__ import annotations

TARGET = 'cinema_dw_migration_test'
FLAG = 'CINEMA_UNIFIED_RESEARCH'
HOME = 'pages/00_Trang_chu.py'
# (file relative to app/main.py, menu label, stable URL path)
PAGE_GROUPS = (
    ('TRANG CHỦ', ((HOME, 'Trang chủ', 'home'),)),
    ('REVENUE INTELLIGENCE', (
        ('pages/9_Doanh_thu_V2.py', 'Tổng quan kinh doanh', 'revenue'),
        ('pages/2_RFM_Segmentation.py', 'Phân khúc khách hàng', 'rfm'),
        ('pages/3_Forecasting.py', 'Dự báo lượng khách', 'forecast'),
        ('pages/10_What_if_V2.py', 'Mô phỏng kinh doanh', 'what-if'),
        ('pages/11_DSS_V2.py', 'DSS và kiểm tra dữ liệu', 'dss'),
    )),
    ('CINEMA OPERATIONS HUB', (
        ('pages/12_Operations_Hub.py', 'Vận hành và F&B', 'operations'),
        ('pages/8_Bao_cao_cuoi_ngay.py', 'Báo cáo cuối ngày', 'daily-report'),
    )),
    ('PHẢN HỒI KHÁCH HÀNG', (
        ('pages/4_Review_Analytics.py', 'Phản hồi và đồng bộ Google Maps', 'reviews'),
        ('pages/13_Review_Insights_V2.py', 'Chủ đề và cải thiện phục vụ', 'review-insights'),
    )),
    ('QUẢN TRỊ HỆ THỐNG', (
        ('pages/14_Quan_ly_tai_khoan.py', 'Quản lý tài khoản', 'accounts'),
    )),
    ('NGHIÊN CỨU & KIỂM ĐỊNH', (
        ('pages/7_NLP_Model_Evaluation.py', 'Đánh giá mô hình NLP', 'nlp-evaluation'),
        ('pages/0_Thu_vien_thanh_phan.py', 'Thư viện thành phần UI', 'ui-library'),
        ('pages/1_KPI_Dashboard.py', 'Đối chiếu KPI (công thức V1)', 'legacy-kpi'),
        ('pages/6_What_If_Analysis.py', 'Đối chiếu What-if (V1)', 'legacy-what-if'),
        ('pages/5_DSS_Dashboard.py', 'Đối chiếu DSS (V1)', 'legacy-dss'),
    )),
)
LEGACY_ANALYSIS = frozenset(('legacy-kpi','legacy-what-if','legacy-dss'))
REQUIRED_RELATIONS = (
    'app_user', 'ops_supervisor_access', 'ops_recommendation_trial',
    'dim_cinema','dim_date','fact_ticket','fact_fnb','fact_showtime_summary',
    'vw_ops_daily_kpi','vw_ops_daily_kpi_v2','vw_ops_product_catalog','vw_ops_fnb_line','vw_ops_fnb_line_v2',
    'vw_ops_fnb_invoice','vw_ops_fnb_invoice_v2','vw_ops_product_mix','vw_ops_combo_mix',
    'vw_ops_flavor_analysis','vw_ops_addon_analysis',
    'daily_manager_report','daily_manager_report_history','rfm_result','rfm_cluster_profile',
    'model_metrics','forecast_result','review_raw','review_nlp','review_source',
    'review_import_log','vw_daily_kpi','vw_showtime_occupancy','vw_fnb_attach','vw_anomaly_showtime',
)


def child_environment(parent):
    """Never edit .env or the parent process environment."""
    return dict(parent, **{FLAG:'1','DB_NAME':TARGET,'CINEMA_DEMO_MODE':'0'})


def assert_runtime(env, url_db=None, actual_db=None):
    if env.get(FLAG) != '1' or env.get('DB_NAME') != TARGET or env.get('CINEMA_DEMO_MODE') != '0':
        raise RuntimeError('Khởi động bằng python scripts/run_cinema.py để dùng đúng database V2.')
    if url_db is not None and url_db != TARGET:
        raise RuntimeError('Sai database trong cấu hình engine.')
    if actual_db is not None and actual_db != TARGET:
        raise RuntimeError('Sai database thực tế; ứng dụng đã dừng.')


def legacy_identity(user):
    """Adapt a live authenticated V2 user to existing V1 page contracts."""
    if not user or not user.user_id or not user.username or user.role != 'MANAGER' or user.cinema_key is not None:
        raise PermissionError('Không có phiên nghiên cứu hợp lệ.')
    return {'user_id':user.user_id,'username':user.username,'role':'MANAGER','cinema_key':None}
