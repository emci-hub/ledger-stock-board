import pytest
import json

import numpy as np
import pandas as pd

from crowd_data.config import load_config
from crowd_data import today_doc as TD

CFG = load_config()
D = pd.bdate_range("2026-10-01", periods=60)


def write(root, name, seed):
    r = np.random.default_rng(seed)
    c = 100 * np.cumprod(1 + r.normal(0, 0.01, len(D)))
    df = pd.DataFrame({"date": D, "open": np.r_[100.0, c[:-1]], "close": c, "adj_close": c * 0.99, "split_factor": 1.0})
    (root / "store" / "stocks").mkdir(parents=True, exist_ok=True)
    df.to_parquet(root / "store" / "stocks" / f"{name}.parquet", index=False)


def world(tmp_path):
    for i, n in enumerate(["SPY", "QQQ", "SMH", "NVDA", "TSM"]):
        write(tmp_path, n, i)
    g = pd.DataFrame({"ticker": ["NVDA"], "feature_date": [D[-1]], "p_boost": [0.31], "p_base_rate": [0.25], "made_at": [str(pd.Timestamp("2026-12-18 14:00", tz="UTC"))],
                      "before_bell": [True], "stale": [False], "big": [np.nan]})
    out = tmp_path / CFG["league"]["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    g.to_parquet(out / CFG["league"]["guesses"]["file"], index=False)
    return tmp_path


def test_board_doc_is_honest_about_direction_weather_and_empty_speakers(tmp_path):
    root = world(tmp_path)
    doc = TD.build(root, CFG, pd.Timestamp("2026-12-18 18:00", tz="UTC"))
    assert doc["schema"] == "today-board/1" and doc["paper_only"] and "Calgary" in doc["timezone"]
    assert len(doc["cards"]) >= 38 and doc["weather"]["available"] and "Context, not a forecast" in doc["weather"]["label"]
    nv = [c for c in doc["cards"] if c["ticker"] == "NVDA"][0]
    assert "50/50" in nv["direction"] and nv["big_move"]["p_big"] == 0.31 and nv["price"]["basis"] == "split and dividend adjusted"
    assert "up" not in json.dumps({k: v for k, v in nv.items() if k not in ("events", "links", "layer")}).lower().replace("update", "")
    assert all(c["speakers"] == [] for c in doc["cards"])                       # no sourced event near today: the speaker card stays quiet
    assert set(doc["evidence"]) >= {"big_move", "direction", "weather", "witness", "links"}


def test_links_are_sourced_facts_only_and_missing_prices_are_not_invented(tmp_path):
    doc = TD.build(world(tmp_path), CFG, pd.Timestamp("2026-12-18 18:00", tz="UTC"))
    nv = [c for c in doc["cards"] if c["ticker"] == "NVDA"][0]
    assert nv["links"] and all(l["source"] and l["retrieved"] for l in nv["links"])
    assert not any("pct" in k or "spill" in k for l in nv["links"] for k in l)
    amd = [c for c in doc["cards"] if c["ticker"] == "AMD"][0]
    assert amd["price"] is None and amd["big_move"] is None


def test_speaker_card_appears_with_n_when_a_sourced_event_is_near(tmp_path, monkeypatch):
    from crowd_data import witness as WT
    root = world(tmp_path)
    ev = pd.DataFrame({"speaker": ["Jerome Powell"], "event_date": [pd.Timestamp("2026-12-17")], "event_kind": ["fomc_press_conference"], "ticker": ["macro"],
                       "prior_stance": ["none"], "source_url": ["https://x.test"]})
    prior = pd.DataFrame({"speaker": ["Jerome Powell"] * 3, "event_date": pd.to_datetime(["2026-09-16", "2026-07-29", "2026-12-17"]), "event_kind": "k", "ticker": "macro",
                          "prior_stance": "none", "source_url": "https://x.test"})
    monkeypatch.setattr(WT, "load_events", lambda p: (prior, []))
    doc = TD.build(root, CFG, pd.Timestamp("2026-12-18 18:00", tz="UTC"))
    s = doc["cards"][0]["speakers"][0]
    assert s["speaker"] == "Jerome Powell" and s["earlier_events"] == 2 and s["track"] == "too few cases" and s["power_basis"].startswith("judged by Claude")


def test_old_guess_file_without_stale_column_still_builds_and_marks_old_guesses_stale(tmp_path):
    root = world(tmp_path)
    f = root / CFG["league"]["out_dir"] / CFG["league"]["guesses"]["file"]
    g = pd.read_parquet(f).drop(columns=["stale"])
    g["feature_date"] = pd.Timestamp("2026-12-11")           # features a week old, as on the live PC
    g.to_parquet(f, index=False)
    doc = TD.build(root, CFG, pd.Timestamp("2026-12-18 23:00", tz="UTC"))
    assert "error" not in doc["record"]
    nv = [c for c in doc["cards"] if c["ticker"] == "NVDA"]
    assert nv and nv[0]["big_move"]["stale"] is True


def test_linked_headlines_are_news_not_own_events_and_snapshot_carries_series(tmp_path):
    root = world(tmp_path)
    (root / "reports").mkdir(exist_ok=True)
    ev = [{"lands": "2026-12-23", "label": "SEC response due", "source": "desk note", "kind": "manual"},
          {"lands": "2026-12-18", "label": "NVDA headline: x", "source": "linked via NVDA", "kind": "linked"}]
    (root / "reports" / "league_structure.json").write_text(json.dumps({"timeline": {"by_ticker": {"TSM": {"events": ev}}}}))
    doc = TD.build(root, CFG, pd.Timestamp("2026-12-18 18:00", tz="UTC"))
    t = [c for c in doc["cards"] if c["ticker"] == "TSM"][0]
    assert [e["label"] for e in t["events"]] == ["SEC response due"] and [e["kind"] for e in t["news"]] == ["linked"]
    assert set(doc["bench"]) == {"spy", "smh"} and len(doc["bench"]["spy"]["dates"]) == len(doc["bench"]["spy"]["close"]) > 0
    assert "thr" in [c for c in doc["cards"] if c["ticker"] == "NVDA"][0]["big_move"]


def test_iv_block_reads_the_latest_atm_iv_near_30_days_and_is_none_without_a_chain(tmp_path):
    import pandas as pd
    from crowd_data import today_doc as TD
    assert TD.iv_block(tmp_path, "MU") is None
    d = tmp_path / "store" / "options" / "yahoo_chain" / "MU"; d.mkdir(parents=True)
    rows = []
    for exp, dte in (("2026-12-24", 6), ("2027-01-15", 28)):
        for k in (840, 860, 880):
            for typ, iv in (("C", 0.55), ("P", 0.60)):
                rows.append({"date": pd.Timestamp("2026-12-18"), "ticker": "MU", "expiry": pd.Timestamp(exp), "strike": k, "type": typ, "iv": iv + (0.2 if exp == "2026-12-24" else 0), "dte": dte, "underlying_close": 859.8})
    pd.DataFrame(rows).to_parquet(d / "2026.parquet", index=False)
    b = TD.iv_block(tmp_path, "MU")
    assert b["expiry"] == "2027-01-15" and b["strike"] == 860 and abs(b["atm_iv"] - 0.575) < 1e-9 and b["asof"] == "2026-12-18" and "mid-day" in b["source"]


def test_headline_points_keep_only_own_company_dedupe_and_land_after_close_on_next_day(tmp_path):
    import pandas as pd
    from crowd_data import headline_points as HP
    d = tmp_path / "store" / "talk" / "finnhub_news"; d.mkdir(parents=True)
    t = lambda s: pd.Timestamp(s, tz="UTC")
    rows = [("MU", t("2026-12-18 15:00"), "Micron raises HBM guidance (MU)", "Reuters", "https://x/1"),
            ("MU", t("2026-12-18 15:05"), "Micron raises HBM guidance (MU)!", "Other", "https://x/2"),
            ("MU", t("2026-12-18 16:00"), "Nvidia wins big deal, Foxconn cooperating", "Wire", "https://x/3"),
            ("MU", t("2026-12-18 22:30"), "Micron Technology prices notes (MU)", "Wire", "javascript:alert(1)")]
    pd.DataFrame(rows, columns=["ticker", "time", "headline", "source", "url"]).to_parquet(d / "MU.parquet", index=False)
    cfg = {"league": {"anchor": {"live": {"word_tickers": [], "relevance": True}}}}
    import crowd_data.headline_points as H
    H.LL.aliases = lambda root, c: {"MU": ["micron"]}
    out = HP.load(tmp_path, cfg, ["MU"], t("2026-12-19 12:00"))
    titles = [r["title"] for r in out["MU"]]
    assert titles == ["Micron Technology prices notes (MU)", "Micron raises HBM guidance (MU)"] or titles[0].startswith("Micron Tech")
    assert not any("Foxconn" in x for x in titles)                  # a story about another company is not MU's news
    assert len(titles) == 2                                         # near-identical wording collapses to one
    after = [r for r in out["MU"] if "notes" in r["title"]][0]
    assert after["date"] == "2026-12-21" and after["url"] == ""      # 5:30 PM ET Friday lands Monday; a non-https link is dropped


def test_insiders_config_means_all_frozen_names():
    import yaml, pathlib
    cfg = yaml.safe_load(open(pathlib.Path(__file__).resolve().parent.parent / "config.yaml", encoding="utf-8"))
    assert cfg["insiders"]["tickers"] == "frozen"


def test_insider_rows_collapse_to_one_marker_per_day_and_kind_and_are_capped():
    from crowd_data import today_doc as TD
    rows = [{"date": "2026-12-01", "who": "A Lee", "title": "CEO", "kind": "sale", "shares": 100.0, "price": 10.0, "value": 1000},
            {"date": "2026-12-01", "who": "B Kim", "title": "CFO", "kind": "sale", "shares": 300.0, "price": 10.0, "value": 3000},
            {"date": "2026-12-01", "who": "A Lee", "title": "CEO", "kind": "buy", "shares": 5.0, "price": 9.0, "value": 45}]
    g = TD.day_groups(rows)
    assert len(g) == 2
    s = [x for x in g if x["kind"] == "sale"][0]
    assert s["who"] == "B Kim +1 more" and s["shares"] == 400.0 and s["value"] == 4000 and s["price"] == 10.0 and s["n"] == 2
    many = [{"date": f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", "who": "X", "title": "", "kind": "sale", "shares": 1.0, "price": 1.0, "value": 1} for i in range(300)]
    assert len(TD.day_groups(many, cap=150)) == 150


def _f4(code, footnote, ids=True, extra=""):
    fid = '<footnoteId id="F1"/>' if ids else ""
    return f"""<ownershipDocument><reportingOwner><reportingOwnerId><rptOwnerName>A B</rptOwnerName></reportingOwnerId><reportingOwnerRelationship><isOfficer>1</isOfficer><officerTitle>VP</officerTitle></reportingOwnerRelationship></reportingOwner>
<nonDerivativeTable><nonDerivativeTransaction><transactionDate><value>2026-12-01</value></transactionDate><transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>52</value>{fid}</transactionShares><transactionPricePerShare><value>10</value></transactionPricePerShare></transactionAmounts></nonDerivativeTransaction></nonDerivativeTable>
<footnotes><footnote id="F1">{footnote}</footnote></footnotes></ownershipDocument>"""


def test_form4_staff_plan_buys_and_tax_sales_are_not_labelled_as_choices():
    from crowd_data import insiders as I
    assert I.parse_form4(_f4("P", "Purchased by the administrator of the issuer's Employee Stock Purchase Plan (ESPP) on predetermined terms"))[0]["kind"] == "plan_buy"
    assert I.parse_form4(_f4("P", "Open market purchase."))[0]["kind"] == "buy"
    assert I.parse_form4(_f4("S", "Shares sold to satisfy tax withholding obligations on vested RSUs"))[0]["kind"] == "tax_sale"
    assert I.parse_form4(_f4("S", "Sale effected pursuant to a Rule 10b5-1 trading plan"))[0]["kind"] == "plan_sale"
    assert I.parse_form4(_f4("S", "Open market sale."))[0]["kind"] == "sale"


def test_card_carries_true_iv_rank_wide_gap_and_event_moves_from_stored_chains(tmp_path):
    root = world(tmp_path)
    days = pd.bdate_range(end="2026-12-18", periods=90)
    rows = []
    for i, d in enumerate(days):
        iv = 0.30 + 0.10 * (i == 5) - 0.10 * (i == 6) + (0.05 if i == len(days) - 1 else 0)    # one high, one low, today a little above the middle
        for ty in ("C", "P"):
            rows.append({"date": d, "ticker": "NVDA", "expiry": d + pd.Timedelta(days=30), "strike": 100.0, "type": ty, "bid": 2.0, "ask": 3.0 if i == len(days) - 1 else 2.1,
                         "iv": iv, "underlying_close": 100.0, "dte": 30, "mid": 2.5, "volume": 1.0, "open_interest": 1.0, "delta": 0.5, "source": "yahoo_chain"})
    out = root / "store" / "options" / "yahoo_chain" / "NVDA"
    out.mkdir(parents=True)
    pd.DataFrame(rows).to_parquet(out / "2026.parquet", index=False)
    doc = TD.build(root, CFG, pd.Timestamp("2026-12-18 18:00", tz="UTC"))
    g = [c for c in doc["cards"] if c["ticker"] == "NVDA"][0]["options_gauges"]
    r = g["iv_rank"]
    assert r["available"] and r["n_days"] == 90 and r["low"] == 0.2 and r["high"] == 0.4 and r["rank"] == 75.0 and r["words"] == "Expensive"
    assert r["percentile"] > 95 and r["rank"] != r["percentile"]
    assert g["spread"]["wide"] is True and g["spread"]["spread_pct"] == pytest.approx(40.0, abs=0.1) and g["spread"]["warning"].startswith("Wide buy/sell gap")
    assert g["moves"]["implied_1d_pct"] is not None and "cpi" in g["moves"] and "fomc" in g["moves"]
    amd = [c for c in doc["cards"] if c["ticker"] == "AMD"][0]["options_gauges"]
    assert amd["iv_rank"]["available"] is False and amd["spread"] == {"available": False}      # no chains stored: no number, no guess


def test_forward_earnings_reach_the_card_events(tmp_path):
    import pandas as pd
    from crowd_data import today_doc as TD, league_calendar as LC
    cfg = {"league": {"anchor": {"calendar": {"store": "store/calendar/f.parquet", "days_ahead": 150}, "pillars": {"manual_anchors": []}}}}
    p = tmp_path / "store/calendar"; p.mkdir(parents=True)
    pd.DataFrame([{"ticker": "TSM", "date": pd.Timestamp("2027-01-15"), "timing": "before bell", "source": "finnhub"},
                  {"ticker": "ZZZ", "date": pd.Timestamp("2027-01-16"), "timing": "unknown", "source": "finnhub"}]).to_parquet(p / "f.parquet", index=False)
    out = TD.forward_earnings(tmp_path, cfg, {"TSM"}, pd.Timestamp("2026-12-23"))
    assert list(out) == ["TSM"] and out["TSM"][0]["lands"] == "2027-01-15" and out["TSM"][0]["precision"] == "day"
    from crowd_data import options_gauges as OG
    assert OG.next_anchor(out["TSM"], pd.Timestamp("2026-12-23")) is not None
