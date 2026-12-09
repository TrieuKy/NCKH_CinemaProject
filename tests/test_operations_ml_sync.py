import pytest
from scripts.sync_operations_ml import guard, fingerprint, validate_baseline, EXPECTED, TARGET, SOURCE

def test_guard():
    guard(TARGET,TARGET,TARGET)
    guard(SOURCE,SOURCE,SOURCE)
    with pytest.raises(RuntimeError): guard(SOURCE,TARGET,TARGET)
    with pytest.raises(RuntimeError): guard(SOURCE,SOURCE,TARGET)

def test_baseline():
    validate_baseline(EXPECTED)
    with pytest.raises(RuntimeError): validate_baseline((1,2,3,4))

def test_fingerprint():
    assert fingerprint([('abc',)]) == fingerprint(iter([('abc',)]))
    assert fingerprint([('ab',),('c',)]) != fingerprint([('a',),('bc',)])
    assert fingerprint([('abc',)])['rows']==1
