# Task 11.2.3B.1 — Read-only F&B preflight

Copy the three files from this package into the corresponding project folders. No existing file is replaced.

From the project root with the existing virtual environment active:

```powershell
python -m pytest tests/test_fnb_preflight.py -v
python -m etl.fnb_preflight
```

The command uses the project connection settings but explicitly targets `cinema_dw` by default. It also verifies the actual database name and starts a PostgreSQL read-only repeatable-read transaction. It never changes database rows, schemas or CSV input files. The existing connection module may write its normal local log file.

The input files are `data/staging_ticket.csv`, `data/operations_v2/staging_fnb.csv` and the adjacent `fnb_generation_report.json`. The preflight verifies the relevant ticket identity, date, minute, cinema, customer, channel, quantity, anomaly, room, movie and amounts against the fact table. It checks F&B CSV schema, referential context, duplicate line and SKU identifiers, allowed price/anomaly patterns, simulated campaign windows and report totals. It also reports monthly combo counts and DB summary lock/source counts. This does not prove equality of every database attribute, test live DB triggers, or validate the quality of synthetic behavior against actual cinema data.

Expected output includes `PASS_READ_ONLY`, 458804 matched tickets, 321162 F&B rows, 246951 F&B invoices, 27 distinct SKUs, 4852 anomaly lines and 28964511000 matched clean F&B revenue. If any check fails, stop; do not bypass the validation or run the existing ETL. Share the error with no credentials or customer identifiers (redact individual transaction IDs if appropriate).

A future dedicated clone can be inspected with:

```powershell
python -m etl.fnb_preflight --database cinema_dw_migration_test
```

This does not create the clone. The migration write phase is deliberately not provided yet. Locked original summaries and the manual showtime must remain unchanged in the original DB. Do not point normal pytest at the migration clone. Recompute affected summary metrics and RFM only in the clone during a subsequent controlled migration.

Local unit tests cover CSV validation and one DB-name guard. The database query itself must be verified against the actual PostgreSQL server before migration.
