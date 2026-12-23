"""Final acceptance of the frozen historical V2 research clone. No retraining.
Optional explicit truncate protection; no promotion or replacement of source DB.
"""
from __future__ import annotations
import argparse
import json
import hashlib
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TARGET = 'cinema_dw_migration_test'
SOURCE = 'cinema_dw'
LOCK_ID = 8492019283748291
TABLES = ('staging.ticket', 'staging.fnb', 'cinema_dw.fact_ticket',
          'cinema_dw.fact_fnb', 'cinema_dw.fact_showtime_summary',
          'cinema_dw.fact_daily_cinema_summary')
TRIGGER = 'ops_v2_no_truncate'
FUNCTION = 'cinema_dw.ops_v2_reject_truncate'
EXPECTED = {'ticket_transactions_raw':458804, 'ticket_transactions_clean':451932,
            'admits_proxy':805664, 'fnb_invoices':241015, 'fnb_revenue_clean':28964511000,
            'fnb_lines_raw':321162, 'fnb_anomaly_lines':4852}
FINGERPRINTS = {
 'ticket':'c0386a6c5f460e1941ba48bca37c535f6d3086689fae1248f5ff75ae6bbc9942',
 'showtime':'ab1c66d62d35fe24468afa638abbc0869a6b4a0fdd10ff944bba78e515ded7fc',
 'forecast_input':'36d677e2f71f983883911402d80d6903d380edd3f35d38d629f2fb4572130667',
 'review_raw':'3c1aa2bf3d15ba694ccb8456bcf74e6e638871ef31497b30efd22713985b5a9f',
 'review_nlp':'8bc9d307c9b7186416f68a93ba6dde89c540a06a234f3501be13507c284e8ac4',
}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def guard(url, actual):
    require(url == TARGET and actual == TARGET, 'Only the isolated V2 clone is permitted')


def check_totals(totals):
    for key,value in EXPECTED.items():
        require(totals.get(key) == value, f'KPI mismatch: {key}')


def check_fingerprints(snapshot):
    for key, expected in FINGERPRINTS.items():
        require(snapshot.get(key,{}).get('sha256') == expected, f'Source fingerprint changed: {key}')


CSV_HASHES = {
    'data/staging_ticket.csv':'f4dabf09ce56509a526b23704f7958d1b5cff94a8a18d6259eed75c801c07a2e',
    'data/operations_v2/staging_fnb.csv':'871dc4aad3ba029a0ed62439af5433132d7a03760933496dc64afb1283fd0b89',
}


def check_csv_files(root=ROOT):
    result={}
    for relative, expected in CSV_HASHES.items():
        with (root/relative).open('rb') as f:
            actual=hashlib.file_digest(f,'sha256').hexdigest()
        require(actual==expected,f'CSV differs from accepted preflight: {relative}')
        result[relative]=actual
    return result


def expect_denied(fn, *args):
    try:
        fn(*args)
    except PermissionError:
        return
    raise RuntimeError('Authorization regression: expected denial')


def check_database(engine):
    from sqlalchemy import text
    from app.operations_portal_access import read_transaction
    from core.operations import aggregate_kpis
    from scripts.sync_operations_ml import snapshots
    check_fingerprints(snapshots(engine,TARGET))
    with read_transaction(engine) as conn:
        guard(engine.url.database, conn.execute(text('SELECT current_database()')).scalar_one())
        def scalar(sql): return conn.execute(text(sql)).scalar_one()
        def row(sql): return tuple(conn.execute(text(sql)).one())
        daily = list(conn.execute(text('SELECT * FROM cinema_dw.vw_ops_daily_kpi')).mappings())
        require(len(daily)==1095,'Daily grain mismatch')
        totals=aggregate_kpis(daily); check_totals(totals)
        require(row('''SELECT count(*),count(DISTINCT txn_id),sum(line_amount) FROM cinema_dw.fact_fnb''')==(321162,246951,29621422000),'F&B raw mismatch')
        require(row('''SELECT count(*),count(DISTINCT txn_id),sum(line_amount) FROM staging.fnb''')==(321162,246951,29621422000),'F&B staging mismatch')
        require(row('SELECT count(*),count(DISTINCT txn_id) FROM staging.ticket')==(458804,458804),'Ticket staging mismatch')
        # Compare each F&B line to mapped dimension keys and source values, not just totals.
        require(scalar('''SELECT count(*) FROM staging.fnb s
          JOIN cinema_dw.fact_fnb f ON f.fnb_line_id=s.fnb_line_id
          JOIN cinema_dw.dim_product p ON p.product_key=f.product_key
          JOIN cinema_dw.dim_date d ON d.date_key=f.date_key
          JOIN cinema_dw.dim_time tm ON tm.time_key=f.time_key
          JOIN cinema_dw.dim_cinema c ON c.cinema_key=f.cinema_key
          JOIN cinema_dw.dim_customer cu ON cu.customer_key=f.customer_key
          JOIN cinema_dw.dim_channel ch ON ch.channel_key=f.channel_key
          WHERE s.txn_id=f.txn_id AND s.product_id=p.product_id AND s.sale_date::date=d.full_date
          AND s.sale_time::time=tm.time_of_day AND s.cinema_id=c.cinema_id
          AND s.customer_id=cu.customer_id AND s.channel_code=ch.channel_code
          AND s.qty=f.qty AND s.unit_price=f.unit_price AND s.line_amount=f.line_amount
          AND s.is_anomaly=f.is_anomaly AND coalesce(s.anomaly_type,'')=coalesce(f.anomaly_type,'')''')==321162,'F&B staging/fact mapping mismatch')
        require(scalar('SELECT count(DISTINCT fnb_line_id) FROM staging.fnb')==321162,'Duplicate staging lines')
        require(scalar('SELECT count(*) FROM cinema_dw.vw_ops_product_catalog WHERE is_v2')==27,'V2 catalog mismatch')
        require(scalar('SELECT count(*) FROM cinema_dw.dim_product')==35,'Catalog size mismatch')
        require(scalar('SELECT count(*) FROM cinema_dw.vw_ops_fnb_line WHERE NOT is_v2')==0,'Legacy products present')
        require(scalar('SELECT sum(revenue) FROM cinema_dw.vw_ops_product_mix')==totals['fnb_revenue_clean'],'Product mix mismatch')
        require(scalar('SELECT sum(combo_invoices) FROM cinema_dw.vw_ops_combo_mix')==totals['combo_invoices'],'Combo mix mismatch')
        require(scalar('SELECT sum(eligible_units) FROM cinema_dw.vw_ops_flavor_analysis')==totals['eligible_combo_units'],'Flavor denominator mismatch')
        require(scalar('SELECT sum(upgraded_units) FROM cinema_dw.vw_ops_flavor_analysis')==totals['upgraded_combo_units'],'Flavor numerator mismatch')
        require(row("SELECT count(*),sum(fnb_txns),sum(fnb_revenue) FROM cinema_dw.fact_daily_cinema_summary WHERE source='MOCK' AND is_locked")==(1095,246951,29621422000),'Daily summary mismatch')
        require(scalar('SELECT count(*) FROM cinema_dw.fact_daily_cinema_summary')==1095,'Unexpected daily summary')
        require(row('''SELECT (SELECT count(*) FROM cinema_dw.rfm_result),
          (SELECT count(*) FROM cinema_dw.rfm_cluster_profile),
          (SELECT sum(customer_count) FROM cinema_dw.rfm_cluster_profile)''')==(14491,3,14491),'RFM V2 count mismatch')
        require(scalar("SELECT count(*) FROM cinema_dw.model_metrics WHERE model_name='rfm_kmeans' AND metric_name='silhouette_k3' AND abs(metric_value-0.4331)<0.0001")==1,'RFM silhouette mismatch')
        require(scalar('''SELECT count(*) FROM cinema_dw.ops_supervisor_access g JOIN cinema_dw.app_user u USING(user_id)
          JOIN cinema_dw.dim_cinema c USING(cinema_key) WHERE u.role='STAFF' AND u.is_active''')>=1,'No active scoped supervisor')
        trials=scalar('SELECT count(*) FROM cinema_dw.ops_recommendation_trial')
        require(scalar("SELECT count(*) FROM cinema_dw.ops_recommendation_trial WHERE evaluation IS NOT NULL AND evaluation->>'classification' IS DISTINCT FROM 'HISTORICAL_REPLAY_NOT_CAUSAL'")==0,'Unexpected trial classification')
    return {'daily_rows':len(daily),'spp_proxy':str(totals['spp_proxy']), 'rfm_customers':14491,'rfm_clusters':3,'historical_trials':trials,'source_fingerprints_match_checkpoint':True}


def smoke(engine):
    from sqlalchemy import text
    from app.operations_portal_access import read_transaction, ACCOUNT_SELECT, account_to_user, refresh_user
    from app.operations_portal_data import load_operations, load_finance, load_reviews
    from app.operations_revenue import rfm_data, forecast_data, scenario, historical_dss
    from app.operations_tracking import list_trials
    with read_transaction(engine) as conn:
        users=[account_to_user(r) for r in conn.execute(text(ACCOUNT_SELECT+' WHERE u.is_active')).mappings()]
        keys=[r[0] for r in conn.execute(text('SELECT cinema_key FROM cinema_dw.dim_cinema ORDER BY cinema_key'))]
    manager=next((u for u in users if u and u.role=='MANAGER'),None)
    supervisor=next((u for u in users if u and u.role=='SUPERVISOR'),None)
    require(manager is not None and supervisor is not None and len(keys)==3,'Missing test roles/cinemas')
    require(refresh_user(engine,manager.user_id)==manager and refresh_user(engine,supervisor.user_id)==supervisor,'Account refresh failed')
    ck=supervisor.cinema_key; other=next(k for k in keys if k!=ck); end=date(2026,9,30)
    expect_denied(load_finance,engine,supervisor,ck,end,7)
    expect_denied(load_operations,engine,supervisor,other,end,7)
    expect_denied(load_reviews,engine,supervisor,other,date(2025,10,1),end)
    expect_denied(rfm_data,engine,supervisor,ck)
    expect_denied(forecast_data,engine,supervisor,ck)
    expect_denied(scenario,engine,supervisor,ck,end,7)
    expect_denied(historical_dss,engine,supervisor,ck)
    expect_denied(list_trials,engine,supervisor,other)
    ops=load_operations(engine,supervisor,ck,end,7)
    require(ops['current']['admits_proxy']>0 and 'fnb_revenue_clean' not in ops['current'],'Operations output contract failed')
    finance=load_finance(engine,manager,ck,end,7)
    require(finance['days_present']==7 and finance['current']['spp_proxy']==ops['current']['spp_proxy'],'Finance/operations mismatch')
    require(rfm_data(engine,manager,ck)[2]==14491,'RFM portal mismatch')
    forecasts,last=forecast_data(engine,manager,ck)
    require(bool(forecasts) and last is not None,'Missing stored forecasts')
    result=scenario(engine,manager,ck,end,7)
    require(abs(result['absolute_deltas']['total_revenue_delta'])<0.01,'Zero-change scenario mismatch')
    decisions=historical_dss(engine,manager,ck)
    reviews=load_reviews(engine,supervisor,ck,date(2000,1,1),date.today())
    trials=list_trials(engine,supervisor,ck)
    return {'scope_denials':8,'stored_forecast_rows':len(forecasts),'historical_dss_decisions':len(decisions),'scoped_reviews':len(reviews),'scoped_trials':len(trials),'trial_writes_exercised':False}


def install_guard(engine):
    from sqlalchemy import text
    require(engine.url.database==TARGET,'Wrong engine URL')
    with engine.begin() as conn:
        guard(engine.url.database,conn.execute(text('SELECT current_database()')).scalar_one())
        conn.execute(text("SET LOCAL lock_timeout='10s'"))
        require(conn.execute(text('SELECT pg_try_advisory_xact_lock(:k)'),{'k':LOCK_ID}).scalar_one(),'ETL busy')
        conn.execute(text('LOCK TABLE '+', '.join(TABLES)+' IN ACCESS EXCLUSIVE MODE'))
        conn.execute(text(f'''CREATE OR REPLACE FUNCTION {FUNCTION}() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Frozen V2 research dataset: TRUNCATE blocked on %', TG_TABLE_NAME; END; $$'''))
        for table in TABLES:
            conn.execute(text(f'DROP TRIGGER IF EXISTS {TRIGGER} ON {table}'))
            conn.execute(text(f'CREATE TRIGGER {TRIGGER} BEFORE TRUNCATE ON {table} FOR EACH STATEMENT EXECUTE FUNCTION {FUNCTION}()'))
        count=conn.execute(text("SELECT count(*) FROM pg_trigger WHERE tgname=:name AND NOT tgisinternal AND tgenabled='O' AND tgfoid=to_regprocedure(:fn)"),{'name':TRIGGER,'fn':FUNCTION+'()'}).scalar_one()
        require(count==len(TABLES),'Unexpected truncate guard count')
        return count


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--regression',action='store_true',help='Run existing pytest suite once using normal project test configuration')
    parser.add_argument('--install-guard',action='store_true',help='Install clone-only TRUNCATE guards after successful acceptance')
    args=parser.parse_args()
    from app.operations_portal_access import create_trial_engine
    from etl.db import get_engine
    if args.regression:
        base=get_engine()
        try: require(base.url.database==SOURCE,'Regression must use the existing original project configuration, not V2 clone')
        finally: base.dispose()
        subprocess.run([sys.executable,'-m','pytest','-q'],cwd=ROOT,check=True)
    engine=create_trial_engine()
    try:
        csv_hashes=check_csv_files()
        result=check_database(engine)
        result['csv_hashes']=csv_hashes
        result['portal_smoke']=smoke(engine)
        result['truncate_guards_installed']=install_guard(engine) if args.install_guard else 0
        result.update(status='PASS_V2_ACCEPTANCE_CHECKS',database=TARGET,regression_run=args.regression,
                      production_cutover=False,limitations=['No actual trial write test','No production cutover','No general incremental ETL'])
        print(json.dumps(result,ensure_ascii=False,indent=2))
    finally: engine.dispose()

if __name__=='__main__': main()
