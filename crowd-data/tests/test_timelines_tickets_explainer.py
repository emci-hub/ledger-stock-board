"""Timelines / band / alarm, event tickets (paper, NO TRADE, no look-ahead, append-only), explainer (traceable, no causal words)."""
import copy

import numpy as np
import pandas as pd

from crowd_data import event_objects as EO, event_tickets as ETK, explainer as EX, timelines as TL
from crowd_data.config import load_config

CFG = load_config()


def _day(n=80, big_at=()):
    abn = np.full(n, 0.5)
    for j in big_at:
        abn[j] = 5.0
    return pd.DataFrame({"date": pd.bdate_range("2025-01-02", periods=n), "abn": abn})


def _objs(rows):
    return pd.DataFrame(rows, columns=["i", "tier", "grade", "pool"])


def test_shade_decay_band_then_quiet():
    tl = TL.build(_day(), _objs([[10, "bad", 8, "RESULTS_OUTLOOK"]]), 0.5, CFG)
    st = list(tl["state"])
    assert st[10] == "bad" and st[9] == "quiet" and "band" in st[10:20] and st[40] == "quiet"


def test_good_and_bad_same_time_is_mixed_and_stack_is_sub_additive():
    tl = TL.build(_day(), _objs([[10, "bad", 8, "RESULTS_OUTLOOK"], [10, "good", 8, "GOOD_RESULTS"]]), 0.5, CFG)
    assert tl.loc[10, "state"] == "mixed"
    one = TL.build(_day(), _objs([[10, "bad", 8, "RESULTS_OUTLOOK"]]), 0.5, CFG).loc[10, "bad_p"]
    two = TL.build(_day(), _objs([[10, "bad", 8, "RESULTS_OUTLOOK"], [10, "bad", 8, "RESULTS_OUTLOOK"]]), 0.5, CFG).loc[10, "bad_p"]
    assert one < two < 2 * one


def test_unexplained_quiet_day_and_alarm():
    tl = TL.build(_day(200, big_at=[100, 150, 170, 190, 195]), _objs([]), 0.5, CFG)
    assert tl["unexplained"].sum() == 5
    g = TL.gauge(tl, CFG)
    assert g["alarm"] is True and TL.segments(tl, 30)


def test_band_days_are_not_unexplained():
    tl = TL.build(_day(), _objs([[10, "bad", 8, "RESULTS_OUTLOOK"]]), 0.5, CFG)
    assert not tl["unexplained"].iloc[10:16].any()


def _ev(i, tier="confirmed", day0="2026-12-14", iv0=np.nan, fwd=np.nan, pool="RESULTS_OUTLOOK", acc="a"):
    return {"accession": acc, "ticker": "ON", "day0": pd.Timestamp(day0), "era": "ai_race", "pool": pool, "tier": tier, "grade": 8,
            "category": "GUIDANCE_CUT", "x0": -2.0, "fwd_1_5": fwd, "iv0": iv0, "current_version": True, "pre_drift": 0, "iv_ratio0": np.nan,
            "label": "L"}


def test_thin_cell_is_no_trade_and_ledger_is_append_only(tmp_path):
    objs = pd.DataFrame([_ev(0, acc="old", day0="2025-03-03", fwd=1.0), _ev(1, acc="new", day0="2026-12-14", iv0=0.5)])
    led = ETK.update(CFG, tmp_path, objs, "t0")
    assert list(led["accession"]) == ["new"] and led.iloc[0]["call"] == "NO TRADE" and "too few" in led.iloc[0]["reasons"]
    objs.loc[objs["accession"] == "new", "fwd_1_5"] = 9.0
    led2 = ETK.update(CFG, tmp_path, objs, "t1")
    assert len(led2) == 1 and led2.iloc[0]["status"] == "closed" and led2.iloc[0]["call"] == "NO TRADE" and led2.iloc[0]["made_at"] == "t0"
    s = ETK.score(led2)
    assert s["no_trade_closed"] == 1 and s["no_trade_stock_moved_more_than_implied"] == 1


def test_watch_never_ticketed_and_call_needs_everything(tmp_path):
    prior = [_ev(i, acc=f"p{i}", day0=str(d.date()), fwd=5.0) for i, d in enumerate(pd.bdate_range("2025-01-02", periods=40))]
    new = _ev(99, acc="n", day0="2026-12-14", iv0=0.30)
    objs = pd.DataFrame(prior + [new, _ev(98, tier="watch", acc="w", day0="2026-12-14", iv0=0.3)])
    led = ETK.update(CFG, tmp_path, objs, "t").set_index("accession")
    assert "w" not in led.index and led.loc["n", "call"] == "CALL"                       # 40 earlier all-up cases, IV known, big median move
    objs2 = pd.DataFrame([{**p, "fwd_1_5": 0.1} for p in prior] + [new])
    led2 = ETK.update(CFG, tmp_path / "x", objs2, "t").set_index("accession")
    assert led2.loc["n", "call"] == "NO TRADE"                                            # median move too small vs implied


def test_default_not_replaced():
    assert CFG["driver_lab"]["event_tickets"]["replace_default"] is False


def _card(**kw):
    c = {"ticker": "ON", "day0": "2026-01-05", "tier": "confirmed", "day0_move_x": -3.2, "pre_drift_pct": -1.5, "iv_ratio": None,
         "cell_with_outcome": 12, "odds": None}
    c.update(kw)
    return c


def test_explainer_traceable_and_thin_says_no_odds():
    c = _card()
    ex = EX.explain(c)
    assert EX.validate(ex, c) == [] and "no odds are shown" in ex["text"] and "unavailable" in ex["text"]


def test_explainer_with_odds_and_refuses_causal_text():
    c = _card(cell_with_outcome=40, odds={"p_up": 0.75, "p_down": 0.25, "band": [0.6, 0.85]})
    ex = EX.explain(c)
    assert EX.validate(ex, c) == [] and "75% rose" in ex["text"]
    bad = {"text": ex["text"] + " It fell because of 9 lawsuits.", "fields": ex["fields"]}
    probs = EX.validate(bad, c)
    assert any("causal" in p for p in probs) and any("number 9" in p for p in probs)


def test_ticket_carries_expiry_and_exit_rule(tmp_path):
    objs = pd.DataFrame([_ev(0, acc="new", day0="2026-12-14", iv0=0.5)])
    led = ETK.update(CFG, tmp_path, objs, "t")
    assert led.iloc[0]["min_expiry_days"] == 12 and "doubles" in led.iloc[0]["exit_rule"]


def test_old_ledger_without_new_columns_loads(tmp_path):
    import pandas as pd
    from crowd_data import event_tickets as ETK
    from crowd_data.config import load_config
    cfg = load_config()
    d = tmp_path / "store" / "driver_lab" / "events"
    d.mkdir(parents=True)
    old = [c for c in ETK.COLS if c not in ("min_expiry_days", "exit_rule")]
    pd.DataFrame(columns=old).to_parquet(d / "event_tickets.parquet", index=False)
    objs = pd.DataFrame(columns=["accession", "day0", "tier", "ticker", "era", "pool", "iv0", "fwd_1_5"])
    led = ETK.update(cfg, tmp_path, objs, "now")
    assert "min_expiry_days" in led.columns and "exit_rule" in led.columns
