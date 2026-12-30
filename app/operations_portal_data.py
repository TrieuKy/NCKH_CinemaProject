"""Scoped analytics queries. No fact writes, no unscoped supervisor reads."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import text

from app.operations_portal_access import (
    FINANCE, OPERATIONS, REVIEWS, authorize, read_transaction,
)
from core.operations import aggregate_kpis


def cinema_options(engine, user, route):
    ck = authorize(user, route)
    sql = 'SELECT cinema_key,cinema_id,cinema_name FROM cinema_dw.dim_cinema'
    params = {}
    if ck is not None:
        sql += ' WHERE cinema_key=:ck'
        params['ck'] = ck
    with read_transaction(engine) as conn:
        return [dict(r) for r in conn.execute(text(sql+' ORDER BY cinema_id'), params).mappings()]


def _scope(user, route, cinema_key):
    ck = authorize(user, route, cinema_key)
    if ck is None:
        raise PermissionError('Cần chọn một rạp trước khi truy vấn.')
    return ck


def date_bounds(engine, user, route, cinema_key):
    ck = _scope(user, route, cinema_key)
    sql = ('SELECT min(published_date::date),max(published_date::date) '
           'FROM cinema_dw.review_raw WHERE cinema_key=:ck' if route == REVIEWS else
           'SELECT min(full_date),max(full_date) FROM cinema_dw.vw_ops_daily_kpi_v2 WHERE cinema_key=:ck')
    with read_transaction(engine) as conn:
        return tuple(conn.execute(text(sql), {'ck':ck}).one())


def period_bounds(end, days):
    if not isinstance(end, date) or type(days) is not int or days not in (7,14,28):
        raise ValueError('Kỳ phân tích phải là 7, 14 hoặc 28 ngày.')
    start = end - timedelta(days=days-1)
    return start, end, start-timedelta(days=days), start-timedelta(days=1)


def compare_days(current, reference, flags, start, prev, days):
    expected = {start+timedelta(days=i) for i in range(days)}
    expected_ref = {prev+timedelta(days=i) for i in range(days)}
    if len(current)!=days or len(reference)!=days:
        return False
    if {r['full_date'] for r in current} != expected or {r['full_date'] for r in reference} != expected_ref:
        return False
    return all(start+timedelta(days=i) in flags and prev+timedelta(days=i) in flags and
               flags[start+timedelta(days=i)] == flags[prev+timedelta(days=i)]
               for i in range(days))


def _daily(conn, ck, start, end):
    return [dict(r) for r in conn.execute(text('''SELECT * FROM cinema_dw.vw_ops_daily_kpi_v2
        WHERE cinema_key=:ck AND full_date BETWEEN :a AND :b ORDER BY full_date'''),
        {'ck':ck,'a':start,'b':end}).mappings()]


def _flags(conn, start, end):
    return {r[0]:(r[1],r[2]) for r in conn.execute(text('''SELECT full_date,is_holiday,is_peak_day
        FROM cinema_dw.dim_date WHERE full_date BETWEEN :a AND :b'''),{'a':start,'b':end})}


def _mix(conn, ck, start, end):
    return [dict(r) for r in conn.execute(text('''SELECT product_group,
        sum(combo_invoices) AS invoices,sum(combo_units) AS units
        FROM cinema_dw.vw_ops_combo_mix_v2 v JOIN cinema_dw.dim_date d USING(date_key)
        WHERE v.cinema_key=:ck AND d.full_date BETWEEN :a AND :b GROUP BY product_group
        ORDER BY invoices DESC,product_group'''),{'ck':ck,'a':start,'b':end}).mappings()]


def _attach_mix(totals, mix):
    counts = {r['product_group']:r['invoices'] for r in mix}
    denom = totals['combo_invoices']
    for key, group in [('mkt_mix_rate','MKT_COMBO'),('movie_mix_rate','MOVIE_COMBO')]:
        value = Decimal(counts.get(group,0))
        totals[key] = value/denom if denom and value<=denom else None


def load_operations(engine, user, cinema_key, end, days):
    ck = _scope(user, OPERATIONS, cinema_key)
    start,end,prev,prev_end = period_bounds(end,days)
    with read_transaction(engine) as conn:
        rows = _daily(conn,ck,prev,end)
        current = [r for r in rows if start<=r['full_date']<=end]
        reference = [r for r in rows if prev<=r['full_date']<=prev_end]
        a,b = aggregate_kpis(current),aggregate_kpis(reference)
        cm,rm = _mix(conn,ck,start,end),_mix(conn,ck,prev,prev_end)
        _attach_mix(a,cm); _attach_mix(b,rm)
        comparable = compare_days(current,reference,_flags(conn,prev,end),start,prev,days)
        params={'ck':ck,'a':start,'b':end}
        products = [dict(r) for r in conn.execute(text('''SELECT product_name,product_group,
            sum(units) AS units,sum(invoices) AS invoices FROM cinema_dw.vw_ops_product_mix_v2 v
            JOIN cinema_dw.dim_date d USING(date_key) WHERE v.cinema_key=:ck AND d.full_date BETWEEN :a AND :b
            GROUP BY product_name,product_group ORDER BY units DESC,product_name'''),params).mappings()]
        flavors = [dict(r) for r in conn.execute(text('''SELECT product_group,flavor,sum(units) AS units
            FROM cinema_dw.vw_ops_flavor_analysis_v2 v JOIN cinema_dw.dim_date d USING(date_key)
            WHERE v.cinema_key=:ck AND d.full_date BETWEEN :a AND :b
            GROUP BY product_group,flavor ORDER BY product_group,units DESC'''),params).mappings()]
        addons = [dict(r) for r in conn.execute(text('''SELECT product_name,sum(addon_invoices) AS invoices,
            sum(addon_units) AS units FROM cinema_dw.vw_ops_addon_analysis_v2 v
            JOIN cinema_dw.dim_date d USING(date_key) WHERE v.cinema_key=:ck AND d.full_date BETWEEN :a AND :b
            GROUP BY product_name ORDER BY invoices DESC,product_name'''),params).mappings()]
    # Only operational KPIs and counts are returned to the UI, not revenue totals.
    allowed = {'spp_proxy','admits_proxy','atp','attach_rate','combo_penetration','premium_rate',
        'flavor_upgrade_rate','addon_rate','mkt_mix_rate','movie_mix_rate','ticket_anomaly_rate',
        'fnb_anomaly_rate','ticket_transactions_clean','fnb_invoices','combo_invoices',
        'standard_combo_invoices','eligible_combo_units',
        'recorded_tickets','paid_tickets','zero_price_tickets',
        'confirmed_error_ticket_txns','needs_review_ticket_txns'}
    return {'current':{k:v for k,v in a.items() if k in allowed},
            'reference':{k:v for k,v in b.items() if k in allowed},
            'comparable':comparable,'mix':cm,'products':products,'flavors':flavors,'addons':addons,
            'period':(start,end,prev,prev_end)}


def load_finance(engine,user,cinema_key,end,days):
    ck = _scope(user,FINANCE,cinema_key)
    start,end,prev,prev_end = period_bounds(end,days)
    with read_transaction(engine) as conn:
        rows = _daily(conn,ck,prev,end)
        current=[r for r in rows if start<=r['full_date']<=end]
        reference=[r for r in rows if prev<=r['full_date']<=prev_end]
        by_cinema = [dict(r) for r in conn.execute(text('''
            SELECT c.cinema_key, c.cinema_name,
                   COALESCE(SUM(v.ticket_revenue_clean), 0) AS ticket_revenue_clean,
                   COALESCE(SUM(v.fnb_revenue_clean), 0) AS fnb_revenue_clean,
                   COALESCE(SUM(v.admits_proxy), 0) AS admits_proxy,
                   COALESCE(SUM(v.recorded_tickets), 0) AS recorded_tickets
            FROM cinema_dw.dim_cinema c
            LEFT JOIN (
                SELECT v.cinema_key, v.ticket_revenue_clean, v.fnb_revenue_clean,
                       v.admits_proxy, v.recorded_tickets
                FROM cinema_dw.vw_ops_daily_kpi_v2 v
                JOIN cinema_dw.dim_date d USING(date_key)
                WHERE d.full_date BETWEEN :a AND :b
            ) v ON v.cinema_key = c.cinema_key
            GROUP BY c.cinema_key, c.cinema_name
            ORDER BY c.cinema_key
        '''), {'a': start, 'b': end}).mappings()]
        return {'current':aggregate_kpis(current),'reference':aggregate_kpis(reference),
                'comparable':compare_days(current,reference,_flags(conn,prev,end),start,prev,days),
                'daily':[{'date':r['full_date'],'ticket':r['ticket_revenue_clean'],
                          'fnb':r['fnb_revenue_clean'],
                          'admits':r.get('admits_proxy') or 0} for r in current],
                'by_cinema': by_cinema,
                'period':(start,end,prev,prev_end),'days_present':len(current)}


def load_reviews(engine,user,cinema_key,start,end):
    ck = _scope(user,REVIEWS,cinema_key)
    if not isinstance(start,date) or not isinstance(end,date) or start>end:
        raise ValueError('Khoảng ngày đánh giá không hợp lệ.')
    # No author identity, no financial data, no sync/writes.
    with read_transaction(engine) as conn:
        return [dict(r) for r in conn.execute(text('''SELECT rr.rating,rr.published_date::date AS published_date,
            rr.review_text,nl.sentiment_final,nl.topics FROM cinema_dw.review_raw rr
            LEFT JOIN cinema_dw.review_nlp nl ON rr.review_id=nl.review_id
            WHERE rr.cinema_key=:ck AND rr.published_date::date BETWEEN :a AND :b
            ORDER BY rr.published_date DESC,rr.raw_id DESC'''),
            {'ck':ck,'a':start,'b':end}).mappings()]
