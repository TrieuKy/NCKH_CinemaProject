"""Account administration inside the V2 portal; manager-only, transactional."""
from __future__ import annotations

import re
from app.operations_portal_access import (
    USERS, TARGET, authorize, require_target, read_transaction, valid_key, unified_research_mode,
)

ROLES = ('MANAGER', 'SUPERVISOR', 'STAFF')


def validate_new_account(username, role, cinema_key, password, confirmation):
    if not isinstance(username, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,50}', username):
        raise ValueError('Tên đăng nhập gồm 1–50 ký tự chữ Latin, số, dấu chấm, gạch dưới hoặc gạch ngang.')
    if role not in ROLES:
        raise ValueError('Vai trò không hợp lệ.')
    if role == 'MANAGER':
        if cinema_key is not None:
            raise ValueError('Manager không gán cố định rạp.')
    elif not valid_key(cinema_key):
        raise ValueError('Supervisor và Staff phải được phân công một rạp.')
    if not isinstance(password, str) or len(password) < 10 or len(password.encode('utf-8')) > 72:
        raise ValueError('Mật khẩu cần ít nhất 10 ký tự và tối đa 72 byte UTF-8.')
    if password != confirmation:
        raise ValueError('Mật khẩu xác nhận không khớp.')
    return ('STAFF' if role == 'SUPERVISOR' else role, role == 'SUPERVISOR')


def _manager(conn, user, *, lock=False):
    """Recheck the live account, not just the session role. Lock on writes."""
    from sqlalchemy import text
    authorize(user, USERS)
    sql = '''SELECT username, role, is_active, password_hash
             FROM cinema_dw.app_user WHERE user_id::text=:uid'''
    if lock:
        sql += ' FOR UPDATE'
    row = conn.execute(text(sql), {'uid': user.user_id}).mappings().one_or_none()
    if not row or row['is_active'] is not True or (not unified_research_mode() and row['role'] != 'MANAGER') or row['username'] != user.username:
        raise PermissionError('Tài khoản không còn hợp lệ. Vui lòng đăng nhập lại.')
    return row


def list_accounts(engine, user):
    authorize(user, USERS)
    from sqlalchemy import text
    with read_transaction(engine) as conn:
        _manager(conn, user)
        return [dict(r) for r in conn.execute(text('''
            SELECT u.username, CASE WHEN u.role='STAFF' AND g.user_id IS NOT NULL
                   THEN 'SUPERVISOR' ELSE u.role END AS portal_role,
                   c.cinema_id, c.cinema_name, u.is_active
            FROM cinema_dw.app_user u
            LEFT JOIN cinema_dw.ops_supervisor_access g ON g.user_id=u.user_id
            LEFT JOIN cinema_dw.dim_cinema c ON c.cinema_key=u.cinema_key
            ORDER BY portal_role,u.username
        ''')).mappings()]


def available_cinemas(engine, user):
    authorize(user, USERS)
    from sqlalchemy import text
    with read_transaction(engine) as conn:
        _manager(conn, user)
        return [dict(r) for r in conn.execute(text('''SELECT cinema_key,cinema_id,cinema_name
            FROM cinema_dw.dim_cinema ORDER BY cinema_id''')).mappings()]


def create_account(engine, user, username, role, cinema_key, password, confirmation, manager_password):
    """Create only, never overwrite. Reauthenticate manager and bind parameters."""
    authorize(user, USERS)
    db_role, grant = validate_new_account(username, role, cinema_key, password, confirmation)
    require_target(engine.url.database)
    if not isinstance(manager_password, str) or not manager_password or len(manager_password.encode('utf-8')) > 72:
        raise PermissionError('Cần xác nhận mật khẩu tài khoản hiện tại.')
    import bcrypt
    from sqlalchemy import text
    hashed = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    with engine.begin() as conn:
        actual = conn.execute(text('SELECT current_database()')).scalar_one()
        if actual != TARGET:
            raise PermissionError('Sai database đích.')
        conn.execute(text("SET LOCAL lock_timeout = '10s'"))
        conn.execute(text("SET LOCAL statement_timeout = '30s'"))
        actor = _manager(conn, user, lock=True)
        try:
            verified = bcrypt.checkpw(manager_password.encode('utf-8'), actor['password_hash'].encode('utf-8'))
        except (ValueError, TypeError, AttributeError):
            verified = False
        if not verified:
            raise PermissionError('Mật khẩu xác nhận không đúng.')
        if cinema_key is not None and conn.execute(text('''SELECT cinema_key FROM cinema_dw.dim_cinema
                WHERE cinema_key=:ck'''), {'ck':cinema_key}).scalar_one_or_none() is None:
            raise ValueError('Rạp không tồn tại.')
        uid = conn.execute(text('''INSERT INTO cinema_dw.app_user
            (username,password_hash,role,cinema_key,is_active)
            VALUES (:u,:p,:r,:ck,TRUE)
            ON CONFLICT (username) DO NOTHING RETURNING user_id'''),
            {'u':username,'p':hashed,'r':db_role,'ck':cinema_key}).scalar_one_or_none()
        if uid is None:
            raise ValueError('Tên đăng nhập đã tồn tại. Không ghi đè tài khoản.')
        if grant:
            conn.execute(text('INSERT INTO cinema_dw.ops_supervisor_access(user_id) VALUES (:uid)'), {'uid':uid})
    return {'username': username, 'role': role, 'cinema_key': cinema_key}


def render_users(engine, user):
    import streamlit as st
    authorize(user, USERS)
    if unified_research_mode():
        return render_unified_users(engine, user)
    st.title('Quản trị hệ thống — Người dùng')
    st.caption('Chỉ Manager được quản trị tài khoản trên database nghiên cứu V2. Không hiển thị mật khẩu hay mã băm.')
    st.subheader('Khởi tạo tài khoản')
    role = st.radio('Vai trò', ROLES, horizontal=True, key='portal_admin_role')
    st.caption({'MANAGER':'Toàn hệ thống, gồm doanh thu và quản trị tài khoản.',
                'SUPERVISOR':'KPI, khuyến nghị, theo dõi và phản hồi của rạp được phân công.',
                'STAFF':'Phản hồi khách hàng của rạp được phân công.'}[role])
    ck = None
    if role != 'MANAGER':
        names = {r['cinema_key']: f"{r['cinema_id']} — {r['cinema_name']}" for r in available_cinemas(engine,user)}
        if not names:
            st.error('Chưa có rạp để phân công.')
            return
        ck = st.selectbox('Rạp được phân công', list(names), format_func=names.get, key='portal_admin_cinema')
    with st.form('portal_admin_create', clear_on_submit=True):
        username = st.text_input('Tên đăng nhập mới', max_chars=50)
        password = st.text_input('Mật khẩu mới (ít nhất 10 ký tự)', type='password')
        confirmation = st.text_input('Nhập lại mật khẩu mới', type='password')
        manager_password = st.text_input('Xác nhận mật khẩu Manager đang đăng nhập', type='password')
        confirmed = st.checkbox('Tôi xác nhận cấp đúng vai trò và phạm vi rạp đã chọn.')
        submitted = st.form_submit_button('Tạo tài khoản', type='primary')
    if submitted:
        if not confirmed:
            st.warning('Cần xác nhận cấp quyền trước khi tạo tài khoản.')
        else:
            try:
                result = create_account(engine,user,username.strip(),role,ck,password,confirmation,manager_password)
                st.success(f"Đã tạo {result['username']} — {result['role']}.")
            except (ValueError, PermissionError) as exc:
                st.warning(str(exc))
            except Exception:
                st.error('Không thể tạo tài khoản. Kiểm tra kết nối và schema V2. Không ghi đè tài khoản cũ.')
    st.subheader('Danh sách tài khoản')
    rows = list_accounts(engine,user)
    st.dataframe([{'Tên đăng nhập':r['username'],'Vai trò':r['portal_role'],
        'Mã rạp':r['cinema_id'] or '—','Rạp':r['cinema_name'] or '—',
        'Trạng thái':'Hoạt động' if r['is_active'] else 'Đã khóa'} for r in rows],
        hide_index=True,use_container_width=True)
    st.caption('Phiên bản này hỗ trợ tạo mới và xem danh sách; chưa hỗ trợ đổi quyền, đặt lại mật khẩu hoặc khóa tài khoản.')


def render_unified_users(engine, user):
    import streamlit as st
    st.caption('Mọi tài khoản đang hoạt động đều có cùng quyền trong ứng dụng nghiên cứu cục bộ.')
    with st.form('unified_create_account', clear_on_submit=True):
        name=st.text_input('Tên đăng nhập mới', max_chars=50)
        password=st.text_input('Mật khẩu mới (ít nhất 10 ký tự)', type='password')
        confirmation=st.text_input('Xác nhận mật khẩu mới', type='password')
        actor_password=st.text_input('Mật khẩu tài khoản đang đăng nhập', type='password')
        confirmed=st.checkbox('Tôi hiểu tài khoản mới có thể truy cập tất cả chức năng.')
        submitted=st.form_submit_button('Tạo tài khoản',type='primary')
    if submitted:
        if not confirmed:
            st.warning('Cần xác nhận phạm vi truy cập.')
        else:
            try:
                result=create_account(engine,user,name.strip(),'MANAGER',None,password,confirmation,actor_password)
                st.success('Đã tạo tài khoản '+result['username'])
            except (ValueError,PermissionError) as exc:
                st.warning(str(exc))
            except Exception:
                st.error('Không thể tạo tài khoản; kiểm tra kết nối database.')
    st.subheader('Danh sách tài khoản')
    st.dataframe([{'Tên đăng nhập':r['username'], 'Trạng thái':'Hoạt động' if r['is_active'] else 'Đã khóa'} for r in list_accounts(engine,user)],hide_index=True,use_container_width=True)
