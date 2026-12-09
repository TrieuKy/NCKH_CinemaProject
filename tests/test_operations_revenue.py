from datetime import date
import pytest
from app.operations_portal_access import PortalUser
from app.operations_revenue import manager_scope,rfm_data,forecast_data,scenario,historical_dss

@pytest.mark.parametrize('role',['STAFF','SUPERVISOR','OTHER'])
def test_revenue_denied_before_db(role):
    u=PortalUser('u','name',role,1)
    for loader in (rfm_data,forecast_data,historical_dss):
        with pytest.raises(PermissionError): loader(None,u,1)
    with pytest.raises(PermissionError): scenario(None,u,1,date(2026,9,30),7)

def test_manager_scope():
    u=PortalUser('u','name','MANAGER',None)
    assert manager_scope(u,1)==1
    with pytest.raises(PermissionError): manager_scope(u,None)
