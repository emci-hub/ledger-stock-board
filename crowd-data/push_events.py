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
    ap.add_argument("--allow-no-today", action="store_true", help="push even if the Today board did not build (the site then loses Today and Stock until the next good push)")
    a = ap.parse_args()
    cfg = load_config()
    P = cfg["signals"]["push"]
    p = data_root(cfg) / "reports" / "event_cards.json"
    if not p.exists():
        sys.exit("No reports/event_cards.json: run driver_lab.py event-objects first.")
    doc = json.loads(p.read_text())
    doc["schema"] = "event-desk/1"
    cap = int(P.get("max_cards", 2000))                      # the site refuses more than this many cards (services/eventDesk.js MAX_CARDS)
    cards = sorted(doc.get("cards", []), key=lambda c: str(c.get("day0", "")), reverse=True)
    if len(cards) > cap:                                       # never fail the whole push over history: send the newest, and say how many older ones were left out
        doc["cards"] = cards[:cap]
        doc["cards_trimmed"] = {"kept": cap, "omitted": len(cards) - cap, "oldest_kept": str(cards[cap - 1].get("day0", ""))}
    try:                                                       # Phase 3 Today board rides in the same snapshot; a failure here never blocks the Event Desk push
        from crowd_data import today_doc as TD
        doc["today"] = TD.build(data_root(cfg), cfg)
        print(f"today board: {len(doc['today']['cards'])} names, weather {'yes' if doc['today']['weather'].get('available') else 'no'}")
    except Exception as e:                                     # noqa: BLE001
        doc["today"] = {"schema": "today-board/1", "error": str(e)[:300]}
        print(f"today board not built: {e}")
    from crowd_data import push_guard as PG
    good, why = PG.today_pushable(doc)
    if not good and not a.allow_no_today:                      # the site shows the NEWEST snapshot: sending one without its Today board would blank Today and Stock
        print(f"NOT pushed: {why}. The last good snapshot stays on the site. Fix the cause, or pass --allow-no-today to send it anyway.")
        sys.exit(2)
    blockers, warns = PG.price_sanity(doc)                      # a card whose price or date does not match its own ticker's chart never ships
    if isinstance(doc.get("today"), dict):
        doc["today"]["checks"] = {"price_sanity": "blocked" if blockers else "ok", "warnings": warns[:20]}
    for w in warns:
        print(f"warning: {w}")
    if blockers and not a.allow_no_today:
        print("NOT pushed: price/ticker check failed: " + "; ".join(blockers[:8]) + ". The last good snapshot stays on the site.")
        sys.exit(2)
    print(f"{len(doc.get('cards', []))} cards, {len(doc.get('cells', []))} cells" + (f" ({doc['cards_trimmed']['omitted']} older cards left out)" if doc.get("cards_trimmed") else ""))
    if a.dry_run:
        sys.exit(0)
    token = os.environ.get(P["token_env"], "")
    if not token:
        sys.exit(f"{P['token_env']} is not set.")
    r = requests.post(P["site"].rstrip("/") + "/api/events/sync", json=doc, timeout=P["timeout_seconds"],
                      headers={"Authorization": f"Bearer {token}"})
    print(r.status_code, r.text[:300])
    sys.exit(0 if r.status_code == 201 else 1)
