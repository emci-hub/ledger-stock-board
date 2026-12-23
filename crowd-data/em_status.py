"""Write <data_root>/em-status.json for Em Station (read-only summary, no private data). Run from the repo root:

    python crowd-data/em_status.py            (after a good daily run)
    python crowd-data/em_status.py --failed   (the run errored out: writes status "down")
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from crowd_data import em_status  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402

if __name__ == "__main__":
    root = data_root(load_config())
    doc = em_status.build_failed(pd.Timestamp.now(tz="UTC")) if "--failed" in sys.argv else em_status.build(root)
    if doc is None:
        sys.exit("no run file yet: nothing to write")
    em_status.write(root, doc)
    print(f"em-status: {doc['status']}")
