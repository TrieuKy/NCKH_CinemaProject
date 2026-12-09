"""Refresh RFM on the isolated V2 clone; compare unchanged source inputs.
Run from repository root: python scripts/sync_operations_ml.py
"""
from __future__ import annotations
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TARGET = 'cinema_dw_migration_test'
SOURCE = 'cinema_dw'
LOCK_ID = 8492019283748291
EXPECTED = (458804, 321162, 246951, 28964511000)
# SQL identifiers are fixed, never supplied by a caller or UI.
CHECKS = {
    'ticket': 'SELECT to_jsonb(t)::text FROM cinema_dw.fact_ticket t ORDER BY ticket_sk',
    'showtime': 'SELECT to_jsonb(t)::text FROM cinema_dw.fact_showtime_summary t ORDER BY summary_id',
    'forecast_input': '''SELECT to_jsonb(s)::text FROM (
        SELECT d.full_date,t.cinema_key,tm.time_slot,sum(t.tickets_sold_clean) AS sold
        FROM cinema_dw.fact_showtime_summary t JOIN cinema_dw.dim_date d USING(date_key)
        JOIN cinema_dw.dim_time tm USING(time_key) GROUP BY 1,2,3) s
        ORDER BY full_date,cinema_key,time_slot''',
    'review_raw': 'SELECT to_jsonb(t)::text FROM cinema_dw.review_raw t ORDER BY review_id',
    'review_nlp': 'SELECT to_jsonb(t)::text FROM cinema_dw.review_nlp t ORDER BY review_id',
}

def guard(url_database, actual_database, expected):
    if expected not in (SOURCE,TARGET) or url_database != expected or actual_database != expected:
        raise RuntimeError('Unexpected database; aborting')


def fingerprint(rows):
    h = hashlib.sha256(); n = 0
    for row in rows:
        b = str(row[0]).encode('utf-8')
        h.update(len(b).to_bytes(8,'big')); h.update(b); n += 1
    return {'rows':n,'sha256':h.hexdigest()}


def snapshots(engine, expected):
    from sqlalchemy import text
    with engine.connect() as conn, conn.begin():
        conn.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        guard(engine.url.database,conn.execute(text('SELECT current_database()')).scalar_one(),expected)
        result = {}
        for name,sql in CHECKS.items():
            with conn.execution_options(stream_results=True).execute(text(sql)) as rows:
                result[name] = fingerprint(rows)
        return result


def validate_baseline(values):
    if tuple(values) != EXPECTED:
        raise RuntimeError(f'Unexpected V2 baseline: {values!r}')


def run(source,target):
    from sqlalchemy import text
    from core.rfm import (load_rfm_source_data,compute_rfm_metrics,evaluate_kmeans_candidates,
        cluster_rfm_customers,build_cluster_profiles,save_rfm_pipeline_results)
    from math import isfinite
    if target.url.database != TARGET or source.url.database != SOURCE:
        raise RuntimeError('Unexpected database URL')
    # Session advisory lock coordinates with the existing ETL. Other writers
    # must be stopped by the operator; not all app writers use this lock.
    with target.connect() as lock:
        guard(target.url.database,lock.execute(text('SELECT current_database()')).scalar_one(),TARGET)
        if not lock.execute(text('SELECT pg_try_advisory_lock(:k)'),{'k':LOCK_ID}).scalar_one():
            raise RuntimeError('ETL lock unavailable')
        lock.commit()
        try:
            before = snapshots(source,SOURCE)
            clone = snapshots(target,TARGET)
            if before['ticket'] != clone['ticket'] or before['showtime'] != clone['showtime']:
                raise RuntimeError('Ticket or showtime source differs; inspect before refreshing')
            with target.connect() as conn:
                validate_baseline(conn.execute(text('''SELECT
                  (SELECT count(*) FROM cinema_dw.fact_ticket),
                  (SELECT count(*) FROM cinema_dw.fact_fnb),
                  (SELECT count(DISTINCT txn_id) FROM cinema_dw.fact_fnb),
                  (SELECT sum(f.line_amount) FROM cinema_dw.fact_fnb f JOIN cinema_dw.fact_ticket t USING(txn_id)
                   WHERE f.is_anomaly=0 AND t.is_anomaly=0)''')).one())
            tickets,fnb,ref = load_rfm_source_data(target)
            # Preserve the existing RFM definition: independently clean member
            # ticket and F&B rows, union transaction IDs. Not the SPP numerator.
            metrics_df = compute_rfm_metrics(tickets,fnb,reference_date=ref)
            if len(metrics_df)<7 or metrics_df['customer_key'].duplicated().any():
                raise RuntimeError('Insufficient or duplicate RFM customers')
            best,metrics,scaled = evaluate_kmeans_candidates(metrics_df,k_range=range(3,7))
            if best not in metrics or not isfinite(float(metrics[best]['silhouette'])):
                raise RuntimeError('Invalid clustering metrics')
            clustered,_ = cluster_rfm_customers(metrics_df,best,scaled)
            profiles = build_cluster_profiles(clustered,tickets,fnb)
            if len(clustered)!=len(metrics_df) or len(profiles)!=best or int(profiles['customer_count'].sum())!=len(clustered):
                raise RuntimeError('Cluster reconciliation failed before write')
            save_rfm_pipeline_results(clustered,profiles,metrics,best,target)
            with target.connect() as conn:
                counts=conn.execute(text('''SELECT (SELECT count(*) FROM cinema_dw.rfm_result),
                  (SELECT count(*) FROM cinema_dw.rfm_cluster_profile),
                  (SELECT coalesce(sum(customer_count),0) FROM cinema_dw.rfm_cluster_profile)''')).one()
            if tuple(counts)!=(len(clustered),best,len(clustered)):
                raise RuntimeError('Post-save RFM reconciliation failed; results already committed, inspect clone')
            after=snapshots(target,TARGET)
            if after!=clone:
                raise RuntimeError('Source data changed during run; inspect clone before use')
            return {'status':'PASS_RFM_V2_REFRESH','database':TARGET,'reference_date':str(ref),
                    'customers':len(clustered),'best_k':int(best),'silhouette':float(metrics[best]['silhouette']),
                    'forecast_input_matches_original':before['forecast_input']==clone['forecast_input'],
                    'review_inputs_match_original':all(before[k]==clone[k] for k in ('review_raw','review_nlp')),
                    'source_fingerprints':after,
                    'notes':'Forecast and NLP not retrained; DSS and portal integration not yet validated.'}
        finally:
            lock.execute(text('SELECT pg_advisory_unlock(:k)'),{'k':LOCK_ID}); lock.commit()


def main():
    from sqlalchemy import create_engine
    from etl.db import get_engine
    base=get_engine()
    source=create_engine(base.url.set(database=SOURCE),pool_pre_ping=True)
    target=create_engine(base.url.set(database=TARGET),pool_pre_ping=True)
    try:
        print(json.dumps(run(source,target),ensure_ascii=False,indent=2))
    finally:
        target.dispose(); source.dispose(); base.dispose()

if __name__=='__main__':
    main()
