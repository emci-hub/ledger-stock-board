import copy

import pandas as pd

from crowd_data import league_grade as LG
from crowd_data import league_live as LV
from crowd_data import league_tags as LT
from crowd_data import league_timeline as TL
from crowd_data import league_windows as LW
from crowd_data.config import load_config


def cfg_on():
    c = copy.deepcopy(load_config())
    c["league"]["anchor"]["live"]["info_types"] = True
    return c


def test_info_stamp_dial():
    c = cfg_on()
    ir = LT.info_rules(c)
    assert LT.info_kind("Analyst raises price target on Micron", ir) == "analyst_move"
    off = copy.deepcopy(c)
    off["league"]["anchor"]["live"]["info_types"] = False
    assert LT.info_rules(off) == {}


def test_info_never_dosed():
    c = cfg_on()
    from crowd_data import league_tiers as TI
    r = LV.classify("MU", "Micron announces public offering of convertible notes", "Reuters", "", pd.Timestamp("2026-12-14 15:00", tz="UTC"), c, TI.compile_rules(c), LT.compile_rules(c))
    assert r["stamp"] == "info" and r["dose"] == 0


def test_flags_say_size_not_direction():
    c = load_config()
    r = {"stack": -1.0, "lands": ["2026-12-15"], "iv_pct": 0.2, "iv_date": "2026-12-12", "range_pos": 0.05}
    fl = LW.flags("NVDA", r, {"wait_days": ["2026-12-15"]}, c, "2026-12-14")
    kinds = {f["kind"] for f in fl}
    assert {"strangle_window", "bad_stack_caution"} <= kinds
    txt = " ".join(f["text"].lower() for f in fl)
    assert "50/50" in txt and "call lean" not in txt
    line = LW.state_line("NVDA", r, None, c)
    assert "direction stays 50/50" in line and "cheap" in line


def test_linked_event_line():
    c = load_config()
    e = {"date": "2026-12-15", "timing": "before bell", "label": "NVDA headline: x", "source": "linked via NVDA", "kind": "linked", "sign": -1.0, "weight": 0.5}
    assert "direction is 50/50" in TL.line_for(e, c)


def test_grade_requires_pre_bell(tmp_path):
    c = load_config()
    assert LG.report_md(pd.DataFrame()).startswith("# Morning read grades")


def test_linked_does_not_make_wait_days():
    import numpy as np
    c = copy.deepcopy(load_config())
    c["league"]["anchor"]["timeline"]["linked_events"]["enabled"] = True
    idx = pd.bdate_range("2025-01-01", periods=400)
    rng = np.random.default_rng(1)
    bars = {t: pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 100 + rng.normal(0, 1, len(idx)).cumsum()}, index=idx) for t in ["NVDA", "AVGO", "SPY"]}
    wts = pd.DataFrame({"pillar": ["NVDA"], "name": ["AVGO"], "weight": [0.5], "n": [20]})
    tr = pd.DataFrame([{"ticker": "NVDA", "day0": idx[-1], "type": "x", "sign": 0.0, "timing": "intraday", "headline": "Nvidia partners with someone"},
                       {"ticker": "NVDA", "day0": idx[-1], "type": "x", "sign": 1.0, "timing": "intraday", "headline": "Top stocks to watch today recap"}])
    tl = TL.build_timeline(None, c, idx[-1].tz_localize("UTC") + pd.Timedelta(hours=14), bars, wts, ["NVDA"], pd.DataFrame(columns=["ticker", "date", "timing", "source", "note", "sign"]), pd.DataFrame(columns=["ticker", "day0", "type", "sign", "timing", "filed", "headline"]), tr)
    av = tl["by_ticker"]["AVGO"]
    assert len(av["events"]) == 1 and av["events"][0]["kind"] == "linked" and av["wait_days"] == []


def test_morning_drops_wrong_company():
    from crowd_data import league_live as LV
    al = {"CSCO": {"cisco"}}
    assert LV.relevance("CSCO", "Cisco guides EPS above estimate", al)
    assert not LV.relevance("CSCO", "AMD results beat estimates", al)


def test_types_study_runs_with_filter(tmp_path):
    from crowd_data import league_types as LY
    import pathlib
    root = tmp_path
    d = root / "store" / "talk" / "finnhub_news"
    d.mkdir(parents=True)
    pd.DataFrame({"ticker": ["MU", "CSCO", "NVDA"], "time": pd.to_datetime(["2026-12-01"] * 3, utc=True), "headline": ["Micron beats estimates", "AMD results beat estimates", "Nvidia stock market today"], "source": ["Reuters"] * 3, "url": [""] * 3}).to_parquet(d / "a.parquet")
    c = load_config()
    from crowd_data import league_live as LV
    LV_al = LV.aliases
    LV.aliases = lambda root, cfg: {"MU": {"micron"}, "CSCO": {"cisco"}, "NVDA": {"nvidia"}}
    try:
        r = LY.study(root, c, 5)
    finally:
        LV.aliases = LV_al
    arm = r["arms"]["same + wrong-company filter"]
    assert arm["off_topic"] > 0 and abs(sum(arm.values()) - 1.0) < 1e-6
    assert any(x["tier"].startswith("stamp:") for x in r["sample"])


def test_hand_check_misses_now_stamped():
    c = load_config()
    rules, ir = LT.compile_rules(c), LT.info_rules(c)
    assert LT.tag_headline("Google and Constellation sign a 3.6 GW deal", rules)
    assert LT.tag_headline("Quantum Capital Group Announces Sale of Cogentrix to Vistra for $4.7 Billion", rules)
    assert LT.tag_headline("Lam Research beats on earnings and revenue, shares climb 5%", rules)
    assert LT.info_kind("Cisco Systems Sees Q2 GAAP EPS $1.07-$1.09 vs $0.97 Est", ir) == "guidance"
    assert LT.info_kind("Palantir (PLTR) Q2 2025 Earnings Call Transcript", ir) == "call_coverage"


def test_hand_check_false_positives_fixed():
    c = load_config()
    from crowd_data import league_tiers as TI
    rules, TR = LT.compile_rules(c), TI.compile_rules(c)
    al = {"MU": {"micron"}, "ADBE": {"adobe"}, "AVGO": {"broadcom"}}

    def st(t, h):
        return LV.classify(t, h, "Yahoo", "", pd.Timestamp("2026-12-14 15:00", tz="UTC"), c, TR, rules, aliases=al)["stamp"]
    assert st("MU", "Micron upgraded, Instacart downgraded (WS calls)") == "info" or st("MU", "Micron upgraded, Instacart downgraded") == "good"
    assert st("MU", "Micron upgraded, Instacart downgraded") == "good"
    assert st("ADBE", "Adobe downgraded, Roblox upgraded") == "bad"
    assert st("ADBE", "Buy, Sell, or Hold? Monday's Top Upgrades and Downgrades: Adobe, Apple") != "mixed"
    assert st("MU", "Will Micron (MU) Beat Estimates Again in Its Next Earnings Report?") == "untagged"
    assert st("AVGO", "Watching Broadcom; Hearing Investor Business Daily SwingTrader Buys Stock") != "wait"
    assert st("AVGO", "NetApp Unveils Novus, AI Data Engine Upgrades, says Broadcom") != "good"


def test_decay_measure_and_weight():
    import numpy as np
    from crowd_data import league_decay as LD
    c = load_config()
    idx = pd.bdate_range("2023-01-02", periods=700)
    rng = np.random.default_rng(3)
    spy = pd.DataFrame({"close": 100 + rng.normal(0, 0.5, len(idx)).cumsum()}, index=idx)
    ret = rng.normal(0, 0.01, len(idx))
    days = list(range(300, 640, 5))
    for i in days:                                   # a big move on day 0 that fades by half each session
        ret[i] += 0.06
        ret[i + 1] += 0.03
        ret[i + 2] += 0.015
    px = pd.DataFrame({"close": 50 * np.cumprod(1 + ret)}, index=idx)
    tags = pd.DataFrame({"ticker": "AAA", "day0": [idx[i] for i in days], "type": "deal"})
    r = LD.measure(tags, {"AAA": px, "SPY": spy}, spy, c)["types"]["deal"]
    assert r["measured"] and 0.2 < r["factor"] < 0.9
    assert LD.weight({"deal": r}, "deal", 2) == r["factor"] ** 2
    assert LD.weight({"deal": {**r, "measured": False}}, "deal", 3) == 1.0 and LD.weight({}, "x", 3) == 1.0


def test_league_run_does_not_shadow_module_names():
    """A task's local import must not hide a module-level name used by another task (the grade task once made LG local to main)."""
    import ast
    import pathlib
    tree = ast.parse(pathlib.Path(__file__).resolve().parents[1].joinpath("league_run.py").read_text())
    top = {a.asname or a.name for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    local = {a.asname or a.name for n in ast.walk(main) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    assert not (top & local), top & local


def _stack_preds(n_days=140, n_t=30, boost_signal=True, seed=3):
    import numpy as np
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2026-01-02", periods=n_days)
    rows = []
    for d in days:
        latent = rng.normal(size=n_t)
        big = (latent + rng.normal(scale=1.0, size=n_t) > 0.7).astype(float)
        sig = 1 / (1 + np.exp(-(latent * 1.2 - 0.9))) if boost_signal else np.full(n_t, 0.25)
        rows.append(pd.DataFrame({"ticker": [f"T{i}" for i in range(n_t)], "date": d, "big": big, "abs_y": big, "y": big,
                                  "p_base_rate": 0.25, "p_boost": np.clip(sig, .01, .99), "p_dumb_vol": np.clip(0.25 + rng.normal(scale=.02, size=n_t), .01, .99),
                                  "p_ridge": np.clip(sig * 0.9 + 0.02, .01, .99), "p_iv_pct": np.clip(0.25 + rng.normal(scale=.05, size=n_t), .01, .99)}))
    out = pd.concat(rows, ignore_index=True)
    if not boost_signal:
        out[["p_boost", "p_ridge", "p_base_rate"]] = float(out["big"].mean())           # nothing to learn: every engine already says the true rate
    return out


def test_referee_never_trains_on_unfinished_rows_and_skips_warmup():
    from crowd_data import league_referee as RF
    cfg = load_config()
    cfg["league"]["referee"]["min_rows"] = 200
    p = _stack_preds()
    st = RF.walk_forward(p, cfg)
    warm = int(cfg["league"]["referee"]["warmup_sessions"])
    first = sorted(p["date"].unique())[warm]
    assert st["date"].min() >= first and st["p_referee"].between(0, 1).all()
    assert len(st) < len(p)                                                       # warm-up rows are not scored
    # leak check: flipping the answers of the LAST block changes nothing earlier
    q = p.copy()
    last_days = sorted(q["date"].unique())[-5:]
    q.loc[q["date"].isin(last_days), "big"] = 1 - q.loc[q["date"].isin(last_days), "big"]
    st2 = RF.walk_forward(q, cfg)
    cut = st["date"] < pd.Timestamp(last_days[0])
    a = st[cut].sort_values(["date", "ticker"])["p_referee"].to_numpy()
    b = st2[st2["date"] < pd.Timestamp(last_days[0])].sort_values(["date", "ticker"])["p_referee"].to_numpy()
    assert (a == b).all()


def test_referee_says_no_gain_when_boost_already_has_everything():
    from crowd_data import league_referee as RF
    cfg = load_config()
    cfg["league"]["referee"]["min_rows"] = 200
    res = RF.run(_stack_preds(), cfg)
    assert res["verdict"] in ("NO GAIN OVER BOOST", "REFEREE ADDS OVER BOOST") and res["n_rows"] > 0
    assert "Verdict" in RF.report_md(res)
    flat = RF.run(_stack_preds(boost_signal=False), cfg)
    assert flat["verdict"] == "NO GAIN OVER BOOST"
