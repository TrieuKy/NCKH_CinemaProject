import csv
from datetime import date
from random import Random

import pytest

from core.fnb_behavior import FNB_FIELDS, eligible_special_ids, make_invoice, pick_basket
from core.fnb_catalog import PRODUCT_BY_ID
from scripts.generate_fnb_analytics import generate


def ticket(**changes):
    row = dict(txn_id="TXN00000001", show_date="2026-07-20", show_time="19:30:00",
               time_slot="Tối", cinema_id="CN01", customer_id="M001",
               customer_type="MEMBER", channel_code="POS", qty="2", genre="Gia đình",
               is_holiday="0", is_anomaly="0", anomaly_type="")
    row.update(changes)
    return row


def test_campaign_windows():
    assert eligible_special_ids(date(2026, 1, 1)) == ()
    assert eligible_special_ids(date(2025, 12, 1)) == ("MKT01",)
    assert eligible_special_ids(date(2025, 12, 25)) == ("MKT01", "MKT02")
    assert set(eligible_special_ids(date(2026, 7, 20))) == {"MOV01", "MOV02"}
    assert eligible_special_ids(date(2026, 9, 1)) == ()


def test_baskets_valid_and_diverse():
    rng = Random(42)
    baskets = [pick_basket(ticket(), "VIP", rng) for _ in range(3000)]
    assert any(not b for b in baskets)
    assert any(b and all(not p.is_combo for p, _ in b) for b in baskets)
    assert any(any(p.upgrade_amount for p, _ in b) for b in baskets)
    assert any(any(p.group == "MOVIE_COMBO" for p, _ in b) for b in baskets)
    for basket in baskets:
        assert sum(p.is_combo for p, _ in basket) <= 1
        assert len({p.product_id for p, _ in basket}) == len(basket)
        assert all(p.unit_price is not None and qty > 0 for p, qty in basket)
        assert not any(p.group == "MKT_COMBO" for p, _ in basket)


def test_spike_excluded():
    assert pick_basket(ticket(qty="99", is_anomaly="1", anomaly_type="qty_spike"), "VIP", Random(2)) == []


def test_price_and_staging_contract():
    rows = make_invoice(ticket(), [(PRODUCT_BY_ID["MY02"], 2), (PRODUCT_BY_ID["SNK01"], 1)], 1, Random(1), 0)
    assert tuple(rows[0]) == FNB_FIELDS
    assert rows[0]["line_amount"] == 210000
    assert rows[1]["line_amount"] == 29000
    assert len({r["fnb_line_id"] for r in rows}) == 2
    assert all(r["txn_id"] == ticket()["txn_id"] for r in rows)


def test_anomaly_injection():
    rows = make_invoice(ticket(), [(PRODUCT_BY_ID["MY01"], 1)], 1, Random(2), 1)
    assert rows[0]["is_anomaly"] == 1
    assert rows[0]["anomaly_type"] in {"price_zero", "revenue_mismatch"}


def write_input(tmp_path, duplicate=False):
    t = tmp_path / "tickets.csv"
    l = tmp_path / "labels.csv"
    with t.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(ticket()))
        w.writeheader()
        for i in range(500):
            w.writerow(ticket(txn_id=f"TXN{i if not duplicate else 0:08d}"))
    l.write_text("customer_id,latent_segment\nM001,VIP\n", encoding="utf-8")
    return t,l


def test_generate_reproducible_and_no_overwrite(tmp_path):
    t,l = write_input(tmp_path)
    original = t.read_bytes()
    a,b = tmp_path / "a", tmp_path / "b"
    report = generate(t,l,a)
    assert report == generate(t,l,b)
    assert (a / "staging_fnb.csv").read_bytes() == (b / "staging_fnb.csv").read_bytes()
    assert t.read_bytes() == original
    with pytest.raises(FileExistsError):
        generate(t,l,a)
    counts = report["counts"]
    assert counts["ticket_transactions"] == 500
    assert counts["combo_invoices"] + counts["single_only_invoices"] == counts["fnb_invoices"]
    assert 0 < report["raw_attach_rate"] < 1


def test_duplicate_ticket_fails_without_output(tmp_path):
    t,l = write_input(tmp_path, duplicate=True)
    out = tmp_path / "out"
    with pytest.raises(ValueError, match="duplicate txn_id"):
        generate(t,l,out)
    assert not out.exists()
