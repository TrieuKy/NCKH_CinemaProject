"""Generate F&B v2 from existing synthetic tickets, into a separate directory.

Does not write tickets, labels, staging database or existing F&B CSV.
Run from the project root: python scripts/generate_fnb_analytics.py
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.fnb_behavior import (FNB_FIELDS, REQUIRED_TICKET_FIELDS, MOVIE_WINDOWS,
                               make_invoice, pick_basket, update_report)


def read_labels(path: Path) -> dict[str, str]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"customer_id", "latent_segment"} <= set(reader.fieldnames or ()):
            raise ValueError("Invalid latent labels CSV")
        labels = {}
        for row in reader:
            key = row["customer_id"]
            if not key or key in labels:
                raise ValueError("Missing/duplicate customer_id in latent labels")
            labels[key] = row["latent_segment"]
        return labels


def generate(tickets: Path, labels: Path, output_dir: Path, seed: int = 42) -> dict:
    # No overwrite: even an existing empty output directory must be renamed/removed manually.
    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists: {output_dir}")
    if not tickets.is_file() or not labels.is_file():
        raise FileNotFoundError("Existing synthetic ticket and latent-label CSV files are required")
    segments = read_labels(labels)
    rng = Random(seed)
    anomaly_rng = Random(seed + 1)
    stats = Counter()
    seen = set()
    line_number = 1
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    # Write to a temporary sibling directory; publish only after validation succeeds.
    with TemporaryDirectory(prefix="fnb_v2_", dir=output_dir.parent) as temp:
        work = Path(temp) / "result"
        work.mkdir()
        with tickets.open(encoding="utf-8-sig", newline="") as src, (work / "staging_fnb.csv").open("w", encoding="utf-8", newline="") as dst:
            reader = csv.DictReader(src)
            missing = REQUIRED_TICKET_FIELDS - set(reader.fieldnames or ())
            if missing:
                raise ValueError(f"Missing ticket columns: {sorted(missing)}")
            writer = csv.DictWriter(dst, fieldnames=FNB_FIELDS)
            writer.writeheader()
            for ticket in reader:
                tid = ticket["txn_id"]
                if not tid or tid in seen:
                    raise ValueError(f"Missing/duplicate txn_id: {tid!r}")
                seen.add(tid)
                if ticket["is_anomaly"] not in ("0", "1") or ticket["is_holiday"] not in ("0", "1"):
                    raise ValueError(f"Invalid binary flags for {tid}")
                if ticket["customer_type"] == "MEMBER" and ticket["customer_id"] not in segments:
                    stats["members_without_label_transactions"] += 1
                basket = pick_basket(ticket, segments.get(ticket["customer_id"]), rng)
                rows = make_invoice(ticket, basket, line_number, anomaly_rng)
                writer.writerows(rows)
                line_number += len(rows)
                update_report(stats, ticket, basket, rows)
        if not stats["ticket_transactions"] or not stats["fnb_lines"]:
            raise ValueError("No tickets or no F&B generated; check input and sample size")
        def ratio(n, d):
            return round(n / d, 6) if d else None
        report = {
            "dataset": "synthetic F&B analytics v2", "seed": seed,
            "source_ticket_file": str(tickets), "source_labels_file": str(labels),
            "campaign_assumptions": {"MKT01": "December 1-31", "MKT02": "December 15-31",
                                     **{k: [a.isoformat(), b.isoformat()] for k, (a,b) in MOVIE_WINDOWS.items()}},
            "counts": dict(sorted(stats.items())),
            "raw_attach_rate": ratio(stats["fnb_invoices"], stats["ticket_transactions"]),
            "clean_attach_rate": ratio(stats["clean_ticket_with_clean_fnb"], stats["clean_ticket_transactions"]),
            "combo_penetration_raw": ratio(stats["combo_invoices"], stats["fnb_invoices"]),
            "combo_mix_raw": {k: ratio(stats[f"combo_group:{k}"], stats["combo_invoices"])
                              for k in ("MY_COMBO", "CGV_COMBO", "MKT_COMBO", "MOVIE_COMBO")},
            "standard_upgrade_invoice_rate_raw": ratio(stats["upgraded_combo_invoices"], stats["standard_combo_invoices"]),
            "spp_clean_ticket_proxy": ratio(stats["matched_clean_fnb_revenue"], stats["clean_tickets_sold"]),
            "fnb_line_anomaly_rate": ratio(stats["anomaly_lines"], stats["fnb_lines"]),
            "notes": ["All behavior probabilities and campaign dates are synthetic assumptions.",
                      "Raw mix describes generated invoice intent before anomaly injection.",
                      "SPP uses clean tickets sold as a proxy, not verified attendance.",
                      "Movie merchandise campaigns are not evidence that the corresponding movies are screening."],
        }
        (work / "fnb_generation_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        if output_dir.exists():
            raise FileExistsError(output_dir)
        work.rename(output_dir)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tickets", type=Path, default=ROOT / "data/staging_ticket.csv")
    parser.add_argument("--labels", type=Path, default=ROOT / "data/latent_labels.csv")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data/operations_v2")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    try:
        report = generate(args.tickets, args.labels, args.output_dir, args.seed)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Generation failed: {exc}\n")
    print(json.dumps(report, ensure_ascii=True, indent=2))
    print(f"Created: {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
