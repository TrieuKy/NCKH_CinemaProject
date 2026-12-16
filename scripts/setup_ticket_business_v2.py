"""Deploy Task H versioned V2 business-semantics views to the isolated V2 database only."""
from __future__ import annotations

import os
from pathlib import Path
import sqlalchemy as sa
from dotenv import load_dotenv

from app.unified_config import TARGET
from etl.db import assert_isolated_test_db


def main() -> None:
    load_dotenv(override=False)
    url = sa.URL.create(
        "postgresql+psycopg2",
        username=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", "123"),
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5000")),
        database=TARGET,
    )
    engine = sa.create_engine(url)
    assert_isolated_test_db(engine)
    sql_path = Path(__file__).resolve().parents[1] / "sql" / "10_ticket_business_v2.sql"
    sql_text = sql_path.read_text(encoding="utf-8")
    with engine.begin() as conn:
        actual_db = conn.execute(sa.text("SELECT current_database()")).scalar_one()
        if actual_db != TARGET:
            raise RuntimeError(f"Refusing to deploy outside {TARGET}: got {actual_db}")
        conn.execute(sa.text(sql_text))
        totals = conn.execute(sa.text("""
            SELECT
                SUM(recorded_ticket_txns) AS recorded_txns,
                SUM(recorded_tickets) AS recorded_tickets,
                SUM(paid_tickets) AS paid_tickets,
                SUM(zero_price_tickets) AS zero_price_tickets,
                SUM(eligible_tickets) AS eligible_tickets,
                SUM(net_ticket_revenue) AS net_ticket_revenue,
                SUM(fnb_invoices) AS fnb_invoices,
                SUM(fnb_revenue_net) AS fnb_revenue_net
            FROM cinema_dw.vw_ops_daily_kpi_v2
        """)).mappings().first()
    print("Deployed vw_ops_*_v2 to", TARGET)
    print(dict(totals))


if __name__ == "__main__":
    main()
