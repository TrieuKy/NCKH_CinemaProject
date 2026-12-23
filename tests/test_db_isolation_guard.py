"""
tests/test_db_isolation_guard.py
--------------------------------
Kiểm thử bảo vệ cô lập cơ sở dữ liệu kiểm thử (G.11.1):
- Fail-closed guard chặn chạy test ghi/xóa trên DB vận hành `cinema_dw`.
- Cho phép chạy trên DB cô lập `cinema_dw_test`.
"""

from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace
import pytest
from sqlalchemy import create_engine

from etl.db import assert_isolated_test_db, get_engine, get_test_engine


def test_fail_closed_guard_blocks_operational_cinema_dw():
    op_engine = create_engine("postgresql+psycopg2://postgres:dummy@localhost:5000/cinema_dw")
    with pytest.raises(RuntimeError, match="FAIL-CLOSED GUARD"):
        assert_isolated_test_db(op_engine)


def test_fail_closed_guard_blocks_non_test_database_name():
    other_engine = create_engine("postgresql+psycopg2://postgres:dummy@localhost:5000/cinema_bi")
    with pytest.raises(RuntimeError, match="FAIL-CLOSED GUARD"):
        assert_isolated_test_db(other_engine)


def test_fail_closed_guard_checks_actual_current_database():
    # URL nói test nhưng current_database() trả về cinema_dw -> vẫn phải chặn
    fake_conn = SimpleNamespace(
        execute=lambda *a, **kw: SimpleNamespace(scalar=lambda: "cinema_dw")
    )
    fake_engine = SimpleNamespace(
        url=SimpleNamespace(database="cinema_dw_test"),
        connect=lambda: nullcontext(fake_conn),
    )
    with pytest.raises(RuntimeError, match="FAIL-CLOSED GUARD"):
        assert_isolated_test_db(fake_engine)


def test_get_test_engine_connects_to_isolated_test_db(isolated_db_engine):
    db_name = assert_isolated_test_db(isolated_db_engine)
    assert db_name == "cinema_dw_test"
    # get_engine() trong phiên pytest cũng phải trỏ vào cinema_dw_test
    eng = get_engine()
    assert assert_isolated_test_db(eng) == "cinema_dw_test"
    assert assert_isolated_test_db(get_test_engine()) == "cinema_dw_test"
