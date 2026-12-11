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


def test_holdout_split_is_fixed_and_only_for_ai_race_names():
    c = _cfg()
    A = c["driver_lab"]["ai_race"]
    A["enabled"] = True
    t = A["tickers"][0]
    days = [str(d.date()) for d in pd.date_range("2021-01-01", periods=2000)]
    share = sum(CO.is_holdout(t, d, c) for d in days) / len(days)
    assert abs(share - A["holdout_share"]) < 0.05
    assert [CO.is_holdout(t, d, c) for d in days[:50]] == [CO.is_holdout(t, d, c) for d in days[:50]]
    assert not any(CO.is_holdout("NOT_AI_NAME", d, c) for d in days[:200])
    A["enabled"] = False
    assert not any(CO.is_holdout(t, d, c) for d in days[:200])


def test_ai_race_ext_names_join_only_with_dial_and_reserved_names_never_do():
    from crowd_data import filing_ai as FA
    c = _cfg()
    A = c["driver_lab"]["ai_race"]
    ext = A["tickers_ext"]
    assert ext and not set(ext) & set(A["tickers"]) and A["use_ext"] is False
    assert CO.ai_race_tickers(c) == A["tickers"]
    c["driver_lab"]["filing_ai"]["layers"]["enabled"] = True
    pid = FA.prompt_id(c)
    assert FA.layer_of(c, ext[0]) is None                                               # dial off: unmapped
    A["use_ext"] = True
    A["reserved_branch_out"] = [ext[1]]
    names = CO.ai_race_tickers(c)
    assert ext[0] in names and ext[1] not in names and len(names) == len(set(names))
    assert FA.layer_of(c, ext[0]) is not None and FA.prompt_id(c) != pid
    A["enabled"] = True
    days = [str(d.date()) for d in pd.date_range("2021-01-01", periods=400)]
    assert any(CO.is_holdout(ext[0], d, c) for d in days)
    assert not any(CO.is_holdout(ext[1], d, c) for d in days)

def test_burned_registry_reads_every_sheet_incl_void_folders(tmp_path):
    rep = tmp_path / "reports"
    (rep / "_void_x").mkdir(parents=True)
    pd.DataFrame({"ticker": ["A"], "filed": ["2023-01-03"]}).to_csv(rep / "exam1_gold.csv", index=False)
    pd.DataFrame({"ticker": ["A", "B"], "filed": ["2023-01-03", "2023-02-01"]}).to_csv(rep / "_void_x" / "exam8_gold.csv", index=False)
    pd.DataFrame({"x": [1]}).to_csv(rep / "other_gold.csv", index=False)
    b = CO.burned(tmp_path, rep)
    assert set(zip(b["ticker"], b["filed"])) == {("A", "2023-01-03"), ("B", "2023-02-01")}
    assert (tmp_path / "store" / "corpus" / "burned.parquet").exists()


def test_sheet_skips_burned_and_holdout_days(tmp_path):
    from crowd_data import filing_ai as FA
    c = _cfg()
    c["driver_lab"]["ai_race"]["enabled"] = True
    t = c["driver_lab"]["ai_race"]["tickers"][0]
    days = [str(d.date()) for d in pd.date_range("2022-01-03", periods=40)]
    sc = pd.DataFrame({"ticker": t, "accession": [f"a{i}" for i in range(40)], "filed": days, "items": "8.01",
                       "severity": [None] * 40, "url": "u", "rules_id": FT.rules_id(c)})
    d = tmp_path / "store" / "filings_text"
    d.mkdir(parents=True)
    sc.to_parquet(d / f"{t}.parquet")
    burned = {(t, days[0]), (t, days[1])}
    skip = lambda tt, dd: CO.is_holdout(tt, dd, c)                                     # noqa: E731
    df = FA.fresh_sample(c, tmp_path, [t], None, n=40, seed=1, neg_share=0.0, exclude=burned, skip_day=skip)
    got = set(df["filed"])
    assert not got & {days[0], days[1]} and not any(CO.is_holdout(t, x, c) for x in got) and len(got) > 0
