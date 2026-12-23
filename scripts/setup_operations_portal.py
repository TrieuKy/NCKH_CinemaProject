"""Provision an isolated portal supervisor without altering existing role enum or accounts."""
from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))

from app.operations_portal_access import TARGET, create_trial_engine, require_target, read_transaction

EXPECTED=(458804,805664,28964511000,241015)


def check_baseline(conn):
    from sqlalchemy import text
    row=conn.execute(text('''SELECT sum(ticket_transactions_raw),sum(admits_proxy),
        sum(fnb_revenue_clean),sum(fnb_invoices) FROM cinema_dw.vw_ops_daily_kpi''')).one()
    if tuple(row)!=EXPECTED:
        raise ValueError('Baseline V2 không khớp. Không cấp quyền trên database này.')


def provision(engine,username,cinema_id,password):
    import bcrypt
    from sqlalchemy import text
    require_target(engine.url.database)
    if not username.strip() or len(username)>50 or len(password)<10 or len(password.encode('utf-8'))>72:
        raise ValueError('Username tối đa 50 ký tự; mật khẩu tối thiểu 10 ký tự và tối đa 72 byte UTF-8.')
    hashed=bcrypt.hashpw(password.encode('utf-8'),bcrypt.gensalt()).decode('utf-8')
    with engine.begin() as conn:
        actual=conn.execute(text('SELECT current_database()')).scalar_one()
        if actual!=TARGET:
            raise PermissionError('Sai database đích.')
        conn.execute(text("SET LOCAL lock_timeout = '10s'"))
        check_baseline(conn)
        ck=conn.execute(text('SELECT cinema_key FROM cinema_dw.dim_cinema WHERE cinema_id=:cid'),
                        {'cid':cinema_id}).scalar_one_or_none()
        if ck is None:
            raise ValueError('Không tìm thấy mã rạp.')
        conn.execute(text('''CREATE TABLE IF NOT EXISTS cinema_dw.ops_supervisor_access(
            user_id uuid PRIMARY KEY REFERENCES cinema_dw.app_user(user_id) ON DELETE CASCADE,
            granted_at timestamp with time zone NOT NULL DEFAULT CURRENT_TIMESTAMP)'''))
        # Never overwrite an existing account or silently change its role/scope.
        if conn.execute(text('SELECT 1 FROM cinema_dw.app_user WHERE username=:u'),{'u':username}).scalar_one_or_none():
            raise ValueError('Username đã tồn tại. Không ghi đè tài khoản.')
        uid=conn.execute(text('''INSERT INTO cinema_dw.app_user(username,password_hash,role,cinema_key,is_active)
            VALUES (:u,:p,'STAFF',:ck,TRUE) RETURNING user_id'''),
            {'u':username,'p':hashed,'ck':ck}).scalar_one()
        conn.execute(text('INSERT INTO cinema_dw.ops_supervisor_access(user_id) VALUES (:uid)'),{'uid':uid})
    return {'status':'PASS_PORTAL_SETUP','database':TARGET,'username':username,'portal_role':'SUPERVISOR','cinema_id':cinema_id}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--username')
    parser.add_argument('--cinema')
    parser.add_argument('--check',action='store_true',help='Read-only verification after setup')
    args=parser.parse_args()
    if not args.check and (not args.username or not args.cinema):
        parser.error('Cần --username và --cinema, hoặc --check.')
    engine=create_trial_engine()
    try:
        if args.check:
            from sqlalchemy import text
            with read_transaction(engine) as conn:
                check_baseline(conn)
                n=conn.execute(text('''SELECT count(*) FROM cinema_dw.ops_supervisor_access g
                    JOIN cinema_dw.app_user u USING(user_id)
                    WHERE u.role='STAFF' AND u.is_active AND u.cinema_key IS NOT NULL''')).scalar_one()
            print(json.dumps({'status':'PASS_PORTAL_CHECK','database':TARGET,'active_supervisors':n}))
        else:
            pwd=getpass.getpass('Mật khẩu Supervisor mới: ')
            if pwd!=getpass.getpass('Nhập lại mật khẩu: '):
                raise ValueError('Mật khẩu xác nhận không khớp.')
            print(json.dumps(provision(engine,args.username.strip(),args.cinema.strip().upper(),pwd),ensure_ascii=False,indent=2))
    except (ValueError,PermissionError) as exc:
        print('STOP:',exc,file=sys.stderr)
        return 1
    except Exception as exc:
        # Do not print SQL parameters or credentials.
        print('STOP: lỗi kết nối hoặc SQL; loại lỗi:',type(exc).__name__,file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    return 0

if __name__=='__main__':
    sys.exit(main())
