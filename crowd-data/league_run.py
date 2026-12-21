"""Run the league table on the PC (measurement only). Needs league.enabled true in config.local.yaml.
    python crowd-data\\league_run.py --task direction|size|trust|checks|judge|all [--table path\\to\\day_cells_table.parquet]
direction = question 1 (up or down), size = question 2 (big or quiet), trust = question 3 (when is our lean right).
checks = size stability + timing vs name-picking, judge = strangle replay on real bid/ask (both read the saved size predictions, no refits); trust reads the saved direction predictions; `--from-saved` re-scores them without refitting (direction only) (<data_root>/league/league_preds.parquet); `all` runs direction first and hands them over.
Writes league_report.md (direction) or league_report_<task>.md, plus the predictions parquet, under <data_root>/league/ and prints the report."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from crowd_data import league as LG  # noqa: E402
from crowd_data import league_judge as JG  # noqa: E402
from crowd_data.clean_options import read_options  # noqa: E402
from crowd_data.config import data_root, load_config  # noqa: E402


def _save(res: dict, out: Path, task: str) -> None:
    pred_name = "league_preds.parquet" if task == "direction" else f"league_{task}_preds.parquet"
    rep_name = "league_report.md" if task == "direction" else f"league_report_{task}.md"
    res["preds"].to_parquet(out / pred_name, index=False)
    md = LG.report_md(res)
    (out / rep_name).write_text(md, encoding="utf-8")
    print(md)
    print()


def _checks_or_judge(task: str, table: pd.DataFrame, cfg: dict, root: Path, out: Path) -> int:
    f = out / "league_size_preds.parquet"
    if not f.exists():
        print(f"{task} needs the saved size predictions at {f}: run --task size first")
        return 4
    try:
        LG._gate(cfg["league"], True)
        sp = pd.read_parquet(f)
        if task == "checks":
            md = LG.report_checks(LG.stability(sp, cfg), LG.within_ticker(sp, cfg))
            (out / "league_report_checks.md").write_text(md, encoding="utf-8")
        elif task == "judge-diagnose":
            tf = out / "league_judge_trades.parquet"
            if not tf.exists():
                print(f"no saved judge trades at {tf}: run --task judge first")
                return 4
            years = sorted({int(y) for y in pd.to_datetime(sp["date"]).dt.year.unique()} | {int(y) + 1 for y in pd.to_datetime(sp["date"]).dt.year.unique()})
            store = root / "store"
            tdf = pd.read_parquet(tf)
            sessions = pd.to_datetime(table["date"]).unique()
            md = JG.diagnose_md(JG.diagnose(tdf, lambda t: read_options(store, t, cfg, years=years), sessions, cfg))
            (out / "league_report_judge_diagnosis.md").write_text(md, encoding="utf-8")
        else:
            years = sorted({int(y) for y in pd.to_datetime(sp["date"]).dt.year.unique()} | {int(y) + 1 for y in pd.to_datetime(sp["date"]).dt.year.unique()})
            store = root / "store"
            res = JG.run_judge(sp, table, cfg, lambda t: read_options(store, t, cfg, years=years), require_enabled=True)
            res["trades"].to_parquet(out / "league_judge_trades.parquet", index=False)
            md = JG.report_md(res)
            (out / "league_report_judge.md").write_text(md, encoding="utf-8")
    except PermissionError as e:
        print(e)
        return 3
    print(md)
    return 0


def main(argv: list[str]) -> int:
    for _s in (sys.stdout, sys.stderr):                          # Windows consoles default to a legacy code page: curly quotes and dashes came out as garbage when piped to a file
        try:
            _s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", choices=["direction", "size", "trust", "all", "checks", "judge", "judge-diagnose", "anchor", "tags", "audit", "prop", "join-check", "calendar", "morning", "fixture", "tiers", "knob", "sources", "sample", "live-poll", "sec-poll", "alpaca-listen", "referee", "guess-record", "guess-grade", "alpaca-stream", "stream-alive", "live-health", "types-mine", "grade", "decay", "news-columns", "blind", "doors", "coverage", "proof", "alpaca-history", "arms-list", "arms", "parity", "phase2-list", "phase2", "weather-fetch"], default="all")
    ap.add_argument("--table")
    ap.add_argument("--seconds", type=float, default=240.0, help="alpaca-listen: how long to stay connected")
    ap.add_argument("--force", action="store_true", help="live-poll: run outside market hours (testing)")
    ap.add_argument("--headline")
    ap.add_argument("--ticker")
    ap.add_argument("--source", default="")
    ap.add_argument("--time", dest="when")
    ap.add_argument("--from-saved", action="store_true", help="direction or size: re-score the saved predictions (no refits), e.g. to add calibration, the sniper check or the context-only layout")
    a = ap.parse_args(argv)
    cfg = load_config()
    root = data_root(cfg)
    src = Path(a.table) if a.table else root / cfg["paper_desk"]["day"]["table_file"]
    if not src.exists():
        print(f"no table at {src}: run driver_lab.py event-objects first (writes it)")
        return 2
    out = root / cfg["league"]["out_dir"]
    out.mkdir(parents=True, exist_ok=True)
    table = pd.read_parquet(src)
    from crowd_data import league_join as LJ
    table = LJ.with_columns(table, cfg, root)
    if a.task == "join-check":
        from crowd_data import league_join as LJ, paper_models as PM
        cfgj = {**cfg, "league": {**cfg["league"], "anchor": {**cfg["league"]["anchor"], "join_columns": {**cfg["league"]["anchor"]["join_columns"], "enabled": True}}}}
        base = pd.read_parquet(src)
        j = LJ.with_columns(base, cfgj, root)
        feats = PM.feature_columns(j, cfg["paper_desk"]["models"])
        res = LJ.check(base, j, feats, cfg)
        print(res)
        return 0
    if a.task == "alpaca-history":
        import os
        import requests
        from crowd_data import alpaca_history as AH
        S_ = cfg["league"]["anchor"]["live"]
        key, sec = os.environ.get(S_["alpaca_key_env"], ""), os.environ.get(S_["alpaca_secret_env"], "")
        if not key or not sec:
            print("Alpaca keys not set: nothing pulled.")
            return 2

        def alp_get_(url):
            rr = requests.get(url, headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": sec}, timeout=30)
            rr.raise_for_status()
            return rr.json()
        res = AH.run(root, cfg, alp_get_)
        (root / cfg["league"]["blind"]["out_dir"]).mkdir(parents=True, exist_ok=True)
        (root / cfg["league"]["blind"]["out_dir"] / "alpaca_history_pilot.md").write_text(res["md"], encoding="utf-8")
        print(res["md"])
        return 0
    if a.task == "proof":
        from crowd_data import league_proof as LPF
        res = LPF.run(root, cfg)
        pout = root / cfg["league"]["blind"]["out_dir"]
        pout.mkdir(parents=True, exist_ok=True)
        (pout / "proof_report.md").write_text(res["md"], encoding="utf-8")
        print(res["md"])
        return 0
    if a.task == "coverage":
        from crowd_data import league_coverage as CV
        ap_ = root / cfg["paper_desk"]["day"]["table_file_asof"]
        tab_ = pd.read_parquet(ap_ if ap_.exists() else src)
        res = CV.run(root, cfg, tab_)
        bout = root / cfg["league"]["blind"]["out_dir"]
        bout.mkdir(parents=True, exist_ok=True)
        (bout / "coverage_report.md").write_text(res["md"], encoding="utf-8")
        print(res["md"])
        return 0 if res["pass"] else 5
    if a.task == "blind":
        from crowd_data import league_blind as LB
        if cfg["league"]["blind"].get("asof_table", True):
            ap = root / cfg["paper_desk"]["day"]["table_file_asof"]
            if not ap.exists():
                print(f"blind needs the as-of table {ap} (move scale and news decay measured only from earlier rows). Run driver_lab.py event-objects to write it. Refusing to run on the full-sample table.")
                return 2
            from crowd_data import league_join as LJ2
            table = LJ2.with_columns(pd.read_parquet(ap), cfg, root)
            from crowd_data import league_coverage as CV2
            gate_ = CV2.run(root, cfg, table)
            print(gate_["md"])
            if not gate_["pass"]:
                print("COVERAGE GATE FAILED: a source has data in a year the table does not carry. Refusing to run blind.")
                return 5
        res = LB.run(table, cfg, root)
        bout = root / cfg["league"]["blind"]["out_dir"]
        bout.mkdir(parents=True, exist_ok=True)
        for k in ("direction", "size", "trust"):
            if res[k].get("n_rows"):
                res[k]["preds"].to_parquet(bout / f"blind_{k}_preds.parquet", index=False)
        (bout / "blind_report.md").write_text(res["md"], encoding="utf-8")
        print(res["md"])
        return 0
    if a.task == "weather-fetch":                                   # FRED's public daily closes, free keyless CSVs, one request each: VIXCLS (S&P 500 fear) and VXNCLS (Nasdaq-100 fear, CBOE, citation required)
        import requests
        from crowd_data import push_guard as PG
        dst = root / "store" / "macro"
        dst.mkdir(parents=True, exist_ok=True)
        bad = 0
        for sid in ("VIXCLS", "VXNCLS"):
            try:
                r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": sid, "cosd": cfg["training"]["stock_history_start"]}, timeout=60)
                r.raise_for_status()
            except requests.RequestException as e:                  # a 403 or timeout must not stop the morning read: keep the stored history and say so (emci 2026-12-21)
                have = (dst / f"{sid}.csv").exists()
                print(f"{sid}.csv NOT refreshed: {str(e)[:140]}. " + ("The stored file is unchanged and still used (its newest row may be a few days old)." if have else "No stored file exists, so this series is missing, not filled."))
                bad = 0 if have else 1
                continue
            old = (dst / f"{sid}.csv").read_text(encoding="utf-8") if (dst / f"{sid}.csv").exists() else None
            good, why = PG.vix_text_ok(r.text, old)
            if not good:                                            # a short or broken reply must never replace the stored history
                print(f"{sid}.csv NOT replaced: {why}. The stored file is unchanged.")
                bad = 1
                continue
            (dst / f"{sid}.csv").write_text(r.text, encoding="utf-8")
            print(f"{sid}.csv: {len(r.text.splitlines()) - 1} rows, saved to {dst}")
        return bad
    if a.task in ("phase2-list", "phase2"):
        from crowd_data import phase2 as P2
        from crowd_data import witness as WT2
        from crowd_data import league_join as LJ4
        ap = root / cfg["paper_desk"]["day"]["table_file_asof"]
        if not ap.exists():
            print(f"needs the as-of table {ap}: run driver_lab.py event-objects first.")
            return 2
        table = LJ4.with_columns(pd.read_parquet(ap), cfg, root)
        cal_dir = Path(__file__).parent / "calendars"
        roster = WT2.load_roster(cal_dir / "speakers.csv")
        events, why = WT2.load_events(cal_dir / "speaker_events.csv")
        bout = root / cfg["league"]["phase2"]["out_dir"]
        bout.mkdir(parents=True, exist_ok=True)
        if a.task == "phase2-list":
            from crowd_data import league_blind as LB5
            t_ = LB5.mask_missing(LB5.restrict_universe(table, cfg, cfg["league"]["blind"]["start"])[0])
            t2, notes = P2.build(t_, root, cfg, roster, events)
            cols = P2.arm_lists(t2, cfg)
            lines = [f"# Phase 2 column lists (hash {P2.list_hash(cols)}; phase 1 hash {cols['_phase1_hash']})", ""]
            for k in ("E", "C", "L", "S", "SW", "SP", "SWP"):
                lines += [f"## {k} ({len(cols[k])})", ", ".join(cols[k]), ""]
            lines += ["## gaps"] + notes["gaps"] + [f"events left out: {w}" for w in why]
            (bout / "phase2_lists.md").write_text("\n".join(lines), encoding="utf-8")
            print("\n".join(lines))
            return 0
        res = P2.run(table, root, cfg, roster, events)
        for k, p_ in res["preds"].items():
            p_.to_parquet(bout / f"p2_{k}_preds.parquet", index=False)
        (bout / "phase2_report.md").write_text(res["md"], encoding="utf-8")
        print(res["md"])
        return 0
    if a.task in ("arms-list", "arms", "parity"):
        from crowd_data import league_arms as AR_
        from crowd_data import league_blind as LB3
        from crowd_data import league_join as LJ3
        ap = root / cfg["paper_desk"]["day"]["table_file_asof"]
        if not ap.exists():
            print(f"needs the as-of table {ap}: run driver_lab.py event-objects first.")
            return 2
        table = LJ3.with_columns(pd.read_parquet(ap), cfg, root)
        bout = root / cfg["league"]["arms"]["out_dir"]
        bout.mkdir(parents=True, exist_ok=True)
        if a.task == "arms-list":                              # freeze step: print the computed lists and their hash, nothing is fitted
            t_ = LB3.mask_missing(LB3.restrict_universe(table, cfg, cfg["league"]["blind"]["start"])[0])
            cols = AR_.arm_columns(t_, cfg)
            leak = AR_.leak_screen(t_, cols["A"], cfg)
            lines = [f"# Arm column lists (hash {AR_.list_hash(cols)})", "", f"rows {len(t_)}, names {t_['ticker'].nunique()}, window {t_['date'].min()} to {t_['date'].max()}", ""]
            for k in "ABCDE":
                lines += [f"## {k} ({len(cols[k])})", ", ".join(cols[k]), ""]
            lines += ["## dropped as dead", ", ".join(cols["_dead"]) or "none", "", "## dropped as hindsight", ", ".join(cols["_hindsight"]) or "none", "",
                      "## named in vol_only but absent from the table", ", ".join(cols["_unlisted_in_B"]) or "none", "", f"## leak screen: {leak}"]
            (bout / "arm_lists.md").write_text("\n".join(lines), encoding="utf-8")
            print("\n".join(lines))
            return 0
        if a.task == "parity":
            t_ = LB3.mask_missing(LB3.restrict_universe(table, cfg, cfg["league"]["blind"]["start"])[0])
            res = AR_.parity(t_, cfg, cols=AR_.arm_columns(t_, cfg)["A"])       # same 72 columns as the verdict run
            (bout / "parity_report.md").write_text(AR_.parity_md(res), encoding="utf-8")
            print(AR_.parity_md(res))
            return 0 if res.get("pass") else 5
        res = AR_.run(table, cfg, root)
        for k, p_ in res["preds"].items():
            p_.to_parquet(bout / f"arm_{k}_preds.parquet", index=False)
        (bout / "arms_report.md").write_text(res["md"], encoding="utf-8")
        print(res["md"])
        return 0
    if a.task == "doors":
        from crowd_data import league_doors as LD
        res = LD.run(root, cfg)
        bout = root / cfg["league"]["blind"]["out_dir"]
        bout.mkdir(parents=True, exist_ok=True)
        res["res"].to_parquet(bout / "blind_doors.parquet", index=False)
        (bout / "blind_doors_report.md").write_text(res["md"], encoding="utf-8")
        print(res["md"])
        return 0
    if a.task == "tiers":
        from crowd_data import league_tiers as LTI
        print(LTI.run(root, cfg))
        return 0
    if a.task == "sec-poll":
        import json as _json
        import driver_lab as DL
        from crowd_data import league_live as LV
        from crowd_data.sources import sec_filings
        get_json, _ = sec_filings.http_pair(cfg)
        audit = _json.loads((root / cfg["driver_lab"]["universe"]["audit_report"]).read_text())["tickers"]
        have = {p.stem for p in (root / "store" / "talk" / "finnhub_news").glob("*.parquet")}
        ciks = {t: v["cik"] for t, v in audit.items() if v.get("cik") and t in have}
        print(LV.report_md(LV.sec_poll(root, cfg, get_json, ciks, force=a.force)))
        return 0
    if a.task in ("guess-record", "guess-grade"):
        from crowd_data import league_guesses as GS
        res = GS.run(root, cfg, table, "record" if a.task == "guess-record" else "grade")
        print(res["md"])
        return 0
    if a.task == "referee":
        from crowd_data import league_referee as RF
        f = out / "league_size_preds.parquet"
        if not f.exists():
            print(f"referee needs the saved size predictions at {f}: run --task size first")
            return 4
        res = RF.run(pd.read_parquet(f), cfg)
        md = RF.report_md(res)
        (out / "league_report_referee.md").write_text(md, encoding="utf-8")
        print(md)
        return 0
    if a.task in ("alpaca-stream", "stream-alive"):
        import os
        import json as _json
        from crowd_data import league_live as LV
        S = cfg["league"]["anchor"]["live"]
        if a.task == "stream-alive":
            print("alive" if LV.stream_alive(root, cfg) else "down")
            return 0
        key, sec = os.environ.get(S["alpaca_key_env"], ""), os.environ.get(S["alpaca_secret_env"], "")
        if not key or not sec:
            print("Alpaca keys not set: no stream.")
            return 2
        from websockets.sync.client import connect
        import requests

        def alp_get(url):
            rr = requests.get(url, headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": sec}, timeout=30)
            rr.raise_for_status()
            return rr.json()
        res = LV.alpaca_stream(root, cfg, lambda u: connect(u, open_timeout=15), key, sec, max_seconds=a.seconds if a.seconds != 240.0 else None,
                               catchup=lambda: LV.alpaca_poll(root, cfg, alp_get, force=True, update_timeline=False))
        print(_json.dumps(res, indent=1, default=str))
        return 0
    if a.task == "alpaca-listen":
        import os
        from crowd_data import league_live as LV
        S = cfg["league"]["anchor"]["live"]
        key, sec = os.environ.get(S["alpaca_key_env"], ""), os.environ.get(S["alpaca_secret_env"], "")
        if not key or not sec:
            print(f"Alpaca keys not set ({S['alpaca_key_env']}, {S['alpaca_secret_env']}): the Alpaca pipe is unavailable, nothing connected.")
            return 2
        from websockets.sync.client import connect
        print(LV.report_md(LV.alpaca_listen(root, cfg, lambda u: connect(u, open_timeout=15), key, sec, a.seconds, force=a.force)))
        return 0
    if a.task == "live-health":
        import json as _json
        from crowd_data import league_live as LV
        print(_json.dumps(LV.health(root, cfg), indent=1, default=str))
        return 0
    if a.task == "live-poll":
        import json as _json
        import os
        import driver_lab as DL
        from crowd_data import league_live as LV, talk_sources as TS
        from crowd_data.sources import sec_filings
        L = cfg["league"]["anchor"]["live"]
        get, F = DL._finnhub_get(cfg)
        lim = TS.Limiter(F["per_minute"])
        pipes = {"finnhub": lambda: LV.poll(root, cfg, get, lim, force=a.force, update_timeline=False)}
        if "sec" in L.get("pipes", []):
            get_json, _ = sec_filings.http_pair(cfg)
            audit = _json.loads((root / cfg["driver_lab"]["universe"]["audit_report"]).read_text())["tickers"]
            have = {p.stem for p in (root / "store" / "talk" / "finnhub_news").glob("*.parquet")}
            ciks = {t: v["cik"] for t, v in audit.items() if v.get("cik") and t in have}
            pipes["sec"] = lambda: LV.sec_poll(root, cfg, get_json, ciks, force=a.force, update_timeline=False)
        # Alpaca is NOT polled here: it arrives by push (task alpaca-stream), Finnhub + SEC are the polled backup
        res = LV.live_cycle(root, cfg, pipes, force=a.force)
        for name, r in res.items():
            if isinstance(r, dict) and ("new_headlines" in r or "skipped" in r or "error" in r):
                print(f"## {name}")
                print(LV.report_md(r) if "new_headlines" in r else str(r.get("skipped") or r.get("error")))
        print(f"timeline refresh: {res['timeline_ms']} ms")
        return 0
    if a.task == "news-columns":
        from crowd_data import league_types as LY
        print(LY.run_columns(root, cfg))
        return 0
    if a.task == "decay":
        from crowd_data import league_decay as LD
        md = LD.run(root, cfg)
        (out / "type_decay.md").write_text(md, encoding="utf-8")
        print(md)
        return 0
    if a.task == "types-mine":
        from crowd_data import league_types as LY
        print(LY.run(root, cfg))
        return 0
    if a.task == "grade":
        from crowd_data import league_grade as LGR
        g = LGR.grade(root, cfg)
        md = LGR.report_md(g)
        (out / "grades_report.md").write_text(md, encoding="utf-8")
        print(md)
        return 0
    if a.task == "sample":
        from crowd_data import league_tiers as LTI
        print(LTI.sample_md(LTI.sample(root, cfg, a.ticker, a.headline, a.source, a.when)))
        return 0
    if a.task == "sources":
        from crowd_data import league_tiers as LTI
        print(LTI.run_source(root, cfg))
        return 0
    if a.task == "knob":
        from crowd_data import league_tiers as LTI
        print(LTI.run_knob(root, cfg))
        return 0
    if a.task == "fixture":
        from crowd_data import league_fixture as LF
        print(LF.run(root, cfg))
        return 0
    if a.task == "calendar":
        from crowd_data import league_calendar as LC
        return LC.cli(root, cfg)
    if a.task == "morning":
        from crowd_data import league_morning as LM
        md = LM.cli(root, cfg)
        print(md)
        return 0
    if a.task == "prop":
        from crowd_data import league_prop as LP
        res = LP.run(root, cfg)
        res["weights"].to_parquet(out / "pillar_weights.parquet", index=False)
        md = LP.report_md(res)
        (out / "league_report_prop.md").write_text(md, encoding="utf-8")
        print(md)
        return 0
    if a.task == "audit":
        from crowd_data import league_audit as LU
        md = LU.report_md(LU.run(root, cfg))
        (out / "league_report_audit.md").write_text(md, encoding="utf-8")
        print(md)
        return 0
    if a.task == "tags":
        from crowd_data import league_tags as LT
        res = LT.run(root, cfg)
        res["columns"].to_parquet(out / "anchor_columns.parquet", index=False)
        res["tags"].to_parquet(out / "anchor_tags.parquet", index=False)
        md = LT.report_md(res)
        (out / "league_report_tags.md").write_text(md, encoding="utf-8")
        print(md)
        return 0
    if a.task == "anchor":
        from crowd_data import league_anchor as LA
        res = LA.run(root, cfg)
        md = LA.report_md(res)
        (out / "league_report_anchor.md").write_text(md, encoding="utf-8")
        print(md)
        return 0
    if a.task in ("checks", "judge", "judge-diagnose"):
        return _checks_or_judge(a.task, table, cfg, root, out)
    tasks = ["direction", "size", "trust"] if a.task == "all" else [a.task]
    dir_preds = None
    try:
        for t in tasks:
            if t == "direction" and a.from_saved:
                f = out / "league_preds.parquet"
                if not f.exists():
                    print(f"no saved direction predictions at {f}")
                    return 4
                LG._gate(cfg["league"], True)
                dir_preds = pd.read_parquet(f)
                res = LG.score(dir_preds, cfg)
                res.update({"task": "direction", "n_rows": int(len(dir_preds)), "preds": dir_preds, "tickers": int(dir_preds["ticker"].nunique()),
                            "window": [str(dir_preds["date"].min())[:10], str(dir_preds["date"].max())[:10]]})
                res["overlap"] = LG.overlap(dir_preds, [e for e in cfg["league"]["engines"] if e != "base_rate"], cfg["paper_desk"]["trader"]["p_call"], cfg["paper_desk"]["trader"]["p_put"])
            elif t == "direction":
                res = LG.run(table, cfg, require_enabled=True)
                dir_preds = res["preds"]
            elif t == "size" and a.from_saved:
                f = out / "league_size_preds.parquet"
                if not f.exists():
                    print(f"no saved size predictions at {f}")
                    return 4
                LG._gate(cfg["league"], True)
                sp = pd.read_parquet(f)
                res = LG.score(sp, cfg, kind="size")
                res.update({"task": "size", "n_rows": int(len(sp)), "preds": sp, "tickers": int(sp["ticker"].nunique()), "big_share": float(sp["big"].mean()),
                            "context_engines": list(cfg["league"]["size"].get("context_engines", [])), "window": [str(sp["date"].min())[:10], str(sp["date"].max())[:10]]})
            elif t == "size":
                res = LG.run_size(table, cfg, require_enabled=True)
            else:
                if dir_preds is None:
                    f = out / "league_preds.parquet"
                    if not f.exists():
                        print(f"trust needs the saved direction predictions at {f}: run --task direction first")
                        return 4
                    dir_preds = pd.read_parquet(f)
                res = LG.run_trust(table, dir_preds, cfg, require_enabled=True)
            _save(res, out, t)
    except PermissionError as e:
        print(e)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
