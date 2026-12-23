"""Historical replay tracking, isolated V2 only. No claim of actual intervention."""
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
import json
from uuid import uuid4

from app.operations_portal_access import (OPERATIONS, TARGET, ACCOUNT_SELECT, account_to_user,
                                          authorize, require_target, read_transaction)
from app.operations_portal_data import _daily, _flags, _mix, _attach_mix, compare_days, period_bounds
from core.operations import aggregate_kpis
from core.recommendations import recommend
from core.fnb_behavior import eligible_special_ids

METRIC = {'SPP':'spp_proxy','ADMITS':'admits_proxy','ATP':'atp'}
SAFE = ('spp_proxy','admits_proxy','atp','attach_rate','premium_rate','flavor_upgrade_rate',
        'addon_rate','combo_penetration','mkt_mix_rate','movie_mix_rate','ticket_anomaly_rate',
        'fnb_anomaly_rate','ticket_transactions_clean','fnb_invoices','combo_invoices',
        'standard_combo_invoices','eligible_combo_units')
DDL = '''CREATE TABLE IF NOT EXISTS cinema_dw.ops_recommendation_trial (
 trial_id uuid PRIMARY KEY, cinema_key integer NOT NULL REFERENCES cinema_dw.dim_cinema(cinema_key),
 created_by uuid NOT NULL REFERENCES cinema_dw.app_user(user_id), created_at timestamptz NOT NULL DEFAULT now(),
 baseline_end date NOT NULL, days integer NOT NULL CHECK(days IN (7,14,28)),
 code text NOT NULL, kpi text NOT NULL CHECK(kpi IN ('SPP','ADMITS','ATP')),
 action text NOT NULL, reason text NOT NULL, note text NOT NULL CHECK(length(note) BETWEEN 1 AND 1000),
 baseline jsonb NOT NULL, evaluation jsonb, evaluated_at timestamptz,
 CHECK ((evaluation IS NULL) = (evaluated_at IS NULL)),
 UNIQUE(cinema_key,baseline_end,days,code)
)'''


def scoped(user, ck):
    result=authorize(user,OPERATIONS,ck)
    if result is None: raise PermissionError('Cần chọn rạp.')
    return result


def safe_snapshot(kpis):
    return {k: str(kpis[k]) if kpis.get(k) is not None else None for k in SAFE}


def evaluate(before, after, comparable, kpi):
    key=METRIC[kpi]
    a,b=before.get(key),after.get(key)
    quality=all(x.get(k) is not None and Decimal(str(x[k])) <= Decimal('.03')
                for x in (before,after) for k in ('ticket_anomaly_rate','fnb_anomaly_rate'))
    enough=all(Decimal(str(x.get('ticket_transactions_clean') or 0))>=100 for x in (before,after))
    if not comparable or not quality or not enough or a is None or b is None or Decimal(str(a))<=0:
        return {'status':'INSUFFICIENT_EVIDENCE','delta':None,'relative_pct':None}
    a,b=Decimal(str(a)),Decimal(str(b))
    return {'status':'OBSERVED_INCREASE' if b>a else 'OBSERVED_DECREASE' if b<a else 'OBSERVED_UNCHANGED',
            'delta':str(b-a),'relative_pct':str((b-a)/a*100)}


@contextmanager
def write_transaction(engine,user,ck):
    from sqlalchemy import text
    ck=scoped(user,ck)
    require_target(engine.url.database)
    with engine.begin() as conn:
        require_target(engine.url.database,conn.execute(text('SELECT current_database()')).scalar_one())
        conn.execute(text("SET LOCAL lock_timeout='10s'"))
        conn.execute(text("SET LOCAL statement_timeout='90s'"))
        # Prevent role/grant changes and ETL during the scoped write.
        conn.execute(text('LOCK TABLE cinema_dw.app_user, cinema_dw.ops_supervisor_access, cinema_dw.fact_ticket, cinema_dw.fact_fnb, cinema_dw.dim_date, cinema_dw.dim_product IN SHARE MODE'))
        row=conn.execute(text(ACCOUNT_SELECT+' WHERE u.user_id::text=:uid'),{'uid':user.user_id}).mappings().one_or_none()
        live=account_to_user(row)
        if live != user: raise PermissionError('Quyền truy cập đã thay đổi.')
        scoped(live,ck)
        yield conn


def record_trial(engine,user,ck,end,days,code,note,targets,service_ready,campaign_ready):
    from sqlalchemy import text
    ck=scoped(user,ck)
    note=note.strip()
    if not 1<=len(note)<=1000: raise ValueError('Mô tả giả định cần 1–1000 ký tự.')
    start,end,prev,prev_end=period_bounds(end,days)
    with write_transaction(engine,user,ck) as conn:
        cur,ref=_daily(conn,ck,start,end),_daily(conn,ck,prev,prev_end)
        a,b=aggregate_kpis(cur),aggregate_kpis(ref)
        _attach_mix(a,_mix(conn,ck,start,end)); _attach_mix(b,_mix(conn,ck,prev,prev_end))
        comparable=compare_days(cur,ref,_flags(conn,prev,end),start,prev,days)
        verified_campaign={}
        for group,prefix in [('MKT','MKT'),('MOVIE','MOV')]:
            c=[{x for x in eligible_special_ids(start+timedelta(days=i)) if x.startswith(prefix)} for i in range(days)]
            r=[{x for x in eligible_special_ids(prev+timedelta(days=i)) if x.startswith(prefix)} for i in range(days)]
            verified_campaign[group]=campaign_ready.get(group) is True and any(c) and c==r
        advice=recommend(a,b,comparable=comparable,targets=targets,service_ready=service_ready,campaign_ready=verified_campaign)
        item=next((x for x in advice if x['code']==code and x['status']=='TRIAL' and x['kpi'] in METRIC),None)
        if item is None: raise ValueError('Khuyến nghị không đủ điều kiện thử nghiệm.')
        snapshot={'metrics':safe_snapshot(a),'reference':safe_snapshot(b),'targets':{k:str(v) for k,v in targets.items()},
                  'service_ready':service_ready,'campaign_ready':verified_campaign,'policy':'V1'}
        uid=str(uuid4())
        result=conn.execute(text('''INSERT INTO cinema_dw.ops_recommendation_trial
          (trial_id,cinema_key,created_by,baseline_end,days,code,kpi,action,reason,note,baseline)
          VALUES (CAST(:id AS uuid),:ck,CAST(:uid AS uuid),:end,:days,:code,:kpi,:action,:reason,:note,CAST(:base AS jsonb))
          ON CONFLICT(cinema_key,baseline_end,days,code) DO NOTHING RETURNING trial_id'''),
          {'id':uid,'ck':ck,'uid':user.user_id,'end':end,'days':days,'code':code,'kpi':item['kpi'],
           'action':item['action'],'reason':item['reason'],'note':note,'base':json.dumps(snapshot)})
        if result.scalar_one_or_none() is None: raise ValueError('Kịch bản này đã được ghi nhận.')
    return uid


def list_trials(engine,user,ck):
    from sqlalchemy import text
    ck=scoped(user,ck)
    with read_transaction(engine) as conn:
        return [dict(x) for x in conn.execute(text('''SELECT trial_id::text AS trial_id,baseline_end,days,code,kpi,action,reason,note,
          baseline,evaluation,created_at,evaluated_at FROM cinema_dw.ops_recommendation_trial
          WHERE cinema_key=:ck ORDER BY created_at DESC LIMIT 100'''),{'ck':ck}).mappings()]


def evaluate_trial(engine,user,ck,trial_id):
    from sqlalchemy import text
    ck=scoped(user,ck)
    with write_transaction(engine,user,ck) as conn:
        row=conn.execute(text('''SELECT * FROM cinema_dw.ops_recommendation_trial
          WHERE trial_id::text=:id AND cinema_key=:ck FOR UPDATE'''),{'id':trial_id,'ck':ck}).mappings().one_or_none()
        if row is None: raise PermissionError('Không tìm thấy kịch bản trong rạp được phép.')
        if row['evaluation'] is not None: return row['evaluation']
        end,days=row['baseline_end'],row['days']; start=end-timedelta(days=days-1)
        next_start,next_end=end+timedelta(days=1),end+timedelta(days=days)
        before,after=_daily(conn,ck,start,end),_daily(conn,ck,next_start,next_end)
        if len(after)!=days: return {'status':'PENDING_DATA'}
        a,b=aggregate_kpis(before),aggregate_kpis(after)
        _attach_mix(a,_mix(conn,ck,start,end)); _attach_mix(b,_mix(conn,ck,next_start,next_end))
        if safe_snapshot(a)!=row['baseline']['metrics']: return {'status':'BASELINE_CHANGED'}
        comparable=compare_days(after,before,_flags(conn,start,next_end),next_start,start,days)
        # Campaign eligibility must also match for campaign-related trials.
        if row['code'] in ('SPP_MKT','SPP_MOVIE'):
            prefix='MKT' if row['code']=='SPP_MKT' else 'MOV'
            comparable=comparable and all({x for x in eligible_special_ids(start+timedelta(days=i)) if x.startswith(prefix)}=={x for x in eligible_special_ids(next_start+timedelta(days=i)) if x.startswith(prefix)} for i in range(days))
        outcome=evaluate(row['baseline']['metrics'],safe_snapshot(b),comparable,row['kpi'])
        outcome.update(after=safe_snapshot(b),start=next_start.isoformat(),end=next_end.isoformat(),comparable=comparable,classification='HISTORICAL_REPLAY_NOT_CAUSAL')
        conn.execute(text('''UPDATE cinema_dw.ops_recommendation_trial SET evaluation=CAST(:e AS jsonb),evaluated_at=now()
          WHERE trial_id::text=:id AND cinema_key=:ck'''),{'e':json.dumps(outcome),'id':trial_id,'ck':ck})
        return outcome
