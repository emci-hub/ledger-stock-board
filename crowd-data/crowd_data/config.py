"""Load config.yaml, overlay config.local.yaml, and resolve the data folder."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

PKG_ROOT = Path(__file__).resolve().parent.parent      # crowd-data/
REPO_ROOT = PKG_ROOT.parent


def _merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(path: Path | None = None, local_path: Path | None = None) -> dict:
    path = path or PKG_ROOT / "config.yaml"
    local_path = local_path or PKG_ROOT / "config.local.yaml"
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if local_path.exists():
        cfg = _merge(cfg, yaml.safe_load(local_path.read_text(encoding="utf-8")) or {})
    if os.environ.get("CROWD_DATA_ROOT"):
        cfg["data_root"] = os.environ["CROWD_DATA_ROOT"]
    # Retired strategies (strategies.retired) are taken out of every run; their code and config stay.
    st = cfg.get("strategies") or {}
    if st.get("retired"):
        st["enabled"] = [s for s in st.get("enabled", []) if s not in st["retired"]]
    # Setups on trial (strategies.trial) run everywhere but are never picked (core/judge.py); retired wins.
    for name in st.get("trial") or []:
        if name not in st.get("enabled", []) and name not in (st.get("retired") or []):
            st.setdefault("enabled", []).append(name)
    # An extra source left out of the priority list is still read, after the listed ones.
    prio = cfg.setdefault("options_schema_source_priority", [])
    for src in cfg.get("extra_sources") or []:
        if src.get("name") and src["name"] not in prio:
            prio.append(src["name"])
    return cfg


def data_root(cfg: dict) -> Path:
    """The data folder. Refuses to run without one, or with one inside the repo (public repo, personal-use data)."""
    raw = cfg.get("data_root")
    if not raw:
        raise ValueError("data_root is not set: put it in crowd-data/config.local.yaml or CROWD_DATA_ROOT")
    root = Path(raw).expanduser().resolve()
    if root == REPO_ROOT or REPO_ROOT in root.parents:
        raise ValueError(f"data_root {root} is inside the repo; data must live outside git")
    return root
