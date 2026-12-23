import json

import pandas as pd

from crowd_data import em_status as es


def run_doc(n=10, bad=0, picked=0, created="2026-12-23T00:15:39+00:00", as_of="2026-12-22"):
    return {"as_of": as_of, "created_at": created,
            "health": {"ok": bad == 0, "tickers_checked": n,
                       "data_problems": {f"T{i}": ["no stock price"] for i in range(bad)}},
            "tickets": [{"judge": {"picked": i < picked}} for i in range(max(picked, 1))]}


def put_run(root, doc):
    d = root / "signals" / "runs"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{doc['as_of']}.json").write_text(json.dumps(doc), encoding="utf-8")


def put_spy(root, closes):
    d = root / "store" / "stocks"
    d.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"date": [c[0] for c in closes], "close": [c[1] for c in closes],
                  "split_factor": 1.0}).to_parquet(d / "SPY.parquet")


def test_status_thresholds():
    assert es.decide(75, 75) == "ok"
    assert es.decide(100, 90) == "ok"          # 90% exactly is ok
    assert es.decide(100, 89) == "degraded"
    assert es.decide(75, 1) == "degraded"
    assert es.decide(75, 0) == "down"
    assert es.decide(0, 0) == "down"


def test_down_sample_matches_real_12_22_shape(tmp_path):
    put_run(tmp_path, run_doc(n=75, bad=75))
    put_spy(tmp_path, [("2026-12-18", 727.39001), ("2026-12-21", 731.47998)])
    out = es.build(tmp_path)
    assert out["format"] == "em-feed/1" and out["app"] == "crowd-signal" and out["mode"] == "live"
    assert out["generatedAt"] == "2026-12-23T00:15:39Z"       # the run's own time, never "now"
    assert out["status"] == "down"
    facts = {f["key"]: f["value"] for f in out["facts"]}
    assert facts == {"lastRun": "2026-12-23T00:15:39Z",
                     "market": "SPY +0.6% to 731.48 (2026-12-21 close)",
                     "tickersWithData": "0 of 75"}
    assert out["milestones"] == []
    assert len(out["headline"]) <= 140


def test_ok_and_degraded(tmp_path):
    put_run(tmp_path, run_doc(n=10, bad=0, picked=2))
    assert es.build(tmp_path)["status"] == "ok"
    put_run(tmp_path, run_doc(n=10, bad=2, as_of="2026-12-23"))
    assert es.build(tmp_path)["status"] == "degraded"


def test_missing_market_fact_is_omitted_not_invented(tmp_path):
    put_run(tmp_path, run_doc())
    keys = [f["key"] for f in es.build(tmp_path)["facts"]]
    assert "market" not in keys and "crowdTone" not in keys
    put_spy(tmp_path, [("2026-12-21", 731.48)])               # only one close
    assert "market" not in [f["key"] for f in es.build(tmp_path)["facts"]]


def test_no_run_file_means_no_build(tmp_path):
    assert es.build(tmp_path) is None


def test_failed_is_down_with_generic_headline():
    out = es.build_failed(pd.Timestamp("2026-12-23 20:00", tz="UTC"))
    assert out["status"] == "down" and out["generatedAt"] == "2026-12-23T20:00:00Z"
    assert out["facts"] == [{"key": "lastRun", "value": "2026-12-23T20:00:00Z"}]


def test_write_is_atomic_utf8_and_clean(tmp_path):
    put_run(tmp_path, run_doc(n=10, bad=1, picked=1))
    p = es.write(tmp_path, es.build(tmp_path))
    assert p == tmp_path / "em-status.json"
    raw = p.read_bytes()
    assert len(raw) < 32 * 1024
    assert not list(tmp_path.glob("em-status*.tmp"))
    text = raw.decode("utf-8")
    for bad in ("\\", "@", "T0", "C:", "token"):             # no paths, emails, ticker names, secrets
        assert bad not in json.loads(text)["headline"]
    assert set(json.loads(text)) == {"format", "app", "mode", "generatedAt", "status", "headline", "facts", "milestones"}
