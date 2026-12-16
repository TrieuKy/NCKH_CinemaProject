import pytest
from app.unified_config import TARGET, FLAG, HOME, PAGE_GROUPS, child_environment, assert_runtime, legacy_identity
from app.operations_portal_access import account_to_user, authorize, FINANCE, OPERATIONS, REVIEWS, USERS, PortalUser
from app.operations_users import validate_new_account, _manager


def account(role='STAFF',active=True,granted=False):
    return {'user_id':'actual-user-id','username':'researcher','db_role':role,'cinema_key':3 if role=='STAFF' else None,
            'is_active':active,'granted':granted,'valid_cinema':True,'role':role,'password_hash':'hash'}


def test_environment_isolated():
    original={'DB_NAME':'cinema_dw','CINEMA_DEMO_MODE':'1','TEST_DB_NAME':'cinema_dw_test'}
    child=child_environment(original)
    assert original['DB_NAME']=='cinema_dw' and child['DB_NAME']==TARGET
    assert child[FLAG]=='1' and child['CINEMA_DEMO_MODE']=='0'
    assert child['TEST_DB_NAME']=='cinema_dw_test'
    assert_runtime(child,TARGET,TARGET)


@pytest.mark.parametrize('url,actual',[('cinema_dw',TARGET),(TARGET,'cinema_dw'),('cinema_dw_test','cinema_dw_test')])
def test_refuse_wrong_database(url,actual):
    with pytest.raises(RuntimeError): assert_runtime(child_environment({}),url,actual)


def test_refuse_unconfigured_direct_launch():
    with pytest.raises(RuntimeError): assert_runtime({'DB_NAME':'cinema_dw'})


@pytest.mark.parametrize('role,grant',[('STAFF',False),('STAFF',True),('MANAGER',False)])
def test_equal_access_for_active_users(monkeypatch,role,grant):
    monkeypatch.setenv(FLAG,'1')
    row=account(role,granted=grant)
    user=account_to_user(row)
    assert user.user_id==row['user_id']
    assert legacy_identity(user)=={'user_id':row['user_id'],'username':row['username'],'role':'MANAGER','cinema_key':None}
    for route in (FINANCE,OPERATIONS,REVIEWS,USERS):
        for ck in (None,1,2,3): assert authorize(user,route,ck)==ck


def test_inactive_never_authorized(monkeypatch):
    monkeypatch.setenv(FLAG,'1')
    assert account_to_user(account(active=False)) is None
    assert account_to_user(None) is None
    with pytest.raises(PermissionError): legacy_identity(None)
    with pytest.raises(PermissionError): authorize(None,FINANCE)


def test_legacy_scope_outside_launcher(monkeypatch):
    monkeypatch.delenv(FLAG,raising=False)
    user=account_to_user(account(granted=True))
    assert user.role=='SUPERVISOR' and user.cinema_key==3
    with pytest.raises(PermissionError): authorize(user,FINANCE,3)


def test_route_registry_contains_all_original_pages():
    rows=[row for _,group in PAGE_GROUPS for row in group]
    paths=[r[0] for r in rows]
    assert paths.count(HOME)==1
    assert len(paths)==len(set(paths))==16
    assert len({r[2] for r in rows})==len(rows)
    for i in range(9): assert any(p.startswith(f'pages/{i}_') for p in paths)


def test_new_account_storage_compatibility():
    assert validate_new_account('new_user','MANAGER',None,'example-password','example-password')==('MANAGER',False)


class FakeResult:
    def __init__(self,row): self.row=row
    def mappings(self): return self
    def one_or_none(self): return self.row

class FakeConnection:
    def __init__(self,row): self.row=row
    def execute(self,statement,params):
        assert params=={'uid':'actual-user-id'}
        return FakeResult(self.row)


def test_account_write_rechecks_active_actor_without_role_gate(monkeypatch):
    monkeypatch.setenv(FLAG,'1')
    row=account(); user=account_to_user(row)
    assert _manager(FakeConnection(row),user,lock=True)==row
    with pytest.raises(PermissionError): _manager(FakeConnection({**row,'is_active':False}),user,lock=True)
