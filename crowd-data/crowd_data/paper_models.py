"""Seed model + shadow challengers (paper desk C3, Constitution rules 3 and 8).
History builds the STARTING models only: rows up to paper_desk.models.seed_end, once, then the files are frozen (never refit,
never overwritten: no silent flips). After that only graded paper trades (C5) move or promote a model. Features are every numeric
column of the day-cell table that is not meta. Missing = 0 with the table's own *_missing flags (as the cell model does)."""
from __future__ import annotations

import hashlib
import warnings
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd


def settings(cfg: dict) -> dict:
    return cfg["paper_desk"]["models"]


def feature_columns(df: pd.DataFrame, M: dict) -> list[str]:
    meta = set(M["meta_columns"])
    return sorted(c for c in df.columns if c not in meta and pd.api.types.is_numeric_dtype(df[c]))


class SeedModel:
    """One frozen model. predict() returns P(up) for rows of a cell table."""

    def __init__(self, spec: dict, features: list[str], mu, sd, est, base_rate: float, train_hash: str, dead=None):
        self.spec, self.features, self.mu, self.sd, self.est, self.base_rate, self.train_hash = spec, features, mu, sd, est, base_rate, train_hash
        self.dead = dead                       # columns with no value at all in training: held constant, never a split (the booster's binning cannot take an all-NaN column)

    @property
    def id(self) -> str:
        return self.spec["id"]

    def _x(self, df: pd.DataFrame) -> np.ndarray:
        X = df.reindex(columns=self.features)
        X = (X if nan_aware(self.spec) else X.fillna(0.0)).to_numpy(dtype="float64")
        Z = (X - self.mu) / self.sd
        if getattr(self, "dead", None) is not None and self.dead.any():
            Z[:, self.dead] = 0.0
        return Z

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        if self.est is None:
            return np.full(len(df), self.base_rate)
        return self.est.predict_proba(self._x(df))[:, 1]


def nan_aware(spec: dict) -> bool:
    """The histogram booster takes NaN natively: an unknown value stays unknown (emci 2026-12-17: missing is not zero).
    The other models cannot, so they keep the old fill with 0 (their live numbers do not change)."""
    return spec.get("kind") == "boosting" and spec.get("impl") == "hist"


def train_hash(train: pd.DataFrame, features: list[str], spec: dict) -> str:
    h = hashlib.sha256()
    h.update(json.dumps(spec, sort_keys=True).encode())
    h.update(pd.util.hash_pandas_object(train.reindex(columns=["ticker", "date", "y"] + features).fillna(0.0).astype(str), index=False).to_numpy().tobytes())
    return h.hexdigest()[:16]


def fit_one(spec: dict, train: pd.DataFrame, features: list[str], label: str, fingerprint: bool = True) -> SeedModel:
    """fingerprint=False skips the train-table hash (walk-forward refits never use it: ~780 hashes of the whole table were most of the wasted time).
    spec["impl"] == "hist" fits sklearn's histogram booster (same depth / rounds / rate, no row subsample): ~100x faster than the exact booster."""
    from sklearn.ensemble import GradientBoostingClassifier, HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    X = train.reindex(columns=features)
    X = (X if nan_aware(spec) else X.fillna(0.0)).to_numpy(dtype="float64")
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        mu, sd = np.nanmean(X, 0), np.nanstd(X, 0)
    dead = np.isnan(X).all(0) if len(X) else np.zeros(X.shape[1], dtype=bool)
    mu, sd = np.nan_to_num(mu), np.nan_to_num(sd, nan=1.0)             # an all-missing column: centred on 0, scale 1
    sd[sd == 0] = 1.0
    y = (train[label] > 0).astype(int).to_numpy()
    base = float(y.mean())
    Xz = (X - mu) / sd
    Xz[:, dead] = 0.0
    est = None
    if spec["kind"] == "logistic":
        est = LogisticRegression(C=spec["C"], max_iter=2000).fit(Xz, y)
    elif spec["kind"] == "boosting" and spec.get("impl") == "hist":
        est = HistGradientBoostingClassifier(max_iter=spec["n_estimators"], max_depth=spec["max_depth"], learning_rate=spec["learning_rate"],
                                             random_state=spec["seed"], early_stopping=False).fit(Xz, y)
    elif spec["kind"] == "boosting":
        est = GradientBoostingClassifier(n_estimators=spec["n_estimators"], max_depth=spec["max_depth"], learning_rate=spec["learning_rate"],
                                         subsample=spec["subsample"], random_state=spec["seed"]).fit(Xz, y)
    elif spec["kind"] != "base_rate":
        raise ValueError(f"unknown model kind {spec['kind']}")
    return SeedModel(spec, features, mu, sd, est, base, train_hash(train, features, spec) if fingerprint else "walk-forward", dead)


def fit_seed(table: pd.DataFrame, cfg: dict, folder: Path, ledger=None, now=None) -> list[SeedModel]:
    """Train every spec on rows <= seed_end and freeze them to disk. Refuses (never overwrites) if a frozen file exists."""
    M = settings(cfg)
    train = table[(table["date"] <= pd.Timestamp(M["seed_end"])) & table[M["label"]].notna()]
    if len(train) < M["min_train_rows"]:
        raise ValueError(f"seed needs {M['min_train_rows']} training rows, found {len(train)}: refusing to guess")
    features = feature_columns(table, M)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for spec in M["specs"]:
        existing = sorted(folder.glob(f"{spec['id']}-*.pkl"))
        if existing:
            raise FileExistsError(f"{existing[0].name} is frozen; a new seed needs a new model id")
        m = fit_one(spec, train, features, M["label"])
        (folder / f"{m.id}-{m.train_hash}.pkl").write_bytes(pickle.dumps(m))
        out.append(m)
        if ledger is not None:
            seat = "live" if spec["id"] == M["live_seat"] else "shadow"
            ledger.add_seat(seat=seat, model_id=m.id, status="active", at=now or pd.Timestamp.now(tz="UTC"), note=f"seed train_hash {m.train_hash}, rows {len(train)}")
    return out


def load_seed(folder: Path, model_id: str) -> SeedModel:
    files = sorted(Path(folder).glob(f"{model_id}-*.pkl"))
    if not files:
        raise FileNotFoundError(f"no frozen model {model_id}")
    return pickle.loads(files[-1].read_bytes())


def calibration(p, y, bins: int) -> dict:
    """Brier score and a reliability table (mean predicted vs observed up-rate per probability bin). Used for promotion (C5)."""
    p, y = np.asarray(p, dtype=float), np.asarray(y, dtype=float)
    if len(p) == 0:
        return {"n": 0, "brier": None, "bins": []}
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    rows = [{"bin": int(b), "n": int((idx == b).sum()), "pred": float(p[idx == b].mean()), "obs": float(y[idx == b].mean())} for b in range(bins) if (idx == b).any()]
    return {"n": int(len(p)), "brier": float(((p - y) ** 2).mean()), "bins": rows}
