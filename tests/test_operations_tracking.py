from app.operations_tracking import evaluate, scoped, safe_snapshot
from app.operations_portal_access import PortalUser
import pytest


def data(spp=30000, anomaly='.01', n=150):
    return {'spp_proxy':spp,'ticket_anomaly_rate':anomaly,'fnb_anomaly_rate':'.01','ticket_transactions_clean':n}


def test_increase():
    result=evaluate(data(),data(33000),True,'SPP')
    assert result['status']=='OBSERVED_INCREASE'
    assert float(result['relative_pct'])==10

@pytest.mark.parametrize('after,comparable',[(data(anomaly='.04'),True),(data(n=10),True),(data(),False)])
def test_hold(after,comparable):
    assert evaluate(data(),after,comparable,'SPP')['status']=='INSUFFICIENT_EVIDENCE'


def test_scope():
    supervisor=PortalUser('u','user','SUPERVISOR',3)
    assert scoped(supervisor,3)==3
    with pytest.raises(PermissionError): scoped(supervisor,1)
    with pytest.raises(PermissionError): scoped(PortalUser('s','staff','STAFF',3),3)


def test_snapshot_excludes_revenue():
    assert 'fnb_revenue_clean' not in safe_snapshot({'fnb_revenue_clean':100,'spp_proxy':5})
