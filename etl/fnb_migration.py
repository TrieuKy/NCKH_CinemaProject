"""Trial-only F&B replacement in a dedicated clone. Never targets production."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from etl.fnb_preflight import ROOT, digest, load_tickets, validate_fnb, inspect_db, require, TICKET_SQL
from core.fnb_catalog import PRICED_PRODUCTS
from core.fnb_behavior import FNB_FIELDS

TARGET = 'cinema_dw_migration_test'
LOCK_ID = 8492019283748291
EXPECTED = {'fnb_lines': 321162, 'fnb_invoices': 246951, 'raw_revenue': 29621422000,
            'matched_clean_fnb_revenue': 28964511000, 'anomaly_lines': 4852,
            'ticket_transactions': 458804, 'clean_tickets_sold': 805664}


def check_target(url_database, actual_database):
    require(url_database == TARGET and actual_database == TARGET,
            'Migration allowed only in cinema_dw_migration_test')


def check_baseline(info):
    require(info['counts']['cinema_dw.fact_fnb'] == {'rows': 355417, 'transactions': 229593},
            'Unexpected old F&B baseline; use a fresh clone')
    require(info['summaries']['fact_daily_cinema_summary'] ==
            [{'source':'MOCK','is_locked':True,'total':1095}], 'Unexpected daily summaries')
    require(info['summaries']['fact_showtime_summary'] ==
            [{'source':'MANUAL','is_locked':True,'total':1}, {'source':'MOCK','is_locked':True,'total':11378}],
            'Unexpected showtime summaries')


def check_stats(stats):
    for key, value in EXPECTED.items():
        require(stats.get(key) == value, f'Unexpected V2 baseline: {key}')


def run(engine, ticket_path: Path, fnb_path: Path, apply=False):
    from sqlalchemy import text
    require(engine.url.database == TARGET, 'Invalid target URL')
    hashes = [digest(p) for p in (ticket_path, fnb_path)]
    tickets = load_tickets(ticket_path)
    stats, _ = validate_fnb(fnb_path, tickets)
    check_stats(stats)
    info = inspect_db(engine, TARGET, tickets)
    check_baseline(info)
    if not apply:
        return {'status':'PASS_DRY_RUN','database':TARGET,'csv':stats,'db':info}
    with engine.begin() as conn:
        def q(sql, params=None):
            return conn.execute(text(sql), params or {})
        def scalar(sql):
            return q(sql).scalar_one()
        check_target(engine.url.database, scalar('SELECT current_database()'))
        q('SET LOCAL lock_timeout = \'10s\'')
        require(q('SELECT pg_try_advisory_xact_lock(:id)', {'id':LOCK_ID}).scalar_one(), 'ETL lock unavailable')
        q('LOCK TABLE cinema_dw.fact_ticket, cinema_dw.fact_showtime_summary, staging.ticket IN SHARE MODE')
        q('LOCK TABLE cinema_dw.fact_fnb, cinema_dw.dim_product, staging.fnb, cinema_dw.fact_daily_cinema_summary IN ACCESS EXCLUSIVE MODE')
        q('LOCK TABLE cinema_dw.dim_date, cinema_dw.dim_time, cinema_dw.dim_cinema, cinema_dw.dim_customer, cinema_dw.dim_channel, cinema_dw.dim_room, cinema_dw.dim_movie IN SHARE MODE')
        require(scalar('SELECT count(*) FROM cinema_dw.fact_fnb') == 355417, 'F&B baseline changed')
        require(scalar('SELECT count(*) FROM staging.fnb') == 355417, 'Staging baseline changed')
        require(scalar('SELECT count(*) FROM cinema_dw.fact_daily_cinema_summary WHERE source=\'MOCK\' AND is_locked') == 1095 and scalar('SELECT count(*) FROM cinema_dw.fact_daily_cinema_summary') == 1095, 'Daily summary baseline changed')
        require(scalar('SELECT count(*) FROM cinema_dw.fact_showtime_summary WHERE source=\'MANUAL\' AND is_locked') == 1 and scalar('SELECT count(*) FROM cinema_dw.fact_showtime_summary WHERE source=\'MOCK\' AND is_locked') == 11378 and scalar('SELECT count(*) FROM cinema_dw.fact_showtime_summary') == 11379, 'Showtime summary baseline changed')
        seen = set()
        for row in q(TICKET_SQL):
            tid = row[0]
            require(tid in tickets and tid not in seen and tuple(row[1:]) == tickets[tid][0], 'Ticket mismatch under lock')
            seen.add(tid)
        require(len(seen) == len(tickets), 'Ticket count changed')
        require(scalar("SELECT count(*) FROM pg_constraint WHERE contype='f' AND confrelid IN ('cinema_dw.fact_fnb'::regclass,'staging.fnb'::regclass)") == 0, 'Unexpected inbound foreign key')
        # Copy into a temporary table first. No CASCADE or identity reset.
        q('CREATE TEMP TABLE incoming_fnb (LIKE staging.fnb INCLUDING DEFAULTS) ON COMMIT DROP')
        columns = ','.join(FNB_FIELDS)
        with fnb_path.open(encoding='utf-8-sig', newline='') as f:
            with conn.connection.driver_connection.cursor() as cur:
                cur.copy_expert(f'COPY incoming_fnb ({columns}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE)', f)
        require(hashes == [digest(p) for p in (ticket_path, fnb_path)], 'Input files changed')
        require(scalar('SELECT count(*) FROM incoming_fnb') == stats['fnb_lines'], 'COPY count mismatch')
        for p in PRICED_PRODUCTS:
            q('''INSERT INTO cinema_dw.dim_product(product_id,product_name,category,is_combo,list_price)
                 VALUES (:id,:name,:cat,:combo,:price) ON CONFLICT(product_id) DO NOTHING''',
              {'id':p.product_id,'name':p.product_name,'cat':p.product_category,'combo':p.is_combo,'price':p.unit_price})
            require(q('''SELECT product_name,category,is_combo,list_price FROM cinema_dw.dim_product WHERE product_id=:id''', {'id':p.product_id}).one() == (p.product_name,p.product_category,p.is_combo,p.unit_price), 'Product conflict: '+p.product_id)
        q('''CREATE TEMP TABLE mapped_fnb ON COMMIT DROP AS
             SELECT t.date_key,t.time_key,t.cinema_key,t.customer_key,p.product_key,t.channel_key,
                    f.txn_id,f.fnb_line_id,f.qty,f.unit_price,f.line_amount,f.is_anomaly,NULLIF(f.anomaly_type,'') AS anomaly_type
             FROM incoming_fnb f JOIN cinema_dw.fact_ticket t USING(txn_id)
             JOIN cinema_dw.dim_product p ON p.product_id=f.product_id''')
        require(scalar('SELECT count(*) FROM mapped_fnb') == stats['fnb_lines'], 'Mapping count mismatch')
        q('DELETE FROM cinema_dw.fact_fnb')
        q('DELETE FROM staging.fnb')
        q(f'INSERT INTO staging.fnb ({columns}) SELECT {columns} FROM incoming_fnb')
        fact_cols = 'date_key,time_key,cinema_key,customer_key,product_key,channel_key,txn_id,fnb_line_id,qty,unit_price,line_amount,is_anomaly,anomaly_type'
        q(f'INSERT INTO cinema_dw.fact_fnb ({fact_cols}) SELECT {fact_cols} FROM mapped_fnb')
        q('''CREATE TEMP TABLE new_daily ON COMMIT DROP AS
             WITH t AS (SELECT date_key,cinema_key,count(*) AS ticket_txns FROM cinema_dw.fact_ticket GROUP BY 1,2),
                  f AS (SELECT date_key,cinema_key,count(DISTINCT txn_id) AS fnb_txns,sum(line_amount) AS fnb_revenue FROM cinema_dw.fact_fnb GROUP BY 1,2)
             SELECT t.*,coalesce(f.fnb_txns,0) AS fnb_txns,coalesce(f.fnb_revenue,0) AS fnb_revenue FROM t LEFT JOIN f USING(date_key,cinema_key)''')
        require(scalar('SELECT count(*) FROM new_daily') == 1095, 'Daily grain mismatch')
        require(scalar('''SELECT count(*) FROM new_daily n JOIN cinema_dw.fact_daily_cinema_summary d USING(date_key,cinema_key) WHERE d.source='MOCK' AND d.ticket_txns=n.ticket_txns''') == 1095, 'Daily keys/ticket counts mismatch')
        result = q('''UPDATE cinema_dw.fact_daily_cinema_summary d SET fnb_txns=n.fnb_txns,fnb_revenue=n.fnb_revenue FROM new_daily n WHERE d.source='MOCK' AND d.date_key=n.date_key AND d.cinema_key=n.cinema_key''')
        require(result.rowcount == 1095, 'Daily update count mismatch')
        observed = dict(q('''SELECT count(*) AS fnb_lines,count(DISTINCT txn_id) AS fnb_invoices,coalesce(sum(line_amount),0)::bigint AS raw_revenue,count(*) FILTER (WHERE is_anomaly=1) AS anomaly_lines FROM cinema_dw.fact_fnb''').one()._mapping)
        observed['matched_clean_fnb_revenue'] = scalar('''SELECT coalesce(sum(f.line_amount),0)::bigint FROM cinema_dw.fact_fnb f JOIN cinema_dw.fact_ticket t USING(txn_id) WHERE f.is_anomaly=0 AND t.is_anomaly=0''')
        for key,value in observed.items():
            require(value == stats[key], 'Post-migration mismatch: '+key)
        require(scalar('SELECT count(*) FROM staging.fnb') == stats['fnb_lines'], 'Staging count mismatch')
        require(scalar('SELECT sum(fnb_revenue) FROM cinema_dw.fact_daily_cinema_summary') == stats['raw_revenue'], 'Daily revenue mismatch')
        require(scalar('SELECT sum(fnb_txns) FROM cinema_dw.fact_daily_cinema_summary') == stats['fnb_invoices'], 'Daily invoice mismatch')
    return {'status':'PASS_TRIAL_COMMITTED','database':TARGET,'observed':observed,'models':'STALE: rerun RFM and dependent analyses before use'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply-test',action='store_true')
    args=parser.parse_args()
    from sqlalchemy import create_engine
    from etl.db import get_engine
    base=get_engine()
    engine=create_engine(base.url.set(database=TARGET),pool_pre_ping=True)
    try:
        print(json.dumps(run(engine,ROOT/'data/staging_ticket.csv',ROOT/'data/operations_v2/staging_fnb.csv',args.apply_test),ensure_ascii=False,indent=2))
    finally:
        engine.dispose();base.dispose()

if __name__=='__main__':
    main()
