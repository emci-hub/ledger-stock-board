"""Edge Method v2 (emci spec 2026-12-10, crowd-data/PREREGISTRATION.md). Research only, paper only, report only.

Four dials under config `edge_v2`, all default off: universe (chunk 1), labels (chunk 2, also features, chunk 3),
validation (chunk 4), benchmark (chunk 4b). Never touches /signals, tickets, picks, the judge or the daily run.
Missing input = null (NaN), never 0 or a guess.
"""
from __future__ import annotations

from pathlib import Path

PARTS = ("universe", "labels", "validation", "benchmark")


def settings(cfg: dict, part: str | None = None) -> dict:
    s = cfg.get("edge_v2") or {}
    return s if part is None else (s.get(part) or {})


def enabled(cfg: dict, part: str) -> bool:
    return bool(settings(cfg, part).get("enabled"))


def require(cfg: dict, part: str) -> None:
    if not enabled(cfg, part):
        raise SystemExit(f"Dial edge_v2.{part}.enabled is off. Turn it on in crowd-data/config.local.yaml "
                         f"(never config.yaml) to run this step.")


def store_dir(root: Path, cfg: dict) -> Path:
    return Path(root) / "store" / settings(cfg)["out_dir"]
