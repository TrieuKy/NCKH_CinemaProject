"""Install and reconcile analytical views on the isolated migration clone only."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sqlalchemy import create_engine, text
from core.operations import aggregate_kpis
from etl.db import get_engine
from etl.sql_utils import split_sql_statements

TARGET = 'cinema_dw_migration_test'
EXPECTED = {'ticket_transactions_raw':458804,'ticket_transactions_clean':451932,
            'admits_proxy':805664,'fnb_invoices':241015,'fnb_revenue_clean':28964511000,
            'fnb_lines_raw':321162,'fnb_anomaly_lines':4852}
LOCK_ID = 8492019283748291


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def setup(engine, rollback=False):
    require(engine.url.database == TARGET, 'Wrong engine database')
    with engine.begin() as conn:
        def q(sql, params=None):
            return conn.execute(text(sql), params or {})
        require(q('SELECT current_database()').scalar_one() == TARGET, 'Wrong actual database')
        q("SET LOCAL lock_timeout = '10s'")
        require(q('SELECT pg_try_advisory_xact_lock(:id)', {'id':LOCK_ID}).scalar_one(), 'ETL busy')
        if rollback:
            for stmt in split_sql_statements((ROOT/'sql/09_operations_rollback.sql').read_text(encoding='utf-8')):
                q(stmt)
            return {'status':'PASS_ROLLBACK','database':TARGET}
        q('LOCK TABLE cinema_dw.fact_ticket, cinema_dw.fact_fnb, cinema_dw.dim_product, cinema_dw.dim_date, cinema_dw.dim_cinema IN SHARE MODE')
        for stmt in split_sql_statements((ROOT/'sql/09_operations.sql').read_text(encoding='utf-8')):
            q(stmt)
        daily = list(q('SELECT * FROM cinema_dw.vw_ops_daily_kpi').mappings())
        require(len(daily)==1095, 'Unexpected daily grain')
        totals = aggregate_kpis(daily)
        for k,v in EXPECTED.items():
            require(totals[k]==v, f'{k} mismatch: {totals[k]} != {v}')
        require(q('SELECT count(*) FROM cinema_dw.dim_product').scalar_one()==35, 'Catalog count mismatch')
        require(q('SELECT count(*) FROM cinema_dw.vw_ops_product_catalog WHERE is_v2').scalar_one()==27, 'V2 catalog mismatch')
        require(q('SELECT count(*) FROM cinema_dw.vw_ops_fnb_line WHERE NOT is_v2').scalar_one()==0, 'Non-V2 products in clean data')
        require(q('SELECT count(*) FROM cinema_dw.fact_fnb').scalar_one()==321162, 'Raw F&B count mismatch')
        require(q('SELECT sum(revenue) FROM cinema_dw.vw_ops_product_mix').scalar_one()==totals['fnb_revenue_clean'], 'Product mix reconciliation failed')
        require(q('SELECT sum(combo_invoices) FROM cinema_dw.vw_ops_combo_mix').scalar_one()==totals['combo_invoices'], 'Combo mix not exclusive in V2')
        require(q('SELECT sum(eligible_units) FROM cinema_dw.vw_ops_flavor_analysis').scalar_one()==totals['eligible_combo_units'], 'Flavor denominator mismatch')
        require(q('SELECT sum(upgraded_units) FROM cinema_dw.vw_ops_flavor_analysis').scalar_one()==totals['upgraded_combo_units'], 'Flavor numerator mismatch')
        require(q('SELECT count(*) FROM cinema_dw.fact_showtime_summary WHERE source=\'MANUAL\' AND is_locked').scalar_one()==1, 'Manual showtime missing')
        require(q('SELECT sum(fnb_revenue) FROM cinema_dw.fact_daily_cinema_summary WHERE source=\'MOCK\'').scalar_one()==29621422000, 'Raw summary revenue mismatch')
        return {'status':'PASS_OPERATIONS_ANALYTICS','database':TARGET,'daily_rows':len(daily),'kpis':totals,
                'models':'STALE: refresh dependent models before using them'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rollback',action='store_true')
    args=parser.parse_args()
    base=get_engine()
    engine=create_engine(base.url.set(database=TARGET),pool_pre_ping=True)
    try:
        result=setup(engine,args.rollback)
        print(json.dumps(result,default=str,ensure_ascii=False,indent=2))
    finally:
        engine.dispose();base.dispose()

if __name__=='__main__':
    main()
