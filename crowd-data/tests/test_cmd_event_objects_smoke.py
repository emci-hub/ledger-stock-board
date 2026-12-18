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
    fil = pd.DataFrame([{"ticker": "AAA", "accession": "x1", "filed": days[300], "accepted": days[300] + pd.Timedelta(hours=21), "items": "5.02,9.01", "form": "8-K"},
                        {"ticker": "AAA", "accession": "x2", "filed": days[500], "accepted": days[500] + pd.Timedelta(hours=21), "items": "8.01", "form": "8-K"}])
    monkeypatch.setattr(DL, "read_filings", lambda r, t, *a, **k: fil if t == "AAA" else None)
    import crowd_data.filing_text as FT
    monkeypatch.setattr(FT, "_read_cache", lambda r, t, acc: [("", "the chief executive officer resigned effective immediately." if acc == "x1" else "we received a subpoena.")])
    dl["story_chains"]["enabled"] = True
    dl["case_paths"]["enabled"] = True
    dl["magnitude"]["enabled"] = True
    dl["universe"].update({"enabled": True, "core": ["AAA", "BBB"], "show_layer_map": False})
    import crowd_data.league_blind as LB0                              # the one live universe is the frozen list: make it the two test names
    monkeypatch.setattr(LB0, "frozen_universe", lambda c: pd.DataFrame({"ticker": ["AAA", "BBB"]}))
    dl["graph"]["enabled"] = True
    dl["timeline_model"]["cells"]["enabled"] = True
    dl["graph"]["min_abs_x0"] = 0.5
    dl["graph"]["edges"] = dl["graph"]["edges"] + [{"src": "AAA", "dst": "BBB", "type": "customer", "status": "verified", "note": "t"}]
    dl["magnitude"]["min_group"] = 3
    (tmp_path / "store" / "shares").mkdir(parents=True)
    for t_ in ("AAA", "BBB"):
        (tmp_path / "store" / "shares" / f"{t_}.json").write_text('{"ticker": "%s", "facts": [{"end": "2022-03-31", "filed": "2022-05-01", "val": 5000000000}]}' % t_)
    dl["case_paths"]["sample_ticker"] = "AAA"
    dl["case_paths"]["sample_window"] = ["2022-06-01", "2026-12-31"]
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
    assert doc["story"]["exits"]["found"] == 1 and doc["story"]["legal"]["hits"] == 1
    assert {"11a", "11b", "11c", "11d", "11e"} <= {m["section"] for m in doc["map"]}
    cp = doc["case_paths"]
    assert cp["categories"] and cp["events_with_paths"] > 0 and cp["sample"]["ticker"] == "AAA"
    assert {"12a", "12b", "12c", "12d"} <= {m["section"] for m in doc["map"]}
    assert any(e["found"] for e in cp["sample"]["events"]) or cp["sample"]["events"]
    mg = doc["magnitude"]
    assert mg["events"] > 0 and mg["coverage"]["size"] > 0 and "good" in mg["conditioning"]["sides"]
    assert {"13a", "13b", "13c", "13d", "13e", "13f", "13g", "13h", "13i", "13j", "13k"} <= {m["section"] for m in doc["map"]}
    gr = doc["graph"]
    assert gr["version"] >= 1 and any(e["src"] == "AAA" and e["dst"] == "BBB" for e in gr["edges"])
    assert any(e["src"] == "AAA" and e.get("lags") for e in gr["edges"])
    assert {"14a", "14b", "14c", "14d", "14e", "14f", "14g"} <= {m["section"] for m in doc["map"]}
    assert doc["universe"]["corrections"] and doc["hidden_tickers"] == []
    assert len(doc["integration"]) >= 20 and any(r["linked"] for r in doc["integration"])
    assert "quick4" in doc["timeline_model"] and {"15a", "15b", "15c"} <= {m["section"] for m in doc["map"]}
    by = {r["factor"]: r for r in doc["integration"]}
    assert by["Valuation (P/S, P/E)"]["rating"] == "red" and not by["Signal vs options"]["linked"]
    assert by["Company size (market cap)"]["linked"] and by["Jumpiness (pre-event volatility)"]["linked"]
