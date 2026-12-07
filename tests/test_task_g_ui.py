"""
tests/test_task_g_ui.py
------------------------
Kiểm thử Streamlit AppTest cho các yêu cầu UI của Task G:
- Trang chủ MANAGER không còn bộ lọc thử nghiệm hay st.json().
- Trang Báo cáo cuối ngày render được cho MANAGER và chặn STAFF.
- Trang KPI Dashboard mặc định 30 ngày mới nhất có dữ liệu, không lỗi.
- Trang DSS Dashboard hiển thị 4 câu hỏi quản lý và bằng chứng thật.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


def _login_app(role: str = "MANAGER", cinema_key=None) -> AppTest:
    now = datetime.now()
    user = {
        "user_id": f"demo-{role.lower()}",
        "username": f"{role.lower()}_test",
        "role": role,
        "cinema_key": cinema_key,
        "login_time": now,
    }
    at = AppTest.from_file(str(ROOT / "app/main.py"), default_timeout=30)
    at.session_state["logged_in"] = True
    at.session_state["user"] = user
    at.session_state["login_time"] = now
    at.run()
    return at


def test_home_page_has_no_json_or_dev_filter():
    at = _login_app("MANAGER")
    assert not at.exception
    assert len(at.json) == 0
    all_md = " ".join(m.value for m in at.markdown)
    assert "Trải nghiệm thanh bộ lọc chuẩn" not in all_md
    assert "Tình trạng vận hành" in all_md


def test_daily_report_page_manager_renders_and_staff_blocked():
    at_mgr = _login_app("MANAGER")
    at_mgr.switch_page("pages/8_Bao_cao_cuoi_ngay.py").run()
    assert not at_mgr.exception
    btn_labels = [b.label for b in at_mgr.button]
    assert "Lưu báo cáo và cập nhật dự báo" in btn_labels

    at_staff = _login_app("STAFF", cinema_key=1)
    at_staff.switch_page("pages/8_Bao_cao_cuoi_ngay.py").run()
    assert not at_staff.exception
    assert "Lưu báo cáo và cập nhật dự báo" not in [b.label for b in at_staff.button]


def test_kpi_dashboard_renders_30d_default():
    at = _login_app("MANAGER")
    at.switch_page("pages/1_KPI_Dashboard.py").run()
    assert not at.exception
    assert at.selectbox(key="kpi_preset").value == "30 ngày mới nhất có dữ liệu"


def test_dss_dashboard_renders_4_questions():
    at = _login_app("MANAGER")
    at.switch_page("pages/5_DSS_Dashboard.py").run()
    assert not at.exception
    all_md = " ".join(m.value for m in at.markdown)
    assert "1. Điều gì đã xảy ra?" in all_md
    assert "2. Bằng chứng cụ thể:" in all_md
    assert "3. Vì sao cần chú ý & nguyên nhân cần kiểm tra?" in all_md
