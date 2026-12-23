"""Send the paper desk page document (today's trade card + scoreboard) to the owner-only /signals page. Paper only.
  python push_paper_desk.py [--date YYYY-MM-DD] [--dry-run]
Token: environment variable named in config signals.push.token_env (never stored, never printed). Same endpoint as push_signals.py."""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from crowd_data import paper_desk_doc as DOC  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.paper_ledger import Ledger  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = load_config()
    doc = DOC.build(Ledger(data_root(cfg) / cfg["paper_desk"]["ledger_file"]), cfg, a.date)
    if a.dry_run:
        print(json.dumps(doc, indent=2)[:4000])
        sys.exit(0)
    import push_signals                      # reuse the one tested sender
    sys.exit(0 if push_signals.send(cfg, doc) < 300 else 1)       # 201 is success: the site answered and stored it
