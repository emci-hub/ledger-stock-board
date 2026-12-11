"""End-to-end smoke of `event-objects` on a tiny synthetic store, with the chart, regime, timeline-model and mood dials ON.
The command is wired from many parts; this guards the wiring (tuple shapes, columns), not the numbers."""
import copy
import importlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from crowd_data.config import load_config

ROOT = Path(__file__).resolve().parent.parent


def _prices(n, seed, start="2022-06-01"):
    rng = np.random.default_rng(seed)
    d = pd.bdate_range(start, periods=n)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    return pd.DataFrame({"date": d, "close": c, "adj_close": c, "adj_volume": rng.integers(1_000_000, 2_000_000, n).astype(float),
                         "volume": rng.integers(1_000_000, 2_000_000, n).astype(float), "open": c, "high": c, "low": c})


def test_event_objects_runs_end_to_end_with_all_dials(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT))
    DL = importlib.import_module("driver_lab")
    cfg = copy.deepcopy(load_config())
    dl = cfg["driver_lab"]
    for k in ("event_objects", "timelines", "chart_view", "regime_blocks", "section_tests"):
        dl[k]["enabled"] = True
    dl["timeline_model"]["enabled"] = True
    dl["timeline_model"]["mood"]["enabled"] = True
    dl["bootstrap"] = None
    dl["timeline_model"]["bootstrap_resamples"] = 50
    dl["timeline_model"]["train_end"] = "2024-06-30"
    dl["timeline_model"]["test_start"] = "2024-07-01"
    dl["timeline_model"]["names"] = ["AAA"]
    store = tmp_path / "store" / "stocks"
    store.mkdir(parents=True)
    for t, s in (("AAA", 1), ("BBB", 2), ("SPY", 3), ("SMH", 4)):
        _prices(900, s).to_parquet(store / f"{t}.parquet", index=False)
    days = pd.bdate_range("2022-06-01", periods=900)
    feed = pd.DataFrame([{"ticker": t, "accession": f"{t}{k}", "day0": days[40 + 25 * k], "tier": "confirmed" if k % 2 else "good",
                          "category": "GUIDANCE_CUT" if k % 2 else "EARNINGS_BEAT", "grade": 7.0, "reason": "r", "label": "L", "current_version": True}
                         for t in ("AAA", "BBB") for k in range(30)])
    monkeypatch.setattr(DL, "data_root", lambda c: tmp_path)
    monkeypatch.setattr(DL.RF, "build", lambda c, r: feed)
    import crowd_data.corpus as CORPUS
    monkeypatch.setattr(CORPUS, "ai_race_tickers", lambda c: ["AAA", "BBB"])
    monkeypatch.setattr(DL, "read_options", lambda *a, **k: pd.DataFrame())
    monkeypatch.setattr(DL, "read_filings", lambda *a, **k: None)
    dl["good_events"]["enabled"] = False
    dl["event_tickets"]["enabled"] = False
    ns = type("A", (), {})()
    DL.cmd_event_objects(cfg, ns)
    import json
    doc = json.loads((tmp_path / "reports" / "event_cards.json").read_text())
    assert doc["cards"] and "timeline_model" in doc and "quick" in doc["timeline_model"] and doc["charts"]
    assert any(m["section"] == "8c" for m in doc["map"])
    assert "quick2" in doc["timeline_model"] and any(m["section"] in ("9c", "9d", "10a") for m in doc["map"])
    assert doc["charts"]["AAA"]["net"] is not None
