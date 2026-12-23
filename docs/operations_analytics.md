# Operations Analytics — Phase 11

Install only on cinema_dw_migration_test with `python scripts/setup_operations.py`.
The script installs views and reconciles the exact V2 baseline in one transaction.
On any failure the DDL is rolled back. `--rollback` removes only these views (no CASCADE).
No existing fact or model data is changed. No POS functions.

## Grain and scope
- Product catalog: one product key, explicit V2 mapping; legacy/unknown not silently classified.
- Clean F&B line: positive quantity, clean linked ticket and line, matching keys. Ticket date/time is the recorded showtime, not actual purchase time.
- Invoice: one linked ticket transaction with at least one clean F&B line. An invoice with a flagged line can still contribute other clean lines; do not call it an entirely clean invoice.
- Daily KPI: one date/cinema from fact_ticket; excludes MANUAL summary-only records. No actual attendance measured. Ratios null for zero denominators.
- Product/Combo/Flavor/Add-on: date/cinema plus relevant group or SKU. Distinct invoice counts across groups can overlap; V2 has one primary combo per invoice. Add-on counts across SKUs overlap.
- SPP proxy = matched clean revenue / clean positive ticket quantity; SPT = same revenue / clean positive ticket transaction count; ATP = clean ticket revenue / clean positive quantity.
- Attach rate = invoices with a clean line / clean positive ticket transactions. Basket = matched clean revenue / these invoices.
- Premium rate = invoices with premium / invoices with regular or premium My/CGV. Upgrade rate = upgraded units / eligible My/CGV units (not invoice rate). Reference upgrade revenue = catalog delta x units, already included in line revenue, never added again.
- Add-on rate = invoices with combo and non-combo line / combo invoices. Not offer acceptance.
- Raw anomaly rates retain raw denominators. Daily ratios must be recomputed from summed components; `aggregate_kpis` does this.

All prices and campaign/behavior inputs are synthetic research assumptions or user-supplied reference prices. No claim of causal effectiveness. No campaign availability inferred from sales absence. No occupancy metric yet; requires capacity at unique showtime grain and handling summary-only records. No RBAC change yet; do not expose detailed revenue to Supervisor until access controls are implemented. Models copied from V1 are stale.

## Verification
Run `python -m pytest tests/test_operations.py -q` (optional focused Python tests) and `python scripts/setup_operations.py` (required real DB checks). No full suite until milestone. Expected status PASS_OPERATIONS_ANALYTICS, 1095 daily rows, SPP proxy ~35951.10, attach ~0.533299. Setup intentionally tied to accepted V2 snapshot, not general ETL. SQL integration must be validated locally.
