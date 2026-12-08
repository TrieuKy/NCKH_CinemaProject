"""Synthetic F&B behavior for analytics only, independent of POS and ETL.

All probabilities and campaign windows are scenario assumptions, not estimates
of real customer behavior or treatment effects.  The input ticket CSV remains
unchanged.  One primary combo SKU at most per invoice, optionally with extras.
"""
from __future__ import annotations

from collections import Counter
from datetime import date
from random import Random
from typing import Mapping

from core.fnb_catalog import PRODUCT_BY_ID, SINGLE_PRODUCTS, Product

# Synthetic campaign periods, deliberately not real cinema promotion dates.
MOVIE_WINDOWS = {
    "MOV01": (date(2026, 7, 10), date(2026, 8, 31)),
    "MOV02": (date(2026, 6, 1), date(2026, 7, 31)),
}
SEGMENT_COMBO = {
    "VIP": 0.72, "Trung thành": 0.61, "Thỉnh thoảng": 0.43,
    "Có nguy cơ rời bỏ": 0.48, "Ngủ đông": 0.40, "Mới": 0.50,
}
SLOT_BUY = {"Sáng": 0.22, "Chiều": 0.38, "Tối": 0.52, "Đêm": 0.52}
CINEMA_SHIFT = {"CN01": 0.03, "CN02": 0.00, "CN03": -0.025}
FNB_FIELDS = (
    "txn_id", "fnb_line_id", "sale_date", "sale_time", "cinema_id",
    "customer_id", "customer_type", "channel_code", "product_id",
    "product_name", "product_category", "is_combo", "qty", "unit_price",
    "line_amount", "is_anomaly", "anomaly_type",
)
REQUIRED_TICKET_FIELDS = frozenset((
    "txn_id", "show_date", "show_time", "time_slot", "cinema_id",
    "customer_id", "customer_type", "channel_code", "qty", "genre",
    "is_holiday", "is_anomaly", "anomaly_type",
))


def eligible_special_ids(day: date) -> tuple[str, ...]:
    """Merchandise availability is a simulated campaign, not film matching."""
    ids = []
    if day.month == 12:
        ids.append("MKT01")
        if day.day >= 15:
            ids.append("MKT02")
    ids.extend(pid for pid, (start, end) in MOVIE_WINDOWS.items()
               if start <= day <= end)
    return tuple(ids)


def _bounded(p: float) -> float:
    return max(0.02, min(0.90, p))


def _choose(rng: Random, items, weights):
    return rng.choices(items, weights=weights, k=1)[0]


def pick_basket(ticket: Mapping[str, str], segment: str | None,
                rng: Random) -> list[tuple[Product, int]]:
    """Return one invoice, or [] for no F&B; never mutate the ticket row."""
    day = date.fromisoformat(ticket["show_date"])
    party = int(ticket["qty"])
    # Ticket quantity spikes are synthetic extra/faulty records, not real parties.
    if ticket["anomaly_type"] == "qty_spike" or party <= 0:
        return []
    slot = ticket["time_slot"]
    if slot not in SLOT_BUY:
        raise ValueError(f"Unknown time_slot: {slot!r}")
    if ticket["customer_type"] != "MEMBER":
        segment = None
    family = ticket["genre"] == "Gia đình"
    busy = day.weekday() >= 5 or ticket["is_holiday"] == "1"
    buy = (SLOT_BUY[slot] + (0.10 if busy else 0)
           + 0.025 * min(party - 1, 3) + (0.025 if family else 0)
           + CINEMA_SHIFT.get(ticket["cinema_id"], 0)
           + (0.045 if segment == "VIP" else 0))
    if rng.random() >= _bounded(buy):
        return []
    combo_prob = SEGMENT_COMBO.get(segment, 0.52)
    combo_prob += 0.055 * min(party - 1, 3) + (0.04 if family else 0)
    items: list[tuple[Product, int]] = []
    if rng.random() < _bounded(combo_prob):
        special = eligible_special_ids(day)
        marketing = [p for p in special if p.startswith("MKT")]
        movie = [p for p in special if p.startswith("MOV")]
        # Conditional probabilities, not forced annual 80/15/5 quotas.
        mkt_p = 0.30 if marketing else 0.0
        movie_p = (0.18 if family or ticket["genre"] == "Hành động" else 0.10) if movie else 0.0
        family_type = _choose(rng, ("regular", "mkt", "movie"),
                              (1 - mkt_p - movie_p, mkt_p, movie_p))
        if family_type == "mkt":
            pid = rng.choice(marketing)
        elif family_type == "movie":
            pid = rng.choice(movie)
        else:
            cgv = rng.random() < (0.23 if party == 1 else 0.65 if party == 2 else 0.81)
            premium_p = 0.25 + (0.15 if segment == "VIP" else 0) + (0.04 if family else 0)
            premium = rng.random() < premium_p
            prefix = ("P" if premium else "") + ("CGV" if cgv else "MY")
            up_p = 0.26 + (0.10 if segment == "VIP" else 0) + (0.04 if busy else 0)
            variant = _choose(rng, ("01", "02", "03"), (1-up_p, up_p*0.60, up_p*0.40))
            pid = prefix + variant
        primary = PRODUCT_BY_ID[pid]
        # Multiple units of the same combo are possible for bigger parties.
        items.append((primary, 2 if party >= 3 and rng.random() < 0.18 else 1))
        extras_p = 0.10 + 0.065 * min(party - 1, 3)
        n_extra = (1 + int(rng.random() < 0.18)) if rng.random() < extras_p else 0
    else:
        n_extra = 1 + int(rng.random() < 0.42) + int(party >= 3 and rng.random() < 0.30)
    # Distinct add-on SKUs. Never count the ingredients of a combo as separate sales.
    pool = list(SINGLE_PRODUCTS)
    for _ in range(n_extra):
        weights = [1.35 if p.group == "DRINK" else 0.8 if p.group == "SNACK" else 1.0
                   for p in pool]
        item = _choose(rng, pool, weights)
        pool.remove(item)
        items.append((item, 2 if party >= 3 and rng.random() < 0.25 else 1))
    return items


def make_invoice(ticket: Mapping[str, str], basket: list[tuple[Product, int]],
                 first_line: int, rng: Random, anomaly_rate: float = 0.015) -> list[dict]:
    """Emit the original staging schema. Upgrades are included once in SKU price."""
    if not 0 <= anomaly_rate <= 1:
        raise ValueError("anomaly_rate must be between zero and one")
    rows = []
    for offset, (product, qty) in enumerate(basket):
        if product.unit_price is None or qty <= 0:
            raise ValueError("Unpriced product or invalid quantity")
        unit = product.unit_price
        amount = unit * qty
        anomaly = ""
        if rng.random() < anomaly_rate:
            anomaly = rng.choice(("price_zero", "revenue_mismatch"))
            if anomaly == "price_zero":
                unit = amount = 0
            else:
                amount += 15000
        rows.append(dict(
            txn_id=ticket["txn_id"], fnb_line_id=f"FNB{first_line+offset:08d}",
            sale_date=ticket["show_date"], sale_time=ticket["show_time"],
            cinema_id=ticket["cinema_id"], customer_id=ticket["customer_id"],
            customer_type=ticket["customer_type"], channel_code=ticket["channel_code"],
            product_id=product.product_id, product_name=product.product_name,
            product_category=product.product_category, is_combo=int(product.is_combo),
            qty=qty, unit_price=unit, line_amount=amount,
            is_anomaly=int(bool(anomaly)), anomaly_type=anomaly,
        ))
    return rows


def update_report(stats: Counter, ticket: Mapping[str, str],
                  basket: list[tuple[Product, int]], rows: list[dict]) -> None:
    stats["ticket_transactions"] += 1
    clean_ticket = ticket["is_anomaly"] == "0"
    if clean_ticket:
        stats["clean_ticket_transactions"] += 1
        stats["clean_tickets_sold"] += int(ticket["qty"])
    if not rows:
        return
    stats["fnb_invoices"] += 1
    stats["fnb_lines"] += len(rows)
    stats["anomaly_lines"] += sum(r["is_anomaly"] for r in rows)
    if clean_ticket:
        stats["matched_clean_fnb_revenue"] += sum(r["line_amount"] for r in rows if not r["is_anomaly"])
        stats["clean_ticket_with_clean_fnb"] += int(any(not r["is_anomaly"] for r in rows))
    for product, qty in basket:
        stats[f"sku_units:{product.product_id}"] += qty
    primary = next((p for p, _ in basket if p.is_combo), None)
    if primary is None:
        stats["single_only_invoices"] += 1
        return
    stats["combo_invoices"] += 1
    stats[f"combo_group:{primary.group}"] += 1
    stats["combo_with_addon"] += int(any(not p.is_combo for p, _ in basket))
    if primary.base_combo_id:
        stats["standard_combo_invoices"] += 1
        stats["premium_invoices"] += int(primary.premium)
        stats["upgraded_combo_invoices"] += int(primary.upgrade_amount > 0)
