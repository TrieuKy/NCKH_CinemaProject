import pytest
from etl.fnb_migration import TARGET, EXPECTED, check_target, check_stats, check_baseline

@pytest.mark.parametrize('url,actual', [('cinema_dw',TARGET),(TARGET,'cinema_dw'),('cinema_dw_test','cinema_dw_test')])
def test_wrong_target(url,actual):
    with pytest.raises(ValueError): check_target(url,actual)

def test_target():
    check_target(TARGET,TARGET)

def test_stats():
    check_stats(EXPECTED)
    with pytest.raises(ValueError): check_stats(dict(EXPECTED,fnb_lines=1))

def test_baseline():
    with pytest.raises(ValueError): check_baseline({'counts':{'cinema_dw.fact_fnb':{'rows':1,'transactions':1}}})
