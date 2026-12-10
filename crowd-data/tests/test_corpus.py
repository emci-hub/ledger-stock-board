import copy
import gzip
import json

import pandas as pd
import yaml
from pathlib import Path

from crowd_data import corpus as CO
from crowd_data import filing_text as FT

CFG = yaml.safe_load((Path(__file__).resolve().parents[1] / "config.yaml").read_text())


def _cfg():
    c = copy.deepcopy(CFG)
    c["driver_lab"]["corpus"]["enabled"] = True
    return c


def test_check_removes_only_corrupt_and_empty_and_exact_duplicates(tmp_path):
    c = _cfg()
    FT._write_cache(tmp_path, "ABC", "0001-1", [("a.htm", "x" * 500)])
    FT._write_cache(tmp_path, "ABC", "0001-2", [("a.htm", "short")])                  # thin: kept, flagged
    FT._write_cache(tmp_path, "ABC", "0001-3", [("a.htm", "")])                       # empty pull: removed
    bad = FT._cache_path(tmp_path, "ABC", "0001-4")
    bad.write_bytes(b"not gzip")                                                    # corrupt: removed
    FT._write_cache(tmp_path, "XYZ", "0001-1", [("a.htm", "x" * 500)])               # predecessor copy: flagged only
    d = tmp_path / "store" / "filings_ai"
    d.mkdir(parents=True)
    pd.DataFrame({"accession": ["0001-1", "0001-1", "0001-1"], "prompt_id": ["p1", "p1", "p2"],
                  "labelled_at": ["2026-01-01", "2026-01-02", "2026-01-01"], "severity": [-1, -2, 0]}).to_parquet(d / "ABC.parquet")
    r = CO.check(c, tmp_path, fix=False, log=lambda *_: None)
    assert r["status"] == {"ok": 2, "thin": 1, "empty": 1, "corrupt": 1} and r["removed"] == 0 and bad.exists()
    assert r["duplicate_rows"]["filings_ai"] == 1 and r["dup_other_ticker"] == 2
    r = CO.check(c, tmp_path, fix=True, log=lambda *_: None)
    assert not bad.exists() and not FT._cache_path(tmp_path, "ABC", "0001-3").exists()
    assert FT._cache_path(tmp_path, "ABC", "0001-2").exists()
    ai = pd.read_parquet(d / "ABC.parquet")
    assert len(ai) == 2 and ai.loc[ai["prompt_id"] == "p1", "severity"].item() == -2     # newest kept, other prompt kept
    assert (tmp_path / "store" / "corpus" / "removed.csv").exists()
    man = pd.read_parquet(tmp_path / "store" / "corpus" / "manifest.parquet")
    assert set(man["status"]) == {"ok", "thin"}


def test_hand_labels_versioned_never_overwritten_and_tiered(tmp_path):
    c = _cfg()
    s1 = tmp_path / "exam9_gold.csv"
    pd.DataFrame({"ticker": ["A", "A", "B"], "filed": ["2023-01-03", "2023-01-04", "2023-01-05"],
                  "real_bad": [1, 0, None], "grade": [None, None, 8], "borderline": [0, 1, 0]}).to_csv(s1, index=False)
    h = CO.import_hand(c, tmp_path, [s1])
    assert len(h) == 3 and set(h["label_version"]) == {1}
    h = CO.import_hand(c, tmp_path, [s1])                                           # same labels: nothing added
    assert len(h) == 3
    pd.DataFrame({"ticker": ["A"], "filed": ["2023-01-03"], "real_bad": [0], "borderline": [1]}).to_csv(s1, index=False)
    h = CO.import_hand(c, tmp_path, [s1])
    assert len(h) == 4 and h["label_version"].max() == 2                             # changed label = new version
    em = tmp_path / "ceiling.csv"
    pd.DataFrame({"ticker": ["A"], "filed": ["2023-01-04"], "real_bad": [1]}).to_csv(em, index=False)
    h = CO.import_hand(c, tmp_path, [em], labeller="emci")
    ai = pd.DataFrame({"ticker": ["B"], "filed": ["2023-01-05"], "prompt_id": ["p"], "severity": [float("nan")]})
    t = CO.tiers(c, h, ai).set_index(["ticker", "filed"])
    assert t.loc[("A", "2023-01-04"), "tier"] == "contested"                          # human split
    assert t.loc[("B", "2023-01-05"), "tier"] == "contested"                          # grade 8 vs AI clean
    assert t.loc[("A", "2023-01-03"), "tier"] == "borderline"                         # latest version used
    assert len(h) == 5                                                               # nothing removed
