import pytest
from app.operations_portal_access import PortalUser, USERS, authorize
from app.operations_users import validate_new_account, create_account, list_accounts, available_cinemas

@pytest.mark.parametrize('role,ck,expected', [('MANAGER',None,('MANAGER',False)),('SUPERVISOR',3,('STAFF',True)),('STAFF',2,('STAFF',False))])
def test_valid_roles(role,ck,expected):
    assert validate_new_account('account_1',role,ck,'example-password','example-password') == expected

@pytest.mark.parametrize('name,role,ck,pw,confirmation', [('bad name','STAFF',1,'example-password','example-password'),('name','ADMIN',None,'example-password','example-password'),('name','SUPERVISOR',None,'example-password','example-password'),('name','STAFF',True,'example-password','example-password'),('name','MANAGER',1,'example-password','example-password'),('name','STAFF',1,'short','short'),('name','STAFF',1,'a'*73,'a'*73),('name','STAFF',1,'example-password','different-password')])
def test_invalid_inputs(name,role,ck,pw,confirmation):
    with pytest.raises(ValueError): validate_new_account(name,role,ck,pw,confirmation)

@pytest.mark.parametrize('role',['SUPERVISOR','STAFF','OTHER'])
def test_denied_before_db(role):
    user=PortalUser('u','user',role,3)
    for fn in [list_accounts,available_cinemas]:
        with pytest.raises(PermissionError): fn(None,user)
    with pytest.raises(PermissionError): create_account(None,user,'new','MANAGER',None,'example-password','example-password','example-password')

def test_manager_route():
    assert authorize(PortalUser('m','manager','MANAGER',None),USERS) is None
