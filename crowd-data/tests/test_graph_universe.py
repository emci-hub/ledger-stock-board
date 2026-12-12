import json

import numpy as np
import pandas as pd

from crowd_data import graph as GR
from crowd_data import universe as UNI
from crowd_data.config import load_config


def _frames(n=400, follower_sign=1.0, seed=3):
    rng = np.random.default_rng(seed)
    d = pd.bdate_range("2023-01-02", periods=n)
    src = rng.normal(0, 1, n)
    dst = follower_sign * 0.6 * src + rng.normal(0, 0.3, n)
    f = lambda a: (pd.DataFrame({"date": d, "ret": a, "abn": a}), 1.0)
    return {"S": f(src), "D": f(dst)}, d, src


def _objs(d, src, k=60):
    idx = [i for i in np.argsort(-np.abs(src)) if 5 < i < len(d) - 5][:k]
    return pd.DataFrame([{"ticker": "S", "day0": d[i], "era": "ai_race", "x0": float(src[i]), "tier": "good" if src[i] > 0 else "confirmed", "grade": 7.0} for i in idx])


def _cfg():
    cfg = load_config()
    g = cfg["driver_lab"]["graph"]
    g["min_abs_x0"], g["min_events"], g["green_events"] = 1.0, 8, 30
    return cfg


def test_positive_edge_is_positive_and_splits_exist():
    fr, d, src = _frames()
    cfg = _cfg()
    m = GR.measure_edge({"src": "S", "dst": "D", "type": "customer", "status": "verified"}, _objs(d, src), fr, cfg, pd.Series(0.0, index=d), set(d[:100]))
    assert m["n"] >= 30 and m["sign"].startswith("positive") and m["rating"] == "green"
    assert {"source_down", "source_up", "inside_regime_block", "outside_regime_block"} <= set(m["splits"])
    assert m["capture_median"] > 0.3


def test_rival_rotation_is_negative():
    fr, d, src = _frames(follower_sign=-1.0)
    m = GR.measure_edge({"src": "S", "dst": "D", "type": "competitor", "status": "unverified"}, _objs(d, src), fr, _cfg(), None, None)
    assert m["sign"].startswith("negative") and m["capture_median"] < 0


def test_missing_follower_and_thin_history_are_labelled():
    fr, d, src = _frames()
    cfg = _cfg()
    assert "no price series" in GR.measure_edge({"src": "S", "dst": "NOPE", "type": "x", "status": "verified"}, _objs(d, src), fr, cfg)["why"]
    short = dict(fr)
    short["D"] = (fr["D"][0].tail(20).reset_index(drop=True), 1.0)
    m = GR.measure_edge({"src": "S", "dst": "D", "type": "x", "status": "verified"}, _objs(d, src), short, cfg)
    assert m["thin_history"] is True


def test_spill_uses_sourced_edges_only_and_is_capped():
    fr, d, src = _frames()
    cfg = _cfg()
    o = _objs(d, src)
    sourced = GR.measure_edge({"src": "S", "dst": "D", "type": "customer", "status": "verified"}, o, fr, cfg)
    hypo = {**sourced, "status": "unverified"}
    assert "D" in GR.spill_series(o, fr, [sourced], cfg)
    assert GR.spill_series(o, fr, [hypo], cfg) == {}
    sp = GR.spill_series(o, fr, [sourced], cfg)["D"]
    assert sp.abs().max() <= cfg["driver_lab"]["graph"]["spill"]["cap"] + 1e-9


def test_snapshot_bumps_version_only_when_edges_change(tmp_path):
    cfg = _cfg()
    e1 = [{"src": "A", "dst": "B", "type": "customer", "status": "verified"}]
    a = GR.snapshot(tmp_path, cfg, e1)
    b = GR.snapshot(tmp_path, cfg, e1)
    c = GR.snapshot(tmp_path, cfg, e1 + [{"src": "B", "dst": "C", "type": "supplier", "status": "sec_10k"}])
    assert a["version"] == b["version"] == 1 and not b["new_version"] and c["version"] == 2
    assert (tmp_path / "store" / "graph" / "graph_v1.json").exists()


def test_universe_hides_but_keeps_card_links():
    cfg = _cfg()
    doc = {"cards": [{"ticker": "NVDA"}, {"ticker": "BA"}, {"ticker": "MU"}], "charts": {"NVDA": {"events": [{"ci": 0}]}, "BA": {"events": [{"ci": 1}]}, "MU": {"events": [{"ci": 2}]}},
           "timelines": {"BA": {}}, "tickets": {"recent": [{"ticker": "BA"}, {"ticker": "NVDA"}]}}
    hid = UNI.hide_doc(doc, cfg)
    assert hid == ["BA"] and [c["ticker"] for c in doc["cards"]] == ["NVDA", "MU"]
    assert doc["charts"]["MU"]["events"][0]["ci"] == 1 and "BA" not in doc["charts"] and len(doc["tickets"]["recent"]) == 1


def test_background_facts_are_sourced_or_unverified():
    cfg = _cfg()
    cor = UNI.read_csv(cfg, "corrections_file")
    for r in cor.itertuples():
        assert r.status in ("verified", "reported", "unverified")
        if r.status != "unverified":
            assert str(r.source_url).startswith("http") and str(r.retrieved_on).startswith("2026-")
    an = UNI.anchors(cfg)
    assert (an[an["status"] != "unverified"]["source_url"].astype(str).str.startswith("http")).all()
    assert "ANT" in set(an["ticker"]) and any(r.subject == "Anthropic" and "public" in r.verified_fact for r in cor.itertuples())


def test_audit_sec_reports_missing_names():
    cfg = _cfg()
    raw = {"fields": ["cik", "name", "ticker", "exchange"], "data": [[1, "Alpha", "AAA", "Nasdaq"]]}
    sub = {"filings": {"recent": {"form": ["S-1", "424B4", "10-Q"], "filingDate": ["2026-10-01", "2026-11-19", "2027-01-05"]}}}
    cfg["driver_lab"]["universe"]["audit_new_names"] = ["AAA", "ZZZ"]
    out = UNI.audit_sec(cfg, lambda u: raw if "exchange" in u else sub, ["AAA", "ZZZ"], "now")
    assert out["tickers"]["AAA"]["exchange"] == "Nasdaq" and out["tickers"]["ZZZ"]["in_sec_list"] is False
    assert out["new_names"]["AAA"]["first_424b4"] == "2026-11-19" and out["new_names"]["ZZZ"]["status"].startswith("not in")


def test_big_move_days_are_a_second_source_set():
    fr, d, src = _frames()
    cfg = _cfg()
    cfg["driver_lab"]["graph"]["move_days"].update({"min_abs_x": 1.5, "start": "2023-01-01"})
    cfg["driver_lab"]["graph"]["sharp_drop_x"] = -2.0
    m = GR.measure_edge({"src": "S", "dst": "D", "type": "customer", "status": "verified"}, _objs(d, src, k=3), fr, cfg, None, set(d[:100]))
    assert "lags" not in m and m["by_move_days"]["n"] >= 30                    # only 3 reader events, but many big-move days
    mv = m["by_move_days"]
    assert mv["sign"].startswith("positive") and mv["rating"] == "green" and mv["splits"]["source_sharp_drop"]["n"] >= 8
    assert mv["splits"]["inside_regime_block"]["n"] > 0


def test_spill_falls_back_to_move_day_capture():
    fr, d, src = _frames()
    cfg = _cfg()
    cfg["driver_lab"]["graph"]["move_days"].update({"min_abs_x": 1.5, "start": "2023-01-01"})
    m = GR.measure_edge({"src": "S", "dst": "D", "type": "customer", "status": "verified"}, _objs(d, src, k=3), fr, cfg)
    assert "D" in GR.spill_series(_objs(d, src, k=30), fr, [m], cfg)


def test_propagation_lists_latest_events_even_when_old():
    fr, d, src = _frames()
    cfg = _cfg()
    o = _objs(d, src, k=20).assign(category="X")
    out = GR.propagation_latest(o, fr, [{"src": "S", "dst": "D", "type": "customer", "status": "verified"}], cfg)
    assert out and out[0]["targets"][0]["dst"] == "D"


def test_beyond_sector_flag_follows_the_smh_adjusted_sign():
    fr, d, src = _frames()
    cfg = _cfg()
    cfg["driver_lab"]["graph"]["move_days"].update({"min_abs_x": 1.5, "start": "2023-01-01"})
    only_sector = pd.Series(np.asarray(fr["D"][0]["ret"]), index=d)              # SMH moves exactly like the follower: nothing is left
    m = GR.measure_edge({"src": "S", "dst": "D", "type": "x", "status": "verified"}, _objs(d, src, k=3), fr, cfg, only_sector, None)
    assert m["by_move_days"]["beyond_sector"] is False
    m2 = GR.measure_edge({"src": "S", "dst": "D", "type": "x", "status": "verified"}, _objs(d, src, k=3), fr, cfg, pd.Series(0.0, index=d), None)
    assert m2["by_move_days"]["beyond_sector"] is True


def test_trim_doc_keeps_newest_and_renumbers_chart_cards():
    doc = {"cards": [{"day0": f"2024-01-0{i}"} for i in range(1, 6)],
           "charts": {"X": {"events": [{"ci": 0}, {"ci": 3}, {"ci": 4}]}}}
    assert UNI.trim_doc(doc, 3) == 2
    assert [c["day0"] for c in doc["cards"]] == ["2024-01-03", "2024-01-04", "2024-01-05"]
    assert [e["ci"] for e in doc["charts"]["X"]["events"]] == [None, 1, 2]
    assert UNI.trim_doc(doc, 3) == 0
