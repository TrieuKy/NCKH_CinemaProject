"""Authorization and connection boundary for the isolated V2 research portal."""
from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import dataclass

TARGET = 'cinema_dw_migration_test'
FINANCE = 'finance'
OPERATIONS = 'operations'
REVIEWS = 'reviews'
USERS = 'users'
ROUTES = {
    'MANAGER': frozenset({FINANCE, OPERATIONS, REVIEWS, USERS}),
    'SUPERVISOR': frozenset({OPERATIONS, REVIEWS}),
    'STAFF': frozenset({REVIEWS}),
}


@dataclass(frozen=True)
class PortalUser:
    user_id: str
    username: str
    role: str
    cinema_key: int | None


def unified_research_mode():
    return os.environ.get('CINEMA_UNIFIED_RESEARCH') == '1'


def valid_key(key):
    return type(key) is int and key > 0


def resolve_role(db_role, granted, cinema_key):
    """Compatibility: a scoped STAFF account with a separate grant is a Supervisor."""
    if db_role == 'MANAGER':
        return 'MANAGER'
    if db_role != 'STAFF' or not valid_key(cinema_key):
        raise PermissionError('Vai trò hoặc rạp được phân công không hợp lệ.')
    return 'SUPERVISOR' if granted is True else 'STAFF'


def authorize(user, route, requested=None):
    """Fail closed; return the effective cinema scope before opening a connection."""
    if not isinstance(user, PortalUser) or route not in ROUTES.get(user.role, ()):
        raise PermissionError('Không có quyền truy cập chức năng này.')
    if requested is not None and not valid_key(requested):
        raise PermissionError('Rạp không hợp lệ.')
    if user.role == 'MANAGER':
        return requested
    if not valid_key(user.cinema_key):
        raise PermissionError('Tài khoản chưa được phân công rạp hợp lệ.')
    if requested is not None and requested != user.cinema_key:
        raise PermissionError('Không có quyền xem dữ liệu rạp khác.')
    return user.cinema_key


def require_target(url_db, actual_db=None):
    if url_db != TARGET or (actual_db is not None and actual_db != TARGET):
        raise PermissionError('Cổng V2 chỉ được kết nối database thử nghiệm riêng.')


def create_trial_engine():
    from sqlalchemy import create_engine
    from etl.db import get_engine
    base = get_engine()
    try:
        return create_engine(base.url.set(database=TARGET), pool_pre_ping=True,
                             hide_parameters=True)
    finally:
        base.dispose()


@contextmanager
def read_transaction(engine):
    from sqlalchemy import text
    require_target(engine.url.database)
    with engine.begin() as conn:
        conn.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        actual = conn.execute(text('SELECT current_database()')).scalar_one()
        if actual != TARGET:
            raise PermissionError('Sai database thực tế.')
        conn.execute(text("SET LOCAL statement_timeout = '90s'"))
        yield conn


ACCOUNT_SELECT = '''SELECT u.user_id::text AS user_id,u.username,u.password_hash,
 u.role AS db_role,u.cinema_key,u.is_active,
 EXISTS(SELECT 1 FROM cinema_dw.ops_supervisor_access g WHERE g.user_id=u.user_id) AS granted,
 EXISTS(SELECT 1 FROM cinema_dw.dim_cinema c WHERE c.cinema_key=u.cinema_key) AS valid_cinema
 FROM cinema_dw.app_user u'''


def account_to_user(row):
    if not row or row['is_active'] is not True:
        return None
    # The single-user research interface deliberately gives every active
    # authenticated account the legacy MANAGER capability. No DB role changes.
    if unified_research_mode():
        return PortalUser(row['user_id'], row['username'], 'MANAGER', None)
    if row['db_role'] != 'MANAGER' and row['valid_cinema'] is not True:
        return None
    try:
        role = resolve_role(row['db_role'], row['granted'], row['cinema_key'])
    except PermissionError:
        return None
    return PortalUser(row['user_id'], row['username'], role,
                      None if role == 'MANAGER' else row['cinema_key'])


def authenticate(engine, username, password):
    import bcrypt
    from sqlalchemy import text
    name = username.strip()
    if not name or not password or len(name) > 50 or len(password.encode('utf-8')) > 72:
        return None
    with read_transaction(engine) as conn:
        row = conn.execute(text(ACCOUNT_SELECT+' WHERE u.username=:name'),
                           {'name':name}).mappings().one_or_none()
        user = account_to_user(row)
        if user is None:
            return None
        try:
            valid = bcrypt.checkpw(password.encode('utf-8'), row['password_hash'].encode('utf-8'))
        except (ValueError, TypeError, AttributeError):
            valid = False
        return user if valid else None


def refresh_user(engine, user_id):
    from sqlalchemy import text
    if not isinstance(user_id, str) or not user_id:
        return None
    with read_transaction(engine) as conn:
        row = conn.execute(text(ACCOUNT_SELECT+' WHERE u.user_id::text=:uid'),
                           {'uid':user_id}).mappings().one_or_none()
        return account_to_user(row)
