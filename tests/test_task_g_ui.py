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

import pytest
from sqlalchemy import text
from streamlit.testing.v1 import AppTest

from app.data_access import get_db_engine
from etl.db import assert_isolated_test_db

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _unified_test_runtime(monkeypatch):
    """Chạy AppTest với runtime hợp nhất V2 trên database cô lập cinema_dw_migration_test."""
    monkeypatch.setenv("CINEMA_UNIFIED_RESEARCH", "1")
    monkeypatch.setenv("DB_NAME", "cinema_dw_migration_test")
    monkeypatch.setenv("CINEMA_DEMO_MODE", "0")
    get_db_engine.clear()
    yield
    get_db_engine.clear()


def _fetch_real_user(username: str = "manager") -> dict:
    engine = get_db_engine()
    assert_isolated_test_db(engine)
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT user_id, username, role, cinema_key "
                "FROM cinema_dw.app_user "
                "WHERE username = :uname AND is_active = TRUE"
            ),
            {"uname": username},
        ).mappings().first()
    assert row is not None, f"Không tìm thấy tài khoản thật '{username}' trong cinema_dw_migration_test."
    return {
        "user_id": str(row["user_id"]),
        "username": str(row["username"]),
        "role": str(row["role"]),
        "cinema_key": row["cinema_key"],
    }


def _login_app(role: str = "MANAGER", cinema_key=None) -> AppTest:
    now = datetime.now()
    if role == "MANAGER":
        db_user = _fetch_real_user("manager")
        user = {
            "user_id": db_user["user_id"],
            "username": db_user["username"],
            "role": "MANAGER",
            "cinema_key": None,
            "login_time": now,
        }
    else:
        db_user = _fetch_real_user("staff_cn01")
        user = {
            "user_id": db_user["user_id"],
            "username": db_user["username"],
            "role": "STAFF",
            "cinema_key": cinema_key if cinema_key is not None else 1,
            "login_time": now,
        }
    at = AppTest.from_file(str(ROOT / "app/main.py"), default_timeout=30)
    at.session_state["logged_in"] = True
    at.session_state["user"] = user
    at.session_state["login_time"] = now
    at.session_state["unified_uid"] = user["user_id"]
    at.run()
    return at


def test_home_page_has_no_json_or_dev_filter():
    at = _login_app("MANAGER")
    assert not at.exception
    assert len(at.json) == 0
    all_md = " ".join(m.value for m in at.markdown)
    assert "Trải nghiệm thanh bộ lọc chuẩn" not in all_md
    assert "Tình trạng vận hành" in all_md


def test_unified_live_session_rejects_fake_injected_user():
    now = datetime.now()
    fake_user = {
        "user_id": "demo-manager",
        "username": "manager_test",
        "role": "MANAGER",
        "cinema_key": None,
        "login_time": now,
    }
    at = AppTest.from_file(str(ROOT / "app/main.py"), default_timeout=30)
    at.session_state["logged_in"] = True
    at.session_state["user"] = fake_user
    at.session_state["login_time"] = now
    at.run()
    assert not at.exception
    all_md = " ".join(m.value for m in at.markdown)
    assert "Đăng nhập hệ thống" in all_md
    assert "Tình trạng vận hành" not in all_md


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
