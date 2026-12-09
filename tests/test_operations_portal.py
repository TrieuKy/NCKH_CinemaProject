from datetime import date,timedelta
import pytest
from app.operations_portal_access import (
    PortalUser, authorize, resolve_role, require_target, account_to_user,
    FINANCE, OPERATIONS, REVIEWS, TARGET,
)
from app.operations_portal_data import period_bounds,compare_days,load_finance,load_operations,load_reviews


def test_manager_can_access_both_workspaces():
    u=PortalUser('m','manager','MANAGER',None)
    assert authorize(u,FINANCE,2)==2
    assert authorize(u,OPERATIONS,1)==1
    assert authorize(u,REVIEWS,3)==3


def test_supervisor_scope_and_finance_denied():
    u=PortalUser('s','supervisor','SUPERVISOR',3)
    assert authorize(u,OPERATIONS)==3
    assert authorize(u,REVIEWS,3)==3
    with pytest.raises(PermissionError): authorize(u,FINANCE,3)
    with pytest.raises(PermissionError): authorize(u,OPERATIONS,1)


def test_staff_not_promoted_without_explicit_grant():
    assert resolve_role('STAFF',False,1)=='STAFF'
    assert resolve_role('STAFF',True,1)=='SUPERVISOR'
    assert resolve_role('MANAGER',False,None)=='MANAGER'
    u=PortalUser('s','staff','STAFF',1)
    with pytest.raises(PermissionError): authorize(u,OPERATIONS,1)
    with pytest.raises(PermissionError): authorize(u,FINANCE,1)
    assert authorize(u,REVIEWS,1)==1


def test_unknown_and_unassigned_fail_closed():
    for role,granted,key in [('ADMIN',True,1),('STAFF',True,None),('STAFF',True,True)]:
        with pytest.raises(PermissionError): resolve_role(role,granted,key)
    with pytest.raises(PermissionError): authorize(PortalUser('s','bad','SUPERVISOR',None),REVIEWS)
    with pytest.raises(PermissionError): authorize(PortalUser('x','bad','OTHER',1),REVIEWS)


def test_inactive_account_and_scope():
    row={'user_id':'s','username':'staff','db_role':'STAFF','granted':True,'cinema_key':3,'is_active':True,'valid_cinema':True}
    assert account_to_user(row).role=='SUPERVISOR'
    assert account_to_user({**row,'is_active':False}) is None
    assert account_to_user({**row,'valid_cinema':False}) is None


def test_database_guard():
    require_target(TARGET,TARGET)
    for url,actual in [('cinema_dw',TARGET),(TARGET,'cinema_dw'),('cinema_dw_test','cinema_dw_test')]:
        with pytest.raises(PermissionError): require_target(url,actual)


def test_reject_before_query_even_without_engine():
    u=PortalUser('s','supervisor','SUPERVISOR',3)
    end=date(2026,9,30)
    with pytest.raises(PermissionError): load_finance(None,u,3,end,7)
    with pytest.raises(PermissionError): load_operations(None,u,2,end,7)
    with pytest.raises(PermissionError): load_reviews(None,u,2,end,end)


def test_period_comparison_requires_all_days_and_flags():
    start,end,prev,prev_end=period_bounds(date(2026,9,30),7)
    assert (start,prev,prev_end)==(date(2026,9,24),date(2026,9,17),date(2026,9,23))
    a=[{'full_date':start+timedelta(days=i)} for i in range(7)]
    b=[{'full_date':prev+timedelta(days=i)} for i in range(7)]
    flags={r['full_date']:(False,False) for r in a+b}
    assert compare_days(a,b,flags,start,prev,7)
    assert not compare_days(a[:-1],b,flags,start,prev,7)
    flags[start]=(True,False)
    assert not compare_days(a,b,flags,start,prev,7)
