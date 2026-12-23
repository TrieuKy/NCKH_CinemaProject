"""Aggregate additive daily KPI components, never average daily ratios."""
from decimal import Decimal

RATIOS = {
    'spp_proxy': ('fnb_revenue_clean', 'admits_proxy'),
    'spt': ('fnb_revenue_clean', 'ticket_transactions_clean'),
    'atp': ('ticket_revenue_clean', 'admits_proxy'),
    'attach_rate': ('fnb_invoices', 'ticket_transactions_clean'),
    'average_basket': ('fnb_revenue_clean', 'fnb_invoices'),
    'combo_penetration': ('combo_invoices', 'fnb_invoices'),
    'premium_rate': ('premium_invoices', 'standard_combo_invoices'),
    'flavor_upgrade_rate': ('upgraded_combo_units', 'eligible_combo_units'),
    'addon_rate': ('addon_invoices', 'combo_invoices'),
    'ticket_anomaly_rate': ('ticket_anomaly_transactions', 'ticket_transactions_raw'),
    'fnb_anomaly_rate': ('fnb_anomaly_lines', 'fnb_lines_raw'),
}
COMPONENTS = tuple(sorted({k for pair in RATIOS.values() for k in pair} | {'reference_upgrade_revenue'}))
OPTIONAL_COMPONENTS = (
    'recorded_tickets',
    'paid_tickets',
    'zero_price_tickets',
    'confirmed_error_ticket_txns',
    'needs_review_ticket_txns',
)


def aggregate_kpis(rows):
    totals = {k: Decimal(0) for k in COMPONENTS + OPTIONAL_COMPONENTS}
    for row in rows:
        for k in COMPONENTS:
            value = Decimal(str(row[k]))
            if not value.is_finite() or value < 0:
                raise ValueError(f'Invalid KPI component: {k}')
            totals[k] += value
        for k in OPTIONAL_COMPONENTS:
            if k in row and row[k] is not None:
                value = Decimal(str(row[k]))
                if not value.is_finite() or value < 0:
                    raise ValueError(f'Invalid KPI component: {k}')
                totals[k] += value
    for name, (a, b) in RATIOS.items():
        totals[name] = totals[a] / totals[b] if totals[b] else None
    return totals
