from __future__ import annotations

import numpy as np
import pandas as pd

from crowd_data import calgary as CAL, league_proof as LP

SESS = pd.bdate_range("2026-12-01", "2026-12-31")


def test_calgary_time_is_edmonton_and_labelled():
    t = pd.Timestamp("2026-12-17 15:00", tz="UTC")
    assert CAL.show(t) == t.tz_convert("America/Edmonton").strftime("%Y-%m-%d %H:%M MT")      # whatever the installed time database says
    assert CAL.show(t) in ("2026-12-17 08:00 MT", "2026-12-17 09:00 MT")                       # UTC-7 (old database) or UTC-6 (Alberta permanent from 2026-11-01)
    assert CAL.show(None) == "unknown"
    assert CAL.show("2026-07-01T20:00:00Z").endswith("14:00 MT")                             # summer: UTC-6
    assert isinstance(CAL.tz_is_current(), bool)


def test_after_bell_news_lands_next_session_and_before_bell_lands_same_day():
    after = pd.Timestamp("2026-12-17 16:30", tz="America/New_York")                            # Thursday after the bell
    before = pd.Timestamp("2026-12-17 08:00", tz="America/New_York")
    fri = pd.Timestamp("2026-12-18 17:00", tz="America/New_York")                              # Friday after the bell -> Monday
    assert LP.landing_day(after, SESS) == pd.Timestamp("2026-12-18")
    assert LP.landing_day(before, SESS) == pd.Timestamp("2026-12-17")
    assert LP.landing_day(fri, SESS) == pd.Timestamp("2026-12-21")
    sat = pd.Timestamp("2026-12-19 10:00", tz="America/New_York")
    assert LP.landing_day(sat, SESS) == pd.Timestamp("2026-12-21")


def test_manual_anchor_and_matching_headline_become_one_row_with_both_sources():
    man = pd.DataFrame([{"ticker": "NVDA", "date": "2026-12-17", "label": "Lutnick testimony", "timing": "intraday", "source": "emci desk note"}])
    hl = pd.DataFrame([
        {"ticker": "NVDA", "time": "2026-12-17 15:10:00+00:00", "headline": "Lutnick tells senators chip export rules will tighten", "source": "Benzinga"},
        {"ticker": "NVDA", "time": "2026-12-17 15:12:00+00:00", "headline": "Lutnick tells senators chip export rules will tighten", "source": "Finnhub"},   # same story twice
        {"ticker": "NVDA", "time": "2026-12-17 14:00:00+00:00", "headline": "Nvidia unveils new rack design", "source": "Benzinga"}])
    out = LP.build_timeline(man, hl, SESS, "NVDA")
    assert len(out) == 2
    lut = [r for r in out if "Lutnick" in r["text"]][0]
    assert len(lut["sources"]) == 3 and lut["merged"] == 3


def test_move_odds_use_one_pooled_cut_so_names_differ_and_split_big_50_50():
    pool = pd.Series(np.r_[np.full(300, 0.3), np.full(100, 3.0)])          # 25% of the pool is big
    cut = LP.pooled_cut(pool)
    calm = pd.Series(np.full(80, 0.3))
    wild = pd.Series(np.r_[np.full(40, 0.3), np.full(40, 3.0)])
    c, w = LP.move_odds(calm, cut), LP.move_odds(wild, cut)
    assert c["big_up"] == 0 and w["big_up"] == w["big_down"] == 0.25 and w["steady"] == 0.5     # not 25% for everyone
    assert "thin" in LP.move_odds(wild.head(20), cut)["note"] and LP.move_odds(wild.head(3), cut)["note"] == "too few cases"


def test_relations_are_deduped_and_a_keyword_mined_type_never_overrides_the_hand_map():
    edges = [{"src": "NVDA", "dst": "AMD", "type": "competitor", "status": "unverified", "note": "(hypothesis)"},
             {"src": "NVDA", "dst": "AMD", "type": "competitor", "status": "unverified", "note": "(hypothesis)"},        # same edge from the second source
             {"src": "AMD", "dst": "NVDA", "type": "supplier", "status": "unverified", "source": "https://www.sec.gov/Archives/edgar/data/1045810/x/"}]
    rows, conflicts = LP.relation_rows(edges, ["NVDA", "AMD"])
    assert [(r["src"], r["dst"], r["type"]) for r in rows] == [("NVDA", "AMD", "competitor")] and "held back" in conflicts[0]


def test_compact_timeline_keeps_recent_multi_source_stories_and_all_upcoming():
    sess = pd.bdate_range("2026-11-01", "2026-12-16")
    rows = [{"landing": sess[0], "real_time": True, "sources": ["a", "b"]}, {"landing": sess[-1], "real_time": True, "sources": ["a"]},
            {"landing": sess[-1], "real_time": True, "sources": ["a", "b"], "merged": 2}, {"landing": None, "real_time": False, "sources": ["manual"]}]
    out = LP.compact_timeline(rows, sess, 10, 40)
    assert len(out) == 2 and out[-1]["landing"] is None


def test_freshness_uses_one_asof_and_lists_laggards():
    f = LP.freshness({"A": pd.Timestamp("2026-12-16"), "B": pd.Timestamp("2026-12-15"), "C": None})
    assert f["asof"] == "2026-12-16" and f["stale"] == [("B", 1)] and f["no_data"] == ["C"]


def test_relations_keep_fact_and_hypothesis_apart_and_flag_type_conflicts():
    edges = [{"src": "NVDA", "dst": "AMD", "type": "competitor", "status": "unverified", "note": "(hypothesis)"},
             {"src": "AMD", "dst": "NVDA", "type": "supplier", "status": "reported", "source": "https://x"},
             {"src": "NVDA", "dst": "TSM", "type": "supplier", "status": "verified", "source": "10-K"}]
    rows, conflicts = LP.relation_rows(edges, ["NVDA", "TSM", "AMD", "ANET"])
    assert any("NVDA/AMD" in c or "AMD/NVDA" in c for c in conflicts)
    assert [r["kind"] for r in rows] == ["unverified hypothesis", "documented link (fact)", "documented link (fact)"]      # not SEC-mined: nothing held back, a person decides
    assert "needs a person" in [c for c in conflicts if "NVDA" in c][0]


def test_universe_diff_shows_sources_and_missing_ones():
    d = LP.universe_diff({"table": ["A", "B", "C"], "board": ["B", "C", "D"], "signals": None})
    assert d["missing_source"] == ["signals"] and d["in_all"] == ["B", "C"] and d["only_in"]["board"] == ["D"]


def test_alpaca_history_pilot_pages_rate_limits_and_reports(tmp_path):
    from crowd_data import alpaca_history as AH
    from crowd_data.config import load_config
    cfg = load_config()
    cfg["league"]["alpaca_history"].update({"tickers": ["NVDA"], "per_minute": 6000, "start": "2025-01-01", "end": "2025-01-31"})
    pages = {None: {"news": [{"id": i, "created_at": f"2025-01-0{i}T14:00:00Z", "headline": f"h{i}"} for i in (1, 2)], "next_page_token": "p2"},
             "p2": {"news": [{"id": 2, "created_at": "2025-01-02T14:00:00Z", "headline": "h2"}, {"id": 3, "created_at": "2025-01-03T14:00:00Z", "headline": "h3"}]}}
    urls = []

    def get(url):
        urls.append(url)
        if "start=2015" in url:
            return {"news": [{"id": 9, "created_at": "2015-03-01T10:00:00Z", "headline": "old"}]}
        return pages["p2" if "page_token=p2" in url else None]
    res = AH.run(tmp_path, cfg, get, sleep=lambda s: None)
    assert res["probe_2015"]["returns_2015"] and res["tickers"]["NVDA"]["articles"] == 3        # the repeated id is dropped
    assert res["calls"] == 3 and (tmp_path / "store/talk/alpaca_history_pilot/NVDA.parquet").exists()
    assert "UNVERIFIED" in res["md"] and "alpaca_history_pilot" not in str(cfg["league"]["anchor"]["live"])


def test_generic_capitalised_words_do_not_glue_different_stories_together():
    man = pd.DataFrame([{"ticker": "NVDA", "date": "2026-12-17", "label": "Earnings (date not confirmed)", "timing": "unknown", "source": "note"}])
    hl = pd.DataFrame([{"ticker": "NVDA", "time": "2026-12-17 17:46:00+00:00", "headline": "Accenture plc Q1 2027 Earnings Call Summary", "source": "Yahoo"}])
    out = LP.build_timeline(man, hl, SESS, "NVDA")
    assert len(out) == 2


def test_a_stocks_own_name_never_glues_stories_and_copies_merge_with_counts():
    hl = pd.DataFrame([
        {"ticker": "NVDA", "time": "2026-12-17 15:00:00+00:00", "headline": "Nvidia unveils new rack design for data centers", "source": "Yahoo"},
        {"ticker": "NVDA", "time": "2026-12-17 15:01:00+00:00", "headline": "Nvidia unveils new rack design for data centers", "source": "Benzinga"},   # syndicated copy
        {"ticker": "NVDA", "time": "2026-12-17 15:02:00+00:00", "headline": "Nvidia board chair summoned by Senate banking panel", "source": "Yahoo"}])
    man = pd.DataFrame([{"ticker": "NVDA", "date": "2026-12-17", "label": "Nvidia testimony", "timing": "intraday", "source": "note"}])
    out = LP.build_timeline(man, hl, SESS, "NVDA", own={"nvidia", "nvda"})
    assert len(out) == 3                                           # copy pair is ONE row, the other two stay apart; "Nvidia" alone merges nothing
    assert LP._src(["news: Yahoo", "news: Yahoo", "news: CNBC"]) == "Yahoo x2; CNBC"


def test_missing_values_print_as_a_dash_not_the_fill():
    assert LP._num(0.0, 1.0) == "—" and LP._num(0.87, 0.0) == "0.87" and LP._num(None, 0.0) == "—" and LP._num(614.0, 0.0) == "614"


def test_signals_universe_is_the_union_of_every_specialists_tickers(tmp_path):
    (tmp_path / "s.json").write_text('{"specialists": [{"tickers": ["A", "B"]}, {"tickers": ["B", "C"]}]}')
    assert LP._read_names(tmp_path / "s.json", "specialists.tickers") == ["A", "B", "C"]
    assert LP._read_names(tmp_path / "missing.json", "specialists.tickers") is None


def test_whole_proof_run_on_a_small_synthetic_root(tmp_path):
    from crowd_data.config import load_config
    cfg = load_config()
    dates = pd.bdate_range("2025-06-02", "2026-12-16")
    rng = np.random.default_rng(1)
    rows = []
    for t in ("NVDA", "AMD", "ANET"):
        rows.append(pd.DataFrame({"ticker": t, "date": dates, "y": rng.normal(size=len(dates)) * 1.5, "talk_n": 5.0, "talk_missing": 0.0, "buy_pct": 0.9,
                                  "reco_missing": 0.0, "iv_pct": 0.5, "iv_missing": 0.0}))
    table = pd.concat(rows, ignore_index=True)
    (tmp_path / "store" / "stocks").mkdir(parents=True)
    for t in ("NVDA", "AMD", "ANET"):
        pd.DataFrame({"date": dates}).to_parquet(tmp_path / "store" / "stocks" / f"{t}.parquet")
    nd = tmp_path / "store" / "talk" / "finnhub_news"
    nd.mkdir(parents=True)
    pd.DataFrame([{"ticker": "NVDA", "time": pd.Timestamp("2026-12-16 22:37", tz="UTC"), "headline": "Late Wednesday copy of one story", "source": s, "url": s} for s in ("Yahoo", "Benzinga")]).to_parquet(nd / "NVDA.parquet")
    res = LP.run(tmp_path, cfg, table)
    md = res["md"]
    late = [r for r in res["timeline"]["NVDA"] if "Late Wednesday" in r["text"]][0]
    assert late["landing"] == pd.Timestamp("2026-12-17")        # after the bell on the last stored day: the next weekday, a real date
    assert "Frozen AI-only list" in md and "Move odds" in md and "Relationships" in md
    assert res["odds"]["NVDA"]["n"] > 100 and res["odds"]["TSM"]["n"] == 0
    assert any(not x["in_table"] and x["ticker"] == "TSM" for x in res["frozen"])
    assert "SOURCE NOT FOUND" in md                       # no board / signals files in this root
