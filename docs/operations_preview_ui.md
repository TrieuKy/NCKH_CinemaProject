# Operations UI research preview

Run from repository root using the existing virtual environment:

`python -m streamlit run scripts/operations_preview_ui.py --server.address 127.0.0.1 --server.port 8502`

Use the local URL only. No authentication or cinema-level authorization is implemented in this standalone preview. Do not expose to other users or add it to the existing navigation before authorization is implemented. It reads only the migration clone, verifies V2 totals, and uses existing analytics and recommendation modules. Date range is historical. Targets and service readiness are simulation inputs, not saved or verified operational facts. No changes to existing files, facts, or models. The application must be smoke-tested on the owner's machine; syntax checking alone does not verify the UI or database connection.
