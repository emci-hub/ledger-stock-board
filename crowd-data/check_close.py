"""Run from the repo root: python crowd-data/check_close.py  (exit 1 = some names lack the last session's close)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from crowd_data.close_check import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
