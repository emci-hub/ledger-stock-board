"""AI 8-K labels: dial off, schema/prompt fixed, cached text only, prompt id, gold agreement. Fake model, no API."""
import copy
import json

import numpy as np
import pandas as pd

from crowd_data import filing_ai as FA, filing_text as FT
from crowd_data.config import load_config

CFG = load_config()


def cfg_on():
    c = copy.deepcopy(CFG)
    c["driver_lab"]["filing_ai"]["enabled"] = True
    c["driver_lab"]["filing_text"]["cache_text"] = True
    return c


def test_dials_off_and_prompt_never_asks_for_size():
    S = CFG["driver_lab"]["filing_ai"]
    assert S["enabled"] is False and S["use_as_severity"] is False
    p = FA.system_prompt(CFG).lower()
    assert "do not estimate how much" in p and "do not use anything you know" in p
    sch = FA.schema(CFG)
    assert sch["additionalProperties"] is False and set(sch["properties"]["tone"]["enum"]) == set(FA.TONES)


def test_severity_from_tone_and_not_new_is_null():
    assert FA.severity_of("clear_bad", True, CFG) == CFG["driver_lab"]["filing_ai"]["severity_of_tone"]["clear_bad"]
    assert np.isnan(FA.severity_of("clear_bad", False, CFG)) and np.isnan(FA.severity_of("mixed", True, CFG))


def _store(root, n=3):
    fil = pd.DataFrame({"ticker": "ABC", "form": "8-K", "filed": pd.date_range("2021-03-01", periods=n, freq="7D"),
                        "accepted": pd.date_range("2021-03-01T21:00Z", periods=n, freq="7D"), "source": "sec_edgar",
                        "items": "5.02,9.01", "cik": 123, "accession": [f"0000123-21-00000{i}" for i in range(n)],
                        "primary_doc": "a.htm"})
    (root / "store" / "filings").mkdir(parents=True)
    fil.to_parquet(root / "store" / "filings" / "ABC.parquet", index=False)
    c = cfg_on()
    FT.run(c, root, lambda u: {"directory": {"item": [{"name": "a.htm", "size": "9"}]}},
           lambda u: "<p>The Board terminated John Smith as Chief Executive Officer.</p>", ["ABC"], log=lambda *_: None)
    return c


def test_label_uses_cache_only_saves_and_skips_done(tmp_path):
    c = _store(tmp_path)
    seen = []

    def call(t, filed, text):
        seen.append(text)
        return {"new_info": True, "category": "CEO_EXIT_SURPRISE", "tone": "clear_bad", "successor_named": "no", "successor_type": "none", "quote": "terminated John Smith",
                "reason": "CEO fired", "confidence": 0.9}
    out = FA.label(c, tmp_path, call, ["ABC"], log=lambda *_: None)
    assert out["ABC"]["labelled"] == 3 and all("8-K items: 5.02,9.01" in t for t in seen)
    lab = FA.read_labels(tmp_path, "ABC")
    assert (lab["severity"] == -2).all() and (lab["prompt_id"] == FA.prompt_id(c)).all()
    FA.label(c, tmp_path, call, ["ABC"], log=lambda *_: None)
    assert len(seen) == 3                                              # already labelled: no new calls


def test_bad_output_counts_as_failed_not_a_label(tmp_path):
    c = _store(tmp_path)
    out = FA.label(c, tmp_path, lambda *a: {"tone": "panic"}, ["ABC"], log=lambda *_: None)
    assert out["ABC"]["failed"] == 3 and out["ABC"]["labelled"] == 0


def test_gold_filter_and_day_level_agreement(tmp_path):
    c = _store(tmp_path)
    gold = pd.DataFrame({"ticker": ["ABC", "ABC"], "filed": ["2021-03-01", "2021-03-08"], "items": ["5.02", "5.02"],
                         "real_bad": [1, 0]})
    calls = []

    def call(t, filed, text):
        calls.append(filed)
        return {"new_info": True, "category": "CEO_EXIT_SURPRISE", "tone": "clear_bad", "successor_named": "no", "successor_type": "none", "quote": "q", "reason": "r",
                "confidence": 0.9}
    FA.label(c, tmp_path, call, ["ABC"], log=lambda *_: None, gold=gold)
    assert sorted(calls) == ["2021-03-01", "2021-03-08"]                 # only the exam filings
    r = FA.gold_agreement(FA.read_labels(tmp_path, "ABC"), gold)
    assert r["n"] == 2 and r["agreement"] == 0.5 and r["precision"] == 0.5 and r["recall"] == 1.0


def test_gold_file_in_repo_is_well_formed():
    from pathlib import Path
    g = pd.read_csv(Path(__file__).resolve().parents[2] / CFG["driver_lab"]["filing_ai"]["gold_file"])
    assert {"ticker", "filed", "real_bad"} <= set(g.columns) and set(g["real_bad"]) <= {0, 1} and len(g) >= 50


def test_spill_days_excess_and_x_normal(tmp_path):
    from crowd_data import spill_days as SD
    d = pd.bdate_range("2026-06-01", periods=150)
    (tmp_path / "store" / "stocks").mkdir(parents=True)
    rng = np.random.default_rng(1)
    base = rng.normal(0, 0.01, len(d))
    for t, k in {"SPY": 0.0, "SRC": 1.0, "SUP": 0.8}.items():
        r = base * k + rng.normal(0, 0.005, len(d))
        if t == "SRC":
            r[-1] = -0.10
        if t == "SUP":
            r[-1] = -0.05
        px = 100 * np.cumprod(1 + r)
        pd.DataFrame({"date": d, "close": px, "adj_close": px}).to_parquet(tmp_path / "store" / "stocks" / f"{t}.parquet")
    df = SD.table(tmp_path, "SRC", [str(d[-1].date())], ["SUP"])
    sup = df[df["ticker"] == "SUP"].iloc[0]
    assert sup["excess_pct"] < -3 and sup["x_normal"] < -2 and sup["corr_before"] > 0.3
    assert SD.table(tmp_path, "SRC", ["2026-06-06"], ["SUP"])["note"].iloc[0] == "not a trading day in the store"


def test_fresh_sample_is_blind_and_skips_gold_days(tmp_path):
    c = _store(tmp_path, n=6)
    gold = pd.DataFrame({"ticker": ["ABC"], "filed": ["2021-03-01"], "real_bad": [1]})
    df = FA.fresh_sample(c, tmp_path, ["ABC"], gold, n=4)
    assert len(df) == 4 and "2021-03-01" not in set(df["filed"])
    assert set(df.columns) == {"ticker", "filed", "items", "url", "excerpt", "real_bad", "buried", "grade", "stratum",
                               "stratum_pool", "stratum_n"}                # no AI label shown; strata for re-weighting
    assert df["real_bad"].isna().all()


def test_prompt_treats_process_updates_as_old_news():
    p = FA.system_prompt(CFG).lower()
    assert "already-disclosed process" in p and "ongoing bankruptcy" in p


def test_doc_order_puts_news_before_contracts():
    docs = [("ex10-1.htm", "award"), ("ex99-1.htm", "press"), ("main.htm", "8k")]
    names = [n for n, _ in FA.order_docs(docs, "main.htm", CFG)]
    assert names == ["main.htm", "ex99-1.htm", "ex10-1.htm"]


def test_relabel_keeps_old_prompt_versions(tmp_path):
    c = _store(tmp_path)
    ok = {"new_info": True, "category": "CEO_EXIT_SURPRISE", "tone": "clear_bad", "successor_named": "no",
          "successor_type": "none", "quote": "q", "reason": "r", "confidence": 0.9}
    FA.label(c, tmp_path, lambda *a: ok, ["ABC"], log=lambda *_: None)
    c2 = copy.deepcopy(c)
    other = "claude-haiku-5-5" if c["driver_lab"]["filing_ai"]["model"] != "claude-haiku-5-5" else "claude-sonnet-5-5"
    c2["driver_lab"]["filing_ai"]["model"] = other
    FA.label(c2, tmp_path, lambda *a: ok, ["ABC"], log=lambda *_: None)
    lab = FA.read_labels(tmp_path, "ABC")
    assert lab["prompt_id"].nunique() == 2 and len(lab) == 6 and lab["successor_named"].eq("no").all()


def test_exit_classes_split_planned_from_surprise():
    cats = CFG["driver_lab"]["filing_ai"]["categories"]
    assert {"CEO_EXIT_SURPRISE", "CEO_EXIT_PLANNED", "DIRECTOR_CHANGE"} <= set(cats)
    assert "planned exits" in FA.system_prompt(CFG).lower()


def test_shock_pool_and_exclude_choose_rows_only(tmp_path):
    c = _store(tmp_path, n=6)
    d = pd.bdate_range("2020-06-01", "2021-06-30")
    rng = np.random.default_rng(3)
    for t in ["SPY", "ABC"]:
        r = rng.normal(0, 0.01, len(d))
        if t == "ABC":
            r[d.get_loc(pd.Timestamp("2021-03-16"))] = -0.12          # after-close filing of Mar 15 lands Mar 16
        px = 100 * np.cumprod(1 + r)
        (tmp_path / "store" / "stocks").mkdir(parents=True, exist_ok=True)
        pd.DataFrame({"date": d, "close": px, "adj_close": px}).to_parquet(tmp_path / "store" / "stocks" / f"{t}.parquet")
    x = FA.shock_x(tmp_path, "ABC", pd.Series(["2021-03-15", "2021-03-22"]))
    assert x.iloc[0] < -5 and x.iloc[1] > -5
    df = FA.fresh_sample(c, tmp_path, ["ABC"], None, n=3, shock_share=0.34, exclude={("ABC", "2021-03-08")})
    assert "2021-03-15" in set(df["filed"]) and "2021-03-08" not in set(df["filed"]) and len(df) == 3
    assert "shock_x" not in df.columns                                    # the move is never shown to the labeller


def test_prompt_v3_reads_past_the_earnings_headline():
    p = FA.system_prompt(CFG).lower()
    assert "bad news about the road ahead outranks" in p and "impairment" in p and "separation or pay" in p


def test_gate_needs_precision_recall_and_count_not_agreement():
    gold = pd.DataFrame({"ticker": ["A"] * 40, "filed": pd.date_range("2022-01-03", periods=40).astype(str),
                         "real_bad": [1] * 20 + [0] * 20, "buried": [1] * 5 + [0] * 35})
    lab = gold[["ticker", "filed"]].copy()
    lab["tone"] = "x"
    lab["severity"] = [-1] * 18 + [np.nan] * 2 + [-1] * 2 + [np.nan] * 18           # recall 90%, precision 90%
    r = FA.gold_agreement(lab, gold)
    g = FA.gate(CFG, r, gold)
    assert g["pass"] and g["n_bad"] == 20 and g["buried_n"] == 5 and g["buried_caught"] == 5
    few = FA.gate(CFG, FA.gold_agreement(lab.iloc[15:], gold.iloc[15:]), gold.iloc[15:])
    assert not few["pass"]                                                            # 5 bad cases: too few


def test_cost_per_1000_uses_measured_tokens_and_model_price():
    c = copy.deepcopy(CFG)
    c["driver_lab"]["filing_ai"]["model"] = "claude-sonnet-5-5"
    out = FA.cost_per_1000(c, in_tokens=3_500_000, out_tokens=200_000, n=1000)
    P = c["driver_lab"]["filing_ai"]
    assert out["usd_per_1000"] == round(3.5 * P["price_in_per_mtok"]["claude-sonnet-5-5"]
                                        + 0.2 * P["price_out_per_mtok"]["claude-sonnet-5-5"], 2)
    c["driver_lab"]["filing_ai"]["model"] = "some-new-model"
    assert FA.cost_per_1000(c, 1, 1, 1)["usd_per_1000"] is None                     # unknown price, never guessed


def test_negatives_list_dial_floors_mixed_to_bad_and_changes_prompt_id():
    c = copy.deepcopy(CFG)
    assert FA.severity_of("mixed", True, c, ["CHARGE_OR_WRITEDOWN"]) != FA.severity_of("mixed", True, c, ["CHARGE_OR_WRITEDOWN"])  # dial off: NaN
    pid_off = FA.prompt_id(c)
    c["driver_lab"]["filing_ai"]["negatives_list"]["enabled"] = True
    assert FA.prompt_id(c) != pid_off and "material_negatives" in FA.schema(c)["required"]
    assert "material_negatives" in FA.system_prompt(c)
    floor = c["driver_lab"]["filing_ai"]["negatives_list"]["negatives_severity"]
    assert FA.severity_of("mixed", True, c, ["CHARGE_OR_WRITEDOWN"]) == floor
    assert FA.severity_of("good", True, c, ["GUIDANCE_BELOW_PRIOR"]) == floor
    assert FA.severity_of("clear_bad", True, c, ["MATERIAL_WEAKNESS"]) == -2                 # never softened
    assert FA.severity_of("mixed", True, c, []) != FA.severity_of("mixed", True, c, [])       # nothing listed: NaN
    assert FA.severity_of("mixed", False, c, ["CHARGE_OR_WRITEDOWN"]) != 0                     # old news stays null
    assert "material_negatives" not in FA.schema(CFG)["required"]                              # dial off: v3 unchanged


def test_v5_floor_only_from_surprise_kinds_and_sheet_shows_all_day_filings(tmp_path):
    c = copy.deepcopy(CFG)
    c["driver_lab"]["filing_ai"]["negatives_list"]["enabled"] = True
    floor = c["driver_lab"]["filing_ai"]["negatives_list"]["negatives_severity"]
    assert FA.severity_of("mixed", True, c, ["RESULTS_DECLINE", "MARGIN_PRESSURE"]) != floor          # info only
    assert FA.severity_of("mixed", True, c, ["RESULTS_DECLINE", "GUIDANCE_BELOW_PRIOR"]) == floor
    assert "list only what is new" in FA.system_prompt(c).lower()


def test_two_stage_only_high_and_confident_is_an_event():
    c = copy.deepcopy(CFG)
    c["driver_lab"]["filing_ai"]["two_stage"]["enabled"] = True
    T = c["driver_lab"]["filing_ai"]["two_stage"]
    assert "bad_severity" in FA.schema(c)["required"] and "watch = ordinary weather" in FA.system_prompt(c)
    hi = {"new_info": True, "tone": "clear_bad", "bad_severity": "high", "confidence": T["min_confidence"]}
    assert FA.severity_two_stage(hi, c) == T["event_severity"]
    assert np.isnan(FA.severity_two_stage({**hi, "confidence": 0.1}, c))
    assert np.isnan(FA.severity_two_stage({**hi, "bad_severity": "watch"}, c))            # weather: no event
    assert np.isnan(FA.severity_two_stage({**hi, "bad_severity": "moderate", "tone": "mild_bad"}, c))
    assert np.isnan(FA.severity_two_stage({**hi, "new_info": False}, c))
    assert FA.severity_two_stage({"new_info": True, "tone": "good", "bad_severity": "none", "confidence": 0.9}, c) > 0
    assert "bad_severity" not in FA.schema(CFG)["required"]


def _crit_cfg():
    c = cfg_on()
    c["driver_lab"]["filing_ai"]["negatives_list"]["enabled"] = True
    c["driver_lab"]["filing_ai"]["critic"]["enabled"] = True
    return c


def test_quote_must_be_verbatim_and_prefilter_vetoes_exit_with_successor():
    text = "8-K items: 5.02\n\nJane Roe resigned as CFO. John Doe has been appointed Chief Financial Officer, effective today."
    assert FA.quote_in_text("Jane Roe resigned as CFO.", text, 20)
    assert not FA.quote_in_text("Jane Roe was fired as CFO.", text, 20)
    assert not FA.quote_in_text("CFO.", text, 20)                                         # too short to prove anything
    c = _crit_cfg()
    assert FA.prefilter("5.02,9.01", {"category": "CFO_EXIT_SURPRISE"}, text, c) == "exit_with_successor"
    assert FA.prefilter("2.02,5.02", {"category": "CFO_EXIT_SURPRISE"}, text, c) is None   # not an exit-only filing
    assert FA.prefilter("5.02", {"category": "CFO_EXIT_SURPRISE"}, "Jane Roe resigned as CFO.", c) is None


def test_final_severity_tiers_precision_first():
    c = _crit_cfg()
    C = c["driver_lab"]["filing_ai"]["critic"]
    text = "8-K items: 2.02\n\nThe company withdrew its full-year guidance because of weak demand in China."
    good = {"verdict": "uphold", "veto_reason": "none", "confidence": C["conf_hi"],
            "evidence_quote": "The company withdrew its full-year guidance because of weak demand in China."}
    f = lambda crit: FA.final_severity(-1.0, "2.02", {"category": "EARNINGS"}, text, crit, c)  # noqa: E731
    assert f(good)["tier"] == "event" and f(good)["severity"] == -1.0
    assert f({**good, "confidence": (C["conf_hi"] + C["conf_lo"]) / 2})["tier"] == "abstain"
    assert f({**good, "confidence": C["conf_lo"] - 0.1})["tier"] == "watch"
    assert f({**good, "evidence_quote": "Guidance was slashed to zero."})["tier"] == "watch"   # not in the text
    assert f({**good, "verdict": "veto", "veto_reason": "not_new"})["tier"] == "watch"
    assert np.isnan(f(None)["severity"]) and f(None)["tier"] == "unreviewed"
    assert FA.final_severity(np.nan, "2.02", {}, text, good, c)["tier"] is None              # stage-1 negative only


def test_label_runs_critic_on_positives_only_and_prompt_id_changes(tmp_path):
    c = _store(tmp_path)
    c["driver_lab"]["filing_ai"]["negatives_list"]["enabled"] = True
    pid_plain = FA.prompt_id(c)
    c["driver_lab"]["filing_ai"]["critic"]["enabled"] = True
    assert FA.prompt_id(c) != pid_plain
    seen = []

    def call(t, filed, text):
        return {"new_info": True, "category": "CEO_EXIT_SURPRISE", "tone": "clear_bad", "successor_named": "no",
                "successor_type": "none", "quote": "q", "reason": "r", "confidence": 0.9, "material_negatives": []}

    def critic(t, filed, text, s1):
        seen.append(s1["category"])
        return {"verdict": "uphold", "veto_reason": "none", "confidence": 0.95, "reason": "r",
                "evidence_quote": "The Board terminated John Smith as Chief Executive Officer."}
    FA.label(c, tmp_path, call, ["ABC"], log=lambda *_: None, critic=critic)
    lab = FA.read_labels(tmp_path, "ABC")
    assert len(seen) == 3 and (lab["tier"] == "event").all() and (lab["severity"] == -2).all()
    assert lab["evidence_ok"].all() and (lab["stage1_severity"] == -2).all()


def test_exam_extras_reports_classes_exchange_rate_and_calibration():
    gold = pd.DataFrame({"ticker": ["A"] * 6, "filed": pd.date_range("2022-01-03", periods=6).astype(str),
                         "items": ["2.02", "2.02", "5.02", "5.02", "8.01", "8.01"], "real_bad": [1, 0, 1, 0, 1, 0]})
    lab = gold[["ticker", "filed"]].copy()
    lab["tone"] = "x"
    lab["category"] = ["EARNINGS", "EARNINGS", "CFO_EXIT_SURPRISE", "CFO_EXIT_PLANNED", "OTHER", "OTHER"]
    lab["stage1_severity"] = [-1.0] * 6
    lab["severity"] = [-1.0, np.nan, -1.0, np.nan, np.nan, np.nan]
    lab["tier"] = ["event", "watch", "event", "watch", "abstain", "watch"]
    lab["veto_reason"] = [None, "not_new", None, "successor_named", None, "not_material"]
    lab["critic_verdict"] = ["uphold", "veto", "uphold", "veto", "uphold", "veto"]
    lab["critic_conf"] = [0.9, 0.8, 0.85, 0.9, 0.7, 0.8]
    r = FA.gold_agreement(lab, gold)
    txt = "\n".join(FA.exam_extras(lab, gold, r))
    assert "| EARNINGS |" in txt and "earnings days (2.02)" in txt and "Exchange rate: stage 1 alone precision 50%" in txt
    assert "Calibration" in txt and "successor_named 1/0" in txt


def _casc_cfg():
    c = _crit_cfg()
    c["driver_lab"]["filing_ai"]["critic"]["cascade"]["enabled"] = True
    return c


def test_cascade_tiers_from_grade_veto_is_clean_and_arm_a_kept():
    c = _casc_cfg()
    K = c["driver_lab"]["filing_ai"]["critic"]["cascade"]
    C = c["driver_lab"]["filing_ai"]["critic"]
    assert "grade" in FA.critic_schema(c)["required"] and "grade" not in FA.critic_schema(_crit_cfg())["required"]
    assert "fixed anchors" in FA.critic_prompt(c) and "fixed anchors" not in FA.critic_prompt(_crit_cfg())
    assert FA.prompt_id(c) != FA.prompt_id(_crit_cfg())
    text = "8-K items: 2.02\n\nThe company withdrew its full-year guidance because of weak demand in China."
    up = {"verdict": "uphold", "veto_reason": "none", "confidence": C["conf_hi"], "grade": K["confirm_min_grade"],
          "evidence_quote": "The company withdrew its full-year guidance because of weak demand in China."}
    f = lambda crit, s1=-1.0: FA.final_severity(s1, "2.02", {"category": "EARNINGS"}, text, crit, c)  # noqa: E731
    assert f(up)["cascade_tier"] == "confirmed" and f(up)["severity"] == -1.0 and f(up)["tier"] == "event"
    assert f({**up, "grade": K["watch_min_grade"]})["cascade_tier"] == "watch"
    assert np.isnan(f({**up, "grade": K["watch_min_grade"]})["severity"])
    assert f({**up, "grade": K["watch_min_grade"] - 1})["cascade_tier"] == "clean"
    assert f({**up, "confidence": C["conf_lo"]})["cascade_tier"] == "watch"                   # 7+ but unsure
    assert f({**up, "evidence_quote": "made up sentence that is not there"})["cascade_tier"] == "watch"
    v = f({**up, "verdict": "veto", "veto_reason": "not_new"})
    assert v["cascade_tier"] == K["veto_tier"] and v["tier"] == "watch"                       # arm A rule unchanged
    assert f(None)["cascade_tier"] == K["unreviewed_tier"]
    assert f({**up, "grade": None})["cascade_tier"] == K["unreviewed_tier"]
    assert f(up, np.nan)["cascade_tier"] == "clean"                                         # stage 1 did not flag


def test_gold_grades_make_real_bad_and_cascade_report_scores_both_arms():
    c = _casc_cfg()
    K = c["driver_lab"]["filing_ai"]["critic"]["cascade"]
    k = K["gold_bad_min_grade"]
    days = pd.date_range("2022-01-03", periods=6).astype(str)
    gold = pd.DataFrame({"ticker": ["A"] * 6, "filed": days, "real_bad": [None] * 5 + [0],
                         "grade": [k + 1, k, k - 2, 0, 1, k + 2], "buried": [0, 1, 0, 0, 0, 0],
                         "stratum": ["shock", "shock", "neg", "rest", "rest", "neg"],
                         "stratum_pool": [10, 10, 40, 200, 200, 40], "stratum_n": [2, 2, 2, 2, 2, 2]})
    g = FA.gold_with_grades(c, gold)
    assert list(g["real_bad"]) == [1, 1, 0, 0, 0, 0]                                       # explicit 0 wins over grade
    lab = pd.DataFrame({"ticker": ["A"] * 6, "filed": days, "tier": ["event", "abstain", "watch", None, None, "event"],
                        "cascade_tier": ["confirmed", "watch", "watch", "clean", "clean", "confirmed"],
                        "stage1_severity": [-2, -1, -1, np.nan, np.nan, -2], "grade": [k + 1, k - 1, k - 3, np.nan, np.nan, k]})
    lines, r = FA.cascade_report(c, lab, g.astype({"real_bad": int}))
    assert r["n_bad"] == 2 and r["confirmed_precision"] == 0.5 and r["cw_recall"] == 1.0
    assert r["watch_share"] == 0.5 and r["a_precision"] == 0.5 and r["a_recall"] == 0.5
    assert r["pass"] is False and "too few real bad" in "\n".join(lines)
    assert "Buried bad news: arm A caught 0 of 1; arm B CONFIRMED+WATCH 1 of 1" in "\n".join(lines)
    assert "confirmed_precision_weighted" in r and "band_agreement" in r


def test_watch_junk_bar_counts_only_hand_clean_days_in_watch_and_is_a_dial():
    c = _casc_cfg()
    K = c["driver_lab"]["filing_ai"]["critic"]["cascade"]
    w = K["watch_min_grade"]
    days = pd.date_range("2022-01-03", periods=4).astype(str)
    gold = pd.DataFrame({"ticker": ["A"] * 4, "filed": days, "grade": [w, w + 1, w - 1, w + 1]})
    lab = pd.DataFrame({"ticker": ["A"] * 4, "filed": days, "tier": ["watch"] * 4,
                        "cascade_tier": ["watch", "watch", "watch", "clean"], "stage1_severity": [-1] * 4,
                        "grade": [w] * 4})
    g = FA.gold_with_grades(c, gold)
    lines, r = FA.cascade_report(c, lab, g)
    assert r["watch_share"] == 0.75 and abs(r["watch_junk_share"] - 1 / 3) < 1e-9
    assert "Junk in WATCH" in "\n".join(lines) and "share of flags (pre-registered)" in "\n".join(lines)
    assert K["watch_bar"] == "share"                                                        # dial default = old bar
    K["watch_bar"] = "junk"
    assert "junk (emci 03:04Z amendment)" in "\n".join(FA.cascade_report(c, lab, g)[0])

def test_layers_feed_reader_context_version_and_report():
    c = _casc_cfg()
    L = c["driver_lab"]["filing_ai"]["layers"]
    pid_off = FA.prompt_id(c)
    assert FA.layer_block(c, "NVDA") == ""                                             # dial off
    L["enabled"] = True
    assert FA.prompt_id(c) != pid_off
    name = FA.layer_of(c, "NVDA")
    assert name and "Company layer" in FA.layer_block(c, "NVDA") and L["map"][name]["taxonomy"] in FA.layer_block(c, "NVDA")
    assert FA.layer_block(c, "NOT_MAPPED") == ""
    ai = set(c["driver_lab"]["ai_race"]["tickers"])
    mapped = {t for v in L["map"].values() for t in v["tickers"]}
    assert ai == mapped                                                                 # every AI-race name has one layer
    assert sum(len(v["tickers"]) for v in L["map"].values()) == len(mapped)            # and only one
    days = pd.date_range("2022-01-03", periods=4).astype(str)
    gold = pd.DataFrame({"ticker": ["NVDA", "NVDA", "CRWV", "CRWV"], "filed": days, "items": "8.01", "real_bad": [1, 0, 1, 0]})
    lab = gold[["ticker", "filed"]].copy()
    lab["tone"], lab["category"] = "x", "OTHER"
    lab["severity"] = [-2.0, np.nan, np.nan, np.nan]
    lab["stage1_severity"] = [-2.0, np.nan, -1.0, np.nan]
    lab["tier"] = ["event", None, "watch", None]
    lab["cascade_tier"] = ["confirmed", "clean", "watch", "clean"]
    lab["grade"] = [8, np.nan, 5, np.nan]
    lab["veto_reason"], lab["critic_verdict"], lab["critic_conf"] = None, ["uphold", None, "uphold", None], [0.9, np.nan, 0.5, np.nan]
    txt = "\n".join(FA.exam_extras(lab, gold, FA.gold_agreement(lab, gold), c))
    assert f"layer: {name}" in txt and "layer: landlords" in txt
    lines, _ = FA.cascade_report(c, lab, gold)
    assert "Arm B by layer:" in "\n".join(lines) and "| landlords | 2 | 1 | 0 | 0 | n/a | 100% |" in "\n".join(lines)


def test_ordered_quote_forgives_dropped_markers_never_missing_words():
    text = ("Item 7.01. Synopsys, Inc. (' Synopsys ') has suspended its financial guidance for fiscal 2025. "
            "• Q4 Guidance: • Revenue: (1)% to (5.5)% decline year over year. Operating loss (1) of $4 million.")
    q1 = "Synopsys has suspended its financial guidance for fiscal 2025."
    q2 = "Q4 Guidance: Revenue: (1)% to (5.5)% decline year over year"
    assert not FA.quote_in_text(q1, text, 20) and FA.quote_in_text(q1, text, 20, "ordered")
    assert not FA.quote_in_text(q2, text, 20) and FA.quote_in_text(q2, text, 20, "ordered")
    assert not FA.quote_in_text(q1.replace("suspended", "raised"), text, 20, "ordered")      # a word not there
    assert not FA.quote_in_text(q2.replace("5.5", "7.5"), text, 20, "ordered")              # a number not there
    assert not FA.quote_in_text("year over year decline Q4 Guidance: Revenue", text, 20, "ordered")   # out of order
    far = "Synopsys " + "filler words here " * 30 + "has suspended its financial guidance for fiscal 2025."
    assert not FA.quote_in_text(q1, far, 20, "ordered")                                      # too spread out
    c = _crit_cfg()
    pid = FA.prompt_id(c)
    c["driver_lab"]["filing_ai"]["critic"]["quote_match"] = "ordered"
    assert FA.prompt_id(c) != pid                                                            # matcher = label version


def test_redaction_blanks_name_ticker_dates_only_with_dial_and_versions_prompt():
    c = _casc_cfg()
    text = ("Date of Report (Date of earliest event reported): October 11, 2024\nTHE BOEING COMPANY\n"
            "(Exact name of registrant as specified in its charter)\nBoeing (NYSE: BA) expects a $5.0 billion charge "
            "in fiscal 2024; on 10/11/2024 the Boeing Company said general and administrative costs rose.")
    assert FA.redact(text, "BA", c) == text                                                # dial off
    pid = FA.prompt_id(c)
    c["driver_lab"]["filing_ai"]["redact"]["enabled"] = True
    r = FA.redact(text, "BA", c)
    assert "Boeing" not in r and "BOEING" not in r and "BA)" not in r and "2024" not in r and "October" not in r
    assert "[COMPANY]" in r and "[TICKER]" in r and "[DATE]" in r and "$5.0 billion charge" in r
    assert "general and administrative" in r                                             # common words survive
    assert FA.prompt_id(c) != pid
    leak = ("[mdb-20240530.htm] disca:SeniorNotes us-gaap:Revenues dei:EntityCentralIndexKey 0001441816 "
            "accession 0001441816-24-000108 period 20240530 net income rose; mdb.com")
    r2 = FA.redact(leak, "MDB", c)
    assert "mdb" not in r2.lower() and "disca" not in r2 and "20240530" not in r2 and "1441816" not in r2
    assert "us-gaap:Revenues" in r2 and "net income rose" in r2
    for cover, tk, bad in [("BED BATH & BEYOND INC.\n(Exact name of registrant)\nBed Bath & Beyond said", "BBBY", "Bed Bath"),
                           ("Rambus Inc .\n(Exact name of registrant)\nRambus reported", "RMBS", "Rambus"),
                           ("NXP Semiconductors N.V.\n(Exact name of registrant)\nNXP expects", "NXPI", "NXP"),
                           ("PFIZER INC.\n(Exact name of registrant)\nPfizer cut", "PFE", "Pfizer")]:
        out = FA.redact(cover, tk, c)
        assert bad.lower() not in out.lower(), out
    j = ("BED BATH & BEYOND INC.\n(Exact name of registrant)\nSee bedbathandbeyond.com or email IR@BedBathandBeyond.com; "
         "EX-99.1 2 pressreleaseofbedbath.htm https://investors.bedbath.com/x [X]:TheBedBathMember sales fell 30%.")
    out = FA.redact(j, "BBBY", c)
    for bad in ("bedbath", "BedBath", "pressrelease", "Member"):
        assert bad.lower() not in out.lower(), out
    assert "sales fell 30%" in out
    assert "Supermicro" not in FA.redact("Supermicro said margins fell", "SMCI", c)


def test_anchor_report_scores_anchors_and_blind_days_apart():
    c = _casc_cfg()
    K = c["driver_lab"]["filing_ai"]["critic"]["cascade"]
    days = pd.date_range("2022-01-03", periods=6).astype(str)
    gold = pd.DataFrame({"ticker": ["X", "Y", "Z", "A", "A", "A"], "filed": days,
                         "grade": [9, 9, 9, 8, 0, K["watch_min_grade"] - 1], "anchor": [1, 1, 1, 0, 0, 0],
                         "seen": [0, 0, 1, 0, 0, 0], "anchor_type": ["headline", "buried", "distress", "", "", ""]})
    lab = pd.DataFrame({"ticker": ["X", "Y", "Z", "A", "A", "A"], "filed": days,
                        "cascade_tier": ["confirmed", "watch", "clean", "confirmed", "clean", "watch"],
                        "grade": [9, 6, 2, 8, 0, 5]})
    lines, r = FA.anchor_report(c, lab, gold)
    assert r["anchors"] == 2 and r["anchor_confirmed"] == 0.5 and r["anchor_cw"] == 1.0   # seen anchor not scored
    assert r["blind_false_confirmed"] == 0 and r["watch_junk_share"] == 1.0 and r["blind_recall"] == 1.0
    assert r["pass"] is False and "Seen anchors" in "\n".join(lines) and "Memory check" in "\n".join(lines)
    lo, hi = FA.wilson(9, 10)
    assert 0.5 < lo < 0.9 < hi <= 1.0


def test_body_only_strip_works_on_one_line_text_and_keeps_news():
    c = _casc_cfg()
    c["driver_lab"]["filing_ai"]["redact"].update({"enabled": True, "body_only": True})
    main = ("UNITED STATES SECURITIES AND EXCHANGE COMMISSION BED BATH & BEYOND INC. (Exact name of registrant) "
            "Commission file 0001441816 ir@bedbath.com Item 2.02 Results Bed Bath said sales fell 30% and a board member "
            "resigned. See https://investors.bedbath.com/x the [X]:TheBedBathMember note SIGNATURE Pursuant to the "
            "requirements of the Securities Exchange Act, By: Jane Doe, CFO")
    ex = "EX-99.1 pressreleaseofbedbath.htm Bed Bath reported going-concern doubt."
    assert "\n" not in main
    docs = [("bbby-20230412.htm", main), ("ex99-1.htm", ex)]
    body, raw = FA.body_text_for(docs, "2.02", 20000)
    out = FA.redact(body, "BBBY", c, names_from=raw)
    for bad in ("bbby", "ex99", "Jane Doe", "bedbath", "UNITED STATES", "0001441816", "investors", "Member note"):
        assert bad.lower() not in out.lower(), (bad, out)
    assert "sales fell 30%" in out and "board member" in out and "going-concern doubt" in out
    assert "[Document 1]" in out and "[Document 2]" in out and "[COMPANY]" in out and len(out) > 100


def test_body_only_never_empties_a_filing_with_a_url_in_it():
    docs = [("a.htm", "Item 8.01 Other. The company filed a notice at https://x.com/y and the plant fire cut output 40%.")]
    body, _ = FA.body_text_for(docs, "8.01", 20000)
    assert "plant fire cut output 40%" in body


def test_configured_names_cover_the_pc_scan_leaks():
    c = _casc_cfg()
    c["driver_lab"]["filing_ai"]["redact"]["enabled"] = True
    c["driver_lab"]["filing_ai"]["redact"]["extra_names"] = {
        k: v for k, v in __import__("yaml").safe_load(open(__import__("pathlib").Path(__file__).resolve().parents[1] / "config.yaml"))["driver_lab"]["filing_ai"]["redact"]["extra_names"].items()}
    for tk, bad in [("CRUS", "Cirrus Logic"), ("HPE", "Hewlett Packard Enterprise"), ("KLIC", "Kulicke & Soffa"),
                    ("AMZN", "Amazon"), ("CRM", "Salesforce"), ("NXT", "Nextracker"), ("ATC", "Atotech"), ("ALTR", "Altera")]:
        assert bad.lower() not in FA.redact(f"{bad} said margins fell", tk, c).lower()


def test_gate_refuses_reread_without_reason_over_cap_and_dry_run(tmp_path):
    c = _casc_cfg()
    c["driver_lab"]["filing_ai"]["budget"] = {"usd_per_1000": 25.0, "cap_usd": 20.0}
    base = {"prompt_id": "x", "to_read": 659, "already_labelled": 0, "re_reads": 0, "changed": [],
            "est_usd": 16.48, "cap_usd": 20.0, "per_1000": 25.0, "over_cap": False}
    ok, L = FA.gate_check(base, None, False)
    assert not ok and "DRY RUN" in L[-1]                                   # nothing sent without --confirm
    assert FA.gate_check(base, None, True)[0]
    assert not FA.gate_check({**base, "re_reads": 5}, "", True)[0]         # re-read needs a reason
    assert FA.gate_check({**base, "re_reads": 5}, "critic prompt fixed", True)[0]
    assert not FA.gate_check({**base, "est_usd": 21.0, "over_cap": True}, "r", True)[0]
    assert not FA.gate_check({**base, "to_read": 0}, "r", True)[0]
    assert not FA.gate_check({**base, "cap_usd": None}, "r", True)[0]


def test_components_name_what_changed_and_record_run(tmp_path):
    c = _casc_cfg()
    a = FA._components(c)
    c["driver_lab"]["filing_ai"]["critic"]["quote_match"] = "ordered"
    b = FA._components(c)
    assert [k for k in a if a[k] != b.get(k)] == ["critic"]               # only the critic part changed
    FA.record_run(c, tmp_path, "why", {"prompt_id": "p1", "to_read": 3, "est_usd": 0.1}, 0.05)
    assert FA._read_manifest(tmp_path)["last"]["reason"] == "why"
