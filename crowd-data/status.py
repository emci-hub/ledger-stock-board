"""Show download progress without touching anything. Run from the repo root (safe while a download runs):

    python crowd-data/status.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.status import report  # noqa: E402

if __name__ == "__main__":
    print(report(data_root(load_config())))
