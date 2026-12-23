"""Official launcher for the single localhost Cinema Analytics application."""
from __future__ import annotations
import os
import subprocess
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
from app.unified_config import child_environment, PAGE_GROUPS


def main():
    missing=[name for _,pages in PAGE_GROUPS for name,_,_ in pages if not (ROOT/'app'/name).is_file()]
    if missing:
        print('Thiếu source trang: '+', '.join(missing),file=sys.stderr)
        return 1
    command=[sys.executable,'-m','streamlit','run',str(ROOT/'app'/'main.py'),
             '--server.address','127.0.0.1','--server.port','8501']
    try:
        return subprocess.call(command,cwd=ROOT,env=child_environment(os.environ))
    except KeyboardInterrupt:
        return 130


if __name__=='__main__':
    raise SystemExit(main())
