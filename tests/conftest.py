"""
tests/conftest.py
-----------------
Cấu hình cô lập cơ sở dữ liệu kiểm thử cho toàn bộ pytest suite:
- Mặc định trỏ DB_NAME sang `cinema_dw_test` (hoặc `TEST_DB_NAME`) thay vì `cinema_dw`.
- Cung cấp fixture `isolated_db_engine` có fail-closed guard (`assert_isolated_test_db`).
"""

from __future__ import annotations

import os
import pytest

from etl.db import DEFAULT_TEST_DB_NAME, assert_isolated_test_db, get_test_engine


def pytest_configure(config):
    """Đảm bảo mọi cuộc gọi get_engine() trong pytest đều đi vào DB kiểm thử cô lập."""
    test_db = os.getenv("TEST_DB_NAME", DEFAULT_TEST_DB_NAME).strip() or DEFAULT_TEST_DB_NAME
    if test_db.lower() == "cinema_dw":
        raise RuntimeError(
            "FAIL-CLOSED GUARD: TEST_DB_NAME không được phép là 'cinema_dw'."
        )
    os.environ["DB_NAME"] = test_db


@pytest.fixture(scope="session")
def isolated_db_engine():
    """Engine kết nối tới DB kiểm thử cô lập, đã qua fail-closed guard."""
    eng = get_test_engine()
    assert_isolated_test_db(eng)
    return eng
