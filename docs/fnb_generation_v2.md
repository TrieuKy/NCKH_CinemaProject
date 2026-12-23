# Task 11.2.2 — Synthetic F&B analytics v2

Prerequisite: Task 11.2.1 (`core/fnb_catalog.py`), checkpoint 8cc4fcd.

This is a standalone analytical dataset generator, not a POS or an ETL migration.
It reads existing synthetic `data/staging_ticket.csv` and `data/latent_labels.csv`
without changing them. It writes only `data/operations_v2/staging_fnb.csv` and
`fnb_generation_report.json`. Existing output directories are rejected to avoid
accidental overwrites. No database connection is made.

## Assumptions
- Existing synthetic ticket IDs are unique; F&B inherits ticket date/time, cinema,
  customer and channel. Time is a showtime proxy, not a measured concession sale time.
- Party size, latent member segment, genre, slot, cinema and calendar affect sampling.
  All probabilities are constructed scenarios, not empirical findings.
- One primary combo SKU per invoice (possibly multiple units), plus distinct extras;
  other invoices contain only standalone items. No F&B is generated for qty_spike.
- MKT01 is eligible December 1–31; MKT02 December 15–31, synthetic dates.
- MOV02 merchandise June 1–July 31, 2026; MOV01 July 10–August 31, 2026.
  These are hypothetical merchandise campaign windows, not actual availability or
  corresponding movie screenings. Toy Story is excluded because price is unknown.
- The 80/15/5 example is not forced on every context or the entire year; seasonality
  constrains special combo availability. The report records realized proportions.
- Prices are reference prices supplied by the project owner, not historical prices.
- Independent synthetic F&B line anomalies are injected at 1.5% probability;
  no extra revenue for up-flavor is added separately because variants include it.
- Clean-ticket proxy SPP uses revenue from clean F&B lines matched to clean tickets
  divided by clean ticket quantities. This is not verified attendance.

## Run

```powershell
python -m pytest tests/test_fnb_behavior.py -v
python scripts/generate_fnb_analytics.py
```

Review the JSON report before any ETL changes. Do not load the new CSV into the
existing database using the old ETL: the old product count checks and data refresh
strategy need to be updated in a separate task. Keep original data and backups.
