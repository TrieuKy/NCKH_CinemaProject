from decimal import Decimal
import pytest
from core.operations import COMPONENTS, aggregate_kpis


def row(**kwargs):
    return dict.fromkeys(COMPONENTS,0) | kwargs


def test_weighted_ratios():
    a=row(admits_proxy=10,fnb_revenue_clean=100,ticket_transactions_clean=5,fnb_invoices=2)
    b=row(admits_proxy=90,fnb_revenue_clean=1800,ticket_transactions_clean=45,fnb_invoices=23)
    result=aggregate_kpis([a,b])
    assert result['spp_proxy']==19
    assert result['attach_rate']==Decimal('0.5')
    assert result['average_basket']==76


def test_zero_denominators():
    assert aggregate_kpis([])['spp_proxy'] is None
    assert aggregate_kpis([row(admits_proxy=10)])['spp_proxy']==0


def test_units_not_invoices():
    r=aggregate_kpis([row(eligible_combo_units=8,upgraded_combo_units=3,combo_invoices=4,addon_invoices=1)])
    assert r['flavor_upgrade_rate']==Decimal('0.375')
    assert r['addon_rate']==Decimal('0.25')


def test_invalid_component():
    with pytest.raises(ValueError):
        aggregate_kpis([row(admits_proxy=-1)])
