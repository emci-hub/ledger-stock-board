"""Label rule signals and run the baseline models. Scaffolding: results are not claims.

    python crowd-data/train.py          (needs the store from run_all.py, incl. store/tickers.parquet)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from crowd_data.config import data_root, load_config  # noqa: E402
from crowd_data.strategies import check_freeze  # noqa: E402
from crowd_data.progress import Progress  # noqa: E402
from crowd_data.labels import build_dataset  # noqa: E402
from crowd_data.train_baseline import evaluate, fire_line, log_trial, to_markdown  # noqa: E402
from crowd_data import coach, model_suite, move_model, premium_test, report_card, scoreboard, timing, vol_target  # noqa: E402
from crowd_data.core import risk_tiers  # noqa: E402
from crowd_data.core.specialists import SPECIALISTS  # noqa: E402
from crowd_data import data_check  # noqa: E402
from crowd_data.strategies import REGISTRY  # noqa: E402
import json  # noqa: E402

if __name__ == "__main__":
    cfg = load_config()
    check_freeze(cfg)                      # dial strategies.freeze (edge-reset chunk A)
    root = data_root(cfg)
    tiers_path = root / "store" / "tickers.parquet"
    if not tiers_path.exists():
        sys.exit("No tier table yet: run `python crowd-data/run_all.py --skip-download` first.")
    tiers = pd.read_parquet(tiers_path)
    usable = list(tiers[tiers["tier"].isin(["FULL", "PARTIAL"])]["ticker"])
    stages = Progress(4 + int(bool(cfg["model"]["suite"]["enabled"])) + int(move_model.enabled(cfg))
                      + int(vol_target.enabled(cfg)) + int(premium_test.enabled(cfg))
                      + int(bool(risk_tiers.settings(cfg)["enabled"])), "train")
    stages.starting("labelling past signals (the long part: one line per ticker below)")
    labels = build_dataset(cfg, root, usable)
    reports = root / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    labels.to_parquet(root / "store" / "labels.parquet", index=False)
    stages.starting("baseline models")
    results = evaluate(labels, tiers, cfg) if len(labels) else pd.DataFrame()
    fire = fire_line(labels, cfg) if len(labels) else pd.DataFrame()
    key = log_trial(results, cfg, len(labels), reports / "trial_log.csv")
    (reports / "baseline_results.md").write_text(to_markdown(results, fire, key, cfg), encoding="utf-8")
    checks_path = root / "store" / "checks.json"
    checks = json.loads(checks_path.read_text()) if checks_path.exists() else {}
    window = (pd.Timestamp(cfg["training"]["window_start"]), pd.Timestamp(cfg["training"]["holdout_start"]))
    events = 0
    for tk in tiers[tiers["tier"] == "FULL"]["ticker"]:
        ep = root / "store" / "earnings" / f"{tk}.parquet"
        if ep.exists():
            d = pd.to_datetime(pd.read_parquet(ep)["report_date"])
            events += int(((d >= window[0]) & (d < window[1])).sum())
    map_tickers = list(tiers[tiers["groups"].fillna("").str.contains("map")]["ticker"]) if "groups" in tiers else []
    stages.starting("data check")
    verdict = data_check.decide(checks, labels, results, tiers, events, map_tickers, cfg)
    placeholder = all(s.startswith(("stub_", "cp_")) for s in cfg["strategies"]["enabled"])
    (reports / "data_check.md").write_text(data_check.to_markdown(verdict, placeholder), encoding="utf-8")
    suite = None
    if cfg["model"]["suite"]["enabled"] and len(labels):
        stages.starting("model suite (walk-forward)")
        suite = model_suite.run(labels, tiers, cfg)
        (reports / "model_suite.md").write_text(model_suite.to_markdown(suite, cfg), encoding="utf-8")
        for b, v in suite.items():
            print(f"model suite {b}: {v['winner']} ({v['why']})")
    if move_model.enabled(cfg) and len(labels):          # dial move_model: split brain, report only
        full = list(tiers[tiers["tier"] == "FULL"]["ticker"])
        stages.starting("split brain (rows per ticker, then test years)")
        rows = move_model.build_rows(cfg, root, full)
        closes = {}
        for tk in labels["ticker"].unique():
            sp = root / "store" / "stocks" / f"{tk}.parquet"
            if sp.exists():
                st = pd.read_parquet(sp, columns=["date", "close"])
                closes[tk] = st.assign(date=pd.to_datetime(st["date"])).set_index("date")["close"]
        mm = move_model.run(rows, labels, tiers, closes, cfg)
        (reports / "move_model.md").write_text(move_model.to_markdown(mm, cfg), encoding="utf-8")
        print(f"split brain: {len(rows)} stock-move rows -> {reports / 'move_model.md'}")
    vt_rows = vt_pred = None
    pt = None
    if vol_target.enabled(cfg):                    # dial vol_target (edge-reset chunk C): report only
        full = list(tiers[tiers["tier"] == "FULL"]["ticker"])
        stages.starting("vol target (cheap or rich)")
        vt_rows = vol_target.build_rows(cfg, root, full)
        vt_pred = vol_target.predictions(vt_rows, cfg)
        (reports / "vol_target.md").write_text(vol_target.to_markdown(vol_target.run(vt_rows, cfg, vt_pred), cfg),
                                               encoding="utf-8")
        print(f"vol target: {len(vt_rows)} rows -> {reports / 'vol_target.md'}")
    if premium_test.enabled(cfg):                  # dial premium_test (edge-reset chunk D): paper backtest only
        full = list(tiers[tiers["tier"] == "FULL"]["ticker"])
        stages.starting("premium-selling paper test")
        pt = premium_test.build_trades(cfg, root, full)
        cr = vt_pred
        if cr is not None and len(cr):             # one cheap/rich call per ticker-day: the shortest horizon
            cr = cr[cr["h"] == cr["h"].min()]
        (reports / "premium_test.md").write_text(
            premium_test.to_markdown(premium_test.summarize(pt, cfg, cr), pt, cfg), encoding="utf-8")
        print(f"premium test: {len(pt)} paper spreads -> {reports / 'premium_test.md'}")
    timing_bt = None
    if timing.enabled(cfg):                        # dial timing_chooser (edge-reset chunk E): paper backtest only
        notes = [] if vt_pred is not None else ["vol_target is off: no gauge, nothing to choose."]
        if not premium_test.enabled(cfg):
            notes.append("premium_test is off: the sell-spread side has no trades.")
        g = vt_pred[vt_pred["h"] == vt_pred["h"].min()] if vt_pred is not None and len(vt_pred) else None
        timing_bt = timing.backtest(timing.choose(g, labels, pt if premium_test.enabled(cfg) else None, cfg), cfg)
        (reports / "timing_chooser.md").write_text(timing.to_markdown(timing_bt, cfg, notes), encoding="utf-8")
        print(f"timing chooser -> {reports / 'timing_chooser.md'}")
    tier_bt = None
    if risk_tiers.settings(cfg)["enabled"] and len(labels):
        tried = results[results["set"].astype(str).str.startswith("test")] if len(results) and "set" in results else results
        prior = int((tried["n"] >= cfg["data_check"]["strict"]["min_test_trades"]).sum()) if len(tried) and "n" in tried else 0
        stages.starting("risk tier backtest")
        tier_bt = risk_tiers.backtest(labels, tiers, cfg, prior)
        (reports / "tier_backtest.md").write_text(risk_tiers.to_markdown(tier_bt, cfg), encoding="utf-8")
        print(f"risk tiers -> {reports / 'tier_backtest.md'}")
    specs = {n: SPECIALISTS[n].bucket for n in cfg["signals"]["specialists"]}
    stages.starting("scoreboard and coach report")
    board = scoreboard.build(labels, tiers, cfg, key, specs, suite, tier_bt)
    if report_card.enabled(cfg):                   # dial report_card (edge-reset chunk B): report only
        card = report_card.backtest(suite, cfg)
        (reports / "report_card.md").write_text(report_card.to_markdown(card, None, cfg), encoding="utf-8")
        if (rc := report_card.block(card)):
            board["report_card"] = rc
        print(f"report card -> {reports / 'report_card.md'}")
    if timing_bt is not None and (tb := timing.block(timing_bt)):
        board["timing_chooser"] = tb
    (reports / "scoreboard.json").write_text(json.dumps(board, indent=1), encoding="utf-8")
    lines = coach.facts(results, verdict, suite, coach.trials_so_far(reports / "trial_log.csv"), key,
                        cfg["data_check"]["strict"]["min_test_trades"])
    (reports / "coach_report.md").write_text(coach.to_markdown(lines), encoding="utf-8")
    print(f"{len(labels)} labelled signals -> {reports / 'baseline_results.md'} (trial {key})")
    print(f"data check: {verdict['verdict']} -> {reports / 'data_check.md'}")
    print(f"scoreboard -> {reports / 'scoreboard.json'} (send with: python crowd-data/push_signals.py --scoreboard)")
    stages.finish()
