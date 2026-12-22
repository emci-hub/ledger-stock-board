"""Paper-only CPI vs FOMC split (measurement, never on the site). Reads the stored daily Yahoo chains, adds any newly gradable events, writes <data_root>/reports/macro_split.json.
    python crowd-data\\macro_split_run.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from crowd_data import macro_split as MS  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402

if __name__ == "__main__":
    cfg = load_config()
    res = MS.run(data_root(cfg), cfg, pd.Timestamp.today().normalize())
    print(json.dumps(res, indent=1))
    sys.exit(1 if "error" in res else 0)
