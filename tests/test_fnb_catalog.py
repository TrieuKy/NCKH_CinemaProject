import pytest
from core.fnb_catalog import CATALOG, PRODUCT_BY_ID, PRICED_PRODUCTS, STANDARD_COMBOS, generator_products


def test_catalog_ids_and_prices():
    assert len(CATALOG) == len(PRODUCT_BY_ID) == 28
    assert len(PRICED_PRODUCTS) == 27
    assert not set(PRODUCT_BY_ID) & {f'P{i:02d}' for i in range(1, 9)}
    assert all(p.unit_price > 0 for p in PRICED_PRODUCTS)
    assert PRODUCT_BY_ID['MOV03'].unit_price is None


@pytest.mark.parametrize('prefix,base', [('MY',95000),('CGV',125000),('PMY',115000),('PCGV',135000)])
def test_upgrade_prices(prefix, base):
    for i, delta in enumerate((0,10000,19000),1):
        p = PRODUCT_BY_ID[f'{prefix}{i:02d}']
        assert p.unit_price == base + delta
        assert p.upgrade_amount == delta
        assert p.base_combo_id == f'{prefix}01'
        assert p.is_combo


def test_generator_requires_special_eligibility():
    regular = generator_products()
    assert len(regular) == 23
    assert all(not p['product_id'].startswith(('MOV','MKT')) for p in regular)
    special = generator_products(eligible_special_ids=frozenset({'MOV01','MKT02'}))
    assert len(special) == 25
    assert {p['product_id'] for p in special} >= {'MOV01','MKT02'}
    with pytest.raises(ValueError):
        generator_products(eligible_special_ids=frozenset({'MOV03'}))


def test_staging_fields():
    assert all(set(p) == {'product_id','product_name','product_category','is_combo','unit_price'} for p in generator_products())
    assert len(STANDARD_COMBOS) == 12
