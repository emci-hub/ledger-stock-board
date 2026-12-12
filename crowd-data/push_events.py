"""Push the Event Desk snapshot (reports/event_cards.json from `driver_lab.py event-objects`) to the site.
The token is read from CROWD_SIGNAL_SYNC_TOKEN, never stored or printed. Dry run with --dry-run."""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import requests  # noqa: E402

from crowd_data.config import data_root, load_config  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = load_config()
    P = cfg["signals"]["push"]
    p = data_root(cfg) / "reports" / "event_cards.json"
    if not p.exists():
        sys.exit("No reports/event_cards.json: run driver_lab.py event-objects first.")
    doc = json.loads(p.read_text())
    doc["schema"] = "event-desk/1"
    from crowd_data import universe as UNI
    cut = UNI.trim_doc(doc, int(P.get("events_max_cards", 2000)))     # the site refuses more than 2000 cards: send the newest
    print(f"{len(doc.get('cards', []))} cards, {len(doc.get('cells', []))} cells" + (f" ({cut} oldest cards left out, still on this PC)" if cut else ""))
    if a.dry_run:
        sys.exit(0)
    token = os.environ.get(P["token_env"], "")
    if not token:
        sys.exit(f"{P['token_env']} is not set.")
    r = requests.post(P["site"].rstrip("/") + "/api/events/sync", json=doc, timeout=P["timeout_seconds"],
                      headers={"Authorization": f"Bearer {token}"})
    print(r.status_code, r.text[:300])
    sys.exit(0 if r.status_code == 201 else 1)
