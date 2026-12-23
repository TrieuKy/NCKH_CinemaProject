"""Reference catalog for synthetic F&B analytics, not a POS catalog.

Prices supplied by the project owner; no assumed price for Toy Story.
New identifiers intentionally do not overlap legacy P01-P08.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Product:
    product_id: str
    product_name: str
    product_category: str
    group: str
    unit_price: int | None
    flavor: str | None = None
    size: str | None = None
    is_combo: bool = False
    base_combo_id: str | None = None
    upgrade_amount: int = 0
    premium: bool = False
    movie_theme: str | None = None
    campaign: str | None = None


SINGLE_PRODUCTS = (
    Product('POP01', 'Bắp ngọt nhỏ', 'snack', 'POPCORN', 59000, 'SWEET', 'SMALL'),
    Product('POP02', 'Bắp caramel nhỏ', 'snack', 'POPCORN', 69000, 'CARAMEL', 'SMALL'),
    Product('POP03', 'Bắp phô mai nhỏ', 'snack', 'POPCORN', 74000, 'CHEESE', 'SMALL'),
    Product('POP04', 'Bắp ngọt lớn', 'snack', 'POPCORN', 64000, 'SWEET', 'LARGE'),
    Product('POP05', 'Bắp caramel lớn', 'snack', 'POPCORN', 74000, 'CARAMEL', 'LARGE'),
    Product('POP06', 'Bắp phô mai lớn', 'snack', 'POPCORN', 83000, 'CHEESE', 'LARGE'),
    Product('POP07', 'Bắp mix', 'snack', 'POPCORN', 83000, 'MIX'),
    Product('DRK01', 'Nước ngọt nhỏ', 'drink', 'DRINK', 32000, size='SMALL'),
    Product('DRK02', 'Nước ngọt lớn', 'drink', 'DRINK', 39000, size='LARGE'),
    Product('DRK03', 'Nước suối', 'drink', 'DRINK', 24000),
    Product('SNK01', "Snack Lay's", 'snack', 'SNACK', 29000),
)


def _standard_variants(prefix: str, name: str, group: str, price: int, premium: bool) -> tuple[Product, ...]:
    return tuple(
        Product(f'{prefix}{i:02d}', f'{name} {label}', 'combo', group,
                price + delta, flavor, is_combo=True,
                base_combo_id=f'{prefix}01', upgrade_amount=delta, premium=premium)
        for i, (label, flavor, delta) in enumerate(
            [('ngọt', 'SWEET', 0), ('phô mai', 'CHEESE', 10000), ('mix', 'MIX', 19000)], 1)
    )


STANDARD_COMBOS = (
    *_standard_variants('MY', 'My Combo', 'MY_COMBO', 95000, False),
    *_standard_variants('CGV', 'CGV Combo', 'CGV_COMBO', 125000, False),
    *_standard_variants('PMY', 'Premium My Combo', 'MY_COMBO', 115000, True),
    *_standard_variants('PCGV', 'Premium CGV Combo', 'CGV_COMBO', 135000, True),
)
SPECIAL_COMBOS = (
    Product('MKT01', 'MKT Combo T12', 'combo', 'MKT_COMBO', 219000, 'SWEET', is_combo=True, campaign='T12'),
    Product('MKT02', 'MKT Combo Christmas', 'combo', 'MKT_COMBO', 249000, 'SWEET', is_combo=True, campaign='CHRISTMAS'),
    Product('MOV01', 'Movie Combo Avengers', 'combo', 'MOVIE_COMBO', 299000, 'SWEET', is_combo=True, movie_theme='Avengers'),
    Product('MOV02', 'Movie Combo Moana', 'combo', 'MOVIE_COMBO', 249000, 'SWEET', is_combo=True, movie_theme='Moana'),
    Product('MOV03', 'Movie Combo Toy Story', 'combo', 'MOVIE_COMBO', None, 'SWEET', is_combo=True, movie_theme='Toy Story'),
)
CATALOG = SINGLE_PRODUCTS + STANDARD_COMBOS + SPECIAL_COMBOS
PRODUCT_BY_ID = {p.product_id: p for p in CATALOG}
# A known price does not establish campaign availability.
PRICED_PRODUCTS = tuple(p for p in CATALOG if p.unit_price is not None)
REGULAR_PRODUCTS = SINGLE_PRODUCTS + STANDARD_COMBOS


def generator_products(*, eligible_special_ids: frozenset[str] = frozenset()) -> list[dict]:
    """Return existing staging-compatible fields; special items require explicit eligibility.

    The caller must determine eligibility from the synthetic date/campaign context.
    Selection weights are deliberately left to the future behavior generator.
    """
    allowed = {p.product_id for p in SPECIAL_COMBOS if p.unit_price is not None}
    if not eligible_special_ids <= allowed:
        raise ValueError('Unknown or unpriced special product')
    selected = REGULAR_PRODUCTS + tuple(p for p in SPECIAL_COMBOS if p.product_id in eligible_special_ids)
    return [dict(product_id=p.product_id, product_name=p.product_name,
                 product_category=p.product_category, is_combo=p.is_combo,
                 unit_price=p.unit_price) for p in selected]
