import pytest
from scripts.final_operations_acceptance import (guard, TARGET, EXPECTED, check_totals, check_fingerprints, FINGERPRINTS, expect_denied, TABLES)


def test_target():
    guard(TARGET,TARGET)
    for a,b in [('cinema_dw',TARGET),(TARGET,'cinema_dw'),('cinema_dw_test','cinema_dw_test')]:
        with pytest.raises(RuntimeError): guard(a,b)


def test_totals():
    check_totals(EXPECTED)
    with pytest.raises(RuntimeError): check_totals(dict(EXPECTED,admits_proxy=0))


def test_fingerprint():
    data={k:{'sha256':v} for k,v in FINGERPRINTS.items()}
    check_fingerprints(data)
    data['ticket']['sha256']='changed'
    with pytest.raises(RuntimeError): check_fingerprints(data)


def test_denial():
    def denied(): raise PermissionError()
    expect_denied(denied)
    with pytest.raises(RuntimeError): expect_denied(lambda:None)


def test_guard_tables():
    assert len(TABLES)==len(set(TABLES))==6
    assert 'cinema_dw.fact_showtime_summary' in TABLES
    assert 'staging.fnb' in TABLES
    assert 'cinema_dw.ops_recommendation_trial' not in TABLES
