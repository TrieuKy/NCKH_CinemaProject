"""
tests/test_manager_ux.py
------------------------
Kiểm thử UX thân thiện cho quản lý (Task F):
- Từ điển KPI dùng nhãn tiếng Việt dễ hiểu, không gây hiểu nhầm.
- Tooltip / attention_box thoát HTML an toàn.
- Các trang nghiệp vụ mở được bình thường qua Streamlit AppTest cho MANAGER.
- Trang Phản hồi khách hàng (4_Review_Analytics.py) hiển thị 3 tab và ẩn nút đồng bộ Google Maps với STAFF.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from app.ui.components import KPI_DICTIONARY, attention_box

ROOT = Path(__file__).resolve().parents[1]


def test_kpi_dictionary_manager_first_labels() -> None:
    assert KPI_DICTIONARY["atp"]["name"] == "Giá vé trung bình"
    assert KPI_DICTIONARY["occupancy"]["name"] == "Tỷ lệ lấp đầy ghế"
    assert KPI_DICTIONARY["fnb_attach_rate"]["name"] == "Tỷ lệ giao dịch mua bắp nước"
    assert "hóa đơn" in KPI_DICTIONARY["fnb_attach_rate"]["tooltip"].lower()


def test_attention_box_escapes_html() -> None:
    captured: list[str] = []
    with patch.object(st, "markdown", side_effect=lambda body, **kw: captured.append(str(body))):
        attention_box(["<script>alert(1)</script>"], title="<b>Chú ý</b>")
    joined = "\n".join(captured)
    assert "<script>" not in joined
    assert "&lt;script&gt;" in joined
    assert "&lt;b&gt;Chú ý&lt;/b&gt;" in joined


def test_review_analytics_3_tabs_and_staff_sync_hidden() -> None:
    staff = {
        "user_id": "u-staff",
        "username": "staff_cn01",
        "role": "STAFF",
        "cinema_key": 1,
        "login_time": datetime.now(),
    }
    at = AppTest.from_file(str(ROOT / "app/main.py"), default_timeout=30)
    at.session_state["logged_in"] = True
    at.session_state["user"] = staff
    at.session_state["login_time"] = staff["login_time"]
    at.run()
    at.switch_page("pages/4_Review_Analytics.py").run()
    assert not at.exception
    assert len(at.tabs) == 3
    all_btn_labels = [b.label for b in at.button]
    assert "Cập nhật đánh giá từ Google Maps" not in all_btn_labels


def test_manager_can_open_all_redesigned_pages() -> None:
    mgr = {
        "user_id": "u-mgr",
        "username": "mgr_01",
        "role": "MANAGER",
        "cinema_key": None,
        "login_time": datetime.now(),
    }
    pages = [
        "pages/1_KPI_Dashboard.py",
        "pages/2_RFM_Segmentation.py",
        "pages/3_Forecasting.py",
        "pages/4_Review_Analytics.py",
        "pages/5_DSS_Dashboard.py",
        "pages/6_What_If_Analysis.py",
    ]
    for pg in pages:
        at = AppTest.from_file(str(ROOT / "app/main.py"), default_timeout=30)
        at.session_state["logged_in"] = True
        at.session_state["user"] = mgr
        at.session_state["login_time"] = mgr["login_time"]
        at.run()
        at.switch_page(pg).run()
        assert not at.exception, f"Lỗi khi mở {pg}: {at.exception}"
