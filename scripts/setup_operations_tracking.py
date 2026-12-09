"""Create only the research trial table, on the isolated V2 clone."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.operations_portal_access import create_trial_engine, require_target, TARGET
from app.operations_tracking import DDL
from scripts.setup_operations_portal import check_baseline
from sqlalchemy import text

def main():
    engine=create_trial_engine()
    try:
        require_target(engine.url.database)
        with engine.begin() as conn:
            require_target(engine.url.database,conn.execute(text('SELECT current_database()')).scalar_one())
            check_baseline(conn)
            conn.execute(text(DDL))
        print('PASS_OPERATIONS_TRACKING_SETUP:',TARGET)
    finally: engine.dispose()

if __name__=='__main__': main()
