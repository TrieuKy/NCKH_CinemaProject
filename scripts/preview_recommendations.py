"""Read-only historical preview on the migration clone; no model or fact writes."""
import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from core.operations import aggregate_kpis
from core.recommendations import recommend

TARGET='cinema_dw_migration_test'

def preview(engine, end=None):
    from sqlalchemy import text
    if engine.url.database != TARGET: raise RuntimeError('Wrong database URL')
    with engine.begin() as conn:
        conn.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        if conn.execute(text('SELECT current_database()')).scalar_one()!=TARGET: raise RuntimeError('Wrong database')
        rows=list(conn.execute(text('SELECT * FROM cinema_dw.vw_ops_daily_kpi ORDER BY full_date')).mappings())
        if not rows: raise RuntimeError('No daily data')
        totals=aggregate_kpis(rows)
        for k,v in {'ticket_transactions_raw':458804,'admits_proxy':805664,'fnb_revenue_clean':28964511000,'fnb_invoices':241015}.items():
            if totals[k]!=v: raise RuntimeError('V2 mismatch: '+k)
        end=end or max(r['full_date'] for r in rows)
        start=end-timedelta(days=6)
        prev=start-timedelta(days=7)
        reports=[]
        for cinema in sorted({r['cinema_id'] for r in rows}):
            cur=[r for r in rows if r['cinema_id']==cinema and start<=r['full_date']<=end]
            ref=[r for r in rows if r['cinema_id']==cinema and prev<=r['full_date']<start]
            # Same weekday mix; exclude holiday-composition mismatch.
            days=dict(conn.execute(text('SELECT full_date,is_holiday FROM cinema_dw.dim_date WHERE full_date BETWEEN :a AND :b'),{'a':prev,'b':end}).all())
            comparable=(len(cur)==len(ref)==7 and len({r['full_date'] for r in cur})==len({r['full_date'] for r in ref})==7 and len(days)==14 and all(days.get(start+timedelta(days=i))==days.get(prev+timedelta(days=i)) for i in range(7)))
            a,b=aggregate_kpis(cur),aggregate_kpis(ref)
            reports.append({'cinema_id':cinema,'comparable':comparable,'current':{k:a[k] for k in ('spp_proxy','admits_proxy','atp','attach_rate','premium_rate','flavor_upgrade_rate','addon_rate')},'recommendations':recommend(a,b,comparable=comparable)})
        return {'status':'PASS_RECOMMENDATION_PREVIEW','database':TARGET,'period':[start,end],'reference':[prev,start-timedelta(days=1)],'scope':'historical synthetic preview; context unconfirmed; ML stale','cinemas':reports}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--end',type=date.fromisoformat)
    args=parser.parse_args()
    from etl.db import get_engine
    from sqlalchemy import create_engine
    base=get_engine(); engine=create_engine(base.url.set(database=TARGET),pool_pre_ping=True)
    try: print(json.dumps(preview(engine,args.end),default=str,ensure_ascii=False,indent=2))
    finally: engine.dispose(); base.dispose()
if __name__=='__main__': main()
