# V2 RFM refresh
Stop Streamlit and any ETL or other writers first. Keep the pre-migration backup.
From the project root run `python scripts/sync_operations_ml.py` once.
The script writes RFM results only to cinema_dw_migration_test, never to cinema_dw.
It compares ticket and showtime records, checks the V2 baseline, reuses the existing
RFM/K-Means functions (k=3..6), checks profile counts and reports SHA-256 fingerprints.
RFM uses the existing definition (independently clean member ticket/F&B rows,
union of transaction IDs); this differs from matched-clean SPP on purpose to
preserve comparability with earlier RFM experiments. No causal interpretation.
The existing save function commits its own transaction. Post-save validation does
not undo that commit. If validation fails, do not use the results until investigated.
The advisory lock coordinates ETL only; stop other writers manually.
Forecast/NLP inputs are compared against the current original database, not the
historical training snapshot. Matching inputs do not certify output freshness.
No forecasting/NLP retraining, DSS refresh, portal integration or production cutover.
Optional focused test: `python -m pytest tests/test_operations_ml_sync.py -q`.
