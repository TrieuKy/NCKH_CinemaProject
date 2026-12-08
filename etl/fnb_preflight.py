"""Read-only preflight for synthetic F&B v2. No persistent DB writes.

Run from repository root: python -m etl.fnb_preflight
Use --database cinema_dw_migration_test to inspect a dedicated clone.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import date, time
from pathlib import Path

from core.fnb_behavior import FNB_FIELDS, eligible_special_ids
from core.fnb_catalog import PRODUCT_BY_ID

ROOT = Path(__file__).resolve().parents[1]
ALLOWED_DATABASES = {'cinema_dw', 'cinema_dw_migration_test'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def ticket_key(row):
    return (date.fromisoformat(row['show_date']).isoformat(),
            time.fromisoformat(row['show_time']).strftime('%H:%M'),
            row['cinema_id'], row['customer_id'], row['channel_code'],
            int(row['qty']), int(row['is_anomaly']), row['anomaly_type'] or '',
            row['room_id'], row['movie_id'], int(row['paid_amount']),
            int(row['list_price']), int(row['discount_amount']))


def load_tickets(path):
    tickets = {}
    with path.open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            tid = row['txn_id']
            require(tid and tid not in tickets, f'Duplicate/missing ticket: {tid}')
            key = ticket_key(row)
            require(key[5] >= 0 and key[6] in (0, 1), f'Invalid ticket: {tid}')
            tickets[tid] = (key, row['customer_type'])
    require(bool(tickets), 'Empty ticket CSV')
    return tickets


def validate_fnb(path, tickets):
    stats = Counter()
    lines, invoices, clean_invoices, combo_invoices, pairs = set(), set(), set(), set(), set()
    skus = set()
    month_invoices, month_combo, month_special = {}, {}, Counter()
    for key, _ in tickets.values():
        if key[6] == 0:
            stats['clean_ticket_transactions'] += 1
            stats['clean_tickets_sold'] += key[5]
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        require(tuple(reader.fieldnames or ()) == tuple(FNB_FIELDS), 'Unexpected F&B CSV header/order')
        for row in reader:
            tid, lid, pid = row['txn_id'], row['fnb_line_id'], row['product_id']
            require(tid in tickets, f'Orphan F&B: {tid}')
            require(bool(lid) and lid not in lines, f'Duplicate/missing F&B line: {lid}')
            require((tid, pid) not in pairs, f'Duplicate SKU in invoice: {tid}/{pid}')
            lines.add(lid)
            pairs.add((tid, pid))
            key, customer_type = tickets[tid]
            require(key[7] != 'qty_spike', f'F&B linked to qty_spike: {tid}')
            context = (date.fromisoformat(row['sale_date']).isoformat(),
                       time.fromisoformat(row['sale_time']).strftime('%H:%M'),
                       row['cinema_id'], row['customer_id'], row['channel_code'])
            require(context == key[:5] and row['customer_type'] == customer_type,
                    f'F&B context mismatch: {lid}')
            p = PRODUCT_BY_ID.get(pid)
            require(p is not None and p.unit_price is not None, f'Unknown/unpriced SKU: {pid}')
            require((row['product_name'], row['product_category'], int(row['is_combo'])) ==
                    (p.product_name, p.product_category, int(p.is_combo)), f'SKU metadata mismatch: {lid}')
            if p.campaign or p.movie_theme:
                require(pid in eligible_special_ids(date.fromisoformat(row['sale_date'])),
                        f'SKU outside simulated campaign: {lid}')
            qty, unit, amount, flag = (int(row[k]) for k in ('qty','unit_price','line_amount','is_anomaly'))
            kind = row['anomaly_type'] or ''
            require(qty > 0 and qty <= 32767, f'Invalid quantity: {lid}')
            expected = ((flag, kind, unit, amount) == (0, '', p.unit_price, qty*p.unit_price)
                        or (flag, kind, unit, amount) == (1, 'price_zero', 0, 0)
                        or (flag, kind, unit, amount) == (1, 'revenue_mismatch', p.unit_price, qty*p.unit_price+15000))
            require(expected, f'Invalid price/anomaly contract: {lid}')
            invoices.add(tid)
            skus.add(pid)
            stats['fnb_lines'] += 1
            stats['anomaly_lines'] += flag
            stats['raw_revenue'] += amount
            month = row['sale_date'][:7]
            month_invoices.setdefault(month, set()).add(tid)
            if p.is_combo:
                require(tid not in combo_invoices, f'Multiple primary combos: {tid}')
                combo_invoices.add(tid)
                month_combo.setdefault(month, set()).add(tid)
                month_special[(month, p.group)] += 1
            if key[6] == 0 and flag == 0:
                clean_invoices.add(tid)
                stats['matched_clean_fnb_revenue'] += amount
    require(bool(lines), 'Empty F&B CSV')
    stats.update(ticket_transactions=len(tickets), fnb_invoices=len(invoices),
                 clean_ticket_with_clean_fnb=len(clean_invoices), combo_invoices=len(combo_invoices),
                 distinct_skus=len(skus))
    return dict(stats), {m: {'fnb_invoices': len(v), 'combo_invoices': len(month_combo.get(m, ())),
                              **{g: month_special[(m,g)] for g in ('MY_COMBO','CGV_COMBO','MKT_COMBO','MOVIE_COMBO')}}
                         for m,v in sorted(month_invoices.items())}


TICKET_SQL = '''SELECT t.txn_id, d.full_date::text, to_char(tm.time_of_day, 'HH24:MI'),
 c.cinema_id, cu.customer_id, ch.channel_code, t.qty, t.is_anomaly,
 COALESCE(t.anomaly_type,''), r.room_id, m.movie_id, t.net_amount,
 t.list_price, t.discount_amount
 FROM cinema_dw.fact_ticket t
 JOIN cinema_dw.dim_date d USING(date_key)
 JOIN cinema_dw.dim_time tm USING(time_key)
 JOIN cinema_dw.dim_cinema c USING(cinema_key)
 JOIN cinema_dw.dim_customer cu USING(customer_key)
 JOIN cinema_dw.dim_channel ch USING(channel_key)
 JOIN cinema_dw.dim_room r USING(room_key)
 JOIN cinema_dw.dim_movie m USING(movie_key)'''


def inspect_db(engine, database, tickets):
    from sqlalchemy import text
    require(database in ALLOWED_DATABASES, 'Database not allowed')
    require(engine.url.database == database, 'Engine URL database mismatch')
    with engine.connect() as conn:
        with conn.begin():
            conn.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
            actual = conn.execute(text('SELECT current_database()')).scalar_one()
            require(actual == database, 'Actual database mismatch')
            count = conn.execute(text('SELECT COUNT(*) FROM cinema_dw.fact_ticket')).scalar_one()
            require(count == len(tickets), 'Ticket row count mismatch')
            seen = set()
            with conn.execute(text(TICKET_SQL), execution_options={'stream_results': True, 'yield_per': 5000}) as result:
                for row in result:
                    tid = row[0]
                    require(tid in tickets and tid not in seen, f'DB ticket missing/duplicate in CSV: {tid}')
                    require(tuple(row[1:]) == tickets[tid][0], f'DB ticket differs from CSV: {tid}')
                    seen.add(tid)
            require(len(seen) == len(tickets), 'Incomplete DB ticket match')
            summary = {}
            for table in ('fact_daily_cinema_summary','fact_showtime_summary'):
                rows = conn.execute(text(f'SELECT source, is_locked, COUNT(*) AS total FROM cinema_dw.{table} GROUP BY source,is_locked ORDER BY source,is_locked'))
                summary[table] = [dict(r._mapping) for r in rows]
            counts = {}
            for table in ('cinema_dw.fact_fnb','staging.fnb','staging.ticket','cinema_dw.fact_ticket'):
                r = conn.execute(text(f'SELECT COUNT(*) AS rows, COUNT(DISTINCT txn_id) AS transactions FROM {table}')).one()
                counts[table] = dict(r._mapping)
            require(counts['staging.ticket'] == counts['cinema_dw.fact_ticket'], 'Ticket staging/fact counts differ')
            require(counts['staging.fnb'] == counts['cinema_dw.fact_fnb'], 'F&B staging/fact counts differ')
            fks = conn.execute(text("""SELECT conrelid::regclass::text AS referencing_table,
                confrelid::regclass::text AS referenced_table, conname
                FROM pg_constraint WHERE contype='f' AND confrelid IN
                ('cinema_dw.fact_ticket'::regclass,'cinema_dw.fact_fnb'::regclass,'cinema_dw.dim_product'::regclass)
                ORDER BY 1,2,3"""))
            return {'database': actual, 'ticket_rows_matched': len(seen), 'counts': counts,
                    'summaries': summary, 'foreign_keys': [dict(r._mapping) for r in fks]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', choices=sorted(ALLOWED_DATABASES), default='cinema_dw')
    parser.add_argument('--tickets', type=Path, default=ROOT/'data/staging_ticket.csv')
    parser.add_argument('--fnb', type=Path, default=ROOT/'data/operations_v2/staging_fnb.csv')
    args = parser.parse_args()
    from sqlalchemy import create_engine
    from etl.db import get_engine
    base = get_engine()
    engine = create_engine(base.url.set(database=args.database), pool_pre_ping=True)
    try:
        hashes = {str(p.name): digest(p) for p in (args.tickets, args.fnb)}
        tickets = load_tickets(args.tickets)
        stats, months = validate_fnb(args.fnb, tickets)
        report_path = args.fnb.parent/'fnb_generation_report.json'
        report = json.loads(report_path.read_text(encoding='utf-8'))
        for key in ('ticket_transactions','clean_ticket_transactions','clean_tickets_sold','fnb_invoices','fnb_lines','anomaly_lines','combo_invoices','clean_ticket_with_clean_fnb','matched_clean_fnb_revenue'):
            require(stats[key] == report['counts'][key], f'Generation report mismatch: {key}')
        db = inspect_db(engine, args.database, tickets)
        require(hashes == {str(p.name): digest(p) for p in (args.tickets, args.fnb)}, 'Input changed during preflight')
        print(json.dumps({'status':'PASS_READ_ONLY','sha256':hashes,'csv':stats,'monthly_mix':months,'db':db}, ensure_ascii=True, indent=2))
    finally:
        engine.dispose()
        base.dispose()


if __name__ == '__main__':
    main()
