"""One ticket format for every specialist (PROJECT_CONTEXT sections 2 and 4b).

A ticket is written when the signal fires (status "open") and is never edited after that, except to
close it with the real outcome ("closed") or add emci's one-line note ("reviewed"). Missing numbers are
null, never a placeholder. `paper_only` is always true.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

CALLS = ("CALL", "PUT", "NO TRADE")
STATUSES = ("open", "closed", "reviewed")
REQUIRED = ("id", "schema", "desk", "signal_date", "ticker", "call", "specialist", "status", "paper_only",
            "model_version", "odds", "judge")


def ticket_id(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:20]


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def validate(t: dict) -> list[str]:
    errs = [f"{k} missing" for k in REQUIRED if k not in t]
    if t.get("call") not in CALLS:
        errs.append(f"call must be one of {CALLS}")
    if t.get("status") not in STATUSES:
        errs.append(f"status must be one of {STATUSES}")
    if t.get("paper_only") is not True:
        errs.append("paper_only must be true")
    if t.get("call") in ("CALL", "PUT") and not t.get("contract"):
        errs.append("a CALL or PUT ticket needs a contract")
    return errs


def dumps(doc: dict) -> str:
    """Stable JSON: NaN becomes null (never a fake number)."""
    def clean(x):
        if isinstance(x, float) and x != x:
            return None
        if isinstance(x, dict):
            return {k: clean(v) for k, v in x.items()}
        if isinstance(x, list):
            return [clean(v) for v in x]
        return x
    return json.dumps(clean(doc), indent=1, default=str, ensure_ascii=False)
